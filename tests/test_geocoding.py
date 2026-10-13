import sys
import unittest
from pathlib import Path
from unittest import mock

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import geocoding  # noqa: E402


def fake_response(payload):
    resp = mock.Mock()
    resp.raise_for_status.return_value = None
    resp.json.return_value = payload
    return resp


FOUND = [{"lat": "3.1500", "lon": "101.7000"}]


class GeocodeTests(unittest.TestCase):
    def setUp(self):
        geocoding._cache.clear()
        geocoding._last_request_at = 0.0
        patcher = mock.patch.object(geocoding.time, "sleep")
        self.sleep = patcher.start()
        self.addCleanup(patcher.stop)

    @mock.patch.object(geocoding.requests, "get")
    def test_found_place_is_cached(self, get):
        get.return_value = fake_response(FOUND)
        self.assertEqual(geocoding.geocode("Kuantan"), (3.15, 101.7))
        self.assertEqual(geocoding.geocode("Kuantan"), (3.15, 101.7))
        self.assertEqual(get.call_count, 1)

    @mock.patch.object(geocoding.requests, "get")
    def test_cache_key_ignores_case_and_spacing(self, get):
        get.return_value = fake_response(FOUND)
        geocoding.geocode("Petaling   Jaya")
        geocoding.geocode("  petaling jaya ")
        self.assertEqual(get.call_count, 1)

    @mock.patch.object(geocoding.requests, "get")
    def test_not_found_returns_none_and_is_cached(self, get):
        get.return_value = fake_response([])
        self.assertIsNone(geocoding.geocode("Atlantis"))
        self.assertIsNone(geocoding.geocode("Atlantis"))
        self.assertEqual(get.call_count, 1)

    @mock.patch.object(geocoding.requests, "get")
    def test_not_found_is_retried_after_it_expires(self, get):
        get.return_value = fake_response([])
        geocoding.geocode("Atlantis")
        key = geocoding._key("Atlantis")
        geocoding._cache[key] = (None, geocoding.time.monotonic() - 1)
        geocoding.geocode("Atlantis")
        self.assertEqual(get.call_count, 2)

    @mock.patch.object(geocoding.requests, "get")
    def test_service_failure_raises_and_is_not_cached(self, get):
        get.side_effect = requests.ConnectionError("down")
        with self.assertRaises(geocoding.GeocodeUnavailable):
            geocoding.geocode("Kuantan")
        get.side_effect = None
        get.return_value = fake_response(FOUND)
        self.assertEqual(geocoding.geocode("Kuantan"), (3.15, 101.7))

    @mock.patch.object(geocoding.requests, "get")
    def test_bad_json_counts_as_unavailable(self, get):
        resp = fake_response(None)
        resp.json.side_effect = ValueError("not json")
        get.return_value = resp
        with self.assertRaises(geocoding.GeocodeUnavailable):
            geocoding.geocode("Kuantan")

    @mock.patch.object(geocoding.requests, "get")
    def test_malformed_result_is_treated_as_not_found(self, get):
        get.return_value = fake_response([{"unexpected": "shape"}])
        self.assertIsNone(geocoding.geocode("Kuantan"))

    @mock.patch.object(geocoding.requests, "get")
    def test_blank_query_makes_no_request(self, get):
        self.assertIsNone(geocoding.geocode("   "))
        self.assertIsNone(geocoding.geocode(None))
        get.assert_not_called()

    @mock.patch.object(geocoding.requests, "get")
    def test_back_to_back_lookups_are_throttled(self, get):
        get.return_value = fake_response(FOUND)
        geocoding.geocode("Kuantan")
        geocoding.geocode("Seremban")
        self.sleep.assert_called()
        self.assertGreater(self.sleep.call_args[0][0], 0)

    @mock.patch.object(geocoding.requests, "get")
    def test_cache_size_is_bounded(self, get):
        get.return_value = fake_response(FOUND)
        with mock.patch.object(geocoding, "MAX_CACHE_ENTRIES", 2):
            for name in ("a", "b", "c"):
                geocoding.geocode(name)
        self.assertEqual(len(geocoding._cache), 2)
        self.assertNotIn("a", geocoding._cache)


if __name__ == "__main__":
    unittest.main()
