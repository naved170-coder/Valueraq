"""Phase 1 identity: Continue with Google (item 31) and the named reviewer (item 32)."""
import json
import re
import unittest
from unittest import mock

from tests.test_app import Base, V, M, db  # noqa: F401

from app import googleauth


def ld(html):
    out = []
    for m in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
        out.append(json.loads(m.group(1)))
    return out


def nodes(html):
    return [n for d in ld(html) for n in d["@graph"]]


class GoogleBase(Base):
    def setUp(self):
        super().setUp()
        self.app.config.update(GOOGLE_CLIENT_ID="cid.apps.googleusercontent.com", GOOGLE_CLIENT_SECRET="sek")

    def start(self, nxt="/sell/"):
        r = self.client.get("/auth/google/start", query_string={"next": nxt})
        self.assertEqual(r.status_code, 302)
        with self.client.session_transaction() as s:
            return r, s["g_state"], s["g_nonce"]

    def callback(self, state, email="new@gmail.com", verified=True, name="New Person", code="abc"):
        info = {"email": email, "email_verified": verified, "name": name}
        with mock.patch.object(googleauth, "_post_form", return_value={"access_token": "tok"}) as post, \
                mock.patch.object(googleauth, "_get_json", return_value=info) as get:
            r = self.client.get("/auth/google/callback", query_string={"state": state, "code": code})
        return r, post, get


class GoogleOff(Base):
    def test_hidden_and_404_when_not_configured(self):
        self.assertEqual(self.client.get("/auth/google/start").status_code, 404)
        self.assertEqual(self.client.get("/auth/google/callback?state=x&code=y").status_code, 404)
        for p in ("/signup/", "/login/"):
            self.assertNotIn("Continue with Google", self.client.get(p).get_data(as_text=True))

    def test_one_empty_value_still_hides_it(self):
        self.app.config.update(GOOGLE_CLIENT_ID="x", GOOGLE_CLIENT_SECRET="")
        self.assertEqual(self.client.get("/auth/google/start").status_code, 404)
        self.assertNotIn("Continue with Google", self.client.get("/login/").get_data(as_text=True))


class GoogleSignIn(GoogleBase):
    def test_button_and_terms_line_show(self):
        for p in ("/signup/", "/login/"):
            h = self.client.get(p).get_data(as_text=True)
            self.assertIn("Continue with Google", h)
            self.assertIn("By continuing you agree to the", h)
            self.assertIn("<svg", h)

    def test_button_on_the_sell_form_for_signed_out_visitors(self):
        h = self.client.get("/sell/?from=valuation").get_data(as_text=True)
        self.assertIn("Create your free account", h)
        self.assertIn("/auth/google/start?next=", h)

    def test_start_redirects_to_google_with_state_and_scope(self):
        r, state, nonce = self.start("/sell/")
        loc = r.headers["Location"]
        self.assertTrue(loc.startswith("https://accounts.google.com/o/oauth2/v2/auth?"))
        self.assertIn("scope=openid+email+profile", loc)
        self.assertIn("state=" + state, loc)
        self.assertIn("nonce=" + nonce, loc)
        self.assertIn("redirect_uri=https%3A%2F%2Fwww.valueraq.com%2Fauth%2Fgoogle%2Fcallback", loc)

    def test_unsafe_next_is_dropped(self):
        self.start("//evil.example/x")
        with self.client.session_transaction() as s:
            self.assertEqual(s["g_next"], "")

    def test_new_user_is_created_verified_and_logged_in(self):
        self.app.config["REQUIRE_EMAIL_VERIFICATION"] = True
        _, state, _ = self.start("/sell/")
        r, post, get = self.callback(state)
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r.headers["Location"].endswith("/sell/"))
        sent = post.call_args[0][1]
        self.assertEqual(sent["code"], "abc")
        self.assertEqual(sent["client_secret"], "sek")
        with self.app.app_context():
            u = db.query("SELECT * FROM users WHERE email='new@gmail.com'", one=True)
            self.assertIsNotNone(u["email_verified_at"])
            self.assertEqual(u["name"], "New Person")
            ev = db.query("SELECT props FROM events WHERE name='signup'", one=True)
            self.assertEqual(json.loads(ev["props"])["source"], "google")
        self.assertEqual(self.client.get("/account/").status_code, 200)

    def test_existing_user_is_logged_in_without_a_new_account(self):
        self.signup("old@gmail.com")
        self.logout()
        _, state, _ = self.start("/account/")
        r, _, _ = self.callback(state, email="old@gmail.com")
        self.assertEqual(r.status_code, 302)
        with self.app.app_context():
            self.assertEqual(db.query("SELECT COUNT(*) n FROM users WHERE email='old@gmail.com'", one=True)["n"], 1)
        self.assertEqual(self.client.get("/account/").status_code, 200)

    def test_unverified_password_account_loses_its_old_password(self):
        self.app.config["REQUIRE_EMAIL_VERIFICATION"] = True
        self.signup("victim@gmail.com", "attacker-pass-1")
        self.logout()
        with self.app.app_context():
            db.execute("UPDATE users SET email_verified_at=NULL WHERE email='victim@gmail.com'")
        _, state, _ = self.start("/account/")
        self.callback(state, email="victim@gmail.com")
        self.logout()
        r = self.client.post("/login/", data=dict(email="victim@gmail.com", password="attacker-pass-1", csrf=self.csrf()))
        self.assertEqual(r.status_code, 200)

    def test_unverified_google_email_is_refused(self):
        _, state, _ = self.start()
        r, _, _ = self.callback(state, verified=False)
        self.assertTrue(r.headers["Location"].endswith("/login/"))
        with self.app.app_context():
            self.assertIsNone(db.query("SELECT 1 FROM users WHERE email='new@gmail.com'", one=True))

    def test_verified_flag_as_string_true_is_accepted(self):
        _, state, _ = self.start()
        self.callback(state, verified="true")
        with self.app.app_context():
            self.assertIsNotNone(db.query("SELECT 1 FROM users WHERE email='new@gmail.com'", one=True))

    def test_wrong_or_reused_state_is_refused(self):
        _, state, _ = self.start()
        r, post, _ = self.callback("wrong")
        self.assertTrue(r.headers["Location"].endswith("/login/"))
        post.assert_not_called()
        r, post, _ = self.callback(state)   # the state was used up by the failed try
        post.assert_not_called()

    def test_google_error_is_handled(self):
        self.start()
        r = self.client.get("/auth/google/callback?error=access_denied&state=x")
        self.assertTrue(r.headers["Location"].endswith("/login/"))

    def test_token_failure_is_handled(self):
        _, state, _ = self.start()
        with mock.patch.object(googleauth, "_post_form", side_effect=googleauth.GoogleError("boom")):
            r = self.client.get("/auth/google/callback", query_string={"state": state, "code": "c"})
        self.assertTrue(r.headers["Location"].endswith("/login/"))

    def test_id_token_nonce_must_match(self):
        import base64
        _, state, nonce = self.start()
        body = base64.urlsafe_b64encode(json.dumps({"nonce": "other", "aud": "cid.apps.googleusercontent.com"}).encode()).decode()
        with mock.patch.object(googleauth, "_post_form", return_value={"access_token": "t", "id_token": "h." + body + ".s"}), \
                mock.patch.object(googleauth, "_get_json", return_value={"email": "a@gmail.com", "email_verified": True}):
            r = self.client.get("/auth/google/callback", query_string={"state": state, "code": "c"})
        self.assertTrue(r.headers["Location"].endswith("/login/"))

    def test_admin_with_two_step_gets_the_code_page(self):
        self.signup("admin@example.com")
        self.logout()
        with self.app.app_context():
            db.execute("UPDATE users SET twofa_enabled=1 WHERE email='admin@example.com'")
        _, state, _ = self.start("/account/")
        r, _, _ = self.callback(state, email="admin@example.com")
        self.assertTrue(r.headers["Location"].endswith("/login/code/"))
        self.assertEqual(self.client.get("/account/").status_code, 302)   # not signed in yet


