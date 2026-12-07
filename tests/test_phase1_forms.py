"""Phase 1, forms and funnel: shorter sell form (17), listing straight from a valuation (18), biggest levers (21),
easier valuation forms (22), description template (23) and the unified tool funnel (15)."""
import json
import re

from app import analytics, db, listing_info, valuation as V
from tests.test_app import COMPLETE_FORM, LONG_DESC, Base, M


CORE = dict(category="saas", title="Scheduling SaaS for dental clinics", description=LONG_DESC,
            asking_price="480000", age_years="4", seg_name_0="Subscriptions", seg_amount_0="20000", confirm="1")


class ShorterSellForm(Base):
    """Item 17."""

    def post_sell(self, **kw):
        return self.client.post("/sell/", data=dict(CORE, csrf=self.csrf(), intent="submit", **kw))

    def one(self):
        with self.app.app_context():
            return dict(db.query("SELECT * FROM listings ORDER BY id DESC", one=True))

    def test_seven_core_fields_can_be_submitted(self):
        self.signup()
        r = self.post_sell(costs_total="8000")
        self.assertEqual(r.status_code, 302, r.get_data(as_text=True)[:200])
        l = self.one()
        self.assertEqual(l["status"], "pending")
        self.assertEqual((l["monthly_revenue"], l["monthly_profit"]), (20000, 12000))   # revenue minus the total costs
        self.assertEqual(json.loads(l["expenses"]), {"_total": 8000})
        self.assertIsNone(l["contact_phone"])
        self.assertIsNone(l["owner_hours"])
        self.assertIsNone(l["monthly_traffic"])
        self.assertIsNone(l["presence"])
        page = self.client.get("/account/listings/").get_data(as_text=True)
        self.assertIn("Add before it goes live", page)
        self.assertIn("a phone number", page)

    def test_profit_can_be_typed_instead_of_costs(self):
        self.signup()
        r = self.post_sell(monthly_profit="9000")
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.one()["monthly_profit"], 9000)

    def test_profit_is_still_needed_to_submit(self):
        self.signup()
        r = self.post_sell()
        self.assertEqual(r.status_code, 200)
        self.assertIn("monthly profit (or your total monthly costs)", r.get_data(as_text=True))
        with self.app.app_context():
            self.assertEqual(db.query("SELECT COUNT(*) n FROM listings", one=True)["n"], 0)

    def test_phone_hours_visits_roas_presence_are_not_asked_at_submit(self):
        self.signup()
        r = self.post_sell(costs_total="8000", exp_marketing="")
        self.assertEqual(r.status_code, 302)
        gaps = listing_info.missing_core(_Row(self.one()))
        self.assertEqual(gaps, [])
        live = listing_info.missing_live(_Row(self.one()))
        self.assertTrue(any("phone" in g for g in live))
        self.assertTrue(any("hours" in g for g in live))
        self.assertTrue(any("visits" in g for g in live))
        self.assertTrue(any("online, physical or both" in g for g in live))

    def test_breakdown_wins_over_total(self):
        self.signup()
        r = self.post_sell(costs_total="999", exp_salaries="4000", exp_software="1000", exp_other="1000")
        self.assertEqual(r.status_code, 302)
        l = self.one()
        self.assertEqual(l["monthly_profit"], 14000)
        self.assertEqual(json.loads(l["expenses"]), {"salaries": 4000, "software": 1000, "other": 1000})
        self.assertEqual(listing_info.expenses_total(l), 6000)

    def test_form_has_one_total_box_and_a_fold_out_for_the_nine_lines(self):
        self.signup()
        page = self.client.get("/sell/").get_data(as_text=True)
        self.assertIn('name="costs_total"', page)
        self.assertIn('<details class="breakdown"', page)
        self.assertIn("Break it down", page)
        for k in listing_info.EXP_KEYS:
            self.assertIn(f'name="exp_{k}"', page)
        self.assertIn("Add before it goes live", page)

    def test_old_listing_with_per_line_costs_edits_correctly(self):
        self.signup()
        r = self.client.post("/sell/", data=dict(COMPLETE_FORM, csrf=self.csrf(), intent="submit", category="saas",
                                                 title="Scheduling SaaS for dental clinics", description=LONG_DESC,
                                                 asking_price="480000", age_years="4", confirm="1"))
        self.assertEqual(r.status_code, 302)
        l = self.one()
        self.assertEqual(l["monthly_profit"], 12000)
        page = self.client.get(f"/account/listings/{l['id']}/edit/").get_data(as_text=True)
        self.assertRegex(page, r'<details class="breakdown" open')
        self.assertIn('value="8000"', page)    # total box = sum of the lines (4000+1500+1000+500+1000)
        self.assertIn('value="4000"', page)
        # saving it again without touching the costs keeps the lines and the profit
        data = dict(COMPLETE_FORM, csrf=self.csrf(), intent="submit", category="saas", title=l["title"],
                    description=LONG_DESC, asking_price="480000", age_years="4", confirm="1", costs_total="8000")
        r = self.client.post(f"/account/listings/{l['id']}/edit/", data=data)
        self.assertEqual(r.status_code, 302)
        l2 = self.one()
        self.assertEqual(l2["monthly_profit"], 12000)
        self.assertEqual(json.loads(l2["expenses"])["salaries"], 4000)

    def test_listing_page_shows_total_costs_row(self):
        self.signup()
        self.post_sell(costs_total="8000")
        l = self.one()
        with self.app.app_context():
            rows_ = listing_info.expense_rows(db.query("SELECT * FROM listings WHERE id=?", (l["id"],), one=True))
        self.assertEqual(rows_, [("Total monthly costs", 8000)])

    def test_admin_review_page_shows_what_is_missing_and_blocks_publish(self):
        self.signup()
        self.post_sell(costs_total="8000")
        l = self.one()
        self.logout()
        self.signup("admin@example.com")
        page = self.client.get("/admin/listings/").get_data(as_text=True)
        self.assertIn("Missing before it can go live", page)
        self.assertIn("a phone number", page)
        self.client.post(f"/admin/listings/{l['id']}/", data=dict(csrf=self.csrf(), action="published"))
        self.assertEqual(self.one()["status"], "pending")   # still blocked until the seller adds the rest

    def test_valuation_prefill_works_with_the_total_box(self):
        self.signup()
        page = self.client.get("/sell/?from=valuation&category=saas&monthly_revenue=20000&monthly_profit=9000"
                               "&age_years=3&asking_price=964000").get_data(as_text=True)
        self.assertRegex(page, r'name="costs_total"[^>]*value="11000"')
        self.assertRegex(page, r'name="monthly_profit"[^>]*value="9000"')
        self.assertIn('value="20000"', page)
        self.assertIn('value="964000"', page)

    def test_reminder_email_says_what_is_left_before_going_live(self):
        self.signup()
        self.post_sell(costs_total="8000")
        l = self.one()
        with self.app.app_context():
            self.assertEqual(listing_info.send_reminders(now=l["info_missing_since"] + 86400), 1)
        out = self.app.extensions.get("outbox", [])
        self.assertIn("can't go live yet", out[-1]["text"])


