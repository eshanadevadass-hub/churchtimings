"""Restore churches and Mass timings from a JSON backup made by export_data.py.

Usage:
    python scripts/import_data.py [input_path] [--replace]

Writes to the database named by DATABASE_URL (local SQLite if unset).
Refuses to touch a database that already has data unless --replace is given,
in which case existing churches and timings are deleted first.
"""
import json
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import app  # noqa: E402
from models import Church, MassTiming, db  # noqa: E402

DEFAULT_PATH = ROOT / "data" / "churches.json"


def make_timing(data, church_id):
    return MassTiming(
        church_id=church_id,
        day_of_week=data["day_of_week"],
        time=datetime.strptime(data["time"], "%H:%M").time(),
        mass_type=data["mass_type"],
        language=data["language"],
        notes=data.get("notes"),
        date=date.fromisoformat(data["date"]) if data.get("date") else None,
        weeks=data.get("weeks"),
    )


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    replace = "--replace" in sys.argv[1:]
    in_path = Path(args[0]) if args else DEFAULT_PATH
    payload = json.loads(in_path.read_text(encoding="utf-8"))

    with app.app_context():
        has_data = Church.query.count() or MassTiming.query.count()
        if has_data and not replace:
            sys.exit("Database already has data. Re-run with --replace to overwrite it.")
        if replace:
            MassTiming.query.delete()
            Church.query.delete()
            db.session.commit()

        timing_count = 0
        for entry in payload["churches"]:
            church = Church(
                name=entry["name"],
                address=entry.get("address"),
                latitude=entry["latitude"],
                longitude=entry["longitude"],
                phone=entry.get("phone"),
                website=entry.get("website"),
                denomination=entry.get("denomination") or "Roman Catholic",
            )
            db.session.add(church)
            db.session.flush()
            for t in entry["timings"]:
                db.session.add(make_timing(t, church.id))
                timing_count += 1
        for t in payload.get("unassigned_timings", []):
            db.session.add(make_timing(t, None))
            timing_count += 1
        db.session.commit()

    print(f"Imported {len(payload['churches'])} churches and {timing_count} timings from {in_path}")


if __name__ == "__main__":
    main()
