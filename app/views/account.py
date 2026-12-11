"""Accounts, private reports, seller listings, inquiries and billing. All noindex + private."""
import json
import secrets

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, session, url_for

from .. import activity, googleauth, guard, listing_info, analytics, auth, billing, catalog, db, insights, mailer, marketplace as M, ownership, valuation as V
from ..views.marketplace import ALL_FIELDS, LISTING_FIELDS, _completeness_errors, _read_listing_form, form_context

bp = Blueprint("account", __name__)


def _safe_next(default="/account/"):
    nxt = request.values.get("next") or ""
    if nxt.startswith("/") and not nxt.startswith("//") and "\\" not in nxt:
        return nxt
    return default


def _r(template, **ctx):
    return render_template(template, **ctx)


# ---------------------------------------------------------------- auth
@bp.route("/signup/", methods=["GET", "POST"])
def signup():
    if g.get("user"):
        return redirect(_safe_next())
    error = None
    if request.method == "POST":
        # No hidden trap field here, so browser autofill works normally.
        if auth.rate_limited("signup", 5, 3600):
            current_app.logger.warning("signup blocked: rate limit")
            analytics.signup_error("rate_limit")
            return _r("account/signup.html", next=_safe_next(""),
                      error="Too many attempts from this connection. Wait a few minutes and try again."), 429
        email = (request.form.get("email") or "").strip().lower()
        pw = request.form.get("password") or ""
        reason = None
        if "@" not in email or "." not in email.split("@")[-1]:
            error, reason = "Enter a valid email address.", "email"
        elif len(pw) < 8:
            error, reason = "Use a password of at least 8 characters.", "password"
        elif guard.disposable(email):
            error = "Please use your regular email address. Temporary inboxes can't be used for accounts."
            reason = "disposable"
        elif not guard.turnstile_ok():
            error, reason = "Please complete the quick check that you're not a robot, then try again.", "bot_check"
        elif not request.form.get("agree"):
            error, reason = "Accept the terms and privacy policy to create an account.", "terms"
        elif db.query("SELECT 1 FROM users WHERE email=?", (email,), one=True):
            error, reason = "An account with this email already exists. Log in instead.", "exists"
        if reason:
            analytics.signup_error(reason)
        else:
            uid = auth.create_user(email, pw)
            u = db.query("SELECT * FROM users WHERE id=?", (uid,), one=True)
            tool = analytics.tool_context()
            auth.login_user(u)
            g.user = u
            analytics.server_event("signup", {"tool": tool} if tool else None)
            activity.record("signup", user=u)
            mailer.welcome(u, guard.verify_url(u, _safe_next("")) if guard.needs_verification(u) else None)
            guard.check_signup_spike()
            return redirect(_safe_next())
    return _r("account/signup.html", error=error, next=_safe_next(""), tool_key=analytics.tool_context())


def _start_two_step(u, nxt):
    """Admins with two-step login get an emailed code; the sign-in finishes on the code page."""
    code = auth.issue_code(u, "login")
    if code:
        mailer.login_code(u["email"], code)
    keep = session.get("last_valuation")
    session.clear()
    if keep:
        session["last_valuation"] = keep
    session["pending_uid"], session["pending_at"], session["pending_next"] = u["id"], db.now(), nxt
    activity.record("login_code_sent", user=u)
    return redirect(url_for("account.login_code"))


