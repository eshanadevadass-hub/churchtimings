"""The static (GitHub Pages) site in site/ must stay in step with the Flask app."""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import app  # noqa: E402
import build_site  # noqa: E402

APP_JS = (ROOT / "site" / "app.js").read_text(encoding="utf-8")


def js_value(name):
    match = re.search(rf"var {name} = (.+?);", APP_JS)
    if not match:
        raise AssertionError(f"{name} not found in site/app.js")
    return match.group(1)


class StaticSiteTests(unittest.TestCase):
    def test_settings_match_the_flask_app(self):
        self.assertEqual(json.loads(js_value("LANGUAGES")), app.LANGUAGES)
        self.assertEqual(json.loads(js_value("RADIUS_OPTIONS")), list(app.RADIUS_OPTIONS))
        self.assertEqual(int(js_value("TOP_COUNT")), app.TOP_COUNT)
        self.assertEqual(int(js_value("MORE_COUNT")), app.MORE_COUNT)
        self.assertEqual(int(js_value("ROAD_CANDIDATES")), app.ROAD_CANDIDATES)

    def test_build_puts_every_piece_in_one_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "site"
            count = build_site.build(out)
            names = {p.name for p in out.iterdir()}
            self.assertTrue({"index.html", "app.js", "style.css", "churches.json", "config.json", ".nojekyll"} <= names)

            data = json.loads((out / "churches.json").read_text(encoding="utf-8"))
            source = json.loads((ROOT / "data" / "churches.json").read_text(encoding="utf-8"))
            self.assertEqual(count, len(source["churches"]))
            self.assertEqual(data["churches"], source["churches"])

            config = json.loads((out / "config.json").read_text(encoding="utf-8"))
            self.assertTrue(config["schedulesUpdated"])

            page = (out / "index.html").read_text(encoding="utf-8")
            self.assertIn('src="app.js"', page)
            self.assertIn('href="style.css"', page)

    def test_rebuilding_replaces_old_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "site"
            out.mkdir()
            (out / "leftover.txt").write_text("old", encoding="utf-8")
            build_site.build(out)
            self.assertFalse((out / "leftover.txt").exists())

    def test_links_are_relative_so_the_site_works_under_a_sub_path(self):
        # GitHub Pages serves a project at /<repo>/, so nothing may point at the site root.
        page = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
        self.assertNotRegex(page, r'(?:href|src)="/(?!/)')
        self.assertNotIn('fetch("/', APP_JS)


if __name__ == "__main__":
    unittest.main()
