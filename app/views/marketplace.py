"""Marketplace: category landing pages, pagination, facets, listings, selling and inquiries."""
import datetime
import json
import math

from flask import Blueprint, abort, current_app, flash, g, jsonify, redirect, render_template, request, url_for

from .. import brokers, guard, listing_import, listing_info, analytics, auth, catalog, content, db, insights, linkgraph, mailer, marketplace as M, schema, valuation as V
from ..seo import PageMeta, abs_url, iso
from . import render_page
from flask import session

bp = Blueprint("marketplace", __name__)

FILTER_PARAMS = ("sort", "price_min", "price_max", "profit_min", "age_min", "model", "verified")


def _decorate(rows):
    out = []
    for r in rows:
        d = dict(r)
        d["path"] = M.listing_path(r)
        d["category_name"] = catalog.CATS_BY_SLUG.get(r["category"], {}).get("name", r["category"]).replace(" for Sale", "")
        out.append(d)
    return out


def _filtered_query(category=None):
    where = ["status='published'", "is_test=0"]
    args = []
    if category:
        where.append("category=?")
        args.append(category)
    a = request.args

    def num(k):
        try:
            return float(a.get(k)) if a.get(k) not in (None, "") else None
        except ValueError:
            return None
    if num("price_min") is not None:
        where.append("asking_price>=?"); args.append(num("price_min"))
    if num("price_max") is not None:
        where.append("asking_price<=?"); args.append(num("price_max"))
    if num("profit_min") is not None:
        where.append("monthly_profit>=?"); args.append(num("profit_min"))
    if num("age_min") is not None:
        where.append("age_years>=?"); args.append(num("age_min"))
    if a.get("model"):
        where.append("business_model=?"); args.append(a.get("model"))
    if a.get("verified") == "1":
        where.append("verification!='unverified'")
    sort = catalog.SORTS.get(a.get("sort") or "newest", catalog.SORTS["newest"])[1]
    return " AND ".join(where) + M.public_filter(), args, f"is_featured DESC, {sort}, id DESC"


def _page(where, args, order, page):
    per = current_app.config["LISTINGS_PER_PAGE"]
    total = db.query(f"SELECT COUNT(*) n FROM listings WHERE {where}", args, one=True)["n"]
    pages = max(1, math.ceil(total / per))
    if page > pages:
        abort(404)  # no soft-404 / infinite crawl trap
    rows = db.query(f"SELECT * FROM listings WHERE {where} ORDER BY {order} LIMIT ? OFFSET ?",
                    (*args, per, (page - 1) * per))
    return _decorate(rows), total, pages


# ---------------------------------------------------------------- hub
@bp.get("/businesses-for-sale/")
def hub():
    pf = M.public_filter()
    counts = {r["category"]: r["n"] for r in db.query(
        "SELECT category, COUNT(*) n FROM listings WHERE status='published' AND is_test=0" + pf + " GROUP BY category")}
    recent = _decorate(db.query("SELECT * FROM listings WHERE status='published' AND is_test=0" + pf +
                                " ORDER BY published_at DESC LIMIT 6"))
    first_look = 0
    if pf:
        first_look = db.query("SELECT COUNT(*) n FROM listings WHERE status='published' AND is_test=0 AND published_at>?",
                              (int(M.first_look_cutoff()),), one=True)["n"]
    # §8: recently sold. 'sold' is a public status (marketplace.PUBLIC_STATUSES), so these
    # pages already exist; this surfaces them. The section hides itself when empty, so it
    # costs nothing while the marketplace is still filling.
    sold = _decorate(db.query("SELECT * FROM listings WHERE status='sold' AND is_test=0 "
                              "ORDER BY updated_at DESC LIMIT 3"))
    live = "l.status='published' AND l.is_test=0" + M.public_filter("l.published_at")
    featured = _decorate(db.query(f"SELECT l.* FROM listings l WHERE {live} AND l.is_featured=1 "
                                  "ORDER BY l.published_at DESC LIMIT 3"))
    since = (datetime.datetime.now(datetime.timezone.utc).date() - datetime.timedelta(days=29)).isoformat()
    most_viewed = _decorate(db.query(
        f"SELECT l.*, SUM(v.views) recent_views FROM listings l JOIN listing_views v ON v.listing_id=l.id "
        f"WHERE {live} AND v.day>=? GROUP BY l.id HAVING recent_views>0 ORDER BY recent_views DESC, l.id DESC LIMIT 3",
        (since,)))
    most_saved = _decorate(db.query(
        f"SELECT l.*, COUNT(w.user_id) saves FROM listings l JOIN watchlist w ON w.listing_id=l.id "
        f"WHERE {live} GROUP BY l.id ORDER BY saves DESC, l.id DESC LIMIT 3"))
    # Top categories: only shown once listings exist; ordered by how many are live.
    top_cats = sorted([c for c in catalog.CATEGORIES if counts.get(c["slug"])],
                      key=lambda c: -counts[c["slug"]])[:3]
    doc = content.load("hubs", "businesses-for-sale")
    meta = PageMeta(path="/businesses-for-sale/", title="Digital Businesses for Sale",
                    meta_title="Digital Businesses for Sale – Free Listing, No Commission",
                    description="Browse websites, SaaS, AI businesses, apps, newsletters and stores for sale. Free to list, free to contact sellers, no commission when a business sells.",
                    breadcrumbs=[("Businesses for sale", "/businesses-for-sale/")], template="hub")
    meta.schema.append(schema.collection_page(meta.path, meta.title, meta.description,
                                              [(c["name"], c["path"]) for c in catalog.CATEGORIES]))
    return render_page("bfs_hub.html", meta, cats=catalog.CATEGORIES, counts=counts, recent=recent,
                       sold=sold, doc=doc, featured=featured, most_viewed=most_viewed, most_saved=most_saved,
                       top_cats=top_cats, first_look=first_look, demand=_demand() if not counts else None)