class Reviewer(Base):
    def test_profile_page_content_and_schema(self):
        r = self.client.get("/about/naveed-anjum/")
        self.assertEqual(r.status_code, 200)
        h = r.get_data(as_text=True)
        for text in ("Naveed Anjum", "Chartered Accountant", "since 1997", "29 years", "8,500 employees",
                     "audit and tax practice for ten years", "not personal financial"):
            self.assertIn(text, h)
        for bad in ("Pakistan", "Karachi", "Azgard", "Siddiqsons", "PKR", "rupee"):
            self.assertNotIn(bad, h)
        person = [n for n in nodes(h) if n["@type"] == "Person"][0]
        self.assertEqual(person["name"], "Naveed Anjum")
        self.assertEqual(person["jobTitle"], "Chartered Accountant")
        self.assertTrue(person["worksFor"]["@id"].endswith("/#organization"))

    def test_other_about_slugs_404(self):
        self.assertEqual(self.client.get("/about/someone-else/").status_code, 404)

    def test_guide_shows_reviewer_and_schema(self):
        h = self.client.get("/guides/saas-valuation-multiples/").get_data(as_text=True)
        self.assertIn("Reviewed by", h)
        self.assertIn('href="/about/naveed-anjum/"', h)
        self.assertIn("Last reviewed", h)
        art = [n for n in nodes(h) if n["@type"] == "Article"][0]
        self.assertEqual(art["reviewedBy"]["name"], "Naveed Anjum")
        self.assertEqual(art["author"]["name"], "VALUERAQ Editorial Team")

    def test_methodology_and_six_tools_show_reviewer(self):
        from app import catalog
        pages = ["/methodology/"] + [t["path"] for t in catalog.TOOLS]
        self.assertEqual(len(pages), 7)
        for p in pages:
            h = self.client.get(p).get_data(as_text=True)
            self.assertIn("Reviewed by", h, p)
            self.assertIn("/about/naveed-anjum/", h, p)

    def test_footer_and_about_link_to_profile(self):
        h = self.client.get("/").get_data(as_text=True)
        self.assertIn(">Our reviewer</a>", h)
        self.assertIn("/about/naveed-anjum/", self.client.get("/about/").get_data(as_text=True))

    def test_name_comes_from_config(self):
        self.app.config.update(REVIEWER_NAME="Jane Doe", REVIEWER_CREDENTIAL="CPA", REVIEWER_PATH="/about/jane-doe/")
        self.assertEqual(self.client.get("/about/jane-doe/").status_code, 200)
        self.assertEqual(self.client.get("/about/naveed-anjum/").status_code, 404)
        h = self.client.get("/guides/saas-valuation-multiples/").get_data(as_text=True)
        self.assertIn("Jane Doe", h)
        self.assertIn("CPA", h)

    def test_profile_in_sitemap(self):
        self.assertIn("/about/naveed-anjum/", self.client.get("/sitemap-pages.xml").get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
