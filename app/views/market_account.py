"""Buyer and seller account features: watchlist, message threads, seller analytics
and verification requests. All private (login required, noindex)."""
import datetime
import secrets

from flask import Blueprint, Response, abort, current_app, flash, g, redirect, render_template, request, url_for
from werkzeug.utils import secure_filename

from .. import guard, activity, analytics, auth, backup, catalog, db, mailer, marketplace as M, ownership
from ..storage import StorageError

bp = Blueprint("market_account", __name__)

VERIFY_TYPES = {
    "revenue_verified": "Revenue",
    "traffic_verified": "Traffic",
    "fully_verified": "Revenue, traffic and ownership (full)",
}
VERIFY_LABELS = {"unverified": "Unverified", "revenue_verified": "Revenue verified",
                 "traffic_verified": "Traffic verified", "fully_verified": "Fully verified"}


def _published_listing(slug_id):
    lid = slug_id.rpartition("-")[2]
    l = db.query("SELECT * FROM listings WHERE id=?", (int(lid) if lid.isdigit() else 0,), one=True)
    if not l or l["status"] not in M.PUBLIC_STATUSES:
        abort(404)
    return l


# ---------------------------------------------------------------- watchlist
def is_saved(user, listing_id):
    return bool(user and db.query("SELECT 1 FROM watchlist WHERE user_id=? AND listing_id=?",
                                  (user["id"], listing_id), one=True))


@bp.post("/marketplace/<cat>/<slug_id>/save/")
@auth.login_required
def save_listing(cat, slug_id):
    l = _published_listing(slug_id)
    if l["seller_id"] == g.user["id"]:
        flash("This is your own listing.", "error")
    elif is_saved(g.user, l["id"]):
        db.execute("DELETE FROM watchlist WHERE user_id=? AND listing_id=?", (g.user["id"], l["id"]))
        flash("Removed from your watchlist.", "ok")
    else:
        if db.query("SELECT COUNT(*) n FROM watchlist WHERE user_id=?", (g.user["id"],), one=True)["n"] >= 200:
            flash("Your watchlist is full (200 listings). Remove some to add more.", "error")
        else:
            db.execute("INSERT INTO watchlist(user_id, listing_id, created_at, last_price) VALUES (?,?,?,?)",
                       (g.user["id"], l["id"], db.now(), l["asking_price"]))
            analytics.server_event("listing_saved", {"listing": l["id"]})
            flash("Saved to your watchlist. We'll email you if the price drops or it sells.", "ok")
    nxt = request.form.get("next") or ""
    return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else M.listing_path(l))


@bp.get("/account/watchlist/")
@auth.login_required
def watchlist():
    rows = db.query("SELECT l.*, w.created_at saved_at, w.last_price FROM watchlist w JOIN listings l ON l.id=w.listing_id "
                    "WHERE w.user_id=? ORDER BY w.created_at DESC", (g.user["id"],))
    out = []
    for r in rows:
        d = dict(r)
        d["path"] = M.listing_path(r)
        d["category_name"] = catalog.CATS_BY_SLUG[r["category"]]["name"].replace(" for Sale", "")
        d["available"] = r["status"] in M.PUBLIC_STATUSES
        out.append(d)
    searches = [dict(s, label=search_label(s), url=search_url(s)) for s in
                db.query("SELECT * FROM saved_searches WHERE user_id=? ORDER BY created_at DESC", (g.user["id"],))]
    return render_template("account/watchlist.html", rows=out, searches=searches)


def notify_watchers(listing_id, old_status=None):
    """Email buyers watching a listing when it sells or its asking price drops.
    Called after a status change or a re-approval; safe to call any time."""
    l = db.query("SELECT * FROM listings WHERE id=?", (listing_id,), one=True)
    if not l:
        return 0
    sent = 0
    watchers = db.query("SELECT w.*, u.email FROM watchlist w JOIN users u ON u.id=w.user_id WHERE w.listing_id=?",
                        (listing_id,))
    for w in watchers:
        if l["status"] == "sold" and old_status != "sold":
            mailer.watch_alert(w["email"], l["title"], "sold", M.listing_path(l))
            sent += 1
        elif l["status"] == "published" and l["asking_price"] and w["last_price"] and l["asking_price"] < w["last_price"]:
            db.execute("INSERT OR IGNORE INTO listing_price_drops(listing_id, old_price, new_price, changed_at) "
                       "VALUES (?,?,?,?)", (listing_id, w["last_price"], l["asking_price"], db.now()))
            mailer.watch_alert(w["email"], l["title"], "price", M.listing_path(l), w["last_price"], l["asking_price"],
                               l["currency"])
            sent += 1
        if l["status"] == "published" and l["asking_price"] != w["last_price"]:
            db.execute("UPDATE watchlist SET last_price=? WHERE user_id=? AND listing_id=?",
                       (l["asking_price"], w["user_id"], listing_id))
    return sent


# ---------------------------------------------------------------- saved searches
SEARCH_LIMIT = 20


def _int(v):
    try:
        return int(float(v)) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def search_label(s):
    """Plain-English description of a saved search, e.g. 'SaaS businesses, up to $500,000, verified only'."""
    from ..filters import money
    cat = catalog.CATS_BY_SLUG.get(s["category"] or "")
    bits = [cat["name"].replace(" for Sale", "") if cat else "All businesses"]
    if s["model"]:
        bits.append(s["model"])
    if s["price_max"]:
        bits.append(f"up to {money(s['price_max'])}")
    if s["profit_min"]:
        bits.append(f"profit from {money(s['profit_min'])} a month")
    if s["age_min"]:
        bits.append(f"at least {s['age_min']:g} years old")
    if s["verified"]:
        bits.append("verified only")
    return ", ".join(bits)


