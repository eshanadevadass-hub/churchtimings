import os
import re
from datetime import datetime

from flask import Flask, render_template, request
from sqlalchemy import inspect, text

from geo import haversine_km
from geocoding import GeocodeUnavailable, geocode
from models import db, Church, DAYS_OF_WEEK
from routing import driving_distances_km
from scheduling import next_mass, now_local, format_relative

DENOMINATIONS = ["Roman Catholic", "Anglican"]
DEFAULT_DENOMINATION = "Roman Catholic"
LANGUAGES = ["English", "Tamil", "Mandarin", "Bahasa Malaysia", "Burmese", "Iban", "Nepali", "Urdu", "Cantonese", "Filipino", "Kadazan"]
WHEN_OPTIONS = ["today", "any"] + DAYS_OF_WEEK
ROAD_CANDIDATES = 10  # nearest-by-straight-line churches considered when ranking by road distance

AREA_PATTERN = re.compile(r"\b\d{5}\s+([A-Za-z][A-Za-z .]*?)(?:,|$)")


# (table, column, SQL type and default). Each is nullable or has a default, so older
# code keeps working against an upgraded database.
SCHEMA_ADDITIONS = [
    ("mass_timing", "weeks", "VARCHAR(20)"),
    ("church", "denomination", "VARCHAR(60) DEFAULT 'Roman Catholic'"),
]


def ensure_schema():
    """Add columns introduced after a database was first created.

    db.create_all() only creates missing tables, never missing columns.
    """
    def has_column(table, column):
        return column in {c["name"] for c in inspect(db.engine).get_columns(table)}

    for table, column, ddl in SCHEMA_ADDITIONS:
        if has_column(table, column):
            continue
        try:
            with db.engine.begin() as conn:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))
        except Exception:
            # Another worker may have added it between our check and our ALTER.
            if not has_column(table, column):
                raise

    # Rows created before the column existed (or inserted without it) are Roman Catholic.
    with db.engine.begin() as conn:
        conn.execute(
            text("UPDATE church SET denomination = :d WHERE denomination IS NULL"),
            {"d": DEFAULT_DENOMINATION},
        )


def search_key(value):
    """Lower-case and strip punctuation, so "st josephs" finds "St. Joseph's"."""
    return " ".join(re.sub(r"[^\w\s]", "", (value or "").casefold()).split())


def matches_name_query(church, query):
    """True when every word typed appears in the church's name or address."""
    words = search_key(query).split()
    haystack = search_key(f"{church.name} {church.address or ''}")
    return all(word in haystack for word in words)


def weekly_schedule(timings):
    grouped = {}
    for t in sorted(timings, key=lambda t: t.sort_key()):
        grouped.setdefault(t.day_of_week, []).append(t)
    return [(day, grouped[day]) for day in DAYS_OF_WEEK if day in grouped]


def area_centroids():
    """Map each town found in church addresses to the average position of its churches."""
    points = {}
    rows = db.session.query(Church.address, Church.latitude, Church.longitude).filter(
        Church.address.isnot(None)
    )
    for address, lat, lng in rows:
        match = AREA_PATTERN.search(address)
        if match:
            points.setdefault(match.group(1).strip(), []).append((lat, lng))
    return {
        area: (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
        for area, pts in points.items()
    }


def local_area_coords(query, centroids):
    wanted = " ".join(query.casefold().split())
    for area, coords in centroids.items():
        if area.casefold() == wanted:
            return coords
    return None


def normalize_db_url(url):
    """Make a Postgres URL name the psycopg2 driver explicitly.

    Render hands out "postgres://" or "postgresql://" URLs. Newer SQLAlchemy
    treats a bare "postgresql://" as the psycopg (v3) driver, which we don't
    install, so the app would crash at startup.
    """
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg2://" + url[len(prefix):]
    return url


def create_app():
    app = Flask(__name__, instance_relative_config=True)
    os.makedirs(app.instance_path, exist_ok=True)
    db_path = os.path.join(app.instance_path, "masses.db")
    db_url = os.environ.get("DATABASE_URL", f"sqlite:///{db_path}")
    db_url = normalize_db_url(db_url)
    app.config["SQLALCHEMY_DATABASE_URI"] = db_url
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    # Hosted databases (Neon, Render) close idle connections and go to sleep. Test each
    # pooled connection before use and retire old ones, so the first visit after a quiet
    # spell reconnects instead of failing with a 500.
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True, "pool_recycle": 240}

    db.init_app(app)
    with app.app_context():
        db.create_all()
        ensure_schema()

    register_routes(app)
    return app


