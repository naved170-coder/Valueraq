"""SQLite storage. All SQL lives here or in the domain modules; swap for Postgres later."""
import os
import sqlite3
import time
from flask import current_app, g

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    name TEXT,
    role TEXT NOT NULL DEFAULT 'user',            -- user | admin
    plan TEXT NOT NULL DEFAULT 'free',            -- free | trial | pro
    trial_started_at INTEGER,
    trial_ends_at INTEGER,
    trial_used INTEGER NOT NULL DEFAULT 0,
    stripe_customer_id TEXT,
    stripe_subscription_id TEXT,
    subscription_status TEXT,
    current_period_end INTEGER,
    is_seller INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL,
    last_login_at INTEGER,
    session_version INTEGER NOT NULL DEFAULT 0,
    twofa_enabled INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    token TEXT NOT NULL UNIQUE,
    user_id INTEGER NOT NULL REFERENCES users(id),
    tool TEXT NOT NULL,
    title TEXT,
    inputs_json TEXT NOT NULL,
    result_json TEXT NOT NULL,
    ai_commentary TEXT,
    methodology_version TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_reports_user ON reports(user_id, created_at);

CREATE TABLE IF NOT EXISTS listings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    seller_id INTEGER NOT NULL REFERENCES users(id),
    category TEXT NOT NULL,
    slug TEXT NOT NULL,
    title TEXT NOT NULL,
    headline TEXT,
    description TEXT NOT NULL,
    business_model TEXT,
    industry TEXT,
    country TEXT,
    asking_price INTEGER,
    currency TEXT NOT NULL DEFAULT 'USD',
    monthly_revenue INTEGER,
    monthly_profit INTEGER,
    age_years REAL,
    monthly_traffic INTEGER,
    growth_note TEXT,
    assets_included TEXT,
    reason_for_sale TEXT,
    website_url TEXT,
    verification TEXT NOT NULL DEFAULT 'unverified',  -- unverified | revenue_verified | traffic_verified | fully_verified
    status TEXT NOT NULL DEFAULT 'draft',  -- draft|pending|published|rejected|suspended|sold|removed
    is_test INTEGER NOT NULL DEFAULT 0,
    is_featured INTEGER NOT NULL DEFAULT 0,
    featured_until INTEGER,
    featured_subscription_id TEXT,
    verification_requested_at INTEGER,
    verification_request_type TEXT,
    verification_request_note TEXT,
    ownership_verified_at INTEGER,
    ownership_method TEXT,
    ownership_host TEXT,
    replacement_listing_id INTEGER,
    moderation_note TEXT,
    quality_score INTEGER,
    quality_flags TEXT,
    content_hash TEXT,
    meta_title TEXT,
    meta_description TEXT,
    indexable INTEGER NOT NULL DEFAULT 0,
    sitemap_included INTEGER NOT NULL DEFAULT 0,
    view_count INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    published_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_listings_cat_status ON listings(category, status, is_featured, published_at);