def search_url(s):
    from urllib.parse import urlencode
    cat = catalog.CATS_BY_SLUG.get(s["category"] or "")
    q = {k: v for k, v in (("price_max", s["price_max"]), ("profit_min", s["profit_min"]),
                           ("age_min", f"{s['age_min']:g}" if s["age_min"] else None), ("model", s["model"]),
                           ("verified", "1" if s["verified"] else None)) if v}
    return (cat["path"] if cat else "/marketplace/") + ("?" + urlencode(q) if q else "")


def search_matches(s, l):
    if s["category"] and s["category"] != l["category"]:
        return False
    if s["price_max"] and (l["asking_price"] is None or l["asking_price"] > s["price_max"]):
        return False
    if s["profit_min"] and (l["monthly_profit"] is None or l["monthly_profit"] < s["profit_min"]):
        return False
    if s["age_min"] and (l["age_years"] is None or l["age_years"] < s["age_min"]):
        return False
    if s["model"] and s["model"] != l["business_model"]:
        return False
    if s["verified"] and l["verification"] == "unverified":
        return False
    return True


@bp.post("/account/searches/save/")
@auth.login_required
def save_search():
    f = request.form
    cat = f.get("category") or None
    if cat and cat not in catalog.CATS_BY_SLUG:
        abort(400)
    age = None
    try:
        age = float(f.get("age_min")) if f.get("age_min") else None
    except ValueError:
        pass
    row = dict(category=cat, price_max=_int(f.get("price_max")), profit_min=_int(f.get("profit_min")), age_min=age,
               model=(f.get("model") or "")[:80] or None, verified=1 if f.get("verified") == "1" else 0)
    back = search_url(row)
    n = db.query("SELECT COUNT(*) n FROM saved_searches WHERE user_id=?", (g.user["id"],), one=True)["n"]
    same = db.query("SELECT 1 FROM saved_searches WHERE user_id=? AND IFNULL(category,'')=? AND IFNULL(price_max,0)=? "
                    "AND IFNULL(profit_min,0)=? AND IFNULL(age_min,0)=? AND IFNULL(model,'')=? AND verified=?",
                    (g.user["id"], cat or "", row["price_max"] or 0, row["profit_min"] or 0, age or 0,
                     row["model"] or "", row["verified"]), one=True)
    if same:
        flash("You've already saved this search.", "ok")
    elif n >= SEARCH_LIMIT:
        flash(f"You can keep {SEARCH_LIMIT} saved searches. Delete one in your watchlist to add another.", "error")
    else:
        db.execute("INSERT INTO saved_searches(user_id, category, price_max, profit_min, age_min, model, verified, created_at) "
                   "VALUES (?,?,?,?,?,?,?,?)", (g.user["id"], cat, row["price_max"], row["profit_min"], age, row["model"],
                                                row["verified"], db.now()))
        analytics.server_event("search_saved", {"category": cat})
        flash("Search saved. We'll email you when a new listing matches. Manage it in your watchlist.", "ok")
    return redirect(back)


@bp.post("/account/searches/<int:sid>/delete/")
@auth.login_required
def delete_search(sid):
    db.execute("DELETE FROM saved_searches WHERE id=? AND user_id=?", (sid, g.user["id"]))
    flash("Saved search deleted.", "ok")
    return redirect(url_for("market_account.watchlist"))


def notify_saved_searches(listing_id, audience="all"):
    """Email each buyer whose saved search matches a newly published listing (one email per buyer).

    audience: "pro" at publish time while Pro first look is on, "free" when the listing opens to everyone,
    "all" when first look is off."""
    from ..filters import money
    l = db.query("SELECT * FROM listings WHERE id=?", (listing_id,), one=True)
    if not l or l["status"] != "published" or l["is_test"]:
        return 0
    sent, seen = 0, set()
    for s in db.query("SELECT s.*, u.email, u.plan, u.subscription_status, u.trial_ends_at, u.role "
                      "FROM saved_searches s JOIN users u ON u.id=s.user_id ORDER BY s.id"):
        if s["user_id"] in seen or s["user_id"] == l["seller_id"] or not search_matches(s, l):
            continue
        if audience != "all" and auth.is_premium(s) != (audience == "pro"):
            continue
        seen.add(s["user_id"])
        price = f"Asking {money(l['asking_price'], l['currency'])}" if l["asking_price"] else "Price on request"
        if l["monthly_profit"]:
            price += f" · profit {money(l['monthly_profit'], l['currency'])} a month"
        mailer.search_alert(s["email"], search_label(s), l["title"], M.listing_path(l), price)
        sent += 1
    return sent


def release_first_look():
    """Send the saved-search alerts for buyers without Pro once a listing's first look has ended.
    Safe to call often and from several workers: each listing is claimed with one UPDATE."""
    if not M.first_look_hours():
        return 0
    n = 0
    for l in db.query("SELECT id FROM listings WHERE status='published' AND is_test=0 AND public_alert_at IS NULL "
                      "AND published_at IS NOT NULL AND published_at<=?", (int(M.first_look_cutoff()),)):
        cur = db.get_db().execute("UPDATE listings SET public_alert_at=? WHERE id=? AND public_alert_at IS NULL",
                                  (db.now(), l["id"]))
        db.get_db().commit()
        if cur.rowcount == 1:
            notify_saved_searches(l["id"], audience="free")
            n += 1
    return n


# ---------------------------------------------------------------- messages
def unread_count(user):
    if not user:
        return 0
    a = db.query("SELECT COUNT(*) n FROM inquiries i JOIN listings l ON l.id=i.listing_id WHERE l.seller_id=? "
                 "AND i.status='new'", (user["id"],), one=True)["n"]
    b = db.query("SELECT COUNT(*) n FROM messages m JOIN inquiries i ON i.id=m.inquiry_id JOIN listings l ON "
                 "l.id=i.listing_id WHERE m.read_at IS NULL AND m.sender_id!=? AND (i.buyer_id=? OR l.seller_id=?)",
                 (user["id"], user["id"], user["id"]), one=True)["n"]
    return a + b


