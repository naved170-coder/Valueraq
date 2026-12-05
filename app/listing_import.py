"""Phase 1 import: read the text of a listing a seller already has somewhere else and pull out what we can.

Pure Python. No network, no AI, no fetching of web pages. Regular expressions only.
Everything found is only a suggestion: the seller checks every figure before the listing is sent.

    parse(text)            -> dict of the fields it found (only found ones are present)
    merge(existing, found) -> (new_data, filled_names): fills blanks, never overwrites what was typed
"""
import datetime
import re

MAX_TEXT = 20000
FIELD_NAMES = ("title", "category", "asking_price", "monthly_revenue", "monthly_profit", "age_years", "description")

# Lines that are page furniture, not part of a listing.
JUNK_LINE = re.compile(
    r"^\W*(?:add to |remove from )?(?:my )?(?:watch ?list(?:ed)?|favou?rites?|saved?)(?:\s*\(?\d*\)?)?\W*$"
    r"|^\W*(?:contact|message|email|ask|chat with|call)(?: the)?(?: seller| owner| broker)\W*$"
    r"|^\W*(?:make an offer|place (?:a )?bid|buy (?:it )?now|view all bids|share(?: this listing)?|report(?: this)?(?: listing)?|print|"
    r"back to (?:results|listings|search)|sign in|log ?in|sign ?up|register|follow|like|tweet|pin it|copy link|"
    r"learn more|read more|show more|see more|view more|skip to content|menu|home|login or register to (?:bid|offer))\W*$"
    r"|^\W*(?:listing|ref(?:erence)?|item)\s*(?:id|no\.?|number|#)\s*:?\s*#?[\w-]*\W*$"
    r"|^\W*\d+\s+(?:views?|watchers?|watching|bids?|offers?)\W*$"
    r"|^\W*(?:views?|watchers?|bids?|offers?|days left|time left)\s*:?\s*\d*\W*$", re.I)

# --- money -------------------------------------------------------------------------------------------------
_NUM = r"\d[\d,]*(?:\.\d+)?"
_SUF = r"(?:million|thousand|mm|k|m)(?![a-z])"
MONEY_RE = re.compile(
    rf"(?<![\w.,])(?:(?:USD|US\$|\$)\s?(?P<a>{_NUM})\s?(?P<s1>{_SUF})?|(?P<b>{_NUM})\s?(?P<s2>{_SUF}))", re.I)
_SUFFIX = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mm": 1e6, "million": 1e6}

YEARLY_RE = re.compile(r"per\s+(?:year|annum)|/\s?(?:yr|year)\b|\byearly\b|\bannual(?:ly)?\b|\ba year\b|\bp\.?a\.?\b|\bttm\b|"
                       r"last\s+12\s+months|trailing\s+12|\bper\s+yr\b|\bevery year\b|\bfy\d*\b", re.I)
MONTHLY_RE = re.compile(r"per\s+month|/\s?(?:mo|month|mth)\b|\bmonthly\b|\ba month\b|\beach month\b|\bp/m\b|\bpcm\b|"
                        r"\bper\s+mo\b|\bmonth\b|\bmo\b", re.I)

ASKING_KW = re.compile(r"asking|sale price|selling price|listing price|list price|listed (?:for|at)|buy it now|buy now|"
                       r"\bprice\b|for sale (?:at|for)|selling (?:for|at)|offers? (?:over|from|above)|\bbin\b", re.I)
PROFIT_KW = re.compile(r"net profit|profit|net income|earnings|\bsde\b|ebitda|take[- ]home|net revenue after|\bnet\b", re.I)
REVENUE_KW = re.compile(r"revenue|gross|sales|turnover|income|\bmrr\b|\barr\b|\btakings\b", re.I)
ASKING_SKIP = re.compile(r"average|avg|\baov\b|order|customer|plan|subscription|per user|product|ad spend|cost", re.I)

# --- age ---------------------------------------------------------------------------------------------------
YEAR_EST_RE = re.compile(r"(?:established|founded|launched|started|created|since|est\.?|begun|began|online since)\s*(?:in|on)?\s*:?\s*"
                         r"(?:[a-z]{3,9}\.?,?\s+)?(?:\d{1,2}(?:st|nd|rd|th)?,?\s+)?((?:19|20)\d\d)\b", re.I)
AGE_OLD_RE = re.compile(r"(\d+(?:\.\d+)?)\+?[\s-]*(years?|yrs?|months?)[\s-]*old\b", re.I)
AGE_LABEL_RE = re.compile(
    r"(?:\bage\b|established|founded|launched|started|running|operating|operated|in business|online for|"
    r"been (?:running|online|live|operating))\D{0,25}?(\d+(?:\.\d+)?)\+?\s*(years?|yrs?|months?)"
    r"(?:\s*(?:and\s*|,\s*)?(\d+)\s*months?)?", re.I)
AGE_AGO_RE = re.compile(r"(?:established|founded|launched|started|created)\D{0,12}?(\d+(?:\.\d+)?)\s*(years?|yrs?|months?)\s+ago", re.I)