CREATE INDEX IF NOT EXISTS idx_listings_seller ON listings(seller_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_listings_slug ON listings(category, slug, id);

CREATE TABLE IF NOT EXISTS inquiries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    listing_id INTEGER NOT NULL REFERENCES listings(id),
    buyer_id INTEGER NOT NULL REFERENCES users(id),
    message TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'new',
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_inquiries_listing ON inquiries(listing_id);

CREATE TABLE IF NOT EXISTS blog_posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    h1 TEXT,
    summary TEXT,
    body_md TEXT NOT NULL,
    author_key TEXT NOT NULL DEFAULT 'editorial',
    cluster TEXT,
    primary_intent TEXT,
    meta_title TEXT,
    meta_description TEXT,
    canonical_url TEXT,
    robots_directive TEXT,
    og_image TEXT,
    status TEXT NOT NULL DEFAULT 'draft',        -- draft | published | archived
    ai_assisted INTEGER NOT NULL DEFAULT 0,
    reviewed_by TEXT,
    reviewed_at INTEGER,
    indexable INTEGER NOT NULL DEFAULT 1,
    sitemap_included INTEGER NOT NULL DEFAULT 1,
    published_at INTEGER,
    updated_at INTEGER NOT NULL,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS seo_overrides (
    path TEXT PRIMARY KEY,
    meta_title TEXT,
    meta_description TEXT,
    h1 TEXT,
    canonical_url TEXT,
    robots_directive TEXT,
    og_title TEXT,
    og_description TEXT,
    og_image TEXT,
    schema_extra TEXT,
    indexable INTEGER,
    sitemap_included INTEGER,
    updated_at INTEGER NOT NULL,
    updated_by TEXT
);

CREATE TABLE IF NOT EXISTS seo_change_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    path TEXT NOT NULL,
    field TEXT NOT NULL,
    old_value TEXT,
    new_value TEXT,
    changed_by TEXT,
    reason TEXT,
    changed_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_seo_log_path ON seo_change_log(path, changed_at);

CREATE TABLE IF NOT EXISTS redirects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    from_path TEXT NOT NULL UNIQUE,
    to_path TEXT NOT NULL,
    status INTEGER NOT NULL DEFAULT 301,
    reason TEXT,
    hits INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS gone_urls (
    path TEXT PRIMARY KEY,
    reason TEXT,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS keywords (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    keyword TEXT NOT NULL,
    intent TEXT,
    target_path TEXT,
    search_volume INTEGER,
    difficulty REAL,
    cpc REAL,
    source TEXT NOT NULL,
    source_date TEXT,
    imported_at INTEGER NOT NULL,
    UNIQUE(keyword, source)
);

CREATE TABLE IF NOT EXISTS search_performance (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    engine TEXT NOT NULL,          -- google | bing
    path TEXT,
    query TEXT,
    clicks INTEGER,
    impressions INTEGER,
    ctr REAL,
    position REAL,
    period_start TEXT,
    period_end TEXT,
    imported_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    path TEXT,
    session_id TEXT,
    user_id INTEGER,
    channel TEXT,                  -- organic | direct | referral | paid | social | email | ai
    landing_path TEXT,
    props TEXT,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_name ON events(name, created_at);

CREATE TABLE IF NOT EXISTS vitals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    template TEXT,
    path TEXT,
    metric TEXT NOT NULL,          -- LCP | CLS | INP | TTFB
    value REAL NOT NULL,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS contact_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT, email TEXT, topic TEXT, message TEXT NOT NULL,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (            -- replies inside an inquiry thread (the inquiry itself is message one)
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    inquiry_id INTEGER NOT NULL REFERENCES inquiries(id),
    sender_id INTEGER NOT NULL REFERENCES users(id),
    body TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    read_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_messages_inquiry ON messages(inquiry_id, created_at);

CREATE TABLE IF NOT EXISTS message_files (       -- files attached to a thread; the bytes live in private file storage
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    inquiry_id INTEGER NOT NULL REFERENCES inquiries(id),
    message_id INTEGER REFERENCES messages(id),
    uploader_id INTEGER NOT NULL REFERENCES users(id),
    name TEXT NOT NULL,
    bytes INTEGER NOT NULL,
    object_key TEXT NOT NULL UNIQUE,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_message_files_inquiry ON message_files(inquiry_id);

CREATE TABLE IF NOT EXISTS login_codes (         -- emailed codes for two-step login
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    purpose TEXT NOT NULL,                       -- login | enable
    code_hash TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_login_codes_user ON login_codes(user_id, purpose);

CREATE TABLE IF NOT EXISTS watchlist (
    user_id INTEGER NOT NULL REFERENCES users(id),
    listing_id INTEGER NOT NULL REFERENCES listings(id),
    created_at INTEGER NOT NULL,
    last_price INTEGER,                      -- asking price the buyer last saw or was told about
    PRIMARY KEY (user_id, listing_id)
);
CREATE INDEX IF NOT EXISTS idx_watchlist_listing ON watchlist(listing_id);

-- Phase 1 sellers: who asked to hear when Featured opens (one row per listing)
CREATE TABLE IF NOT EXISTS feature_interest (
    listing_id INTEGER PRIMARY KEY REFERENCES listings(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    created_at INTEGER NOT NULL
);

-- Phase 1 founders: people who asked for a valuation by email (a lead). token reopens the valuation at /v/<token>/
CREATE TABLE IF NOT EXISTS valuation_leads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL,
    tool TEXT NOT NULL,
    inputs_json TEXT NOT NULL,
    token TEXT NOT NULL UNIQUE,
    consent INTEGER NOT NULL DEFAULT 1,
    unsubscribed INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_valuation_leads_email ON valuation_leads(email);

-- Phase 1 import: "We'll write your listing for you". status: new -> drafted -> sent -> done
CREATE TABLE IF NOT EXISTS concierge_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    email TEXT NOT NULL,
    website_url TEXT NOT NULL,
    asking_price INTEGER,
    monthly_revenue INTEGER,
    monthly_profit INTEGER,
    note TEXT,
    status TEXT NOT NULL DEFAULT 'new',
    listing_id INTEGER,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_concierge_status ON concierge_requests(status, created_at);

-- Phase 1 founders: launch-offer reminder emails, one row per user per reminder (claimed before sending)
CREATE TABLE IF NOT EXISTS offer_reminders (
    user_id INTEGER NOT NULL REFERENCES users(id),
    days INTEGER NOT NULL,                   -- 30, 7 or 1 days before the offer ends
    created_at INTEGER NOT NULL,
    PRIMARY KEY (user_id, days)
);

-- Phase 1 nurture: follow-up emails to valuation leads, one row per email address per step (3 or 10 days),
-- inserted before sending so two workers never both send it
CREATE TABLE IF NOT EXISTS lead_followups (
    email TEXT NOT NULL,
    step INTEGER NOT NULL,                   -- 3 or 10 (days after the first valuation email)
    lead_id INTEGER NOT NULL,
    created_at INTEGER NOT NULL,
    PRIMARY KEY (email, step)
);

-- Weekly seller email: one row per seller per week, inserted before sending so two workers never both send
CREATE TABLE IF NOT EXISTS seller_digest_sent (
    seller_id INTEGER NOT NULL REFERENCES users(id),
    week TEXT NOT NULL,                      -- the Monday (Pakistan time), YYYY-MM-DD
    created_at INTEGER NOT NULL,
    PRIMARY KEY (seller_id, week)
);

CREATE TABLE IF NOT EXISTS listing_views (       -- one row per listing per UTC day, for seller analytics
    listing_id INTEGER NOT NULL REFERENCES listings(id),
    day TEXT NOT NULL,                       -- YYYY-MM-DD
    views INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (listing_id, day)
);

CREATE TABLE IF NOT EXISTS saved_searches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    category TEXT,                           -- NULL = every category
    price_max INTEGER,
    profit_min INTEGER,
    age_min REAL,
    model TEXT,
    verified INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_saved_searches_user ON saved_searches(user_id);

CREATE TABLE IF NOT EXISTS activity_log (        -- who did what: sign-ins, password changes, admin actions
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at INTEGER NOT NULL,
    user_id INTEGER,
    user_email TEXT,
    ip TEXT,
    action TEXT NOT NULL,
    target TEXT,
    detail TEXT
);
CREATE INDEX IF NOT EXISTS idx_activity_at ON activity_log(at);

CREATE TABLE IF NOT EXISTS content_approvals (   -- admin decision on a held page (files stay in the repository)
    path TEXT PRIMARY KEY,
    decision TEXT NOT NULL,                      -- approved | rejected
    decided_at INTEGER NOT NULL,
    decided_by TEXT
);

CREATE TABLE IF NOT EXISTS rate_hits (           -- shared by all server workers: rate limits and lockouts
    bucket TEXT NOT NULL,
    k TEXT NOT NULL,
    ts INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS rate_hits_lookup ON rate_hits(bucket, k, ts);

CREATE TABLE IF NOT EXISTS agent_decisions (     -- Naveed's Approve / Reject on agent proposals (Admin → Agents)
    id TEXT PRIMARY KEY,
    decision TEXT NOT NULL,
    decided_by TEXT,
    decided_at INTEGER NOT NULL,
    title TEXT
);

CREATE TABLE IF NOT EXISTS agent_state (         -- small switches for the agent team, e.g. paused
    key TEXT PRIMARY KEY,
    value TEXT,
    updated_at INTEGER
);

CREATE TABLE IF NOT EXISTS seo_alerts (          -- one "daily SEO run missed" email per day
    day TEXT PRIMARY KEY,
    sent_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS indexnow_pings (      -- pages already announced to Bing and other IndexNow engines
    path TEXT PRIMARY KEY,
    pinged_at INTEGER NOT NULL,
    status TEXT
);

CREATE TABLE IF NOT EXISTS live_checks (         -- the website opening its own new pages and images after release
    path TEXT PRIMARY KEY,
    checked_at INTEGER NOT NULL,
    ok INTEGER NOT NULL,
    detail TEXT
);

CREATE TABLE IF NOT EXISTS gsc_daily (           -- permanent ranking history from Search Console, one row per day and combination
    date TEXT NOT NULL,
    query TEXT NOT NULL,
    page TEXT NOT NULL,
    country TEXT NOT NULL,
    device TEXT NOT NULL,
    clicks REAL NOT NULL DEFAULT 0,
    impressions REAL NOT NULL DEFAULT 0,
    ctr REAL NOT NULL DEFAULT 0,
    position REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (date, query, page, country, device)
);
CREATE INDEX IF NOT EXISTS idx_gsc_daily_query ON gsc_daily(query);

CREATE TABLE IF NOT EXISTS gsc_fetch_log (        -- one row per day the website fetched Search Console
    day TEXT PRIMARY KEY,
    ok INTEGER NOT NULL,
    detail TEXT
);

CREATE TABLE IF NOT EXISTS rank_reviews (         -- Monday and Thursday ranking review written by the website from the data
    day TEXT PRIMARY KEY,
    summary TEXT NOT NULL,
    lines TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS rank_events (          -- achievements and notable changes, recorded once each
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    found_on TEXT NOT NULL,
    kind TEXT NOT NULL,
    query TEXT NOT NULL DEFAULT '',
    page TEXT NOT NULL DEFAULT '',
    before TEXT,
    after TEXT,
    period TEXT,
    UNIQUE (kind, query, page)
);

CREATE TABLE IF NOT EXISTS rank_actions (         -- diagnosis log and action plan, generated from the data by fixed rules
    id TEXT PRIMARY KEY,
    found_on TEXT NOT NULL,
    kind TEXT NOT NULL,
    query TEXT NOT NULL DEFAULT '',
    page TEXT NOT NULL DEFAULT '',
    evidence TEXT NOT NULL,
    explanation TEXT NOT NULL,
    confidence TEXT NOT NULL,
    priority TEXT NOT NULL,
    fix TEXT NOT NULL,
    metric TEXT NOT NULL,
    baseline TEXT,
    recheck_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',          -- open | done | dismissed
    status_note TEXT,
    result TEXT
);

CREATE TABLE IF NOT EXISTS gsc_rows (            -- figures fetched from Google Search Console
    kind TEXT NOT NULL,                          -- day | query | page | status
    key TEXT NOT NULL,
    clicks REAL NOT NULL DEFAULT 0,
    impressions REAL NOT NULL DEFAULT 0,
    ctr REAL NOT NULL DEFAULT 0,
    position REAL NOT NULL DEFAULT 0,
    extra TEXT,
    PRIMARY KEY (kind, key)
);

CREATE TABLE IF NOT EXISTS error_log (           -- one row per distinct server error, with a counter
    fingerprint TEXT PRIMARY KEY,
    first_at INTEGER NOT NULL,
    last_at INTEGER NOT NULL,
    count INTEGER NOT NULL DEFAULT 1,
    method TEXT,
    path TEXT,
    error_type TEXT,
    message TEXT,
    traceback TEXT,
    notified_at INTEGER
);

CREATE TABLE IF NOT EXISTS password_resets (
    token_hash TEXT PRIMARY KEY,           -- SHA-256 of the emailed token; the token itself is never stored
    user_id INTEGER NOT NULL REFERENCES users(id),
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    used_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_password_resets_user ON password_resets(user_id, created_at);

CREATE TABLE IF NOT EXISTS backups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    object_key TEXT NOT NULL,
    kind TEXT NOT NULL,                     -- scheduled | manual
    status TEXT NOT NULL,                   -- ok | failed | pruned
    bytes INTEGER NOT NULL DEFAULT 0,
    db_bytes INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    created_at INTEGER NOT NULL,
    finished_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_backups_created ON backups(created_at);
CREATE TABLE IF NOT EXISTS backup_claims (slot TEXT PRIMARY KEY, claimed_at INTEGER NOT NULL);

CREATE TABLE IF NOT EXISTS seo_audit_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at INTEGER NOT NULL,
    finished_at INTEGER,
    pages INTEGER,
    critical INTEGER,
    warnings INTEGER,
    summary_json TEXT
);
CREATE TABLE IF NOT EXISTS seo_audit_pages (
    run_id INTEGER NOT NULL,
    path TEXT NOT NULL,
    status INTEGER,
    title TEXT,
    description TEXT,
    canonical TEXT,
    robots TEXT,
    h1_count INTEGER,
    words INTEGER,
    inbound INTEGER,
    score INTEGER,
    issues_json TEXT,
    schema_types TEXT,
    render_ms REAL,
    bytes INTEGER,
    PRIMARY KEY (run_id, path)
);

CREATE TABLE IF NOT EXISTS stripe_events (
    id TEXT PRIMARY KEY,
    type TEXT,
    received_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS weekly_digest (       -- one row per user per week: claimed before sending, so no one is emailed twice
    user_id INTEGER NOT NULL REFERENCES users(id),
    week TEXT NOT NULL,                      -- the Monday (Pakistan time) as YYYY-MM-DD
    claimed_at INTEGER NOT NULL,
    sent INTEGER NOT NULL DEFAULT 0,         -- 1 when an email went out, 0 when there was nothing to report
    PRIMARY KEY (user_id, week)
);

CREATE TABLE IF NOT EXISTS held_inquiries (      -- a buyer's message kept until they confirm their email, then sent on as a real inquiry
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    listing_id INTEGER NOT NULL REFERENCES listings(id),
    buyer_id INTEGER NOT NULL REFERENCES users(id),
    message TEXT NOT NULL,
    budget TEXT,
    bought_before TEXT,
    created_at INTEGER NOT NULL,
    released_at INTEGER,                     -- set once, by one UPDATE, when it is sent to the seller
    UNIQUE (listing_id, buyer_id)
);

CREATE TABLE IF NOT EXISTS listing_price_drops ( -- asking-price cuts on public listings, for the weekly buyer email
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    listing_id INTEGER NOT NULL REFERENCES listings(id),
    old_price INTEGER NOT NULL,
    new_price INTEGER NOT NULL,
    changed_at INTEGER NOT NULL,
    UNIQUE (listing_id, old_price, new_price)
);
CREATE INDEX IF NOT EXISTS idx_price_drops_time ON listing_price_drops(changed_at);

CREATE TABLE IF NOT EXISTS brokers (             -- broker and agency accounts: one row per user who applied
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL UNIQUE REFERENCES users(id),
    firm_name TEXT NOT NULL,
    slug TEXT NOT NULL UNIQUE,                    -- public page: /brokers/<slug>/
    website TEXT,
    contact_name TEXT,
    contact_email TEXT,                           -- private: admins only
    business_count INTEGER,                       -- how many businesses they say they have for sale
    note TEXT,
    status TEXT NOT NULL DEFAULT 'pending',       -- pending | approved | rejected
    decision_note TEXT,
    created_at INTEGER NOT NULL,
    decided_at INTEGER
);

CREATE TABLE IF NOT EXISTS broker_uploads (      -- one CSV upload: kept as a preview until the broker confirms it
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    filename TEXT,
    rows_json TEXT NOT NULL,                      -- the rows as uploaded (list of dicts)
    total_rows INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'preview',       -- preview | confirmed
    created_count INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL,
    confirmed_at INTEGER
);
"""


def now():
    return int(time.time())


def get_db():
    if "db" not in g:
        path = current_app.config["DATABASE_PATH"]
        if path != ":memory:":
            os.makedirs(os.path.dirname(path), exist_ok=True)
        conn = sqlite3.connect(path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        g.db = conn
    return g.db


def close_db(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def build_schema(path):
    """An empty database with the current tables (used by the self-repair)."""
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    _migrate(conn)
    conn.commit()
    conn.close()


def repair(app):
    """Check the database file and repair it if damaged (see dbrepair.py)."""
    from . import dbrepair
    path = app.config["DATABASE_PATH"]

    def last_backup():
        with app.app_context():
            from . import backup
            if not backup.configured():
                return None
            store = backup.client()
            keys = sorted(k for k, _, _ in store.list(backup.PREFIX) if k.endswith(".db.gz"))
            for key in reversed(keys):          # newest first; skip any that don't pass
                tmp = path + ".lastbackup"
                with open(tmp, "wb") as fh:
                    fh.write(backup.fetch(key, store))
                c = sqlite3.connect(tmp)
                ok = c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                c.close()
                if ok:
                    return tmp
            return None

    return dbrepair.repair_if_needed(path, build_schema, last_backup)


def init_db(app):
    # In production the check runs once in the gunicorn master before workers start (gunicorn.conf.py),
    # because a worker that is busy for more than 60 seconds while loading gets restarted.
    if not os.environ.get("VQ_DB_CHECKED"):
        result = repair(app)
        if result:
            app.config["DB_REPAIR_RESULT"] = result
    with app.app_context():
        db = get_db()
        db.executescript(SCHEMA)
        _migrate(db)
        db.commit()


# Columns added after launch: (table, column, definition). Applied once, in order.
MIGRATIONS = [
    ("listings", "featured_subscription_id", "TEXT"),
    ("users", "session_version", "INTEGER NOT NULL DEFAULT 0"),
    ("listings", "verification_requested_at", "INTEGER"),
    ("listings", "verification_request_type", "TEXT"),
    ("listings", "verification_request_note", "TEXT"),
    ("listings", "ownership_verified_at", "INTEGER"),
    ("listings", "ownership_method", "TEXT"),
    ("listings", "ownership_host", "TEXT"),
    ("users", "twofa_enabled", "INTEGER NOT NULL DEFAULT 0"),
    # Fuller seller form (Nov 2026): who runs it, contact, revenue by segment, monthly cost breakdown.
    ("listings", "presence", "TEXT"),            # online | physical | both
    ("listings", "contact_email", "TEXT"),       # private: VALUERAQ only, never shown on the listing
    ("listings", "contact_phone", "TEXT"),       # private
    ("listings", "revenue_segments", "TEXT"),    # JSON [{"name": str, "amount": int}]
    ("listings", "expenses", "TEXT"),            # JSON {key: int} monthly averages
    ("listings", "roas", "REAL"),
    ("listings", "owner_hours", "INTEGER"),      # hours a week the owner works on it
    ("listings", "info_missing_since", "INTEGER"),
    ("listings", "info_reminders", "INTEGER NOT NULL DEFAULT 0"),
    ("listings", "info_reminded_at", "INTEGER"),
    # Accounts must confirm their email before listing or messaging; accounts that existed before count as confirmed.
    ("users", "email_verified_at", "INTEGER"),
    # Set when the seller pressed Submit but the listing is only waiting for them to confirm their email.
    ("listings", "submit_on_verify", "INTEGER"),
    # Pro first look (Dec 2026): when the saved-search alerts for buyers without Pro were sent.
    ("listings", "public_alert_at", "INTEGER"),
    # Weekly seller email (Dec 2026): 1 once the seller unsubscribes with the link in the email.
    ("users", "digest_optout", "INTEGER NOT NULL DEFAULT 0"),
    # Buyer messages (Dec 2026): optional buyer details and seller reminders (held messages have their own table).
    ("inquiries", "budget", "TEXT"),
    ("inquiries", "bought_before", "TEXT"),                 # yes | no | NULL
    ("inquiries", "remind24_at", "INTEGER"),                # seller reminder at 24 hours, claimed once
    ("inquiries", "remind72_at", "INTEGER"),                # seller reminder at 72 hours, claimed once
    ("users", "weekly_opt_out", "INTEGER NOT NULL DEFAULT 0"),
    # Founders (Dec 2026): 1 once the person stops the launch-offer reminder emails.
    ("users", "offer_optout", "INTEGER NOT NULL DEFAULT 0"),
    # Brokers (Dec 2026): 1 once the person has applied as a broker or agency (the brokers table holds the decision);
    # listings made by one bulk upload share an upload id.
    ("users", "is_broker", "INTEGER NOT NULL DEFAULT 0"),
    ("listings", "upload_id", "INTEGER"),
]
BACKFILL = {("users", "email_verified_at"): "UPDATE users SET email_verified_at=created_at",
            ("listings", "public_alert_at"): "UPDATE listings SET public_alert_at=published_at WHERE published_at IS NOT NULL"}


def _migrate(db):
    for table, col, decl in MIGRATIONS:
        have = {r[1] for r in db.execute(f"PRAGMA table_info({table})").fetchall()}
        if col not in have:
            db.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
            if (table, col) in BACKFILL:
                db.execute(BACKFILL[(table, col)])


def query(sql, args=(), one=False):
    cur = get_db().execute(sql, args)
    rows = cur.fetchall()
    cur.close()
    return (rows[0] if rows else None) if one else rows


def execute(sql, args=()):
    db = get_db()
    cur = db.execute(sql, args)
    db.commit()
    return cur.lastrowid
