"""Add the Roman Catholic churches in the JSON backup that a database doesn't have yet.

Usage:
    python scripts/add_new_churches.py [input_path] [--apply]

Unlike import_data.py --replace, this only ever INSERTS. It never deletes or edits
anything that is already in the database. A church is "new" when no church with the
same name exists. Anglican churches in the file are skipped.

It talks to the database named by DATABASE_URL (local SQLite if unset) through the
tables as they actually exist there, and does not import the app. So it is safe to run
against a database whose schema is older than the code, such as a live database that
doesn't have the `denomination` column yet: it fills only the columns that exist, and
never adds or changes any.

Without --apply it is a dry run: it prints what it would add and changes nothing.
"""
import json
import math
import os
import sys
from datetime import date, datetime
from pathlib import Path

from sqlalchemy import MetaData, Table, create_engine, func, insert, select

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PATH = ROOT / "data" / "churches.json"

# Postgres enforces these lengths; SQLite does not, so check before writing.
MAX_LEN = {
    "church": {"name": 150, "address": 255, "phone": 50, "website": 255, "denomination": 60},
    "mass_timing": {"mass_type": 100, "language": 50, "notes": 255, "weeks": 20, "day_of_week": 20},
}
NEAR_DUPLICATE_METRES = 150


def normalize_db_url(url):
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg2://" + url[len(prefix):]
    return url


def metres_between(lat1, lng1, lat2, lng2):
    dy = (lat2 - lat1) * 111_320
    dx = (lng2 - lng1) * 111_320 * math.cos(math.radians((lat1 + lat2) / 2))
    return math.hypot(dx, dy)


def too_long(table, row):
    return [
        f"{col} is {len(str(val))} chars (max {limit})"
        for col, limit in MAX_LEN[table].items()
        if (val := row.get(col)) is not None and len(str(val)) > limit
    ]


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    apply = "--apply" in sys.argv[1:]
    in_path = Path(args[0]) if args else DEFAULT_PATH
    payload = json.loads(in_path.read_text(encoding="utf-8"))

    db_url = os.environ.get("DATABASE_URL")
    if db_url:
        engine = create_engine(normalize_db_url(db_url), pool_pre_ping=True)
        target = engine.url.render_as_string(hide_password=True)
    else:
        db_path = ROOT / "instance" / "masses.db"
        engine = create_engine(f"sqlite:///{db_path}")
        target = f"local SQLite ({db_path})"

    meta = MetaData()
    church_t = Table("church", meta, autoload_with=engine)
    timing_t = Table("mass_timing", meta, autoload_with=engine)

    with engine.connect() as conn:
        existing = conn.execute(
            select(church_t.c.name, church_t.c.latitude, church_t.c.longitude)
        ).all()
        existing_names = {r.name for r in existing}
        before_churches = len(existing)
        before_timings = conn.execute(select(func.count()).select_from(timing_t)).scalar()

    print(f"Database: {target}")
    print(f"It has {before_churches} churches and {before_timings} timings.")
    print(f"Columns: church={sorted(church_t.c.keys())}")
    print(f"         mass_timing={sorted(timing_t.c.keys())}\n")

    to_add, skipped_dup, problems = [], [], []
    for entry in payload["churches"]:
        if (entry.get("denomination") or "Roman Catholic") != "Roman Catholic":
            continue
        if entry["name"] in existing_names:
            continue
        near = [
            r.name
            for r in existing
            if metres_between(entry["latitude"], entry["longitude"], r.latitude, r.longitude)
            < NEAR_DUPLICATE_METRES
        ]
        if near:
            skipped_dup.append((entry["name"], near))
            continue
        church_row = {
            "name": entry["name"],
            "address": entry.get("address"),
            "latitude": entry["latitude"],
            "longitude": entry["longitude"],
            "phone": entry.get("phone"),
            "website": entry.get("website"),
            "denomination": "Roman Catholic",
        }
        issues = too_long("church", church_row)
        for t in entry["timings"]:
            issues += too_long("mass_timing", t)
        if issues:
            problems.append((entry["name"], issues))
        to_add.append(entry)

    dropped_cols = [c for c in ("denomination",) if c not in church_t.c]
    if dropped_cols:
        print(f"Note: this database has no church column(s) {dropped_cols}; they are left out.")
    if "weeks" not in timing_t.c and any(
        t.get("weeks") for e in to_add for t in e["timings"]
    ):
        problems.append(("(all)", ["mass_timing.weeks column is missing, so monthly schedules would be lost"]))

    print(f"New Roman Catholic churches to add: {len(to_add)} "
          f"({sum(len(e['timings']) for e in to_add)} timings)")
    for e in to_add:
        print(f"  + {e['name']}  ({len(e['timings'])} timings)")
    if skipped_dup:
        print("\nSkipped as possible duplicates (a church within "
              f"{NEAR_DUPLICATE_METRES} m already exists under another name):")
        for name, near in skipped_dup:
            print(f"  ! {name}  ~  {', '.join(near)}")
    if problems:
        print("\nProblems, nothing will be written:")
        for name, issues in problems:
            print(f"  x {name}: {'; '.join(issues)}")
        sys.exit(1)

    if not apply:
        print("\nDry run only. Nothing was changed. Re-run with --apply to add them.")
        return
    if not to_add:
        print("\nNothing to add.")
        return

    with engine.begin() as conn:  # one transaction: all of it or none of it
        timing_count = 0
        for entry in to_add:
            row = {k: v for k, v in {
                "name": entry["name"],
                "address": entry.get("address"),
                "latitude": entry["latitude"],
                "longitude": entry["longitude"],
                "phone": entry.get("phone"),
                "website": entry.get("website"),
                "denomination": "Roman Catholic",
            }.items() if k in church_t.c}
            church_id = conn.execute(insert(church_t).values(**row)).inserted_primary_key[0]
            for t in entry["timings"]:
                trow = {
                    "church_id": church_id,
                    "day_of_week": t["day_of_week"],
                    "time": datetime.strptime(t["time"], "%H:%M").time(),
                    "mass_type": t["mass_type"],
                    "language": t["language"],
                    "notes": t.get("notes"),
                    "date": date.fromisoformat(t["date"]) if t.get("date") else None,
                    "weeks": t.get("weeks"),
                }
                conn.execute(insert(timing_t).values(**{k: v for k, v in trow.items() if k in timing_t.c}))
                timing_count += 1

    with engine.connect() as conn:
        after_churches = conn.execute(select(func.count()).select_from(church_t)).scalar()
        after_timings = conn.execute(select(func.count()).select_from(timing_t)).scalar()
    print(f"\nAdded {len(to_add)} churches and {timing_count} timings.")
    print(f"Churches {before_churches} -> {after_churches}; timings {before_timings} -> {after_timings}.")


if __name__ == "__main__":
    main()
