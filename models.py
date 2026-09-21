from datetime import date as date_cls

from flask_sqlalchemy import SQLAlchemy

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


class MassTiming(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    day_of_week = db.Column(db.String(20), nullable=False)
    time = db.Column(db.Time, nullable=False)
    mass_type = db.Column(db.String(100), nullable=False, default="Regular Mass")
    language = db.Column(db.String(50), nullable=False, default="English")
    location = db.Column(db.String(120), nullable=True)
    notes = db.Column(db.String(255), nullable=True)
    date = db.Column(db.Date, nullable=True)

    def sort_key(self):
        return (DAYS_OF_WEEK.index(self.day_of_week), self.date or date_cls.min, self.time)
