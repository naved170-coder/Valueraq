"""Accounts, sessions, CSRF, rate limiting and spam traps."""
import hashlib
import hmac
import secrets
import time
from functools import wraps

from flask import abort, current_app, g, redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from . import db


# ---------------------------------------------------------------- users
def load_user():
    g.user = None
    uid = session.get("uid")
    if uid:
        u = db.query("SELECT * FROM users WHERE id = ?", (uid,), one=True)
        if u and session.get("sv", 0) != (u["session_version"] or 0):
            session.clear()  # password changed elsewhere: this device is signed out
            u = None
        if u:
            g.user = u
            _expire_trial(u)


def _expire_trial(u):
    if u["plan"] == "trial" and u["trial_ends_at"] and u["trial_ends_at"] < db.now():
        db.execute("UPDATE users SET plan='free' WHERE id=?", (u["id"],))
        g.user = db.query("SELECT * FROM users WHERE id = ?", (u["id"],), one=True)


def pro_free_until():
    """End of the 'Pro free for everyone' launch offer as a UTC timestamp, or None when it is off or over."""
    import datetime as _dt
    from flask import current_app
    day = (current_app.config.get("PRO_FREE_UNTIL") or "").strip()
    if not day:
        return None
    try:
        end = _dt.datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=_dt.timezone.utc).timestamp()
    except ValueError:
        return None
    return end if end > db.now() else None


def offer_end():
    """End of the launch offer as a UTC timestamp, even after it has passed (None when no date is set).
    Accounts created before this moment are founding members."""
    import datetime as _dt
    day = (current_app.config.get("PRO_FREE_UNTIL") or "").strip()
    if not day:
        return None
    try:
        return _dt.datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=_dt.timezone.utc).timestamp()
    except ValueError:
        return None


def is_founder(u=None):
    """A founding member: an account created before the launch offer ended. Keeps Pro for life at the founder price."""
    u = u if u is not None else g.get("user")
    end = offer_end()
    if not u or not end:
        return False
    return (u["created_at"] or 0) < end


def is_premium(u=None):
    u = u if u is not None else g.get("user")
    if not u:
        return False
    if pro_free_until():
        return True
    if u["plan"] == "pro" and u["subscription_status"] in ("active", "trialing", "past_due"):
        return True
    if u["plan"] == "trial" and (u["trial_ends_at"] or 0) > db.now():
        return True
    return u["role"] == "admin"


def create_user(email, password, name=None):
    email = email.strip().lower()
    role = "admin" if email in current_app.config["ADMIN_EMAILS"] else "user"
    uid = db.execute(
        "INSERT INTO users(email, password_hash, name, role, created_at) VALUES (?,?,?,?,?)",
        (email, generate_password_hash(password), name, role, db.now()))
    return uid


def verify(email, password):
    u = db.query("SELECT * FROM users WHERE email = ?", (email.strip().lower(),), one=True)
    if u and check_password_hash(u["password_hash"], password):
        return u
    return None


def login_user(u):
    keep = session.get("last_valuation")  # a valuation run before signup/login survives it
    session.clear()
    if keep:
        session["last_valuation"] = keep
    session.permanent = True
    session["uid"] = u["id"]
    session["sv"] = u["session_version"] or 0
    session["csrf"] = secrets.token_urlsafe(24)
    db.execute("UPDATE users SET last_login_at=? WHERE id=?", (db.now(), u["id"]))


def change_password(u, new_password):
    """Store the new password and sign out every other session; this one stays signed in.
    Changing it in Settings uses no emailed link, so it does not confirm the email address."""
    db.execute("UPDATE users SET password_hash=?, session_version=COALESCE(session_version, 0) + 1 WHERE id=?",
               (generate_password_hash(new_password), u["id"]))
    session["sv"] = (u["session_version"] or 0) + 1
    session["csrf"] = secrets.token_urlsafe(24)


def _reset_hash(token):
    import hashlib
    return hashlib.sha256(token.encode()).hexdigest()


