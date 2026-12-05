"""Phase 1 import: "We'll write your listing for you" (concierge) and the admin page that works through the requests."""
import re
import secrets

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request

from .. import activity, analytics, auth, catalog, db, guard, listing_import, listing_info, mailer, marketplace as M

bp = Blueprint("concierge", __name__)

STATUSES = ("new", "drafted", "sent", "done")
STATUS_LABEL = {"new": "New", "drafted": "Draft created", "sent": "Sent to seller", "done": "Done"}
OPEN_LIMIT = 5      # requests one account can have waiting at once


def _noindex():
    g.robots_header = "noindex, follow"


def _clean_url(raw):
    """A website address with https:// in front if missing, or None if it can't be an address."""
    u = (raw or "").strip()[:300]
    if not u or " " in u:
        return None
    if not re.match(r"https?://", u, re.I):
        u = "https://" + u
    host = re.sub(r"^https?://", "", u, flags=re.I).split("/")[0].split("?")[0]
    if "." not in host or host.startswith(".") or host.endswith(".") or "@" in host:
        return None
    return u


def _amount(name, errors, required=False):
    raw = (request.form.get(name) or "").strip()
    if not raw:
        if required:
            errors[name] = "Enter a number, for example 50000."
        return None
    n = listing_import.parse_amount(raw)
    if n is None or n > 1_000_000_000 or (n <= 0 and name == "asking_price"):
        errors[name] = "Enter a number, for example 50000."
        return None
    return n


@bp.route("/sell/concierge/", methods=["GET", "POST"])
def concierge():
    from . import render_page
    from ..seo import PageMeta
    meta = PageMeta(path="/sell/concierge/", title="We'll Write Your Listing For You",
                    description="Send us your website address and price. We write your listing and send you a draft to check. Free.",
                    robots="noindex, follow", template="form")
    ctx = dict(form=request.form if request.method == "POST" else {}, errors={}, done=False)
    if request.method == "POST":
        if auth.honeypot_tripped() or auth.rate_limited("concierge-ip", 5, 3600):
            abort(429)
        errors = ctx["errors"]
        url = _clean_url(request.form.get("website_url"))
        if not url:
            errors["website_url"] = "Enter your website address, for example example.com."
        price = _amount("asking_price", errors, required=True)
        revenue = _amount("monthly_revenue", errors)
        profit = _amount("monthly_profit", errors)
        note = (request.form.get("note") or "").strip()[:1000] or None
        user, email = g.get("user"), None
        if user:
            email = user["email"]
        else:
            email = (request.form.get("email") or "").strip().lower()[:200]
            if "@" not in email or "." not in email.split("@")[-1] or " " in email:
                errors["email"] = "Enter a valid email address."
            elif guard.disposable(email):
                errors["email"] = "Please use your regular email address. Temporary inboxes can't be used."
            elif not guard.turnstile_ok():
                errors["_check"] = "Please complete the quick check that you're not a robot, then try again."
            elif auth.rate_limited("concierge-email", 3, 3600, key=email):
                abort(429)
        if not request.form.get("agree"):
            errors["agree"] = "Please confirm that you own this business and accept the terms."
        if not errors:
            created = False
            if not user:
                user = db.query("SELECT * FROM users WHERE email=?", (email,), one=True)
                if not user:
                    uid = auth.create_user(email, secrets.token_urlsafe(24))
                    user = db.query("SELECT * FROM users WHERE id=?", (uid,), one=True)
                    created = True
                    analytics.server_event("signup", {"via": "concierge"})
                    activity.record("signup", user=user, detail="concierge listing request")
                    guard.check_signup_spike()
            waiting = db.query("SELECT COUNT(*) n FROM concierge_requests WHERE user_id=? AND status IN ('new','drafted')",
                               (user["id"],), one=True)["n"]
            if waiting >= OPEN_LIMIT:
                errors["_check"] = "You already have several requests waiting. We'll be in touch about them first."
            else:
                t = db.now()
                rid = db.execute(
                    "INSERT INTO concierge_requests(user_id, email, website_url, asking_price, monthly_revenue, "
                    "monthly_profit, note, status, created_at, updated_at) VALUES (?,?,?,?,?,?,?,'new',?,?)",
                    (user["id"], email, url, price, revenue, profit, note, t, t))
                analytics.server_event("concierge_request")
                activity.record("concierge_request", target=f"request #{rid}", user=user, detail=url)
                if created:
                    mailer.welcome(user, guard.verify_url(user) if guard.needs_verification(user) else None)
                mailer.admin_concierge_request(rid, url, price, email, revenue, profit, note)
                _noindex()
                return render_page("concierge.html", meta, **dict(ctx, done=True, email=email, created=created))
        _noindex()
        return render_page("concierge.html", meta, status=422, **ctx)
    return render_page("concierge.html", meta, **ctx)


