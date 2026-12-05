"""Launch offer: pricing, billing, site bar, home section, sign-up, confirm-and-return, Pro wording."""
import re

from app import auth, db, mailer
from tests.test_app import Base


def page(r):
    return r.get_data(as_text=True)


class Offer(Base):
    def on(self):
        self.app.config["PRO_FREE_UNTIL"] = "2027-03-01"

    # 1 pricing
    def test_pricing_offer_on_signed_out(self):
        self.on()
        h = page(self.client.get("/pricing/"))
        self.assertIn("Free until 1 March 2027", h)
        self.assertIn("Get Pro free", h)
        self.assertIn('<s class="was">$29</s> $0', h)
        self.assertLess(h.index("promo-banner"), h.index('class="plans"'))
        self.assertNotIn("Start the free trial", h)
        self.assertIn("Pro is free for every account until 1 March 2027", h)

    def test_pricing_offer_on_signed_in(self):
        self.on()
        self.signup()
        h = page(self.client.get("/pricing/"))
        self.assertIn("You have Pro", h)
        self.assertNotIn("Get Pro free", h)

    def test_pricing_offer_off(self):
        h = page(self.client.get("/pricing/"))
        self.assertNotIn("Free until", h)
        self.assertIn("Start the free trial", h)
        self.assertIn("14-day free trial", h)

    # 2 billing + trial
    def test_billing_and_trial_blocked_during_offer(self):
        self.on()
        self.signup()
        h = page(self.client.get("/account/billing/"))
        self.assertIn("Pro, free until 1 March 2027", h)
        self.assertNotIn("Current plan", h)
        self.assertNotIn("Start free trial", h)
        r = self.client.post("/account/trial/", data=dict(csrf=self.csrf()))
        self.assertEqual(r.status_code, 302)
        with self.app.app_context():
            u = db.query("SELECT * FROM users LIMIT 1", one=True)
            self.assertEqual(u["plan"], "free")
            self.assertFalse(u["trial_used"])

    def test_billing_offer_off_shows_trial(self):
        self.signup()
        h = page(self.client.get("/account/billing/"))
        self.assertIn("Current plan", h)
        self.assertIn("Start free trial", h)
        self.client.post("/account/trial/", data=dict(csrf=self.csrf()))
        with self.app.app_context():
            self.assertEqual(db.query("SELECT plan FROM users LIMIT 1", one=True)["plan"], "trial")

    # 3 visibility
    def test_site_bar(self):
        self.on()
        self.assertIn("offer-bar", page(self.client.get("/pricing/")))
        self.assertNotIn("offer-bar", page(self.client.get("/signup/")))
        self.assertNotIn("offer-bar", page(self.client.get("/login/")))
        self.signup()
        self.assertNotIn("offer-bar", page(self.client.get("/pricing/")))

    def test_site_bar_off(self):
        self.assertNotIn("offer-bar", page(self.client.get("/pricing/")))

    def test_home_section(self):
        self.on()
        h = page(self.client.get("/"))
        self.assertIn("Pro is free until 1 March 2027", h)
        self.assertIn("Get Pro free", h)
        self.assertLess(h.index("What would you like to do?"), h.index("offer-h"))
        self.signup()
        h = page(self.client.get("/"))
        self.assertIn("You have Pro until 1 March 2027", h)
        self.assertNotIn("Get Pro free", h)

    def test_signup_intro(self):
        self.on()
        h = page(self.client.get("/signup/"))
        self.assertIn("tick-list", h)
        self.assertIn("deal check", h.lower())

    # 4 name + password
    def test_signup_has_no_name_and_min_8(self):
        h = page(self.client.get("/signup/"))
        self.assertNotIn('name="name"', h)
        self.assertIn('minlength="8"', h)
        tok = self.csrf()
        short = self.client.post("/signup/", data=dict(email="a@example.com", password="1234567", agree="1", csrf=tok))
        self.assertIn("at least 8 characters", page(short))
        ok = self.client.post("/signup/", data=dict(email="a@example.com", password="12345678", agree="1", csrf=tok))
        self.assertEqual(ok.status_code, 302)

    def test_settings_name(self):
        self.signup()
        self.assertIn("Your name", page(self.client.get("/account/settings/")))
        self.client.post("/account/settings/name/", data=dict(csrf=self.csrf(), name="  Ann   Lee "))
        with self.app.app_context():
            self.assertEqual(db.query("SELECT name FROM users LIMIT 1", one=True)["name"], "Ann Lee")
        self.assertIn("Hello, Ann Lee", page(self.client.get("/account/")))

    def test_change_password_min_8(self):
        self.signup()
        tok = self.csrf()
        bad = self.client.post("/account/settings/", data=dict(csrf=tok, current_password="correct-horse-1",
                                                               new_password="abc1234", confirm_password="abc1234"))
        self.assertIn("at least 8 characters", page(bad))
        ok = self.client.post("/account/settings/", data=dict(csrf=tok, current_password="correct-horse-1",
                                                              new_password="abcd1234", confirm_password="abcd1234"))
        self.assertEqual(ok.status_code, 302)

    def test_reset_password_min_8(self):
        self.signup()
        self.logout()
        with self.app.app_context():
            u = db.query("SELECT * FROM users LIMIT 1", one=True)
            token = auth.create_reset_token(u)
        url = f"/reset-password/{token}/"
        bad = self.client.post(url, data=dict(csrf=self.csrf(), new_password="abc1234", confirm_password="abc1234"))
        self.assertIn("at least 8 characters", page(bad))
        ok = self.client.post(url, data=dict(csrf=self.csrf(), new_password="abcd1234", confirm_password="abcd1234"))
        self.assertEqual(ok.status_code, 302)

    # 6 confirm and return
    def _signup_next(self, nxt, email="n@example.com"):
        self.app.config["REQUIRE_EMAIL_VERIFICATION"] = True
        self.client.post("/signup/", data=dict(email=email, password="correct-horse-1", agree="1",
                                               csrf=self.csrf(), next=nxt))
        box = self.app.extensions["outbox"]
        return re.search(r"/verify-email/[^\s]+", box[-1]["text"]).group(0)

    def test_verify_returns_to_next(self):
        link = self._signup_next("/businesses-for-sale/")
        self.assertIn("next=/businesses-for-sale/", link)
        r = self.client.get(link)
        self.assertEqual(r.headers["Location"], "/businesses-for-sale/")

    def test_verify_default_and_unsafe_next(self):
        link = self._signup_next("/")
        self.assertEqual(self.client.get(link).headers["Location"].split("?")[0], "/")
        self.logout()
        link = self._signup_next("/account/", "m@example.com")
        self.assertNotIn("next=", link)
        self.assertEqual(self.client.get(link).headers["Location"], "/account/")
        bad = link + "?next=//evil.example.com"
        self.assertEqual(self.client.get(bad).headers["Location"], "/account/")
        bad = link + "?next=/%5Cevil.example.com"
        self.assertEqual(self.client.get(bad).headers["Location"], "/account/")

    def test_verify_signed_out_goes_to_login_with_next(self):
        link = self._signup_next("/sell/")
        self.logout()
        loc = self.client.get(link).headers["Location"]
        self.assertTrue(loc.startswith("/login/"))
        self.assertIn("next=/sell/", loc)

    # 7 wording
    def test_pro_sentence_in_pages(self):
        for path in ("/faq/", "/how-it-works/", "/pricing/"):
            self.assertIn("1 March 2027", page(self.client.get(path)), path)
        m = re.search(r'<meta name="description" content="([^"]*)"', page(self.client.get("/pricing/")))
        self.assertIn("1 March 2027", m.group(1))

    def test_welcome_email(self):
        self.on()
        self.signup()
        mail = self.app.extensions["outbox"][-1]
        self.assertIn("Pro is free for you until 1 March 2027", mail["text"])
        self.assertIn("Save a search for instant alerts", mail["html"])
        self.assertIn("List a business free", mail["html"])
