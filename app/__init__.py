"""VALUERAQ application factory."""
import gzip
import os
import time
from urllib.parse import urlsplit

from flask import Flask, g, redirect, render_template, request
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.routing import RequestRedirect

from . import auth, db
from .config import Config

# Trailing-slash normalisation issued by the router should be a 301 (§34).
RequestRedirect.code = 301

_redirect_cache = {"at": 0, "map": {}, "gone": set()}


def _load_redirects(app):
    t = time.time()
    if app.config.get("TESTING") or t - _redirect_cache["at"] > 60:
        rows = db.query("SELECT from_path, to_path, status FROM redirects")
        merged = {k: (v, 301) for k, v in _file_redirects().items()}   # pages merged into another (seo/redirects.json)
        merged.update({r["from_path"]: (r["to_path"], r["status"]) for r in rows})
        _redirect_cache["map"] = merged
        _redirect_cache["gone"] = {r["path"] for r in db.query("SELECT path FROM gone_urls")}
        _redirect_cache["at"] = t
    return _redirect_cache


_first_look_check = {"at": 0.0}


def _release_first_look_now_and_then(app):
    """At most every 10 minutes per worker: send waiting saved-search alerts for listings whose Pro first look ended."""
    t = time.time()
    if app.config.get("TESTING") or t - _first_look_check["at"] < 600:
        return
    _first_look_check["at"] = t
    try:
        from .views.market_account import release_first_look
        release_first_look()
    except Exception as e:  # never let an alert problem break a page view
        app.logger.error("first look release error: %s", e)


_digest_check = {"at": 0.0}


def _send_seller_digests_now_and_then(app):
    """At most every 10 minutes per worker: on Mondays (Pakistan time) send the weekly seller email.
    Each seller-week is claimed in the database, so several workers never send it twice."""
    t = time.time()
    if app.config.get("TESTING") or t - _digest_check["at"] < 600:
        return
    _digest_check["at"] = t
    try:
        from . import seller_digest
        seller_digest.run()
    except Exception as e:  # never let an email problem break a page view
        app.logger.error("seller digest error: %s", e)


_buyer_jobs_check = {"at": 0.0}


def _buyer_jobs_now_and_then(app):
    """At most every 10 minutes per worker: send held buyer messages whose email is now confirmed, remind sellers
    about unanswered messages (24 and 72 hours) and send the Monday buyer email. Each step claims its work in
    the database, so several workers never send twice."""
    t = time.time()
    if app.config.get("TESTING") or t - _buyer_jobs_check["at"] < 600:
        return
    _buyer_jobs_check["at"] = t
    try:
        from .views.market_account import run_buyer_jobs
        run_buyer_jobs()
    except Exception as e:  # never let an email job break a page view
        app.logger.error("buyer jobs error: %s", e)


_offer_check = {"at": 0.0}


def _offer_reminders_now_and_then(app):
    """At most every 10 minutes per worker: send the launch-offer reminder (30, 7 or 1 days before free Pro ends)
    to accounts that haven't had it. Each user and reminder is claimed in the database, so nobody gets it twice."""
    t = time.time()
    if app.config.get("TESTING") or t - _offer_check["at"] < 600:
        return
    _offer_check["at"] = t
    try:
        from . import founders
        founders.run_reminders()
    except Exception as e:  # never let an email job break a page view
        app.logger.error("offer reminders error: %s", e)


_lead_followup_check = {"at": 0.0}


def _lead_followups_now_and_then(app):
    """At most every 10 minutes per worker: send the day 3 and day 10 follow-up emails to valuation leads who
    haven't listed yet (US Eastern daytime only, at most 200 a run). Each lead and step is claimed in the
    database, so nobody gets one twice."""
    t = time.time()
    if app.config.get("TESTING") or t - _lead_followup_check["at"] < 600:
        return
    _lead_followup_check["at"] = t
    try:
        from . import nurture
        nurture.run()
    except Exception as e:  # never let an email job break a page view
        app.logger.error("lead follow-ups error: %s", e)


def _file_redirects():
    """Permanent redirects kept in the repository, so a merged page's old address keeps working."""
    import json
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "seo", "redirects.json")
    try:
        with open(path) as fh:
            return {k: v for k, v in json.load(fh).get("redirects", {}).items() if k.startswith("/") and v.startswith("/")}
    except (OSError, ValueError):
        return {}


def invalidate_redirect_cache():
    _redirect_cache["at"] = 0


