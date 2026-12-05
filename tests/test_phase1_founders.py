"""Phase 1 founders: email capture on valuation results (29), founding members (30), Featured slots (34)."""
import hashlib
import hmac
import json
import os
import re
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.test_app import Base, V, M, db  # noqa: E402,F401
from app import auth, billing, founders, mailer  # noqa: E402

DAY = 86400
FORM = {k: str(v) for k, v in V.EXAMPLES["website"].items()}
END = "2027-03-01"
END_TS = 1803859200   # 2027-03-01 00:00 UTC


def run_tool(client, csrf):
    r = client.post("/tools/result/website/", data=dict(FORM), headers={"Accept": "application/json"})
    assert r.status_code == 200, r.data[:200]
    return r.get_json()["html"]


class Leads(Base):
    def setUp(self):
        super().setUp()
        self.box = self.app.extensions.setdefault("outbox", [])

    def inputs(self):
        return json.dumps(V.parse_inputs("website", FORM))

    def post_lead(self, email="visitor@example.com", **kw):
        data = dict(csrf=self.csrf(), tool="website", inputs=self.inputs(), email=email)
        data.update(kw)
        return self.client.post("/valuation/email/", data=data)

    def test_result_has_form_with_privacy_line_when_signed_out(self):
        html = run_tool(self.client, self.csrf())
        self.assertIn("Email me this valuation and a link to come back to it", html)
        self.assertIn("We'll email you this valuation and occasional tips on selling. Unsubscribe any time.", html)
        self.assertIn('href="/privacy/"', html)
        self.assertIn('name="vq_hp"', html)
        self.assertNotIn("Save this valuation", html)

    def test_signed_in_gets_save_link_instead(self):
        self.signup()
        html = run_tool(self.client, self.csrf())
        self.assertIn("Save this valuation", html)
        self.assertNotIn("/valuation/email/", html)

    def test_no_form_on_example_or_report(self):
        html = self.client.get("/tools/website-valuation/").get_data(as_text=True)
        self.assertNotIn("/valuation/email/", html)

    def test_submit_stores_lead_sends_email_and_link_reopens(self):
        r = self.post_lead()
        self.assertEqual(r.status_code, 200)
        self.assertIn("Check your inbox", r.get_data(as_text=True))
        with self.app.app_context():
            lead = db.query("SELECT * FROM valuation_leads", one=True)
            self.assertEqual((lead["email"], lead["tool"], lead["consent"], lead["unsubscribed"]),
                             ("visitor@example.com", "website", 1, 0))
            self.assertTrue(re.fullmatch(r"[0-9a-f]{32}", lead["token"]))
            ev = db.query("SELECT * FROM events WHERE name='valuation_emailed'", one=True)
            self.assertIn("website", ev["props"])
        m = self.box[-1]
        self.assertEqual(m["to"], ["visitor@example.com"])
        self.assertIn("/v/" + lead["token"] + "/", m["text"])
        self.assertIn("Multiple used", m["text"])
        self.assertIn("/unsubscribe/valuation/", m["text"])
        self.assertIn("List-Unsubscribe", m["headers"])
        page = self.client.get(f"/v/{lead['token']}/")
        self.assertEqual(page.status_code, 200)
        self.assertIn("Estimated value", page.get_data(as_text=True))
        self.assertIn("noindex", page.headers.get("X-Robots-Tag", ""))
        self.assertEqual(self.client.get("/v/" + "0" * 32 + "/").status_code, 404)

    def test_csrf_honeypot_disposable_and_bad_input(self):
        r = self.client.post("/valuation/email/", data=dict(tool="website", inputs=self.inputs(), email="a@example.com"))
        self.assertEqual(r.status_code, 400)                                    # no CSRF token
        self.assertEqual(self.post_lead(vq_hp="spam").status_code, 429)         # trap field
        r = self.post_lead(email="x@mailinator.com")
        self.assertIn("regular email", r.get_data(as_text=True))
        self.assertIn("valid email", self.post_lead(email="nope").get_data(as_text=True))
        self.assertIn("couldn", self.post_lead(inputs="{bad").get_data(as_text=True))
        self.assertEqual(self.post_lead(tool="nope").status_code, 400)
        with self.app.app_context():
            self.assertEqual(db.query("SELECT COUNT(*) n FROM valuation_leads", one=True)["n"], 0)

    def test_rate_limits_per_email_and_per_ip(self):
        self.app.config["TEST_RATE_LIMITS"] = True
        for _ in range(3):
            self.assertEqual(self.post_lead().status_code, 200)
        self.assertEqual(self.post_lead().status_code, 429)                     # same email, 4th time
        for i in range(4):
            self.post_lead(email=f"p{i}@example.com")
        self.assertEqual(self.post_lead(email="last@example.com").status_code, 429)   # per connection

    def test_one_click_unsubscribe_and_resume(self):
        self.post_lead()
        self.post_lead()
        with self.app.app_context():
            ids = [r["id"] for r in db.query("SELECT id FROM valuation_leads")]
            token = founders.sign("lead", ids[0])
        r = self.client.post(f"/unsubscribe/valuation/{token}/")                 # bare POST: no CSRF needed
        self.assertEqual(r.status_code, 200)
        with self.app.app_context():
            self.assertEqual(db.query("SELECT COUNT(*) n FROM valuation_leads WHERE unsubscribed=1", one=True)["n"], 2)
        self.assertEqual(self.client.get("/unsubscribe/valuation/1-bad/").status_code, 404)
        self.client.post(f"/unsubscribe/valuation/{token}/", data=dict(csrf=self.csrf(), resume="1"))
        with self.app.app_context():
            self.assertEqual(db.query("SELECT unsubscribed FROM valuation_leads WHERE id=?", (ids[0],), one=True)[0], 0)

    def test_admin_leads_table_and_csv_admin_only(self):
        self.post_lead(email="=evil@example.com")
        self.assertEqual(self.client.get("/admin/leads/").status_code, 302)     # signed out
        self.logout()
        self.signup("user@example.com")
        self.assertEqual(self.client.get("/admin/leads/").status_code, 404)
        self.logout()
        self.signup("admin@example.com")
        page = self.client.get("/admin/leads/").get_data(as_text=True)
        self.assertIn("=evil@example.com", page)
        self.assertIn('href="/admin/leads/"', page)                              # in the admin menu
        csv_ = self.client.get("/admin/leads/export.csv")
        self.assertEqual(csv_.mimetype, "text/csv")
        self.assertIn("'=evil@example.com", csv_.get_data(as_text=True))

    def test_privacy_page_mentions_valuation_emails(self):
        html = self.client.get("/privacy/").get_data(as_text=True)
        self.assertIn("Valuation emails", html)
        self.assertIn("unsubscribe", html.lower())


