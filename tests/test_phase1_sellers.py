"""Phase 1 seller items: featured interest, seller emails, in-review page, admin queue ageing,
weekly seller email and the sell page timeline."""
import datetime
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.test_app import Base, V, M, db, COMPLETE_FORM, LONG_DESC  # noqa: E402,F401
from app import mailer, seller_digest  # noqa: E402

DAY = 86400
# A Monday (2026-12-07) at 06:00 UTC = 11:00 Pakistan time.
MONDAY = int(datetime.datetime(2026, 12, 7, 6, 0, tzinfo=datetime.timezone.utc).timestamp())


class P1(Base):
    def setUp(self):
        super().setUp()
        self.signup("seller@example.com")
        self.box = self.app.extensions.setdefault("outbox", [])

    def listing(self, **kw):
        return self.make_listing(**kw)

    def age(self, lid, published_days=0, updated_days=None, views=None):
        with self.app.app_context():
            t = MONDAY - published_days * DAY
            db.execute("UPDATE listings SET published_at=?, updated_at=? WHERE id=?",
                       (t, MONDAY - (published_days if updated_days is None else updated_days) * DAY, lid))
            if views is not None:
                db.execute("UPDATE listings SET view_count=? WHERE id=?", (views, lid))


class FeaturedInterest(P1):
    def test_button_records_once_and_emails_admin_once(self):
        l = self.listing()
        page = self.client.get("/account/listings/").get_data(as_text=True)
        self.assertIn("Tell me when featuring opens", page)
        self.assertIn("$39/month", page)
        self.assertIn("$350/year", page)
        self.assertNotIn("disabled", page.split('class="feature-interest"')[1][:600])
        for _ in range(2):
            r = self.client.post(f"/account/listings/{l['id']}/feature-interest/", data=dict(csrf=self.csrf()))
            self.assertEqual(r.status_code, 302)
        with self.app.app_context():
            self.assertEqual(db.query("SELECT COUNT(*) n FROM feature_interest", one=True)["n"], 1)
        mails = [m for m in self.box if m["subject"].startswith("Featured interest")]
        self.assertEqual(len(mails), 1)
        self.assertEqual(mails[0]["to"], ["admin@example.com"])
        page = self.client.get("/account/listings/").get_data(as_text=True)
        self.assertIn("You're on the list", page)
        self.assertNotIn("Tell me when featuring opens", page)

    def test_only_owner_of_a_live_listing(self):
        l = self.listing()
        self.logout()
        self.signup("other@example.com")
        r = self.client.post(f"/account/listings/{l['id']}/feature-interest/", data=dict(csrf=self.csrf()))
        self.assertEqual(r.status_code, 404)


class SellerEmails(P1):
    def test_live_email_has_share_badge_and_featured_lines(self):
        with self.app.app_context():
            mailer.listing_decision("s@example.com", "My shop", "published", None, "https://x/marketplace/saas/a-1/",
                                    listing_id=7)
        m = self.box[-1]
        self.assertIn("Get more buyers: share your listing", m["text"])
        self.assertIn("https://x/marketplace/saas/a-1/", m["text"])
        self.assertIn("Get the free ownership badge", m["text"])
        self.assertIn("/account/listings/#listing-7", m["text"])
        self.assertIn("Featured placement opens soon", m["text"])
        self.assertIn("#feature-7", m["html"])

    def test_welcome_mentions_badge_and_pro_offer_only_when_on(self):
        with self.app.app_context():
            mailer.seller_welcome("s@example.com", "My shop", "https://x/edit/", [])
        self.assertIn("ownership badge", self.box[-1]["text"])
        self.assertNotIn("Pro is free", self.box[-1]["text"])
        self.app.config["PRO_FREE_UNTIL"] = "2027-03-01"
        with self.app.app_context():
            mailer.seller_welcome("s@example.com", "My shop", "https://x/edit/", [])
        self.assertIn("Pro is free on your account until 1 March 2027.", self.box[-1]["text"])


class InReviewPage(P1):
    def submit(self):
        return self.client.post("/sell/", data=dict(
            csrf=self.csrf(), category="saas", title="Scheduling SaaS for dental clinics", headline="Steady B2B SaaS",
            description=LONG_DESC, business_model="B2B SaaS", asking_price="480000", age_years="4", confirm="1",
            website_url="https://dental-example.com", **COMPLETE_FORM))

    def test_submit_lands_on_checklist(self):
        r = self.submit()
        self.assertEqual(r.status_code, 302)
        with self.app.app_context():
            lid = db.query("SELECT id FROM listings", one=True)["id"]
        self.assertTrue(r.headers["Location"].endswith(f"/account/listings/{lid}/in-review/"))
        page = self.client.get(r.headers["Location"]).get_data(as_text=True)
        self.assertIn("Your listing is in review", page)
        self.assertIn("Add your website address and confirm you own it", page)
        self.assertIn("Request revenue verification", page)
        self.assertIn("price check and listing strength", page.lower())
        self.assertIn(f"#listing-{lid}", page)

    def test_done_steps_are_marked_and_others_cannot_see_it(self):
        self.submit()
        with self.app.app_context():
            lid = db.query("SELECT id FROM listings", one=True)["id"]
            db.execute("UPDATE listings SET ownership_verified_at=?, ownership_host='dental-example.com' WHERE id=?",
                       (db.now(), lid))
        page = self.client.get(f"/account/listings/{lid}/in-review/").get_data(as_text=True)
        self.assertIn('class="step-done"', page)
        self.assertIn("Ownership of dental-example.com is confirmed", page)
        self.logout()
        self.signup("other@example.com")
        self.assertEqual(self.client.get(f"/account/listings/{lid}/in-review/").status_code, 404)

    def test_draft_still_goes_to_my_listings(self):
        r = self.client.post("/sell/", data=dict(
            csrf=self.csrf(), intent="draft", category="saas", title="Scheduling SaaS for dental clinics",
            description=LONG_DESC, business_model="B2B SaaS", asking_price="480000", age_years="4", confirm="1"))
        self.assertTrue(r.headers["Location"].endswith("/account/listings/"))


