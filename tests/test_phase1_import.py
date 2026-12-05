"""Phase 1 import: paste a listing from elsewhere (parser, form fill, signed-out flow) and the concierge listing."""
import datetime
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.test_app import Base, V, M, db  # noqa: E402,F401
from app import listing_import as L  # noqa: E402

TODAY = datetime.date(2026, 12, 5)


def parse(text):
    return L.parse(text, today=TODAY)


class Parser(unittest.TestCase):
    def test_shopify_store_monthly_figures_and_junk_removed(self):
        r = parse("Profitable Shopify dropshipping store\nAsking Price: $85,000\nNet profit: $4,200 per month\n"
                  "Revenue: $18.5k/mo\nWatchlist\nContact seller\nSelling pet products with strong repeat customers.")
        self.assertEqual((r["asking_price"], r["monthly_revenue"], r["monthly_profit"]), (85000, 18500, 4200))
        self.assertEqual(r["category"], "ecommerce")
        self.assertEqual(r["title"], "Profitable Shopify dropshipping store")
        self.assertNotIn("Watchlist", r["description"])
        self.assertNotIn("Contact seller", r["description"])
        self.assertIn("repeat customers", r["description"])
        self.assertNotIn("Profitable Shopify dropshipping store", r["description"])

    def test_yearly_figures_divided_by_twelve_and_established_year(self):
        r = parse("Title: Niche hiking blog\nEstablished 2021\nPrice: $45,000\nAnnual revenue: $60,000\n"
                  "Annual net profit: $36,000\nAdSense and affiliate income.")
        self.assertEqual((r["monthly_revenue"], r["monthly_profit"]), (5000, 3000))
        self.assertEqual(r["age_years"], 5.0)
        self.assertEqual(r["title"], "Niche hiking blog")
        self.assertEqual(r["category"], "websites")
        self.assertNotIn("Title:", r["description"])

    def test_m_suffix_mrr_and_sde(self):
        r = parse("B2B SaaS for dental clinics\n$1.2M asking\nMRR $25k, SDE $14,000/mo\nRunning for 4 years.")
        self.assertEqual(r["asking_price"], 1200000)
        self.assertEqual((r["monthly_revenue"], r["monthly_profit"]), (25000, 14000))
        self.assertEqual((r["age_years"], r["category"]), (4.0, "saas"))

    def test_k_suffix_and_months_old(self):
        r = parse("Weekly newsletter with 12,000 subscribers\nAsking price $120k. Monthly profit $6.5k. Monthly revenue $9k. 18 months old")
        self.assertEqual((r["asking_price"], r["monthly_profit"], r["monthly_revenue"]), (120000, 6500, 9000))
        self.assertEqual((r["age_years"], r["category"]), (1.5, "newsletters"))

    def test_trailing_twelve_months_is_yearly(self):
        r = parse("Content site for sale\nRevenue: $120,000 last 12 months\nProfit: $70,000 TTM\nPrice $250,000\nIn business for 6 years and 3 months.")
        self.assertEqual((r["monthly_revenue"], r["monthly_profit"], r["asking_price"]), (10000, 5833, 250000))
        self.assertEqual(r["age_years"], 6.2)

    def test_app_with_launch_date_and_currency_words(self):
        r = parse("iOS app for habit tracking\nListed for US$ 30,000\nRevenue $1,100 monthly, profit $800 monthly\nLaunched in March 2023")
        self.assertEqual((r["asking_price"], r["monthly_revenue"], r["monthly_profit"]), (30000, 1100, 800))
        self.assertEqual((r["age_years"], r["category"]), (3.0, "apps"))

    def test_ai_category(self):
        r = parse("AI-powered writing assistant built on OpenAI and ChatGPT\nAsking $60,000\nProfit $2,000 a month")
        self.assertEqual(r["category"], "ai-businesses")
        self.assertEqual((r["asking_price"], r["monthly_profit"]), (60000, 2000))

    def test_missing_fields_are_left_out(self):
        r = parse("Lovely little business that I run from home. Happy customers and good reviews all round.")
        for k in ("asking_price", "monthly_revenue", "monthly_profit", "age_years", "category"):
            self.assertNotIn(k, r)
        self.assertIn("title", r)

    def test_empty_and_junk_only_text(self):
        self.assertEqual(parse(""), {})
        self.assertEqual(parse("   \n\n  "), {})
        self.assertEqual(parse("Watchlist\nContact seller\nShare"), {})

    def test_product_price_is_not_the_asking_price(self):
        r = parse("Membership site\nPrice: $29/mo for members\nAsking price: $15,000")
        self.assertEqual(r["asking_price"], 15000)

    def test_amount_without_period_is_skipped_but_default_used_when_clear(self):
        self.assertNotIn("monthly_revenue", parse("Great site\nRevenue: $9,000\nAsking $20,000"))
        self.assertEqual(parse("Great site\nRevenue: $9,000\nProfit $2,000 per month")["monthly_revenue"], 9000)

    def test_amounts_with_commas_decimals_and_million_word(self):
        r = parse("Marketplace platform\nAsking price: $2.5 million\nNet profit: $41,666.67 per month")
        self.assertEqual((r["asking_price"], r["monthly_profit"]), (2500000, 41667))

    def test_long_first_line_is_cut_to_a_title_and_kept_in_description(self):
        text = "A very profitable ecommerce store selling premium pet accessories to loyal repeat customers across the USA and Canada. Asking $40,000."
        r = parse(text)
        self.assertLessEqual(len(r["title"]), 90)
        self.assertIn("Asking $40,000", r["description"])
        self.assertEqual(r["asking_price"], 40000)

    def test_established_years_ago_and_age_label(self):
        self.assertEqual(parse("Blog\nEstablished 3 years ago")["age_years"], 3.0)
        self.assertEqual(parse("Site\nSite age: 2 years 6 months")["age_years"], 2.5)
        self.assertNotIn("age_years", parse("Founder has 10 years of experience in retail."))

    def test_parse_amount(self):
        self.assertEqual(L.parse_amount("$12,500"), 12500)
        self.assertEqual(L.parse_amount("12.5k"), 12500)
        self.assertEqual(L.parse_amount("1.2M"), 1200000)
        self.assertIsNone(L.parse_amount("lots"))

    def test_merge_never_overwrites_typed_values(self):
        found = parse("Shopify store\nAsking $50,000\nProfit $3,000/mo\nRevenue $9,000/mo")
        data, filled = L.merge({"title": "My own title typed already", "asking_price": 70000, "monthly_profit": None}, found)
        self.assertEqual(data["title"], "My own title typed already")
        self.assertEqual(data["asking_price"], 70000)
        self.assertEqual(data["monthly_profit"], 3000)
        self.assertNotIn("title", filled)
        self.assertNotIn("asking_price", filled)
        self.assertIn("monthly_profit", filled)
        data, filled = L.merge({"asking_price": 0}, found)        # a typed zero is still typed
        self.assertEqual(data["asking_price"], 0)

    def test_no_network_or_ai_imports(self):
        src = open(L.__file__).read()
        for bad in ("urllib", "requests", "socket", "anthropic", "openai", "http.client"):
            self.assertNotIn("import " + bad, src)