# ---------------------------------------------------------------- category pages
@bp.get("/businesses-for-sale/<cat>/")
def category(cat):
    return _category(cat, 1)


@bp.get("/businesses-for-sale/<cat>/page/<int:page>/")
def category_page(cat, page):
    if page == 1:
        return redirect(url_for("marketplace.category", cat=cat), 301)
    if page < 1:
        abort(404)
    return _category(cat, page)


def _category(cat, page):
    c = catalog.CATS_BY_SLUG.get(cat)
    if not c:
        abort(404)
    where, args, order = _filtered_query(cat)
    listings, total, pages = _page(where, args, order, page)
    base = c["path"]
    path = base if page == 1 else f"{base}page/{page}/"
    doc = content.load("categories", cat)
    title = c["name"] if page == 1 else f"{c['name']} – Page {page}"
    meta = PageMeta(path=path, title=title,
                    meta_title=c["meta_title"] if page == 1 else f"{c['name']} – Page {page} | VALUERAQ",
                    description=c["description"] if page == 1 else f"Page {page} of {c['name'].lower()} on VALUERAQ. "
                    f"{total} listings with asking price, revenue, profit and age.",
                    h1=c["name"], updated=doc.updated if doc else None,
                    breadcrumbs=[("Businesses for sale", "/businesses-for-sale/"), (c["name"], base)] +
                                ([(f"Page {page}", path)] if page > 1 else []),
                    template="category")
    meta.schema.append(schema.collection_page(path, title, meta.description,
                                              [(l["title"], l["path"]) for l in listings]))
    tool = catalog.TOOLS_BY_KEY[c["tool"]]
    rel = linkgraph.related_for(base, explicit=[tool["path"], tool["guide"], "/guides/buying-digital-businesses/",
                                                "/guides/digital-business-due-diligence/"] + (doc.related or [] if doc else []),
                                cluster=linkgraph.CAT_CLUSTER[cat])
    body = linkgraph.autolink_glossary(doc.html) if (doc and page == 1) else ""
    filtered = any(request.args.get(k) for k in FILTER_PARAMS)
    return render_page("category.html", meta, c=c, listings=listings, total=total, page=page, pages=pages,
                       base=base, doc=doc if page == 1 else None, body=body, related=rel, tool=tool,
                       models=catalog.BUSINESS_MODELS.get(cat, []), sorts=catalog.SORTS, filtered=filtered,
                       args=request.args, save_search={"category": cat} if page == 1 else None,
                       demand=_demand(cat) if (not listings and not filtered) else None)


# ---------------------------------------------------------------- all listings
@bp.get("/marketplace/")
def all_listings():
    return _all(1)


