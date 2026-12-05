"""Brokers and agencies: the public /brokers/ page and application, the public broker page, the CSV bulk upload
for approved brokers, and the admin pages (Brokers, approve a whole upload)."""
import csv
import io
import json

from flask import Blueprint, Response, abort, flash, g, redirect, render_template, request, url_for

from .. import activity, auth, brokers as B, catalog, db, guard, listing_info, mailer, marketplace as M
from ..seo import PageMeta
from . import render_page
from .marketplace import ALL_FIELDS, _completeness_errors, _decorate, _inline_signup, _read_listing_form

bp = Blueprint("brokers", __name__)

LABELS = {"category": "Category", "title": "Title", "description": "Description", "asking_price": "Asking price",
          "monthly_revenue": "Monthly revenue", "monthly_profit": "Monthly profit", "age_years": "Age",
          "website_url": "Website", "monthly_traffic": "Monthly visits", "owner_hours": "Owner hours",
          "costs_total": "Monthly costs", "contact_phone": "Phone", "headline": "Headline",
          "business_model": "Monetization notes"}


BLOCKING_FLAGS = ("Contains spam phrases", "Description is ", "Monthly profit is higher", "More than two links")


# ---------------------------------------------------------------- /brokers/ and the application
@bp.route("/brokers/", methods=["GET", "POST"])
def brokers():
    meta = PageMeta(path="/brokers/", title="List your clients' businesses free",
                    meta_title="Free listings for business brokers and agencies | VALUERAQ",
                    description="Brokers and agencies list clients' online businesses free on VALUERAQ. No commission, "
                                "bulk CSV upload, and your firm shown on every listing.",
                    breadcrumbs=[("Brokers", "/brokers/")], template="page")
    user = g.get("user")
    mine = B.get(user["id"]) if user else None
    errors, values, status_code, account_error = {}, {}, 200, None
    if request.method == "POST":
        if auth.honeypot_tripped() or auth.rate_limited("broker-apply", 6, 3600):
            abort(429)
        values, errors = B.read_application(request.form)
        if mine and mine["status"] in ("pending", "approved"):
            errors["_status"] = "You have already applied."
        if not errors and not user:
            user, account_error = _inline_signup({}, min_password=10)
            if account_error:
                errors["_account"] = account_error
                status_code = 429 if account_error.startswith("Too many") else 200
        if not errors:
            first = mine is None
            row = B.apply(user, values)
            activity.record("broker_applied", target=f"broker #{row['id']}", detail=row["firm_name"], user=user)
            mailer.admin_broker_application(row, user["email"])
            flash("Thanks. We have your application and will email you soon. It usually takes one working day.", "ok")
            return redirect("/brokers/")
        mine = B.get(user["id"]) if user else None
    elif user and not mine:
        values = {"email": user["email"], "contact_name": user["name"] or ""}
    return render_page("brokers.html", meta, status=status_code, mine=mine, errors=errors, values=values or {},
                       anon=not g.get("user"), columns=B.COLUMNS, max_rows=B.MAX_ROWS)


@bp.get("/brokers/<slug>/")
def broker_page(slug):
    b = B.by_slug(slug)
    if not b:
        abort(404)
    rows = _decorate(B.live_listings(b))
    meta = PageMeta(path=f"/brokers/{b['slug']}/", title=f"Businesses listed by {b['firm_name']}",
                    description=f"Online businesses for sale listed by {b['firm_name']} on VALUERAQ.",
                    breadcrumbs=[("Brokers", "/brokers/"), (b["firm_name"], f"/brokers/{b['slug']}/")],
                    robots="noindex, follow", template="page")
    meta.noindex_reason = "broker profile"
    return render_page("broker_page.html", meta, b=b, listings=rows)


# ---------------------------------------------------------------- bulk upload (approved brokers)
def _broker_or_redirect():
    """(broker, None) for an approved broker, else (None, redirect response)."""
    b = B.approved(g.user)
    if b:
        return b, None
    mine = B.get(g.user["id"])
    if mine and mine["status"] == "pending":
        flash("Your broker application is still being reviewed. Bulk upload opens when it is approved.", "ok")
    elif mine:
        flash("Your broker application was not approved, so bulk upload is not available.", "error")
    else:
        flash("Apply as a broker first. Bulk upload is for approved brokers.", "ok")
    return None, redirect("/brokers/")