def _thread(iid):
    t = db.query("SELECT i.*, l.title, l.slug, l.category, l.id lid, l.seller_id, l.status listing_status, "
                 "b.email buyer_email, b.name buyer_name, s.email seller_email FROM inquiries i "
                 "JOIN listings l ON l.id=i.listing_id JOIN users b ON b.id=i.buyer_id JOIN users s ON s.id=l.seller_id "
                 "WHERE i.id=?", (iid,), one=True)
    if not t or g.user["id"] not in (t["buyer_id"], t["seller_id"]):
        abort(404)
    return t


@bp.get("/account/inquiries/")
@auth.login_required
def inquiries():
    uid = g.user["id"]
    rows = db.query(
        "SELECT i.id, i.message, i.created_at, i.status, i.buyer_id, l.title, l.seller_id, b.email buyer_email, "
        "b.name buyer_name, "
        "(SELECT COUNT(*) FROM messages m WHERE m.inquiry_id=i.id) replies, "
        "(SELECT MAX(m.created_at) FROM messages m WHERE m.inquiry_id=i.id) last_reply_at, "
        "(SELECT m.body FROM messages m WHERE m.inquiry_id=i.id ORDER BY m.created_at DESC, m.id DESC LIMIT 1) last_body, "
        "(SELECT COUNT(*) FROM messages m WHERE m.inquiry_id=i.id AND m.read_at IS NULL AND m.sender_id!=?) unread "
        "FROM inquiries i JOIN listings l ON l.id=i.listing_id JOIN users b ON b.id=i.buyer_id "
        "WHERE i.buyer_id=? OR l.seller_id=? ORDER BY COALESCE("
        "(SELECT MAX(m.created_at) FROM messages m WHERE m.inquiry_id=i.id), i.created_at) DESC LIMIT 300",
        (uid, uid, uid))
    threads = []
    for r in rows:
        d = dict(r)
        d["i_am_seller"] = r["seller_id"] == uid
        d["other"] = (r["buyer_name"] or r["buyer_email"]) if d["i_am_seller"] else "Seller"
        d["unread"] = r["unread"] + (1 if d["i_am_seller"] and r["status"] == "new" else 0)
        d["last_at"] = r["last_reply_at"] or r["created_at"]
        d["snippet"] = (r["last_body"] or r["message"])[:140]
        threads.append(d)
    held = db.query("SELECT h.id, h.created_at, l.title FROM held_inquiries h JOIN listings l ON l.id=h.listing_id "
                    "WHERE h.buyer_id=? AND h.released_at IS NULL ORDER BY h.created_at DESC", (uid,))
    return render_template("account/inquiries.html", threads=threads, held=held)


# File types allowed in a thread, with the bytes each must start with (None = plain text, checked separately).
ATTACH_TYPES = {"pdf": b"%PDF", "png": b"\x89PNG", "jpg": b"\xff\xd8\xff", "jpeg": b"\xff\xd8\xff",
                "xlsx": b"PK\x03\x04", "docx": b"PK\x03\x04", "csv": None, "txt": None}


def _file_store():
    """Private file storage for attachments (the same bucket as backups), or None when it isn't set up."""
    store = current_app.extensions.get("file_store")
    if store is None and backup.configured():
        store = backup.client()
    return store


def attachments_enabled():
    return _file_store() is not None


def _read_upload(fs):
    """Validate one uploaded file. Returns (name, data, error)."""
    name = secure_filename(fs.filename or "")[:80]
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in ATTACH_TYPES:
        return None, None, "That file type isn't allowed. Use PDF, PNG, JPG, CSV, TXT, XLSX or DOCX."
    limit = current_app.config["ATTACH_MAX_BYTES"]
    data = fs.stream.read(limit + 1)
    if len(data) > limit:
        return None, None, f"That file is too big. The limit is {limit // (1024 * 1024)} MB."
    if not data:
        return None, None, "That file is empty."
    magic = ATTACH_TYPES[ext]
    if magic is not None:
        ok = data.startswith(magic)
    else:
        try:
            ok = b"\x00" not in data and bool(data.decode("utf-8"))
        except UnicodeDecodeError:
            ok = False
    if not ok:
        return None, None, "That file doesn't look like the type its name says. Save it again and retry."
    return name, data, None


@bp.get("/account/inquiries/<int:iid>/files/<int:fid>/")
@auth.login_required
def thread_file(iid, fid):
    _thread(iid)  # 404 unless the signed-in user is the buyer or the seller
    f = db.query("SELECT * FROM message_files WHERE id=? AND inquiry_id=?", (fid, iid), one=True)
    store = _file_store()
    if not f or store is None:
        abort(404)
    try:
        data = store.get(f["object_key"])
    except (StorageError, KeyError):
        flash("That file couldn't be fetched just now. Try again in a minute.", "error")
        return redirect(url_for("market_account.thread", iid=iid))
    # Always a download, never shown inside the site, so a file can't run as a page.
    return Response(data, mimetype="application/octet-stream", headers={
        "Content-Disposition": f'attachment; filename="{f["name"]}"', "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store"})


