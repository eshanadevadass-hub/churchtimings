import os
import re
from datetime import datetime
from functools import wraps

from flask import Flask, render_template, request, redirect, url_for, session, flash

from geo import haversine_km
from geocoding import geocode
from models import db, MassTiming, Church, DAYS_OF_WEEK
from scheduling import next_mass, now_local, format_relative

CHURCH = {
    "name": os.environ.get("CHURCH_NAME", "Cathedral of St. John the Evangelist"),
    "address": os.environ.get("CHURCH_ADDRESS", "Kuala Lumpur, Malaysia"),
    "phone": os.environ.get("CHURCH_PHONE", ""),
    "email": os.environ.get("CHURCH_EMAIL", ""),
}

LANGUAGES = ["English", "Tamil", "Mandarin", "Bahasa Malaysia", "Burmese", "Tagalog", "Other"]
WHEN_OPTIONS = ["today", "any"] + DAYS_OF_WEEK

AREA_PATTERN = re.compile(r"\b\d{5}\s+([A-Za-z][A-Za-z .]*?)(?:,|$)")


def known_areas():
    areas = set()
    for (address,) in db.session.query(Church.address).filter(Church.address.isnot(None)):
        match = AREA_PATTERN.search(address)
        if match:
            areas.add(match.group(1).strip())
    return sorted(areas)


