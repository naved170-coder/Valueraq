"""The sell form shows a live preview of the marketplace card. The browser behaviour lives in js/listing-preview.js."""
from app import db
from tests.test_listing_draft import CORE
from tests.test_app import Base


class ListingPreview(Base):
    def test_sell_page_has_the_preview_and_loads_the_script(self):
        for signed_in in (False, True):
            if signed_in:
                self.signup()
            page = self.client.get("/sell/").get_data(as_text=True)
            self.assertIn("data-listing-preview", page)
            self.assertIn("Preview: how buyers see your listing", page)
            self.assertIn('class="lcard" aria-live="polite"', page)
            self.assertIn("js/listing-preview.js", page)
            box = page[page.index("data-listing-preview"):page.index("3. Add before it goes live")]
            self.assertNotIn("<a ", box)                      # not clickable
            for private in ("website_url", "contact_email", "contact_phone"):
                self.assertNotIn(private, box)

    def test_edit_page_has_no_preview(self):
        self.signup()
        self.client.post("/sell/", data=dict(CORE, csrf=self.csrf(), intent="draft"))
        with self.app.app_context():
            lid = db.query("SELECT id FROM listings", one=True)["id"]
        edit = self.client.get(f"/account/listings/{lid}/edit/").get_data(as_text=True)
        self.assertNotIn("data-listing-preview", edit)

    def test_script_reads_no_private_fields(self):
        js = self.client.get("/static/js/listing-preview.js").get_data(as_text=True)
        for private in ("website_url", "contact_email", "contact_phone", "fetch(", "localStorage"):
            self.assertNotIn(private, js)