@bp.route("/account/inquiries/<int:iid>/", methods=["GET", "POST"])
@auth.login_required
def thread(iid):
    t = _thread(iid)
    uid = g.user["id"]
    i_am_seller = t["seller_id"] == uid
    if request.method == "POST":
        if auth.rate_limited(f"message:{uid}", 30, 3600):
            abort(429)
        body = (request.form.get("message") or "").strip()
        stop = None
        if guard.needs_verification(g.user):
            stop = "Confirm your email address first (we sent you a link), then send your message."
        elif guard.too_many_links(body):
            stop = "Please keep links to two or fewer per message."
        if stop:
            flash(stop, "error")
            return redirect(url_for("market_account.thread", iid=iid))
        fs = request.files.get("file")
        name = data = err = None
        store = _file_store()
        if fs and fs.filename and store is not None:
            name, data, err = _read_upload(fs)
            if not err and db.query("SELECT COUNT(*) n FROM message_files WHERE inquiry_id=?", (iid,), one=True)["n"] \
                    >= current_app.config["ATTACH_PER_THREAD"]:
                err = "This conversation has reached its limit of files."
            if not err:
                key = f"attachments/{iid}/{secrets.token_hex(8)}-{name}"
                try:
                    store.put(key, data)
                except StorageError:
                    err = "The file couldn't be stored just now. Your message was not sent; please try again."
        if err:
            flash(err, "error")
        elif len(body) < 2 and not data:
            flash("Write a message first.", "error")
        else:
            mid = db.execute("INSERT INTO messages(inquiry_id, sender_id, body, created_at) VALUES (?,?,?,?)",
                             (iid, uid, body[:4000], db.now()))
            if data:
                db.execute("INSERT INTO message_files(inquiry_id, message_id, uploader_id, name, bytes, object_key, "
                           "created_at) VALUES (?,?,?,?,?,?,?)", (iid, mid, uid, name, len(data), key, db.now()))
                activity.record("file_attached", target=f"conversation #{iid}", detail=f"{name} ({len(data)} bytes)")
            to = t["buyer_email"] if i_am_seller else t["seller_email"]
            note = (body[:4000] + ("\n\n" if body else "") + (f"[File attached: {name}]" if data else "")).strip()
            mailer.message_notification(to, t["title"], "the seller" if i_am_seller else "the buyer", note, iid)
            analytics.server_event("message_sent", {"listing": t["lid"]})
            flash("Message sent.", "ok")
        return redirect(url_for("market_account.thread", iid=iid))
    # Opening the thread marks what the other person wrote as read.
    db.execute("UPDATE messages SET read_at=? WHERE inquiry_id=? AND sender_id!=? AND read_at IS NULL",
               (db.now(), iid, uid))
    if i_am_seller and t["status"] == "new":
        db.execute("UPDATE inquiries SET status='read' WHERE id=?", (iid,))
    msgs = [dict(sender_id=t["buyer_id"], body=t["message"], created_at=t["created_at"])]
    msgs += [dict(m) for m in db.query("SELECT * FROM messages WHERE inquiry_id=? ORDER BY created_at, id", (iid,))]
    files = {}
    for f in db.query("SELECT * FROM message_files WHERE inquiry_id=? ORDER BY id", (iid,)):
        files.setdefault(f["message_id"], []).append(f)
    for m in msgs:
        m["files"] = files.get(m.get("id"), [])
        m["mine"] = m["sender_id"] == uid
        m["who"] = "You" if m["mine"] else ("Buyer" if m["sender_id"] == t["buyer_id"] else "Seller")
    other = (t["buyer_name"] or t["buyer_email"]) if i_am_seller else "the seller"
    return render_template("account/thread.html", t=t, msgs=msgs, details=inquiry_details(t), i_am_seller=i_am_seller, other=other,
                           can_attach=attachments_enabled(), max_mb=current_app.config["ATTACH_MAX_BYTES"] // (1024 * 1024),
                           listing_path=f"/marketplace/{t['category']}/{t['slug']}-{t['lid']}/")


# ---------------------------------------------------------------- seller analytics
def record_view(listing_id):
    day = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    db.execute("INSERT INTO listing_views(listing_id, day, views) VALUES (?,?,1) "
               "ON CONFLICT(listing_id, day) DO UPDATE SET views=views+1", (listing_id, day))


@bp.get("/account/analytics/")
@auth.login_required
def seller_analytics():
    uid = g.user["id"]
    today = datetime.datetime.now(datetime.timezone.utc).date()
    since30 = (today - datetime.timedelta(days=29)).isoformat()
    listings = db.query("SELECT * FROM listings WHERE seller_id=? AND status!='removed' ORDER BY updated_at DESC", (uid,))
    rows, totals = [], dict(views=0, views30=0, inquiries=0, saves=0)
    for l in listings:
        v30 = db.query("SELECT COALESCE(SUM(views),0) n FROM listing_views WHERE listing_id=? AND day>=?",
                       (l["id"], since30), one=True)["n"]
        inq = db.query("SELECT COUNT(*) n FROM inquiries WHERE listing_id=?", (l["id"],), one=True)["n"]
        saves = db.query("SELECT COUNT(*) n FROM watchlist WHERE listing_id=?", (l["id"],), one=True)["n"]
        d = dict(l)
        d.update(path=M.listing_path(l), views30=v30, inquiries=inq, saves=saves,
                 rate=(inq / l["view_count"] * 100) if l["view_count"] else None)
        rows.append(d)
        totals["views"] += l["view_count"]
        totals["views30"] += v30
        totals["inquiries"] += inq
        totals["saves"] += saves
    # Views per week for the last 8 weeks (Monday-based), across all the seller's listings.
    weeks = []
    monday = today - datetime.timedelta(days=today.weekday())
    for k in range(7, -1, -1):
        start = monday - datetime.timedelta(weeks=k)
        end = start + datetime.timedelta(days=6)
        n = db.query("SELECT COALESCE(SUM(v.views),0) n FROM listing_views v JOIN listings l ON l.id=v.listing_id "
                     "WHERE l.seller_id=? AND v.day>=? AND v.day<=?", (uid, start.isoformat(), end.isoformat()),
                     one=True)["n"]
        weeks.append(dict(start=start, views=n, current=(k == 0)))
    return render_template("account/analytics.html", rows=rows, totals=totals, weeks=weeks,
                           peak=max([w["views"] for w in weeks] + [1]))