@bp.route("/login/", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        if auth.rate_limited("login", 20, 900):
            current_app.logger.warning("login blocked: rate limit")
            return _r("account/login.html", next=_safe_next(""),
                      error="Too many attempts from this connection. Wait a few minutes and try again."), 429
        email_key = (request.form.get("email") or "").strip().lower()[:200]
        if email_key and auth.count_hits("loginfail", email_key, 900) >= 10:
            guard.note_block("loginfail")
            activity.record("login_failed", email=email_key)
            return _r("account/login.html", next=_safe_next(""),
                      error="Too many wrong passwords for this account. Wait 15 minutes, or reset your password."), 429
        u = auth.verify(request.form.get("email") or "", request.form.get("password") or "")
        if not u and email_key:
            auth.add_hit("loginfail", email_key)
        if u and auth.twofa_active(u):
            return _start_two_step(u, _safe_next())
        if u:
            auth.login_user(u)
            activity.record("login", user=u)
            return redirect(_safe_next())
        activity.record("login_failed", email=(request.form.get("email") or "").strip().lower())
        error = "That email and password don't match an account."
    return _r("account/login.html", error=error, next=_safe_next(""))


# ---------------------------------------------------------------- Continue with Google
def _google_fail(msg="We couldn't sign you in with Google. Please try again, or use your email and password."):
    flash(msg, "error")
    return redirect(url_for("account.login"))


@bp.get("/auth/google/start")
def google_start():
    if not googleauth.enabled():
        abort(404)
    state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    session["g_state"], session["g_nonce"], session["g_next"] = state, nonce, _safe_next("")
    return redirect(googleauth.authorize_url(state, nonce))


@bp.get("/auth/google/callback")
def google_callback():
    if not googleauth.enabled():
        abort(404)
    state, nonce, nxt = session.pop("g_state", None), session.pop("g_nonce", None), session.pop("g_next", "") or ""
    sent = request.args.get("state") or ""
    if not state or not secrets.compare_digest(state, sent):
        return _google_fail("That Google sign-in link expired. Please try again.")
    if request.args.get("error") or not request.args.get("code"):
        return _google_fail("Google sign-in was cancelled.")
    if auth.rate_limited("google", 20, 900):
        return _google_fail("Too many attempts from this connection. Wait a few minutes and try again.")
    try:
        prof = googleauth.fetch_profile(request.args["code"], nonce)
    except googleauth.GoogleError as e:
        current_app.logger.warning("google sign-in failed: %s", e)
        return _google_fail("Google did not confirm your email address, so we couldn't sign you in.")
    nxt = nxt if nxt.startswith("/") and not nxt.startswith("//") and "\\" not in nxt else ""
    email = prof["email"]
    u = db.query("SELECT * FROM users WHERE email=?", (email,), one=True)
    if u:
        if not u["email_verified_at"]:
            # Google proves the email is theirs. Retire any password set before it was confirmed, so a
            # stranger who pre-registered this address cannot get in.
            from werkzeug.security import generate_password_hash
            db.execute("UPDATE users SET email_verified_at=?, password_hash=?, session_version=COALESCE(session_version,0)+1 "
                       "WHERE id=?", (db.now(), generate_password_hash(secrets.token_urlsafe(32)), u["id"]))
            u = db.query("SELECT * FROM users WHERE id=?", (u["id"],), one=True)
            if M.submit_held(u["id"]):
                flash("Your listing has been sent to our reviewers.", "ok")
        if auth.twofa_active(u):
            return _start_two_step(u, nxt or "/account/")
        auth.login_user(u)
        g.user = u
        activity.record("login", user=u, detail="google")
        return redirect(nxt or "/account/")
    if guard.disposable(email):
        return _google_fail("Please use your regular email address. Temporary inboxes can't be used for accounts.")
    uid = auth.create_user(email, secrets.token_urlsafe(32), prof["name"])
    db.execute("UPDATE users SET email_verified_at=? WHERE id=?", (db.now(), uid))
    u = db.query("SELECT * FROM users WHERE id=?", (uid,), one=True)
    auth.login_user(u)
    g.user = u
    props = {"source": "google"}
    tool = analytics.tool_context()
    if tool:
        props["tool"] = tool
    analytics.server_event("signup", props)
    activity.record("signup", user=u, detail="google")
    mailer.welcome(u, None)
    guard.check_signup_spike()
    return redirect(nxt or "/account/")


@bp.route("/verify-email/<token>/")
def verify_email(token):
    uid = guard.check_token(token)
    if not uid:
        flash("That confirmation link is broken or has expired. Log in and send a new one.", "error")
        return redirect(url_for("account.home") if g.get("user") else url_for("account.login"))
    db.execute("UPDATE users SET email_verified_at=COALESCE(email_verified_at, ?) WHERE id=?", (db.now(), uid))
    u = db.query("SELECT * FROM users WHERE id=?", (uid,), one=True)
    activity.record("email_verified", user=u)
    from .market_account import release_held_inquiries
    released = release_held_inquiries(uid)
    sent = (" Your message to the seller has been sent." if released == 1
            else f" Your {released} messages to sellers have been sent." if released else "")
    submitted = M.submit_held(uid)
    mine = bool(g.get("user")) and g.user["id"] == uid
    if submitted:
        what = (f" Your listing “{submitted[0]['title']}” has been sent to our reviewers." if len(submitted) == 1
                else f" Your {len(submitted)} listings have been sent to our reviewers.")
        flash("Thanks, your email address is confirmed." + sent + what, "ok")
        if mine and not _safe_next(""):
            return redirect(url_for("account.listing_in_review", lid=submitted[0]["id"]) if len(submitted) == 1
                            else url_for("account.listings"))
        if mine:
            return redirect(_safe_next(""))
        nxt = _safe_next("")
        return redirect(url_for("account.login", next=nxt or "/account/listings/"))
    ready = db.query("SELECT id FROM listings WHERE seller_id=? AND status='draft' AND is_test=0", (uid,))
    ready = [r for r in ready if not listing_info.missing_core(db.query("SELECT * FROM listings WHERE id=?", (r["id"],), one=True))]
    if ready and g.get("user") and g.user["id"] == uid:
        flash("Thanks, your email address is confirmed." + sent + " Your listing is ready: select Submit for review below to send it.", "ok")
        return redirect(url_for("account.listings"))
    flash("Thanks, your email address is confirmed." + sent, "ok")
    nxt = _safe_next("")   # same-site paths only; the sign-up page address rides along in the link
    if g.get("user"):
        return redirect(nxt or url_for("account.home"))
    return redirect(url_for("account.login", next=nxt) if nxt else url_for("account.login"))


@bp.post("/verify-email/resend/")
@auth.login_required
def verify_resend():
    if not guard.needs_verification(g.user):
        flash("Your email address is already confirmed.", "ok")
    elif auth.rate_limited(f"verify:{g.user['id']}", 3, 3600):
        flash("We've sent a few links already. Check your spam folder, or try again in an hour.", "error")
    else:
        mailer.verify_email(g.user, guard.verify_url(g.user))
        flash(f"We sent a new confirmation link to {g.user['email']}.", "ok")
    return redirect("/account/")


def _pending_user():
    uid, at = session.get("pending_uid"), session.get("pending_at") or 0
    if not uid or at < db.now() - 900:
        return None
    return db.query("SELECT * FROM users WHERE id=?", (uid,), one=True)


@bp.route("/login/code/", methods=["GET", "POST"])
def login_code():
    """Second step for admins with two-step login: the code we emailed."""
    u = _pending_user()
    if not u:
        session.pop("pending_uid", None)
        flash("Please log in again.", "error")
        return redirect(url_for("account.login"))
    error = None
    if request.method == "POST":
        if auth.rate_limited("login", 20, 900):
            return _r("account/login_code.html", email=u["email"],
                      error="Too many attempts from this connection. Wait a few minutes and try again."), 429
        if request.form.get("resend"):
            code = auth.issue_code(u, "login")
            if code:
                mailer.login_code(u["email"], code)
                flash("We sent a new code. Only the newest code works.", "ok")
            else:
                flash("Too many codes requested. Wait 15 minutes and try again.", "error")
            return redirect(url_for("account.login_code"))
        if auth.check_code(u, "login", request.form.get("code")):
            nxt = session.get("pending_next") or "/account/"
            auth.login_user(u)
            activity.record("login", user=u, detail="two-step")
            return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else "/account/")
        activity.record("login_code_failed", user=u)
        error = "That code isn't right or has expired. Check the newest email, or send a new code."
    return _r("account/login_code.html", email=u["email"], error=error), (422 if error else 200)


