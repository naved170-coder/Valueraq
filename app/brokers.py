"""Broker and agency accounts: applications, the public broker page, and the CSV bulk upload checks.

A broker lists clients' businesses. VALUERAQ takes no commission. Every listing is still reviewed before it goes
live, and buyers still message through the site (the messages go to the broker's account)."""
import csv
import io
import json
import re

from . import catalog, db, marketplace as M

MAX_ROWS = 200
MAX_BYTES = 1024 * 1024
UPLOADS_PER_DAY = 5
MAX_CELL = 6000

# CSV column -> the sell form field it fills. The first seven are required.
CORE_COLUMNS = ["category", "title", "description", "asking_price", "monthly_revenue", "monthly_profit", "age_years"]
OPTIONAL_COLUMNS = ["website_url", "monthly_costs", "owner_hours", "monthly_visits", "monetization_notes",
                    "contact_phone"]
COLUMNS = CORE_COLUMNS + OPTIONAL_COLUMNS
COLUMN_HELP = {
    "category": "One of: " + ", ".join(c["slug"] for c in catalog.CATEGORIES),
    "title": "At least 12 characters. No links.",
    "description": "At least 40 words in your own words. Keep client names and contact details out.",
    "asking_price": "US dollars, a whole number.",
    "monthly_revenue": "US dollars a month.",
    "monthly_profit": "US dollars a month. Can be negative.",
    "age_years": "How old the business is, for example 2.5.",
    "website_url": "Optional. Private. Starts with https://",
    "monthly_costs": "Optional. Total monthly costs in dollars.",
    "owner_hours": "Optional. Hours a week the owner works on it.",
    "monthly_visits": "Optional. Website or app visits a month.",
    "monetization_notes": "Optional. How it earns, in a few words (80 characters at most).",
    "contact_phone": "Optional. Private. The owner's phone with country code, for our reviewers only.",
}


# ---------------------------------------------------------------- accounts
def get(user_id):
    return db.query("SELECT * FROM brokers WHERE user_id=?", (user_id,), one=True)


def approved(user):
    """The approved broker row for this user, or None."""
    if not user:
        return None
    b = get(user["id"])
    return b if b and b["status"] == "approved" else None


def by_slug(slug):
    return db.query("SELECT * FROM brokers WHERE slug=? AND status='approved'", (slug,), one=True)


def for_listing(l):
    """The approved broker behind a listing, or None."""
    return approved({"id": l["seller_id"]})


def _unique_slug(firm):
    base = M.slugify(firm, 50)
    slug, n = base, 2
    while db.query("SELECT 1 FROM brokers WHERE slug=?", (slug,), one=True):
        slug = f"{base}-{n}"
        n += 1
    return slug


def clean_website(raw):
    w = (raw or "").strip()
    if not w:
        return None, "Enter your firm's website."
    if not re.match(r"^https?://", w, re.I):
        w = "https://" + w
    if re.search(r"\s", w) or "." not in w.split("//", 1)[1] or len(w) > 200:
        return None, "Enter a website address like https://yourfirm.com"
    return w, None


def read_application(form):
    """(values, errors) for the application form."""
    errors = {}
    firm = (form.get("firm_name") or "").strip()
    if len(firm) < 2 or len(firm) > 120:
        errors["firm_name"] = "Enter your firm's name."
    website, werr = clean_website(form.get("website"))
    if werr:
        errors["website"] = werr
    contact = (form.get("contact_name") or "").strip()
    if len(contact) < 2 or len(contact) > 120:
        errors["contact_name"] = "Enter the name of the person we should write to."
    email = (form.get("email") or "").strip().lower()
    if "@" not in email or "." not in email.split("@")[-1] or len(email) > 200:
        errors["email"] = "Enter a valid email address."
    count = (form.get("business_count") or "").strip()
    try:
        n = int(count)
        if n < 0 or n > 100000:
            raise ValueError
    except ValueError:
        n = None
        errors["business_count"] = "Enter a whole number, for example 12."
    note = (form.get("note") or "").strip()[:1000]
    return dict(firm_name=firm, website=website, contact_name=contact, email=email, business_count=n, note=note), errors