def _uploads_today(user_id):
    return db.query("SELECT COUNT(*) n FROM broker_uploads WHERE user_id=? AND created_at>?",
                    (user_id, db.now() - 86400), one=True)["n"]


def check_rows(rows):
    """Run every CSV row through the same checks as the sell form. Returns a list of dicts:
    n (row number in the sheet, header is row 1), data (listing fields), errors (plain messages), ok."""
    out, seen = [], {}
    for i, row in enumerate(rows):
        data, errors = _read_listing_form(form=B.row_form(row))
        bm, bm_err = B.monetization(data.get("category"), row.get("monetization_notes"))
        data["business_model"] = bm
        if bm_err:
            errors["business_model"] = bm_err
        if not errors:
            gaps = _completeness_errors(data)
            if gaps:
                errors["_gaps"] = gaps
        key = ((data.get("category") or ""), (data.get("title") or "").strip().lower())
        if data.get("title") and key in seen and "title" not in errors:
            errors["title"] = f"Same title as row {seen[key]}."
        elif data.get("title"):
            seen.setdefault(key, i + 2)
        msgs = []
        for k, v in errors.items():
            if k == "_gaps":
                msgs.append("Missing: " + "; ".join(v) + ".")
            else:
                msgs.append(f"{LABELS.get(k, k)}: {v}")
        out.append(dict(n=i + 2, data=data, errors=msgs, ok=not msgs))
    return out


@bp.get("/account/listings/bulk/")
@auth.login_required
def bulk():
    b, resp = _broker_or_redirect()
    if resp:
        return resp
    meta = PageMeta(path="/account/listings/bulk/", title="Bulk upload", description="Upload many listings at once.",
                    template="form")
    ups = db.query("SELECT * FROM broker_uploads WHERE user_id=? AND status IN ('preview','confirmed') "
                   "ORDER BY id DESC LIMIT 10", (g.user["id"],))
    return render_page("account/bulk_upload.html", meta, b=b, columns=B.COLUMNS, core=B.CORE_COLUMNS, help=B.COLUMN_HELP,
                       uploads=ups, left=max(0, B.UPLOADS_PER_DAY - _uploads_today(g.user["id"])),
                       max_rows=B.MAX_ROWS)


