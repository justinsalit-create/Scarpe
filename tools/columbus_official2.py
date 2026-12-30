"""Second wave of official and visitor-bureau venue lists inside the Columbus ring (found 2026-12-18).

- Visit Delaware Ohio (WordPress REST, food-and-drink category): name, address, phone, website.
- Explore Hocking Hills (food-drink pages, schema.org FoodEstablishment JSON-LD): name, address, phone, email.
- Ohio Wine Producers Association (one page per winery): name, address, phone, website.
- Ohio Distillers Guild distilleries page: names and websites.
- Visit Grove City partner directory, Visit Gahanna destinations: names and websites.
- Visit Champaign County dine / wine-trail pages, Experience Logan County dining pages: websites.
- City of Dublin restaurants (open ArcGIS layer): active restaurant names and addresses.

Returns plain records {source, name, address, city, phone, website, category, email}. No login, nothing
submitted, no bot checks touched (sources that answered with a bot check were left out).
"""
import concurrent.futures as cf
import html
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from londonfood import http  # noqa: E402

CACHE = os.path.expanduser("~/.foodcontacts-cache/columbus/sources/official2.json")
SKIP_LINK = re.compile(r"facebook|instagram|twitter|google|issuu|toasttab|tiktok|youtube|doordash|grubhub|"
                       r"ubereats|yelp|tripadvisor|squarespace|mapbox|weebly|wix\.com|apple\.com|pinterest|"
                       r"linkedin|visitdelohio|explorehockinghills|ohiowines|ohiodistillersguild|visitgrovecity|"
                       r"visitgahanna|visitchampaignohio|experiencelogancounty|ohio\.(gov|org)|w3\.org|schema\.org|"
                       r"imgix|sqspcdn|visitvintageohio|tinyurl|bit\.ly|gstatic|jquery|cloudflare|typekit|fonts\.|wordpress|simpleview|cdn|addtoany|sharethis", re.I)
CITY_ZIP = re.compile(r"((?:[A-Z][a-z']+\.? ){0,2}[A-Z][a-z']+),?\s+(?:OH|Ohio)\.?,?\s+(4[34]\d{3})")


def get(url, timeout=40):
    try:
        st, t = http.get(url, timeout=timeout)
        return t or ""
    except Exception:  # noqa: BLE001
        return ""


def rec(source, name, address="", city="", phone="", website="", category="", email=""):
    if not city:
        m = CITY_ZIP.search(address or "")
        city = m.group(1).strip().split(",")[-1].strip() if m else ""
    return {"source": source, "name": html.unescape(re.sub(r"<[^>]+>", "", name or "")).strip(),
            "address": address or "", "city": city.title(), "phone": phone or "", "website": website or "",
            "category": category, "email": email or ""}


def outbound(page, name=""):
    links = list(dict.fromkeys(html.unescape(u) for u in re.findall(r'href="(https?://[^"]+)"', page)
                               if not SKIP_LINK.search(u) and not re.search(r"\.(css|js|png|jpe?g|ico|svg|pdf)(\?|$)", u)))
    words = [w for w in re.findall(r"[a-z]{4,}", name.lower()) if w not in ("winery", "wines", "vineyard", "vineyards",
                                                                             "cellars", "company", "restaurant")]
    hit = [u for u in links if any(w in u.lower().split("/")[2] for w in words)]
    return hit or ([] if words else links)


def clean_title(t):
    t = html.unescape(re.sub(r"<[^>]+>", "", t or "")).strip()
    return re.split(r"\s+[|\u2014\u2013-]\s+", t)[0].strip()


def resolve(records, workers=8):
    """Link-only records: read the venue's own homepage for its name (page title) and an Ohio address."""
    def one(x):
        p = get(x["website"], timeout=25)
        m = CITY_ZIP.search(re.sub(r"<[^>]+>", " ", p))
        t = re.search(r"<title[^>]*>(.*?)</title>", p, re.S)
        if not m or not t:
            return None
        x = dict(x, name=clean_title(t.group(1)) or x["name"], address=m.group(0), city=m.group(1).strip().title())
        return x
    with cf.ThreadPoolExecutor(workers) as ex:
        return [x for x in ex.map(one, records) if x]