@bp.get("/marketplace/page/<int:page>/")
def all_listings_page(page):
    if page == 1:
        return redirect("/marketplace/", 301)
    return _all(page)


def _all(page):
    where, args, order = _filtered_query(None)
    listings, total, pages = _page(where, args, order, page)
    path = "/marketplace/" if page == 1 else f"/marketplace/page/{page}/"
    meta = PageMeta(path=path, title="Marketplace" if page == 1 else f"Marketplace – Page {page}",
                    meta_title="Marketplace – All Digital Businesses for Sale" if page == 1 else
                    f"Marketplace – Page {page} | VALUERAQ",
                    description="Every live listing on the VALUERAQ marketplace, newest first, across websites, SaaS, "
                                "AI businesses, apps, newsletters and ecommerce." if page == 1 else
                    f"Page {page} of all live listings on the VALUERAQ marketplace.",
                    h1="All businesses for sale",
                    breadcrumbs=[("Marketplace", "/marketplace/")] + ([(f"Page {page}", path)] if page > 1 else []),
                    template="category")
    if total == 0:
        # An empty "all listings" page adds nothing the category pages don't; keep it out of the index.
        meta.robots = "noindex, follow"
        meta.noindex_reason = "no live listings"
    meta.schema.append(schema.collection_page(path, meta.title, meta.description,
                                              [(l["title"], l["path"]) for l in listings]))
    return render_page("marketplace_all.html", meta, listings=listings, total=total, page=page, pages=pages,
                       base="/marketplace/", cats=catalog.CATEGORIES, sorts=catalog.SORTS, args=request.args)


# ---------------------------------------------------------------- listing detail
@bp.get("/marketplace/<cat>/<slug_id>/")
def listing(cat, slug_id):
    slug, _, lid = slug_id.rpartition("-")
    if not lid.isdigit():
        abort(404)
    l = db.query("SELECT * FROM listings WHERE id=?", (int(lid),), one=True)
    if not l:
        abort(404)
    canonical_path = M.listing_path(l)
    u = g.get("user")
    is_owner = u is not None and (u["id"] == l["seller_id"] or u["role"] == "admin")

    if l["status"] in ("removed", "suspended"):
        if l["replacement_listing_id"]:
            rep = db.query("SELECT * FROM listings WHERE id=? AND status='published'", (l["replacement_listing_id"],), one=True)
            if rep:
                return redirect(M.listing_path(rep), 301)
        abort(410)
    if l["status"] not in M.PUBLIC_STATUSES and not is_owner:
        abort(404)
    if request.path != canonical_path:
        return redirect(canonical_path, 301)
    if M.in_first_look(l) and not is_owner and not auth.is_premium():
        c0 = catalog.CATS_BY_SLUG.get(l["category"])
        meta = PageMeta(path=canonical_path, title="Pro first look", robots="noindex, follow",
                        description="This listing is in Pro first look.", template="listing")
        meta.noindex_reason = "Pro first look"
        resp = current_app.make_response(render_page("first_look.html", meta, l=l, c=c0,
                                                     opens=M.first_look_ends(l)))
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    c = catalog.CATS_BY_SLUG.get(l["category"])
    facts = M.facts(l)
    desc_public = M.public_text(l["description"])
    meta_desc = l["meta_description"] or _listing_description(l, c)
    meta = PageMeta(path=canonical_path, title=l["title"], meta_title=l["meta_title"] or f"{l['title']} – {catalog.ucfirst(c['singular'])} for Sale",
                    description=meta_desc, og_type="product", updated=iso(l["updated_at"]),
                    breadcrumbs=[("Businesses for sale", "/businesses-for-sale/"), (c["name"], c["path"]),
                                 (l["title"], canonical_path)], template="listing")
    if not (l["indexable"] and l["status"] == "published"):
        meta.robots = "noindex, follow"
        meta.noindex_reason = "sold" if l["status"] == "sold" else "below listing quality threshold or not published"
    meta.schema.append(schema.listing_product(l, canonical_path, {k: v for k, v in facts.items() if k != "Verification"}))
    if not is_owner and not request.headers.get("X-VQ-Audit"):
        db.execute("UPDATE listings SET view_count=view_count+1 WHERE id=?", (l["id"],))
        from .market_account import record_view
        record_view(l["id"])
        analytics.server_event("listing_viewed", {"listing": l["id"], "category": l["category"]})
    tool = catalog.TOOLS_BY_KEY[c["tool"]]
    rel = linkgraph.related_for(canonical_path, explicit=[c["path"], tool["path"], "/guides/digital-business-due-diligence/",
                                                          "/verification/"], cluster=linkgraph.CAT_CLUSTER[l["category"]])
    similar = _decorate(db.query("SELECT * FROM listings WHERE category=? AND status='published' AND is_test=0 AND id!=?"
                                 + M.public_filter() + " ORDER BY published_at DESC LIMIT 3", (l["category"], l["id"])))
    has_pro = auth.is_premium()
    deal = M.deal_check(l, c["tool"]) if l["status"] == "published" else None
    resp = current_app.make_response(render_page(
        "listing.html", meta, l=l, c=c, facts=facts, desc=desc_public, tool=tool, related=rel,
        similar=similar, budgets=_budgets(), is_owner=is_owner, broker=brokers.for_listing(l), deal=deal, has_pro=has_pro, in_first_look=M.in_first_look(l), mult=M.implied_multiples(l), saved=_is_saved(u, l["id"]),
        breakdown={"segments": listing_info.segments(l), "costs": listing_info.expense_rows(l)},
        dd=insights.due_diligence(l, bool(l["ownership_verified_at"])) if l["status"] == "published" else None))
    resp.headers["Cache-Control"] = "no-cache"  # every view reaches the app: accurate view counts, instant updates
    return resp


