"""Phase 1 brokers: application, approval, public broker page, "Listed by" line, CSV bulk upload,
admin review of a whole upload."""
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.test_app import Base, V, M, db, LONG_DESC  # noqa: E402,F401
from app import brokers as B, mailer  # noqa: E402

HEADER = ",".join(B.COLUMNS)
FULL_DESC = LONG_DESC.replace('"', "'")


def csv_row(title="Dental clinic scheduling software", category="saas", desc=FULL_DESC, price="480000",
            rev="20000", profit="12000", age="4", site="", costs="", hours="10", visits="9000", model="",
            phone="+92 300 1234567"):
    cells = [category, title, desc, price, rev, profit, age, site, costs, hours, visits, model, phone]
    return ",".join('"' + c.replace('"', '""') + '"' for c in cells)


UNIQUE = {
    "a": "A dental scheduling tool for clinics that sends text reminders and cuts missed visits. Clinics pay monthly on one of three plans. Most have stayed subscribed for over a year, and referrals bring in new ones. The founder runs sales calls while a contractor answers support tickets within a day, and the code sits on a managed cloud host with nightly backups.",
    "b": "A weekly newsletter about woodworking tools read by hobbyists across the country. Income is sponsorship slots sold four weeks ahead to tool makers and a small affiliate shelf of recommended saws. Open rates stay high because every issue is written by hand, and the archive keeps pulling steady search traffic to the signup page.",
    "c": "An online shop selling handmade ceramic coffee mugs shipped from a rented studio by two part time staff. Orders come mostly from social media posts and returning customers who reorder gift sets before holidays. Suppliers are local potters, stock is counted monthly, and the sale includes the shop domain, photos, packaging stock and supplier introductions.",
}


def make_csv(*rows, header=HEADER):
    return (header + "\n" + "\n".join(rows) + "\n").encode()


APPLY = dict(firm_name="Harbor Brokers", website="harborbrokers.com", contact_name="Sam Lee",
             email="sam@harborbrokers.com", business_count="12", note="Mostly SaaS and content sites.")


class BrokerBase(Base):
    def setUp(self):
        super().setUp()
        self.box = self.app.extensions.setdefault("outbox", [])

    def apply(self, **over):
        data = dict(APPLY, csrf=self.csrf(), **over)
        return self.client.post("/brokers/", data=data)

    def make_broker(self, email="broker@example.com", approve=True):
        """Sign up, apply, and (by default) be approved by the admin. Leaves the broker logged in."""
        self.signup(email)
        r = self.apply()
        self.assertEqual(r.status_code, 302, r.data[:300])
        with self.app.app_context():
            b = B.get(db.query("SELECT id FROM users WHERE email=?", (email,), one=True)["id"])
            if approve:
                B.decide(b["id"], "approved")
            return db.query("SELECT * FROM brokers WHERE id=?", (b["id"],), one=True)

    def upload(self, data, name="clients.csv"):
        return self.client.post("/account/listings/bulk/", data=dict(csrf=self.csrf(), csv=(io.BytesIO(data), name)),
                                content_type="multipart/form-data")

    def admin_login(self):
        self.logout()
        self.signup("admin@example.com")


