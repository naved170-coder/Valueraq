"""Phase 1 founders: valuation leads (email me this valuation), signed unsubscribe links and the launch-offer reminders."""
import hashlib
import hmac
import secrets

from flask import current_app

from . import auth, db, mailer
from .filters import long_day

REMINDER_DAYS = (30, 7, 1)
REMINDER_BATCH = 40   # users handled per run, so one page view never does too much


# ---------------------------------------------------------------- signed unsubscribe links
def _sig(kind, ident):
    key = str(current_app.config["SECRET_KEY"]).encode()
    return hmac.new(key, f"founders|{kind}|{ident}".encode(), hashlib.sha256).hexdigest()[:32]


def sign(kind, ident):
    """Lowercase letters and digits only, so the site's lowercase-URL redirect can't break the link."""
    return f"{int(ident)}-{_sig(kind, int(ident))}"


def check(kind, token):
    try:
        ident, sig = str(token).split("-")
        ident = int(ident)
    except ValueError:
        return None
    return ident if hmac.compare_digest(sig, _sig(kind, ident)) else None


def lead_unsub_url(lead_id):
    return f"{current_app.config['SITE_URL']}/unsubscribe/valuation/{sign('lead', lead_id)}/"


def offer_unsub_url(user_id):
    return f"{current_app.config['SITE_URL']}/unsubscribe/offer/{sign('offer', user_id)}/"


# ---------------------------------------------------------------- leads
def valid_email(email):
    return bool(email) and "@" in email and "." in email.split("@")[-1] and " " not in email and len(email) <= 200


def create_lead(email, tool, inputs_json):
    """Store the lead and return its row. Each request gets its own random token."""
    token = secrets.token_hex(16)
    lid = db.execute("INSERT INTO valuation_leads(email, tool, inputs_json, token, consent, unsubscribed, created_at) "
                     "VALUES (?,?,?,?,1,0,?)", (email, tool, inputs_json, token, db.now()))
    return db.query("SELECT * FROM valuation_leads WHERE id=?", (lid,), one=True)


# ---------------------------------------------------------------- launch-offer reminders
def due_reminder(now):
    """The reminder (30, 7 or 1) that applies right now: the smallest one whose moment has passed. None outside the
    last 30 days or after the offer."""
    end = auth.offer_end()
    if not end or now >= end:
        return None
    due = [d for d in REMINDER_DAYS if now >= end - d * 86400]
    return min(due) if due else None


def run_reminders(now=None):
    """Send the due reminder to each account that hasn't had it. Each user+reminder is claimed with an insert
    before sending, so several workers never send twice. Returns how many were sent."""
    ts = int(now if now is not None else db.now())
    days = due_reminder(ts)
    if not days:
        return 0
    end = auth.offer_end()
    where = "u.created_at<? AND u.offer_optout=0 AND u.weekly_opt_out=0"
    if current_app.config.get("REQUIRE_EMAIL_VERIFICATION", True):
        where += " AND u.email_verified_at IS NOT NULL"
    users = db.query(f"SELECT u.* FROM users u WHERE {where} AND NOT EXISTS "
                     "(SELECT 1 FROM offer_reminders r WHERE r.user_id=u.id AND r.days=?) ORDER BY u.id LIMIT ?",
                     (end, days, REMINDER_BATCH))
    sent = 0
    label = long_day(end)
    for u in users:
        conn = db.get_db()
        cur = conn.execute("INSERT OR IGNORE INTO offer_reminders(user_id, days, created_at) VALUES (?,?,?)",
                           (u["id"], days, ts))
        conn.commit()
        if cur.rowcount != 1:
            continue                      # another worker has this one
        try:
            if mailer.founder_reminder(u, days, label, offer_unsub_url(u["id"])):
                sent += 1
        except Exception as e:            # one person's problem must not stop the others
            current_app.logger.error("founder reminder error for user %s: %s", u["id"], e)
    return sent
