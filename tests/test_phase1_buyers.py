"""Phase 1, buyers: sign-up prompts, contact box, buyer demand, email capture, held messages,
seller reminders and the Monday buyer email."""
import datetime
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.test_app import Base, V, M, db  # noqa: E402,F401
from app import guard  # noqa: E402
from app.views import market_account as MA  # noqa: E402

MSG = "Hello, I am interested in this business and would like to learn more about it."
# Monday 7 December 2026, 10:00 Pakistan time (UTC+5)
MONDAY = int(datetime.datetime(2026, 12, 7, 5, 0, tzinfo=datetime.timezone.utc).timestamp())


class BuyersBase(Base):
    def setUp(self):
        super().setUp()
        self.signup("seller@example.com")
        self.lst = self.make_listing(asking_price=480000)
        self.path = M.listing_path(self.lst)
        self.logout()
        self.box = self.app.extensions.setdefault("outbox", [])

    def login(self, email, pw="correct-horse-1"):
        return self.client.post("/login/", data=dict(email=email, password=pw, csrf=self.csrf()))

    def add_user(self, email):
        with self.app.app_context():
            from app import auth
            return auth.create_user(email, "correct-horse-1")

    def add_search(self, uid, category=None, **kw):
        with self.app.app_context():
            cols = dict(user_id=uid, category=category, verified=0, created_at=db.now(), **kw)
            db.execute(f"INSERT INTO saved_searches({', '.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                       tuple(cols.values()))


class SignupPrompts(BuyersBase):
    """Item 5."""
    def test_listing_page_sends_logged_out_buyers_to_signup(self):
        h = self.client.get(self.path).get_data(as_text=True)
        self.assertIn("Create a free account to contact the seller", h)
        self.assertIn("Create a free account to save to your watchlist", h)
        self.assertIn("Already have an account? Log in", h)
        self.assertRegex(h, r'href="/signup/\?next=[^"]*marketplace[^"]*"')
        self.assertRegex(h, r'href="/login/\?next=[^"]*marketplace[^"]*"')
        self.assertNotIn("Log in to contact the seller", h)

    def test_category_page_save_search_goes_to_signup_and_keeps_filters(self):
        h = self.client.get("/businesses-for-sale/saas/?price_max=900000").get_data(as_text=True)
        self.assertIn("Create a free account to save this search", h)
        self.assertIn("Already have an account? Log in", h)
        self.assertIn("price_max%3D900000", h)   # the current page, filters included, is urlencoded into next=
        self.assertRegex(h, r'/signup/\?next=/businesses-for-sale/saas/')


class ContactBox(BuyersBase):
    """Item 10."""
    def test_helper_buttons_and_fields_show(self):
        self.signup("buyer@example.com")
        h = self.client.get(self.path).get_data(as_text=True)
        for q in ("Can you share 12 months of revenue records?", "What traffic sources drive sales?",
                  "Why are you selling?", "What is included in the sale?"):
            self.assertIn(f'data-ask="{q}"', h)
        self.assertIn("Budget range", h)
        self.assertIn("$10k–$50k", h)
        self.assertIn("Have you bought an online business before?", h)
        self.assertIn("phase1-buyers.js", h)
        js = self.client.get("/static/js/phase1-buyers.js")
        self.assertEqual(js.status_code, 200)

    def test_details_are_stored_emailed_and_shown_to_the_seller(self):
        self.signup("buyer@example.com")
        self.client.post(self.path + "inquire/", data=dict(csrf=self.csrf(), message=MSG, budget="$50k–$250k",
                                                           bought_before="yes"))
        with self.app.app_context():
            i = db.query("SELECT * FROM inquiries", one=True)
            self.assertEqual((i["budget"], i["bought_before"]), ("$50k–$250k", "yes"))
        mail = [m for m in self.box if m["to"] == ["seller@example.com"]][-1]
        self.assertIn("Budget range: $50k–$250k", mail["text"])
        self.assertIn("Has bought an online business before: Yes", mail["text"])
        self.logout()
        self.login("seller@example.com")
        page = self.client.get(f"/account/inquiries/{i['id']}/").get_data(as_text=True)
        self.assertIn("Budget range", page)
        self.assertIn("$50k–$250k", page)

    def test_unknown_budget_is_ignored_and_fields_are_optional(self):
        self.signup("buyer@example.com")
        self.client.post(self.path + "inquire/", data=dict(csrf=self.csrf(), message=MSG, budget="a million"))
        with self.app.app_context():
            i = db.query("SELECT * FROM inquiries", one=True)
            self.assertIsNone(i["budget"])
            self.assertIsNone(i["bought_before"])


class BuyerDemand(BuyersBase):
    """Item 12."""
    def test_nothing_shown_below_three_and_shown_from_three(self):
        a, b, c = (self.add_user(f"b{i}@example.com") for i in range(3))
        self.add_search(a, "ecommerce")
        self.add_search(b, None)          # no category matches all
        self.add_search(b, "ecommerce")   # the same person twice counts once
        for url in ("/businesses-for-sale/ecommerce/", "/businesses-for-sale/", "/sell/"):
            self.assertNotIn("buyers have asked", self.client.get(url).get_data(as_text=True))
        self.add_search(c, "ecommerce")
        h = self.client.get("/businesses-for-sale/ecommerce/").get_data(as_text=True)
        self.assertIn("3 buyers have asked to be emailed when a", h)
        self.assertIn("List yours free", h)
        # other categories are only counted from the one search that covers all
        self.assertNotIn("buyers have asked", self.client.get("/businesses-for-sale/apps/").get_data(as_text=True))

    def test_overall_count_on_sell_intro_and_empty_hub(self):
        for i in range(4):
            self.add_search(self.add_user(f"d{i}@example.com"), ["apps", None, "saas", "websites"][i])
        # the hub is only "empty" without live listings
        with self.app.app_context():
            db.execute("UPDATE listings SET status='draft'")
        hub = self.client.get("/businesses-for-sale/").get_data(as_text=True)
        self.assertIn("4 buyers have asked to be emailed when a business is listed", hub)
        sell = self.client.get("/sell/").get_data(as_text=True)
        self.assertIn("4 buyers have asked to be emailed when a business is listed", sell)
        self.assertIn("List yours free", sell)


class EmailCapture(BuyersBase):
    """Item 19."""
    def setUp(self):
        super().setUp()
        with self.app.app_context():
            db.execute("UPDATE listings SET status='draft'")

    def test_forms_show_on_empty_hub_and_category(self):
        h = self.client.get("/businesses-for-sale/").get_data(as_text=True)
        self.assertIn('action="/marketplace/alerts/"', h)
        self.assertIn("Email me new listings", h)
        self.assertNotIn("Get an email when one is listed", h)
        self.assertIn('name="category"', h)
        c = self.client.get("/businesses-for-sale/saas/").get_data(as_text=True)
        self.assertIn('action="/marketplace/alerts/"', c)

    def test_logged_out_creates_account_search_and_sends_confirmation(self):
        self.app.config["REQUIRE_EMAIL_VERIFICATION"] = True
        r = self.client.post("/marketplace/alerts/", data=dict(csrf=self.csrf(), email="New@Example.com",
                                                               category="saas", next="/businesses-for-sale/saas/"))
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.headers["Location"], "/businesses-for-sale/saas/")
        with self.app.app_context():
            u = db.query("SELECT * FROM users WHERE email='new@example.com'", one=True)
            self.assertIsNotNone(u)
            s = db.query("SELECT * FROM saved_searches WHERE user_id=?", (u["id"],))
            self.assertEqual([x["category"] for x in s], ["saas"])
        self.assertTrue(any(m["to"] == ["new@example.com"] and "verify-email" in m["text"] for m in self.box))
        self.assertIn("on the list", self.client.get("/businesses-for-sale/").get_data(as_text=True))
        # this form does not log anyone in
        self.assertEqual(self.client.get("/account/").status_code, 302)

    def test_all_businesses_search_when_no_category(self):
        self.client.post("/marketplace/alerts/", data=dict(csrf=self.csrf(), email="all@example.com", category=""))
        with self.app.app_context():
            s = db.query("SELECT * FROM saved_searches")
            self.assertEqual(len(s), 1)
            self.assertIsNone(s[0]["category"])

    def test_existing_email_gets_the_same_answer_and_no_second_account(self):
        self.add_user("have@example.com")
        self.client.post("/marketplace/alerts/", data=dict(csrf=self.csrf(), email="have@example.com", category="apps"))
        with self.app.app_context():
            self.assertEqual(db.query("SELECT COUNT(*) n FROM users WHERE email='have@example.com'", one=True)["n"], 1)
            self.assertEqual(db.query("SELECT COUNT(*) n FROM saved_searches", one=True)["n"], 1)
        self.assertFalse(any(m["to"] == ["have@example.com"] for m in self.box))   # no welcome email to an existing account

    def test_signed_in_saves_directly_and_only_once(self):
        self.signup("in@example.com")
        for _ in range(2):
            self.client.post("/marketplace/alerts/", data=dict(csrf=self.csrf(), category="apps"))
        with self.app.app_context():
            self.assertEqual(db.query("SELECT COUNT(*) n FROM saved_searches", one=True)["n"], 1)

    def test_protection(self):
        ok = dict(csrf=self.csrf(), email="x@example.com")
        self.assertEqual(self.client.post("/marketplace/alerts/", data=dict(ok, vq_hp="bot")).status_code, 429)
        self.assertEqual(self.client.post("/marketplace/alerts/", data=dict(ok, csrf="wrong")).status_code, 400)
        self.client.post("/marketplace/alerts/", data=dict(csrf=self.csrf(), email="not-an-email"))
        self.client.post("/marketplace/alerts/", data=dict(csrf=self.csrf(), email="a@mailinator.com"))
        self.client.post("/marketplace/alerts/", data=dict(csrf=self.csrf(), email="x@example.com", category="nope"))
        with self.app.app_context():
            self.assertEqual(db.query("SELECT COUNT(*) n FROM users WHERE email NOT IN "
                                      "('seller@example.com')", one=True)["n"], 0)

    def test_rate_limit(self):
        self.app.config["TEST_RATE_LIMITS"] = True
        codes = [self.client.post("/marketplace/alerts/", data=dict(csrf=self.csrf(), email=f"r{i}@example.com")).status_code
                 for i in range(10)]
        self.assertIn(429, codes)
        self.assertEqual(codes[0], 302)


