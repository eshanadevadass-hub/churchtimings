import os
from datetime import datetime
from functools import wraps

from flask import Flask, render_template, request, redirect, url_for, session, flash

from models import db, MassTiming, DAYS_OF_WEEK

CHURCH = {
    "name": os.environ.get("CHURCH_NAME", "St. Mary's Church"),
    "address": os.environ.get("CHURCH_ADDRESS", "123 Main Street, Your City"),
    "phone": os.environ.get("CHURCH_PHONE", ""),
    "email": os.environ.get("CHURCH_EMAIL", ""),
}

LANGUAGES = ["English", "Tamil", "Mandarin", "Bahasa Malaysia", "Other"]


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
    @app.route("/debug/dbinfo")
    def debug_dbinfo():
        return {
            "dialect": db.engine.dialect.name,
            "has_database_url_env": bool(os.environ.get("DATABASE_URL")),
            "timing_count": MassTiming.query.count(),
        }

    @app.route("/")
    def index():
        day = request.args.get("day", "").strip()
        language = request.args.get("language", "").strip()
        query_text = request.args.get("q", "").strip()

        query = MassTiming.query
        if day:
            query = query.filter(MassTiming.day_of_week == day)
        if language:
            query = query.filter(MassTiming.language == language)
        if query_text:
            like = f"%{query_text}%"
            query = query.filter(
                db.or_(
                    MassTiming.mass_type.ilike(like),
                    MassTiming.notes.ilike(like),
                    MassTiming.location.ilike(like),
                )
            )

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
            grouped=ordered_grouped,
            selected_day=day,
            selected_language=language,
            query_text=query_text,
            has_filters=bool(day or language or query_text),
            result_count=len(timings),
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
        return redirect(url_for("index"))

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
            "admin_form.html", timing=None, days=DAYS_OF_WEEK, languages=LANGUAGES, church=CHURCH
        )

    @app.route("/admin/edit/<int:timing_id>", methods=["GET", "POST"])
    @admin_required
    def admin_edit(timing_id):
        timing = MassTiming.query.get_or_404(timing_id)
        if request.method == "POST":
            _save_timing(timing)
            return redirect(url_for("admin_list"))
        return render_template(
            "admin_form.html", timing=timing, days=DAYS_OF_WEEK, languages=LANGUAGES, church=CHURCH
        )

    @app.route("/admin/delete/<int:timing_id>", methods=["POST"])
    @admin_required
    def admin_delete(timing_id):
        timing = MassTiming.query.get_or_404(timing_id)
        db.session.delete(timing)
        db.session.commit()
        return redirect(url_for("admin_list"))


def _save_timing(timing: MassTiming):
    timing.day_of_week = request.form["day_of_week"]
    timing.time = datetime.strptime(request.form["time"], "%H:%M").time()
    timing.mass_type = request.form.get("mass_type", "Regular Mass").strip() or "Regular Mass"
    timing.language = request.form.get("language", "English").strip() or "English"
    timing.location = request.form.get("location", "").strip() or None
    timing.notes = request.form.get("notes", "").strip() or None
    date_str = request.form.get("date", "").strip()
    timing.date = datetime.strptime(date_str, "%Y-%m-%d").date() if date_str else None
    db.session.add(timing)
    db.session.commit()


app = create_app()

if __name__ == "__main__":
    app.run(debug=True)