# ---------------------------------------------------------------- verification requests
@bp.post("/account/listings/<int:lid>/verification/")
@auth.login_required
def request_verification(lid):
    from flask import current_app
    l = db.query("SELECT * FROM listings WHERE id=? AND seller_id=? AND status='published'", (lid, g.user["id"]), one=True)
    if not l or not current_app.config["VERIFICATION_REQUESTS_ENABLED"]:
        abort(404)
    kind = request.form.get("type")
    note = (request.form.get("note") or "").strip()
    if kind not in VERIFY_TYPES:
        flash("Choose what you'd like verified.", "error")
    elif len(note) < 20:
        flash("Tell us in a sentence or two what evidence you can share (for example read-only access or statements).", "error")
    elif l["verification_requested_at"]:
        flash("A verification request for this listing is already waiting for review.", "error")
    else:
        db.execute("UPDATE listings SET verification_requested_at=?, verification_request_type=?, "
                   "verification_request_note=? WHERE id=?", (db.now(), kind, note[:1500], lid))
        mailer.admin_verification_request(l["title"], VERIFY_TYPES[kind], g.user["email"], note[:1500])
        from .. import activity
        activity.record("verification_requested", target=f"listing #{lid}", detail=kind)
        analytics.server_event("verification_requested", {"listing": lid})
        flash("Verification requested. A reviewer will email you to arrange the evidence check.", "ok")
    return redirect(url_for("account.listings"))


# ---------------------------------------------------------------- automatic ownership check
@bp.post("/account/listings/<int:lid>/ownership/")
@auth.login_required
def check_ownership(lid):
    l = db.query("SELECT * FROM listings WHERE id=? AND seller_id=?", (lid, g.user["id"]), one=True)
    if not l or l["status"] in ("removed", "suspended"):
        abort(404)
    if auth.rate_limited(f"ownership:{g.user['id']}", 12, 3600):
        abort(429)
    host = ownership.host_of(l["website_url"])
    if not host:
        flash("Add the website address to the listing first (Edit, then Website URL).", "error")
        return redirect(url_for("account.listings"))
    method = ownership.check(l)
    if method:
        db.execute("UPDATE listings SET ownership_verified_at=?, ownership_method=?, ownership_host=? WHERE id=?",
                   (db.now(), method, host, lid))
        activity.record("ownership_verified", target=f"listing #{lid}", detail=f"{host} via {method}")
        analytics.server_event("ownership_verified", {"listing": lid})
        flash(f"Ownership of {host} confirmed. The badge now shows on your listing.", "ok")
    else:
        activity.record("ownership_check_failed", target=f"listing #{lid}", detail=host)
        flash(f"We couldn't find the code on {host} yet. Check it was saved exactly as shown. "
              "A DNS record can take up to an hour to appear; a file or meta tag works straight away.", "error")
    return redirect(url_for("account.listings") + f"#listing-{lid}")


# ---------------------------------------------------------------- Phase 1 sellers: featured interest
@bp.post("/account/listings/<int:lid>/feature-interest/")
@auth.login_required
def feature_interest(lid):
    l = db.query("SELECT * FROM listings WHERE id=? AND seller_id=? AND status='published'", (lid, g.user["id"]), one=True)
    if not l:
        abort(404)
    conn = db.get_db()
    cur = conn.execute("INSERT OR IGNORE INTO feature_interest(listing_id, user_id, created_at) VALUES (?,?,?)",
                       (lid, g.user["id"], db.now()))
    conn.commit()
    if cur.rowcount == 1:                      # the admins hear about each listing once
        mailer.admin_feature_interest(l["title"], g.user["email"], l["view_count"], lid)
        activity.record("feature_interest", target=f"listing #{lid}")
        analytics.server_event("feature_interest", {"listing": lid})
    sl = M.featured_slots(l["category"])
    if sl["full"]:
        flash(f"All {sl['total']} Featured slots in {sl['category']} are taken. You're on the waiting list, "
              "and we'll email you when one opens.", "ok")
    else:
        flash("Thanks, we'll email you when featuring opens.", "ok")
    return redirect(url_for("account.listings") + f"#listing-{lid}")


# ---------------------------------------------------------------- Phase 1 sellers: links in the weekly email (no login)
def _digest_page(title, message, **ctx):
    return render_template("account/digest_action.html", page_title=title, message=message, **ctx)


@bp.get("/account/still-for-sale/<token>/")
def still_for_sale(token):
    from .. import seller_digest
    l = seller_digest.check_listing_token("still", token)
    if not l:
        return _digest_page("Link not valid", "This link is broken or has expired. Log in to manage your listing."), 404
    if l["status"] != "published":
        return _digest_page("Nothing to do", "This listing is not live, so there is nothing to confirm.",
                            manage=True)
    db.execute("UPDATE listings SET updated_at=? WHERE id=?", (db.now(), l["id"]))
    activity.record("listing_still_for_sale", target=f"listing #{l['id']}")
    return _digest_page("Thanks, noted", f"We've marked \"{l['title']}\" as still for sale.", manage=True)


