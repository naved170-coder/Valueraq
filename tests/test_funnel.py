"""Funnel totals for the agents and the two new sell-form events."""
import json

from app import agents, analytics, db
from tests.test_app import Base


class Funnel(Base):
    def test_snapshot_hides_private_paths_and_logs_once(self):
        with self.app.app_context():
            analytics.record("page_view", path="/sell/", session_id="a", channel="direct", landing="/sell/")
            analytics.record("page_view", path="/v/abc123/", session_id="b", channel="email", landing="/v/abc123/")
            analytics.record("sell_form_started", path="/sell/", session_id="a")
            snap = agents.funnel_snapshot()
            self.assertEqual(snap["sessions"], 2)
            self.assertEqual(snap["sell_page_sessions"], 1)
            self.assertEqual(snap["events"]["sell_form_started"], 1)
            self.assertIn(["other", 1], snap["landing"])
            self.assertNotIn("abc123", json.dumps(snap))
            self.assertTrue(agents.log_funnel_once())
            self.assertFalse(agents.log_funnel_once())

    def test_failed_submit_records_field_names_only(self):
        self.client.get("/sell/")
        self.client.post("/sell/", data={"csrf": self.csrf(), "intent": "submit", "title": "My private words"})
        with self.app.app_context():
            r = db.query("SELECT props FROM events WHERE name='sell_form_error'", one=True)
            self.assertIsNotNone(r)
            self.assertNotIn("private words", r["props"])

    def test_form_markup(self):
        self.assertIn('data-track-once="sell_form_started"', self.client.get("/sell/").get_data(as_text=True))

    def test_metrics_visitors_exclude_likely_bots(self):
        with self.app.app_context():
            analytics.record("page_view", path="/", session_id="bot1", channel="direct", landing="/")
            analytics.record("page_view", path="/", session_id="h1", channel="direct", landing="/")
            analytics.record("page_view", path="/sell/", session_id="h1", channel="direct", landing="/")
            analytics.record("page_view", path="/", session_id="h2", channel="social", landing="/")
            m = agents.metrics(1)
            self.assertEqual(m["visitors"], 2)
            self.assertEqual(m["referred"], 1)


class SignupForm(Base):
    def test_failed_signup_keeps_the_typed_email_and_tick(self):
        r = self.client.post("/signup/", data=dict(csrf=self.csrf(), email="keep.me@example.com", password="short",
                                                   agree="1"))
        html = r.get_data(as_text=True)
        self.assertIn("at least 8 characters", html)
        self.assertIn('value="keep.me@example.com"', html)
        self.assertRegex(html, r'name="agree" value="1" required checked')
        self.assertNotIn('value="short"', html)


class SignupMeasurement(Base):
    def errors(self):
        with self.app.app_context():
            return [json.loads(r["props"]) for r in db.query("SELECT props FROM events WHERE name='signup_error' ORDER BY id")]

    def test_both_forms_mark_the_submit_event(self):
        self.assertIn('data-track-submit="signup_submitted"', self.client.get("/signup/").get_data(as_text=True))
        self.assertIn('data-track-submit="signup_submitted"', self.client.get("/sell/").get_data(as_text=True))
        self.assertIn("signup_submitted", analytics.EVENTS)
        r = self.client.post("/api/events/", json={"n": "signup_submitted", "p": "/signup/", "sid": "s1"})
        self.assertEqual(r.status_code, 204)

    def test_refused_signup_records_reason_code_only(self):
        tok = self.csrf()
        self.client.post("/signup/", data=dict(csrf=tok, email="private.person@example.com", password="short", agree="1"))
        self.client.post("/signup/", data=dict(csrf=tok, email="not-an-email", password="long-enough-1", agree="1"))
        self.client.post("/signup/", data=dict(csrf=tok, email="ok@example.com", password="long-enough-1"))
        self.client.post("/signup/", data=dict(csrf="wrong", email="ok@example.com", password="long-enough-1", agree="1"))
        self.assertEqual([e["reason"] for e in self.errors()], ["password", "email", "terms", "csrf"])
        with self.app.app_context():
            stored = json.dumps([dict(r) for r in db.query("SELECT * FROM events")])
        self.assertNotIn("private.person", stored)
        self.assertNotIn("short", stored)
        self.signup("new@example.com")   # a good one records no error
        self.assertEqual(len(self.errors()), 4)

    def test_sell_form_inline_signup_refusal_is_counted(self):
        from tests.test_app import COMPLETE_FORM, LONG_DESC
        self.client.post("/signup/", data=dict(csrf=self.csrf(), email="taken@example.com", password="long-enough-1",
                                               agree="1"))
        self.logout()
        data = dict(COMPLETE_FORM, csrf=self.csrf(), intent="draft", category="saas", title="Scheduling SaaS for clinics",
                    description=LONG_DESC, asking_price="90000", age_years="3", monthly_profit="13000",
                    email="taken@example.com", password="long-enough-1", agree="1")
        self.client.post("/sell/", data=data)
        self.assertEqual(self.errors(), [{"reason": "exists", "via": "sell_form"}])

    def test_new_events_reach_the_daily_funnel_log(self):
        with self.app.app_context():
            analytics.record("signup_submitted", path="/signup/", session_id="a")
            analytics.record("signup_error", path="/signup/", session_id="a", props={"reason": "password"})
            ev = agents.funnel_snapshot()["events"]
        self.assertEqual((ev["signup_submitted"], ev["signup_error"]), (1, 1))