def create_app():
    app = Flask(__name__, instance_relative_config=True)
    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-secret-change-me")
    os.makedirs(app.instance_path, exist_ok=True)
    db_path = os.path.join(app.instance_path, "masses.db")
    db_url = os.environ.get("DATABASE_URL", f"sqlite:///{db_path}")
    if db_url.startswith("postgres://"):
        db_url = db_url.replace("postgres://", "postgresql://", 1)
    app.config["SQLALCHEMY_DATABASE_URI"] = db_url
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    db.init_app(app)
    with app.app_context():
        db.create_all()

    register_routes(app)
    return app


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("is_admin"):
            return redirect(url_for("admin_login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


def register_routes(app):
    @app.route("/timings")
    def index():
        day = request.args.get("day", "").strip()
        language = request.args.get("language", "").strip()
        church_id = request.args.get("church_id", "").strip()

        query = MassTiming.query
        if day:
            query = query.filter(MassTiming.day_of_week == day)
        if language:
            query = query.filter(MassTiming.language == language)
        if church_id:
            query = query.filter(MassTiming.church_id == int(church_id))

        timings = sorted(query.all(), key=lambda t: t.sort_key())

        grouped = {}
        for t in timings:
            grouped.setdefault(t.day_of_week, []).append(t)
        ordered_grouped = [(d, grouped[d]) for d in DAYS_OF_WEEK if d in grouped]

        return render_template(
            "index.html",
            church=CHURCH,
            days=DAYS_OF_WEEK,
            languages=LANGUAGES,
            churches=Church.query.order_by(Church.name).all(),
            grouped=ordered_grouped,
            selected_day=day,
            selected_language=language,
            selected_church_id=church_id,
            has_filters=bool(day or language or church_id),
            result_count=len(timings),
        )

    @app.route("/")
    def nearby():
        lat = request.args.get("lat", type=float)
        lng = request.args.get("lng", type=float)
        place_query = request.args.get("q", "").strip()
        show_all = request.args.get("all") == "1"
        language = request.args.get("language", "").strip()
        when = request.args.get("when", "any").strip()
        if when not in WHEN_OPTIONS:
            when = "any"

        geocode_error = None
        if lat is None and lng is None and place_query:
            coords = geocode(place_query)
            if coords:
                lat, lng = coords
            else:
                geocode_error = "Couldn't find that place. Try a nearby town or postcode instead."

        has_location = lat is not None and lng is not None

        now = now_local()
        churches = Church.query.order_by(Church.name).all()
        results = []
        for c in churches:
            distance = haversine_km(lat, lng, c.latitude, c.longitude) if has_location else None
            next_at, next_timing = next_mass(c.timings, now, language=language or None, when=when)
            results.append(
                {
                    "church": c,
                    "distance_km": distance,
                    "next_at": next_at,
                    "next_timing": next_timing,
                    "next_label": format_relative(next_at, now),
                    "countdown_iso": next_at.isoformat() if next_at else None,
                }
            )
        results = [r for r in results if r["next_timing"] is not None]
        if has_location:
            results.sort(key=lambda r: r["distance_km"])
        total_count = len(results)
        if has_location and not show_all:
            results = results[:3]

        return render_template(
            "nearby.html",
            church=CHURCH,
            results=results,
            has_location=has_location,
            show_all=show_all,
            total_count=total_count,
            lat=lat,
            lng=lng,
            place_query=place_query,
            geocode_error=geocode_error,
            areas=known_areas(),
            languages=LANGUAGES,
            days=DAYS_OF_WEEK,
            selected_language=language,
            selected_when=when,
            schedules_updated=os.environ.get("SCHEDULES_UPDATED_LABEL", datetime.now().strftime("%B %Y")),
            feedback_email=os.environ.get("FEEDBACK_EMAIL") or os.environ.get("CHURCH_EMAIL", ""),
        )

    @app.route("/admin/login", methods=["GET", "POST"])
    def admin_login():
        if request.method == "POST":
            password = request.form.get("password", "")
            expected = os.environ.get("ADMIN_PASSWORD", "changeme")
            if password == expected:
                session["is_admin"] = True
                next_url = request.args.get("next") or url_for("admin_list")
                return redirect(next_url)
            flash("Incorrect password.", "error")
        return render_template("admin_login.html", church=CHURCH)

    @app.route("/admin/logout")
    def admin_logout():
        session.pop("is_admin", None)
        return redirect(url_for("nearby"))

    @app.route("/admin")
    @admin_required
    def admin_list():
        timings = sorted(MassTiming.query.all(), key=lambda t: t.sort_key())
        return render_template("admin_list.html", timings=timings, church=CHURCH)

    @app.route("/admin/add", methods=["GET", "POST"])
    @admin_required
    def admin_add():
        if request.method == "POST":
            _save_timing(MassTiming())
            return redirect(url_for("admin_list"))
        return render_template(
            "admin_form.html",
            timing=None,
            days=DAYS_OF_WEEK,
            languages=LANGUAGES,
            churches=Church.query.order_by(Church.name).all(),
            church=CHURCH,
        )

    @app.route("/admin/edit/<int:timing_id>", methods=["GET", "POST"])
    @admin_required
    def admin_edit(timing_id):
        timing = MassTiming.query.get_or_404(timing_id)
        if request.method == "POST":
            _save_timing(timing)
            return redirect(url_for("admin_list"))
        return render_template(
            "admin_form.html",
            timing=timing,
            days=DAYS_OF_WEEK,
            languages=LANGUAGES,
            churches=Church.query.order_by(Church.name).all(),
            church=CHURCH,
        )

    @app.route("/admin/delete/<int:timing_id>", methods=["POST"])
    @admin_required
    def admin_delete(timing_id):
        timing = MassTiming.query.get_or_404(timing_id)
        db.session.delete(timing)
        db.session.commit()
        return redirect(url_for("admin_list"))

    @app.route("/admin/churches")
    @admin_required
    def admin_church_list():
        churches = Church.query.order_by(Church.name).all()
        return render_template("admin_church_list.html", churches=churches, church=CHURCH)

    @app.route("/admin/churches/add", methods=["GET", "POST"])
    @admin_required
    def admin_church_add():
        if request.method == "POST":
            _save_church(Church())
            return redirect(url_for("admin_church_list"))
        return render_template("admin_church_form.html", church_record=None, church=CHURCH)

    @app.route("/admin/churches/edit/<int:church_id>", methods=["GET", "POST"])
    @admin_required
    def admin_church_edit(church_id):
        church_record = Church.query.get_or_404(church_id)
        if request.method == "POST":
            _save_church(church_record)
            return redirect(url_for("admin_church_list"))
        return render_template("admin_church_form.html", church_record=church_record, church=CHURCH)

    @app.route("/admin/churches/delete/<int:church_id>", methods=["POST"])
    @admin_required
    def admin_church_delete(church_id):
        church_record = Church.query.get_or_404(church_id)
        db.session.delete(church_record)
        db.session.commit()
        return redirect(url_for("admin_church_list"))


def _save_timing(timing: MassTiming):
    timing.day_of_week = request.form["day_of_week"]
    timing.time = datetime.strptime(request.form["time"], "%H:%M").time()
    timing.mass_type = request.form.get("mass_type", "Regular Mass").strip() or "Regular Mass"
    timing.language = request.form.get("language", "English").strip() or "English"
    church_id = request.form.get("church_id", "").strip()
    timing.church_id = int(church_id) if church_id else None
    timing.notes = request.form.get("notes", "").strip() or None
    date_str = request.form.get("date", "").strip()
    timing.date = datetime.strptime(date_str, "%Y-%m-%d").date() if date_str else None
    db.session.add(timing)
    db.session.commit()


def _save_church(church_record: Church):
    church_record.name = request.form["name"].strip()
    church_record.address = request.form.get("address", "").strip() or None
    church_record.latitude = float(request.form["latitude"])
    church_record.longitude = float(request.form["longitude"])
    church_record.phone = request.form.get("phone", "").strip() or None
    church_record.website = request.form.get("website", "").strip() or None
    db.session.add(church_record)
    db.session.commit()


app = create_app()

if __name__ == "__main__":
    app.run(debug=True)
