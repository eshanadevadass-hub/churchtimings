# churchtimings

Mass Finder: a Flask app for finding Catholic Mass times near you (Archdiocese of Kuala Lumpur).

## Run locally

```bash
venv/Scripts/python.exe app.py
```

Opens at http://localhost:5000 using a local SQLite file (`instance/masses.db`), separate from the live database.

## Tests

```bash
venv/Scripts/python.exe -m unittest discover tests
```

## Area search

Typing an area uses, in order: towns already in church addresses (instant, no network), a cached result, then OpenStreetMap Nominatim (throttled to 1 request/second, results cached). If Nominatim is down the page says so instead of reporting "place not found". Set `GEOCODER_USER_AGENT` to identify your site to Nominatim (e.g. include a contact email); if traffic grows beyond their usage policy, swap in a paid geocoder inside `geocoding.py`.

## Distances

Distances are road distances, from the user's own position (never from the centre of a searched area). They come from the public OSRM routing server (`routing.py`), one request per page covering the churches shown, cached for an hour per ~100 m of position. If it is slow or down the page shows the straight-line distance instead, labelled "in a straight line". Set `OSRM_URL` to use your own OSRM server; the public one has fair-use limits, so replace it if traffic grows.

## Monthly schedules ("1st Sunday only")

Each timing has an optional `weeks` field (a `weeks` value such as `"1,3"` in `data/churches.json`). Empty means every week; `1,3` means the 1st and 3rd occurrence of that weekday in a month. The "next Mass" calculation honours it, so a 1st-Sunday Mass is not offered on the 3rd Sunday.

The column is added to an existing database automatically on startup (`ensure_schema()` in `app.py`). To fill it in from restrictions already written in notes (e.g. "1st & 3rd Sunday only"):

```bash
python scripts/backfill_weeks.py          # preview
python scripts/backfill_weeks.py --apply  # save
```

Public holidays are not modelled; notes such as "8:00 am on public holidays" are shown as text only.

## Data backup and restore

All churches and Mass timings are backed up in `data/churches.json`.

Refresh the backup from a database (set `DATABASE_URL` to back up the live one; unset uses local SQLite):

```bash
python scripts/export_data.py
```

Restore into an empty database (refuses to overwrite unless `--replace` is given):

```bash
python scripts/import_data.py
python scripts/import_data.py --replace
```

Re-export and commit `data/churches.json` after any meaningful data change, so the repo always holds a current copy.

## Updating churches and Mass times

There is no admin page. To change data:

1. Edit `data/churches.json` (add or change a church, or its `timings`).
2. Test locally: `python scripts/import_data.py --replace` (loads it into local SQLite), then run the app.
3. Commit the change on `dev`. When released to `main`, apply it to the live database deliberately by running `python scripts/import_data.py --replace` with `DATABASE_URL` pointing at it. This replaces all live data with the file's contents.

### Adding new churches to a live database without wiping it

`import_data.py --replace` replaces everything. To add only the churches that a database doesn't have yet (matching by name, never deleting or editing anything), use:

```bash
python scripts/add_new_churches.py          # dry run: lists what it would add
python scripts/add_new_churches.py --apply  # adds them in one transaction
```

Set `DATABASE_URL` first to target the live database. The script reads the table columns as they are, so it works on a database that doesn't have the newest columns and doesn't alter its schema. It stops if a church is within 150 m of an existing one under another name, or if a value is too long for its column.

## Deployment notes

- Render deploys the `main` branch automatically. Do day-to-day work on `dev`.
- The environment variables `ADMIN_PASSWORD`, `SECRET_KEY` and `CHURCH_NAME` are no longer used and can be removed from Render. `DATABASE_URL` is still required.
- Render's free Postgres database expires 30 days after it is created. Before that happens, create a new database, point `DATABASE_URL` at it, and run `python scripts/import_data.py` against it.

## Static version for GitHub Pages (in progress)

`site/` holds a version of Church Finder that needs no server or database: the browser loads
`churches.json` and does the searching itself (next Mass, filters, Show more, Distance, area search).
Driving distances come straight from the public OSRM server and place search from OpenStreetMap
Nominatim, both called from the visitor's browser. Page links work the same as the Flask app's
(`?lat=&lng=`, `?q=`, `&language=`, `&when=`, `&church_name=`, `&more=1`, `&radius=`).

Build and preview locally:

```
venv\Scripts\python.exe scripts\build_site.py
venv\Scripts\python.exe -m http.server 8000 --directory _site
```

Then open http://localhost:8000. The build copies `site/`, `static/style.css` and `data/churches.json`
into `_site/` (not committed). On GitHub Pages, editing `data/churches.json` and pushing is all it
takes to update the site; there are no database scripts to run.

Publishing: `.github/workflows/pages.yml` builds and publishes on every push to `main`, once
GitHub Pages is switched on (Settings -> Pages -> Source: GitHub Actions). Optional repository
variables: `SCHEDULES_UPDATED_LABEL` and `FEEDBACK_EMAIL`. `tests/test_static_site.py` checks that the
static site's settings (languages, distances, result counts) still match the Flask app's.
