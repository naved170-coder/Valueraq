"""Phase 1 nurture: day 3 and day 10 follow-up emails to valuation leads."""
import datetime
import json
import os
import re
import sys
import unittest
import zoneinfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.test_app import Base, V, M, db  # noqa: E402,F401
from app import nurture  # noqa: E402

DAY = 86400
FORM = {k: str(v) for k, v in V.EXAMPLES["website"].items()}
NY = zoneinfo.ZoneInfo("America/New_York")


def ts(y, m, d, h):
    return int(datetime.datetime(y, m, d, h, 0, tzinfo=NY).timestamp())


T0 = ts(2027, 1, 4, 10)          # a Monday, 10:00 Eastern: first valuation email


class Nurture(Base):
    def setUp(self):
        super().setUp()
        self.box = self.app.extensions.setdefault("outbox", [])

    def lead(self, email="visitor@example.com", at=T0, **kw):
        with self.app.app_context():
            from app import founders
            row = founders.create_lead(email, "website", json.dumps(V.parse_inputs("website", FORM)))
            sets = dict(created_at=at)
            sets.update(kw)
            for k, v in sets.items():
                db.execute(f"UPDATE valuation_leads SET {k}=? WHERE id=?", (v, row["id"]))
            return row["id"]

    def run_at(self, now):
        with self.app.app_context():
            return nurture.run(now)

    def followups(self):
        with self.app.app_context():
            return [(r["email"], r["step"]) for r in db.query("SELECT * FROM lead_followups ORDER BY step")]

    # ---- timing
    def test_nothing_before_day_3(self):
        self.lead()
        self.assertEqual(self.run_at(T0 + 2 * DAY + 3600), 0)

    def test_day_3_then_not_again_then_day_10(self):
        self.lead()
        self.assertEqual(self.run_at(T0 + 3 * DAY), 1)
        self.assertEqual(self.run_at(T0 + 3 * DAY + 3600), 0)       # once only
        self.assertEqual(self.run_at(T0 + 9 * DAY), 0)
        self.assertEqual(self.run_at(T0 + 10 * DAY), 1)
        self.assertEqual(self.run_at(T0 + 12 * DAY), 0)
        self.assertEqual(self.followups(), [("visitor@example.com", 3), ("visitor@example.com", 10)])
        self.assertIn("what buyers would ask", self.box[0]["subject"])
        self.assertEqual(self.box[1]["subject"], "Thinking of selling?")

    def test_late_start_sends_day_10_only(self):
        self.lead()
        self.assertEqual(self.run_at(T0 + 11 * DAY), 1)
        self.assertEqual(self.followups(), [("visitor@example.com", 10)])

    def test_one_series_per_email_address(self):
        self.lead(at=T0)
        self.lead(at=T0 + DAY)
        self.assertEqual(self.run_at(T0 + 3 * DAY), 1)
        self.assertEqual(self.run_at(T0 + 4 * DAY), 0)

    # ---- skips
    def test_skip_unsubscribed_no_consent(self):
        self.lead("a@example.com", unsubscribed=1)
        self.lead("b@example.com", consent=0)
        self.assertEqual(self.run_at(T0 + 3 * DAY), 0)

    def test_skip_when_listed_since(self):
        self.lead("seller@example.com")
        with self.app.app_context():
            from app import auth
            auth.create_user("seller@example.com", "seller-pass-123")
        self.make_listing(publish=False)
        with self.app.app_context():
            db.execute("UPDATE listings SET created_at=?", (T0 + DAY,))
        self.assertEqual(self.run_at(T0 + 3 * DAY), 0)

    def test_listing_before_first_valuation_does_not_block_only_if_older(self):
        with self.app.app_context():
            from app import auth
            auth.create_user("old@example.com", "seller-pass-123")
        self.make_listing(publish=False)
        with self.app.app_context():
            db.execute("UPDATE listings SET created_at=?", (T0 - 100 * DAY,))
        self.lead("old@example.com")
        self.assertEqual(self.run_at(T0 + 3 * DAY), 1)

    # ---- window and cap
    def test_window_eastern(self):
        self.lead()
        day3 = T0 + 3 * DAY
        self.assertEqual(self.run_at(ts(2027, 1, 7, 8)), 0)        # 8:00 too early
        self.assertEqual(self.run_at(ts(2027, 1, 7, 20)), 0)       # 20:00 closed
        self.assertEqual(self.run_at(ts(2027, 1, 7, 21)), 0)
        self.assertEqual(self.run_at(ts(2027, 1, 7, 19)), 1)
        self.assertTrue(nurture.in_window(ts(2027, 7, 7, 9)))      # summer time handled
        self.assertFalse(nurture.in_window(ts(2027, 7, 7, 8)))
        self.assertGreater(ts(2027, 1, 7, 19), day3)

    def test_cap_200(self):
        with self.app.app_context():
            for i in range(203):
                from app import founders
                row = founders.create_lead(f"p{i}@example.com", "website",
                                           json.dumps(V.parse_inputs("website", FORM)))
                db.execute("UPDATE valuation_leads SET created_at=? WHERE id=?", (T0, row["id"]))
        self.assertEqual(self.run_at(T0 + 3 * DAY), 200)
        self.assertEqual(self.run_at(T0 + 3 * DAY), 3)

    # ---- content
    def test_day_3_content(self):
        self.lead()
        self.run_at(T0 + 3 * DAY)
        m = self.box[0]
        self.assertTrue(m["subject"].endswith("valuation: what buyers would ask"))
        self.assertIn("List it free (your figures are filled in)", m["html"])
        self.assertIn("List it free (your figures are filled in)", m["text"])
        self.assertIn("Three things buyers check", m["text"])
        self.assertIn("no commission when it sells", m["text"])
        self.assertIn("/sell/concierge/", m["text"])                 # concierge page exists since the listings drive
        link = re.search(r"https?://\S+/sell/\?\S+", m["text"]).group(0)
        for part in ("from=valuation", "tool=website", "utm_source=lead", "utm_campaign=day3", "monthly_revenue="):
            self.assertIn(part, link)
        self.assertIn("/unsubscribe/valuation/", m["text"])
        self.assertIn("/unsubscribe/valuation/", m["html"])
        self.assertIn("/unsubscribe/valuation/", m["headers"]["List-Unsubscribe"])
        self.assertEqual(m["headers"]["List-Unsubscribe-Post"], "List-Unsubscribe=One-Click")

    def test_day_10_content_and_fee_numbers(self):
        self.lead()
        self.run_at(T0 + 10 * DAY)
        m = self.box[0]
        self.assertEqual(m["subject"], "Thinking of selling?")
        self.assertIn("$100,000", m["text"])
        self.assertIn("$89,971", m["text"])
        self.assertIn("$85,000", m["text"])
        self.assertIn("Not selling? Reply 'not now' or unsubscribe", m["text"])
        self.assertIn("utm_campaign=day10", m["text"])
        self.assertIn("List-Unsubscribe", m["headers"])
        # same numbers as the fee table on the sell page
        page = self.client.get("/sell/").get_data(as_text=True)
        self.assertIn("$89,971", page)
        self.assertIn("$85,000", page)

    def test_unsubscribe_link_stops_series(self):
        self.lead()
        self.run_at(T0 + 3 * DAY)
        url = re.search(r"/unsubscribe/valuation/\S+", self.box[0]["text"]).group(0)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.run_at(T0 + 10 * DAY), 0)

    # ---- click tracking
    def test_click_is_recorded(self):
        self.client.get("/sell/?utm_source=lead&utm_medium=email&utm_campaign=day3")
        self.client.get("/sell/?utm_source=lead&utm_campaign=bogus")
        with self.app.app_context():
            rows = db.query("SELECT props FROM events WHERE name='lead_email_click'")
        self.assertEqual([json.loads(r["props"])["campaign"] for r in rows], ["day3"])

    # ---- admin
    def test_admin_columns(self):
        self.lead()
        self.lead("other@example.com")
        self.run_at(T0 + 3 * DAY)
        self.signup("admin@example.com")
        html = self.client.get("/admin/leads/").get_data(as_text=True)
        self.assertIn("Day 3 sent", html)
        self.assertIn("Day 10 sent", html)
        self.assertIn("<th>Listed</th>", html)
        row = re.search(r"<tr><td>visitor@example.com</td>.*?</tr>", html).group(0)
        self.assertEqual(re.findall(r"<td>(Yes|No)</td>", row)[-3:], ["Yes", "No", "No"])
        other = re.search(r"<tr><td>other@example.com</td>.*?</tr>", html).group(0)
        self.assertEqual(re.findall(r"<td>(Yes|No)</td>", other)[-3:], ["Yes", "No", "No"])


if __name__ == "__main__":
    unittest.main()
