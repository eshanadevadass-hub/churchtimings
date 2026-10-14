import unittest

from app import normalize_db_url


class NormalizeDbUrlTests(unittest.TestCase):
    def test_render_postgres_scheme_uses_psycopg2(self):
        self.assertEqual(
            normalize_db_url("postgres://u:p@host/db"),
            "postgresql+psycopg2://u:p@host/db",
        )

    def test_bare_postgresql_scheme_uses_psycopg2(self):
        self.assertEqual(
            normalize_db_url("postgresql://u:p@host:5432/db"),
            "postgresql+psycopg2://u:p@host:5432/db",
        )

    def test_explicit_driver_is_left_alone(self):
        url = "postgresql+psycopg2://u:p@host/db"
        self.assertEqual(normalize_db_url(url), url)

    def test_sqlite_is_left_alone(self):
        url = "sqlite:///instance/masses.db"
        self.assertEqual(normalize_db_url(url), url)


if __name__ == "__main__":
    unittest.main()