# --- category ---------------------------------------------------------------------------------------------
CATEGORY_WORDS = [
    ("saas", [r"saas", r"software as a service", r"\bmrr\b", r"b2b software", r"subscription software",
              r"web app", r"churn", r"\barr\b"]),
    ("ecommerce", [r"e-?commerce", r"shopify", r"amazon fba", r"\bfba\b", r"amazon seller", r"dropship\w*",
                   r"woocommerce", r"online store", r"\betsy\b", r"print on demand", r"\bamazon\b", r"\bstore\b"]),
    ("newsletters", [r"newsletter", r"substack", r"beehiiv", r"open rate", r"email subscribers"]),
    ("apps", [r"mobile app", r"ios app", r"android app", r"app store", r"google play", r"\bapp\b", r"\bapps\b"]),
    ("ai-businesses", [r"\bai\b", r"artificial intelligence", r"chatgpt", r"\bgpt\b", r"openai", r"\bllm\b",
                       r"machine learning", r"ai-powered", r"ai-driven"]),
    ("websites", [r"adsense", r"mediavine", r"ezoic", r"affiliate", r"\bblog\b", r"content site", r"niche site",
                  r"\bseo\b", r"display ads", r"amazon associates", r"\bwebsite\b", r"\bwebsites\b", r"\bdomain\b"]),
]
_STRONG = {"saas", "shopify", "newsletter", "substack", "adsense", "mediavine", "chatgpt", "openai", "dropship"}

TITLE_LINE_RE = re.compile(r"^\s*(?:listing\s+)?(?:title|headline|business name|name)\s*[:\-]\s*(.+)$", re.I)


def _to_number(raw, suffix):
    n = float(raw.replace(",", ""))
    if suffix:
        n *= _SUFFIX[suffix.lower()]
    return n


def _clean_lines(text):
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n").replace(" ", " ")[:MAX_TEXT]
    out = []
    for ln in text.split("\n"):
        ln = re.sub(r"[ \t]+", " ", ln).strip()
        if ln and JUNK_LINE.match(ln):
            continue
        out.append(ln)
    return out


def _find_money(lines):
    """Look at every money amount with the words just before and after it. Returns the first of each kind."""
    found = {}
    for line in lines:
        ms = list(MONEY_RE.finditer(line))
        for i, m in enumerate(ms):
            prev_end = ms[i - 1].end() if i else 0
            next_start = ms[i + 1].start() if i + 1 < len(ms) else len(line)
            before = re.split(r"[.;|]\s", line[prev_end:m.start()][-45:])[-1]
            after = re.split(r"[.;|](?:\s|$)|,\s", line[m.end():min(next_start, m.end() + 28)])[0]
            try:
                n = _to_number(m.group("a") or m.group("b"), m.group("s1") or m.group("s2"))
            except (ValueError, KeyError):
                continue
            if n <= 0:
                continue
            kind = _kind(before, after)
            if not kind:
                continue
            period = _period(before, after, line)
            if kind == "asking":
                if re.match(r"\s*(?:/|per\s|a\s|each\s)\s*(?:mo|month|mth|yr|year)", after, re.I):
                    continue          # "$29/mo" is a product price, not the asking price
                found.setdefault("asking_price", int(round(n)))
            else:
                if period is None:
                    found.setdefault("_ambiguous_" + kind, n)
                    continue
                if period == "yearly":
                    n = n / 12
                found.setdefault("monthly_revenue" if kind == "revenue" else "monthly_profit", int(round(n)))
    return found


def _last_kw(rx, s):
    pos = -1
    for m in rx.finditer(s):
        pos = m.end()
    return pos


def _kind(before, after):
    """asking / profit / revenue, from the closest label before the amount, else the first label after it."""
    b = before.lower()
    pos = {"asking": _last_kw(ASKING_KW, b), "profit": _last_kw(PROFIT_KW, b), "revenue": _last_kw(REVENUE_KW, b)}
    # "net revenue" and "gross profit" style labels: profit words win over revenue words at the same place
    best = max(pos, key=lambda k: pos[k])
    if pos[best] >= 0:
        if best == "asking" and ASKING_SKIP.search(b[max(0, pos[best] - 30):]):
            return None
        if best == "profit" and "margin" in b[pos[best]:]:
            return None
        return best
    a = after.lower()
    firsts = {}
    for k, rx in (("profit", PROFIT_KW), ("revenue", REVENUE_KW), ("asking", ASKING_KW)):
        m = rx.search(a)
        if m:
            firsts[k] = m.start()
    if firsts:
        k = min(firsts, key=lambda x: firsts[x])
        if k == "profit" and "margin" in a:
            return None
        return k
    return None


def _period(before, after, line):
    for seg in (after, before):
        y, mo = YEARLY_RE.search(seg), MONTHLY_RE.search(seg)
        if y and mo:
            return "yearly" if y.start() <= mo.start() else "monthly"
        if y:
            return "yearly"
        if mo:
            return "monthly"
    return None