@bp.get("/account/listings/bulk/template.csv")
@auth.login_required
def bulk_template():
    b, resp = _broker_or_redirect()
    if resp:
        return resp
    return Response(B.template_csv(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=valueraq-bulk-upload-template.csv"})


@bp.post("/account/listings/bulk/")
@auth.login_required
def bulk_upload():
    b, resp = _broker_or_redirect()
    if resp:
        return resp
    if _uploads_today(g.user["id"]) >= B.UPLOADS_PER_DAY:
        flash(f"You can upload {B.UPLOADS_PER_DAY} files a day. Try again tomorrow, or write to us if you need more.", "error")
        return redirect(url_for("brokers.bulk"))
    f = request.files.get("csv")
    if not f or not f.filename:
        flash("Choose a CSV file to upload.", "error")
        return redirect(url_for("brokers.bulk"))
    raw = f.read(B.MAX_BYTES + 1)
    try:
        rows = B.parse_csv(raw)
    except B.CsvError as e:
        flash(str(e), "error")
        return redirect(url_for("brokers.bulk"))
    uid = db.execute("INSERT INTO broker_uploads(user_id, filename, rows_json, total_rows, status, created_at) "
                     "VALUES (?,?,?,?,'preview',?)",
                     (g.user["id"], (f.filename or "")[:120], json.dumps(rows), len(rows), db.now()))
    activity.record("broker_upload_preview", target=f"upload #{uid}", detail=f"{len(rows)} rows")
    return redirect(url_for("brokers.bulk_preview", uid=uid))


def _own_upload(uid):
    u = db.query("SELECT * FROM broker_uploads WHERE id=? AND user_id=?", (uid, g.user["id"]), one=True)
    if not u:
        abort(404)
    return u


@bp.get("/account/listings/bulk/<int:uid>/")
@auth.login_required
def bulk_preview(uid):
    b, resp = _broker_or_redirect()
    if resp:
        return resp
    up = _own_upload(uid)
    meta = PageMeta(path=f"/account/listings/bulk/{uid}/", title="Check your upload",
                    description="Review your rows before they are created.", template="form")
    results = check_rows(json.loads(up["rows_json"]))
    good = sum(1 for r in results if r["ok"])
    return render_page("account/bulk_preview.html", meta, up=up, results=results, good=good, bad=len(results) - good,
                       cats=catalog.CATS_BY_SLUG, held=guard.needs_verification(g.user))


@bp.get("/account/listings/bulk/<int:uid>/errors.csv")
@auth.login_required
def bulk_errors_csv(uid):
    b, resp = _broker_or_redirect()
    if resp:
        return resp
    up = _own_upload(uid)
    rows = json.loads(up["rows_json"])
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["row"] + B.COLUMNS + ["errors"])
    for r, row in zip(check_rows(rows), rows):
        if not r["ok"]:
            w.writerow([r["n"]] + [B.safe_cell(row.get(c, "")) for c in B.COLUMNS] + [B.safe_cell(" | ".join(r["errors"]))])
    return Response(out.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=valueraq-upload-{uid}-rows-to-fix.csv"})


@bp.post("/account/listings/bulk/<int:uid>/confirm/")
@auth.login_required
def bulk_confirm(uid):
    b, resp = _broker_or_redirect()
    if resp:
        return resp
    up = _own_upload(uid)
    if up["status"] != "preview":
        flash("This upload was already handled.", "ok")
        return redirect(url_for("brokers.bulk"))
    if guard.needs_verification(g.user):
        flash("Confirm your email address first (we sent you a link). Your upload is saved.", "error")
        return redirect(url_for("brokers.bulk_preview", uid=uid))
    results = check_rows(json.loads(up["rows_json"]))
    good = [r for r in results if r["ok"]]
    if not good:
        flash("None of the rows can be created yet. Fix the errors and upload the file again.", "error")
        return redirect(url_for("brokers.bulk_preview", uid=uid))
    # claim the upload first, so a double click never creates the listings twice
    conn = db.get_db()
    cur = conn.execute("UPDATE broker_uploads SET status='confirmed', confirmed_at=? WHERE id=? AND status='preview'",
                       (db.now(), uid))
    conn.commit()
    if not cur.rowcount:
        return redirect(url_for("brokers.bulk"))
    t = db.now()
    cols = ["seller_id", "slug"] + ALL_FIELDS + ["status", "upload_id", "created_at", "updated_at"]
    sql = f"INSERT INTO listings({', '.join(cols)}) VALUES ({','.join('?' * len(cols))})"
    for r in good:
        d = r["data"]
        lid = db.execute(sql, (g.user["id"], M.slugify(d["title"]), *[d.get(k) for k in ALL_FIELDS], "pending", uid, t, t))
        M.refresh(lid)
        listing_info.mark(lid)
    if not g.user["is_seller"]:
        db.execute("UPDATE users SET is_seller=1 WHERE id=?", (g.user["id"],))
    db.execute("UPDATE broker_uploads SET created_count=? WHERE id=?", (len(good), uid))
    activity.record("broker_upload_confirmed", target=f"upload #{uid}", detail=f"{len(good)} listings")
    mailer.admin_broker_upload(b, uid, len(good), len(results) - len(good))   # one email for the whole upload
    skipped = len(results) - len(good)
    flash(f"{len(good)} listing{'' if len(good) == 1 else 's'} created and sent for review."
          + (f" {skipped} row{'' if skipped == 1 else 's'} with errors {'was' if skipped == 1 else 'were'} left out." if skipped else ""),
          "ok")
    return redirect(url_for("account.listings"))


@bp.post("/account/listings/bulk/<int:uid>/cancel/")
@auth.login_required
def bulk_cancel(uid):
    b, resp = _broker_or_redirect()
    if resp:
        return resp
    up = _own_upload(uid)
    if up["status"] == "preview":
        db.execute("UPDATE broker_uploads SET status='discarded', rows_json='[]' WHERE id=?", (uid,))
        flash("Upload cancelled. Nothing was created.", "ok")
    return redirect(url_for("brokers.bulk"))


# ---------------------------------------------------------------- admin
@bp.get("/admin/brokers/")
@auth.admin_required
def admin_brokers():
    status = request.args.get("status") or ""
    where, args = ("WHERE b.status=?", (status,)) if status in ("pending", "approved", "rejected") else ("", ())
    rows = db.query("SELECT b.*, u.email account_email, "
                    "(SELECT COUNT(*) FROM listings l WHERE l.seller_id=b.user_id) listing_count, "
                    "(SELECT COUNT(*) FROM listings l WHERE l.seller_id=b.user_id AND l.status='published') live_count, "
                    "(SELECT COUNT(*) FROM broker_uploads x WHERE x.user_id=b.user_id AND x.status='confirmed') upload_count "
                    f"FROM brokers b JOIN users u ON u.id=b.user_id {where} "
                    "ORDER BY CASE b.status WHEN 'pending' THEN 0 ELSE 1 END, b.created_at DESC LIMIT 300", args)
    counts = {r["status"]: r["n"] for r in db.query("SELECT status, COUNT(*) n FROM brokers GROUP BY status")}
    return render_template("admin/brokers.html", rows=rows, status=status, counts=counts, section="brokers")


@bp.post("/admin/brokers/<int:bid>/")
@auth.admin_required
def admin_broker_action(bid):
    action = request.form.get("action")
    note = (request.form.get("note") or "").strip()[:500] or None
    b = db.query("SELECT * FROM brokers WHERE id=?", (bid,), one=True)
    if not b or action not in ("approve", "reject"):
        abort(404)
    row, changed = B.decide(bid, "approved" if action == "approve" else "rejected", note)
    if changed:
        u = db.query("SELECT email FROM users WHERE id=?", (b["user_id"],), one=True)
        activity.record("admin_broker_" + action, target=f"broker #{bid}", detail=b["firm_name"])
        mailer.broker_decision(b["contact_email"] or u["email"], row, note)
        flash(f"{b['firm_name']}: {'approved' if action == 'approve' else 'rejected'}. They have been emailed.", "ok")
    else:
        flash("Nothing changed. It already has that decision.", "ok")
    return redirect(url_for("brokers.admin_brokers"))


@bp.post("/admin/listings/upload/<int:uid>/approve/")
@auth.admin_required
def admin_approve_upload(uid):
    """Approve every pending listing of one upload that passes the existing checks: nothing missing, no critical
    quality flag. The rest stay pending for a closer look."""
    up = db.query("SELECT * FROM broker_uploads WHERE id=?", (uid,), one=True)
    if not up:
        abort(404)
    from .market_account import notify_saved_searches, notify_watchers
    pending = db.query("SELECT * FROM listings WHERE upload_id=? AND status='pending' AND is_test=0 ORDER BY id", (uid,))
    done, left = 0, 0
    for l in pending:
        # Flags that mean "do not publish without a person looking": spam words, a near-copy of another listing,
        # profit above revenue, too many links. Short text and missing-detail flags only affect search indexing.
        critical = any(sev == "critical" and msg.startswith(BLOCKING_FLAGS) for sev, msg in M.decode_flags(l["quality_flags"]))
        if listing_info.missing(l) or critical:
            left += 1
            continue
        before = db.query("SELECT status, published_at FROM listings WHERE id=?", (l["id"],), one=True)
        M.set_status(l["id"], "published", by=f"{g.user['email']} (upload #{uid})")
        notify_watchers(l["id"], old_status=before["status"])
        if not before["published_at"]:
            if M.first_look_hours():
                notify_saved_searches(l["id"], audience="pro")
            else:
                db.execute("UPDATE listings SET public_alert_at=? WHERE id=?", (db.now(), l["id"]))
                notify_saved_searches(l["id"])
        done += 1
    activity.record("admin_approve_upload", target=f"upload #{uid}", detail=f"{done} approved, {left} left")
    if done:
        owner = db.query("SELECT email FROM users WHERE id=?", (up["user_id"],), one=True)
        mailer.broker_upload_live(owner["email"], done, left)    # one email, not one per listing
    flash(f"Approved {done} listing{'' if done == 1 else 's'} from upload #{uid}. "
          + (f"{left} still need{'s' if left == 1 else ''} a closer look (missing details or a quality flag)." if left
             else "None were left."), "ok")
    return redirect(url_for("admin.listings", upload=uid, status="pending"))