@bp.route("/forgot-password/", methods=["GET", "POST"])
def forgot_password():
    sent = False
    if request.method == "POST":
        if auth.rate_limited("forgot", 8, 3600):
            return _r("account/forgot.html", sent=False,
                      error="Too many attempts from this connection. Wait a few minutes and try again."), 429
        email = (request.form.get("email") or "").strip().lower()
        u = db.query("SELECT * FROM users WHERE email=?", (email,), one=True) if email else None
        if u:
            token = auth.create_reset_token(u)
            if token:
                mailer.password_reset(u, token)
            activity.record("password_reset_requested", user=u)
            current_app.logger.info("password reset requested for user %s (%s)", u["id"],
                                    "sent" if token else "throttled")
        # Same answer whether or not the account exists, so the form can't be used to find accounts.
        sent = True
    return _r("account/forgot.html", sent=sent, error=None)


@bp.route("/reset-password/<token>/", methods=["GET", "POST"])
def reset_password(token):
    if not auth.reset_token_user(token):
        return _r("account/reset.html", invalid=True, errors={}), 410
    errors = {}
    if request.method == "POST":
        new = request.form.get("new_password") or ""
        confirm = request.form.get("confirm_password") or ""
        if len(new) < 8:
            errors["new_password"] = "Use at least 8 characters."
        elif new != confirm:
            errors["confirm_password"] = "The two passwords don't match."
        u = auth.reset_token_user(token)
        if not errors and auth.reset_password(token, new):
            activity.record("password_reset_completed", user=u)
            session.clear()
            flash("Your password has been changed. Log in with your new password.", "ok")
            if M.submit_held(u["id"]):
                flash("Your email address is confirmed and your listing has been sent to our reviewers.", "ok")
            return redirect(url_for("account.login"))
    return _r("account/reset.html", invalid=False, errors=errors), (422 if errors else 200)