SNIPPET = ("Profitable Shopify pet accessories store\nAsking Price: $85,000\nNet profit: $4,200 per month\n"
           "Revenue: $18.5k/mo\nWatchlist\nContact seller\nEstablished 2021. Loyal repeat customers.")


class PasteIntoForm(Base):
    def post_paste(self, text=SNIPPET, **extra):
        data = dict(csrf=self.csrf(), paste=text)
        data.update(extra)
        return self.client.post("/sell/import/", data=data)

    def test_signed_in_form_is_filled_and_says_how_many(self):
        self.signup()
        r = self.post_paste()
        self.assertEqual(r.status_code, 200)
        html = r.get_data(as_text=True)
        self.assertIn("We filled in 7 fields from your text. Check every figure.", html)
        self.assertIn('value="85000"', html)
        self.assertIn('name="monthly_profit"', html)
        self.assertRegex(html, r'id="l-profit"[^>]*value="4200"')
        self.assertRegex(html, r'name="seg_amount_0"[^>]*value="18500"')
        self.assertRegex(html, r'name="age_years"[^>]*value="5"')
        self.assertRegex(html, r'<option value="ecommerce" selected>')
        self.assertIn("Profitable Shopify pet accessories store", html)
        self.assertIn("Loyal repeat customers", html)
        self.assertNotIn("Watchlist", html)
        self.assertIn("Only paste a listing you own.", html)
        self.assertRegex(html, r'name="costs_total"[^>]*value="14300"')

    def test_typed_fields_are_never_overwritten(self):
        self.signup()
        r = self.post_paste(title="My own typed title here", asking_price="99000", category="saas")
        html = r.get_data(as_text=True)
        self.assertIn('value="My own typed title here"', html)
        self.assertIn('value="99000"', html)
        self.assertNotIn('value="85000"', html)
        self.assertRegex(html, r'<option value="saas" selected>')
        self.assertRegex(html, r'id="l-profit"[^>]*value="4200"')
        self.assertIn("We filled in 4 fields", html)

    def test_typed_description_is_kept(self):
        self.signup()
        r = self.post_paste(description="This is what I already wrote about my business.")
        html = r.get_data(as_text=True)
        self.assertIn("This is what I already wrote about my business.", html)
        self.assertNotIn("Loyal repeat customers", html)

    def test_nothing_found_message_and_empty_paste(self):
        self.signup()
        html = self.post_paste("Hello there").get_data(as_text=True)
        self.assertIn("We filled in 1 field", html)       # only the title and description are found
        html = self.post_paste("").get_data(as_text=True)
        self.assertIn("Paste the text of your listing first", html)
        html = self.post_paste("Watchlist\nShare").get_data(as_text=True)
        self.assertIn("find any new details", html)

    def test_get_redirects_and_csrf_required(self):
        self.assertEqual(self.client.get("/sell/import/").status_code, 302)
        r = self.client.post("/sell/import/", data=dict(paste=SNIPPET))
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.post_paste(vq_hp="spam").status_code, 429)

    def test_rate_limit(self):
        self.app.config["TEST_RATE_LIMITS"] = True
        for _ in range(30):
            self.assertEqual(self.post_paste().status_code, 200)
        self.assertEqual(self.post_paste().status_code, 429)

    def test_form_and_intro_show_the_paste_box_and_note(self):
        intro = self.client.get("/sell/").get_data(as_text=True)
        self.assertIn("Already listed elsewhere? Paste your listing", intro)
        self.assertIn('action="/sell/import/"', intro)
        self.assertIn("Only paste a listing you own.", intro)
        self.signup()
        form = self.client.get("/sell/").get_data(as_text=True)
        self.assertIn("Already listed elsewhere? Paste your listing", form)
        self.assertIn('formaction="/sell/import/"', form)
        self.assertIn("Only paste a listing you own.", form)

    def test_signed_out_paste_then_inline_signup_creates_listing(self):
        html = self.post_paste().get_data(as_text=True)
        self.assertIn("We filled in 7 fields", html)
        self.assertIn("5. Create your free account", html)
        self.assertIn('action="/sell/"', html)
        self.assertIn('name="from" value="valuation"', html)
        desc = ("Loyal repeat customers buy pet accessories from the store every month. " * 4).strip()
        r = self.client.post("/sell/", data=dict(
            csrf=self.csrf(), **{"from": "valuation"}, category="ecommerce", title="Profitable Shopify pet accessories store",
            description=desc, asking_price="85000", age_years="5", monthly_profit="4200", seg_name_0="Store",
            seg_amount_0="18500", costs_total="14300", intent="draft", email="newseller@example.com",
            password="correct-horse-1", agree="1"))
        self.assertEqual(r.status_code, 302, r.data[:300])
        with self.app.app_context():
            l = db.query("SELECT * FROM listings", one=True)
            u = db.query("SELECT * FROM users WHERE email='newseller@example.com'", one=True)
            self.assertEqual((l["seller_id"], l["asking_price"], l["monthly_profit"]), (u["id"], 85000, 4200))

    def test_signed_out_import_keeps_typed_email(self):
        html = self.post_paste(email="typed@example.com").get_data(as_text=True)
        self.assertIn('value="typed@example.com"', html)