class _Row(dict):
    def __getitem__(self, k):
        return self.get(k)


class ListingFromValuation(Base):
    """Item 18."""
    URL = "/sell/?from=valuation&category=saas&monthly_revenue=20000&monthly_profit=9000&age_years=3&asking_price=964000&tool=saas"

    def payload(self, **kw):
        d = dict(CORE, csrf=self.csrf(), intent="submit", costs_total="11000", email="new@example.com",
                 password="correct-horse-1", agree="1", **{"from": "valuation"})
        d.update(kw)
        return d

    def test_signed_out_visitor_sees_the_form_not_the_intro(self):
        page = self.client.get(self.URL).get_data(as_text=True)
        self.assertIn("Create your free account", page)
        self.assertIn('name="password"', page)
        self.assertIn('value="964000"', page)
        self.assertNotIn("Create a free account to list", page)
        self.assertNotIn("Value it first", page)

    def test_plain_sell_page_shows_the_form_first_when_signed_out(self):
        page = self.client.get("/sell/").get_data(as_text=True)
        self.assertIn('name="password"', page)
        self.assertIn("Create your free account", page)
        form = page.index("data-listing-form")
        for later in ("Value it first", "trust-strip", 'id="fees-compared"', 'class="concierge-box"', 'href="/brokers/">List all'):
            self.assertGreater(page.index(later), form, later)
        self.assertEqual(page.count('name="paste"'), 1)

    def test_plain_visitor_can_list_without_coming_from_a_valuation(self):
        d = self.payload()
        d.pop("from")
        r = self.client.post("/sell/", data=d)
        self.assertEqual(r.status_code, 302, r.get_data(as_text=True)[:300])
        with self.app.app_context():
            self.assertEqual(db.query("SELECT COUNT(*) n FROM users", one=True)["n"], 1)
            self.assertEqual(db.query("SELECT status FROM listings", one=True)["status"], "pending")

    def test_plain_anonymous_post_keeps_the_spam_trap(self):
        d = self.payload(vq_hp="bot")
        d.pop("from")
        self.assertEqual(self.client.post("/sell/", data=d).status_code, 429)
        d.pop("vq_hp")
        d.pop("csrf")
        self.assertEqual(self.client.post("/sell/", data=d).status_code, 400)

    def test_submit_creates_account_signs_in_and_saves_listing(self):
        r = self.client.post(self.URL, data=self.payload())
        self.assertEqual(r.status_code, 302, r.get_data(as_text=True)[:300])
        with self.app.app_context():
            u = db.query("SELECT * FROM users WHERE email='new@example.com'", one=True)
            self.assertIsNotNone(u)
            l = db.query("SELECT * FROM listings", one=True)
            self.assertEqual(l["seller_id"], u["id"])
            self.assertEqual(l["status"], "pending")      # email verification is off in tests
            self.assertEqual(l["contact_email"], "new@example.com")
        self.assertEqual(self.client.get("/account/").status_code, 200)    # signed in
        with self.app.app_context():
            ev = db.query("SELECT props FROM events WHERE name='signup'", one=True)
            self.assertEqual(json.loads(ev["props"])["tool"], "saas")

    def row(self):
        with self.app.app_context():
            return dict(db.query("SELECT * FROM listings", one=True))

    def verify_link(self):
        out = self.app.extensions.get("outbox", [])
        return re.search(r"(/verify-email/[^/\s]+/)", [m for m in out if "confirm" in m["subject"]][-1]["text"]).group(1)

    def review_mails(self):
        return [m for m in self.app.extensions.get("outbox", []) if m["subject"].startswith("New listing to review")]

    def held(self, **kw):
        self.app.config["REQUIRE_EMAIL_VERIFICATION"] = True
        r = self.client.post(self.URL, data=self.payload(**kw))
        self.assertEqual(r.status_code, 302, r.get_data(as_text=True)[:300])

    def test_unconfirmed_submit_goes_to_review_on_confirmation(self):
        self.held()
        self.assertEqual(self.row()["status"], "draft")
        self.assertEqual(self.review_mails(), [])
        page = self.client.get("/account/listings/").get_data(as_text=True)
        self.assertIn("goes to our reviewers automatically", page)
        link = self.verify_link()
        r = self.client.get(link)
        self.assertIn(f"/account/listings/{self.row()['id']}/in-review/", r.headers["Location"])
        self.assertIn("has been sent to our reviewers", self.client.get(r.headers["Location"]).get_data(as_text=True))
        self.assertEqual(self.row()["status"], "pending")
        self.assertIsNone(self.row()["submit_on_verify"])
        self.assertEqual(len(self.review_mails()), 1)
        self.client.get(link)   # clicking twice does not submit or email again
        self.assertEqual(len(self.review_mails()), 1)

    def test_confirmation_while_signed_out_also_submits(self):
        self.held()
        link = self.verify_link()
        self.logout()
        r = self.client.get(link)
        self.assertIn("/login/", r.headers["Location"])
        self.assertEqual(self.row()["status"], "pending")

    def test_deliberate_draft_stays_a_draft(self):
        self.held(intent="draft")
        self.assertIsNone(self.row()["submit_on_verify"])
        self.client.get(self.verify_link())
        self.assertEqual(self.row()["status"], "draft")
        self.assertEqual(self.review_mails(), [])

    def test_saving_as_draft_afterwards_cancels_the_auto_submit(self):
        self.held()
        lid = self.row()["id"]
        self.client.post(f"/account/listings/{lid}/edit/", data=dict(CORE, csrf=self.csrf(), intent="draft", costs_total="11000"))
        self.client.get(self.verify_link())
        self.assertEqual(self.row()["status"], "draft")

    def test_pressing_submit_later_while_unconfirmed_marks_the_draft(self):
        self.held(intent="draft")
        lid = self.row()["id"]
        self.client.post(f"/account/listings/{lid}/status/", data=dict(csrf=self.csrf(), action="submit"))
        self.client.get(self.verify_link())
        self.assertEqual(self.row()["status"], "pending")

    def test_incomplete_listing_is_never_auto_submitted(self):
        self.held(intent="draft")
        lid = self.row()["id"]
        self.client.post(f"/account/listings/{lid}/edit/",
                         data=dict(CORE, csrf=self.csrf(), intent="submit", costs_total="11000", description="Too short."))
        self.assertIsNone(self.row()["submit_on_verify"])
        self.client.get(self.verify_link())
        self.assertEqual(self.row()["status"], "draft")

    def test_sweep_submits_when_confirmed_another_way(self):
        from app import marketplace as MK
        self.held()
        with self.app.test_request_context():
            self.assertEqual(MK.submit_held(), [])
            db.execute("UPDATE users SET email_verified_at=?", (db.now(),))
            self.assertEqual(len(MK.submit_held()), 1)
            self.assertEqual(MK.submit_held(), [])
        self.assertEqual(self.row()["status"], "pending")

    def test_eight_character_password_is_enough(self):
        r = self.client.post(self.URL, data=self.payload(password="eightchr"))
        self.assertEqual(r.status_code, 302)

    def test_weak_password_creates_nothing(self):
        r = self.client.post(self.URL, data=self.payload(password="seven77"))
        self.assertEqual(r.status_code, 200)
        self.assertIn("at least 8 characters", r.get_data(as_text=True))
        with self.app.app_context():
            self.assertEqual(db.query("SELECT COUNT(*) n FROM users", one=True)["n"], 0)
            self.assertEqual(db.query("SELECT COUNT(*) n FROM listings", one=True)["n"], 0)

    def test_listing_errors_do_not_create_the_account(self):
        r = self.client.post(self.URL, data=self.payload(title="short"))
        self.assertEqual(r.status_code, 200)
        with self.app.app_context():
            self.assertEqual(db.query("SELECT COUNT(*) n FROM users", one=True)["n"], 0)

    def test_existing_email_asks_to_log_in(self):
        self.signup("new@example.com")
        self.logout()
        r = self.client.post(self.URL, data=self.payload())
        self.assertIn("already exists", r.get_data(as_text=True))
        with self.app.app_context():
            self.assertEqual(db.query("SELECT COUNT(*) n FROM listings", one=True)["n"], 0)

    def test_terms_must_be_accepted(self):
        d = self.payload()
        d.pop("agree")
        r = self.client.post(self.URL, data=d)
        self.assertIn("Accept the terms", r.get_data(as_text=True))

    def test_disposable_email_refused(self):
        r = self.client.post(self.URL, data=self.payload(email="x@yopmail.com"))
        self.assertIn("regular email", r.get_data(as_text=True))

    def test_csrf_and_trap_field_are_enforced(self):
        d = self.payload()
        d["csrf"] = "wrong"
        r = self.client.post(self.URL, data=d)
        self.assertIn(r.status_code, (400, 403))
        r = self.client.post(self.URL, data=self.payload(vq_hp="bot"))
        self.assertEqual(r.status_code, 429)
        with self.app.app_context():
            self.assertEqual(db.query("SELECT COUNT(*) n FROM users", one=True)["n"], 0)

    def test_sign_up_rate_limit_applies(self):
        self.app.config["TEST_RATE_LIMITS"] = True
        for _ in range(5):
            self.client.post(self.URL, data=self.payload(password="short"))
        r = self.client.post(self.URL, data=self.payload(password="short"))
        self.assertEqual(r.status_code, 429)

    def test_save_draft_also_creates_the_account(self):
        r = self.client.post(self.URL, data=self.payload(intent="draft", description="", seg_amount_0=""))
        self.assertEqual(r.status_code, 302)
        with self.app.app_context():
            self.assertEqual(db.query("SELECT status FROM listings", one=True)["status"], "draft")

    def test_signed_in_users_are_unchanged(self):
        self.signup()
        page = self.client.get(self.URL).get_data(as_text=True)
        self.assertNotIn('name="password"', page)
        self.assertIn("filled in the figures from your valuation", page)