def _budgets():
    from .market_account import BUDGETS
    return BUDGETS


def _demand(cat=None):
    from .market_account import demand_text
    return demand_text(cat)


def _is_saved(user, listing_id):
    from .market_account import is_saved
    return is_saved(user, listing_id)


def _listing_description(l, c):
    """Derived from actual listing data only (§12, §23)."""
    from ..filters import money
    parts = [f"{catalog.ucfirst(c['singular'])} for sale"]
    if l["business_model"]:
        parts[0] += f" ({l['business_model'].lower()})"
    bits = []
    if l["asking_price"]:
        bits.append(f"asking {money(l['asking_price'], l['currency'])}")
    if l["monthly_profit"]:
        bits.append(f"{money(l['monthly_profit'], l['currency'])}/mo profit")
    if l["age_years"]:
        bits.append(f"{l['age_years']:g} years old")
    s = parts[0] + (": " + ", ".join(bits) if bits else "") + ". "
    head = (l["headline"] or l["description"])[:160 - len(s)].rsplit(" ", 1)[0]
    return (s + head).strip()[:160]


@bp.post("/marketplace/<cat>/<slug_id>/inquire/")
@auth.login_required
def inquire(cat, slug_id):
    lid = slug_id.rpartition("-")[2]
    l = db.query("SELECT * FROM listings WHERE id=? AND status='published'", (int(lid) if lid.isdigit() else 0,), one=True)
    if not l:
        abort(404)
    if auth.honeypot_tripped() or auth.rate_limited("inquiry", 10, 3600):
        abort(429)
    msg = (request.form.get("message") or "").strip()
    from .market_account import BUDGETS, HELD_LIMIT, send_inquiry_to_seller
    budget = request.form.get("budget") if request.form.get("budget") in BUDGETS else None
    bought = request.form.get("bought_before") if request.form.get("bought_before") in ("yes", "no") else None
    hold = guard.needs_verification(g.user)
    if l["seller_id"] == g.user["id"]:
        flash("You can't send an inquiry about your own listing.", "error")
    elif guard.too_many_links(msg):
        flash("Please remove the links from your message. You can share them once the seller replies.", "error")
    elif guard.repeated_message(g.user["id"], msg):
        guard.note_block("inquiry-repeat")
        flash("You've sent this same message to several sellers in the last hour. Please write to each seller "
              "about their business.", "error")
    elif len(msg) < 20:
        flash("Write at least a couple of sentences so the seller knows what you'd like to learn.", "error")
    elif hold:
        # Keep what they typed. It goes to the seller when they confirm their email.
        same = db.query("SELECT id FROM held_inquiries WHERE buyer_id=? AND listing_id=? AND released_at IS NULL",
                        (g.user["id"], l["id"]), one=True)
        waiting = db.query("SELECT COUNT(*) n FROM held_inquiries WHERE buyer_id=? AND released_at IS NULL",
                           (g.user["id"],), one=True)["n"]
        if same:
            db.execute("UPDATE held_inquiries SET message=?, budget=?, bought_before=?, created_at=? WHERE id=?",
                       (msg[:4000], budget, bought, db.now(), same["id"]))
        elif waiting >= HELD_LIMIT:
            flash("You already have several messages waiting. Confirm your email address and they will all be sent.",
                  "error")
            return redirect(M.listing_path(l))
        else:
            db.execute("INSERT OR REPLACE INTO held_inquiries(listing_id, buyer_id, message, budget, bought_before, "
                       "created_at) VALUES (?,?,?,?,?,?)", (l["id"], g.user["id"], msg[:4000], budget, bought, db.now()))
        flash("Confirm your email and we'll send it. Your message is saved. We sent a confirmation link to "
              f"{g.user['email']}; once you click it, the seller gets your message.", "ok")
    elif db.query("SELECT 1 FROM inquiries WHERE buyer_id=? AND listing_id=? AND message=? AND created_at>?",
                  (g.user["id"], l["id"], msg[:4000], db.now() - 3600), one=True):
        flash("You've already sent this message to this seller.", "ok")
    else:
        iid = db.execute("INSERT INTO inquiries(listing_id, buyer_id, message, budget, bought_before, created_at) "
                         "VALUES (?,?,?,?,?,?)", (l["id"], g.user["id"], msg[:4000], budget, bought, db.now()))
        analytics.server_event("listing_inquiry", {"listing": l["id"]})
        send_inquiry_to_seller(db.query("SELECT * FROM inquiries WHERE id=?", (iid,), one=True))
        flash("Inquiry sent. The seller will see it in their account.", "ok")
    return redirect(M.listing_path(l))


