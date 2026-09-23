import requests

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"


def geocode(query):
    query = (query or "").strip()
    if not query:
        return None
    try:
        resp = requests.get(
            NOMINATIM_URL,
            params={"q": query, "format": "json", "limit": 1, "countrycodes": "my"},
            headers={"User-Agent": "MassFinderKL/1.0"},
            timeout=5,
        )
        resp.raise_for_status()
        results = resp.json()
    except (requests.RequestException, ValueError):
        return None
    if not results:
        return None
    try:
        return float(results[0]["lat"]), float(results[0]["lon"])
    except (KeyError, ValueError, TypeError):
        return None