class SellPages(P1):
    def test_intro_and_timeline(self):
        self.logout()
        page = self.client.get("/sell/").get_data(as_text=True)
        self.assertIn("Value it first (optional, 3 minutes), or list now", page)
        self.assertIn("data-listing-form", page)
        self.assertNotIn("Create a free account to list", page)
        self.assertIn("What happens after you list", page)
        self.assertIn("usually within two business days", page.lower())
        self.assertIn("/buyer-safety/", page)
        self.assertIn("Your contact details stay private", page)

    def test_form_page_has_collapsed_timeline(self):
        page = self.client.get("/sell/").get_data(as_text=True)
        self.assertIn('<details class="after-listing">', page)
        self.assertIn("What happens after you list", page)

    def test_pro_hours_shown_only_when_on(self):
        self.logout()
        self.assertNotIn("Pro buyers hear first", self.client.get("/sell/").get_data(as_text=True))
        self.app.config["PRO_FIRST_LOOK_HOURS"] = 72
        self.assertIn("Pro buyers hear first, for 72 hours", self.client.get("/sell/").get_data(as_text=True))


class AdminQueue(P1):
    def test_pending_oldest_first_with_waiting_hours_and_subject(self):
        a = self.listing(title="Older pending listing for the queue", publish=False)
        b = self.listing(title="Newer pending listing for the queue", publish=False)
        with self.app.app_context():
            t = db.now()
            db.execute("UPDATE listings SET updated_at=? WHERE id=?", (t - 30 * 3600, a["id"]))
            db.execute("UPDATE listings SET updated_at=? WHERE id=?", (t - 2 * 3600, b["id"]))
            mailer.admin_new_listing("Newer pending listing", "saas", "seller@example.com")
        subject = self.box[-1]["subject"]
        self.assertIn("2 waiting, oldest 30h", subject)
        self.assertIn("Newer pending listing", subject)
        self.logout()
        self.signup("admin@example.com")
        page = self.client.get("/admin/listings/").get_data(as_text=True)
        self.assertLess(page.index("Older pending listing"), page.index("Newer pending listing"))
        self.assertIn('class="wait-time wait-late">waiting 30h', page)
        self.assertIn('class="wait-time">waiting 2h', page)