class BiggestLevers(Base):
    """Item 21."""
    AI = {k: str(v) for k, v in V.EXAMPLES["ai"].items()}

    def run_tool(self, tool="ai", data=None):
        data = data or {k: str(v) for k, v in V.EXAMPLES[tool].items()}
        r = self.client.post(f"/tools/result/{tool}/", data=data, headers={"Accept": "application/json"})
        return r.get_json()["html"]

    def test_lever_gain_is_a_real_rerun_of_the_engine(self):
        x = V.parse_inputs("ai", self.AI)
        r = V.value_business("ai", x)
        self.assertEqual(len(r["levers"]), 3)
        gains = [l["gain"] for l in r["levers"]]
        self.assertEqual(gains, sorted(gains, reverse=True))
        top = r["levers"][0]
        self.assertEqual(top["input"], "monthly_churn")
        again = V.value_business("ai", {**x, "monthly_churn": 5.0}, with_levers=False)
        self.assertEqual(top["gain"], again["value"]["mid"] - r["value"]["mid"])
        for l in r["levers"]:
            self.assertGreaterEqual(l["gain"], 0.01 * r["value"]["mid"])

    def test_engine_bands_are_used_one_step_at_a_time(self):
        x = {"mrr": 10000, "monthly_profit": 3000, "growth_pct": -3, "monthly_churn": 9, "gross_margin": 45,
             "top_customer_pct": 40, "age_years": 3, "owner_hours": 50}
        r = V.value_business("saas", x)
        texts = {l["input"]: l["text"] for l in r["levers"]}
        self.assertEqual(texts["monthly_churn"], "Bring monthly churn down to 8%")   # next band, not the best band
        self.assertEqual(len(r["levers"]), 3)
        self.assertIn("growth_pct", [c[0] for c in V._lever_candidates("saas", x)])

    def test_no_levers_when_nothing_is_weak(self):
        x = {"monthly_revenue": 6000, "monthly_profit": 4500, "age_years": 5, "growth_pct": 20, "monetization": "products",
             "top_channel_pct": 40, "owner_hours": 5}
        r = V.value_business("website", x)
        self.assertEqual(r["levers"], [])
        html = self.run_tool("website", {k: str(v) for k, v in x.items()})
        self.assertNotIn("Your biggest levers", html)

    def test_levers_under_one_percent_are_skipped(self):
        x = {"monthly_revenue": 6000, "monthly_profit": 4500, "age_years": 5, "growth_pct": 20, "monetization": "products",
             "top_channel_pct": 40, "owner_hours": 45}
        r = V.value_business("website", x)
        self.assertEqual([l["input"] for l in r["levers"]], ["owner_hours"])
        self.assertEqual(r["levers"][0]["text"], "Cut your hours to 40 a week")

    def test_signed_out_sees_one_lever_and_a_sign_up_link(self):
        html = self.run_tool()
        self.assertIn("Your biggest levers", html)
        self.assertEqual(html.count('class="num">+$'), 1)
        self.assertIn("Create a free account to see 2 more ways to raise your value", html)
        self.assertIn('data-track="levers_signup"', html)
        self.assertIn("tool=ai", html)

    def test_signed_in_sees_all_three_free_during_the_offer(self):
        self.app.config["PRO_FREE_UNTIL"] = "2099-03-01"
        self.signup()
        html = self.run_tool()
        self.assertEqual(html.count('class="num">+$'), 3)
        self.assertNotIn("to see 2 more ways", html)

    def test_signed_in_without_pro_is_pointed_to_pricing(self):
        self.signup()
        html = self.run_tool()
        self.assertEqual(html.count('class="num">+$'), 1)
        self.assertIn("with Pro", html)
        self.assertNotIn("Create a free account to see", html)

    def test_detailed_report_text_says_what_it_adds(self):
        html = self.run_tool()
        self.assertIn("value at five other multiples", html)
        self.assertIn("checklist of the documents buyers ask for", html)
        self.assertNotIn("Adds a sensitivity table", html)

    def test_private_report_shows_every_lever(self):
        self.signup()
        self.run_tool()
        r = self.client.get("/account/reports/new/")
        self.assertEqual(r.status_code, 302)
        page = self.client.get(r.headers["Location"]).get_data(as_text=True)
        self.assertEqual(page.count('class="num">+$'), 3)

    def test_tool_page_example_shows_only_the_first_lever_for_everyone(self):
        page = self.client.get("/tools/ai-business-valuation/").get_data(as_text=True)
        self.assertIn("Your biggest levers", page)
        self.assertEqual(page.count('class="num">+$'), 1)