@bp.post("/logout/")
def logout():
    session.clear()
    return redirect("/")


# ---------------------------------------------------------------- settings
@bp.route("/account/settings/", methods=["GET", "POST"])
@auth.login_required
def settings():
    errors = {}
    if request.method == "POST":
        if auth.rate_limited(f"pwchange:{g.user['id']}", 10, 900):
            return _r("account/settings.html", errors={"_": "Too many attempts. Wait a few minutes and try again."}), 429
        cur = request.form.get("current_password") or ""
        new = request.form.get("new_password") or ""
        confirm = request.form.get("confirm_password") or ""
        from werkzeug.security import check_password_hash
        if not check_password_hash(g.user["password_hash"], cur):
            errors["current_password"] = "That isn't your current password."
        if len(new) < 8:
            errors["new_password"] = "Use at least 8 characters."
        elif new == cur:
            errors["new_password"] = "Choose a password different from your current one."
        if not errors.get("new_password") and new != confirm:
            errors["confirm_password"] = "The two new passwords don't match."
        if not errors:
            auth.change_password(g.user, new)
            activity.record("password_changed")
            current_app.logger.info("password changed for user %s", g.user["id"])
            flash("Your password has been changed. Other devices have been signed out.", "ok")
            return redirect(url_for("account.settings"))
    return _r("account/settings.html", errors=errors), (422 if errors else 200)


@bp.post("/account/settings/name/")
@auth.login_required
def settings_name():
    name = " ".join((request.form.get("name") or "").split())[:80] or None
    db.execute("UPDATE users SET name=? WHERE id=?", (name, g.user["id"]))
    flash("Your name is saved." if name else "Your name is removed.", "ok")
    return redirect(url_for("account.settings"))