# ---------------------------------------------------------------- sell (create/edit)
LISTING_FIELDS = ["category", "title", "headline", "description", "business_model", "industry", "country",
                  "asking_price", "monthly_revenue", "monthly_profit", "age_years", "monthly_traffic",
                  "growth_note", "assets_included", "reason_for_sale", "website_url"]
NUMERIC = {"asking_price", "monthly_revenue", "monthly_profit", "monthly_traffic"}
EXTRA_FIELDS = ["presence", "contact_email", "contact_phone", "revenue_segments", "expenses", "roas", "owner_hours"]
ALL_FIELDS = LISTING_FIELDS + EXTRA_FIELDS


def _read_listing_form(draft=False, form=None):
    """Read and check the sell form. `form` is any mapping with .get(); it defaults to the posted form.
    The broker bulk upload passes each CSV row here, so a row follows exactly the same rules."""
    form = request.form if form is None else form
    data, errors = {}, {}
    for f in LISTING_FIELDS:
        v = (form.get(f) or "").strip()
        if f in NUMERIC or f == "age_years":
            if v:
                try:
                    num = float(v.replace(",", "").replace("$", ""))
                    if num < 0 and f != "monthly_profit":
                        raise ValueError
                    data[f] = num if f == "age_years" else int(num)
                except ValueError:
                    errors[f] = "Enter a number."
            else:
                data[f] = None
        else:
            data[f] = v or None
    if data["category"] not in catalog.CATS_BY_SLUG:
        errors["category"] = "Choose a category."
    if not data["title"] or len(data["title"]) < 12:
        errors["title"] = "Use a descriptive title of at least 12 characters (no URLs)."
    elif M.URL_RE.search(data["title"]):
        errors["title"] = "Titles can't contain links."
    typed = listing_info.typed_words(data["description"])   # template headings and hints are not the seller's words
    data["description"] = listing_info.clean_description(data["description"])
    if not draft and len(typed) < 40:
        errors["description"] = "Describe the business in at least 40 words of your own. Listings need 120+ words to appear in search engines."
    if data["website_url"] and not data["website_url"].startswith(("http://", "https://")):
        errors["website_url"] = "Start the URL with https://"
    for f in ("headline",):
        if data[f] and len(data[f]) > 160:
            errors[f] = "Keep this under 160 characters."
    extra = listing_info.read_form(form, errors)
    data.update(extra)
    if not data.get("contact_email") and g.get("user"):
        data["contact_email"] = g.user["email"]
    return data, errors


