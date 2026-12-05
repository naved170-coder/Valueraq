"""Phase 1 item 33: published outside multiples beside our ranges."""
import json
import os
import re
import unittest

from tests.test_app import Base, V, M, db  # noqa: F401
from app import outside, catalog

KEYS = ("website", "saas", "ai", "app", "newsletter", "ecommerce")


class OutsideData(unittest.TestCase):
    def test_json_valid(self):
        with open(outside.PATH, encoding="utf-8") as f:
            d = json.load(f)
        self.assertTrue(d["checked"])
        self.assertEqual(set(d["types"]), set(KEYS))
        for key, rows in d["types"].items():
            for r in rows:
                for f_ in ("source", "title", "url", "date", "figure", "measures"):
                    self.assertTrue(r.get(f_), (key, f_))
                self.assertTrue(r["url"].startswith("https://"))
        self.assertEqual(d["types"]["ai"], [])


class OutsidePages(Base):
    def test_tool_pages(self):
        for t in catalog.TOOLS:
            html = self.client.get(t["path"]).get_data(as_text=True)
            if outside.rows(t["key"]):
                self.assertIn("How our range compares with published figures", html, t["key"])
                self.assertIn('rel="nofollow noopener"', html)
                self.assertIn("not as a guarantee", html)
                b = V.BASE[t["key"]]
                self.assertIn(f'{b["low"]:.1f}', html)
            else:
                self.assertNotIn("How our range compares with published figures", html, t["key"])

    def test_result_panel(self):
        r = self.client.get("/tools/website-valuation/")
        self.assertEqual(r.status_code, 200)
        t = catalog.TOOLS_BY_KEY["website"]
        x = V.parse_inputs("website", {k: str(v) for k, v in V.EXAMPLES["website"].items()})
        res = V.value_business("website", x)
        with self.app.test_request_context("/"):
            from flask import render_template
            html = render_template("partials/result.html", r=res, t=t)
        self.assertIn("How our range compares with published figures", html)
        self.assertIn("flippa.com", html)

    def test_no_rows_shows_nothing(self):
        self.assertIsNone(outside.panel("ai"))
        t = catalog.TOOLS_BY_KEY["ai"]
        x = V.parse_inputs("ai", {k: str(v) for k, v in V.EXAMPLES["ai"].items()})
        res = V.value_business("ai", x)
        with self.app.test_request_context("/"):
            from flask import render_template
            html = render_template("partials/result.html", r=res, t=t)
        self.assertNotIn("published figures", html)

    def test_methodology(self):
        html = self.client.get("/methodology/").get_data(as_text=True)
        self.assertIn("How our ranges compare with published figures", html)
        for key in KEYS:
            if outside.rows(key):
                self.assertIn(outside.rows(key)[0]["url"], html)


if __name__ == "__main__":
    unittest.main()
