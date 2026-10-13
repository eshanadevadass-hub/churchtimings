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

## Deployment notes

- Render deploys the `main` branch automatically. Do day-to-day work on `dev`.
- Render's free Postgres database expires 30 days after it is created. Before that happens, create a new database, point `DATABASE_URL` at it, and run `python scripts/import_data.py` against it.