class WeeklyEmail(P1):
    def run_week(self, now=MONDAY):
        with self.app.app_context():
            return seller_digest.run(now=now)

    def digests(self):
        return [m for m in self.box if "listing this week" in m["subject"] or "weekly report" in m["subject"]]

    def test_only_on_monday_pakistan_time_and_once_per_week(self):
        l = self.listing()
        self.age(l["id"], published_days=10, updated_days=2, views=40)
        tuesday = MONDAY + DAY
        self.assertEqual(self.run_week(tuesday), 0)
        # Sunday 20:00 UTC is already Monday 01:00 in Pakistan
        sunday_night = int(datetime.datetime(2026, 12, 6, 20, 0, tzinfo=datetime.timezone.utc).timestamp())
        self.assertEqual(self.run_week(sunday_night), 1)
        self.assertEqual(self.run_week(MONDAY), 0)           # same Pakistan Monday: already claimed
        self.assertEqual(self.run_week(MONDAY + 7 * DAY), 1)  # next Monday
        self.assertEqual(len(self.digests()), 2)

    def test_figures_strength_tips_and_edit_link(self):
        l = self.listing()
        self.age(l["id"], published_days=10, updated_days=2, views=40)
        with self.app.app_context():
            for d in (0, 3, 6, 9):     # 9 days ago is outside the 7-day window
                db.execute("INSERT INTO listing_views(listing_id, day, views) VALUES (?,?,?)",
                           (l["id"], (datetime.date(2026, 12, 7) - datetime.timedelta(days=d)).isoformat(), 5))
            buyer = db.execute("INSERT INTO users(email, password_hash, created_at) VALUES ('b@example.com','x',?)",
                               (MONDAY,))
            db.execute("INSERT INTO watchlist(user_id, listing_id, created_at) VALUES (?,?,?)",
                       (buyer, l["id"], MONDAY - DAY))
            db.execute("INSERT INTO inquiries(listing_id, buyer_id, message, created_at) VALUES (?,?,?,?)",
                       (l["id"], buyer, "Hello, is it still available please?", MONDAY - 2 * DAY))
        self.assertEqual(self.run_week(), 1)
        m = self.digests()[0]
        self.assertIn("15 views, 1 saves, 1 messages", m["subject"])
        self.assertIn("Listing strength:", m["text"])
        self.assertIn("Top tips:", m["text"])
        self.assertEqual(m["text"].split("Top tips:")[1].split("Edit your listing")[0].count("\n- "), 2)
        self.assertIn(f"/account/listings/{l['id']}/edit/", m["text"])
        self.assertIn("/account/unsubscribe/", m["text"])
        self.assertNotIn("still for sale", m["text"].lower())
        self.assertNotIn("only", m["text"].split("Listing strength")[0])

    def test_low_views_after_14_days(self):
        l = self.listing()
        self.age(l["id"], published_days=20, updated_days=2, views=4)
        self.run_week()
        t = self.digests()[0]["text"]
        self.assertIn("only 4 views since it went live 20 days ago", t)
        self.assertEqual(t.split("Two things to try:")[1].split("Listing strength")[0].count("\n- "), 2)

    def test_no_low_views_note_when_young_or_busy(self):
        l = self.listing()
        self.age(l["id"], published_days=10, updated_days=2, views=2)
        self.run_week()
        self.assertNotIn("Two things to try", self.digests()[0]["text"])

    def test_brand_new_listing_gets_no_email(self):
        l = self.listing()
        self.age(l["id"], published_days=1)
        self.assertEqual(self.run_week(), 0)

    def test_still_for_sale_and_sold_links_without_login(self):
        l = self.listing()
        self.age(l["id"], published_days=60, updated_days=50, views=100)
        self.run_week()
        t = self.digests()[0]["text"]
        self.assertIn("Is this still for sale?", t)
        still = "/account/still-for-sale/" + t.split("/account/still-for-sale/")[1].split("/")[0] + "/"
        sold = "/account/mark-sold/" + t.split("/account/mark-sold/")[1].split("/")[0] + "/"
        self.logout()
        # still for sale: GET refreshes updated_at
        r = self.client.get(still)
        self.assertEqual(r.status_code, 200)
        with self.app.app_context():
            row = db.query("SELECT updated_at, status FROM listings WHERE id=?", (l["id"],), one=True)
            self.assertGreater(row["updated_at"], MONDAY - 49 * DAY)   # was 50 days old
        # sold: GET only asks, POST marks sold through the normal flow
        page = self.client.get(sold).get_data(as_text=True)
        self.assertIn("Yes, mark it as sold", page)
        with self.app.app_context():
            self.assertEqual(db.query("SELECT status FROM listings WHERE id=?", (l["id"],), one=True)["status"], "published")
        r = self.client.post(sold, data=dict(csrf=self.csrf()))
        self.assertEqual(r.status_code, 200)
        with self.app.app_context():
            self.assertEqual(db.query("SELECT status FROM listings WHERE id=?", (l["id"],), one=True)["status"], "sold")

    def test_bad_or_other_listing_tokens_are_refused(self):
        l = self.listing()
        self.logout()
        self.assertEqual(self.client.get("/account/still-for-sale/1-9999999999-" + "0" * 32 + "/").status_code, 404)
        with self.app.app_context():
            tok = seller_digest.listing_token("still", l)
        # a "still" token can't be used for the sold link
        self.assertEqual(self.client.get(f"/account/mark-sold/{tok}/").status_code, 404)
        self.assertEqual(self.client.get(f"/account/unsubscribe/1-{'0' * 32}/").status_code, 404)

    def test_unsubscribe_stops_the_email_and_can_be_undone(self):
        l = self.listing()
        self.age(l["id"], published_days=10, updated_days=2, views=40)
        self.run_week()
        t = self.digests()[0]["text"]
        link = "/account/unsubscribe/" + t.split("/account/unsubscribe/")[1].split("/")[0] + "/"
        self.logout()
        self.assertIn("unsubscribed", self.client.get(link).get_data(as_text=True))
        self.assertEqual(self.run_week(MONDAY + 7 * DAY), 0)
        self.client.post(link, data=dict(csrf=self.csrf(), resume="1"))
        self.assertEqual(self.run_week(MONDAY + 14 * DAY), 1)

    def test_claim_is_atomic_across_workers(self):
        l = self.listing()
        self.age(l["id"], published_days=10, updated_days=2, views=40)
        with self.app.app_context():
            uid = l["seller_id"]
            db.execute("INSERT INTO seller_digest_sent(seller_id, week, created_at) VALUES (?,?,?)",
                       (uid, "2026-12-07", MONDAY))   # another worker already took this seller-week
        self.assertEqual(self.run_week(), 0)
        self.assertEqual(self.digests(), [])

    def test_existing_first_look_trigger_still_there(self):
        import app as appmod
        self.assertTrue(callable(appmod._release_first_look_now_and_then))
        self.assertTrue(callable(appmod._send_seller_digests_now_and_then))


if __name__ == "__main__":
    unittest.main()