def create_reset_token(u):
    """Returns a one-time token to email, or None if this account asked too often."""
    recent = db.query("SELECT COUNT(*) n FROM password_resets WHERE user_id=? AND created_at>?",
                      (u["id"], db.now() - 3600), one=True)["n"]
    if recent >= 3:
        return None
    token = secrets.token_hex(24)  # lowercase hex survives the lowercase-URL redirect
    minutes = current_app.config["PASSWORD_RESET_MINUTES"]
    db.execute("INSERT INTO password_resets(token_hash, user_id, created_at, expires_at) VALUES (?,?,?,?)",
               (_reset_hash(token), u["id"], db.now(), db.now() + minutes * 60))
    return token


def reset_token_user(token):
    """The user a valid, unused, unexpired token belongs to, else None."""
    r = db.query("SELECT * FROM password_resets WHERE token_hash=? AND used_at IS NULL AND expires_at>?",
                 (_reset_hash(token or ""), db.now()), one=True)
    return db.query("SELECT * FROM users WHERE id=?", (r["user_id"],), one=True) if r else None


def reset_password(token, new_password):
    """Set the password from a reset link. Every reset link for the account stops working
    and every signed-in device is signed out."""
    u = reset_token_user(token)
    if not u:
        return False
    # Using a link from the inbox also proves the email address is theirs.
    db.execute("UPDATE users SET password_hash=?, session_version=COALESCE(session_version, 0) + 1, "
               "email_verified_at=COALESCE(email_verified_at, ?) WHERE id=?",
               (generate_password_hash(new_password), db.now(), u["id"]))
    db.execute("UPDATE password_resets SET used_at=? WHERE user_id=? AND used_at IS NULL", (db.now(), u["id"]))
    return True


def start_trial(u):
    if u["trial_used"]:
        return False
    days = current_app.config["TRIAL_DAYS"]
    db.execute("UPDATE users SET plan='trial', trial_used=1, trial_started_at=?, trial_ends_at=? WHERE id=?",
               (db.now(), db.now() + days * 86400, u["id"]))
    return True


def login_required(view):
    @wraps(view)
    def wrapped(*a, **kw):
        if not g.get("user"):
            return redirect(url_for("account.login", next=request.full_path.rstrip("?")))
        return view(*a, **kw)
    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*a, **kw):
        if not g.get("user"):
            return redirect(url_for("account.login", next=request.path))
        if g.user["role"] != "admin":
            abort(404)  # don't reveal the admin area
        return view(*a, **kw)
    return wrapped


# ---------------------------------------------------------------- CSRF
def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(24)
    return session["csrf"]


def check_csrf():
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    if request.path.startswith("/api/stripe/webhook/"):
        return  # verified by signature instead
    if request.path in ("/api/events/", "/api/vitals/"):
        return  # anonymous beacons, no state change for the user
    if request.path.startswith(("/unsubscribe/valuation/", "/unsubscribe/offer/")):
        return  # signed links in emails; mail apps send the one-click unsubscribe as a bare POST
    if request.path.startswith("/unsubscribe/weekly/"):
        return  # the signed link in the email is the proof; mail apps send the one-click unsubscribe as a bare POST
    if request.path.startswith(("/tools/result/", "/calculators/result/")):
        return  # stateless calculations; keeps tool pages cacheable (no per-user token in HTML)
    sent = request.form.get("csrf") or request.headers.get("X-CSRF-Token")
    if not sent or not secrets.compare_digest(sent, session.get("csrf", "")):
        if request.path == "/signup/" or (request.path == "/sell/" and request.form.get("password")):
            from . import analytics
            analytics.signup_error("csrf", via="signup_page" if request.path == "/signup/" else "sell_form")
        abort(400, description="Your form session expired. Reload the page and try again.")


# ---------------------------------------------------------------- rate limiting
def client_ip():
    ip = request.headers.get("CF-Connecting-IP") or request.headers.get("X-Forwarded-For", request.remote_addr or "")
    return ip.split(",")[0].strip()