class EasierValuationForms(Base):
    """Item 22."""

    def test_required_fields_first_and_the_rest_in_a_fold_out(self):
        for slug, key in (("website-valuation", "website"), ("saas-valuation", "saas"), ("ai-business-valuation", "ai"),
                          ("app-valuation", "app"), ("newsletter-valuation", "newsletter"),
                          ("ecommerce-valuation", "ecommerce")):
            page = self.client.get(f"/tools/{slug}/").get_data(as_text=True)
            split = page.index('<details class="more-detail"')
            before, after = page[:split], page[split:]
            self.assertIn("Add detail to improve accuracy (optional)", after)
            self.assertIn('name="monthly_profit"', before)
            self.assertIn("Don't know your profit? Enter monthly costs instead", before)
            first = V.FIRST_FIELDS[key]
            for k in first:
                if key == "website" and k == "monthly_revenue":
                    self.assertIn('name="src_amount"', before)
                else:
                    self.assertIn(f'name="{k}"', before, (key, k))
            for k in V.TOOL_INPUTS[key]:   # every existing input name is still there
                if key == "website" and k in ("monthly_revenue", "monetization"):
                    continue
                self.assertIn(f'name="{k}"', page, (key, k))
                if k not in first:
                    self.assertIn(f'name="{k}"', after, (key, k))
                    self.assertNotIn(f'name="{k}"', before, (key, k))

    def test_costs_give_profit_when_profit_is_empty(self):
        x = V.parse_inputs("app", {"monthly_revenue": "9000", "monthly_costs": "3500"})
        self.assertEqual(x["monthly_profit"], 5500)
        x = V.parse_inputs("saas", {"mrr": "20000", "monthly_costs": "11000"})
        self.assertEqual(x["monthly_profit"], 9000)
        x = V.parse_inputs("ecommerce", {"monthly_revenue": "9,000", "monthly_costs": "$3,500"})
        self.assertEqual(x["monthly_profit"], 5500)

    def test_typed_profit_wins_over_costs(self):
        x = V.parse_inputs("app", {"monthly_revenue": "9000", "monthly_profit": "4000", "monthly_costs": "3500"})
        self.assertEqual(x["monthly_profit"], 4000)

    def test_bad_costs_are_reported_on_their_own_field(self):
        with self.assertRaises(V.ValuationError) as cm:
            V.parse_inputs("app", {"monthly_revenue": "9000", "monthly_costs": "abc"})
        self.assertIn("monthly_costs", cm.exception.fields)
        with self.assertRaises(V.ValuationError) as cm:
            V.parse_inputs("app", {"monthly_revenue": "9000", "monthly_costs": "-5"})
        self.assertIn("monthly_costs", cm.exception.fields)

    def test_server_side_costs_work_through_the_endpoint_for_website_rows(self):
        r = self.client.post("/tools/result/website/", data={"src_type": ["affiliate", "display"],
                             "src_amount": ["4000", "2000"], "monthly_costs": "1500"},
                             headers={"Accept": "application/json"})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True)[:300])
        with self.client.session_transaction() as s:
            self.assertEqual(s["last_valuation"]["inputs"]["monthly_profit"], 4500)

    def test_profit_is_still_required_for_profit_methods(self):
        r = self.client.post("/tools/result/app/", data={"monthly_revenue": "9000"}, headers={"Accept": "application/json"})
        self.assertEqual(r.status_code, 422)
        self.assertIn("monthly_profit", r.get_json()["fields"])

    def test_scripts_compute_profit_in_the_browser(self):
        js = self.client.get("/static/js/calc.js").get_data(as_text=True)
        self.assertIn("monthly_costs", js)
        self.assertIn("revenue minus", js)


