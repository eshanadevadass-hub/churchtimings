import re
import unittest

from sqlalchemy import create_engine, inspect, text

import app as app_module
from app import DENOMINATIONS, app


def cards(html):
    return html.count('class="church-card"')


class DenominationsPageTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_lists_roman_catholic_and_anglican_only(self):
        self.assertEqual(DENOMINATIONS, ["Roman Catholic", "Anglican"])
        html = self.client.get("/denominations").get_data(as_text=True)
        for name in DENOMINATIONS:
            self.assertIn(f"<h2>{name}</h2>", html)

    def test_anglican_is_empty_for_now(self):
        html = self.client.get("/denominations").get_data(as_text=True)
        self.assertIn("No churches added yet", html)
        self.assertIn("Coming soon", html)

    def test_header_has_the_tab(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn('href="/denominations"', html)
        self.assertIn(">Denominations</a>", html)


class DenominationFilterTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_roman_catholic_shows_every_existing_church(self):
        everything = cards(self.client.get("/?all=1").get_data(as_text=True))
        catholic = cards(self.client.get("/?all=1&denomination=Roman+Catholic").get_data(as_text=True))
        self.assertGreater(everything, 0)
        self.assertEqual(catholic, everything)

    def test_anglican_shows_no_churches_and_says_so(self):
        html = self.client.get("/?all=1&denomination=Anglican").get_data(as_text=True)
        self.assertEqual(cards(html), 0)
        self.assertIn("No Anglican churches have been added yet", html)
        self.assertIn("Show all denominations", html)

    def test_unknown_denomination_is_ignored(self):
        everything = cards(self.client.get("/?all=1").get_data(as_text=True))
        resp = self.client.get("/?all=1&denomination=Nonsense")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(cards(resp.get_data(as_text=True)), everything)

    def test_denomination_survives_forms_and_links(self):
        html = self.client.get("/?denomination=Roman+Catholic&lat=3.08&lng=101.59").get_data(as_text=True)
        self.assertGreaterEqual(len(re.findall(r'name="denomination" value="Roman Catholic"', html)), 2)
        self.assertIn("denomination=Roman+Catholic", html)


class SchemaUpgradeTests(unittest.TestCase):
    """An old database (no denomination column) is upgraded and its churches become Roman Catholic."""

    def test_old_database_gets_the_column_and_default(self):
        engine = create_engine("sqlite://")
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE church (id INTEGER PRIMARY KEY, name TEXT, latitude FLOAT, longitude FLOAT)"))
            conn.execute(text("CREATE TABLE mass_timing (id INTEGER PRIMARY KEY, church_id INTEGER)"))
            conn.execute(text("INSERT INTO church (id, name, latitude, longitude) VALUES (1, 'Old church', 3.1, 101.6)"))
        fake_db = type("FakeDb", (), {"engine": engine})
        original = app_module.db
        app_module.db = fake_db
        try:
            app_module.ensure_schema()
            app_module.ensure_schema()  # running twice must be harmless
        finally:
            app_module.db = original
        cols = {c["name"] for c in inspect(engine).get_columns("church")}
        self.assertIn("denomination", cols)
        with engine.connect() as conn:
            self.assertEqual(conn.execute(text("SELECT denomination FROM church")).scalar(), "Roman Catholic")


if __name__ == "__main__":
    unittest.main()
