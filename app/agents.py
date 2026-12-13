"""The VALUERAQ agent team: the website's side of it.

The team runs outside the website, as one scheduled Claude run each evening (see agents/REHAN.md).
Rehan (CEO) plans the day and calls in Webster (website), Sage (strategy), Scout (research) and Pixel
(content) when there is work for them. Ranker (SEO) is the existing daily SEO run and morning self-check.

Each run writes one report file, agents/runs/YYYY-MM-DD.json. This module reads those files for
Admin → Agents, records Naveed's Approve / Reject on proposals and the Pause switch (in the database
and as a log line the next run reads from Render's logs), logs a daily figures snapshot for the run,
and emails Rehan's daily report once.

Nothing here calls an AI service or needs an API key.
"""
import datetime
import json
import os
import re

from flask import current_app

from . import analytics, db, seoauto

AGENTS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "agents")
RUNS_DIR = os.path.join(AGENTS_DIR, "runs")
_DATE_RE = re.compile(r"^\d{4}-\d\d-\d\d$")

TEAM = [
    dict(name="Rehan", role="CEO", colour="#0f5c45", model="Sonnet",
         job="Plans each evening, splits the work, checks results and writes your daily report."),
    dict(name="Webster", role="Website", colour="#2a6fdb", model="Sonnet",
         job="Compares the site with competitors, finds issues and builds approved fixes."),
    dict(name="Ranker", role="SEO", colour="#7a4fd1", model="Sonnet",
         job="The daily SEO run (7:50 pm) and the morning self-check."),
    dict(name="Pixel", role="Content & design", colour="#d1497a", model="Haiku",
         job="Writes copy, images and posts the others need."),
    dict(name="Sage", role="Strategist", colour="#c98a00", model="Sonnet",
         job="Second opinion on Rehan's plan and on anything that affects money."),
    dict(name="Scout", role="Research", colour="#5a6b64", model="Haiku",
         job="Cheapest model. Collects competitor pages and facts for the others."),
]
NAMES = [a["name"] for a in TEAM]
RUN_HOUR_LOCAL = 21          # Rehan's run starts about 9:40 pm Pakistan time, after the SEO run
RUN_MINUTE_LOCAL = 40


