"""Rough price check inside the sell form."""
from app import catalog, db, marketplace as M
from tests.test_app import Base

FIGURES = dict(asking_price="100000", monthly_revenue="6000", monthly_profit="4000", age_years="4")


class PriceCheck(Base):
    def check(self, **kw):
        d = dict(FIGURES, category="websites", csrf=self.csrf())
        d.update(kw)
        return self.client.post("/sell/price-check/", data=d)

    def test_every_category_matches_the_deal_check_signed_out(self):
        for c in catalog.CATEGORIES:
            j = self.check(category=c["slug"]).get_json()
            with self.app.app_context():
                d = M.deal_check(dict(asking_price=100000.0, monthly_revenue=6000.0, monthly_profit=4000.0, age_years=4.0), c["tool"])
            self.assertEqual(j["low"], f"${d['low']:,.0f}", c["slug"])
            self.assertEqual(j["high"], f"${d['high']:,.0f}", c["slug"])
            self.assertEqual(j["tool_path"], catalog.TOOLS_BY_KEY[c["tool"]]["path"])

    def test_position(self):
        self.assertEqual(self.check(asking_price="1").get_json()["position"], "below")
        self.assertEqual(self.check(asking_price="90000000").get_json()["position"], "above")

    def test_nothing_for_unknown_category_or_unusable_figures(self):
        for bad in (dict(category="restaurants"), dict(asking_price=""), dict(asking_price="nan"),
                    dict(monthly_profit="-5"), dict(monthly_profit="9000"), dict(monthly_revenue="abc"),
                    dict(monthly_revenue="")):
            r = self.check(**bad)
            self.assertEqual((r.status_code, r.get_json()), (200, {}), bad)

    def test_nothing_is_stored_and_the_response_is_private(self):
        r = self.check()
        self.assertIn("no-store", r.headers["Cache-Control"])
        with self.app.app_context():
            self.assertEqual(db.query("SELECT COUNT(*) n FROM listings", one=True)["n"], 0)
            self.assertEqual(db.query("SELECT COUNT(*) n FROM events", one=True)["n"], 0)

    def test_needs_the_form_token_and_is_rate_limited(self):
        self.assertEqual(self.client.post("/sell/price-check/", data=FIGURES).status_code, 400)
        self.app.config["TEST_RATE_LIMITS"] = True
        for _ in range(60):
            self.assertEqual(self.check().status_code, 200)
        self.assertEqual(self.check().status_code, 429)

    def test_form_has_the_box_and_script(self):
        page = self.client.get("/sell/?from=valuation").get_data(as_text=True)
        self.assertIn("data-price-check", page)
        self.assertIn("js/price-check.js", page)