def _completeness_errors(data):
    """Field-level messages for the gaps that stop a listing being sent for review."""
    return listing_info.missing_core(_Row(data))


class _Row(dict):
    """dict that returns None for absent keys, so a form dict can be checked like a database row."""
    def __getitem__(self, k):
        return self.get(k)


def _tool_key():
    """Which valuation tool the visitor came from, for the funnel. Only a known tool name is ever recorded."""
    return analytics.tool_context()


def _inline_signup_refusal(min_password):
    """(reason code, message) when the inline sign-up can't go ahead, else (None, None)."""
    if auth.rate_limited("signup", 5, 3600):
        current_app.logger.warning("signup blocked: rate limit")
        return "rate_limit", "Too many attempts from this connection. Wait a few minutes and try again."
    email = (request.form.get("email") or "").strip().lower()
    pw = request.form.get("password") or ""
    if "@" not in email or "." not in email.split("@")[-1]:
        return "email", "Enter a valid email address."
    if len(pw) < min_password:
        return "password", f"Use a password of at least {min_password} characters."
    if guard.disposable(email):
        return "disposable", "Please use your regular email address. Temporary inboxes can't be used for accounts."
    if not guard.turnstile_ok():
        return "bot_check", "Please complete the quick check that you're not a robot, then try again."
    if not request.form.get("agree"):
        return "terms", "Accept the terms and privacy policy to create an account."
    if db.query("SELECT 1 FROM users WHERE email=?", (email,), one=True):
        return "exists", "An account with this email already exists. Log in instead."
    return None, None


def _inline_signup(data, min_password=8):
    """Create the account for a signed-out visitor who is sending a listing.
    Same checks as /signup/: rate limit, valid email, password length, disposable emails, bot check, terms.
    Returns (user, error). A refusal is counted as "signup_error" with its reason code only."""
    reason, error = _inline_signup_refusal(min_password)
    if reason:
        analytics.signup_error(reason, via="sell_form")
        return None, error
    email = (request.form.get("email") or "").strip().lower()
    pw = request.form.get("password") or ""
    uid = auth.create_user(email, pw, None)
    u = db.query("SELECT * FROM users WHERE id=?", (uid,), one=True)
    tool = _tool_key()
    auth.login_user(u)
    g.user = u
    analytics.server_event("signup", {"tool": tool, "via": "sell_form"} if tool else {"via": "sell_form"})
    from .. import activity
    activity.record("signup", user=u)
    mailer.welcome(u, guard.verify_url(u) if guard.needs_verification(u) else None)
    guard.check_signup_spike()
    return u, None


@bp.post("/sell/price-check/")
def price_check():
    """Rough price check shown inside the sell form: where the asking price sits against the valuation engine's range
    for these few figures. Same logic as the deal check on a listing page. Works signed out; the figures are not stored."""
    if auth.rate_limited("price-check", 60, 600):
        return jsonify({}), 429
    c = catalog.CATS_BY_SLUG.get(request.form.get("category"))
    nums = {}
    for f in ("asking_price", "monthly_revenue", "monthly_profit", "age_years"):
        raw = (request.form.get(f) or "").strip().replace(",", "").replace("$", "")
        try:
            n = float(raw) if raw else None
        except ValueError:
            return jsonify({})
        if n is not None and not (math.isfinite(n) and abs(n) <= 1e10):
            return jsonify({})
        nums[f] = n
    if not c or not nums["asking_price"] or nums["asking_price"] <= 0:
        return jsonify({})
    deal = M.deal_check(nums, c["tool"])
    if not deal or not deal["low"] or not deal["high"]:
        return jsonify({})
    from ..filters import money
    tool = catalog.TOOLS_BY_KEY[c["tool"]]
    price = nums["asking_price"]
    position = "below" if price < deal["low"] else "above" if price > deal["high"] else "within"
    return jsonify(position=position, price=money(price), low=money(deal["low"]), high=money(deal["high"]),
                   tool_path=tool["path"], tool_name=tool["name"], recurring=V.BASE[c["tool"]]["method"] == "arr")


