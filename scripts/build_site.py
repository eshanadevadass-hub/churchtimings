r"""Build the static (GitHub Pages) version of Church Finder into _site/.

The static site needs no server or database: the browser loads churches.json and does the
searching itself (see site/app.js). This script just puts the pieces in one folder:

    site/index.html, site/app.js   -> _site/
    static/style.css               -> _site/style.css   (shared with the Flask app)
    data/churches.json             -> _site/churches.json
    config.json                    <- SCHEDULES_UPDATED_LABEL and FEEDBACK_EMAIL (or CHURCH_EMAIL)

Run:  venv\Scripts\python.exe scripts\build_site.py
Then preview:  venv\Scripts\python.exe -m http.server 8000 --directory _site
"""
import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "_site"


def build(out=OUT):
    data = json.loads((ROOT / "data" / "churches.json").read_text(encoding="utf-8"))
    churches = data.get("churches") or []
    if not churches:
        raise SystemExit("data/churches.json has no churches; refusing to build an empty site.")
    for c in churches:
        for field in ("name", "latitude", "longitude", "timings"):
            if c.get(field) in (None, ""):
                raise SystemExit(f"Church {c.get('name')!r} is missing {field}.")

    # Empty the folder rather than deleting it: synced folders (OneDrive) can refuse to
    # remove the folder itself.
    out.mkdir(parents=True, exist_ok=True)
    for item in out.iterdir():
        shutil.rmtree(item) if item.is_dir() else item.unlink()
    for name in ("index.html", "app.js"):
        shutil.copy2(ROOT / "site" / name, out / name)
    shutil.copy2(ROOT / "static" / "style.css", out / "style.css")
    # Only what the page needs: drop the unassigned timings and pretty-printing.
    (out / "churches.json").write_text(
        json.dumps({"churches": churches}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    config = {
        "schedulesUpdated": os.environ.get("SCHEDULES_UPDATED_LABEL") or datetime.now().strftime("%B %Y"),
        "feedbackEmail": os.environ.get("FEEDBACK_EMAIL") or os.environ.get("CHURCH_EMAIL") or "",
    }
    (out / "config.json").write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")  # serve files as they are
    return len(churches)


if __name__ == "__main__":
    count = build()
    sys.stdout.write(f"Built {OUT} with {count} churches.\n")