class DescriptionTemplate(Base):
    """Item 23."""
    HEADS = ["What it does:", "How it earns:", "Customers:", "How it runs day to day:", "What you get:", "Growth ideas:"]

    def test_empty_description_starts_with_six_headings_and_hints(self):
        self.signup()
        page = self.client.get("/sell/").get_data(as_text=True)
        m = re.search(r'<textarea id="l-desc".*?>(.*?)</textarea>', page, re.S)
        text = m.group(1)
        for h in self.HEADS:
            self.assertIn(h, text)
        self.assertEqual(len(re.findall(r"\(.*?\)", text)), 6)
        self.assertEqual(page.count("data-strip="), 1)

    def test_existing_description_is_not_replaced_by_the_template(self):
        self.signup()
        self.client.post("/sell/", data=dict(CORE, csrf=self.csrf(), intent="draft", costs_total="1"))
        with self.app.app_context():
            lid = db.query("SELECT id FROM listings", one=True)["id"]
        page = self.client.get(f"/account/listings/{lid}/edit/").get_data(as_text=True)
        area = re.search(r'<textarea id="l-desc".*?>(.*?)</textarea>', page, re.S).group(1)
        self.assertNotIn("What it does:", area)
        self.assertIn("subscription scheduling tool", area)

    def test_template_words_do_not_count(self):
        text = listing_info.desc_template_text()
        self.assertEqual(listing_info.typed_words(text), [])
        self.assertEqual(len(listing_info.typed_words(text + "one two three")), 3)
        self.assertEqual(len(listing_info.typed_words("What it does: We sell tea")), 3)

    def test_untouched_template_with_few_words_is_refused(self):
        self.signup()
        desc = listing_info.desc_template_text() + "\nWe sell tea online to people in Canada and the United States."
        r = self.client.post("/sell/", data=dict(CORE, csrf=self.csrf(), intent="submit", costs_total="1", description=desc))
        self.assertEqual(r.status_code, 200)
        self.assertIn("at least 40 words of your own", r.get_data(as_text=True))

    def test_forty_typed_words_pass_and_headings_are_cleaned_when_saved(self):
        self.signup()
        body = " ".join(f"word{i}" for i in range(42))
        desc = ("What it does:\n(One line: what you sell or offer, and to whom.)\n" + body + "\n\n"
                "How it earns:\n(Where the money comes from: subscriptions, ads, product sales, commissions.)\n\n"
                "Customers:\n(Who buys, how many, and how they find you.)\n")
        r = self.client.post("/sell/", data=dict(CORE, csrf=self.csrf(), intent="submit", costs_total="1", description=desc))
        self.assertEqual(r.status_code, 302)
        with self.app.app_context():
            saved = db.query("SELECT description FROM listings", one=True)["description"]
        self.assertIn("What it does:", saved)
        self.assertIn("word41", saved)
        self.assertNotIn("(One line", saved)
        self.assertNotIn("How it earns:", saved)      # nothing written under it
        self.assertNotIn("Customers:", saved)

    def test_heading_words_alone_cannot_reach_forty(self):
        self.signup()
        desc = "\n\n".join(f"{h}\nok" for h in self.HEADS)   # 6 headings (about 18 words) plus 6 typed words
        r = self.client.post("/sell/", data=dict(CORE, csrf=self.csrf(), intent="submit", costs_total="1", description=desc))
        self.assertEqual(r.status_code, 200)

    def test_draft_with_untouched_template_saves_empty_description(self):
        self.signup()
        r = self.client.post("/sell/", data=dict(CORE, csrf=self.csrf(), intent="draft", costs_total="1",
                                                 description=listing_info.desc_template_text()))
        self.assertEqual(r.status_code, 302)
        with self.app.app_context():
            self.assertEqual(db.query("SELECT description FROM listings", one=True)["description"], "")

    def test_browser_counter_strips_the_same_strings(self):
        js = self.client.get("/static/js/v.js").get_data(as_text=True)
        self.assertIn("data-strip", js)
        self.assertIn("of your own", js)


