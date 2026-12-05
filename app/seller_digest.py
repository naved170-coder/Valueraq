"""Weekly seller email (Mondays, Pakistan time) and its no-login links.

  * run()            sends this week's email to each seller with a published listing, once per seller-week
  * links            "still for sale", "sold" and "unsubscribe" use signed tokens, so they work without logging in
Tokens use lowercase letters and digits only, so the site's lowercase-URL redirect can't break them.
"""
import datetime
import hashlib
import hmac
import time

from flask import current_app

from . import auth, db, insights, mailer, marketplace as M, seoauto

DAY = 86400
MIN_LIVE_DAYS = 3          # a listing needs a few days live before a weekly report makes sense
LOW_VIEWS_AFTER_DAYS = 14
LOW_VIEWS_UNDER = 10
STALE_AFTER_DAYS = 45
LINK_MAX_AGE = 60 * DAY
MAX_LISTINGS = 5


# ---------------------------------------------------------------- signed links
def _sig(kind, a, b, exp):
    key = str(current_app.config["SECRET_KEY"]).encode()
    return hmac.new(key, f"digest|{kind}|{a}|{b}|{exp}".encode(), hashlib.sha256).hexdigest()[:32]


def listing_token(kind, l, now=None):
    """kind is 'still' or 'sold'. Bound to the listing and its seller, and valid for 60 days."""
    exp = int((now or time.time()) + LINK_MAX_AGE)
    return f"{l['id']}-{exp}-{_sig(kind, l['id'], l['seller_id'], exp)}"


def check_listing_token(kind, token):
    """Returns the listing row the link belongs to, or None if it is broken or expired."""
    try:
        lid, exp, sig = str(token).split("-")
        lid, exp = int(lid), int(exp)
    except ValueError:
        return None
    if exp < time.time():
        return None
    l = db.query("SELECT * FROM listings WHERE id=?", (lid,), one=True)
    if not l or not hmac.compare_digest(sig, _sig(kind, l["id"], l["seller_id"], exp)):
        return None
    return l


def unsub_token(user_id):
    return f"{user_id}-{_sig('unsub', user_id, '', 0)}"


def check_unsub_token(token):
    try:
        uid, sig = str(token).split("-")
        uid = int(uid)
    except ValueError:
        return None
    if not hmac.compare_digest(sig, _sig("unsub", uid, "", 0)):
        return None
    return db.query("SELECT * FROM users WHERE id=?", (uid,), one=True)


# ---------------------------------------------------------------- building the email
def build_block(l, ts):
    site = current_app.config["SITE_URL"]
    today = datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).date()
    since = (today - datetime.timedelta(days=6)).isoformat()
    views = db.query("SELECT COALESCE(SUM(views),0) n FROM listing_views WHERE listing_id=? AND day>=?",
                     (l["id"], since), one=True)["n"]
    saves = db.query("SELECT COUNT(*) n FROM watchlist WHERE listing_id=? AND created_at>=?",
                     (l["id"], ts - 7 * DAY), one=True)["n"]
    msgs = db.query("SELECT COUNT(*) n FROM inquiries WHERE listing_id=? AND created_at>=?",
                    (l["id"], ts - 7 * DAY), one=True)["n"]
    s = insights.strength(l, ownership_verified=bool(l["ownership_verified_at"]))
    public_url = site + M.listing_path(l)
    b = dict(title=l["title"], views=views, saves=saves, messages=msgs, score=s["score"], label=s["label"],
             tips=s["tips"][:2], edit_url=f"{site}/account/listings/{l['id']}/edit/", low=None, stale=None)
    live_days = int((ts - (l["published_at"] or ts)) // DAY)
    if live_days >= LOW_VIEWS_AFTER_DAYS and (l["view_count"] or 0) < LOW_VIEWS_UNDER:
        pc = insights.price_check(l)
        first = ("Your asking price is above the range our price check gives for your figures. Review the price, "
                 "or explain it in the description." if pc and pc["verdict"] == "above"
                 else "Add the revenue, profit and detail buyers ask for. Buyers skip listings without figures.")
        if not l["ownership_verified_at"]:
            second = "Get the free ownership badge from My listings. It shows buyers the website is yours."
        elif (l["verification"] or "unverified") == "unverified":
            second = "Ask for the free revenue verification badge from My listings."
        else:
            second = f"Share your listing with people who might buy: {public_url}"
        b["low"] = dict(views=l["view_count"] or 0, days=live_days, suggestions=[first, second])
    stale_days = int((ts - l["updated_at"]) // DAY)
    if stale_days >= STALE_AFTER_DAYS:
        b["stale"] = dict(days=stale_days,
                          still_url=f"{site}/account/still-for-sale/{listing_token('still', l, ts)}/",
                          sold_url=f"{site}/account/mark-sold/{listing_token('sold', l, ts)}/")
    return b


def run(now=None):
    """Send this week's email. Only does anything on a Monday in Pakistan time. Returns how many were sent.

    Each seller-week is claimed with an insert before sending, so two workers never both send it."""
    ts = int(now if now is not None else db.now())
    if now is None:
        local = seoauto.local_now()
    else:
        local = datetime.datetime.fromtimestamp(ts, datetime.timezone.utc) + datetime.timedelta(
            hours=seoauto.config()["tz_hours"])
    if local.weekday() != 0:
        return 0
    week = local.date().isoformat()
    site = current_app.config["SITE_URL"]
    sellers = db.query(
        "SELECT DISTINCT u.id, u.email FROM users u JOIN listings l ON l.seller_id=u.id "
        "WHERE l.status='published' AND l.is_test=0 AND u.digest_optout=0 AND l.published_at<=? "
        "AND NOT EXISTS (SELECT 1 FROM seller_digest_sent d WHERE d.seller_id=u.id AND d.week=?) ORDER BY u.id",
        (ts - MIN_LIVE_DAYS * DAY, week))
    sent = 0
    for u in sellers:
        conn = db.get_db()
        cur = conn.execute("INSERT OR IGNORE INTO seller_digest_sent(seller_id, week, created_at) VALUES (?,?,?)",
                           (u["id"], week, ts))
        conn.commit()
        if cur.rowcount != 1:
            continue                                  # another worker has this seller-week
        try:
            listings = db.query("SELECT * FROM listings WHERE seller_id=? AND status='published' AND is_test=0 "
                                "AND published_at<=? ORDER BY published_at LIMIT ?",
                                (u["id"], ts - MIN_LIVE_DAYS * DAY, MAX_LISTINGS))
            blocks = [build_block(l, ts) for l in listings]
            if blocks and mailer.seller_weekly_digest(u["email"], blocks,
                                                      f"{site}/account/unsubscribe/{unsub_token(u['id'])}/"):
                sent += 1
        except Exception as e:  # one seller's problem must not stop the others
            current_app.logger.error("seller digest error for user %s: %s", u["id"], e)
    return sent