@bp.route("/sell/", methods=["GET", "POST"])
def sell():
    meta = PageMeta(path="/sell/", title="Sell Your Digital Business",
                    description="List a website, SaaS, AI business, app, newsletter or ecommerce store for sale on VALUERAQ.",
                    robots="noindex, follow", template="form")
    anon = not g.get("user")
    # Everyone gets the form straight away. A signed-out visitor's account is created inline when they send it.
    demand = _demand() if anon else None
    data, errors = {}, {}
    prefilled = False
    if request.method == "GET" and request.args.get("from") == "valuation":
        data, prefilled = _prefill_from_valuation(), True
    if request.method == "POST":
        if auth.honeypot_tripped() or auth.rate_limited("listing", 10, 86400):
            abort(429)
        draft = request.form.get("intent") == "draft"
        data, errors = _read_listing_form(draft=draft)
        hold = not anon and not draft and guard.needs_verification(g.user)   # signed in, email not confirmed yet
        gaps = [] if (draft or hold) else _completeness_errors(data)
        if gaps and not errors:
            errors["_gaps"] = gaps
        if not anon:
            recent = db.query("SELECT COUNT(*) n FROM listings WHERE seller_id=? AND created_at>?",
                              (g.user["id"], db.now() - 86400), one=True)["n"]
            if recent >= 5:
                errors["title"] = "You've created five listings today. Contact us if you need to list more."
        status_code = 200
        new_account = False
        if not errors and anon:
            u, acct_err = _inline_signup(data)
            if acct_err:
                errors["_account"] = acct_err
                status_code = 429 if acct_err.startswith("Too many") else 200
            else:
                new_account = True
                if not data.get("contact_email"):
                    data["contact_email"] = u["email"]
        if not errors:
            verify_hold = hold or (new_account and not draft and guard.needs_verification(g.user))
            if verify_hold:
                draft = True   # keep their work: saved as a draft until the email is confirmed
            t = db.now()
            cols = ["seller_id", "slug"] + ALL_FIELDS + ["status", "created_at", "updated_at"]
            lid = db.execute(
                f"INSERT INTO listings({', '.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                (g.user["id"], M.slugify(data["title"]), *[data.get(f) for f in ALL_FIELDS],
                 "draft" if draft else "pending", t, t))
            session["listing_saved"] = True   # the next page removes the copy of the form kept in the browser
            if not g.user["is_seller"]:
                db.execute("UPDATE users SET is_seller=1 WHERE id=?", (g.user["id"],))
                analytics.server_event("seller_registration")
            analytics.server_event("listing_created", {"listing": lid, "category": data["category"]})
            l = M.refresh(lid)
            gaps_left = listing_info.mark(lid)
            core_left = listing_info.missing_core(l)
            auto_submit = M.hold_until_confirmed(lid, verify_hold)
            live_left = listing_info.missing_live(l)
            if not draft:
                mailer.admin_new_listing(data["title"], data["category"], g.user["email"])
            first = db.query("SELECT COUNT(*) n FROM listings WHERE seller_id=?", (g.user["id"],), one=True)["n"] == 1
            if first:
                mailer.seller_welcome(data.get("contact_email") or g.user["email"], data["title"],
                                      current_app.config["SITE_URL"] + f"/account/listings/{lid}/edit/", core_left)
            from .. import activity
            activity.record("listing_created", target=f"listing #{lid}", detail=data["title"])
            if auto_submit:
                lead = "Your account is ready and your listing is saved." if new_account else "Your listing is saved."
                flash(f"{lead} One step left: confirm your email with the link we sent you. Your listing then goes to "
                      "our reviewers automatically.", "ok")
            elif verify_hold:
                flash("Saved as a draft. Confirm your email address (we sent you a link), add the missing details, "
                      "then submit it for review from your listings.", "ok")
            elif draft:
                flash("Draft saved. Complete the missing details and submit it for review from your listings.", "ok")
            elif live_left:
                flash("Add before it goes live: " + "; ".join(live_left) + ". Open your listing to add them.", "ok")
            if l["quality_flags"]:
                flash("Fix the items flagged on your listing to help it pass review and appear in search engines.", "ok")
            if not draft:
                return redirect(url_for("account.listing_in_review", lid=lid))
            return redirect(url_for("account.listings"))
        # Field names only, never what was typed: shows which part of the form stops sellers.
        analytics.server_event("sell_form_error", {"fields": sorted(errors)[:20], "anon": anon})
        return render_page("sell.html", meta, status=status_code, data=data, errors=errors, prefilled=prefilled,
                           cats=catalog.CATEGORIES, models=catalog.BUSINESS_MODELS, editing=None, anon=anon,
                           tool_key=_tool_key(), demand=demand, **form_context(data))
    return render_page("sell.html", meta, demand=demand, data=data, errors=errors, prefilled=prefilled, cats=catalog.CATEGORIES,
                       models=catalog.BUSINESS_MODELS, editing=None, anon=anon, tool_key=_tool_key(),
                       **form_context(data))