class Concierge(Base):
    def setUp(self):
        super().setUp()
        self.box = self.app.extensions.setdefault("outbox", [])

    def post_req(self, **kw):
        data = dict(csrf=self.csrf(), website_url="https://www.petshop-example.com", asking_price="$40,000",
                    email="seller@example.com", agree="1")
        data.update(kw)
        return self.client.post("/sell/concierge/", data=data)

    def rows(self):
        with self.app.app_context():
            return [dict(r) for r in db.query("SELECT * FROM concierge_requests ORDER BY id")]

    def test_page_loads_and_is_linked(self):
        page = self.client.get("/sell/concierge/").get_data(as_text=True)
        self.assertIn("We'll write your listing for you", page)
        self.assertIn('name="website_url"', page)
        self.assertIn('name="asking_price"', page)
        self.assertIn('name="monthly_revenue"', page)
        self.assertIn('name="note"', page)
        self.assertIn("noindex", self.client.get("/sell/concierge/").headers.get("X-Robots-Tag", ""))
        self.assertIn('href="/sell/concierge/"', self.client.get("/sell/").get_data(as_text=True))
        self.assertIn('href="/sell/concierge/"', self.client.get("/businesses-for-sale/").get_data(as_text=True))   # empty hub

    def test_result_box_links_to_concierge(self):
        r = self.client.post("/tools/result/website/", data={k: str(v) for k, v in V.EXAMPLES["website"].items()},
                             headers={"Accept": "application/json"})
        self.assertIn('href="/sell/concierge/"', r.get_json()["html"])

    def test_signed_out_creates_unverified_account_request_and_emails(self):
        self.app.config["REQUIRE_EMAIL_VERIFICATION"] = True
        r = self.post_req(monthly_revenue="5k", monthly_profit="2000", note="Pet accessories shop")
        self.assertEqual(r.status_code, 200)
        html = r.get_data(as_text=True)
        self.assertIn("Within two business days", html)
        self.assertIn("Nothing goes live until you confirm", html)
        (row,) = self.rows()
        self.assertEqual((row["status"], row["asking_price"], row["monthly_revenue"], row["monthly_profit"], row["email"]),
                         ("new", 40000, 5000, 2000, "seller@example.com"))
        with self.app.app_context():
            u = db.query("SELECT * FROM users WHERE email='seller@example.com'", one=True)
            self.assertIsNone(u["email_verified_at"])
            self.assertEqual(row["user_id"], u["id"])
        subjects = [m["subject"] for m in self.box]
        self.assertTrue(any("confirm your email" in s for s in subjects), subjects)       # normal verification email
        admin = [m for m in self.box if m["subject"].startswith("Concierge request")]
        self.assertEqual(len(admin), 1)
        self.assertIn("admin@example.com", admin[0]["to"])
        self.assertIn("petshop-example.com", admin[0]["text"])
        self.assertIn(f"/admin/concierge/{row['id']}/", admin[0]["text"])

    def test_signed_in_uses_account_and_existing_email_reuses_user(self):
        self.signup("me@example.com")
        self.post_req(email="ignored@example.com")
        (row,) = self.rows()
        self.assertEqual(row["email"], "me@example.com")
        self.logout()
        self.post_req(email="me@example.com")
        with self.app.app_context():
            self.assertEqual(db.query("SELECT COUNT(*) n FROM users", one=True)["n"], 1)
        self.assertEqual(len(self.rows()), 2)

    def test_validation(self):
        for kw, text in ((dict(website_url="nonsense"), "website address"), (dict(asking_price="lots"), "Enter a number"),
                         (dict(asking_price=""), "Enter a number"), (dict(email="nope"), "valid email"),
                         (dict(email="x@mailinator.com"), "regular email"), (dict(agree=""), "accept the terms"),
                         (dict(monthly_profit="abc"), "Enter a number")):
            r = self.post_req(**kw)
            self.assertEqual(r.status_code, 422, kw)
            self.assertIn(text, r.get_data(as_text=True))
        self.assertEqual(self.rows(), [])

    def test_csrf_honeypot_and_rate_limits(self):
        r = self.client.post("/sell/concierge/", data=dict(website_url="example.com", asking_price="5000",
                                                          email="a@example.com", agree="1"))
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.post_req(vq_hp="spam").status_code, 429)
        self.assertEqual(self.rows(), [])
        self.app.config["TEST_RATE_LIMITS"] = True
        for i in range(3):
            self.assertEqual(self.post_req().status_code, 200)         # same email, 3 an hour
        self.assertEqual(self.post_req().status_code, 429)
        self.assertEqual(self.post_req(email="p4@example.com").status_code, 200)
        self.assertEqual(self.post_req(email="p5@example.com").status_code, 429)   # five an hour per connection

    def test_open_request_limit_per_account(self):
        self.signup("me@example.com")
        for _ in range(5):
            self.assertEqual(self.post_req().status_code, 200)
        r = self.post_req()
        self.assertEqual(r.status_code, 422)
        self.assertIn("several requests waiting", r.get_data(as_text=True))

    def test_url_without_scheme_is_accepted(self):
        self.post_req(website_url="petshop-example.com/store")
        self.assertEqual(self.rows()[0]["website_url"], "https://petshop-example.com/store")


