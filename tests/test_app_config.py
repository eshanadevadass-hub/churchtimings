import unittest

from app import app


class DatabaseResilienceTests(unittest.TestCase):
    def test_connections_are_checked_before_use(self):
        options = app.config["SQLALCHEMY_ENGINE_OPTIONS"]
        self.assertTrue(options["pool_pre_ping"])
        self.assertLessEqual(options["pool_recycle"], 300)


class HomePageRobustnessTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_bad_church_id_does_not_crash(self):
        for value in ("abc", "1.5", "-1", "999999", " "):
            resp = self.client.get("/", query_string={"church_id": value})
            self.assertEqual(resp.status_code, 200, value)

    def test_bad_numbers_do_not_crash(self):
        resp = self.client.get("/", query_string={"lat": "x", "lng": "y", "acc": "z", "ulat": "q"})
        self.assertEqual(resp.status_code, 200)


if __name__ == "__main__":
    unittest.main()
