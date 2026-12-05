"""The unsent listing form is kept in the browser. The browser behaviour itself was checked with Playwright."""
from app import db
from tests.test_app import Base, LONG_DESC

CORE = dict(category="saas", title="Scheduling SaaS for dental clinics", description=LONG_DESC, asking_price="480000",
            age_years="4", seg_name_0="Subscriptions", seg_amount_0="20000", costs_total="8000", confirm="1")


class ListingDraft(Base):
    def test_new_form_is_marked_and_an_edit_is_not(self):
        self.signup()
        page = self.client.get("/sell/").get_data(as_text=True)
        self.assertIn("data-draft data-restore", page)
        self.assertIn("Clear the saved copy", page)
        self.assertIn("js/listing-draft.js", page)
        self.client.post("/sell/", data=dict(CORE, csrf=self.csrf(), intent="draft"))
        with self.app.app_context():
            lid = db.query("SELECT id FROM listings", one=True)["id"]
        edit = self.client.get(f"/account/listings/{lid}/edit/").get_data(as_text=True)
        self.assertNotIn("data-draft", edit)
        self.assertNotIn("Clear the saved copy", edit)

    def test_a_form_sent_back_by_the_server_does_not_restore(self):
        self.signup()
        r = self.client.post("/sell/", data=dict(CORE, csrf=self.csrf(), intent="submit", title="short"))
        page = r.get_data(as_text=True)
        self.assertIn("data-draft", page)
        self.assertNotIn("data-restore", page)
        self.assertNotIn("data-saved", page)

    def test_page_after_saving_clears_the_copy_once(self):
        for intent in ("submit", "draft"):
            if intent == "submit":
                self.signup()
            r = self.client.post("/sell/", data=dict(CORE, csrf=self.csrf(), intent=intent,
                                                     title=f"Scheduling SaaS for clinics, {intent}"))
            self.assertEqual(r.status_code, 302)
            self.assertIn("data-saved", self.client.get(r.headers["Location"]).get_data(as_text=True))
            self.assertNotIn("data-saved", self.client.get("/account/").get_data(as_text=True))

    def test_script_keeps_private_fields_out(self):
        js = self.client.get("/static/js/listing-draft.js").get_data(as_text=True)
        kept = js[js.index("var FIGURES"):js.index("var note")]
        for private in ("password", "email", "phone", "website_url", "paste", "csrf", "agree"):
            self.assertNotIn(private, kept)
        self.assertIn("try {", js)

    def test_privacy_page_says_so(self):
        self.assertIn("local storage", self.client.get("/privacy/").get_data(as_text=True))
