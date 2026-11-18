import re
import unittest
from unittest import mock

from app import app
from models import Church


class ChurchWebsiteLinkTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        patcher = mock.patch("app.driving_distances_km", return_value=None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def cards(self, **params):
        html = self.client.get("/", query_string=params).get_data(as_text=True)
        return re.split(r'(?=<section class="church-card")', html)[1:]

    def test_church_with_a_website_links_to_it_right_below_the_schedule(self):
        with app.app_context():
            church = Church.query.filter(Church.website.isnot(None), Church.website != "").first()
            name, url = church.name, church.website
        self.assertIsNotNone(name)
        card = next(c for c in self.cards(church_name=name) if f"<h2>{name.replace(chr(39), '&#39;')}</h2>" in c)
        link = re.search(r'<a class="church-website" href="([^"]+)" target="_blank" rel="noopener">', card)
        self.assertIsNotNone(link)
        self.assertEqual(link.group(1), url.replace("&", "&amp;"))
        # Order on the card: full weekly schedule, then the website, then the navigate buttons.
        self.assertLess(card.index("Full weekly schedule"), card.index('class="church-website"'))
        self.assertLess(card.index('class="church-website"'), card.index("Navigate using"))

    def test_church_without_a_website_shows_no_link(self):
        with app.app_context():
            church = Church.query.filter((Church.website.is_(None)) | (Church.website == "")).first()
            if church is None:
                self.skipTest("every church has a website")
            name = church.name
        card = next(c for c in self.cards(church_name=name) if "church-card" in c)
        self.assertNotIn("church-website", card)

    def test_website_links_are_real_web_addresses(self):
        with app.app_context():
            sites = [c.website for c in Church.query.all() if c.website]
        self.assertGreater(len(sites), 0)
        for url in sites:
            self.assertRegex(url, r"^https?://[^\s]+$", url)


if __name__ == "__main__":
    unittest.main()