@bp.route("/account/mark-sold/<token>/", methods=["GET", "POST"])
def mark_sold_link(token):
    from .. import seller_digest
    l = seller_digest.check_listing_token("sold", token)
    if not l:
        return _digest_page("Link not valid", "This link is broken or has expired. Log in to manage your listing."), 404
    if l["status"] != "published":
        return _digest_page("Nothing to do", "This listing is not live, so it can't be marked as sold here.", manage=True)
    if request.method == "POST":
        M.set_status(l["id"], "sold", by=f"user:{l['seller_id']}")   # the same flow as the Mark sold button
        notify_watchers(l["id"], old_status=l["status"])
        activity.record("listing_sold", target=f"listing #{l['id']}", detail="from weekly email")
        return _digest_page("Marked as sold", f"\"{l['title']}\" is now marked as sold. Congratulations. "
                            "The page stays visible with a sold notice and leaves search results.", manage=True)
    return _digest_page("Mark this listing as sold?", f"\"{l['title']}\" will show a sold notice and leave search results.",
                        confirm_sold=True, token=token)


@bp.route("/account/unsubscribe/<token>/", methods=["GET", "POST"])
def digest_unsubscribe(token):
    from .. import seller_digest
    u = seller_digest.check_unsub_token(token)
    if not u:
        return _digest_page("Link not valid", "This link is broken. You can manage your listings after you log in."), 404
    if request.method == "POST" and request.form.get("resume") == "1":
        db.execute("UPDATE users SET digest_optout=0 WHERE id=?", (u["id"],))
        return _digest_page("Weekly emails are back on", "You'll get your weekly listing report again on Mondays.")
    db.execute("UPDATE users SET digest_optout=1 WHERE id=?", (u["id"],))
    return _digest_page("You're unsubscribed", "We won't send the weekly listing report any more. "
                        "You'll still get emails about messages from buyers.", resume=True, token=token)


# ================================================================ Phase 1: buyers
# Buyer demand, email capture, held messages, seller reminders and the weekly buyer email.
BUDGETS = ("Under $10k", "$10k–$50k", "$50k–$250k", "$250k+")
DEMAND_MIN = 3          # never show a buyer count below this
HELD_LIMIT = 5          # held messages one buyer can have waiting
WEEKLY_SEND_HOUR = 9    # Monday, Pakistan time
WEEKLY_MAX_LISTINGS = 5
WEEKLY_BATCH = 40       # users handled per run, so one page view never does too much


def inquiry_details(t):
    """Optional buyer details stored with an inquiry, as (label, value) pairs for display."""
    out = []
    if t["budget"]:
        out.append(("Budget range", t["budget"]))
    if t["bought_before"] in ("yes", "no"):
        out.append(("Has bought an online business before", "Yes" if t["bought_before"] == "yes" else "No"))
    return out


# ---------------------------------------------------------------- buyer demand (real counts of saved searches)
def search_covers_category(s, cat):
    """Does a saved search ask for this category? A search with no category matches all of them.
    (Same rule as search_matches, applied to a whole category instead of one listing.)"""
    return not s["category"] or (cat is None) or s["category"] == cat


def buyer_demand(cat=None):
    """How many different people have a saved search that covers this category (cat=None: any saved search)."""
    users = set()
    for s in db.query("SELECT user_id, category FROM saved_searches"):
        if search_covers_category(s, cat):
            users.add(s["user_id"])
    return len(users)


def demand_text(cat=None):
    """The 'N buyers have asked...' line, or None while the real count is below DEMAND_MIN."""
    n = buyer_demand(cat)
    if n < DEMAND_MIN:
        return None
    what = catalog.CATS_BY_SLUG[cat]["singular"] if cat else "business"
    return f"{n} buyers have asked to be emailed when a {what} is listed"


# ---------------------------------------------------------------- saving a search without the category page
def add_saved_search(user_id, cat):
    """Save an 'all businesses' (cat None) or one-category search. Returns 'saved', 'exists' or 'full'."""
    if db.query("SELECT 1 FROM saved_searches WHERE user_id=? AND IFNULL(category,'')=? AND price_max IS NULL "
                "AND profit_min IS NULL AND age_min IS NULL AND model IS NULL AND verified=0",
                (user_id, cat or ""), one=True):
        return "exists"
    if db.query("SELECT COUNT(*) n FROM saved_searches WHERE user_id=?", (user_id,), one=True)["n"] >= SEARCH_LIMIT:
        return "full"
    db.execute("INSERT INTO saved_searches(user_id, category, verified, created_at) VALUES (?,?,0,?)",
               (user_id, cat, db.now()))
    return "saved"


@bp.post("/marketplace/alerts/")
def email_me_listings():
    """Public one-field form: 'Email me new listings'. Signed-in people save the search straight away;
    others get an account (unverified, random password) and the normal confirmation email."""
    nxt = request.form.get("next") or ""
    back = nxt if nxt.startswith("/") and not nxt.startswith("//") else "/businesses-for-sale/"
    if auth.honeypot_tripped() or auth.rate_limited("alert-signup", 8, 3600):
        abort(429)
    cat = request.form.get("category") or None
    if cat and cat not in catalog.CATS_BY_SLUG:
        abort(400)
    if g.get("user"):
        res = add_saved_search(g.user["id"], cat)
        label = search_label(dict(category=cat, model=None, price_max=None, profit_min=None, age_min=None, verified=0))
        if res == "full":
            flash(f"You can keep {SEARCH_LIMIT} saved searches. Delete one in your watchlist to add another.", "error")
        else:
            if res == "saved":
                analytics.server_event("search_saved", {"category": cat})
            flash(f"Done. We'll email you when a new listing matches: {label}.", "ok")
        return redirect(back)
    email = (request.form.get("email") or "").strip().lower()[:200]
    if "@" not in email or "." not in email.split("@")[-1] or " " in email:
        flash("Enter a valid email address.", "error")
    elif guard.disposable(email):
        flash("Please use your regular email address. Temporary inboxes can't be used.", "error")
    elif not guard.turnstile_ok():
        flash("Please complete the quick check that you're not a robot, then try again.", "error")
    elif auth.rate_limited("alert-email", 3, 3600, key=email):
        abort(429)
    else:
        u = db.query("SELECT * FROM users WHERE email=?", (email,), one=True)
        created = False
        if not u:
            uid = auth.create_user(email, secrets.token_urlsafe(24))
            u = db.query("SELECT * FROM users WHERE id=?", (uid,), one=True)
            created = True
            analytics.server_event("signup")
            activity.record("signup", user=u, detail="email me new listings")
            guard.check_signup_spike()
        add_saved_search(u["id"], cat)
        analytics.server_event("search_saved", {"category": cat})
        if created:
            mailer.welcome(u, guard.verify_url(u) if guard.needs_verification(u) else None)
        # The same answer for new and existing emails, so the form can't be used to find who has an account.
        flash("You're on the list. We'll email you when a new listing matches. "
              "If you're new here, check your inbox to confirm your email address (look in spam too). "
              "To log in later, use \"Forgot password\" to choose a password.", "ok")
    return redirect(back)