# ---------------------------------------------------------------- admin
def _row(rid):
    r = db.query("SELECT c.*, u.email user_email, u.email_verified_at FROM concierge_requests c "
                 "JOIN users u ON u.id=c.user_id WHERE c.id=?", (rid,), one=True)
    if not r:
        abort(404)
    return r


@bp.get("/admin/concierge/")
@auth.admin_required
def admin_list():
    status = request.args.get("status") or ""
    rows = db.query("SELECT c.*, u.email user_email FROM concierge_requests c JOIN users u ON u.id=c.user_id "
                    + ("WHERE c.status=? " if status in STATUSES else "") + "ORDER BY c.created_at DESC, c.id DESC LIMIT 500",
                    (status,) if status in STATUSES else ())
    counts = {r["status"]: r["n"] for r in db.query("SELECT status, COUNT(*) n FROM concierge_requests GROUP BY status")}
    return render_template("admin/concierge.html", rows=rows, counts=counts, status=status, statuses=STATUSES,
                           labels=STATUS_LABEL, section="concierge")


@bp.get("/admin/concierge/<int:rid>/")
@auth.admin_required
def admin_one(rid):
    r = _row(rid)
    guess = listing_import.guess_category_from_url(r["website_url"], r["note"] or "")
    listing = db.query("SELECT id, title, status FROM listings WHERE id=?", (r["listing_id"],), one=True) if r["listing_id"] else None
    return render_template("admin/concierge_one.html", r=r, guess=guess, listing=listing, cats=catalog.CATEGORIES,
                           labels=STATUS_LABEL, statuses=STATUSES, section="concierge")


@bp.post("/admin/concierge/<int:rid>/draft/")
@auth.admin_required
def admin_draft(rid):
    """Create a DRAFT listing owned by the seller, prefilled with what they gave us, and email them the link."""
    r = _row(rid)
    if r["listing_id"]:
        flash("A draft was already created for this request.", "error")
        return redirect(f"/admin/concierge/{rid}/")
    cat = request.form.get("category")
    if cat not in catalog.CATS_BY_SLUG:
        cat = listing_import.guess_category_from_url(r["website_url"], r["note"] or "") or "websites"
    singular = catalog.CATS_BY_SLUG[cat]["singular"]
    title = (request.form.get("title") or "").strip()[:90]
    if len(title) < 12 or M.URL_RE.search(title):
        title = f"Draft {singular} listing: please edit this title"
    desc = (request.form.get("description") or "").strip()[:20000]
    rev, prof = r["monthly_revenue"], r["monthly_profit"]
    cols = dict(seller_id=r["user_id"], category=cat, slug=M.slugify(title), title=title, description=desc,
                asking_price=r["asking_price"], monthly_revenue=rev, monthly_profit=prof, website_url=r["website_url"],
                contact_email=r["email"], status="draft", created_at=db.now(), updated_at=db.now())
    if rev is not None and prof is not None and 0 <= prof <= rev:
        import json
        cols["expenses"] = json.dumps({"_total": rev - prof})
    if rev:
        import json
        cols["revenue_segments"] = json.dumps([{"name": "All revenue", "amount": rev}])
    lid = db.execute(f"INSERT INTO listings({', '.join(cols)}) VALUES ({','.join('?' * len(cols))})", tuple(cols.values()))
    db.execute("UPDATE users SET is_seller=1 WHERE id=?", (r["user_id"],))
    M.refresh(lid)
    listing_info.mark(lid)
    db.execute("UPDATE concierge_requests SET status='drafted', listing_id=?, updated_at=? WHERE id=?", (lid, db.now(), rid))
    u = db.query("SELECT * FROM users WHERE id=?", (r["user_id"],), one=True)
    edit_path = f"/account/listings/{lid}/edit/"
    edit_url = current_app.config["SITE_URL"] + edit_path
    verify = guard.verify_url(u, next_path=edit_path) if guard.needs_verification(u) else None
    if mailer.concierge_draft_ready(u, title, edit_url, verify):
        db.execute("UPDATE concierge_requests SET status='sent', updated_at=? WHERE id=?", (db.now(), rid))
        flash("Draft created and the seller has been emailed the link.", "ok")
    else:
        flash("Draft created, but the email could not be queued. Send the seller this link: " + edit_url, "error")
    activity.record("concierge_draft", target=f"request #{rid}", detail=f"listing #{lid}")
    return redirect(f"/admin/concierge/{rid}/")


@bp.post("/admin/concierge/<int:rid>/status/")
@auth.admin_required
def admin_status(rid):
    _row(rid)
    status = request.form.get("status")
    if status not in STATUSES:
        abort(400)
    db.execute("UPDATE concierge_requests SET status=?, updated_at=? WHERE id=?", (status, db.now(), rid))
    flash("Status updated.", "ok")
    return redirect(f"/admin/concierge/{rid}/")