@bp.post("/account/settings/two-step/")
@auth.login_required
def two_step():
    """Admins switch two-step login on by proving the emailed code arrives, so they can't lock themselves out."""
    u = g.user
    if u["role"] != "admin" or not current_app.config["ADMIN_2FA"]:
        abort(404)
    action = request.form.get("action")
    if auth.rate_limited(f"twostep:{u['id']}", 15, 900):
        abort(429)
    if action == "send" and not u["twofa_enabled"]:
        code = auth.issue_code(u, "enable")
        if code and mailer.login_code(u["email"], code, "enable"):
            session["twofa_setup"] = True
            flash(f"We emailed a code to {u['email']}. Enter it below to switch two-step login on.", "ok")
        elif code:
            flash("Email isn't working on the website yet, so two-step login can't be switched on.", "error")
        else:
            flash("Too many codes requested. Wait 15 minutes and try again.", "error")
    elif action == "confirm" and not u["twofa_enabled"]:
        if auth.check_code(u, "enable", request.form.get("code")):
            db.execute("UPDATE users SET twofa_enabled=1 WHERE id=?", (u["id"],))
            session.pop("twofa_setup", None)
            activity.record("two_step_enabled")
            flash("Two-step login is on. From now on we email you a code each time you log in.", "ok")
        else:
            flash("That code isn't right or has expired. Send a new code and try again.", "error")
    elif action == "disable" and u["twofa_enabled"]:
        from werkzeug.security import check_password_hash
        if check_password_hash(u["password_hash"], request.form.get("current_password") or ""):
            db.execute("UPDATE users SET twofa_enabled=0 WHERE id=?", (u["id"],))
            activity.record("two_step_disabled")
            flash("Two-step login is off.", "ok")
        else:
            flash("That isn't your current password, so two-step login stays on.", "error")
    return redirect(url_for("account.settings") + "#two-step")


# ---------------------------------------------------------------- dashboard
@bp.get("/account/")
@auth.login_required
def home():
    u = g.user
    reports = db.query("SELECT * FROM reports WHERE user_id=? ORDER BY created_at DESC LIMIT 5", (u["id"],))
    listings = db.query("SELECT * FROM listings WHERE seller_id=? ORDER BY updated_at DESC LIMIT 5", (u["id"],))
    from .market_account import unread_count
    inbox = unread_count(u)
    n = lambda sql: db.query(sql, (u["id"],), one=True)["n"]
    steps = [
        dict(done=bool(reports), label="Value a business and save the report", href="/tools/", cta="Open the valuation tools"),
        dict(done=n("SELECT (SELECT COUNT(*) FROM watchlist WHERE user_id=?1) + (SELECT COUNT(*) FROM saved_searches "
                    "WHERE user_id=?1) n") > 0, label="Save a listing or a search to get email alerts",
             href="/businesses-for-sale/", cta="Browse businesses for sale"),
        dict(done=bool(listings), label="List a business for sale (free)", href="/sell/", cta="Create a listing"),
    ]
    return _r("account/home.html", reports=reports, listings=listings, inbox=inbox, steps=steps,
              steps_done=sum(s["done"] for s in steps),
              tools=catalog.TOOLS, trial_days=_trial_days_left(u))


