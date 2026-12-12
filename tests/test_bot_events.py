from app import analytics, db
from tests.test_app import Base

PHONE = "Mozilla/5.0 (Linux; Android 13; CUBOT NOTE 30) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36"
GOOGLEBOT = "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"


class BotEvents(Base):
    def count(self):
        with self.app.app_context():
            return len(db.query("SELECT 1 FROM events WHERE name='signup_started'"))

    def test_bot_user_agents_are_recognised(self):
        self.assertTrue(analytics.is_bot(GOOGLEBOT))
        self.assertTrue(analytics.is_bot("Mozilla/5.0 (compatible; bingbot/2.0)"))
        self.assertTrue(analytics.is_bot("python-requests/2.31"))
        self.assertFalse(analytics.is_bot(PHONE))
        self.assertFalse(analytics.is_bot(""))

    def test_beacon_skips_bots(self):
        before = self.count()
        self.client.post("/api/events/", data='{"n": "signup_started"}', headers={"User-Agent": GOOGLEBOT})
        self.assertEqual(self.count(), before)
        self.client.post("/api/events/", data='{"n": "signup_started"}', headers={"User-Agent": PHONE})
        self.assertEqual(self.count(), before + 1)
