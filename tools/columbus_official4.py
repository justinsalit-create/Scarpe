"""Fourth wave of Columbus-ring venue lists (found 2026-12-18).

Explore Licking County (Payload CMS JSON, Food and Beverage category), Visit Knox County (Statamic JSON, Eat and
Drink section), Short North Alliance (business sitemaps, Eat + Drink pages), PickYourOwn.org central Ohio farm pages
and LocalFarmMarkets.org Columbus (farm and market website links).

Same record shape as columbus_official.py. Sites that answered 403 or a bot check were left out (the ChamberMaster
chamber directories, Union County tourism, the USDA local food portal).
"""
import concurrent.futures as cf
import html
import json
import os
import re
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from columbus_official2 import CITY_ZIP, SKIP_LINK, clean_title, get, outbound, rec, resolve  # noqa: E402

CACHE = os.path.expanduser("~/.foodcontacts-cache/columbus/sources/official4.json")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"\(?\d{3}\)?[-. ]\d{3}[-. ]\d{4}")
ORDER = re.compile(r"toasttab|cloveronline|square\.site|order\.online|clover\.com|menufy|chownow|popmenu\.com/order|"
                   r"facebook|instagram|google\.|yelp", re.I)
MIXED = set()


def site(u):
    u = (u or "").strip()
    return "" if not u.startswith("http") or ORDER.search(u) else u


def licking():
    d = json.loads(get("https://explorelc.org/api/directory?limit=2000&depth=1") or "{}")
    out = []
    for x in d.get("docs", []):
        if not any(c.get("title") == "Food and Beverage" for c in x.get("categories") or [] if isinstance(c, dict)):
            continue
        out.append(rec("Explore Licking County", x.get("directoryName", ""), x.get("directoryAddress", ""),
                       website=site(x.get("directoryWebsite")), category="Food and drink"))
    return out


def knox():
    d = json.loads(get("https://visitknoxohio.org/api/collections/places/entries?limit=1000") or "{}")
    out = []
    for x in d.get("data", []):
        secs = " ".join(s.get("slug", "") for s in x.get("sections") or [] if isinstance(s, dict))
        if "eat-drink" not in secs and x.get("import_category") != "Eat & Drink":
            continue
        a = x.get("address_main") or {}
        web = site(x.get("import_url_main")) or next(
            (site(l.get("url")) for l in x.get("external_links") or [] if isinstance(l, dict) and site(l.get("url"))), "")
        r = rec("Visit Knox County", x.get("title", ""),
                f"{a.get('address_line_1', '')}, {a.get('city', '')}, OH {a.get('postal_code', '')}", a.get("city", ""),
                x.get("phone_number") or "", web, "Food and drink")
        ig = x.get("import_url_instagram") or ""
        if "instagram.com/" in ig:
            r["instagram"] = ig
        out.append(r)
    return out


def short_north():
    urls = []
    for n in (1, 2):
        urls += re.findall(r"<loc>(https://shortnorth\.org/businesses/[^<]+)</loc>",
                           get(f"https://shortnorth.org/business-sitemap{n}.xml"))

    def one(u):
        p = get(u)
        if 'category-primary" href="https://shortnorth.org/eat-drink/' not in p:
            return None
        t = re.search(r"<h1[^>]*>(.*?)</h1>", p, re.S)
        name = clean_title(t.group(1)) if t else ""
        if not name:
            return None
        text = re.sub(r"<[^>]+>", " ", p)
        m = CITY_ZIP.search(text)
        addr = ""
        if m:
            s = text[max(0, m.start() - 60):m.end()]
            addr = re.sub(r"\s+", " ", s).strip()
            addr = addr[re.search(r"\d", addr).start():] if re.search(r"\d", addr) else addr
            if "875 N High" in addr:  # the Alliance's own office address in the page footer
                addr = ""
        ph = PHONE.search(text)
        links = [l for l in outbound(p, name) if "shortnorth.org" not in l and site(l)]
        return rec("Short North Alliance", name, addr, "Columbus", ph.group(0) if ph else "",
                   links[0] if links else "", "Food and drink")

    with cf.ThreadPoolExecutor(8) as ex:
        return [r for r in ex.map(one, list(dict.fromkeys(urls))) if r]


PYO_PAGES = ["Franklin", "FairfieldHocking", "FayettePickawayRoss", "ClarkChampaignMadison", "LickingPerryMuskingum",
             "KnoxHolmesCoshotcton", "NorthwestSuburbs", "CrawfordMorrowRichland"]


def farm_links(source, urls):
    out, seen = [], set()
    for u in urls:
        p = html.unescape(get(u))
        for name, web in re.findall(r"\.php\?PAGGE=[^&\"]*&NAME=([^&\"]+)&URL=(https?[^\"\s]+)", p):
            name, web = urllib.parse.unquote(name), site(urllib.parse.unquote(web))
            dom = urllib.parse.urlparse(web).netloc.lower().removeprefix("www.")
            if not web or "Click" in name or "pickyourown" in web or "localfarmmarkets" in web or dom in seen:
                continue  # one listing per farm: later links on a domain are its hours, map or news pages
            seen.add(dom)
            out.append(rec(source, name, website=web, category="Farm market"))
    names = {x["website"]: x["name"] for x in out}
    got = resolve(out)
    for x in got:  # the listing's own name beats the homepage title ("Home")
        x["name"] = names.get(x["website"]) or x["name"]
        x["city"] = re.sub(r"^.*\b(Road|Rd|Street|St|Avenue|Ave|Pike|Lane|Ln|Drive|Dr|Pkwy|Highway|Hwy)\.? ", "",
                           x["city"], flags=re.I)
    return got


def harvest(refresh=False):
    if os.path.exists(CACHE) and not refresh:
        return json.load(open(CACHE))
    fns = [
        # Retired 2026-12-30: licking (explorelc.org): robots.txt disallows ClaudeBot and anthropic-ai.
        knox, short_north,
        # Retired 2026-12-30: PickYourOwn.org and LocalFarmMarkets.org: both robots.txt disallow ClaudeBot and
        # anthropic-ai. Not fetched again; master rows kept.
    ]
    recs = []
    for fn in fns:
        try:
            got = fn()
            print(f"official4 source: {len(got)} records", file=sys.stderr)
            recs += got
        except Exception as e:  # noqa: BLE001 - one source failing must not stop the rest
            print(f"official4 source failed: {e}", file=sys.stderr)
    for x in recs:
        x["mixed"] = x["source"] in MIXED
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    json.dump(recs, open(CACHE, "w"))
    return recs


if __name__ == "__main__":
    import collections
    r = harvest(refresh=True)
    print(collections.Counter(x["source"] for x in r))
    print(collections.Counter((x["source"], bool(x["website"])) for x in r))
    for s in dict.fromkeys(x["source"] for x in r):
        for x in [y for y in r if y["source"] == s][:3]:
            print(s, "|", x["name"], "|", x["city"], "|", x["address"][:50], "|", x["website"])