def _trial_days_left(u):
    if u["plan"] == "trial" and u["trial_ends_at"]:
        return max(0, (u["trial_ends_at"] - db.now() + 86399) // 86400)
    return None


# ---------------------------------------------------------------- reports
@bp.get("/account/reports/")
@auth.login_required
def reports():
    rows = db.query("SELECT * FROM reports WHERE user_id=? ORDER BY created_at DESC", (g.user["id"],))
    return _r("account/reports.html", reports=rows, limit=None if auth.is_premium() else
              current_app.config["FREE_SAVED_REPORTS"])


@bp.get("/account/reports/new/")
@auth.login_required
def report_new():
    pending = session.get("last_valuation")
    if not pending:
        flash("Run a valuation first, then open the detailed report.", "error")
        return redirect("/tools/")
    from flask import current_app
    if not auth.is_premium():
        n = db.query("SELECT COUNT(*) n FROM reports WHERE user_id=?", (g.user["id"],), one=True)["n"]
        if n >= current_app.config["FREE_SAVED_REPORTS"]:
            flash(f"Free accounts keep {current_app.config['FREE_SAVED_REPORTS']} saved reports. Start the free "
                  f"{current_app.config['TRIAL_DAYS']}-day Pro trial or delete an old report to save this one.", "error")
            return redirect(url_for("account.reports"))
    tool = pending["tool"]
    x = pending["inputs"]
    try:
        r = V.value_business(tool, x)
    except V.ValuationError as e:
        flash(str(e), "error")
        return redirect("/tools/")
    token = secrets.token_hex(16)  # lowercase: URLs are case-normalised
    title = f"{V.TYPE_LABEL[tool]} valuation"
    db.execute("INSERT INTO reports(token, user_id, tool, title, inputs_json, result_json, ai_commentary, "
               "methodology_version, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
               (token, g.user["id"], tool, title, json.dumps(x), json.dumps(r), None, V.METHODOLOGY_VERSION,
                db.now()))
    session.pop("last_valuation", None)
    return redirect(url_for("account.report", token=token))


@bp.get("/reports/private/<token>/")
@auth.login_required
def report(token):
    rep = db.query("SELECT * FROM reports WHERE token=?", (token,), one=True)
    if not rep or (rep["user_id"] != g.user["id"] and g.user["role"] != "admin"):
        abort(404)  # never reveal that a private report exists
    r = json.loads(rep["result_json"])
    analytics.server_event("report_viewed", {"tool": rep["tool"]})
    t = catalog.TOOLS_BY_KEY[rep["tool"]]
    return _r("account/report.html", rep=rep, r=r, t=t, cat=catalog.CAT_BY_TOOL[rep["tool"]],
              checklist=CHECKLISTS.get(rep["tool"], []) + CHECKLISTS["all"])


@bp.post("/reports/private/<token>/delete/")
@auth.login_required
def report_delete(token):
    db.execute("DELETE FROM reports WHERE token=? AND user_id=?", (token, g.user["id"]))
    flash("Report deleted.", "ok")
    return redirect(url_for("account.reports"))


CHECKLISTS = {
    "all": [
        "Profit and loss statements for the last 24 months, reconciled to bank or payment-processor deposits.",
        "Proof of ownership for the domain, code, accounts and trademarks being transferred.",
        "A list of every recurring expense, contractor and tool subscription the buyer will inherit.",
        "A written summary of the tasks the owner performs each week, with time estimates.",
    ],
    "website": ["Analytics access (read-only) covering at least 12 months, with traffic by channel.",
                "Search Console history showing clicks and any manual actions.",
                "Affiliate or ad-network dashboards matching the revenue claimed."],
    "saas": ["MRR by month with new, expansion, contraction and churned MRR.",
             "Customer list with plan, start date and contract terms (anonymised if needed).",
             "Hosting and third-party service costs, to confirm gross margin."],
    "ai": ["Model and API providers used, their terms of service and monthly usage cost.",
           "Evidence of what the product adds beyond the underlying model (data, workflow, integrations).",
           "MRR by month with churned revenue."],
    "app": ["App Store and Google Play console access showing downloads, revenue and ratings.",
            "Active-user trend and retention by cohort.",
            "Paid acquisition spend and cost per install, if any."],
    "newsletter": ["Email platform access showing list growth, opens and clicks over 12 months.",
                   "Sponsor list with rates, repeat bookings and payment records.",
                   "Subscriber acquisition sources and any paid growth spend."],
    "ecommerce": ["Supplier contracts, lead times and landed cost per SKU.",
                  "Inventory count and valuation method at closing.",
                  "Marketplace account health (for example Amazon) and ad spend by channel."],
}


# ---------------------------------------------------------------- seller listings
@bp.get("/account/listings/")
@auth.login_required
def listings():
    rows = db.query("SELECT * FROM listings WHERE seller_id=? ORDER BY updated_at DESC", (g.user["id"],))
    decorated = []
    for r in rows:
        d = dict(r)
        d["path"] = M.listing_path(r)
        d["flags"] = M.decode_flags(r["quality_flags"])
        d["inquiries"] = db.query("SELECT COUNT(*) n FROM inquiries WHERE listing_id=?", (r["id"],), one=True)["n"]
        d["core_missing"] = listing_info.missing_core(r)
        d["live_missing"] = listing_info.missing_live(r)
        if r["status"] not in ("removed", "suspended", "sold"):
            d["strength"] = insights.strength(r, ownership_verified=bool(r["ownership_verified_at"]))
            d["price_check"] = insights.price_check(r)
            d["own_host"] = ownership.host_of(r["website_url"])
            d["own_code"] = ownership.code_for(r) if d["own_host"] else None
        decorated.append(d)
    interest = {r["listing_id"] for r in db.query("SELECT listing_id FROM feature_interest WHERE user_id=?",
                                                  (g.user["id"],))}
    return _r("account/listings.html", listings=decorated, billing_enabled=billing.enabled(),
              featured_plans=current_app.config["FEATURED_PLANS"], interest=interest,
              slots={c: M.featured_slots(c) for c in {r["category"] for r in rows}},
              featured_ok=request.args.get("featured") == "success")


@bp.route("/account/listings/<int:lid>/edit/", methods=["GET", "POST"])
@auth.login_required
def listing_edit(lid):
    l = db.query("SELECT * FROM listings WHERE id=? AND seller_id=?", (lid, g.user["id"]), one=True)
    if not l or l["status"] in ("removed", "suspended"):
        abort(404)
    errors = {}
    data = dict(l)
    if request.method == "POST":
        draft = request.form.get("intent") == "draft"
        held = not draft and l["status"] in ("draft", "rejected") and guard.needs_verification(g.user)
        if held:
            draft = True   # pressed Submit, but the email isn't confirmed yet
        data, errors = _read_listing_form(draft=draft)
        if data.get("monthly_profit") is None and not data.get("expenses") and l["monthly_profit"] is not None:
            data["monthly_profit"] = l["monthly_profit"]   # older listing without a cost breakdown yet
        gaps = [] if draft else _completeness_errors(data)
        if gaps and not errors:
            errors["_gaps"] = gaps
        if not errors:
            if data["title"] != l["title"]:
                M.change_slug(lid, data["title"], by=f"user:{g.user['id']}")
            sets = ", ".join(f"{f}=?" for f in ALL_FIELDS)
            # Material edits to a live listing go back through moderation; a complete draft is sent for review.
            if draft:
                new_status = "draft" if l["status"] in ("draft", "rejected") else l["status"]
            else:
                new_status = "pending" if l["status"] in ("published", "rejected", "draft") else l["status"]
            db.execute(f"UPDATE listings SET {sets}, status=?, updated_at=? WHERE id=?",
                       (*[data.get(f) for f in ALL_FIELDS], new_status, db.now(), lid))
            listing_info.mark(lid)
            if new_status == "pending" and l["status"] == "draft":
                mailer.admin_new_listing(data["title"], data["category"], g.user["email"])
            if l["ownership_verified_at"] and ownership.host_of(data["website_url"]) != l["ownership_host"]:
                # The check was for a different website: the badge can't carry over.
                db.execute("UPDATE listings SET ownership_verified_at=NULL, ownership_method=NULL, ownership_host=NULL "
                           "WHERE id=?", (lid,))
            M.refresh(lid)
            auto_submit = M.hold_until_confirmed(lid, held)   # a plain "Save as draft" clears the mark
            if new_status == "pending" and l["status"] == "draft":
                return redirect(url_for("account.listing_in_review", lid=lid))
            if auto_submit:
                flash("Changes saved. Confirm your email with the link we sent you and your listing goes to our "
                      "reviewers automatically.", "ok")
            elif held:
                flash("Saved as a draft. Confirm your email address (we sent you a link), add the missing details, "
                      "then submit it for review.", "bad")
            else:
                flash("Changes saved. Edited listings are re-checked before they go live again.", "ok")
            return redirect(url_for("account.listings"))
    return _r("sell_form_page.html", data=data, errors=errors, cats=catalog.CATEGORIES,
              models=catalog.BUSINESS_MODELS, editing=l, **form_context(data))


@bp.post("/account/listings/<int:lid>/status/")
@auth.login_required
def listing_status(lid):
    l = db.query("SELECT * FROM listings WHERE id=? AND seller_id=?", (lid, g.user["id"]), one=True)
    if not l:
        abort(404)
    action = request.form.get("action")
    if action in ("sold", "withdraw", "submit"):
        activity.record("listing_" + action, target=f"listing #{lid}")
    if action == "sold" and l["status"] == "published":
        M.set_status(lid, "sold", by=f"user:{g.user['id']}")
        from .market_account import notify_watchers
        notify_watchers(lid, old_status=l["status"])
        flash("Marked as sold. The page stays visible with a sold notice and leaves search results.", "ok")
    elif action == "withdraw":
        M.set_status(lid, "removed", by=f"user:{g.user['id']}", note="withdrawn by seller")
        flash("Listing withdrawn.", "ok")
    elif action == "submit" and l["status"] == "draft" and guard.needs_verification(g.user):
        if M.hold_until_confirmed(lid, True):
            flash("Confirm your email address and your listing goes to our reviewers automatically. We sent you a link; "
                  "you can send it again from the banner above.", "ok")
        else:
            flash("Confirm your email address first. We sent you a link; you can send it again from the banner above.", "bad")
    elif action == "submit" and l["status"] == "draft" and listing_info.missing_core(l):
        flash("Add the missing details first: " + "; ".join(listing_info.missing_core(l)) + ".", "bad")
        return redirect(url_for("account.listing_edit", lid=lid))
    elif action == "submit" and l["status"] == "draft":
        M.set_status(lid, "pending", by=f"user:{g.user['id']}")
        mailer.admin_new_listing(l["title"], l["category"], g.user["email"])
        left = listing_info.missing_live(l)
        if left:
            flash("Add before it goes live: " + "; ".join(left) + ".", "ok")
        return redirect(url_for("account.listing_in_review", lid=lid))
    return redirect(url_for("account.listings"))


@bp.get("/account/listings/<int:lid>/in-review/")
@auth.login_required
def listing_in_review(lid):
    """Where a seller lands after sending a listing for review: what to do while they wait."""
    l = db.query("SELECT * FROM listings WHERE id=? AND seller_id=?", (lid, g.user["id"]), one=True)
    if not l or l["status"] in ("removed", "suspended"):
        abort(404)
    s = insights.strength(l, ownership_verified=bool(l["ownership_verified_at"]))
    has_site = bool(ownership.host_of(l["website_url"]))
    return _r("account/listing_review.html", l=l, strength=s, has_site=has_site,
              live=l["status"] == "published", pending=l["status"] == "pending",
              verify_on=current_app.config["VERIFICATION_REQUESTS_ENABLED"],
              verify_asked=bool(l["verification_requested_at"]) or (l["verification"] or "unverified") != "unverified")


@bp.post("/account/listings/<int:lid>/feature/")
@auth.login_required
def listing_feature(lid):
    l = db.query("SELECT * FROM listings WHERE id=? AND seller_id=? AND status='published'", (lid, g.user["id"]), one=True)
    if not l:
        abort(404)
    try:
        plan = request.form.get("plan", "featured_monthly")
        return redirect(billing.featured_checkout(g.user, lid, plan), 303)
    except billing.BillingError as e:
        flash(str(e), "error")
        return redirect(url_for("account.listings"))


# ---------------------------------------------------------------- billing
@bp.get("/account/billing/")
@auth.login_required
def billing_page():
    from flask import current_app
    return _r("account/billing.html", plans=current_app.config["PLANS"], enabled=billing.enabled(),
              featured_plans=current_app.config["FEATURED_PLANS"],
              trial_days=_trial_days_left(g.user), trial_ends=g.user["trial_ends_at"],
              checkout=request.args.get("checkout"))


@bp.post("/account/trial/")
@auth.login_required
def trial():
    if auth.pro_free_until():
        flash("Pro is already free for your account, so you don't need the trial. Your one free trial is saved for later.", "ok")
        return redirect(_safe_next("/account/billing/"))
    if auth.start_trial(g.user):
        analytics.server_event("trial_started")
        flash(f"Your {current_app.config['TRIAL_DAYS']}-day Pro trial has started. No card needed.", "ok")
    else:
        flash("This account has already used its free trial.", "error")
    return redirect(_safe_next("/account/billing/"))


@bp.post("/checkout/<plan>/")
@auth.login_required
def checkout(plan):
    try:
        return redirect(billing.subscription_checkout(g.user, plan), 303)
    except billing.BillingError as e:
        flash(str(e), "error")
        return redirect(url_for("account.billing_page"))


@bp.post("/account/billing/portal/")
@auth.login_required
def portal():
    try:
        return redirect(billing.portal(g.user), 303)
    except billing.BillingError as e:
        flash(str(e), "error")
        return redirect(url_for("account.billing_page"))