class Application(BrokerBase):
    def test_page_explains_the_offer_and_has_the_form(self):
        h = self.client.get("/brokers/").get_data(as_text=True)
        self.assertIn("List your clients' businesses free", h)
        for text in ("No commission", "Listed by", "Buyer messages come to you", "Every listing is reviewed",
                     "Free listing", "Bulk upload"):
            self.assertIn(text, h)
        for f in ("firm_name", "website", "contact_name", 'name="email"', "business_count", 'name="note"'):
            self.assertIn(f, h)

    def test_signed_in_user_applies_and_admins_are_emailed(self):
        self.signup("broker@example.com")
        r = self.apply()
        self.assertEqual(r.status_code, 302)
        with self.app.app_context():
            b = db.query("SELECT * FROM brokers", one=True)
            self.assertEqual((b["firm_name"], b["status"], b["website"]), ("Harbor Brokers", "pending", "https://harborbrokers.com"))
            self.assertEqual(b["slug"], "harbor-brokers")
            self.assertEqual(b["business_count"], 12)
            u = db.query("SELECT is_broker FROM users WHERE email='broker@example.com'", one=True)
            self.assertEqual(u["is_broker"], 1)
        mails = [m for m in self.box if m["subject"].startswith("Broker application")]
        self.assertEqual(len(mails), 1)
        self.assertEqual(mails[0]["to"], ["admin@example.com"])
        self.assertIn("Harbor Brokers", mails[0]["text"])
        page = self.client.get("/brokers/").get_data(as_text=True)
        self.assertIn("being reviewed", page)

    def test_signed_out_visitor_gets_an_account(self):
        r = self.client.post("/brokers/", data=dict(APPLY, csrf=self.csrf(), password="correct-horse-1", agree="1"))
        self.assertEqual(r.status_code, 302, r.data[:300])
        with self.app.app_context():
            u = db.query("SELECT * FROM users WHERE email='sam@harborbrokers.com'", one=True)
            self.assertIsNotNone(u)
            self.assertEqual(u["is_broker"], 1)
            self.assertEqual(db.query("SELECT COUNT(*) n FROM brokers", one=True)["n"], 1)
        self.assertEqual(self.client.get("/account/").status_code, 200)   # and they are signed in

    def test_signed_out_needs_terms_and_password(self):
        r = self.client.post("/brokers/", data=dict(APPLY, csrf=self.csrf(), password="short", agree="1"))
        self.assertEqual(r.status_code, 200)
        self.assertIn("at least 10 characters", r.get_data(as_text=True))
        with self.app.app_context():
            self.assertEqual(db.query("SELECT COUNT(*) n FROM brokers", one=True)["n"], 0)

    def test_bad_fields_show_errors_and_save_nothing(self):
        self.signup("broker@example.com")
        r = self.apply(firm_name="", website="not a site", business_count="many", email="nope")
        self.assertEqual(r.status_code, 200)
        h = r.get_data(as_text=True)
        for msg in ("Enter your firm&#39;s name.", "Enter a website address", "whole number", "valid email"):
            self.assertIn(msg, h)
        with self.app.app_context():
            self.assertEqual(db.query("SELECT COUNT(*) n FROM brokers", one=True)["n"], 0)

    def test_cannot_apply_twice_while_pending(self):
        self.signup("broker@example.com")
        self.apply()
        self.apply(firm_name="Another Name")
        with self.app.app_context():
            b = db.query("SELECT * FROM brokers", one=True)
            self.assertEqual(b["firm_name"], "Harbor Brokers")
        self.assertEqual(len([m for m in self.box if m["subject"].startswith("Broker application")]), 1)

    def test_two_firms_with_one_name_get_different_pages(self):
        self.make_broker("a@example.com")
        self.logout()
        self.make_broker("b@example.com")
        with self.app.app_context():
            slugs = sorted(r["slug"] for r in db.query("SELECT slug FROM brokers"))
        self.assertEqual(slugs, ["harbor-brokers", "harbor-brokers-2"])


class Approval(BrokerBase):
    def test_admin_page_lists_applications_and_is_in_the_menu(self):
        self.make_broker(approve=False)
        self.admin_login()
        h = self.client.get("/admin/brokers/").get_data(as_text=True)
        self.assertIn("Harbor Brokers", h)
        self.assertIn("Approve", h)
        self.assertIn("Reject", h)
        self.assertIn('href="/admin/brokers/"', self.client.get("/admin/").get_data(as_text=True))

    def test_only_admins_see_the_page(self):
        self.signup("someone@example.com")
        self.assertEqual(self.client.get("/admin/brokers/").status_code, 404)

    def test_approve_emails_the_broker_once(self):
        b = self.make_broker(approve=False)
        self.admin_login()
        for _ in range(2):
            r = self.client.post(f"/admin/brokers/{b['id']}/", data=dict(csrf=self.csrf(), action="approve", note="Welcome"))
            self.assertEqual(r.status_code, 302)
        with self.app.app_context():
            self.assertEqual(db.query("SELECT status FROM brokers", one=True)["status"], "approved")
        mails = [m for m in self.box if "approved as a broker" in m["subject"]]
        self.assertEqual(len(mails), 1)
        self.assertEqual(mails[0]["to"], ["sam@harborbrokers.com"])
        self.assertIn("/account/listings/bulk/", mails[0]["text"])

    def test_reject_emails_and_blocks_bulk_upload(self):
        b = self.make_broker(approve=False)
        self.admin_login()
        self.client.post(f"/admin/brokers/{b['id']}/", data=dict(csrf=self.csrf(), action="reject", note="Not enough detail"))
        mails = [m for m in self.box if "broker application" in m["subject"].lower() and "About" in m["subject"]]
        self.assertEqual(len(mails), 1)
        self.assertIn("Not enough detail", mails[0]["text"])
        self.logout()
        self.client.post("/login/", data=dict(email="broker@example.com", password="correct-horse-1", csrf=self.csrf()))
        self.assertEqual(self.client.get("/account/listings/bulk/").status_code, 302)

    def test_rejected_broker_can_apply_again(self):
        b = self.make_broker(approve=False)
        with self.app.app_context():
            B.decide(b["id"], "rejected", "Try later")
        r = self.apply(firm_name="Harbor Brokers Group")
        self.assertEqual(r.status_code, 302)
        with self.app.app_context():
            row = db.query("SELECT * FROM brokers", one=True)
            self.assertEqual((row["status"], row["firm_name"]), ("pending", "Harbor Brokers Group"))


