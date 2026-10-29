"""Export all churches and Mass timings to a JSON backup file.

Usage:
    python scripts/export_data.py [output_path]

Reads from the database named by DATABASE_URL (local SQLite if unset).
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import app  # noqa: E402
from models import Church, MassTiming  # noqa: E402

DEFAULT_PATH = ROOT / "data" / "churches.json"


def timing_sort_key(t):
    return (*t.sort_key(), t.language, t.mass_type, t.notes or "")


def timing_to_dict(t):
    return {
        "day_of_week": t.day_of_week,
        "time": t.time.strftime("%H:%M"),
        "mass_type": t.mass_type,
        "language": t.language,
        "notes": t.notes,
        "date": t.date.isoformat() if t.date else None,
        "weeks": t.weeks,
    }


def main():
    out_path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PATH
    with app.app_context():
        churches = []
        for c in sorted(Church.query.all(), key=lambda c: c.name):
            churches.append(
                {
                    "name": c.name,
                    "address": c.address,
                    "latitude": c.latitude,
                    "longitude": c.longitude,
                    "phone": c.phone,
                    "website": c.website,
                    "denomination": c.denomination or "Roman Catholic",
                    "timings": [timing_to_dict(t) for t in sorted(c.timings, key=timing_sort_key)],
                }
            )
        unassigned = [
            timing_to_dict(t)
            for t in sorted(MassTiming.query.filter(MassTiming.church_id.is_(None)).all(), key=timing_sort_key)
        ]

    payload = {"churches": churches, "unassigned_timings": unassigned}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    timing_count = sum(len(c["timings"]) for c in churches) + len(unassigned)
    print(f"Exported {len(churches)} churches and {timing_count} timings to {out_path}")


if __name__ == "__main__":
    main()