def _read_json(path, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def run_dates():
    try:
        names = os.listdir(RUNS_DIR)
    except OSError:
        return []
    return sorted((n[:-5] for n in names if n.endswith(".json") and _DATE_RE.match(n[:-5])), reverse=True)


def run(date):
    if not _DATE_RE.match(date or ""):
        return None
    r = _read_json(os.path.join(RUNS_DIR, date + ".json"), None)
    if not isinstance(r, dict):
        return None
    r.setdefault("date", date)
    r.setdefault("status", "done")
    r.setdefault("agents", {})
    r.setdefault("log", [])
    r.setdefault("proposals", [])
    r.setdefault("usage", {})
    r.setdefault("next", [])
    r.setdefault("summary", "")
    return r


def latest():
    d = run_dates()
    return run(d[0]) if d else None


def decisions():
    return {r["id"]: dict(r) for r in db.query("SELECT * FROM agent_decisions")}


def proposals(limit_days=14):
    """Every proposal from recent runs, with Naveed's decision if he made one."""
    dec, out = decisions(), []
    for d in run_dates()[:limit_days]:
        for p in run(d)["proposals"]:
            if not isinstance(p, dict) or not p.get("id"):
                continue
            q = dict(p, date=d, decision=(dec.get(p["id"]) or {}).get("decision"))
            out.append(q)
    return out


def pending():
    return [p for p in proposals() if not p["decision"]]


def decide(pid, decision, who):
    """Record Approve / Reject. The next run reads it from the log line written here."""
    if decision not in ("approved", "rejected"):
        return False
    p = next((x for x in proposals() if x["id"] == pid), None)
    if not p:
        return False
    db.execute("INSERT INTO agent_decisions(id, decision, decided_by, decided_at, title) VALUES (?,?,?,?,?) "
               "ON CONFLICT(id) DO UPDATE SET decision=excluded.decision, decided_by=excluded.decided_by, "
               "decided_at=excluded.decided_at", (pid, decision, who, db.now(), p.get("title", "")[:300]))
    current_app.logger.info("agent-decision %s", json.dumps(dict(id=pid, decision=decision, title=p.get("title", ""),
                                                                 agent=p.get("agent"), at=db.now())))
    return True


def is_paused():
    r = db.query("SELECT value FROM agent_state WHERE key='paused'", one=True)
    return bool(r and r["value"] == "1")


def set_paused(paused, who):
    db.execute("INSERT INTO agent_state(key, value, updated_at) VALUES ('paused', ?, ?) "
               "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
               ("1" if paused else "0", db.now()))
    current_app.logger.info("agents-paused %s", json.dumps(dict(paused=bool(paused), by=who, at=db.now())))


def next_run_local():
    now = seoauto.local_now()
    t = now.replace(hour=RUN_HOUR_LOCAL, minute=RUN_MINUTE_LOCAL, second=0, microsecond=0)
    return t if t > now else t + datetime.timedelta(days=1)


def usage_month(month=None):
    """Agent calls per model this month, as reported by the runs (the plan's allowance, not dollars)."""
    month = month or seoauto.local_now().strftime("%Y-%m")
    tot = dict(haiku=0, sonnet=0, opus=0)
    for d in run_dates():
        if d.startswith(month):
            for k, v in (run(d)["usage"] or {}).items():
                if k.lower() in tot and isinstance(v, (int, float)):
                    tot[k.lower()] += int(v)
    return tot


def metrics(days=1):
    """The money chain from the website's own database, for the dashboard and the run."""
    since = db.now() - days * 86400
    q = lambda sql, *a: db.query(sql, a, one=True)["n"]
    return dict(
        # visitors = real people: everyone except likely bots. A visit counts as a bot when it is direct (no referrer),
        # looked at one page and did nothing; visits from search, social media or other sites always count.
        visitors=q("SELECT COUNT(*) n FROM (SELECT session_id, MAX(CASE WHEN channel IS NOT NULL AND channel NOT IN "
                   "('direct','internal','?','') THEN 1 ELSE 0 END) ref, SUM(CASE WHEN name='page_view' THEN 1 ELSE 0 END) pv, "
                   "SUM(CASE WHEN name<>'page_view' THEN 1 ELSE 0 END) acts FROM events WHERE created_at>=? "
                   "AND session_id IS NOT NULL GROUP BY session_id) WHERE ref=1 OR pv>=2 OR acts>=1", since),
        referred=q("SELECT COUNT(DISTINCT session_id) n FROM events WHERE created_at>=? AND channel IS NOT NULL "
                   "AND channel NOT IN ('direct','internal','?','')", since),
        valuations=q(f"SELECT COUNT(*) n FROM events WHERE {analytics.VALUATION_SQL} AND created_at>=?", since),
        signups=q("SELECT COUNT(*) n FROM users WHERE created_at>=?", since),
        listings_new=q("SELECT COUNT(*) n FROM listings WHERE is_test=0 AND created_at>=?", since),
        listings_live=q("SELECT COUNT(*) n FROM listings WHERE is_test=0 AND status='published'"),
        paid=q("SELECT COUNT(*) n FROM users WHERE plan='pro' AND subscription_status='active'"),
        users=q("SELECT COUNT(*) n FROM users"),
    )


def card_states(r):
    """One card per agent from the latest run; Ranker comes from the SEO run and self-check."""
    cards = []
    for a in TEAM:
        c = dict(a, status="idle", now="No work in the last run.", tasks=0, model_used=None)
        info = (r or {}).get("agents", {}).get(a["name"]) if r else None
        if isinstance(info, dict):
            c["status"] = info.get("status") or ("done" if info.get("did") else "idle")
            did = info.get("did") or []
            c["tasks"] = len(did)
            c["now"] = info.get("now") or (did[-1] if did else c["now"])
            c["model_used"] = info.get("model")
        if a["name"] == "Ranker":
            dates = seoauto.run_dates()
            sr = seoauto.run(dates[0]) if dates else None
            if sr:
                c["status"] = "done"
                c["now"] = (sr.get("summary") or sr.get("notes") or "Daily SEO run finished.")[:220]
                c["tasks"] = len(sr.get("items") or [])
        if is_paused():
            c["status"] = "paused"
        cards.append(c)
    return cards


_PUBLIC_PATH = re.compile(r"^/(?:(?:tools|calculators|guides|glossary|businesses-for-sale|sell|pricing|brokers|about|"
                          r"methodology|blog|signup|login)(?:/[a-z0-9-]{1,80}){0,2}/?)?$")
FUNNEL_EVENTS = ("tool_started", "tool_error", "tool_completed", "valuation_generated", "result_click", "signup_started",
                 "signup_submitted", "signup_error", "signup", "sell_form_started", "sell_form_error", "listing_created",
                 "listing_viewed", "listing_inquiry")


def funnel_snapshot(days=7, limit=12):
    """Totals only (no people, no ids): where visits start and where they stop. Only ordinary public page paths are
    listed; anything else (token links, typed junk) is counted as "other"."""
    since = db.now() - days * 86400
    q = lambda sql, *a: db.query(sql, a)
    clean = lambda p: p if p and _PUBLIC_PATH.match(p) else "other"
    landing, channels = {}, {}
    for r in q("SELECT landing_path p, COALESCE(channel,'?') c, COUNT(DISTINCT session_id) n FROM events "
               "WHERE name='page_view' AND created_at>=? GROUP BY p, c", since):
        c = r["c"] if re.match(r"^[a-z?]{1,12}$", r["c"]) else "other"
        landing[clean(r["p"])] = landing.get(clean(r["p"]), 0) + r["n"]
        channels[c] = channels.get(c, 0) + r["n"]
    pages = q("SELECT COUNT(*) n, SUM(CASE WHEN k=1 THEN 1 ELSE 0 END) one FROM (SELECT session_id, COUNT(*) k FROM "
              "events WHERE name='page_view' AND created_at>=? AND session_id IS NOT NULL GROUP BY session_id)", since)[0]
    events = {r["name"]: r["n"] for r in q(
        "SELECT name, COUNT(DISTINCT COALESCE(session_id, id)) n FROM events WHERE created_at>=? AND name IN "
        f"({','.join('?' * len(FUNNEL_EVENTS))}) GROUP BY name", since, *FUNNEL_EVENTS)}
    sell_views = q("SELECT COUNT(DISTINCT session_id) n FROM events WHERE name='page_view' AND path='/sell/' "
                   "AND created_at>=?", since)[0]["n"]
    return dict(days=days, sessions=pages["n"], one_page_sessions=pages["one"] or 0, channels=channels,
                landing=sorted(([p, n] for p, n in landing.items()), key=lambda x: -x[1])[:limit],
                sell_page_sessions=sell_views, events=events)


def log_funnel_once():
    """Once a day: log the funnel totals for Rehan's run."""
    key = "agents-funnel:" + seoauto.local_now().date().isoformat()
    conn = db.get_db()
    cur = conn.execute("INSERT OR IGNORE INTO seo_alerts(day, sent_at) VALUES (?,?)", (key, db.now()))
    conn.commit()
    if not cur.rowcount:
        return False
    current_app.logger.info("agents-funnel %s", json.dumps(funnel_snapshot()))
    return True


def log_metrics_once():
    """Once a day, log the figures so Rehan's run can read them from Render's logs."""
    key = "agents-metrics:" + seoauto.local_now().date().isoformat()
    conn = db.get_db()
    cur = conn.execute("INSERT OR IGNORE INTO seo_alerts(day, sent_at) VALUES (?,?)", (key, db.now()))
    conn.commit()
    if not cur.rowcount:
        return False
    current_app.logger.info("agents-metrics %s", json.dumps(dict(day1=metrics(1), day7=metrics(7), paused=is_paused())))
    return True


def send_report_once():
    r = latest()
    if not r or r.get("status") == "paused":
        return False
    conn = db.get_db()
    cur = conn.execute("INSERT OR IGNORE INTO seo_alerts(day, sent_at) VALUES (?,?)", ("agents-report:" + r["date"], db.now()))
    conn.commit()
    if not cur.rowcount:
        return False
    from . import mailer
    mailer.agents_daily_report(r, len(pending()))
    return True


def validate(r):
    """Problems with a run report (used by tests and by the run itself through manage.py agents-check)."""
    probs = []
    if not isinstance(r, dict):
        return ["report is not a JSON object"]
    for k in ("date", "status", "summary", "agents", "log", "usage"):
        if k not in r:
            probs.append(f"missing {k}")
    for n in (r.get("agents") or {}):
        if n not in NAMES:
            probs.append(f"unknown agent {n}")
    for e in r.get("log") or []:
        if not isinstance(e, dict) or e.get("agent") not in NAMES or not e.get("text"):
            probs.append("log entries need agent (a team name) and text")
            break
    ids = set()
    for p in r.get("proposals") or []:
        if not isinstance(p, dict) or not p.get("id") or not p.get("title") or p.get("kind") not in ("live_site", "spend", "other"):
            probs.append("proposals need id, title and kind (live_site, spend or other)")
            break
        if p["id"] in ids:
            probs.append(f"duplicate proposal id {p['id']}")
        ids.add(p["id"])
    for d in r.get("decisions") or []:
        if not isinstance(d, dict) or not d.get("title"):
            probs.append("decisions need a title")
            break
    if (r.get("usage") or {}).get("opus", 0) > 1:
        probs.append("more than one Opus call in a run")
    return probs


def log_ctr_pages_once(limit=150, chunk=25):
    """Once a day: log each page's last-28-day Search Console figures (clicks, impressions, CTR, position, top
    queries) so Rehan and title/description work can read them from Render's logs. Several short lines, not one huge one."""
    from . import rankings
    key = "ctr-pages:" + seoauto.local_now().date().isoformat()
    conn = db.get_db()
    cur = conn.execute("INSERT OR IGNORE INTO seo_alerts(day, sent_at) VALUES (?,?)", (key, db.now()))
    conn.commit()
    if not cur.rowcount:
        return False
    win = rankings.window(28)
    if not win:
        return False
    pages = rankings.agg(win, "page")
    qp = rankings.agg(win, "query_page")
    tops = {}
    for k, v in qp.items():
        q, p = k.split("\t", 1)
        tops.setdefault(p, []).append((v["impressions"], q, v["position"], v["clicks"]))
    rows = []
    for p, v in sorted(pages.items(), key=lambda kv: -kv[1]["impressions"])[:limit]:
        qs = sorted(tops.get(p, []), reverse=True)[:3]
        rows.append(dict(p=p.replace(current_app.config.get("SITE_URL", ""), ""), c=v["clicks"], i=v["impressions"],
                         ctr=v["ctr"], pos=v["position"], q=[[q, pos, imp] for imp, q, pos, _ in qs]))
    for n in range(0, len(rows), chunk):
        current_app.logger.info("ctr-pages %s", json.dumps(dict(window=win, part=n // chunk + 1,
                                                                 of=(len(rows) + chunk - 1) // chunk, rows=rows[n:n + chunk])))
    return True


def log_kw_positions_once(chunk=40):
    """Once a day: log Google positions (last 28 days) for every Keyword Planner keyword and tracked keyword we
    appear for, plus our 100 most-shown queries, so keyword checks can read them from Render's logs."""
    from . import rankings
    key = "kw-positions:" + seoauto.local_now().date().isoformat()
    conn = db.get_db()
    cur = conn.execute("INSERT OR IGNORE INTO seo_alerts(day, sent_at) VALUES (?,?)", (key, db.now()))
    conn.commit()
    if not cur.rowcount:
        return False
    win = rankings.window(28)
    if not win:
        return False
    vols = rankings.search_volumes()
    try:
        with open(os.path.join(os.path.dirname(current_app.root_path), "seo", "tracked.json")) as fh:
            vols.update({k.get("kw", "").lower(): vols.get(k.get("kw", "").lower(), "tracked")
                         for k in json.load(fh).get("keywords", [])})
    except (OSError, ValueError):
        pass
    q = {k.lower(): v for k, v in rankings.agg(win, "query").items()}
    top = {k for k, _ in sorted(q.items(), key=lambda kv: -kv[1]["impressions"])[:100]}
    keep = sorted((k for k in q if k in vols or k in top), key=lambda k: q[k]["position"])
    rows = [[k, q[k]["position"], q[k]["impressions"], q[k]["clicks"], vols.get(k, "")] for k in keep]
    for n in range(0, len(rows), chunk):
        current_app.logger.info("kw-positions %s", json.dumps(dict(window=win, part=n // chunk + 1,
                                                                    of=(len(rows) + chunk - 1) // chunk, rows=rows[n:n + chunk])))
    return True
