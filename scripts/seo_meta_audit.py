"""List primary-keyword coverage in meta titles/descriptions.

Usage: python scripts/seo_meta_audit.py [--json out.json] [--fails]
Covers content/guides, content/glossary, tools (app/catalog.py TOOLS + content/tools
keywords) and marketplace categories (app/catalog.py CATEGORIES `keywords`).
"""
import glob, json, os, re, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from app.content import parse_front_matter
from app import catalog


def stem(w):
    """Crude singular form so plural and singular variants count as a match."""
    if len(w) <= 3 or w.endswith("ss"):
        return w
    if w.endswith(("sses", "xes", "ches", "shes")):
        return w[:-2]
    if w.endswith("ies"):
        return w[:-3] + "y"
    if w.endswith("s") and not w.endswith(("us", "is")):
        return w[:-1]
    return w


STOP = {"a", "an", "the", "with", "for"}  # ignored when matching, so "buy a website" matches "buy website"


def norm(s):
    s = s.lower().replace("&", " and ")
    return [stem(w) for w in re.findall(r"[a-z0-9]+", s) if w not in STOP]


def first_sentence(text):
    return re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0]


def contains(text, kw):
    t, k = norm(text), norm(kw)
    n = len(k)
    return any(t[i:i + n] == k for i in range(len(t) - n + 1))


def rows():
    out = []
    for sec in ("guides", "glossary"):
        for p in sorted(glob.glob(f"{ROOT}/content/{sec}/*.md")):
            m, _ = parse_front_matter(open(p, encoding="utf-8").read())
            kws = m.get("keywords") or []
            out.append(dict(section=sec, path=os.path.relpath(p, ROOT), kw=kws[0] if kws else "",
                            title=m.get("meta_title", ""), desc=m.get("meta_description", "")))
    for t in catalog.TOOLS:
        p = f"{ROOT}/content/tools/{t['slug']}.md"
        m, _ = parse_front_matter(open(p, encoding="utf-8").read())
        kws = m.get("keywords") or []
        out.append(dict(section="tools", path=os.path.relpath(p, ROOT), kw=kws[0] if kws else "",
                        title=t["meta_title"], desc=t["description"]))
    for c in catalog.CATEGORIES:
        kws = c.get("keywords") or []
        out.append(dict(section="categories", path=f"app/catalog.py:{c['slug']}", kw=kws[0] if kws else "",
                        title=c["meta_title"], desc=c["description"]))
    return out


def summarize(rs):
    res = {}
    for r in rs:
        s = res.setdefault(r["section"], dict(pages=0, title_ok=0, desc_ok=0))
        s["pages"] += 1
        s["title_ok"] += contains(r["title"], r["kw"]) if r["kw"] else 0
        s["desc_ok"] += contains(r["desc"], r["kw"]) if r["kw"] else 0
    return res


if __name__ == "__main__":
    rs = rows()
    for r in rs:
        r["title_has_kw"] = bool(r["kw"]) and contains(r["title"], r["kw"])
        r["desc_has_kw"] = bool(r["kw"]) and contains(r["desc"], r["kw"])
    snap = os.environ.get("BEFORE")
    if "--json" in sys.argv:
        json.dump(rs, open(sys.argv[sys.argv.index("--json") + 1], "w"), indent=1)
    before = {}
    if snap and os.path.exists(snap):
        before = {r["path"]: r for r in json.load(open(snap))}
    for r in rs:
        if "--fails" in sys.argv and r["title_has_kw"] and r["desc_has_kw"]:
            continue
        b = before.get(r["path"])
        print(f"{r['path']} | kw={r['kw']!r}")
        if b and (b["title"], b["desc"]) != (r["title"], r["desc"]):
            print(f"  title in : {b['title']} ({len(b['title'])})")
            print(f"  title out: {r['title']} ({len(r['title'])}) kw={r['title_has_kw']}")
            print(f"  desc  in : {b['desc']} ({len(b['desc'])})")
            print(f"  desc  out: {r['desc']} ({len(r['desc'])}) kw={r['desc_has_kw']}")
        else:
            print(f"  title: {r['title']} ({len(r['title'])}) kw={r['title_has_kw']}")
            print(f"  desc : {r['desc']} ({len(r['desc'])}) kw={r['desc_has_kw']}")
    print(json.dumps(summarize(rs), indent=1))
