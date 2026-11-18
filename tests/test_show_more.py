import re
import unittest
from unittest import mock

from app import MORE_COUNT, TOP_COUNT, app

KL = {"lat": "3.139", "lng": "101.687"}


def cards(html):
    return len(re.findall(r'<section class="church-card"', html))


class ShowMoreTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        patcher = mock.patch("app.driving_distances_km", return_value=None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def get(self, **params):
        return self.client.get("/", query_string=params).get_data(as_text=True)

    def test_counts(self):
        self.assertEqual((TOP_COUNT, MORE_COUNT), (3, 10))

    def test_no_location_lists_every_church_with_no_button(self):
        html = self.get()
        self.assertGreater(cards(html), MORE_COUNT)
        self.assertNotIn("Show more", html)
        self.assertNotIn("Show top 3", html)

    def test_location_shows_the_closest_three_and_a_show_more_button(self):
        html = self.get(**KL)
        self.assertEqual(cards(html), 3)
        self.assertIn("3 closest churches", html)
        self.assertIn("Show more", html)
        self.assertNotIn("Show top 3", html)

    def test_show_more_gives_the_closest_ten_starting_with_the_same_three(self):
        top3 = re.findall(r"<h2>([^<]+)</h2>", self.get(**KL).split("closest churches", 1)[1])
        html = self.get(more="1", **KL)
        self.assertEqual(cards(html), 10)
        self.assertIn("10 closest churches", html)
        self.assertIn("Show top 3", html)
        self.assertNotIn("Show more", html)
        top10 = re.findall(r"<h2>([^<]+)</h2>", html.split("closest churches", 1)[1])
        self.assertEqual(top10[:3], top3[:3])

    def test_show_more_link_keeps_the_location_and_filters(self):
        html = self.get(language="English", **KL)
        link = re.search(r'href="([^"]*more=1[^"]*)"', html).group(1)
        for part in ("lat=3.139", "lng=101.687", "language=English"):
            self.assertIn(part, link)

    def test_show_top_3_link_goes_back(self):
        html = self.get(more="1", **KL)
        link = re.search(r'href="([^"]*)">Show top 3', html).group(1)
        self.assertNotIn("more=1", link)
        self.assertIn("lat=3.139", link)

    def test_area_search_also_gets_the_button(self):
        html = self.get(q="Kuala Lumpur")
        self.assertIn("Show more", html)
        self.assertEqual(cards(self.get(q="Kuala Lumpur", more="1")), 10)

    def test_the_old_show_all_option_is_gone(self):
        html = self.get(**KL)
        self.assertNotIn("Show all", html)
        self.assertEqual(cards(self.get(all="1", **KL)), 3)

    def test_location_button_script_only_adds_more_when_it_was_chosen(self):
        self.assertNotIn('params.set("more"', self.get())
        self.assertIn('params.set("more", "1")', self.get(more="1", **KL))


if __name__ == "__main__":
    unittest.main()