# ---------------------------------------------------------------- held messages
def send_inquiry_to_seller(i):
    """Email the seller (with the buyer's optional details) and the buyer's 'message sent' confirmation."""
    l = db.query("SELECT * FROM listings WHERE id=?", (i["listing_id"],), one=True)
    buyer = db.query("SELECT * FROM users WHERE id=?", (i["buyer_id"],), one=True)
    seller = db.query("SELECT email FROM users WHERE id=?", (l["seller_id"],), one=True) if l else None
    if not (l and buyer):
        return
    similar = db.query("SELECT * FROM listings WHERE category=? AND status='published' AND is_test=0 AND id!=?"
                       + M.public_filter("published_at", viewer_has_pro=auth.is_premium(buyer))
                       + " ORDER BY published_at DESC LIMIT 3", (l["category"], l["id"]))
    cat = catalog.CATS_BY_SLUG.get(l["category"])
    save_url = current_app.config["SITE_URL"] + (cat["path"] if cat else "/businesses-for-sale/") + "#save-search"
    mailer.buyer_message_sent(buyer["email"], l["title"], similar, save_url)
    if seller:
        mailer.inquiry_to_seller(seller["email"], l["title"], buyer["email"], i["message"], i["budget"],
                                 i["bought_before"])


def release_held_inquiries(user_id=None):
    """Send on every held message whose buyer has now confirmed their email, as a real inquiry. Each one is
    claimed with a single UPDATE, so two workers can't send it twice. Returns how many were released."""
    args, where = [], ""
    if user_id is not None:
        where, args = " AND h.buyer_id=?", [user_id]
    flag = 1 if current_app.config.get("REQUIRE_EMAIL_VERIFICATION", True) else 0
    n = 0
    for h in db.query("SELECT h.* FROM held_inquiries h JOIN users u ON u.id=h.buyer_id JOIN listings l ON l.id=h.listing_id "
                      "WHERE h.released_at IS NULL AND l.status='published' AND (u.email_verified_at IS NOT NULL OR ?=0)"
                      + where, [flag] + args):
        conn = db.get_db()
        cur = conn.execute("UPDATE held_inquiries SET released_at=? WHERE id=? AND released_at IS NULL", (db.now(), h["id"]))
        conn.commit()
        if cur.rowcount != 1:
            continue
        iid = db.execute("INSERT INTO inquiries(listing_id, buyer_id, message, budget, bought_before, created_at) "
                         "VALUES (?,?,?,?,?,?)", (h["listing_id"], h["buyer_id"], h["message"], h["budget"],
                                                  h["bought_before"], db.now()))
        analytics.server_event("listing_inquiry", {"listing": h["listing_id"]})
        send_inquiry_to_seller(db.query("SELECT * FROM inquiries WHERE id=?", (iid,), one=True))
        n += 1
    return n


# ---------------------------------------------------------------- seller reminders (24 and 72 hours)
REMINDERS = ((24, "remind24_at", 72), (72, "remind72_at", 7 * 24))   # hours, column, stop-after hours


def send_inquiry_reminders(now_ts=None):
    """Email the seller when a buyer message has had no reply for 24 hours, and again at 72 hours.
    Each reminder is claimed with one UPDATE. Only messages inside the window are considered, so old
    messages from before this feature are never chased."""
    now_ts = now_ts or db.now()
    sent = 0
    for hours, col, stop in REMINDERS:
        rows = db.query(
            f"SELECT i.id FROM inquiries i JOIN listings l ON l.id=i.listing_id WHERE i.{col} IS NULL "
            "AND l.status='published' AND i.created_at<=? AND i.created_at>? "
            "AND NOT EXISTS (SELECT 1 FROM messages m WHERE m.inquiry_id=i.id AND m.sender_id=l.seller_id)",
            (now_ts - hours * 3600, now_ts - stop * 3600))
        for r in rows:
            conn = db.get_db()
            cur = conn.execute(f"UPDATE inquiries SET {col}=? WHERE id=? AND {col} IS NULL", (now_ts, r["id"]))
            conn.commit()
            if cur.rowcount != 1:
                continue
            row = db.query("SELECT i.id, l.title, s.email FROM inquiries i JOIN listings l ON l.id=i.listing_id "
                           "JOIN users s ON s.id=l.seller_id WHERE i.id=?", (r["id"],), one=True)
            if row:
                mailer.inquiry_reminder(row["email"], row["title"], hours, row["id"])
                sent += 1
    return sent


# ---------------------------------------------------------------- weekly buyer email
def _sig(uid):
    import hashlib
    import hmac
    key = str(current_app.config["SECRET_KEY"]).encode()
    return hmac.new(key, f"weekly-unsub|{uid}".encode(), hashlib.sha256).hexdigest()[:32]


