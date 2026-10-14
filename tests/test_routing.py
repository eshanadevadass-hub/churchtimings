import unittest
from unittest import mock

import requests

import routing


def fake_response(payload, status=200):
    resp = mock.Mock()
    resp.status_code = status
    resp.json.return_value = payload
    if status >= 400:
        resp.raise_for_status.side_effect = requests.HTTPError(str(status))
    return resp


ORIGIN = (3.0782, 101.5899)
DESTS = [(3.3686, 101.5659), (2.8176, 101.5184)]


class DrivingDistanceTests(unittest.TestCase):
    def setUp(self):
        routing._cache.clear()

    def test_returns_kilometres_in_destination_order(self):
        payload = {"code": "Ok", "distances": [[45511.8, 61000.0]]}
        with mock.patch("routing.requests.get", return_value=fake_response(payload)) as get:
            result = routing.driving_distances_km(ORIGIN, DESTS)
        self.assertEqual(result, [45.5118, 61.0])
        url = get.call_args.args[0]
        self.assertIn("101.5899,3.0782;101.5659,3.3686;101.5184,2.8176", url)

    def test_unroutable_destination_is_none(self):
        payload = {"code": "Ok", "distances": [[45000.0, None]]}
        with mock.patch("routing.requests.get", return_value=fake_response(payload)):
            self.assertEqual(routing.driving_distances_km(ORIGIN, DESTS), [45.0, None])

    def test_network_failure_returns_none(self):
        with mock.patch("routing.requests.get", side_effect=requests.ConnectionError("down")):
            self.assertIsNone(routing.driving_distances_km(ORIGIN, DESTS))

    def test_http_error_returns_none(self):
        with mock.patch("routing.requests.get", return_value=fake_response({}, status=429)):
            self.assertIsNone(routing.driving_distances_km(ORIGIN, DESTS))

    def test_bad_payload_returns_none(self):
        for payload in ({"code": "NoRoute"}, {"code": "Ok", "distances": [[1.0]]}, {"code": "Ok"}):
            routing._cache.clear()
            with mock.patch("routing.requests.get", return_value=fake_response(payload)):
                self.assertIsNone(routing.driving_distances_km(ORIGIN, DESTS), payload)

    def test_repeat_request_uses_cache(self):
        payload = {"code": "Ok", "distances": [[45000.0, 61000.0]]}
        with mock.patch("routing.requests.get", return_value=fake_response(payload)) as get:
            routing.driving_distances_km(ORIGIN, DESTS)
            routing.driving_distances_km((3.07822, 101.58991), DESTS)  # within ~100 m
        self.assertEqual(get.call_count, 1)

    def test_failures_are_not_cached(self):
        payload = {"code": "Ok", "distances": [[45000.0, 61000.0]]}
        with mock.patch("routing.requests.get", side_effect=requests.Timeout()):
            self.assertIsNone(routing.driving_distances_km(ORIGIN, DESTS))
        with mock.patch("routing.requests.get", return_value=fake_response(payload)):
            self.assertEqual(routing.driving_distances_km(ORIGIN, DESTS), [45.0, 61.0])

    def test_no_destinations_makes_no_request(self):
        with mock.patch("routing.requests.get") as get:
            self.assertIsNone(routing.driving_distances_km(ORIGIN, []))
        get.assert_not_called()


if __name__ == "__main__":
    unittest.main()