class ToolFunnel(Base):
    """Item 15."""

    def events(self, name):
        with self.app.app_context():
            return [dict(r) for r in db.query("SELECT * FROM events WHERE name=? ORDER BY id", (name,))]

    def test_tool_and_calculator_use_one_completion_name(self):
        self.client.post("/tools/result/saas/", data={k: str(v) for k, v in V.EXAMPLES["saas"].items()},
                         headers={"Accept": "application/json"})
        self.client.post("/calculators/result/saas_quick/", data={"mrr": "20000", "growth_pct": "30", "monthly_churn": "3"},
                         headers={"Accept": "application/json"})
        done = self.events("tool_completed")
        self.assertEqual(len(done), 2)
        self.assertEqual(json.loads(done[0]["props"])["tool"], "saas")
        self.assertEqual(json.loads(done[0]["props"])["kind"], "tool")
        self.assertEqual(json.loads(done[1]["props"])["tool"], "saas_quick")
        self.assertEqual(json.loads(done[1]["props"])["kind"], "calculator")
        self.assertEqual(self.events("valuation_generated"), [])

    def test_funnel_counts_old_and_new_rows(self):
        with self.app.app_context():
            analytics.record("valuation_generated", props={"tool": "saas"}, session_id="old1")
            analytics.record("tool_completed", props={"calculator": "saas_quick"}, session_id="old2")
            analytics.record("tool_completed", props={"tool": "ai", "kind": "tool"}, session_id="new1")
            steps, _ = analytics.funnel(30)
            d = dict(steps)
            self.assertEqual(d["Tool completed"], 3)
            self.assertNotIn("Valuation generated", d)
            self.assertEqual(db.query(f"SELECT COUNT(*) n FROM events WHERE {analytics.VALUATION_SQL}", one=True)["n"], 2)
            self.assertEqual(dict(analytics.completions_by_tool(30))["saas_quick"], 1)

    def test_result_buttons_are_tagged_for_tracking(self):
        r = self.client.post("/tools/result/saas/", data={k: str(v) for k, v in V.EXAMPLES["saas"].items()},
                             headers={"Accept": "application/json"})
        html = r.get_json()["html"]
        for b in ("detailed_report", "list_business", "value_another"):
            self.assertRegex(html, rf'data-track="{b}" data-tool="saas"')
        self.assertIn('data-track="levers_signup"', self.client.post(
            "/tools/result/ai/", data={k: str(v) for k, v in V.EXAMPLES["ai"].items()},
            headers={"Accept": "application/json"}).get_json()["html"])

    def test_result_click_beacon_is_recorded_with_tool(self):
        r = self.client.post("/api/events/", data=json.dumps({"n": "result_click", "p": "/tools/saas-valuation/",
                             "sid": "s1", "x": {"button": "detailed_report", "tool": "saas"}}),
                             content_type="application/json")
        self.assertEqual(r.status_code, 204)
        ev = self.events("result_click")
        self.assertEqual(json.loads(ev[0]["props"]), {"button": "detailed_report", "tool": "saas"})
        with self.app.app_context():
            self.assertEqual(analytics.result_buttons(30), [("Get the detailed report", "saas", 1)])

    def test_click_tracking_script_present(self):
        js = self.client.get("/static/js/v.js").get_data(as_text=True)
        self.assertIn("result_click", js)
        self.assertIn("data-track-once", js)

    def test_signup_started_and_finished_carry_the_tool(self):
        self.client.post("/tools/result/saas/", data={k: str(v) for k, v in V.EXAMPLES["saas"].items()},
                         headers={"Accept": "application/json"})
        page = self.client.get("/signup/").get_data(as_text=True)
        self.assertIn('data-track-once="signup_started" data-tool="saas"', page)
        # Opening the page is not a start (crawlers open it too); typing in the form is, and the browser sends it.
        self.assertEqual(len(self.events("signup_started")), 0)
        self.signup()
        self.assertEqual(json.loads(self.events("signup")[0]["props"]), {"tool": "saas"})

    def test_signup_link_tool_name_must_be_a_real_tool(self):
        bad = self.client.get("/signup/?tool=<script>").get_data(as_text=True)
        self.assertNotIn("data-tool=", bad.split('data-track-once="signup_started"')[1].split(">")[0])
        self.assertIn('data-tool="ai"', self.client.get("/signup/?tool=ai").get_data(as_text=True))

    def test_admin_analytics_page_reads_the_unified_name(self):
        with self.app.app_context():
            analytics.record("valuation_generated", props={"tool": "saas"}, session_id="old1")
            analytics.record("tool_completed", props={"tool": "ai", "kind": "tool"}, session_id="n1")
            analytics.record("result_click", props={"button": "list_business", "tool": "ai"}, session_id="n1")
        self.signup("admin@example.com")
        page = self.client.get("/admin/analytics/").get_data(as_text=True)
        self.assertIn("Tool completed", page)
        self.assertIn("Result button clicked", page)
        self.assertIn("Sign-up started", page)
        self.assertIn("List this business free", page)
        self.assertNotIn("Valuation generated", page)

    def test_home_valuation_count_uses_both_names(self):
        with self.app.app_context():
            analytics.record("valuation_generated", props={"tool": "saas"}, session_id="a")
            analytics.record("tool_completed", props={"tool": "ai", "kind": "tool"}, session_id="b")
            analytics.record("tool_completed", props={"tool": "saas_quick", "kind": "calculator"}, session_id="c")
            n = db.query(f"SELECT COUNT(*) n FROM events WHERE {analytics.VALUATION_SQL}", one=True)["n"]
        self.assertEqual(n, 2)