class PublicPages(BrokerBase):
    def broker_listing(self, broker, **kw):
        l = self.make_listing(publish=True, **kw)
        with self.app.app_context():
            db.execute("UPDATE listings SET seller_id=? WHERE id=?", (broker["user_id"], l["id"]))
        return l

    def test_listing_shows_listed_by_for_approved_broker(self):
        b = self.make_broker()
        l = self.broker_listing(b)
        h = self.client.get(M.listing_path(l)).get_data(as_text=True)
        self.assertIn("Listed by", h)
        self.assertIn('href="/brokers/harbor-brokers/"', h)
        self.assertIn("Harbor Brokers", h)

    def test_no_badge_for_pending_broker_or_normal_seller(self):
        b = self.make_broker(approve=False)
        l = self.broker_listing(b)
        self.assertNotIn("Listed by", self.client.get(M.listing_path(l)).get_data(as_text=True))
        self.assertEqual(self.client.get("/brokers/harbor-brokers/").status_code, 404)
        self.logout()
        self.signup("plain@example.com")
        with self.app.app_context():
            l2 = self.make_listing(title="Another profitable newsletter business", category="newsletters", publish=True)
        self.assertNotIn("Listed by", self.client.get(M.listing_path(l2)).get_data(as_text=True))

    def test_broker_page_lists_live_listings_without_contact_details(self):
        b = self.make_broker()
        live = self.broker_listing(b, title="Live listing from the broker")
        pend = self.make_listing(title="Pending listing not shown yet", publish=False)
        with self.app.app_context():
            db.execute("UPDATE listings SET seller_id=?, contact_phone='+92 300 5550000', website_url='https://secret-site.example' WHERE id=?",
                       (b["user_id"], pend["id"]))
            db.execute("UPDATE listings SET contact_phone='+92 300 1112222', website_url='https://private-url.example' WHERE id=?", (live["id"],))
        h = self.client.get("/brokers/harbor-brokers/").get_data(as_text=True)
        self.assertIn("Harbor Brokers", h)
        self.assertIn("Live listing from the broker", h)
        self.assertNotIn("Pending listing not shown yet", h)
        for secret in ("sam@harborbrokers.com", "broker@example.com", "harborbrokers.com", "+92 300", "private-url.example",
                       "secret-site.example"):
            self.assertNotIn(secret, h)

    def test_sell_intro_and_footer_link_to_brokers(self):
        self.assertIn("List all your clients' businesses at once", self.client.get("/sell/").get_data(as_text=True))
        home = self.client.get("/").get_data(as_text=True)
        self.assertIn('href="/brokers/"', home)