def _default_period(text):
    """When the text talks only about monthly or only about yearly figures, that is the default for bare amounts."""
    y, m = bool(YEARLY_RE.search(text)), bool(MONTHLY_RE.search(text))
    return "monthly" if m and not y else "yearly" if y and not m else None


def _age(text, today):
    m = YEAR_EST_RE.search(text)
    if m:
        years = today.year - int(m.group(1))
        if 0 < years <= 60:
            return float(years)
    m = AGE_AGO_RE.search(text)
    if m:
        return _years(m.group(1), m.group(2), None)
    m = AGE_OLD_RE.search(text) or AGE_LABEL_RE.search(text)
    if m:
        return _years(m.group(1), m.group(2), m.group(3) if m.lastindex and m.lastindex >= 3 else None)
    return None


def _years(num, unit, extra_months):
    n = float(num)
    if unit.lower().startswith("m"):
        n = n / 12
    if extra_months:
        n += int(extra_months) / 12
    n = round(n, 1)
    return n if 0 < n <= 60 else None


def guess_category(text, title=None):
    """The best matching marketplace category slug, or None when nothing in the text points to one."""
    scores = {}
    for slug, words in CATEGORY_WORDS:
        s = 0
        for w in words:
            rx = re.compile(w, re.I)
            hits = len(rx.findall(text))
            if hits:
                s += min(hits, 3) * (2 if any(x in w for x in _STRONG) else 1)
            if title and rx.search(title):
                s += 3
        scores[slug] = s
    order = [slug for slug, _ in CATEGORY_WORDS]
    best = max(order, key=lambda k: (scores[k], -order.index(k)))
    return best if scores[best] > 0 else None


def guess_category_from_url(url, note=""):
    """Category from a website address and a short note (used for concierge requests)."""
    blob = f"{url or ''} {note or ''}"
    host = re.sub(r"^https?://", "", (url or "").lower()).split("/")[0]
    if re.search(r"\.(app|ai)$", host):
        return "apps" if host.endswith(".app") else "ai-businesses"
    return guess_category(blob.replace(".", " ").replace("-", " ").replace("/", " "))


def parse(text, today=None):
    """Read pasted listing text. Returns a dict with only the fields that were found:
    title, category, asking_price, monthly_revenue, monthly_profit, age_years, description."""
    today = today or datetime.date.today()
    lines = _clean_lines(text)
    if not any(lines):
        return {}
    body = "\n".join(lines)
    out = {}

    title, drop = None, None
    for i, ln in enumerate(lines):
        m = TITLE_LINE_RE.match(ln)
        if m and m.group(1).strip():
            title, drop = m.group(1).strip(), i
            break
    if title is None:
        for i, ln in enumerate(lines):
            if ln:
                title, drop = ln, i
                break
    if title and len(title) > 90:
        cut = title[:90]
        sent = re.match(r"(.{20,90}?)[.!?](?:\s|$)", title)
        title = sent.group(1) if sent else (cut.rsplit(" ", 1)[0] if " " in cut else cut)
    title = (title or "").strip(" -|:") or None
    if title and drop is not None and not TITLE_LINE_RE.match(lines[drop]) and len(lines[drop]) > len(title) + 3:
        drop = None        # the first line was long: keep all of it in the description too
    if title:
        out["title"] = title

    money = _find_money(lines)
    default = _default_period(body)
    for kind, key in (("revenue", "monthly_revenue"), ("profit", "monthly_profit")):
        amb = money.pop("_ambiguous_" + kind, None)
        if key not in money and amb is not None and default:
            money[key] = int(round(amb / 12 if default == "yearly" else amb))
    for k in ("asking_price", "monthly_revenue", "monthly_profit"):
        if money.get(k):
            out[k] = money[k]

    age = _age(body, today)
    if age:
        out["age_years"] = age
    cat = guess_category(body, title)
    if cat:
        out["category"] = cat

    desc_lines = [ln for i, ln in enumerate(lines) if i != drop]
    desc = re.sub(r"\n{3,}", "\n\n", "\n".join(desc_lines)).strip()
    if desc:
        out["description"] = desc
    return out


def merge(existing, found, blank_description=None):
    """Put `found` into a copy of `existing` where the seller has typed nothing. Returns (data, filled_names).
    blank_description: optional function telling whether the existing description is just the empty template."""
    data = dict(existing)
    filled = []
    for k in FIELD_NAMES:
        if k not in found:
            continue
        cur = data.get(k)
        empty = cur is None or (isinstance(cur, str) and not cur.strip())
        if k == "description" and not empty and blank_description and blank_description(cur):
            empty = True
        if empty:
            data[k] = found[k]
            filled.append(k)
    return data, filled


def parse_amount(text):
    """One typed amount such as '$12,500', '12.5k' or '1.2M' as a whole number, or None if it isn't one."""
    s = (text or "").strip().lower().replace(",", "").replace("$", "").replace("usd", "").strip()
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(k|m|mm|million|thousand)?", s)
    if not m:
        return None
    n = float(m.group(1)) * (_SUFFIX[m.group(2)] if m.group(2) else 1)
    return int(round(n))