def register_routes(app):
    @app.route("/")
    def nearby():
        lat = request.args.get("lat", type=float)
        lng = request.args.get("lng", type=float)
        place_query = request.args.get("q", "").strip()
        user_lat = request.args.get("ulat", type=float)
        user_lng = request.args.get("ulng", type=float)
        show_all = request.args.get("all") == "1"
        language = request.args.get("language", "").strip()
        when = request.args.get("when", "any").strip()
        if when not in WHEN_OPTIONS:
            when = "any"
        church_id = request.args.get("church_id", "").strip()
        church_name = " ".join(request.args.get("church_name", "").split())[:100]
        denomination = request.args.get("denomination", "").strip()
        if denomination not in DENOMINATIONS:
            denomination = ""

        # Distances are only shown when measured from the user's own position, never from
        # an area's centre. During an area search the user's position travels separately
        # (ulat/ulng) and only affects the distance shown, not which churches are listed.
        if place_query:
            user_pos = (user_lat, user_lng) if user_lat is not None and user_lng is not None else None
        else:
            user_pos = (lat, lng) if lat is not None and lng is not None else None

        centroids = area_centroids()

        geocode_error = None
        if lat is None and lng is None and place_query:
            coords = local_area_coords(place_query, centroids)
            if coords is None:
                try:
                    coords = geocode(place_query)
                except GeocodeUnavailable:
                    geocode_error = (
                        "Area search is temporarily unavailable. "
                        "Pick an area from the list, or use \"Use my location\"."
                    )
                else:
                    if coords is None:
                        geocode_error = "Couldn't find that place. Try a nearby town or postcode instead."
            if coords:
                lat, lng = coords

        has_location = lat is not None and lng is not None

        now = now_local()
        all_churches = Church.query.order_by(Church.name).all()
        if denomination:
            all_churches = [c for c in all_churches if (c.denomination or DEFAULT_DENOMINATION) == denomination]
        churches = all_churches
        if church_id:
            churches = [c for c in churches if str(c.id) == church_id]
        if church_name:
            # A full name picked from the list means exactly that church, even when its
            # name is part of another's.
            exact = [c for c in churches if search_key(c.name) == search_key(church_name)]
            churches = exact or [c for c in churches if matches_name_query(c, church_name)]
        results = []
        for c in churches:
            distance = haversine_km(*user_pos, c.latitude, c.longitude) if user_pos else None
            order_km = haversine_km(lat, lng, c.latitude, c.longitude) if has_location else None
            next_at, next_timing = next_mass(c.timings, now, language=language or None, when=when)
            results.append(
                {
                    "church": c,
                    "distance_km": distance,
                    "distance_kind": "straight" if distance is not None else None,
                    "order_km": order_km,
                    "next_at": next_at,
                    "next_timing": next_timing,
                    "next_label": format_relative(next_at, now),
                    "countdown_iso": next_at.isoformat() if next_at else None,
                    "schedule": weekly_schedule(c.timings),
                }
            )
        results = [r for r in results if r["next_timing"] is not None]
        if has_location:
            results.sort(key=lambda r: r["order_km"])
        total_count = len(results)
        limit = 3 if has_location and not show_all else None

        # Swap the straight-line figure for the road distance when routing answers; any
        # failure keeps the straight line. Straight-line order picks the candidates, then
        # (when measuring from the user, not an area) road distance decides the final order,
        # so a church across a river or highway doesn't beat one that is quicker to reach.
        if user_pos and results:
            if limit is None:
                pool = results
            else:
                pool = results[:ROAD_CANDIDATES if not place_query else limit]
            road_km = driving_distances_km(user_pos, [(r["church"].latitude, r["church"].longitude) for r in pool])
            if road_km:
                for r, km in zip(pool, road_km):
                    if km is not None:
                        r["distance_km"], r["distance_kind"] = km, "drive"
            if not place_query and road_km:
                pool.sort(key=lambda r: r["distance_km"])
            results = pool
        if limit is not None:
            results = results[:limit]

        return render_template(
            "nearby.html",
            results=results,
            has_location=has_location,
            show_distance=user_pos is not None,
            pos_lat=user_pos[0] if user_pos else None,
            pos_lng=user_pos[1] if user_pos else None,
            user_lat=user_pos[0] if user_pos and place_query else None,
            user_lng=user_pos[1] if user_pos and place_query else None,
            auto_locate=user_pos is None,
            show_all=show_all,
            total_count=total_count,
            lat=lat,
            lng=lng,
            place_query=place_query,
            geocode_error=geocode_error,
            areas=sorted(centroids),
            denominations=DENOMINATIONS,
            languages=LANGUAGES,
            days=DAYS_OF_WEEK,
            all_churches=all_churches,
            church_options=[(c.name, search_key(f"{c.name} {c.address or ''}")) for c in all_churches],
            selected_language=language,
            selected_when=when,
            selected_church_id=church_id,
            selected_church_name=church_name,
            selected_denomination=denomination,
            schedules_updated=os.environ.get("SCHEDULES_UPDATED_LABEL", datetime.now().strftime("%B %Y")),
            feedback_email=os.environ.get("FEEDBACK_EMAIL") or os.environ.get("CHURCH_EMAIL", ""),
        )


    @app.route("/denominations")
    def denominations():
        counts = {name: 0 for name in DENOMINATIONS}
        for (value,) in db.session.query(Church.denomination).all():
            name = value or DEFAULT_DENOMINATION
            if name in counts:
                counts[name] += 1
        return render_template(
            "denominations.html",
            denominations=[(name, counts[name]) for name in DENOMINATIONS],
            total=sum(counts.values()),
        )


app = create_app()

if __name__ == "__main__":
    app.run(debug=True)