def create_app(config_object=Config, **overrides):
    app = Flask(__name__, static_folder="static", template_folder="templates")
    app.config.from_object(config_object)
    app.config.update(overrides)
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    app.url_map.strict_slashes = True
    app.jinja_env.trim_blocks = True
    app.jinja_env.lstrip_blocks = True

    db.init_db(app)
    app.teardown_appcontext(db.close_db)

    if not app.debug and not app.config.get("TESTING"):
        import logging
        app.logger.setLevel(logging.INFO)  # so "email sent" and "backup ok" lines reach the host's logs

    from . import backup
    backup.start_scheduler(app)
    from . import seoauto
    seoauto.start_scheduler(app)
    from . import gsc
    gsc.start_scheduler(app)
    from . import listing_info
    listing_info.start_scheduler(app)

    from . import filters
    filters.register(app)

    from .views import public, marketplace, account, api, admin, seo_files, market_account, founders, brokers, concierge
    for bp in (public.bp, marketplace.bp, account.bp, api.bp, admin.bp, seo_files.bp, market_account.bp, founders.bp,
               brokers.bp, concierge.bp):
        app.register_blueprint(bp)

    preferred = urlsplit(app.config["SITE_URL"])

    @app.before_request
    def _canonical_host_and_redirects():
        g.t0 = time.perf_counter()
        host = (request.host or "").split(":")[0].lower()
        if (app.config["ENFORCE_CANONICAL_HOST"]
                and host not in app.config["DEV_HOSTS"]
                and request.path != app.config["HEALTH_CHECK_PATH"]):
            if host != preferred.hostname or request.scheme != preferred.scheme:
                return redirect(app.config["SITE_URL"] + request.full_path.rstrip("?"), 301)
        path = request.path
        if path.startswith("/static/"):
            return None
        if path != path.lower() and not path.startswith("/api/"):
            qs = ("?" + request.query_string.decode()) if request.query_string else ""
            return redirect(path.lower() + qs, 301)
        cache = _load_redirects(app)
        hit = cache["map"].get(path)
        if hit:
            db.execute("UPDATE redirects SET hits = hits + 1 WHERE from_path = ?", (path,))
            qs = ("?" + request.query_string.decode()) if request.query_string else ""
            return redirect(hit[0] + qs, hit[1])
        if path in cache["gone"]:
            return render_template("errors/410.html"), 410
        return None

    @app.before_request
    def _session_and_csrf():
        if request.path.startswith("/static/"):
            return None
        auth.load_user()
        auth.check_csrf()
        _release_first_look_now_and_then(app)
        _send_seller_digests_now_and_then(app)
        _buyer_jobs_now_and_then(app)
        _offer_reminders_now_and_then(app)
        _lead_followups_now_and_then(app)
        return None

    @app.after_request
    def _headers(resp):
        path = request.path
        cfg = app.config
        # Robots header for private/utility paths and for pages that decided noindex.
        robots = g.get("robots_header")
        if any(path.startswith(p) for p in cfg["PRIVATE_PATH_PREFIXES"]):
            robots = "noindex, nofollow"
        elif robots is None and any(path.startswith(p) for p in cfg["NOINDEX_PATH_PREFIXES"]):
            robots = "noindex, follow"
        if robots:
            resp.headers["X-Robots-Tag"] = robots

        # Security headers.
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        # Google Analytics is the only outside script allowed, and only when it is switched on.
        ga = bool(app.config.get("GA_MEASUREMENT_ID"))
        ga_script = " https://www.googletagmanager.com" if ga else ""
        ts = " https://challenges.cloudflare.com" if app.config.get("TURNSTILE_SITE_KEY") else ""
        ga_script += ts
        ga_img = " https://www.googletagmanager.com https://*.google-analytics.com" if ga else ""
        ga_connect = (" https://www.googletagmanager.com https://*.google-analytics.com "
                      "https://*.analytics.google.com") if ga else ""
        resp.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'" + ga_script + "; style-src 'self' 'unsafe-inline' "
            "https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; "
            "img-src 'self' data:" + ga_img + "; connect-src 'self'" + ga_connect + "; "
            + ("frame-src https://challenges.cloudflare.com; " if ts else "") + "frame-ancestors 'none'; base-uri 'self'; form-action 'self' https://checkout.stripe.com "
            "https://billing.stripe.com; object-src 'none'")
        if not app.config.get("TESTING") and request.scheme == "https":
            resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")

        # Caching.
        if path.startswith("/static/"):
            resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        elif "Cache-Control" not in resp.headers:
            private = (g.get("user") is not None or any(path.startswith(p) for p in cfg["NOINDEX_PATH_PREFIXES"])
                       or request.method != "GET" or resp.status_code >= 400
                       or any(h.lower() == "set-cookie" for h in resp.headers.keys()))
            if private:
                resp.headers["Cache-Control"] = "private, no-store"
            else:
                resp.headers["Cache-Control"] = (f"public, max-age={cfg['PUBLIC_CACHE_SECONDS']}, "
                                                 f"s-maxage={cfg['CDN_CACHE_SECONDS']}, stale-while-revalidate=300")
                resp.headers["Vary"] = "Accept-Encoding, Cookie"

        if g.get("t0"):
            resp.headers["Server-Timing"] = f"app;dur={(time.perf_counter() - g.t0) * 1000:.1f}"

        # Compression (the CDN/proxy may also compress; skip if already encoded).
        compressible = ((resp.mimetype or "").startswith("text/") or resp.mimetype in
                        ("application/json", "application/xml", "application/javascript", "image/svg+xml"))
        if (compressible and resp.status_code in (200, 404, 410) and not resp.direct_passthrough
                and "Content-Encoding" not in resp.headers
                and "gzip" in request.headers.get("Accept-Encoding", "")):
            data = resp.get_data()
            if len(data) > 1024:
                resp.set_data(gzip.compress(data, 6))
                resp.headers["Content-Encoding"] = "gzip"
                if "Accept-Encoding" not in resp.headers.get("Vary", ""):
                    resp.headers["Vary"] = (resp.headers.get("Vary", "") + ", Accept-Encoding").strip(", ")
        return resp

    @app.errorhandler(404)
    def _404(_e):
        g.robots_header = "noindex, follow"
        return render_template("errors/404.html"), 404

    @app.errorhandler(410)
    def _410(_e):
        g.robots_header = "noindex, follow"
        return render_template("errors/410.html"), 410

    @app.errorhandler(429)
    def _429(_e):
        g.robots_header = "noindex, follow"
        return render_template("errors/429.html"), 429

    @app.errorhandler(413)
    def _413(_e):
        return render_template("errors/400.html", message="That upload is too big. Files can be up to "
                               f"{app.config['ATTACH_MAX_BYTES'] // (1024 * 1024)} MB."), 413

    @app.errorhandler(400)
    def _400(e):
        return render_template("errors/400.html", message=getattr(e, "description", None)), 400

    @app.errorhandler(500)
    def _500(e):
        from . import activity
        activity.record_error(getattr(e, "original_exception", None) or e)
        return render_template("errors/500.html"), 500

    return app
