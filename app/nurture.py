"""Phase 1 nurture: two follow-up emails (day 3 and day 10) to people who emailed themselves a valuation and
haven't listed a business since. One person is one email address, however many valuations they ran."""
import datetime
import json
import zoneinfo

from flask import current_app

from . import catalog, db, founders, mailer, valuation as V

STEPS = (3, 10)
MAX_PER_RUN = 200
WINDOW = (9, 20)                      # send from 9:00 to 19:59 US Eastern time (the main market)
TZ = zoneinfo.ZoneInfo("America/New_York")
DAY = 86400


def in_window(ts):
    return WINDOW[0] <= datetime.datetime.fromtimestamp(ts, TZ).hour < WINDOW[1]


def fee_example(sale=100000):
    """What a seller keeps from a sale on VALUERAQ and on the two marketplaces in the site's fee comparison.
    Same config numbers and formulas as partials/selling.html."""
    c = current_app.config
    pct = c["SALE_FEE_SELLER_PCT"]
    ours = sale - (max(sale * pct / 100, c["SALE_FEE_MIN_USD"] if pct else 0))
    flippa = sale - sale * c["FEE_COMPARE_FLIPPA_PCT"] / 100 - c["FEE_COMPARE_FLIPPA_LISTING_USD"]
    ef = sale - max(sale * c["FEE_COMPARE_EF_PCT"] / 100, c["FEE_COMPARE_EF_MIN_USD"])
    return dict(sale=sale, ours=ours, flippa=flippa, ef=ef, flippa_pct=c["FEE_COMPARE_FLIPPA_PCT"],
                ef_pct=c["FEE_COMPARE_EF_PCT"])


def listed_since(email, since):
    """True if an account with this email has created any listing since `since`."""
    return bool(db.query("SELECT 1 FROM listings l JOIN users u ON u.id=l.seller_id "
                         "WHERE lower(u.email)=? AND l.created_at>=? LIMIT 1", (email, since), one=True))


def due_step(first_at, now, sent):
    """The step that applies now: the latest one whose day has come and that was not sent. Day 3 is skipped
    if day 10 is already due, so nobody gets both on one day."""
    ready = [s for s in STEPS if now >= first_at + s * DAY]
    if not ready or max(ready) in sent:
        return None
    step = max(ready)
    return step


def utm(url, step):
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}utm_source=lead&utm_medium=email&utm_campaign=day{step}"


def followup_state(email):
    """For the admin page: which steps were sent to this address."""
    return {r["step"] for r in db.query("SELECT step FROM lead_followups WHERE email=?", (email,))}


def _candidates(now):
    return db.query(
        "SELECT email, MIN(created_at) first_at, MAX(id) lead_id FROM valuation_leads GROUP BY email "
        "HAVING MIN(consent)=1 AND MAX(unsubscribed)=0 AND MIN(created_at)<=? ORDER BY MIN(created_at)",
        (now - STEPS[0] * DAY,))


def run(now=None):
    """Send the follow-ups that are due. Returns how many were sent."""
    from .views import public as P
    ts = int(now if now is not None else db.now())
    if not in_window(ts):
        return 0
    sent = 0
    for c in _candidates(ts):
        if sent >= MAX_PER_RUN:
            break
        email = c["email"]
        done = followup_state(email)
        step = due_step(c["first_at"], ts, done)
        if not step:
            continue
        if listed_since(email, c["first_at"]):
            continue
        lead = db.query("SELECT * FROM valuation_leads WHERE id=?", (c["lead_id"],), one=True)
        try:
            t = catalog.TOOLS_BY_KEY[lead["tool"]]
            x = json.loads(lead["inputs_json"])
            r = V.value_business(lead["tool"], x)
            list_url = utm(current_app.config["SITE_URL"] + P.listing_prefill_url(t, x, r), step)
        except Exception as e:           # a lead whose figures no longer work is skipped, not retried forever
            current_app.logger.error("lead follow-up skipped for lead %s: %s", lead["id"], e)
            continue
        conn = db.get_db()
        cur = conn.execute("INSERT OR IGNORE INTO lead_followups(email, step, lead_id, created_at) VALUES (?,?,?,?)",
                           (email, step, lead["id"], ts))
        conn.commit()
        if cur.rowcount != 1:
            continue                     # another worker has this one
        try:
            if mailer.lead_followup(email, step, t["name"], r, list_url, founders.lead_unsub_url(lead["id"]),
                                    fee_example(), utm(f"{current_app.config['SITE_URL']}/v/{lead['token']}/", step)):
                sent += 1
        except Exception as e:
            current_app.logger.error("lead follow-up error for lead %s: %s", lead["id"], e)
    return sent