def rate_limited(bucket, limit, window_seconds, key=None):
    """True once `limit` hits from this connection (or `key`) fall inside the window. Stored in the database so
    every server worker counts the same hits."""
    if current_app.config.get("TESTING") and not current_app.config.get("TEST_RATE_LIMITS"):
        return False
    k = key or client_ip()
    now = int(time.time())
    n = db.query("SELECT COUNT(*) n FROM rate_hits WHERE bucket=? AND k=? AND ts>?",
                 (bucket, k, now - window_seconds), one=True)["n"]
    if n >= limit:
        from . import guard
        guard.note_block(bucket)
        return True
    db.execute("INSERT INTO rate_hits(bucket, k, ts) VALUES (?,?,?)", (bucket, k, now))
    if now % 50 == 0:   # occasional clean-up of old hits
        db.execute("DELETE FROM rate_hits WHERE ts < ?", (now - 2 * 86400,))
    return False


def count_hits(bucket, key, window_seconds):
    return db.query("SELECT COUNT(*) n FROM rate_hits WHERE bucket=? AND k=? AND ts>?",
                    (bucket, key, int(time.time()) - window_seconds), one=True)["n"]


def add_hit(bucket, key):
    db.execute("INSERT INTO rate_hits(bucket, k, ts) VALUES (?,?,?)", (bucket, key, int(time.time())))


def honeypot_tripped():
    """Hidden 'website' field must stay empty; also reject sub-2s submissions."""
    if request.form.get("vq_hp"):
        current_app.logger.warning("form blocked: trap field filled on %s", request.path)
        return True
    started = request.form.get("t0")
    if current_app.config.get("TESTING"):
        return False
    try:
        if started and time.time() - float(started) < 2:
            current_app.logger.warning("form blocked: submitted too fast on %s", request.path)
            return True
    except ValueError:
        return True
    return False


# ---------------------------------------------------------------- two-step login (emailed codes)
def twofa_active(u):
    """Two-step login applies to admins who switched it on (and only while ADMIN_2FA is not disabled)."""
    return bool(current_app.config.get("ADMIN_2FA", True) and u["role"] == "admin" and u["twofa_enabled"])


def _code_hash(code):
    return hashlib.sha256((str(current_app.config["SECRET_KEY"]) + ":code:" + code).encode()).hexdigest()


def issue_code(u, purpose):
    """Create a six-digit code valid for a few minutes. Returns None if too many were requested."""
    now = db.now()
    recent = db.query("SELECT COUNT(*) n FROM login_codes WHERE user_id=? AND created_at>?", (u["id"], now - 900),
                      one=True)["n"]
    if recent >= 5:
        return None
    code = f"{secrets.randbelow(10 ** 6):06d}"
    db.execute("DELETE FROM login_codes WHERE user_id=? AND purpose=? AND created_at<=?", (u["id"], purpose, now - 900))
    db.execute("UPDATE login_codes SET expires_at=0 WHERE user_id=? AND purpose=?", (u["id"], purpose))  # only the newest works
    db.execute("INSERT INTO login_codes(user_id, purpose, code_hash, created_at, expires_at) VALUES (?,?,?,?,?)",
               (u["id"], purpose, _code_hash(code), now, now + current_app.config["LOGIN_CODE_MINUTES"] * 60))
    return code


def check_code(u, purpose, code):
    """True once for the right, unexpired code. Five wrong tries cancel the code."""
    code = "".join(ch for ch in (code or "") if ch.isdigit())
    row = db.query("SELECT * FROM login_codes WHERE user_id=? AND purpose=? AND expires_at>? ORDER BY id DESC LIMIT 1",
                   (u["id"], purpose, db.now()), one=True)
    if not row or row["attempts"] >= 5:
        return False
    if len(code) == 6 and hmac.compare_digest(row["code_hash"], _code_hash(code)):
        db.execute("UPDATE login_codes SET expires_at=0 WHERE id=?", (row["id"],))
        return True
    db.execute("UPDATE login_codes SET attempts=attempts+1 WHERE id=?", (row["id"],))
    return False