def delaware():
    out, page = [], 1
    while True:
        t = get(f"https://www.visitdelohio.com/wp-json/wp/v2/destination?delco-categories=260&per_page=100&page={page}")
        try:
            items = json.loads(t)
        except ValueError:
            break
        if not isinstance(items, list) or not items:
            break
        for x in items:
            std = ((x.get("delco") or {}).get("standard") or {}) if isinstance(x.get("delco"), dict) else {}
            addr = ", ".join(str(std.get(k) or "") for k in ("address", "address_1", "street") if std.get(k))
            city = str(std.get("city") or "")
            out.append(rec("Visit Delaware Ohio", (x.get("title") or {}).get("rendered", ""),
                           addr + (f", {city}, OH {std.get('zip') or ''}" if city else ""), city,
                           str(std.get("phone") or ""), str(std.get("url_website") or ""), "Food and drink"))
        page += 1
    return out


def hocking():
    sm = get("https://www.explorehockinghills.com/sitemap")
    urls = sorted(set(u for u in re.findall(r'https://www\.explorehockinghills\.com/food-drink/[^"<\s]+/[^"<\s]+/?',
                                             sm) if u.count("/") >= 6))
    def one(u):
        p = get(u)
        for blk in re.findall(r'<script[^>]+ld\+json[^>]*>(.*?)</script>', p, re.S):
            try:
                d = json.loads(blk)
            except ValueError:
                continue
            for x in d if isinstance(d, list) else d.get("@graph", [d]):
                if not isinstance(x, dict) or "FoodEstablishment" not in str(x.get("@type")) and \
                        "Restaurant" not in str(x.get("@type")):
                    continue
                a = x.get("address") or {}
                a = a if isinstance(a, dict) else {}
                same = x.get("sameAs") or []
                same = [same] if isinstance(same, str) else same
                site = x.get("url") if x.get("url") and "explorehockinghills" not in x.get("url") else ""
                site = site or next((s for s in same if not SKIP_LINK.search(s)), "")
                ems = re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", str(x.get("email") or ""))
                return [rec("Explore Hocking Hills", x.get("name", ""),
                            f"{a.get('streetAddress', '')}, {a.get('addressLocality', '')}, OH {a.get('postalCode', '')}",
                            a.get("addressLocality", ""), str(x.get("telephone") or ""), site, "Food and drink", e)
                        for e in (ems or [""])]
        return []
    with cf.ThreadPoolExecutor(4) as ex:
        return [r for lst in ex.map(one, urls) for r in lst]


def ohiowines():
    sm = get("https://www.ohiowines.org/sitemap.xml")
    urls = [u for u in re.findall(r"<loc>(https://www\.ohiowines\.org/[a-z0-9-]+)</loc>", sm)
            if not re.search(r"/(events?|wine-201|about|contact|blog|news|trails?|members?|shop|cart|search|"
                             r"privacy|terms|home|map|calendar|press|sponsors?|join|resources)$", u)]
    def one(u):
        p = get(u)
        text = re.sub(r"<[^>]+>", " ", p)
        m = CITY_ZIP.search(text)
        if not m:
            return []
        name = re.search(r"<title>([^<]+)", p)
        name = clean_title(name.group(1)) if name else ""
        if not name or re.search(r"tidbits|hall of fame|award|grant|newsletter|trail|calendar|event", name, re.I):
            return []
        links = outbound(p, name)
        ph = re.search(r"\(?\d{3}\)?[-. ]\d{3}[-. ]\d{4}", text)
        if not links:
            return []
        return [rec("Ohio Wine Producers Association", name,
                    m.group(0), m.group(1).strip(), ph.group(0) if ph else "", links[0] if links else "", "Winery")]
    with cf.ThreadPoolExecutor(4) as ex:
        return [r for lst in ex.map(one, urls) for r in lst]


def link_pages(source, urls, category):
    """Pages that list venues as outbound links: one record per link (name from the link text)."""
    out = []
    for u in urls:
        p = get(u)
        for href, text in re.findall(r'<a[^>]+href="(https?://[^"]+)"[^>]*>(.*?)</a>', p, re.S):
            text = re.sub(r"<[^>]+>|\s+", " ", text).strip()
            if SKIP_LINK.search(href) or len(text) > 80 or re.search(r"\.(css|js|png|jpe?g|ico)(\?|$)", href):
                continue
            out.append(rec(source, text, website=html.unescape(href), category=category))
    seen = set()
    out = [x for x in out if not (x["website"] in seen or seen.add(x["website"]))]
    return resolve(out)