class Founders(Base):
    def setUp(self):
        super().setUp()
        self.app.config["PRO_FREE_UNTIL"] = END
        self.box = self.app.extensions.setdefault("outbox", [])

    def test_config_and_is_founder(self):
        self.assertEqual((self.app.config["FOUNDER_PRICE_MONTHLY"], self.app.config["FOUNDER_PRICE_YEARLY"]), (19, 169))
        with self.app.app_context():
            end = auth.offer_end()
            self.assertEqual(end, END_TS)
            self.assertTrue(auth.is_founder({"created_at": end - 1}))
            self.assertFalse(auth.is_founder({"created_at": end}))
            self.assertFalse(auth.is_founder(None))
        self.app.config["PRO_FREE_UNTIL"] = ""
        with self.app.app_context():
            self.assertFalse(auth.is_founder({"created_at": 1}))

    def test_pricing_card_and_content(self):
        html = self.client.get("/pricing/").get_data(as_text=True)
        self.assertIn("Sign up before 1 March 2027 and keep Pro at $19/month for life", html)
        self.assertIn("$169/year", html)
        self.assertIn("$19 a month or $169 a year", self.client.get("/fees/").get_data(as_text=True))
        self.assertIn("$19 a month or $169 a year", self.client.get("/pricing/").get_data(as_text=True))

    def test_pricing_note_gone_after_offer(self):
        self.app.config["PRO_FREE_UNTIL"] = "2020-01-01"
        self.assertNotIn("keep Pro at $19", self.client.get("/pricing/").get_data(as_text=True))

    def test_account_and_billing_show_founder_line(self):
        self.signup()
        line = "Founding member:"
        for path in ("/account/", "/account/billing/"):
            html = self.client.get(path).get_data(as_text=True)
            self.assertIn(line, html)
            self.assertIn("Pro at $19/month or $169/year for life after 1 March 2027", html)

    def test_not_founder_if_created_after_offer(self):
        self.signup()
        with self.app.app_context():
            db.execute("UPDATE users SET created_at=?", (END_TS + 5,))
        self.assertNotIn("Founding member:", self.client.get("/account/").get_data(as_text=True))

    def _make_users(self):
        self.signup("a@example.com")
        self.signup_extra = None
        with self.app.app_context():
            auth.create_user("b@example.com", "pw-pw-pw-pw1")
            auth.create_user("c@example.com", "pw-pw-pw-pw1")
            db.execute("UPDATE users SET email_verified_at=created_at")

    def test_due_reminder_windows(self):
        with self.app.app_context():
            self.assertIsNone(founders.due_reminder(END_TS - 31 * DAY))
            self.assertEqual(founders.due_reminder(END_TS - 30 * DAY), 30)
            self.assertEqual(founders.due_reminder(END_TS - 8 * DAY), 30)
            self.assertEqual(founders.due_reminder(END_TS - 7 * DAY), 7)
            self.assertEqual(founders.due_reminder(END_TS - 1 * DAY + 5), 1)
            self.assertIsNone(founders.due_reminder(END_TS))

    def test_reminders_sent_once_per_user_and_stage(self):
        self._make_users()
        with self.app.app_context():
            self.assertEqual(founders.run_reminders(END_TS - 29 * DAY), 3)
            self.assertEqual(founders.run_reminders(END_TS - 28 * DAY), 0)       # claimed: never twice
            self.assertEqual(founders.run_reminders(END_TS - 6 * DAY), 3)        # next stage
            self.assertEqual(founders.run_reminders(END_TS - 12 * 3600), 3)      # last day
            self.assertEqual(db.query("SELECT COUNT(*) n FROM offer_reminders", one=True)["n"], 9)
        mails = [m for m in self.box if "Free Pro ends" in m["subject"]]
        self.assertEqual(len(mails), 9)
        m = mails[0]
        self.assertIn("1 March 2027", m["text"])
        self.assertIn("$19 a month or $169 a year", m["text"])
        self.assertIn("What you keep for free anyway", m["text"])
        self.assertIn("/unsubscribe/offer/", m["text"])

    def test_reminders_skip_unsubscribed_unverified_and_after_offer(self):
        self._make_users()
        with self.app.app_context():
            uid = db.query("SELECT id FROM users WHERE email='b@example.com'", one=True)["id"]
            token = founders.sign("offer", uid)
        self.assertEqual(self.client.post(f"/unsubscribe/offer/{token}/").status_code, 200)
        with self.app.app_context():
            db.execute("UPDATE users SET email_verified_at=NULL WHERE email='c@example.com'")
        self.app.config["REQUIRE_EMAIL_VERIFICATION"] = True
        with self.app.app_context():
            self.assertEqual(founders.run_reminders(END_TS - 29 * DAY), 1)       # only a@
            self.assertEqual(founders.run_reminders(END_TS + DAY), 0)
        self.assertEqual(self.client.get("/unsubscribe/offer/9-bad/").status_code, 404)

    def test_throttled_function_exists_and_is_safe(self):
        import app as appmod
        appmod._offer_reminders_now_and_then(self.app)       # TESTING: does nothing, raises nothing
        appmod._release_first_look_now_and_then(self.app)


