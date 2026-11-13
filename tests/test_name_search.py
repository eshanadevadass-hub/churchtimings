import unittest
from types import SimpleNamespace

from app import app, matches_name_query, search_key
from models import Church


def church(name, address=None):
    return SimpleNamespace(name=name, address=address)


class MatchesNameQueryTests(unittest.TestCase):
    def test_ignores_case_and_punctuation(self):
        c = church("St. Joseph's Cathedral, Kuching")
        for query in ("st josephs", "ST. JOSEPH'S", "joseph", "cathedral kuching"):
            self.assertTrue(matches_name_query(c, query), query)

    def test_every_word_must_match(self):
        c = church("Church of St. Peter, Mersing")
        self.assertTrue(matches_name_query(c, "peter mersing"))
        self.assertFalse(matches_name_query(c, "peter kuching"))

    def test_words_can_be_in_any_order(self):
        self.assertTrue(matches_name_query(church("Church of St. Peter, Mersing"), "mersing peter"))

    def test_matches_the_town_in_the_address(self):
        c = church("Church of the Sacred Heart", "Jalan Gereja, 31900 Kampar, Perak")
        self.assertTrue(matches_name_query(c, "kampar"))

    def test_missing_address_is_fine(self):
        self.assertFalse(matches_name_query(church("Church of St. Peter"), "mersing"))

    def test_blank_query_matches_everything(self):
        self.assertTrue(matches_name_query(church("Any Church"), "  "))

    def test_search_key_collapses_spaces_and_punctuation(self):
        self.assertEqual(search_key("  St.  Joseph's,  Kuching "), "st josephs kuching")


class NameSearchPageTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_page_offers_a_name_box_with_suggestions(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn('name="church_name"', html)
        self.assertIn('id="church-listbox"', html)
        self.assertIn('role="option"', html)
        self.assertNotIn("church-name-list", html)

    def test_name_box_replaces_the_church_dropdown(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertNotIn('id="church-select"', html)
        self.assertEqual(html.count('name="church_name"'), 1)

    def test_picking_a_full_name_gives_just_that_church(self):
        with app.app_context():
            name = Church.query.order_by(Church.id).first().name
        html = self.client.get("/", query_string={"church_name": name}).get_data(as_text=True)
        self.assertIn("1 matching church<", html)

    def test_typed_name_is_kept_in_the_box(self):
        html = self.client.get("/", query_string={"church_name": "zzz nothing"}).get_data(as_text=True)
        self.assertIn('value="zzz nothing"', html)
        self.assertIn("No churches match your filters.", html)

    def test_odd_input_does_not_crash(self):
        for value in ("", " ", "'", "<script>", "%", "a" * 500):
            resp = self.client.get("/", query_string={"church_name": value})
            self.assertEqual(resp.status_code, 200, value)

    def test_typing_narrows_the_results(self):
        with app.app_context():
            total = Church.query.count()
            target = Church.query.order_by(Church.id).first()
            word = target.name.split(",")[-1].strip().split()[-1]
            expected = sum(1 for c in Church.query.all() if matches_name_query(c, word))
        self.assertGreater(total, 0)
        html = self.client.get("/", query_string={"church_name": word}).get_data(as_text=True)
        self.assertIn(f"{expected} matching church", html)

    def test_works_together_with_the_dropdown_filters(self):
        resp = self.client.get(
            "/", query_string={"church_name": "church", "language": "English", "when": "any", "denomination": "Roman Catholic"}
        )
        self.assertEqual(resp.status_code, 200)


if __name__ == "__main__":
    unittest.main()
