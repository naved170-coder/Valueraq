"""SEO automation: the website's side of it.

The writing happens outside the website, in one scheduled run a day. That run
adds markdown files under content/ (with `publish_at` timers and, where a human
should look first, `hold: yes`) and one report file under seo/runs/. This module
reads those files and gives the admin area:

  * Approvals      held pages with Approve / Reject buttons
  * SEO reports    what each day's run did, with links and keywords
  * an alert       a banner and an email when a daily run did not happen
                   (the usual cause is that the Claude usage allowance ran out)
  * IndexNow       tells Bing and partner search engines when a page goes public

Nothing here calls an AI service or needs an API key.
"""
import csv
import datetime
import hashlib
import hmac
import io
import json
import os
import re
import threading
import time
import urllib.request
from functools import lru_cache

from flask import current_app

from . import content, db

SEO_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "seo")
RUNS_DIR = os.path.join(SEO_DIR, "runs")
WATCH_DIR = os.path.join(SEO_DIR, "watch")
KINDS = ("guides", "glossary")
_DATE_RE = re.compile(r"^\d{4}-\d\d-\d\d$")


def _read_json(path, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


@lru_cache(maxsize=1)
def config():
    """seo/config.json: {"active": true, "start": "2026-10-09", "tz_hours": 5, "run_hour": 20, ...}"""
    c = dict(active=False, start=None, tz_hours=5, tz_name="Pakistan time", run_hour=20, grace_hours=3)
    c.update(_read_json(os.path.join(SEO_DIR, "config.json"), {}))
    return c


def local_now():
    return datetime.datetime.fromtimestamp(content._now(), datetime.timezone.utc) + datetime.timedelta(hours=config()["tz_hours"])


def local_time(ts):
    """Unix time -> '7 Oct 2026, 12:00 am' in the owner's time zone."""
    if ts is None:
        return ""
    d = datetime.datetime.fromtimestamp(ts, datetime.timezone.utc) + datetime.timedelta(hours=config()["tz_hours"])
    return f"{d.day} {d:%b %Y}, {d.hour % 12 or 12}:{d:%M} {'am' if d.hour < 12 else 'pm'}"


# ---------------------------------------------------------------- pages and their state
def doc_for(path):
    m = re.match(r"^/(guides|glossary)/([a-z0-9-]+)/$", path or "")
    return content.load(m.group(1), m.group(2)) if m else None


def state(doc):
    """(key, label) for a page: live | scheduled | waiting | rejected | missing."""
    if doc is None or doc.meta.get("status", "published") != "published":
        return "missing", "Not on the site"
    if content.is_live(doc):
        return "live", "Live"
    decision = content.decisions().get(doc.path)
    if doc.held and decision == "rejected":
        return "rejected", "Rejected"
    if doc.held and decision != "approved":
        return "waiting", "Waiting for your approval"
    return "scheduled", f"Goes live {local_time(doc.publish_ts)}"


def held_docs():
    out = []
    for kind in KINDS:
        out += [d for d in content.all_docs(kind) if d.held]
    return out


def pending():
    dec = content.decisions(fresh=True)
    docs = [d for d in held_docs() if d.path not in dec]
    docs.sort(key=lambda d: d.publish_ts or 0)
    return docs


def decided(limit=30):
    dec = {r["path"]: r for r in db.query("SELECT * FROM content_approvals ORDER BY decided_at DESC LIMIT ?", (limit,))}
    return [(doc_for(p), r) for p, r in dec.items() if doc_for(p)]


def decide(path, decision, who):
    doc = doc_for(path)
    if doc is None or not doc.held or decision not in ("approved", "rejected"):
        return False
    db.execute("INSERT INTO content_approvals(path, decision, decided_at, decided_by) VALUES (?,?,?,?) "
               "ON CONFLICT(path) DO UPDATE SET decision=excluded.decision, decided_at=excluded.decided_at, "
               "decided_by=excluded.decided_by", (path, decision, db.now(), who))
    content.decisions(fresh=True)
    return True


def upcoming():
    """Pages with a timer still in the future, soonest first."""
    now = content._now()
    out = []
    for kind in KINDS:
        out += [d for d in content.all_docs(kind) if d.publish_ts and d.publish_ts > now]
    out.sort(key=lambda d: d.publish_ts)
    return out


# ---------------------------------------------------------------- daily reports
@lru_cache(maxsize=1)
def run_dates():
    if not os.path.isdir(RUNS_DIR):
        return []
    return sorted((f[:-5] for f in os.listdir(RUNS_DIR) if f.endswith(".json") and _DATE_RE.match(f[:-5])), reverse=True)


@lru_cache(maxsize=None)
def _run_raw(date):
    if not _DATE_RE.match(date or ""):
        return None
    return _read_json(os.path.join(RUNS_DIR, date + ".json"), None)


def run(date):
    """One day's report with each item's current state filled in, or None."""
    raw = _run_raw(date)
    if not isinstance(raw, dict):
        return None
    items = []
    for it in raw.get("items") or []:
        it = dict(it)
        doc = doc_for(it.get("path"))
        it["state"], it["state_label"] = state(doc)
        it["title"] = it.get("title") or (doc.title if doc else it.get("path"))
        it["keywords"] = it.get("keywords") or (doc.keywords if doc else None) or []
        it["words"] = it.get("words") or (doc.words if doc else None)
        it["when"] = local_time(doc.publish_ts) if doc and doc.publish_ts else ""
        items.append(it)
    return dict(date=date, summary=raw.get("summary", ""), model=raw.get("model", ""), notes=raw.get("notes") or [],
                checks=raw.get("checks") or [], items=items)


def run_index():
    out = []
    for d in run_dates():
        r = run(d)
        if r:
            out.append(dict(date=d, summary=r["summary"], count=len(r["items"]),
                            new=sum(1 for i in r["items"] if i.get("action", "new") == "new"),
                            waiting=sum(1 for i in r["items"] if i["state"] == "waiting")))
    return out


def export_csv():
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Date", "What was done", "Title", "Link", "Type", "Words", "Quality score", "Keywords", "Goes live", "Status"])
    site = current_app.config["SITE_URL"]
    for d in run_dates():
        r = run(d)
        for i in (r["items"] if r else []):
            w.writerow([d, i.get("action", "new"), i["title"], site + (i.get("path") or ""), i.get("type", ""),
                        i.get("words") or "", i.get("score") or "", "; ".join(i["keywords"]), i["when"], i["state_label"]])
    return buf.getvalue()


@lru_cache(maxsize=1)
def calendar():
    """The content plan (seo/calendar.json) with a done flag for each page already written."""
    cal = _read_json(os.path.join(SEO_DIR, "calendar.json"), {"days": []})
    for day in cal.get("days", []):
        for pg in day.get("pages", []):
            pg["path"] = content.KIND_PREFIX.get(pg.get("kind"), "/") + pg.get("slug", "") + "/"
            pg["written"] = content.load(pg.get("kind"), pg.get("slug")) is not None
        day["written"] = all(pg["written"] for pg in day.get("pages", []))
    return cal


# ---------------------------------------------------------------- pre-publish checks (the publishing guard)
BANNED = ("in today's fast-paced", "fast-paced world", "delve", "unlock", "game-changer", "game changer",
          "ever-evolving", "in the realm of", "it's important to note", "look no further", "tapestry")
MAX_PER_DAY = 4
LIMITS = {"article": (1500, 2700), "reference": (300, 650)}


def validate():
    """Check every timed page against the content rules. Returns a list of problems (empty means safe to publish)."""
    problems, per_day, stamps = [], {}, {}
    static_root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
    tz = config()["tz_hours"]
    for kind in KINDS:
        for d in content.all_docs(kind):
            if not d.meta.get("publish_at"):
                continue
            def bad(msg, d=d):
                problems.append(f"{d.path}: {msg}")
            ts = d.publish_ts
            if ts is None:
                bad("publish_at cannot be read; use 2026-10-09T19:00Z")
                continue
            day = (datetime.datetime.fromtimestamp(ts, datetime.timezone.utc) + datetime.timedelta(hours=tz)).date().isoformat()
            per_day.setdefault(day, []).append(d.path)
            if ts in stamps:
                bad(f"same release time as {stamps[ts]}")
            stamps[ts] = d.path
            if re.search(r"(19|20)\d\d", d.slug):
                bad("page address contains a year")
            if not d.keywords:
                bad("no keywords listed")
            mt, md = d.meta_title or "", d.meta_description or ""
            if not mt or len(mt) > 60:
                bad(f"meta title must be 1-60 characters (is {len(mt)})")
            if not 120 <= len(md) <= 158:
                bad(f"meta description must be 120-158 characters (is {len(md)})")
            lo, hi = LIMITS.get(d.meta.get("page_type", ""), (0, 0))
            if not hi:
                bad("page_type must be article or reference")
            elif not lo <= d.words <= hi:
                bad(f"{d.words} words; a {d.page_type} page needs {lo}-{hi}")
            if not d.image:
                bad("no featured image")
            imgs = ([d.image] if d.image else []) + re.findall(r'src="(/static/[^"]+)"', d.html)
            for src in imgs:
                if not src.startswith("/static/") or not os.path.isfile(os.path.join(static_root, src[len("/static/"):])):
                    bad(f"image file missing: {src}")
            if re.search(r"<img(?![^>]*\balt=\"[^\"]{8,})", d.html):
                bad("an image has no meaningful alt text")
            low = d.body_md.lower()
            for phrase in BANNED:
                if phrase in low:
                    bad(f'banned filler phrase: "{phrase}"')
            if kind == "guides" and len(d.faqs()) < 2:
                bad("needs a 'Frequently asked questions' section with at least two questions")
            if kind == "guides" and not d.answer:
                bad("needs a one-sentence 'answer' at the top")
            if kind == "glossary" and not (d.term and d.definition):
                bad("glossary page needs 'term' and 'definition'")
            if d.held and not d.hold_reason:
                bad("held page needs a hold_reason")
            for href in set(re.findall(r'href="(/(?:guides|glossary)/[a-z0-9-]+/)"', d.html)):
                target = doc_for(href)
                if target is None:
                    bad(f"links to {href}, which does not exist")
                elif target.publish_ts is not None and target.publish_ts > max(ts, time.time()):  # fine once both are live
                    bad(f"links to {href}, which goes live later than this page")
                elif target.held and content.decisions().get(target.path) != "approved" and not d.held:
                    bad(f"links to {href}, which is waiting for approval")
    for day, paths in per_day.items():
        if len(paths) > MAX_PER_DAY:
            problems.append(f"{day}: {len(paths)} pages scheduled; the daily cap is {MAX_PER_DAY}")
    problems += serp_report_problems()
    problems += keyword_overlap_problems()
    return problems


def keyword_overlap_problems():
    """Each keyword may be listed on one page only. When two pages target the same search, Google can't tell which
    to rank and both rank worse. Fix by improving the existing page instead of writing a new one, or by removing
    the keyword from one of them."""
    owner, out = {}, []
    for kind in ("guides", "glossary"):
        for d in content.all_docs(kind):
            for kw in {k.strip().lower() for k in (d.keywords or []) if k.strip()}:
                if kw in owner and owner[kw] != d.path:
                    out.append(f"{d.path}: keyword \"{kw}\" is already targeted by {owner[kw]}. Improve that page "
                               "instead, or remove the keyword from one of them.")
                else:
                    owner[kw] = d.path
    return out


# ---------------------------------------------------------------- competitor research supply
RESEARCH_MIN_DAYS = 7
RESEARCH_PAGES_PER_DAY = 2   # since 23 Nov 2026: valuable topics first, fewer pages a day (about one article and one more page)


def written(pg):
    folder = "glossary" if pg.get("kind") == "glossary" else "guides"
    return os.path.exists(os.path.join(content.CONTENT_DIR, folder, f"{pg.get('slug')}.md"))


def research_supply():
    """Unwritten calendar topics, split by whether their competitor research (seo/serp/new-<slug>.json) is saved."""
    have = set(os.listdir(SERP_DIR)) if os.path.isdir(SERP_DIR) else set()
    ready, waiting = [], []
    for day in calendar().get("days", []):
        for pg in day.get("pages", []):
            if pg.get("written") or written(pg):
                continue
            (ready if f"new-{pg.get('slug')}.json" in have else waiting).append(pg.get("slug"))
    per_day = RESEARCH_PAGES_PER_DAY
    return dict(ready=ready, waiting=waiting, days=len(ready) // per_day,
                runs_out=(local_now().date() + datetime.timedelta(days=len(ready) // per_day)).isoformat())


def research_low():
    s = research_supply()
    return s if s["days"] < RESEARCH_MIN_DAYS else None


def send_research_low_once():
    s = research_low()
    if not s:
        return False
    conn = db.get_db()
    cur = conn.execute("INSERT OR IGNORE INTO seo_alerts(day, sent_at) VALUES (?,?)",
                       ("research-low:" + local_now().date().isoformat(), db.now()))
    conn.commit()
    if not cur.rowcount:
        return False
    from . import mailer
    mailer.seo_research_low(s)
    return True


SERP_DIR = os.path.join(SEO_DIR, "serp")
SERP_CHECK_START = "2026-11-06"   # reports from this date are held to the rule below
SERP_REQUIRED_START = "2026-11-24"   # from this run on, no new page may be written without competitor research


def serp_report_problems():
    """A run report may only say competitor research was 'missing' for a new page when no saved file exists for it.
    seo-check fails otherwise, so the daily run has to use the research before it can push."""
    out = []
    have = set(os.listdir(SERP_DIR)) if os.path.isdir(SERP_DIR) else set()
    for date in run_dates():
        if date < SERP_CHECK_START:
            break
        rep = _run_raw(date) or {}
        for item in rep.get("items") or rep.get("pages") or []:
            if item.get("action") != "new":
                continue
            slug = (item.get("path") or "").strip("/").split("/")[-1]
            if not slug:
                continue
            if date >= SERP_REQUIRED_START and item.get("serp") not in ("used", "searched"):
                out.append(f"seo/runs/{date}.json: {item.get('path')} was written without comparing the top results "
                           f"(serp: '{item.get('serp') or 'not recorded'}'). New pages need saved research first: "
                           "remove the page and take a topic that has seo/serp/new-<slug>.json.")
                continue
            if item.get("serp") in (None, "", "missing") and f"new-{slug}.json" in have:
                out.append(f"seo/runs/{date}.json: {item.get('path')} says competitor research is "
                           f"'{item.get('serp') or 'not recorded'}', but seo/serp/new-{slug}.json exists. "
                           "Rewrite the page using that file and set \"serp\": \"used\".")
    return out


# ---------------------------------------------------------------- task data (daily checklist by date)
IMPROVE_START = "2026-11-05"   # first day the daily run improves pages from seo/serp/
TASKS = [
    # key, label, who records it ("run" = the daily run's report, "site" = worked out by the website)
    ("duplicate_check", "Duplicate check on every topic", "run"),
    ("serp_compare", "Top results compared before writing", "run"),
    ("research", "Research with sources opened", "run"),
    ("article", "Long article written", "run"),
    ("reference_pages", "Reference pages written", "run"),
    ("images", "Featured images and charts made", "run"),
    ("editorial_review", "Editorial review scored", "run"),
    ("gates", "Tests, SEO audit and content rules passed", "run"),
    ("scheduled", "Release times set (one page every 6 hours)", "run"),
    ("live_check", "Pages and images checked on the live site", "site"),
    ("link_check", "Broken-link check", "run"),
    ("report", "Daily report filed", "run"),
    ("published", "Pages published on the website", "site"),
    ("bing", "New pages announced to Bing", "site"),
    ("refresh", "Content refresh (1st of each month)", "run"),
    ("improve", "Pages improved from competitor research (10 evening + 5 morning)", "run"),
    ("selfcheck", "Morning self-check by Claude", "watch"),
    ("gsc", "Google Search Console figures saved", "gsc"),
    ("review", "Ranking review written (Mon and Thu)", "review"),
]


def _months_between(first, last):
    out, y, m = [], first.year, first.month
    while (y, m) <= (last.year, last.month):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def task_months():
    """Months that have task data, newest first: from the first report or the start date up to this month."""
    today = local_now().date()
    firsts = [d for d in (run_dates()[-1:] + [config().get("start") or ""]) if _DATE_RE.match(d or "")]
    first = min(datetime.date.fromisoformat(d) for d in firsts) if firsts else today
    return list(reversed(_months_between(min(first, today), today)))


def task_grid(month):
    """Checklist for one month: rows of tasks, one cell per date.

    Cell states: done (green tick), scheduled (orange tick), missed (red cross), '' (not applicable)."""
    if not re.match(r"^\d{4}-\d\d$", month or ""):
        return None
    y, m = int(month[:4]), int(month[5:])
    if not 1 <= m <= 12:
        return None
    import calendar as _cal
    days = [datetime.date(y, m, d) for d in range(1, _cal.monthrange(y, m)[1] + 1)]
    c = config()
    now = local_now()
    today = now.date()
    try:
        start = datetime.date.fromisoformat(c["start"]) if c["active"] and c["start"] else None
    except ValueError:
        start = None
    pinged = {r["path"] for r in db.query("SELECT path FROM indexnow_pings")}
    checked_ok = {r["path"] for r in db.query("SELECT path FROM live_checks WHERE ok=1")}
    fetched = {r["day"]: r["ok"] for r in db.query("SELECT day, ok FROM gsc_fetch_log")}
    reviewed = {r["day"] for r in db.query("SELECT day FROM rank_reviews")}
    from . import gsc as _gsc
    gsc_on = _gsc.configured()
    late = now.hour >= c["run_hour"] + c["grace_hours"]
    # Pages grouped by the date they go live (owner's time zone), for the two "site" rows.
    by_day = {}
    for kind in KINDS:
        for doc in content.all_docs(kind):
            if doc.publish_ts is not None and state(doc)[0] != "rejected":
                day = (datetime.datetime.fromtimestamp(doc.publish_ts, datetime.timezone.utc)
                       + datetime.timedelta(hours=c["tz_hours"])).date()
                by_day.setdefault(day, []).append(doc)
    rows = []
    for key, label, source in TASKS:
        cells = []
        for d in days:
            iso = d.isoformat()
            raw = _run_raw(iso)
            planned = start is not None and d >= start and (key != "refresh" or d.day == 1)
            if source == "gsc":
                if not gsc_on or start is None or d < max(start, datetime.date(2026, 10, 14)):
                    st = ""
                elif iso in fetched:
                    st = "done" if fetched[iso] else "missed"
                else:
                    st = "scheduled" if d >= today else "missed"
            elif source == "review":
                w = watch(iso)
                if d.weekday() not in (0, 3) or start is None or d < max(start, datetime.date(2026, 10, 15)):
                    st = ""
                elif iso in reviewed or (w and w.get("review")):
                    st = "done"
                else:
                    st = "scheduled" if d > today or (d == today and now.hour < 12) else "missed"
            elif source == "watch":
                w = watch(iso)
                wstart = None
                try:
                    wstart = datetime.date.fromisoformat(c.get("watch_start") or "") if c["active"] else None
                except ValueError:
                    pass
                if w:
                    st = "warn" if w.get("status") == "needs_owner" else "done"
                elif wstart is None or d < wstart:
                    st = ""
                elif d > today or (d == today and now.hour < 12):
                    st = "scheduled"
                else:
                    st = "missed"
            elif source == "site":
                # Shown on the date the pages go live, not the date they were written.
                docs = by_day.get(d, [])
                if docs:
                    ok = {"published": lambda x: content.is_live(x), "bing": lambda x: x.path in pinged,
                          "live_check": lambda x: x.path in checked_ok}[key]
                    st = "done" if all(ok(x) for x in docs) else "scheduled" if d >= today else "missed"
                elif start is not None and d > start and d > today:
                    st = "scheduled"          # the run on the evening before fills this date
                else:
                    st = ""
            elif isinstance(raw, dict):
                done = set(raw.get("tasks") or [])
                if key == "report" or key in done:
                    st = "done"
                elif key == "refresh" and d.day != 1:
                    st = ""
                elif key in ("improve", "serp_compare") and iso < IMPROVE_START:
                    st = ""
                else:
                    st = "missed" if planned else ""
            elif not planned:
                st = "ahead" if by_day.get(d) and source == "run" and key not in ("refresh", "live_check") else ""
            elif d > today or (d == today and not late):
                st = "scheduled"
            else:
                st = "missed"
            cells.append(dict(day=d.day, date=iso, state=st, has_report=isinstance(raw, dict),
                              pages=len(by_day.get(d, []))))
        rows.append(dict(key=key, label=label, cells=cells))
    counts = {k: sum(1 for r in rows for x in r["cells"] if x["state"] == k) for k in ("done", "scheduled", "missed")}
    return dict(month=month, name=datetime.date(y, m, 1).strftime("%B %Y"), days=days, rows=rows, counts=counts,
                today=today.isoformat())


# ---------------------------------------------------------------- morning self-check (seo/watch/<date>.json)
@lru_cache(maxsize=1)
def watch_dates():
    if not os.path.isdir(WATCH_DIR):
        return []
    return sorted((f[:-5] for f in os.listdir(WATCH_DIR) if f.endswith(".json") and _DATE_RE.match(f[:-5])), reverse=True)


@lru_cache(maxsize=None)
def watch(date):
    """One morning self-check: {"status": "ok" | "fixed" | "needs_owner", "summary", "checks", "fixed", "needs_owner", "weekly"}."""
    if not _DATE_RE.match(date or ""):
        return None
    raw = _read_json(os.path.join(WATCH_DIR, date + ".json"), None)
    if not isinstance(raw, dict):
        return None
    out = dict(date=date, status=raw.get("status") or "ok", summary=raw.get("summary", ""))
    for k in ("checks", "fixed", "needs_owner"):
        out[k] = [str(x) for x in (raw.get(k) or [])]
    out["weekly"] = raw.get("weekly") if isinstance(raw.get("weekly"), dict) else None
    out["review"] = raw.get("review") if isinstance(raw.get("review"), dict) else None
    return out


def watch_list(limit=14):
    return [w for w in (watch(d) for d in watch_dates()[:limit]) if w]


def weekly_list(limit=12):
    return [w for w in (watch(d) for d in watch_dates()) if w and (w["weekly"] or w.get("review"))][:limit]


def owner_items():
    """Things the latest self-check could not fix and the owner has to deal with."""
    dates = watch_dates()
    w = watch(dates[0]) if dates else None
    return w if w and w["status"] == "needs_owner" and w["needs_owner"] else None


def send_owner_items_once():
    w = owner_items()
    if not w:
        return False
    conn = db.get_db()
    cur = conn.execute("INSERT OR IGNORE INTO seo_alerts(day, sent_at) VALUES (?,?)", ("watch:" + w["date"], db.now()))
    conn.commit()
    if not cur.rowcount:
        return False
    from . import mailer
    mailer.seo_needs_owner(w)
    return True


# ---------------------------------------------------------------- missed-run alert
def alert():
    """Describe a missed daily run, or return None when everything is on schedule."""
    c = config()
    if not c["active"] or not c["start"]:
        return None
    now = local_now()
    today = now.date()
    # The run for a given day is due by run_hour; allow some grace before raising the alarm.
    due = today if now.hour >= c["run_hour"] + c["grace_hours"] else today - datetime.timedelta(days=1)
    try:
        start = datetime.date.fromisoformat(c["start"])
    except ValueError:
        return None
    if due < start:
        return None
    dates = run_dates()
    last = dates[0] if dates else None
    if last and last >= due.isoformat():
        return None
    left = upcoming()
    return dict(day=due.isoformat(), last=last, queued=len(left),
                queue_ends=local_time(left[-1].publish_ts) if left else None)


def send_alert_once():
    a = alert()
    if not a:
        return False
    conn = db.get_db()
    cur = conn.execute("INSERT OR IGNORE INTO seo_alerts(day, sent_at) VALUES (?,?)", (a["day"], db.now()))
    conn.commit()
    if not cur.rowcount:
        return False
    from . import mailer
    mailer.seo_run_missed(a)
    return True


# ---------------------------------------------------------------- IndexNow (Bing and partners)
def indexnow_key():
    return hmac.new(str(current_app.config["SECRET_KEY"]).encode(), b"indexnow", hashlib.sha256).hexdigest()[:32]


def _post_json(url, payload):
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json; charset=utf-8"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return r.status


def indexnow_tick(post=None):
    """Announce public pages that have not been announced yet. Returns the paths sent."""
    cfg = current_app.config
    if not cfg.get("INDEXNOW"):
        return []
    from . import linkgraph
    done = {r["path"] for r in db.query("SELECT path FROM indexnow_pings")}
    todo = [p for p in linkgraph.registry() if p not in done][:500]
    if not todo:
        return []
    site = cfg["SITE_URL"]
    host = site.split("://", 1)[-1]
    try:
        status = (post or _post_json)("https://api.indexnow.org/indexnow", dict(
            host=host, key=indexnow_key(), keyLocation=f"{site}/indexnow-key.txt", urlList=[site + p for p in todo]))
    except Exception as e:  # network trouble: try again on the next tick
        current_app.logger.warning("indexnow failed: %s", e)
        return []
    conn = db.get_db()
    conn.executemany("INSERT OR IGNORE INTO indexnow_pings(path, pinged_at, status) VALUES (?,?,?)",
                     [(p, db.now(), str(status)) for p in todo])
    conn.commit()
    current_app.logger.info("indexnow: announced %d pages (%s)", len(todo), status)
    return todo


# ---------------------------------------------------------------- live check of released pages
def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "VALUERAQ-live-check/1.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.status, r.read(400_000).decode("utf-8", "replace")


def live_check_tick(get=None, max_age_days=7):
    """Open each page released in the last week (and its featured image) on the public site, once it is live.
    Pages that pass are not checked again; failures are retried on the next tick."""
    get = get or _get
    site = current_app.config["SITE_URL"]
    done = {r["path"] for r in db.query("SELECT path FROM live_checks WHERE ok=1")}
    now = content._now()
    checked = []
    for kind in KINDS:
        for d in content.all_docs(kind):
            ts = d.publish_ts
            if ts is None or ts > now or now - ts > max_age_days * 86400 or d.path in done or not content.is_live(d):
                continue
            detail, ok = "", False
            try:
                status, html = get(f"{site}{d.path}?lc={int(now)}")
                ok = status == 200 and "<h1" in html and "Preview only" not in html
                detail = f"page {status}"
                if ok and d.image:
                    istatus, _ = get(site + d.image)
                    ok = istatus == 200
                    detail += f", image {istatus}"
            except Exception as e:
                detail = f"could not open: {e}"[:200]
            db.execute("INSERT INTO live_checks(path, checked_at, ok, detail) VALUES (?,?,?,?) ON CONFLICT(path) DO UPDATE "
                       "SET checked_at=excluded.checked_at, ok=excluded.ok, detail=excluded.detail",
                       (d.path, db.now(), int(ok), detail))
            checked.append((d.path, ok))
    return checked


# ---------------------------------------------------------------- background checks
def start_scheduler(app):
    if app.config.get("TESTING") or app.extensions.get("seo_scheduler"):
        return

    def loop():
        time.sleep(90)
        while True:
            try:
                with app.app_context():
                    send_alert_once()
                    send_owner_items_once()
                    send_research_low_once()
                    from . import agents
                    agents.log_metrics_once()
                    agents.log_funnel_once()
                    agents.send_report_once()
                    agents.log_ctr_pages_once()
                    agents.log_kw_positions_once()
                    # Only one worker should announce: claim the ten-minute slot through the database.
                    slot = "indexnow:" + time.strftime("%Y%m%d%H") + str(int(time.strftime("%M")) // 10)
                    conn = db.get_db()
                    cur = conn.execute("INSERT OR IGNORE INTO seo_alerts(day, sent_at) VALUES (?,?)", (slot, db.now()))
                    conn.commit()
                    if cur.rowcount:
                        conn.execute("DELETE FROM seo_alerts WHERE day LIKE 'indexnow:%' AND day != ?", (slot,))
                        conn.commit()
                        indexnow_tick()
                        if not app.config.get("TESTING"):
                            live_check_tick()
            except Exception as e:
                app.logger.error("seo scheduler error: %s", e)
            time.sleep(600)

    t = threading.Thread(target=loop, name="seo-scheduler", daemon=True)
    app.extensions["seo_scheduler"] = t
    t.start()