class BulkUpload(BrokerBase):
    def setUp(self):
        super().setUp()
        self.broker = self.make_broker()

    def test_template_has_the_columns(self):
        r = self.client.get("/account/listings/bulk/template.csv")
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/csv", r.headers["Content-Type"])
        head = r.get_data(as_text=True).splitlines()[0].split(",")
        for c in ("category", "title", "description", "asking_price", "monthly_revenue", "monthly_profit", "age_years",
                  "website_url", "monthly_costs", "owner_hours", "monthly_visits", "monetization_notes"):
            self.assertIn(c, head)
        self.assertEqual(head[:7], B.CORE_COLUMNS)

    def test_bulk_page_needs_an_approved_broker(self):
        self.logout()
        self.signup("plain@example.com")
        for url in ("/account/listings/bulk/", "/account/listings/bulk/template.csv"):
            self.assertEqual(self.client.get(url).status_code, 302)
        self.assertEqual(self.upload(make_csv(csv_row())).status_code, 302)
        with self.app.app_context():
            self.assertEqual(db.query("SELECT COUNT(*) n FROM broker_uploads", one=True)["n"], 0)
        self.logout()
        self.assertEqual(self.client.get("/account/listings/bulk/").status_code, 302)

    def test_bulk_page_for_broker(self):
        h = self.client.get("/account/listings/bulk/").get_data(as_text=True)
        self.assertIn("Download the CSV template", h)
        self.assertIn("5 uploads left", h)

    def test_preview_shows_good_and_bad_rows_and_creates_nothing(self):
        good = csv_row()
        bad_title = csv_row(title="Short")
        bad_words = csv_row(title="Second good looking business", desc="Too few words here.")
        bad_price = csv_row(title="Third good looking business", price="lots")
        r = self.upload(make_csv(good, bad_title, bad_words, bad_price))
        self.assertEqual(r.status_code, 302)
        h = self.client.get(r.headers["Location"]).get_data(as_text=True)
        self.assertIn("<b>1</b> ready, <b>3</b> with errors", h)
        self.assertIn("at least 12 characters", h)
        self.assertIn("at least 40 words", h)
        self.assertIn("Asking price: Enter a number.", h)
        self.assertIn("Create 1 listing", h)
        with self.app.app_context():
            self.assertEqual(db.query("SELECT COUNT(*) n FROM listings", one=True)["n"], 0)

    def test_description_template_text_is_stripped_and_not_counted(self):
        tmpl = "\n".join(f"{h}\n{t}" for h, t in __import__("app.listing_info", fromlist=["x"]).DESC_TEMPLATE)
        r = self.upload(make_csv(csv_row(desc=tmpl)))
        h = self.client.get(r.headers["Location"]).get_data(as_text=True)
        self.assertIn("at least 40 words", h)
        r = self.upload(make_csv(csv_row(desc="What it does:\n" + FULL_DESC)))
        h = self.client.get(r.headers["Location"]).get_data(as_text=True)
        self.assertIn("<b>1</b> ready", h)

    def test_missing_required_column_and_empty_file(self):
        r = self.upload(make_csv(csv_row(), header=",".join(B.COLUMNS).replace("asking_price", "price")))
        self.assertEqual(r.status_code, 302)
        self.assertIn("/account/listings/bulk/", r.headers["Location"])
        h = self.client.get("/account/listings/bulk/").get_data(as_text=True)
        self.assertIn("missing these columns: asking_price", h)
        self.upload(b"")
        self.assertIn("The file is empty", self.client.get("/account/listings/bulk/").get_data(as_text=True))
        with self.app.app_context():
            self.assertEqual(db.query("SELECT COUNT(*) n FROM broker_uploads", one=True)["n"], 0)

    def test_row_and_size_limits(self):
        rows = [csv_row(title=f"Business number {i:03d} for sale") for i in range(B.MAX_ROWS + 1)]
        self.upload(make_csv(*rows))
        self.assertIn("more than 200 rows", self.client.get("/account/listings/bulk/").get_data(as_text=True))
        ok = [csv_row(title=f"Business number {i:03d} for sale") for i in range(B.MAX_ROWS)]
        r = self.upload(make_csv(*ok))
        self.assertIn("/account/listings/bulk/", r.headers["Location"])
        with self.app.app_context():
            self.assertEqual(db.query("SELECT total_rows FROM broker_uploads", one=True)["total_rows"], 200)
        big = make_csv(csv_row(desc="x" * 5000)) + b"#" * (B.MAX_BYTES + 10)
        self.upload(big)
        self.assertIn("bigger than 1 MB", self.client.get("/account/listings/bulk/").get_data(as_text=True))

    def test_confirm_creates_pending_listings_with_one_admin_email(self):
        rows = [csv_row(title=f"Subscription business {c} for sale", desc=UNIQUE[c]) for c in "abc"]
        r = self.upload(make_csv(*rows, csv_row(title="x")))
        prev = r.headers["Location"]
        r = self.client.post(prev + "confirm/", data=dict(csrf=self.csrf()))
        self.assertEqual(r.status_code, 302)
        with self.app.app_context():
            ls = db.query("SELECT * FROM listings ORDER BY id")
            self.assertEqual(len(ls), 3)
            for l in ls:
                self.assertEqual(l["status"], "pending")
                self.assertEqual(l["seller_id"], self.broker["user_id"])
                self.assertIsNotNone(l["upload_id"])
                self.assertEqual(l["presence"], "online")
                self.assertEqual(l["contact_email"], "broker@example.com")
            up = db.query("SELECT * FROM broker_uploads", one=True)
            self.assertEqual((up["status"], up["created_count"]), ("confirmed", 3))
        mails = [m for m in self.box if m["subject"].startswith("Broker upload")]
        self.assertEqual(len(mails), 1)
        self.assertIn("3 listings", mails[0]["subject"])
        self.assertFalse([m for m in self.box if m["subject"].startswith("New listing")])
        # a second click does not create them again
        self.client.post(prev + "confirm/", data=dict(csrf=self.csrf()))
        with self.app.app_context():
            self.assertEqual(db.query("SELECT COUNT(*) n FROM listings", one=True)["n"], 3)

    def test_optional_columns_are_saved(self):
        r = self.upload(make_csv(csv_row(site="https://client-site.example", costs="3000", model="b2b saas", hours="12",
                                          visits="5000")))
        self.client.post(r.headers["Location"] + "confirm/", data=dict(csrf=self.csrf()))
        with self.app.app_context():
            l = db.query("SELECT * FROM listings", one=True)
            self.assertEqual((l["website_url"], l["owner_hours"], l["monthly_traffic"], l["business_model"]),
                             ("https://client-site.example", 12, 5000, "B2B SaaS"))
            self.assertIn("3000", l["expenses"])

    def test_confirm_with_no_good_rows_creates_nothing(self):
        r = self.upload(make_csv(csv_row(title="x")))
        self.assertNotIn("Create ", self.client.get(r.headers["Location"]).get_data(as_text=True))
        self.client.post(r.headers["Location"] + "confirm/", data=dict(csrf=self.csrf()))
        with self.app.app_context():
            self.assertEqual(db.query("SELECT COUNT(*) n FROM listings", one=True)["n"], 0)

    def test_cancel_discards(self):
        r = self.upload(make_csv(csv_row()))
        self.client.post(r.headers["Location"] + "cancel/", data=dict(csrf=self.csrf()))
        self.client.post(r.headers["Location"] + "confirm/", data=dict(csrf=self.csrf()))
        with self.app.app_context():
            self.assertEqual(db.query("SELECT COUNT(*) n FROM listings", one=True)["n"], 0)

    def test_five_uploads_a_day(self):
        for _ in range(B.UPLOADS_PER_DAY):
            self.assertIn("/account/listings/bulk/", self.upload(make_csv(csv_row())).headers["Location"])
        r = self.upload(make_csv(csv_row()))
        self.assertEqual(r.headers["Location"].rstrip("/").rsplit("/", 1)[-1], "bulk")
        self.assertIn("5 files a day", self.client.get("/account/listings/bulk/").get_data(as_text=True))
        with self.app.app_context():
            self.assertEqual(db.query("SELECT COUNT(*) n FROM broker_uploads", one=True)["n"], 5)
            db.execute("UPDATE broker_uploads SET created_at=created_at-90000")
        self.assertIn("/account/listings/bulk/", self.upload(make_csv(csv_row())).headers["Location"])
        self.assertTrue(self.client.get("/account/listings/bulk/").status_code == 200)

    def test_one_broker_cannot_open_another_brokers_upload(self):
        r = self.upload(make_csv(csv_row()))
        prev = r.headers["Location"]
        self.logout()
        self.make_broker("other@example.com")
        self.assertEqual(self.client.get(prev).status_code, 404)
        self.assertEqual(self.client.post(prev + "confirm/", data=dict(csrf=self.csrf())).status_code, 404)

    def test_errors_download_is_safe_for_spreadsheets(self):
        r = self.upload(make_csv(csv_row(title="=HYPERLINK(\"http://evil.example\")")))
        prev = r.headers["Location"]
        csvtxt = self.client.get(prev + "errors.csv").get_data(as_text=True)
        self.assertIn("'=HYPERLINK", csvtxt)
        for line in csvtxt.splitlines()[1:]:
            self.assertNotIn(",=", line)
        self.assertEqual(B.safe_cell("+1"), "'+1")
        self.assertEqual(B.safe_cell("@x"), "'@x")
        self.assertEqual(B.safe_cell("plain"), "plain")

    def test_duplicate_titles_in_one_file_are_flagged(self):
        r = self.upload(make_csv(csv_row(), csv_row()))
        h = self.client.get(r.headers["Location"]).get_data(as_text=True)
        self.assertIn("Same title as row 2", h)

    def test_unconfirmed_email_cannot_confirm(self):
        self.app.config["REQUIRE_EMAIL_VERIFICATION"] = True
        with self.app.app_context():
            db.execute("UPDATE users SET email_verified_at=NULL")
        r = self.upload(make_csv(csv_row()))
        self.client.post(r.headers["Location"] + "confirm/", data=dict(csrf=self.csrf()))
        with self.app.app_context():
            self.assertEqual(db.query("SELECT COUNT(*) n FROM listings", one=True)["n"], 0)