class FeaturedSlots(Base):
    def setUp(self):
        super().setUp()
        self.signup("seller@example.com")

    def feature(self, lid, until=None):
        with self.app.app_context():
            db.execute("UPDATE listings SET is_featured=1, featured_until=? WHERE id=?", (until, lid))

    def full_category(self, n=3):
        ids = [self.make_listing(title=f"Dental scheduling SaaS number {i}")["id"] for i in range(n)]
        for i in ids:
            self.feature(i)
        return ids

    def test_config_and_counts(self):
        self.assertEqual(self.app.config["FEATURED_SLOTS_PER_CATEGORY"], 3)
        ids = self.full_category(2)
        with self.app.app_context():
            self.assertEqual(M.featured_count("saas"), 2)
            self.assertEqual(M.featured_count("websites"), 0)
            s = M.featured_slots("saas")
            self.assertEqual((s["taken"], s["total"], s["full"], s["category"]), (2, 3, False, "SaaS Businesses"))
        self.feature(ids[0], until=int(time.time()) - 10)       # an expired slot does not count
        with self.app.app_context():
            self.assertEqual(M.featured_count("saas"), 1)

    def test_my_listings_shows_slots_and_interest_button(self):
        self.make_listing(title="Dental scheduling SaaS number 9")
        html = self.client.get("/account/listings/").get_data(as_text=True)
        self.assertIn("0 of 3 Featured slots taken in SaaS Businesses", html)
        self.assertIn("Tell me when featuring opens", html)

    def test_full_category_becomes_waiting_list(self):
        self.full_category(3)
        mine = self.make_listing(title="Another dental scheduling SaaS")
        html = self.client.get("/account/listings/").get_data(as_text=True)
        self.assertIn("3 of 3 Featured slots taken in SaaS Businesses", html)
        self.assertIn("All 3 slots taken: join the waiting list", html)
        self.assertNotIn("Tell me when featuring opens", html)
        r = self.client.post(f"/account/listings/{mine['id']}/feature-interest/", data=dict(csrf=self.csrf()),
                             follow_redirects=True)
        self.assertIn("waiting list", r.get_data(as_text=True))
        with self.app.app_context():
            self.assertEqual(db.query("SELECT COUNT(*) n FROM feature_interest", one=True)["n"], 1)

    def test_checkout_refused_when_full(self):
        self.full_category(3)
        mine = self.make_listing(title="Another dental scheduling SaaS")
        self.app.config["FEATURED_PLANS"] = {k: dict(v, stripe_price_id="price_x") for k, v in
                                             self.app.config["FEATURED_PLANS"].items()}
        r = self.client.post(f"/account/listings/{mine['id']}/feature/", data=dict(csrf=self.csrf(),
                             plan="featured_monthly"), follow_redirects=True)
        self.assertIn("All 3 Featured slots in SaaS Businesses are taken", r.get_data(as_text=True))

    def test_webhook_refuses_when_full_but_allows_renewal(self):
        self.app.config["STRIPE_WEBHOOK_SECRET"] = "whsec_test"
        ids = self.full_category(3)
        mine = self.make_listing(title="Another dental scheduling SaaS")
        with self.app.app_context():
            uid = db.query("SELECT id FROM users", one=True)["id"]
        box = self.app.extensions.setdefault("outbox", [])

        def hook(evt):
            payload = json.dumps(evt).encode()
            ts = int(time.time())
            sig = hmac.new(b"whsec_test", f"{ts}.".encode() + payload, hashlib.sha256).hexdigest()
            return self.client.post("/api/stripe/webhook/", data=payload, headers={"Stripe-Signature": f"t={ts},v1={sig}"})

        md = lambda lid: {"kind": "featured", "listing_id": str(lid), "user_id": str(uid), "plan": "featured_monthly"}
        r = hook({"id": "e1", "type": "checkout.session.completed", "data": {"object": {
            "subscription": "sub_n", "client_reference_id": str(uid), "metadata": md(mine["id"])}}})
        self.assertEqual(r.json["result"], "featured refused: category full")
        with self.app.app_context():
            self.assertEqual(db.query("SELECT is_featured FROM listings WHERE id=?", (mine["id"],), one=True)[0], 0)
        self.assertTrue(any(m["subject"].startswith("Featured slot full") for m in box))
        # a listing that already holds a slot can renew
        r = hook({"id": "e2", "type": "customer.subscription.updated", "data": {"object": {
            "id": "sub_o", "customer": "c", "status": "active", "metadata": md(ids[0]),
            "items": {"data": [{"current_period_end": int(time.time()) + 30 * DAY}]}}}})
        self.assertEqual(r.json["result"], "featured active")

    def test_pricing_card_text(self):
        self.assertIn("Only 3 Featured slots per category", self.client.get("/pricing/").get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
