"""Driving distances from the user to churches, using an OSRM routing server.

One "table" request returns the road distance from the user to every church
asked about. If the server is slow, down, or answers badly, callers get None
and fall back to the straight-line distance, so a page never fails because
routing did.
"""
import os
import threading
import time

import requests

OSRM_URL = os.environ.get("OSRM_URL", "https://router.project-osrm.org").rstrip("/")
USER_AGENT = os.environ.get("GEOCODER_USER_AGENT", "MassFinderKL/1.0")

TIMEOUT_SECONDS = 4
CACHE_TTL_SECONDS = 3600
MAX_CACHE_ENTRIES = 300
MAX_DESTINATIONS = 90  # the public OSRM server refuses much larger tables

# key -> (distances in km, expiry)
_cache = {}
_lock = threading.Lock()


def _origin_key(origin):
    # About 100 m: a nearby position reuses the same answer.
    return (round(origin[0], 3), round(origin[1], 3))


def driving_distances_km(origin, destinations):
    """Return a list of driving distances in km, one per destination.

    origin and destinations are (lat, lng). An entry is None when no road route
    exists to that destination. The whole result is None if routing is unavailable.
    """
    if not destinations or len(destinations) > MAX_DESTINATIONS:
        return None

    key = (_origin_key(origin), tuple((round(lat, 5), round(lng, 5)) for lat, lng in destinations))
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
        if hit and hit[1] > now:
            return hit[0]

    coords = ";".join(f"{lng},{lat}" for lat, lng in [origin, *destinations])
    try:
        resp = requests.get(
            f"{OSRM_URL}/table/v1/driving/{coords}",
            params={
                "sources": "0",
                "destinations": ";".join(str(i) for i in range(1, len(destinations) + 1)),
                "annotations": "distance",
            },
            headers={"User-Agent": USER_AGENT},
            timeout=TIMEOUT_SECONDS,
        )
        resp.raise_for_status()
        payload = resp.json()
        if payload.get("code") != "Ok":
            return None
        row = payload["distances"][0]
        if len(row) != len(destinations):
            return None
        distances = [None if meters is None else meters / 1000 for meters in row]
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError):
        return None

    with _lock:
        if len(_cache) >= MAX_CACHE_ENTRIES:
            del _cache[next(iter(_cache))]
        _cache[key] = (distances, now + CACHE_TTL_SECONDS)
    return distances
