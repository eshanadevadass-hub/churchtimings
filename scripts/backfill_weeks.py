"""Fill in each timing's `weeks` field from restrictions written in its notes.

Turns notes like "1st & 3rd Sunday only" into weeks="1,3" so the next-Mass
calculation honours them. Only touches timings whose `weeks` is still empty,
so it is safe to re-run.

Usage:
    python scripts/backfill_weeks.py          # show what would change
    python scripts/backfill_weeks.py --apply  # save the changes

Targets the database named by DATABASE_URL (local SQLite if unset).
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import app  # noqa: E402
from models import MassTiming, db  # noqa: E402
from weeks import weeks_from_note  # noqa: E402


def main():
    apply = "--apply" in sys.argv[1:]
    changes = []
    with app.app_context():
        for t in MassTiming.query.all():
            if t.weeks:
                continue
            weeks = weeks_from_note(t.notes)
            if weeks:
                changes.append((t, weeks))

        for t, weeks in sorted(changes, key=lambda c: (c[0].church.name if c[0].church else "", *c[0].sort_key())):
            church = t.church.name if t.church else "(no church)"
            print(f"{church} | {t.day_of_week} {t.time:%H:%M} | weeks={weeks} | {t.notes}")
            if apply:
                t.weeks = weeks

        if apply:
            db.session.commit()
            print(f"\nUpdated {len(changes)} timings.")
        else:
            print(f"\n{len(changes)} timings would be updated. Re-run with --apply to save.")


if __name__ == "__main__":
    main()