def sitemap_profiles(source, sitemap, pat, category, city=""):
    sm = get(sitemap)
    urls = sorted(set(html.unescape(u) for u in re.findall(r"<loc>([^<]+)</loc>", sm) if re.search(pat, u)))
    def one(u):
        p = get(u)
        t = re.search(r"<title>([^<]+)", p)
        text = re.sub(r"<[^>]+>", " ", p)
        m = CITY_ZIP.search(text)
        ph = re.search(r"\(?\d{3}\)?[-. ]\d{3}[-. ]\d{4}", text)
        name = re.sub(r"\s+(?:[A-Z][a-z]+ ){0,2}OH$", "", clean_title(t.group(1)) if t else "")
        links = outbound(p, name)
        return [rec(source, name, m.group(0) if m else "", m.group(1).strip() if m else city,
                    ph.group(0) if ph else "", links[0] if links else "", category)]
    with cf.ThreadPoolExecutor(4) as ex:
        return [r for lst in ex.map(one, urls) for r in lst]


def dublin():
    base = "https://services1.arcgis.com/NqY8dnPSEdMJhuRw/arcgis/rest/services/Dublin_Restaurants_/FeatureServer/"
    out = []
    for layer in range(0, 3):
        t = get(base + f"{layer}/query?where=1%3D1&outFields=*&f=json")
        try:
            feats = json.loads(t).get("features", [])
        except ValueError:
            continue
        for f in feats:
            a = f.get("attributes", {})
            vals = {k.lower(): v for k, v in a.items()}
            if str(vals.get("businessstatus", "Active")).lower() != "active":
                continue
            name = next((vals[k] for k in vals if "name" in k and vals[k]), "")
            addr = next((vals[k] for k in vals if "address" in k and vals[k]), "")
            out.append(rec("City of Dublin restaurants", str(name).title(), f"{addr}, Dublin, OH", "Dublin",
                           category="Restaurant"))
        if out:
            break
    return out


MIXED = {"Visit Grove City", "Visit Gahanna", "Visit Champaign County", "Experience Logan County"}


def harvest(refresh=False):
    if os.path.exists(CACHE) and not refresh:
        return json.load(open(CACHE))
    fns = [delaware, hocking, ohiowines,
           # Retired 2026-12-30: Ohio Distillers Guild (ohiodistillersguild.org): robots.txt names ClaudeBot and
           # anthropic-ai among AI user agents. Not fetched again; master rows kept.
           lambda: sitemap_profiles("Visit Grove City", "https://visitgrovecity.com/sitemaps-1-section-partnerDirectory-1-sitemap.xml",
                                    r"/directory/[^/]+/?$", "Food and drink", "Grove City"),
           lambda: sitemap_profiles("Visit Gahanna", "https://www.visitgahanna.com/sitemap.xml",
                                    r"/Explore/Destinations/", "Food and drink", "Gahanna"),
           lambda: link_pages("Visit Champaign County", ["https://www.visitchampaignohio.com/dine.html",
                                                          "https://www.visitchampaignohio.com/wine-trail.html"],
                              "Food and drink"),
           lambda: link_pages("Experience Logan County", [f"https://www.experiencelogancounty.com/{p}.html" for p in
                                                           ("breakfast", "lunch", "dinner", "dessert", "drinks",
                                                            "ice-cream-trail", "the-logan-county-pizza-bracket")],
                              "Food and drink"),
           dublin]
    recs = []
    for fn in fns:
        try:
            got = fn()
            print(f"official2 source: {len(got)} records", file=sys.stderr)
            recs += got
        except Exception as e:  # noqa: BLE001 - one source failing must not stop the rest
            print(f"official2 source failed: {e}", file=sys.stderr)
    for x in recs:  # all-business directories: a new venue needs a food word in its name (sweep checks it)
        x["mixed"] = x["source"] in MIXED
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    json.dump(recs, open(CACHE, "w"))
    return recs


if __name__ == "__main__":
    for r in harvest(refresh=True)[:5]:
        print(r)
