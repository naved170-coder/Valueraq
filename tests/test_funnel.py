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

    def test_metrics_engaged_excludes_one_page_sessions(self):
        with self.app.app_context():
            analytics.record("page_view", path="/", session_id="bot1", channel="direct", landing="/")
            analytics.record("page_view", path="/", session_id="h1", channel="direct", landing="/")
            analytics.record("page_view", path="/sell/", session_id="h1", channel="direct", landing="/")
            analytics.record("page_view", path="/", session_id="h2", channel="direct", landing="/")
            analytics.record("tool_started", path="/tools/x/", session_id="h2")
            m = agents.metrics(1)
            self.assertEqual(m["visitors"], 3)
            self.assertEqual(m["engaged"], 2)