@bp.route("/sell/import/", methods=["GET", "POST"])
def sell_import():
    """'Already listed elsewhere? Paste your listing.' Reads the pasted text (no web fetching), fills the blank
    fields of the form and never overwrites what the seller already typed. Works for signed-out visitors too."""
    if request.method == "GET":
        return redirect("/sell/")
    if auth.honeypot_tripped() or auth.rate_limited("listing-import", 30, 3600):
        abort(429)
    meta = PageMeta(path="/sell/", title="Sell Your Digital Business",
                    description="List a website, SaaS, AI business, app, newsletter or ecommerce store for sale on VALUERAQ.",
                    robots="noindex, follow", template="form")
    anon = not g.get("user")
    text = (request.form.get("paste") or "")[:listing_import.MAX_TEXT]
    typed, _ignored = _read_listing_form(draft=True)          # whatever the seller has typed so far
    found = listing_import.parse(text)
    data, filled = listing_import.merge(typed, found, blank_description=lambda d: not listing_info.typed_words(d))
    if {"monthly_revenue", "monthly_profit"} <= set(filled) and not data.get("expenses"):
        rev, prof = data["monthly_revenue"], data["monthly_profit"]
        if 0 <= prof <= rev:
            data["expenses"] = json.dumps({"_total": rev - prof})
    n = len(filled)
    if n:
        note = f"We filled in {n} field{'' if n == 1 else 's'} from your text. Check every figure."
    elif text.strip():
        note = ("We couldn't find any new details in that text. Fill in the form by hand, "
                "or paste more of your listing.")
    else:
        note = "Paste the text of your listing first, then press the button."
    return render_page("sell.html", meta, data=data, errors={}, prefilled=False, cats=catalog.CATEGORIES,
                       models=catalog.BUSINESS_MODELS, editing=None, anon=anon, tool_key=_tool_key(),
                       import_note=note, import_filled=filled, demand=_demand() if anon else None,
                       **form_context(data))


def _prefill_from_valuation():
    """Figures carried over from a valuation result (see public.listing_prefill_url). Only safe numbers."""
    data = {}
    cat = request.args.get("category")
    if cat in catalog.CATS_BY_SLUG:
        data["category"] = cat
    for f in ("asking_price", "monthly_revenue", "monthly_profit", "age_years"):
        v = request.args.get(f, "")
        try:
            num = float(v)
        except ValueError:
            continue
        if num < 0 and f != "monthly_profit":
            continue
        data[f] = round(num, 1) if f == "age_years" else int(num)
    rev, prof = data.get("monthly_revenue"), data.get("monthly_profit")
    if rev is not None and prof is not None and 0 <= prof <= rev:
        data["expenses"] = json.dumps({"_total": rev - prof})   # shows in the "Total monthly costs" box; profit = revenue - costs
    return data


def form_context(data):
    row = _Row(data)
    segs = listing_info.segments(row)
    if not segs and data.get("monthly_revenue") is not None:
        segs = [{"name": "All revenue", "amount": data["monthly_revenue"]}]
    return dict(presences=listing_info.PRESENCE, expense_lines=listing_info.EXPENSES, segs=segs,
                exp=listing_info.expenses(row), max_segments=listing_info.MAX_SEGMENTS,
                costs_total=listing_info.expenses_total(row), has_breakdown=listing_info.has_breakdown(row),
                live_gaps=listing_info.missing_live(row), desc_template=listing_info.desc_template_text(),
                desc_strip=listing_info.desc_strip_strings(), desc_headings=listing_info.DESC_HEADINGS)
