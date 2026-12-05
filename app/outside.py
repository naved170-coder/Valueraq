"""Published multiples from named outside sources (seo/outside_multiples.json)."""
import json
import os

from . import valuation as V

PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "seo", "outside_multiples.json")
_cache = {}


def load():
    try:
        mtime = os.path.getmtime(PATH)
    except OSError:
        return {"checked": "", "types": {}}
    if _cache.get("m") != mtime:
        try:
            with open(PATH, encoding="utf-8") as f:
                _cache["d"] = json.load(f)
        except (OSError, ValueError):
            _cache["d"] = {"checked": "", "types": {}}
        _cache["m"] = mtime
    return _cache["d"]


def rows(key):
    """Usable rows for one tool key. Empty list when there is nothing to show."""
    out = []
    for r in (load().get("types", {}).get(key) or []):
        if r.get("source") and str(r.get("url", "")).startswith("https://") and r.get("figure") and r.get("measures") and r.get("date"):
            out.append(r)
    return out


def panel(key):
    """Context for the comparison panel, or None when the type has no rows."""
    rs = rows(key)
    b = V.BASE.get(key)
    if not rs or not b:
        return None
    return dict(key=key, rows=rs, base=b, label=V.TYPE_LABEL[key], noun=V.TYPE_NOUN[key], checked=load().get("checked", ""),
                measure="annual profit (SDE)" if b["method"] == "profit" else "annual recurring revenue (ARR)")


def all_panels():
    return [p for p in (panel(k) for k in ("website", "saas", "ai", "app", "newsletter", "ecommerce")) if p]
