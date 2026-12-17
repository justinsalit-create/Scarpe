"""Official and visitor-bureau venue lists inside the Columbus ring (found 2026-12-17):

- Columbus Public Health inspections (open ArcGIS layer): licensed food facilities whose postal city is not
  Columbus (Worthington, Dublin, Hilliard, Westerville, ...). Name, address, phone, business type, status.
- Explore Licking County directory (public JSON API): Food and Beverage listings with websites and phones.
- Visit Knox County places (sitemap + place pages): name, phone, venue website.
- Destination Downtown Lancaster eat & drink page: names and websites.

Returns plain records {source, name, address, city, phone, website, category}. No login, nothing submitted.
"""
import json
import os
import re
import sys
import urllib.parse

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from londonfood import http  # noqa: E402

CACHE = os.path.expanduser("~/.foodcontacts-cache/columbus/sources/official.json")
FOOD_TYPES = {"RESTAURANT", "BAR", "PIZZA SHOP", "CARRYOUT", "BAKERY", "COFFEE SHOP", "CONCESSION STAND",
              "CAFETERIA", "KIOSK"}
SKIP_LINK = re.compile(r"facebook|instagram|twitter|google|issuu|toasttab|visitknoxohio|tiktok|youtube|"
                       r"doordash|grubhub|ubereats|yelp|tripadvisor|squarespace|mapbox", re.I)
PHONE = re.compile(r"\(?\b(\d{3})\)?[-. ]?(\d{3})[-. ](\d{4})\b")


def columbus_ph():
    base = "https://maps2.columbus.gov/arcgis/rest/services/Schemas/Health/MapServer/3/query?"
    out, offset = [], 0
    while True:
        q = urllib.parse.urlencode({"where": "CITY<>'COLUMBUS'", "outFields": "*", "returnGeometry": "false",
                                    "f": "json", "resultOffset": offset, "resultRecordCount": 2000})
        _, t = http.get(base + q, timeout=60)
        d = json.loads(t)
        feats = [f["attributes"] for f in d.get("features", [])]
        for a in feats:
            if (a.get("BUS_TYPE_DESCR") or "") not in FOOD_TYPES:
                continue
            out.append({"source": "Columbus Public Health inspections", "name": (a["BUSINESS_NAME"] or "").strip(),
                        "address": f"{(a['SITE_ADDRESS'] or '').strip()}, {a['CITY'].title()}, OH {a['ZIP'] or ''}".strip(),
                        "city": a["CITY"].title(), "phone": a.get("PHONE") or "", "website": "",
                        "category": a["BUS_TYPE_DESCR"].title()})
        if not d.get("exceededTransferLimit") or not feats:
            return out
        offset += len(feats)


def explore_licking():
    _, t = http.get("https://explorelc.org/api/directory?limit=1000&depth=1", timeout=60)
    out = []
    for x in json.loads(t).get("docs", []):
        if not any(c.get("title") == "Food and Beverage" for c in x.get("categories") or []):
            continue
        addr = x.get("directoryAddress") or ""
        m = re.search(r",\s*([A-Za-z .]+),\s*OH", addr)
        out.append({"source": "Explore Licking County directory", "name": (x.get("directoryName") or "").strip(),
                    "address": addr, "city": m.group(1).strip() if m else (x.get("directoryTown") or "").title(),
                    "phone": x.get("directoryPhone") or "", "website": x.get("directoryWebsite") or "",
                    "category": "Food and Beverage"})
    return out


def visit_knox(food_words):
    _, t = http.get("https://www.visitknoxohio.org/sitemap.xml", timeout=30)
    out = []
    for loc in re.findall(r"<loc>([^<]+/places/[^<]+)</loc>", t):
        try:
            _, p = http.get(loc, timeout=20)
        except Exception:  # noqa: BLE001
            continue
        name = re.sub(r"<[^>]+>|\s+", " ", (re.findall(r"<h1[^>]*>(.*?)</h1>", p, re.S) or [""])[0]).strip()
        links = [u for u in re.findall(r'href="(https?://[^"]+)"', p) if not SKIP_LINK.search(u)]
        menu = bool(re.search(r"toasttab|/menu|order online", p, re.I))
        if not name or not (food_words.search(name) or menu):
            continue
        ph = PHONE.search(re.sub(r"<[^>]+>", " ", p))
        addr = re.search(r"destination=([^\"&]+)", p)
        out.append({"source": "Visit Knox County", "name": name,
                    "address": urllib.parse.unquote_plus(addr.group(1)) if addr and "%2C" not in addr.group(1) else "",
                    "city": "", "phone": "".join(ph.groups()) if ph else "", "website": links[0] if links else "",
                    "category": "Restaurant"})
    return out


def downtown_lancaster():
    _, p = http.get("https://www.destinationdowntownlancaster.com/eatdrink", timeout=30)
    out = []
    for href, text in re.findall(r'<a[^>]+href="(https?://[^"]+)"[^>]*>(.*?)</a>', p, re.S):
        name = re.sub(r"<[^>]+>|\s+", " ", text).strip()
        if name and len(name) < 60 and not SKIP_LINK.search(href) and "destinationdowntownlancaster" not in href:
            out.append({"source": "Destination Downtown Lancaster", "name": name, "address": "", "city": "Lancaster",
                        "phone": "", "website": href, "category": "Restaurant"})
    return out


def ohio_breweries():
    """Ohio Craft Brewers Association brewery pages: name, address (Google Maps link), brewery website."""
    path = os.path.join(os.path.dirname(CACHE), "ohio_breweries.json")
    if os.path.exists(path):
        return json.load(open(path))
    _, t = http.get("https://ohiocraftbeer.org/sitemap_index.xml", timeout=30)
    out = []
    for loc in re.findall(r"<loc>([^<]+/breweries/[^<]+)</loc>", t):
        try:
            _, p = http.get(loc, timeout=20)
        except Exception:  # noqa: BLE001
            continue
        name = re.sub(r"<[^>]+>|\s+", " ", (re.findall(r"<h1[^>]*>(.*?)</h1>", p, re.S) or [""])[0]).strip()
        m = re.search(r"google\.com/maps/place/([^/@\"]+)", p)
        addr = urllib.parse.unquote_plus(m.group(1)) if m else ""
        cm = re.search(r",\s*([A-Za-z .]+),\s*OH\b", addr)
        links = [u for u in re.findall(r'href="(https?://[^"]+)"', p)
                 if not SKIP_LINK.search(u) and not re.search(r"ohiocraftbeer|ocbapac|winterwarmer|googleapis", u)]
        out.append({"source": "Ohio Craft Brewers Association", "name": name, "address": addr,
                    "city": cm.group(1).strip() if cm else "", "phone": "", "website": links[0] if links else "",
                    "category": "Brewery"})
    json.dump(out, open(path, "w"))
    return out


def harvest(food_words, refresh=False):
    if os.path.exists(CACHE) and not refresh:
        return json.load(open(CACHE))
    recs = []
    for fn in (columbus_ph, explore_licking, lambda: visit_knox(food_words)):
        try:
            recs += fn()
        except Exception as e:  # noqa: BLE001 - one source failing must not stop the rest
            print(f"official source failed: {e}", file=sys.stderr)
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    json.dump(recs, open(CACHE, "w"))
    return recs
