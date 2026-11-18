"""Fill in church websites that a database is missing, from the JSON backup.

Usage:
    python scripts/add_websites.py [input_path] [--apply]

Only ever fills a website that is empty. It never replaces a website that is already
set, never touches any other column, and never adds or removes churches. Churches are
matched by exact name. It talks to the database named by DATABASE_URL (local SQLite if
unset) and does not import the app.

Without --apply it is a dry run: it prints what it would change and changes nothing.
"""
import json
import os
import sys
from pathlib import Path

from sqlalchemy import MetaData, Table, create_engine, select, update

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PATH = ROOT / "data" / "churches.json"
MAX_WEBSITE_LEN = 255


def normalize_db_url(url):
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg2://" + url[len(prefix):]
    return url


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    apply = "--apply" in sys.argv[1:]
    in_path = Path(args[0]) if args else DEFAULT_PATH
    payload = json.loads(in_path.read_text(encoding="utf-8"))
    wanted = {c["name"]: c["website"] for c in payload["churches"] if c.get("website")}

    db_url = os.environ.get("DATABASE_URL")
    if db_url:
        engine = create_engine(normalize_db_url(db_url), pool_pre_ping=True)
        target = engine.url.render_as_string(hide_password=True)
    else:
        db_path = ROOT / "instance" / "masses.db"
        engine = create_engine(f"sqlite:///{db_path}")
        target = f"local SQLite ({db_path})"

    church_t = Table("church", MetaData(), autoload_with=engine)
    with engine.connect() as conn:
        rows = conn.execute(select(church_t.c.id, church_t.c.name, church_t.c.website)).all()

    to_fill = [(r.id, r.name, wanted[r.name]) for r in rows if r.name in wanted and not (r.website or "").strip()]
    already = sum(1 for r in rows if r.name in wanted and (r.website or "").strip())
    too_long = [name for _, name, url in to_fill if len(url) > MAX_WEBSITE_LEN]

    print(f"Database: {target}")
    print(f"It has {len(rows)} churches; the file has websites for {len(wanted)}.")
    print(f"Already have a website (left alone): {already}")
    print(f"Websites to fill in: {len(to_fill)}")
    for _, name, url in to_fill:
        print(f"  + {name}  ->  {url}")
    if too_long:
        sys.exit(f"Too long for the column, nothing written: {too_long}")

    if not apply:
        print("\nDry run only. Nothing was changed. Re-run with --apply to fill them in.")
        return
    if not to_fill:
        print("\nNothing to fill in.")
        return

    with engine.begin() as conn:  # one transaction: all of it or none of it
        for church_id, _, url in to_fill:
            conn.execute(update(church_t).where(church_t.c.id == church_id).values(website=url))
    print(f"\nFilled in {len(to_fill)} websites.")


if __name__ == "__main__":
    main()