class ConciergeAdmin(Base):
    def setUp(self):
        super().setUp()
        self.box = self.app.extensions.setdefault("outbox", [])
        self.client.post("/sell/concierge/", data=dict(
            csrf=self.csrf(), website_url="https://dailybeehive-newsletter.com", asking_price="25000",
            email="seller@example.com", monthly_revenue="1500", monthly_profit="900",
            note="A weekly email newsletter about bees", agree="1"))
        self.logout()

    def admin(self):
        self.signup("admin@example.com")

    def test_admin_only_and_in_menu(self):
        self.assertEqual(self.client.get("/admin/concierge/").status_code, 302)
        self.signup("user@example.com")
        self.assertEqual(self.client.get("/admin/concierge/").status_code, 404)
        self.assertEqual(self.client.post("/admin/concierge/1/draft/", data=dict(csrf=self.csrf())).status_code, 404)
        self.logout()
        self.admin()
        page = self.client.get("/admin/concierge/").get_data(as_text=True)
        self.assertIn('href="/admin/concierge/"', page)
        self.assertIn("dailybeehive-newsletter.com", page)
        self.assertIn("seller@example.com", page)
        self.assertIn("/admin/listings/", self.client.get("/admin/").get_data(as_text=True))
        self.assertIn('href="/admin/concierge/"', self.client.get("/admin/").get_data(as_text=True))

    def test_detail_page_guesses_category(self):
        self.admin()
        page = self.client.get("/admin/concierge/1/").get_data(as_text=True)
        self.assertIn("Create draft for seller", page)
        self.assertRegex(page, r'<option value="newsletters" selected>')
        self.assertEqual(self.client.get("/admin/concierge/99/").status_code, 404)

    def test_create_draft_owned_by_seller_and_emails_link(self):
        self.admin()
        before = len(self.box)
        r = self.client.post("/admin/concierge/1/draft/", data=dict(csrf=self.csrf(), category="newsletters"))
        self.assertEqual(r.status_code, 302)
        with self.app.app_context():
            l = db.query("SELECT * FROM listings", one=True)
            u = db.query("SELECT * FROM users WHERE email='seller@example.com'", one=True)
            req = db.query("SELECT * FROM concierge_requests", one=True)
            self.assertEqual((l["seller_id"], l["status"], l["category"]), (u["id"], "draft", "newsletters"))
            self.assertEqual((l["asking_price"], l["monthly_revenue"], l["monthly_profit"]), (25000, 1500, 900))
            self.assertEqual(l["website_url"], "https://dailybeehive-newsletter.com")
            self.assertEqual((req["status"], req["listing_id"]), ("sent", l["id"]))
            self.assertEqual(db.query("SELECT is_seller FROM users WHERE id=?", (u["id"],), one=True)[0], 1)
            lid = l["id"]
        mail = [m for m in self.box[before:] if m["to"] == ["seller@example.com"]]
        self.assertEqual(len(mail), 1)
        self.assertIn(f"/account/listings/{lid}/edit/", mail[0]["text"])
        self.assertIn("Nothing goes live until you submit it", mail[0]["text"])
        self.assertNotIn("/marketplace/", mail[0]["text"])
        # a second press does not make a second draft
        self.client.post("/admin/concierge/1/draft/", data=dict(csrf=self.csrf()))
        with self.app.app_context():
            self.assertEqual(db.query("SELECT COUNT(*) n FROM listings", one=True)["n"], 1)

    def test_draft_is_not_public_and_seller_can_open_it(self):
        self.admin()
        self.client.post("/admin/concierge/1/draft/", data=dict(csrf=self.csrf(), title="Weekly newsletter about beekeeping",
                                                                description="Short text the team wrote."))
        self.logout()
        with self.app.app_context():
            lid = db.query("SELECT id FROM listings", one=True)["id"]
        self.assertEqual(self.client.get("/businesses-for-sale/newsletters/").status_code, 200)
        self.assertNotIn("beekeeping", self.client.get("/businesses-for-sale/newsletters/").get_data(as_text=True))
        self.assertEqual(self.client.get(f"/account/listings/{lid}/edit/").status_code, 302)   # needs login
        self.client.post("/forgot-password/", data=dict(csrf=self.csrf(), email="seller@example.com"))
        tok = re.search(r"/reset-password/([0-9a-f]+)/", self.box[-1]["text"]).group(1)
        self.client.post(f"/reset-password/{tok}/", data=dict(csrf=self.csrf(), new_password="new-seller-pass-1",
                                                             confirm_password="new-seller-pass-1"))
        self.client.post("/login/", data=dict(csrf=self.csrf(), email="seller@example.com", password="new-seller-pass-1"))
        page = self.client.get(f"/account/listings/{lid}/edit/").get_data(as_text=True)
        self.assertIn("Weekly newsletter about beekeeping", page)
        self.assertIn('value="25000"', page)

    def test_unverified_seller_gets_confirm_link_in_draft_email(self):
        self.app.config["REQUIRE_EMAIL_VERIFICATION"] = True
        self.client.post("/sell/concierge/", data=dict(csrf=self.csrf(), website_url="https://other-example.com",
                                                      asking_price="9000", email="second@example.com", agree="1"))
        self.logout()
        self.admin()
        before = len(self.box)
        self.client.post("/admin/concierge/2/draft/", data=dict(csrf=self.csrf()))
        mail = [m for m in self.box[before:] if m["to"] == ["second@example.com"]][0]
        self.assertIn("/verify-email/", mail["text"])

    def test_status_update_and_csrf(self):
        self.admin()
        self.assertEqual(self.client.post("/admin/concierge/1/status/", data=dict(status="done")).status_code, 400)
        self.client.post("/admin/concierge/1/status/", data=dict(csrf=self.csrf(), status="done"))
        with self.app.app_context():
            self.assertEqual(db.query("SELECT status FROM concierge_requests", one=True)[0], "done")
        self.assertEqual(self.client.post("/admin/concierge/1/status/", data=dict(csrf=self.csrf(), status="bogus")).status_code, 400)
        self.assertEqual(self.client.post("/admin/concierge/1/draft/", data=dict()).status_code, 400)


if __name__ == "__main__":
    unittest.main()