class HeldMessages(BuyersBase):
    """Item 20a and 20b."""
    def setUp(self):
        super().setUp()
        self.app.config["REQUIRE_EMAIL_VERIFICATION"] = True
        self.other = self.make_listing(category="saas", title="Another dental booking tool for clinics", asking_price=250000)

    def test_unconfirmed_buyer_message_is_held_then_released_on_verify(self):
        self.signup("buyer@example.com")
        with self.app.app_context():
            self.assertTrue(guard.needs_verification(db.query("SELECT * FROM users WHERE email='buyer@example.com'", one=True)))
        r = self.client.post(self.path + "inquire/", data=dict(csrf=self.csrf(), message=MSG, budget="$250k+"),
                             follow_redirects=True)
        self.assertRegex(r.get_data(as_text=True), r"Confirm your email and we(&#39;|')ll send it")
        with self.app.app_context():
            h = db.query("SELECT * FROM held_inquiries", one=True)
            self.assertEqual((h["message"], h["budget"], h["released_at"]), (MSG, "$250k+", None))
            self.assertEqual(db.query("SELECT COUNT(*) n FROM inquiries", one=True)["n"], 0)
            uid = h["buyer_id"]
        self.assertFalse(any("New inquiry" in m["subject"] for m in self.box))
        inbox = self.client.get("/account/inquiries/").get_data(as_text=True)
        self.assertIn("Waiting to be sent", inbox)
        self.assertRegex(inbox, r"Confirm your email and we(&#39;|')ll send it")
        # typing it again does not make a second held message
        self.client.post(self.path + "inquire/", data=dict(csrf=self.csrf(), message=MSG + " Thanks."))
        with self.app.app_context():
            self.assertEqual(db.query("SELECT COUNT(*) n FROM held_inquiries", one=True)["n"], 1)
            tok = guard.verify_token(db.query("SELECT * FROM users WHERE id=?", (uid,), one=True))
        # the seller sees nothing yet
        self.logout()
        self.login("seller@example.com")
        self.assertNotIn("buyer@example.com", self.client.get("/account/inquiries/").get_data(as_text=True))
        self.logout()
        # confirming the email sends it on
        self.client.get(f"/verify-email/{tok}/")
        with self.app.app_context():
            i = db.query("SELECT * FROM inquiries", one=True)
            self.assertEqual((i["message"], i["budget"]), (MSG + " Thanks.", None))
            self.assertIsNotNone(db.query("SELECT released_at FROM held_inquiries", one=True)["released_at"])
        seller_mail = [m for m in self.box if m["to"] == ["seller@example.com"] and "New inquiry" in m["subject"]]
        self.assertEqual(len(seller_mail), 1)
        self.assertIn(MSG, seller_mail[0]["text"])
        # and never twice
        with self.app.app_context():
            self.assertEqual(MA.release_held_inquiries(), 0)
        self.assertEqual(len([m for m in self.box if m["to"] == ["seller@example.com"] and "New inquiry" in m["subject"]]), 1)
        # the buyer was told it was sent
        self.assertTrue(any(m["to"] == ["buyer@example.com"] and "was sent to the seller" in m["subject"] for m in self.box))

    def test_two_workers_release_a_held_message_once(self):
        self.signup("buyer@example.com")
        self.client.post(self.path + "inquire/", data=dict(csrf=self.csrf(), message=MSG))
        with self.app.app_context():
            conn = db.get_db()
            sql = "UPDATE held_inquiries SET released_at=? WHERE id=1 AND released_at IS NULL"
            self.assertEqual((conn.execute(sql, (1,)).rowcount, conn.execute(sql, (1,)).rowcount), (1, 0))

    def test_sweep_releases_when_email_was_confirmed_another_way(self):
        self.signup("buyer@example.com")
        self.client.post(self.path + "inquire/", data=dict(csrf=self.csrf(), message=MSG))
        with self.app.app_context():
            self.assertEqual(MA.release_held_inquiries(), 0)   # still unconfirmed
            db.execute("UPDATE users SET email_verified_at=? WHERE email='buyer@example.com'", (db.now(),))
            self.assertEqual(MA.release_held_inquiries(), 1)

    def test_confirmation_email_to_buyer_with_similar_listings_and_save_button(self):
        self.app.config["REQUIRE_EMAIL_VERIFICATION"] = False
        self.signup("buyer@example.com")
        self.client.post(self.path + "inquire/", data=dict(csrf=self.csrf(), message=MSG))
        mail = [m for m in self.box if m["to"] == ["buyer@example.com"] and "was sent to the seller" in m["subject"]]
        self.assertEqual(len(mail), 1)
        self.assertIn(self.lst["title"][:40], mail[0]["subject"])
        self.assertIn("Another dental booking tool for clinics", mail[0]["text"])    # the similar listing
        self.assertNotIn(self.lst["title"] + " (", mail[0]["text"])                   # not the same listing
        self.assertIn("Save this search", mail[0]["html"])
        self.assertEqual(mail[0]["text"].count("/marketplace/saas/"), 1)

    def test_similar_listings_skip_first_look_for_buyers_without_pro(self):
        self.app.config["REQUIRE_EMAIL_VERIFICATION"] = False
        self.app.config["PRO_FIRST_LOOK_HOURS"] = 72
        self.signup("buyer@example.com")
        with self.app.app_context():
            db.execute("UPDATE listings SET published_at=?", (db.now() - 80 * 3600,))
            db.execute("UPDATE listings SET published_at=? WHERE id=?", (db.now() - 3600, self.other["id"]))
        self.client.post(self.path + "inquire/", data=dict(csrf=self.csrf(), message=MSG))
        mail = [m for m in self.box if m["to"] == ["buyer@example.com"] and "was sent" in m["subject"]][0]
        self.assertNotIn("Another dental booking tool", mail["text"])