class AdminReview(BrokerBase):
    def setUp(self):
        super().setUp()
        self.broker = self.make_broker()
        rows = [csv_row(title=f"Subscription business {c} for sale", desc=UNIQUE[c]) for c in "abc"]
        r = self.upload(make_csv(*rows))
        self.client.post(r.headers["Location"] + "confirm/", data=dict(csrf=self.csrf()))
        self.admin_login()
        with self.app.app_context():
            self.uid = db.query("SELECT id FROM broker_uploads", one=True)["id"]
            self.ids = [r["id"] for r in db.query("SELECT id FROM listings ORDER BY id")]

    def test_queue_shows_the_broker_badge_and_batch_button(self):
        h = self.client.get("/admin/listings/?status=pending").get_data(as_text=True)
        self.assertEqual(h.count("Broker: Harbor Brokers"), 3)
        self.assertIn(f"upload={self.uid}", h)
        h = self.client.get(f"/admin/listings/?status=pending&upload={self.uid}").get_data(as_text=True)
        self.assertIn("Approve all from this upload", h)
        self.assertIn("3 still waiting", h)

    def test_approve_all_publishes_only_listings_that_pass(self):
        with self.app.app_context():
            db.execute("UPDATE listings SET contact_phone=NULL WHERE id=?", (self.ids[1],))                 # a gap
            db.execute("UPDATE listings SET quality_flags='critical|Contains spam phrases: casino.' WHERE id=?", (self.ids[2],))
        r = self.client.post(f"/admin/listings/upload/{self.uid}/approve/", data=dict(csrf=self.csrf()))
        self.assertEqual(r.status_code, 302)
        with self.app.app_context():
            st = {r["id"]: r["status"] for r in db.query("SELECT id, status FROM listings")}
        self.assertEqual(st[self.ids[0]], "published")
        self.assertEqual(st[self.ids[1]], "pending")
        self.assertEqual(st[self.ids[2]], "pending")
        mails = [m for m in self.box if "live on" in m["subject"]]
        self.assertEqual(len(mails), 1)
        self.assertEqual(mails[0]["to"], ["broker@example.com"])

    def test_approve_all_publishes_everything_clean_with_one_broker_email(self):
        self.client.post(f"/admin/listings/upload/{self.uid}/approve/", data=dict(csrf=self.csrf()))
        with self.app.app_context():
            self.assertEqual(db.query("SELECT COUNT(*) n FROM listings WHERE status='published'", one=True)["n"], 3)
        self.assertEqual(len([m for m in self.box if "live on" in m["subject"]]), 1)
        h = self.client.get("/brokers/harbor-brokers/").get_data(as_text=True)
        self.assertIn("Subscription business a for sale", h)

    def test_near_copies_are_left_for_a_person(self):
        with self.app.app_context():
            db.execute("UPDATE listings SET description=(SELECT description FROM listings WHERE id=?) WHERE id=?",
                       (self.ids[0], self.ids[1]))
            for i in self.ids:
                M.refresh(i)
        self.client.post(f"/admin/listings/upload/{self.uid}/approve/", data=dict(csrf=self.csrf()))
        with self.app.app_context():
            st = {r["id"]: r["status"] for r in db.query("SELECT id, status FROM listings")}
        self.assertEqual(st[self.ids[2]], "published")
        self.assertEqual([st[self.ids[0]], st[self.ids[1]]], ["pending", "pending"])

    def test_only_admins_can_approve_a_whole_upload(self):
        self.logout()
        self.signup("someone@example.com")
        r = self.client.post(f"/admin/listings/upload/{self.uid}/approve/", data=dict(csrf=self.csrf()))
        self.assertEqual(r.status_code, 404)
        with self.app.app_context():
            self.assertEqual(db.query("SELECT COUNT(*) n FROM listings WHERE status='published'", one=True)["n"], 0)


if __name__ == "__main__":
    unittest.main()