def unsub_token(uid):
    return f"{uid}-{_sig(uid)}"   # lowercase hex and digits only, so the lowercase-URL redirect can't break it


def unsub_user(token):
    import hmac
    try:
        uid, sig = token.split("-")
        uid = int(uid)
    except ValueError:
        return None
    if not hmac.compare_digest(sig, _sig(uid)):
        return None
    return db.query("SELECT * FROM users WHERE id=?", (uid,), one=True)


def unsub_url(uid):
    return f"{current_app.config['SITE_URL']}/unsubscribe/weekly/{unsub_token(uid)}/"


@bp.route("/unsubscribe/weekly/<token>/", methods=["GET", "POST"])
def weekly_unsubscribe(token):
    """Works without logging in. GET switches the weekly email off at once; a POST (the mail app's one-click
    button) does the same. A small form on the page switches it back on."""
    g.robots_header = "noindex, nofollow"
    u = unsub_user(token)
    if not u:
        return render_template("account/weekly_unsub.html", state="bad"), 404
    if request.method == "POST" and request.form.get("resume") == "1":
        db.execute("UPDATE users SET weekly_opt_out=0 WHERE id=?", (u["id"],))
        return render_template("account/weekly_unsub.html", state="on", token=token)
    db.execute("UPDATE users SET weekly_opt_out=1 WHERE id=?", (u["id"],))
    return render_template("account/weekly_unsub.html", state="off", token=token)


def weekly_week(now_ts=None):
    """The Monday (YYYY-MM-DD, Pakistan time) of this week's send, or None outside Monday from 09:00."""
    import datetime
    from .. import seoauto
    if now_ts is None:
        local = seoauto.local_now()
    else:
        local = (datetime.datetime.fromtimestamp(now_ts, datetime.timezone.utc)
                 + datetime.timedelta(hours=seoauto.config()["tz_hours"]))
    if local.weekday() != 0 or local.hour < WEEKLY_SEND_HOUR:
        return None
    return local.date().isoformat()


def weekly_content(u, now_ts):
    """What happened in the last 7 days that this user cares about. Empty lists mean: send nothing."""
    since = now_ts - 7 * 86400
    pro = auth.is_premium(u)   # buyers without Pro don't see listings still in first look
    searches = db.query("SELECT * FROM saved_searches WHERE user_id=?", (u["id"],))
    new = []
    if searches:
        rows = db.query("SELECT * FROM listings WHERE status='published' AND is_test=0 AND published_at>? AND seller_id!=?"
                        + M.public_filter("published_at", viewer_has_pro=pro) + " ORDER BY published_at DESC",
                        (since, u["id"]))
        new = [l for l in rows if any(search_matches(s, l) for s in searches)]
    drops = db.query("SELECT d.old_price, d.new_price, l.title, l.slug, l.id, l.category, l.currency FROM listing_price_drops d "
                     "JOIN watchlist w ON w.listing_id=d.listing_id JOIN listings l ON l.id=d.listing_id "
                     "WHERE w.user_id=? AND d.changed_at>? AND l.status='published' AND l.asking_price=d.new_price "
                     "ORDER BY d.changed_at DESC", (u["id"], since))
    sold = []
    for l in db.query("SELECT l.* FROM watchlist w JOIN listings l ON l.id=w.listing_id WHERE w.user_id=? AND l.status='sold'",
                      (u["id"],)):
        hit = db.query("SELECT 1 FROM seo_change_log WHERE path=? AND field='listing_status' AND new_value='sold' "
                       "AND changed_at>?", (M.listing_path(l), since), one=True)
        if hit:
            sold.append(l)
    return new, list(drops), sold


def send_weekly_digests(now_ts=None, limit=WEEKLY_BATCH):
    """Monday email to buyers with a saved search or watchlist item, only when there is something real to
    report. Each user-week is claimed with an insert first, so several workers never send twice."""
    now_ts = now_ts or db.now()
    week = weekly_week(now_ts)
    if not week:
        return 0
    need_verified = bool(current_app.config.get("REQUIRE_EMAIL_VERIFICATION", True))
    users = db.query(
        "SELECT * FROM users u WHERE u.weekly_opt_out=0 AND (?=0 OR u.email_verified_at IS NOT NULL) "
        "AND (EXISTS (SELECT 1 FROM saved_searches s WHERE s.user_id=u.id) "
        "OR EXISTS (SELECT 1 FROM watchlist w WHERE w.user_id=u.id)) "
        "AND NOT EXISTS (SELECT 1 FROM weekly_digest d WHERE d.user_id=u.id AND d.week=?) ORDER BY u.id LIMIT ?",
        (1 if need_verified else 0, week, limit))
    sent = 0
    for u in users:
        conn = db.get_db()
        cur = conn.execute("INSERT OR IGNORE INTO weekly_digest(user_id, week, claimed_at, sent) VALUES (?,?,?,0)",
                           (u["id"], week, now_ts))
        conn.commit()
        if cur.rowcount != 1:
            continue
        new, drops, sold = weekly_content(u, now_ts)
        if not (new or drops or sold):
            continue
        mailer.weekly_buyer_digest(u, new[:WEEKLY_MAX_LISTINGS], len(new), drops[:WEEKLY_MAX_LISTINGS],
                                   sold[:WEEKLY_MAX_LISTINGS], unsub_url(u["id"]))
        conn.execute("UPDATE weekly_digest SET sent=1 WHERE user_id=? AND week=?", (u["id"], week))
        conn.commit()
        sent += 1
    return sent


def run_buyer_jobs():
    """Everything the 10-minute hook does for buyers and sellers. Safe to call often and from several workers."""
    release_held_inquiries()
    M.submit_held()   # email confirmed some other way
    send_inquiry_reminders()
    send_weekly_digests()