class SellerReminders(BuyersBase):
    """Item 20c."""
    def make_inquiry(self, age_hours, now):
        buyer = self.add_user("buyer@example.com")
        with self.app.app_context():
            return db.execute("INSERT INTO inquiries(listing_id, buyer_id, message, created_at) VALUES (?,?,?,?)",
                              (self.lst["id"], buyer, MSG, now - age_hours * 3600))

    def reminders(self):
        return [m for m in self.box if "waiting for your reply" in m["subject"]]

    def test_24_and_72_hour_reminders_each_once(self):
        now = db.now()
        self.make_inquiry(25, now)
        with self.app.app_context():
            self.assertEqual(MA.send_inquiry_reminders(now), 1)
            self.assertEqual(MA.send_inquiry_reminders(now), 0)            # claimed once
            self.assertEqual(MA.send_inquiry_reminders(now + 3600), 0)
            self.assertEqual(MA.send_inquiry_reminders(now + 48 * 3600), 1)   # 73 hours old now
            self.assertEqual(MA.send_inquiry_reminders(now + 49 * 3600), 0)
        self.assertEqual(len(self.reminders()), 2)
        self.assertEqual(self.reminders()[0]["to"], ["seller@example.com"])
        self.assertIn("24 hours", self.reminders()[0]["text"])
        self.assertIn("72 hours", self.reminders()[1]["text"])

    def test_nothing_before_24_hours_after_a_reply_or_for_old_messages(self):
        now = db.now()
        iid = self.make_inquiry(10, now)
        with self.app.app_context():
            self.assertEqual(MA.send_inquiry_reminders(now), 0)
            seller = db.query("SELECT id FROM users WHERE email='seller@example.com'", one=True)["id"]
            db.execute("INSERT INTO messages(inquiry_id, sender_id, body, created_at) VALUES (?,?,?,?)",
                       (iid, seller, "Thanks for writing", now))
            self.assertEqual(MA.send_inquiry_reminders(now + 30 * 3600), 0)    # answered
            db.execute("DELETE FROM messages")
            db.execute("UPDATE inquiries SET created_at=? WHERE id=?", (now - 20 * 86400, iid))
            self.assertEqual(MA.send_inquiry_reminders(now), 0)                # months-old messages are not chased
        self.assertEqual(self.reminders(), [])

    def test_two_workers_claim_a_reminder_once(self):
        now = db.now()
        iid = self.make_inquiry(30, now)
        with self.app.app_context():
            conn = db.get_db()
            first = conn.execute("UPDATE inquiries SET remind24_at=? WHERE id=? AND remind24_at IS NULL", (now, iid)).rowcount
            second = conn.execute("UPDATE inquiries SET remind24_at=? WHERE id=? AND remind24_at IS NULL", (now, iid)).rowcount
            self.assertEqual((first, second), (1, 0))

    def test_hook_is_a_sibling_of_the_first_look_hook(self):
        import app as appmod
        self.assertTrue(callable(appmod._release_first_look_now_and_then))
        self.assertTrue(callable(appmod._buyer_jobs_now_and_then))
        with self.app.app_context():
            MA.run_buyer_jobs()   # runs all three jobs without error on an empty day


