from datetime import date as date_cls

from flask_sqlalchemy import SQLAlchemy

from weeks import format_weeks

db = SQLAlchemy()

DAYS_OF_WEEK = [
    "Sunday",
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
]


class Church(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False, unique=True)
    address = db.Column(db.String(255), nullable=True)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    phone = db.Column(db.String(50), nullable=True)
    website = db.Column(db.String(255), nullable=True)
    denomination = db.Column(db.String(60), nullable=True, default="Roman Catholic")

    timings = db.relationship("MassTiming", backref="church", lazy=True)


class MassTiming(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    church_id = db.Column(db.Integer, db.ForeignKey("church.id"), nullable=True)
    day_of_week = db.Column(db.String(20), nullable=False)
    time = db.Column(db.Time, nullable=False)
    mass_type = db.Column(db.String(100), nullable=False, default="Regular Mass")
    language = db.Column(db.String(50), nullable=False, default="English")
    notes = db.Column(db.String(255), nullable=True)
    date = db.Column(db.Date, nullable=True)
    # Comma-separated weeks of the month this happens on, e.g. "1,3". None = every week.
    weeks = db.Column(db.String(20), nullable=True)

    @property
    def weeks_label(self):
        return format_weeks(self.weeks)

    def sort_key(self):
        return (DAYS_OF_WEEK.index(self.day_of_week), self.date or date_cls.min, self.time)