def apply(user, v):
    """Create or refresh the application and mark the account as a broker (pending). Returns the row."""
    t = db.now()
    cur = get(user["id"])
    if cur:
        db.execute("UPDATE brokers SET firm_name=?, website=?, contact_name=?, contact_email=?, business_count=?, "
                   "note=?, status='pending', decision_note=NULL, decided_at=NULL WHERE id=?",
                   (v["firm_name"], v["website"], v["contact_name"], v["email"], v["business_count"], v["note"],
                    cur["id"]))
    else:
        db.execute("INSERT INTO brokers(user_id, firm_name, slug, website, contact_name, contact_email, "
                   "business_count, note, status, created_at) VALUES (?,?,?,?,?,?,?,?,'pending',?)",
                   (user["id"], v["firm_name"], _unique_slug(v["firm_name"]), v["website"], v["contact_name"],
                    v["email"], v["business_count"], v["note"], t))
    db.execute("UPDATE users SET is_broker=1 WHERE id=?", (user["id"],))
    return get(user["id"])


def decide(broker_id, status, note=None):
    """Approve or reject. Returns (row, changed): changed is False when it already had that decision."""
    assert status in ("approved", "rejected")
    conn = db.get_db()
    cur = conn.execute("UPDATE brokers SET status=?, decision_note=?, decided_at=? WHERE id=? AND status!=?",
                       (status, note, db.now(), broker_id, status))
    conn.commit()
    return db.query("SELECT * FROM brokers WHERE id=?", (broker_id,), one=True), bool(cur.rowcount)


def live_listings(broker):
    return db.query("SELECT * FROM listings WHERE seller_id=? AND status='published' AND is_test=0"
                    + M.public_filter() + " ORDER BY is_featured DESC, published_at DESC, id DESC LIMIT 200",
                    (broker["user_id"],))


def live_count(broker):
    return db.query("SELECT COUNT(*) n FROM listings WHERE seller_id=? AND status='published' AND is_test=0",
                    (broker["user_id"],), one=True)["n"]


# ---------------------------------------------------------------- CSV
def template_csv():
    out = io.StringIO()
    csv.writer(out).writerow(COLUMNS)
    return out.getvalue()


def safe_cell(v):
    """A spreadsheet must never run a cell as a formula: prefix the dangerous ones with an apostrophe."""
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def _header(h):
    return re.sub(r"[^a-z0-9]+", "_", (h or "").strip().lower()).strip("_")


class CsvError(Exception):
    pass


def parse_csv(raw):
    """Bytes -> list of row dicts keyed by our column names. Raises CsvError with a plain message."""
    if len(raw) > MAX_BYTES:
        raise CsvError("The file is bigger than 1 MB. Split it into smaller files.")
    if not raw.strip():
        raise CsvError("The file is empty.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    if "\x00" in text:
        raise CsvError("This does not look like a CSV file. Save your sheet as CSV and try again.")
    first = text.splitlines()[0] if text.strip() else ""
    delim = ";" if first.count(";") > first.count(",") else "\t" if first.count("\t") > first.count(",") else ","
    dialect = csv.excel
    dialect = type("D", (csv.excel,), {"delimiter": delim})
    reader = csv.reader(io.StringIO(text), dialect)
    try:
        head = next(reader)
    except (StopIteration, csv.Error):
        raise CsvError("The file is empty.")
    cols = [_header(h) for h in head]
    missing = [c for c in CORE_COLUMNS if c not in cols]
    if missing:
        raise CsvError("The file is missing these columns: " + ", ".join(missing)
                       + ". Download the template and use its first row as your header.")
    rows = []
    try:
        for rec in reader:
            if not any((c or "").strip() for c in rec):
                continue
            if len(rows) >= MAX_ROWS:
                raise CsvError(f"The file has more than {MAX_ROWS} rows. Split it into files of {MAX_ROWS} or fewer.")
            d = {}
            for i, c in enumerate(cols):
                if c in COLUMNS and i < len(rec):
                    d[c] = rec[i].strip()[:MAX_CELL]
            rows.append(d)
    except csv.Error:
        raise CsvError("We could not read this file as a CSV. Save your sheet as CSV and try again.")
    if not rows:
        raise CsvError("The file has a header but no rows.")
    return rows


def row_form(row):
    """CSV row -> the field names the sell form uses."""
    f = {k: row.get(k, "") for k in CORE_COLUMNS + ["website_url", "owner_hours", "contact_phone"]}
    f["costs_total"] = row.get("monthly_costs", "")
    f["monthly_traffic"] = row.get("monthly_visits", "")
    f["category"] = (f["category"] or "").strip().lower()
    f["presence"] = "online"      # every category here is a digital business
    return f


def monetization(category, text):
    """(business_model, error). A known model name is matched ignoring case; other short text is kept as written."""
    text = (text or "").strip()
    if not text:
        return None, None
    for m in catalog.BUSINESS_MODELS.get(category, []):
        if m.lower() == text.lower():
            return m, None
    if len(text) > 80:
        return None, "Keep the monetization notes under 80 characters."
    return text, None
