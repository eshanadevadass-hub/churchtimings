import re
import unittest
from unittest import mock

from app import RADIUS_OPTIONS, app
from geo import haversine_km
from models import Church

KL = (3.139, 101.687)
KL_PARAMS = {"lat": str(KL[0]), "lng": str(KL[1])}
ROAD_FACTOR = 1.5  # pretend every road is 50% longer than the straight line


def fake_roads(origin, destinations):
    return [haversine_km(*origin, lat, lng) * ROAD_FACTOR for lat, lng in destinations]


def cards(html):
    return len(re.findall(r'<section class="church-card"', html))


def shown_km(html):
    return [float(x) for x in re.findall(r"&#128205;&#xFE0E; ([0-9.]+) km", html)]


class RadiusTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        patcher = mock.patch("app.driving_distances_km", side_effect=fake_roads)
        self.roads = patcher.start()
        self.addCleanup(patcher.stop)

    def get(self, **params):
        return self.client.get("/", query_string=params).get_data(as_text=True)

    def test_options_top_out_at_ten_km(self):
        self.assertEqual(list(RADIUS_OPTIONS), list(range(1, 11)))
        self.assertEqual(max(RADIUS_OPTIONS), 10)

    def test_distance_list_appears_once_a_location_is_known(self):
        html = self.get(**KL_PARAMS)
        self.assertIn('id="radius-select"', html)
        for km in RADIUS_OPTIONS:
            self.assertIn(f"Within {km} km", html)
        self.assertIn("Closest 3", html)
        self.assertIn("var hasLocation = true;", html)

    def test_home_page_has_the_distance_list_too_and_asks_for_location_when_used(self):
        html = self.get()
        self.assertIn('id="radius-select"', html)
        self.assertIn("Any distance", html)
        self.assertNotIn("Closest 3", html)
        for km in RADIUS_OPTIONS:
            self.assertIn(f"Within {km} km", html)
        # With no location yet, picking a distance runs the same location request as the button.
        self.assertIn("var hasLocation = false;", html)
        self.assertIn("locate(radiusSelect.value", html)
        self.assertGreater(cards(html), 10)  # still lists every church until a distance is chosen

    def test_without_a_radius_it_is_still_the_closest_three(self):
        html = self.get(**KL_PARAMS)
        self.assertEqual(cards(html), 3)
        self.assertIn("Show more", html)

    def test_radius_lists_churches_within_driving_distance_nearest_first(self):
        html = self.get(radius="10", **KL_PARAMS)
        self.assertIn("within 10 km", html)
        km = shown_km(html)
        self.assertEqual(len(km), cards(html))
        self.assertTrue(km)
        self.assertTrue(all(k <= 10 for k in km))
        self.assertEqual(km, sorted(km))
        self.assertNotIn("in a straight line", html)

    def test_driving_distance_decides_not_the_straight_line(self):
        with app.app_context():
            straight = [c for c in Church.query.all() if haversine_km(*KL, c.latitude, c.longitude) <= 10]
            by_road = [c for c in straight if haversine_km(*KL, c.latitude, c.longitude) * ROAD_FACTOR <= 10]
        self.assertLess(len(by_road), len(straight), "test needs a church that is near by air but far by road")
        self.assertNotEqual(cards(self.get(radius="10", **KL_PARAMS)), len(straight))

    def test_a_smaller_radius_shows_a_subset(self):
        five = shown_km(self.get(radius="5", **KL_PARAMS))
        ten = shown_km(self.get(radius="10", **KL_PARAMS))
        self.assertLessEqual(len(five), len(ten))
        self.assertTrue(all(k <= 5 for k in five))

    def test_routing_down_falls_back_to_straight_line_distance(self):
        self.roads.side_effect = lambda origin, destinations: None
        html = self.get(radius="10", **KL_PARAMS)
        km = shown_km(html)
        self.assertTrue(km)
        self.assertTrue(all(k <= 10 for k in km))
        self.assertIn("in a straight line", html)

    def test_a_radius_hides_show_more_and_overrides_it(self):
        html = self.get(radius="10", more="1", **KL_PARAMS)
        self.assertNotIn("Show more", html)
        self.assertNotIn("Show top 3", html)
        self.assertIn("within 10 km", html)

    def test_other_radius_values_are_ignored(self):
        for bad in ("50", "0", "-5", "abc"):
            self.assertEqual(cards(self.get(radius=bad, **KL_PARAMS)), 3, bad)

    def test_nothing_in_range_says_so_and_suggests_a_bigger_distance(self):
        far = {"lat": "0.5", "lng": "110.0"}
        html = self.get(radius="2", **far)
        self.assertEqual(cards(html), 0)
        self.assertIn("No churches within 2 km", html)
        self.assertIn("Try a bigger distance", html)
        self.assertNotIn("Try a bigger distance", self.get(radius="10", **far))

    def test_radius_works_together_with_the_language_filter(self):
        html = self.get(radius="10", language="Tamil", **KL_PARAMS)
        self.assertEqual(cards(html), len(shown_km(html)))
        self.assertLessEqual(cards(html), cards(self.get(radius="10", **KL_PARAMS)))

    def test_area_search_uses_the_radius_around_the_area(self):
        html = self.get(q="Kuala Lumpur", radius="5")
        self.assertIn("within 5 km", html)
        self.assertGreater(cards(html), 0)

    def test_location_button_passes_on_the_chosen_distance(self):
        for html in (self.get(), self.get(radius="5", **KL_PARAMS)):
            self.assertIn('locate(document.getElementById("radius-select").value)', html)
            self.assertIn('if (radius) params.set("radius", radius);', html)

    def test_the_selected_distance_is_marked_on_the_list(self):
        self.assertIn('<option value="5" selected>', self.get(radius="5", **KL_PARAMS))
        self.assertNotIn("selected>Within", self.get(**KL_PARAMS))


if __name__ == "__main__":
    unittest.main()