class WeeklyEmail(BuyersBase):
    """Item 24."""
    def setUp(self):
        super().setUp()
        self.buyer = self.add_user("buyer@example.com")
        with self.app.app_context():
            db.execute("UPDATE listings SET published_at=? WHERE id=?", (MONDAY - 2 * 86400, self.lst["id"]))

    def digests(self):
        return [m for m in self.box if "Your week on" in m["subject"]]

    def run_week(self, ts=MONDAY):
        with self.app.app_context():
            return MA.send_weekly_digests(ts)

    def test_sends_new_matching_listing_once_with_valuation_link_and_unsubscribe(self):
        self.add_search(self.buyer, "saas")
        self.assertEqual(self.run_week(), 1)
        self.assertEqual(self.run_week(), 0)                      # the user-week is claimed
        self.assertEqual(self.run_week(MONDAY + 3600), 0)
        m = self.digests()[0]
        self.assertEqual(m["to"], ["buyer@example.com"])
        self.assertIn(self.lst["title"], m["text"])
        self.assertIn("/tools/", m["text"])
        self.assertRegex(m["text"], r"/unsubscribe/weekly/\d+-[0-9a-f]+/")
        self.assertIn("List-Unsubscribe", m["headers"])

    def test_nothing_to_report_means_no_email(self):
        self.add_search(self.buyer, "apps")                        # no apps listed
        self.add_user("nosearch@example.com")                      # no search, no watchlist
        self.assertEqual(self.run_week(), 0)
        self.assertEqual(self.digests(), [])
        with self.app.app_context():
            row = db.query("SELECT * FROM weekly_digest", one=True)
            self.assertEqual(row["sent"], 0)

    def test_only_mondays_from_nine_am_pakistan_time(self):
        self.add_search(self.buyer, "saas")
        sunday = MONDAY - 86400
        monday_early = MONDAY - 2 * 3600                           # 08:00 in Pakistan
        self.assertEqual(self.run_week(sunday), 0)
        self.assertEqual(self.run_week(monday_early), 0)
        self.assertEqual(self.run_week(MONDAY), 1)

    def test_old_listings_are_not_news(self):
        self.add_search(self.buyer, "saas")
        with self.app.app_context():
            db.execute("UPDATE listings SET published_at=?", (MONDAY - 9 * 86400,))
        self.assertEqual(self.run_week(), 0)

    def test_price_drop_and_sold_on_watchlist(self):
        with self.app.app_context():
            db.execute("INSERT INTO watchlist(user_id, listing_id, created_at, last_price) VALUES (?,?,?,?)",
                       (self.buyer, self.lst["id"], MONDAY - 5 * 86400, 480000))
            db.execute("UPDATE listings SET published_at=? WHERE id=?", (MONDAY - 20 * 86400, self.lst["id"]))
            db.execute("UPDATE listings SET asking_price=400000 WHERE id=?", (self.lst["id"],))
            MA.notify_watchers(self.lst["id"])
            db.execute("UPDATE listing_price_drops SET changed_at=?", (MONDAY - 86400,))
        self.assertEqual(self.run_week(), 1)
        t = self.digests()[0]["text"]
        self.assertIn("Price drops on your watchlist", t)
        self.assertIn("$480,000", t)
        self.assertIn("$400,000", t)
        self.assertNotIn("New listings that match", t)
        # next week: it sold
        with self.app.app_context():
            M.set_status(self.lst["id"], "sold", by="test")
            db.execute("UPDATE seo_change_log SET changed_at=? WHERE new_value='sold'", (MONDAY + 6 * 86400,))
        self.assertEqual(self.run_week(MONDAY + 7 * 86400), 1)
        self.assertIn("Sold on your watchlist", self.digests()[1]["text"])

    def test_first_look_listings_are_left_out_for_users_without_pro(self):
        self.app.config["PRO_FIRST_LOOK_HOURS"] = 72
        self.add_search(self.buyer, "saas")
        import time
        now = int(time.time())
        with self.app.app_context():
            db.execute("UPDATE listings SET published_at=? WHERE id=?", (now - 3600, self.lst["id"]))
            self.assertEqual(MA.send_weekly_digests(MONDAY), 0)   # a free user, listing in first look at that moment
        self.assertEqual(self.digests(), [])

    def test_first_look_listings_are_included_when_everyone_has_pro(self):
        import time
        self.app.config["PRO_FIRST_LOOK_HOURS"] = 72
        self.app.config["PRO_FREE_UNTIL"] = "2099-01-01"            # launch offer: every signed-in user has Pro
        self.add_search(self.buyer, "saas")
        with self.app.app_context():
            db.execute("UPDATE listings SET published_at=? WHERE id=?", (int(time.time()) - 3600, self.lst["id"]))
            self.assertEqual(MA.send_weekly_digests(MONDAY), 1)

    def test_unsubscribe_link_works_logged_out_and_stops_the_email(self):
        self.add_search(self.buyer, "saas")
        with self.app.app_context():
            url = "/unsubscribe/weekly/" + MA.unsub_token(self.buyer) + "/"
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertIn("You're unsubscribed", r.get_data(as_text=True))
        with self.app.app_context():
            self.assertEqual(db.query("SELECT weekly_opt_out FROM users WHERE id=?", (self.buyer,), one=True)[0], 1)
        self.assertEqual(self.run_week(), 0)
        # turn back on
        self.client.post(url, data=dict(resume="1", csrf=self.csrf()))
        self.assertEqual(self.run_week(), 1)

    def test_one_click_post_and_bad_token(self):
        with self.app.app_context():
            url = "/unsubscribe/weekly/" + MA.unsub_token(self.buyer) + "/"
        self.assertEqual(self.client.post(url, data={"List-Unsubscribe": "One-Click"}).status_code, 200)
        with self.app.app_context():
            self.assertEqual(db.query("SELECT weekly_opt_out FROM users WHERE id=?", (self.buyer,), one=True)[0], 1)
        self.assertEqual(self.client.get("/unsubscribe/weekly/1-abc/").status_code, 404)
        self.assertEqual(self.client.get("/unsubscribe/weekly/garbage/").status_code, 404)

    def test_unconfirmed_emails_are_skipped_when_confirmation_is_required(self):
        self.app.config["REQUIRE_EMAIL_VERIFICATION"] = True
        self.add_search(self.buyer, "saas")
        self.assertEqual(self.run_week(), 0)
        with self.app.app_context():
            db.execute("UPDATE users SET email_verified_at=? WHERE id=?", (db.now(), self.buyer))
        self.assertEqual(self.run_week(), 1)

    def test_a_sellers_own_listing_is_not_news_to_them(self):
        seller = 1
        self.add_search(seller, "saas")
        self.assertEqual(self.run_week(), 0)


if __name__ == "__main__":
    unittest.main()
