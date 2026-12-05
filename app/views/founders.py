"""Phase 1 founders: "Email me this valuation" leads, the link that reopens a valuation, unsubscribe pages and the
admin Leads table."""
import csv
import io
import json

from flask import Blueprint, Response, abort, current_app, g, render_template, request, session

from .. import analytics, auth, catalog, db, founders, guard, mailer, valuation as V
from . import public as P

bp = Blueprint("founders", __name__)

MAX_INPUTS_BYTES = 4000


def _noindex():
    g.robots_header = "noindex, nofollow"


@bp.before_app_request
def _lead_email_click():
    """A visit that came from a lead follow-up email (?utm_source=lead&utm_campaign=day3 or day10) is recorded."""
    if request.method == "GET" and request.args.get("utm_source") == "lead" and not request.path.startswith("/static/"):
        camp = request.args.get("utm_campaign", "")[:20]
        if camp in ("day3", "day10"):
            analytics.server_event("lead_email_click", {"campaign": camp})


@bp.post("/valuation/email/")
def email_valuation():
    """Email the visitor their valuation and a link that reopens it. Protected by CSRF (global), a hidden trap field,
    rate limits per connection and per email address, and the throwaway-email check."""
    _noindex()
    if auth.honeypot_tripped() or auth.rate_limited("lead-ip", 8, 3600):
        abort(429)
    tool = (request.form.get("tool") or "").strip()
    if tool not in V.TOOL_INPUTS:
        abort(400)
    t = catalog.TOOLS_BY_KEY[tool]
    raw = request.form.get("inputs") or ""
    email = (request.form.get("email") or "").strip().lower()[:200]
    error, r = None, None
    try:
        if len(raw) > MAX_INPUTS_BYTES:
            raise ValueError
        x = json.loads(raw)
        if not isinstance(x, dict):
            raise ValueError
        r = V.value_business(tool, x)
    except (ValueError, TypeError, KeyError, AttributeError):   # includes V.ValuationError and bad JSON
        error = "We couldn't reopen your figures. Run the valuation again and then ask for the email."
    if not error:
        if not founders.valid_email(email):
            error = "Enter a valid email address."
        elif guard.disposable(email):
            error = "Please use your regular email address. Temporary inboxes can't be used."
        elif auth.rate_limited("lead-email", 3, 3600, key=email):
            abort(429)
    if error:
        return render_template("valuation_emailed.html", t=t, error=error, tool=tool, inputs=raw,
                               email=email), 400 if not r else 422
    lead = founders.create_lead(email, tool, json.dumps(x))
    site = current_app.config["SITE_URL"]
    mailer.valuation_email(email, t["name"], r, f"{site}/v/{lead['token']}/", founders.lead_unsub_url(lead["id"]))
    analytics.server_event("valuation_emailed", {"tool": tool})
    return render_template("valuation_emailed.html", t=t, sent=True, email=email)


@bp.get("/v/<token>/")
def reopen(token):
    """Re-run the stored figures and show the result page. The link is private: nobody can guess the token."""
    _noindex()
    lead = db.query("SELECT * FROM valuation_leads WHERE token=?", (token,), one=True)
    if not lead or lead["tool"] not in V.TOOL_INPUTS:
        abort(404)
    t = catalog.TOOLS_BY_KEY[lead["tool"]]
    try:
        x = json.loads(lead["inputs_json"])
        r = V.value_business(lead["tool"], x)
    except (ValueError, TypeError, KeyError):
        abort(404)
    session["last_valuation"] = {"tool": lead["tool"], "inputs": x}    # so "List this business" and the report still work
    html = render_template("partials/result.html", r=r, t=t, list_url=P.listing_prefill_url(t, x, r),
                           levers_open=auth.is_premium())
    return render_template("result_page.html", t=t, r=r, html=html)


@bp.route("/unsubscribe/valuation/<token>/", methods=["GET", "POST"])
def unsubscribe_valuation(token):
    """One click, no login. Stops every email to that address from valuation leads. A form switches it back on."""
    _noindex()
    lid = founders.check("lead", token)
    lead = db.query("SELECT * FROM valuation_leads WHERE id=?", (lid,), one=True) if lid else None
    if not lead:
        return render_template("founders_unsub.html", state="bad"), 404
    if request.method == "POST" and request.form.get("resume") == "1":
        db.execute("UPDATE valuation_leads SET unsubscribed=0 WHERE id=?", (lead["id"],))
        return render_template("founders_unsub.html", state="on", what="valuation", token=token)
    db.execute("UPDATE valuation_leads SET unsubscribed=1 WHERE email=?", (lead["email"],))
    return render_template("founders_unsub.html", state="off", what="valuation", token=token)


@bp.route("/unsubscribe/offer/<token>/", methods=["GET", "POST"])
def unsubscribe_offer(token):
    """Stops the launch-offer reminder emails. Works without logging in."""
    _noindex()
    uid = founders.check("offer", token)
    u = db.query("SELECT id FROM users WHERE id=?", (uid,), one=True) if uid else None
    if not u:
        return render_template("founders_unsub.html", state="bad"), 404
    if request.method == "POST" and request.form.get("resume") == "1":
        db.execute("UPDATE users SET offer_optout=0 WHERE id=?", (u["id"],))
        return render_template("founders_unsub.html", state="on", what="offer", token=token)
    db.execute("UPDATE users SET offer_optout=1 WHERE id=?", (u["id"],))
    return render_template("founders_unsub.html", state="off", what="offer", token=token)


# ---------------------------------------------------------------- admin: Leads
def _leads():
    return db.query("SELECT * FROM valuation_leads ORDER BY created_at DESC, id DESC")


@bp.get("/admin/leads/")
@auth.admin_required
def admin_leads():
    rows = _leads()
    from .. import nurture
    shown = rows[:500]
    extra = {}
    for r in shown:
        e = r["email"]
        if e not in extra:
            first = db.query("SELECT MIN(created_at) m FROM valuation_leads WHERE email=?", (e,), one=True)["m"]
            extra[e] = dict(sent=sorted(nurture.followup_state(e)), listed=nurture.listed_since(e, first))
    return render_template("admin/leads.html", rows=shown, total=len(rows), section="leads", extra=extra,
                           active=sum(1 for r in rows if not r["unsubscribed"]),
                           names={k: v["name"] for k, v in catalog.TOOLS_BY_KEY.items()})


def _cell(v):
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s   # a spreadsheet must never run an email as a formula


@bp.get("/admin/leads/export.csv")
@auth.admin_required
def admin_leads_csv():
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["email", "tool", "created_at_utc", "consent", "unsubscribed"])
    import datetime
    for r in _leads():
        w.writerow([_cell(r["email"]), r["tool"],
                    datetime.datetime.fromtimestamp(r["created_at"], datetime.timezone.utc).strftime("%Y-%m-%d %H:%M"),
                    r["consent"], r["unsubscribed"]])
    return Response(out.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=valueraq-leads.csv"})
