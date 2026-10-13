import os
import threading
import time

import requests

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = os.environ.get("GEOCODER_USER_AGENT", "MassFinderKL/1.0")

MIN_INTERVAL_SECONDS = 1.0  # Nominatim's usage policy: at most 1 request per second
NOT_FOUND_TTL_SECONDS = 600
MAX_CACHE_ENTRIES = 500


class GeocodeUnavailable(Exception):
    """The geocoding service could not be reached or returned bad data."""


# key -> (coords or None, expiry or None). Found places never expire; "not found" does.
_cache = {}
_lock = threading.Lock()
_last_request_at = 0.0


def _key(query):
    return " ".join(query.casefold().split())


def _cache_get(key):
    entry = _cache.get(key)
    if entry is None:
        return False, None
    coords, expires_at = entry
    if expires_at is not None and time.monotonic() > expires_at:
        del _cache[key]
        return False, None
    return True, coords


def _cache_put(key, coords):
    if key not in _cache and len(_cache) >= MAX_CACHE_ENTRIES:
        del _cache[next(iter(_cache))]
    expires_at = None if coords else time.monotonic() + NOT_FOUND_TTL_SECONDS
    _cache[key] = (coords, expires_at)


def _wait_for_slot():
    global _last_request_at
    wait = MIN_INTERVAL_SECONDS - (time.monotonic() - _last_request_at)
    if wait > 0:
        time.sleep(wait)
    _last_request_at = time.monotonic()


def geocode(query):
    """Return (lat, lng) for a place name, or None if it can't be found.

    Raises GeocodeUnavailable if the service itself fails, so callers can tell
    "no such place" apart from "try again later". Results are cached.
    """
    key = _key(query or "")
    if not key:
        return None

    hit, coords = _cache_get(key)
    if hit:
        return coords

    with _lock:
        hit, coords = _cache_get(key)  # another request may have filled it while we waited
        if hit:
            return coords

        _wait_for_slot()
        try:
            resp = requests.get(
                NOMINATIM_URL,
                params={"q": query, "format": "json", "limit": 1, "countrycodes": "my"},
                headers={"User-Agent": USER_AGENT},
                timeout=5,
            )
            resp.raise_for_status()
            results = resp.json()
        except (requests.RequestException, ValueError) as exc:
            raise GeocodeUnavailable(str(exc)) from exc

        try:
            coords = (float(results[0]["lat"]), float(results[0]["lon"])) if results else None
        except (KeyError, IndexError, ValueError, TypeError):
            coords = None
        _cache_put(key, coords)
        return coords
