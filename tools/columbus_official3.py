"""Third wave of Columbus-ring venue lists (found 2026-12-18): town-centre associations and visitor bureaus.

Uptown Westerville and Main Street Delaware (GeoDirectory REST), Downtown Newark Association (detail pages show
emails), Destination Mansfield (WordPress REST), Downtown Mansfield dine page, Downtown Bellefontaine, Visit
Zanesville and Downtown Zanesville, Visit Greater Springfield, Discover Perry County, Explore Granville, Denison
University's Granville restaurant guide, Historic Dublin Business Association, Olde Pickerington Village, and
Experience Worthington (EmbedDirectory JSON, names and addresses only).

Same record shape as columbus_official.py. Sites that answered 403 or a bot check were left out.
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

CACHE = os.path.expanduser("~/.foodcontacts-cache/columbus/sources/official3.json")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"\(?\d{3}\)?[-. ]\d{3}[-. ]\d{4}")
GENERIC = re.compile(r"^(explore|food (&|and) drink|things to do|where to eat|dining|eat|home|visit\b.*|"
                     r"places to (eat|stay|shop)|shop|stay|events?|restaurants?|directory|members?)?$", re.I)
MIXED = {"Visit Zanesville", "Downtown Zanesville", "Visit Greater Springfield", "Discover Perry County", "Explore Granville", "Denison University Granville guide", "Historic Dublin Business Association", "Olde Pickerington Village", "Destination Mansfield"}


def geodir(source, base, cat_slugs, city):
    out, page = [], 1
    while page < 10:
        try:
            items = json.loads(get(f"{base}/wp-json/geodir/v2/places?per_page=100&page={page}"))
        except ValueError:
            break
        if not isinstance(items, list) or not items:
            break
        for x in items:
            cats = " ".join(c.get("slug", "") for c in x.get("post_category") or [] if isinstance(c, dict))
            if not any(s in cats for s in cat_slugs):
                continue
            t = x.get("title") or {}
            out.append(rec(source, t.get("rendered", "") if isinstance(t, dict) else str(t),
                           f"{x.get('street', '')}, {x.get('city', city)}, OH {x.get('zip', '')}", x.get("city") or city,
                           x.get("phone") or "", x.get("website") or "", "Food and drink", x.get("email") or ""))
        page += 1
    return out


def details(source, listing_urls, link_re, city, category="Food and drink"):
    """Listing pages -> detail pages: name, website, email, phone, address."""
    urls = []
    for u in listing_urls:
        p = get(u)
        urls += [urllib.parse.urljoin(u, html.unescape(h)) for h in re.findall(r'href="([^"#]+)"', p)
                 if re.search(link_re, urllib.parse.urljoin(u, html.unescape(h)))]
    urls = list(dict.fromkeys(urls))

    def one(u):
        p = get(u)
        if not p:
            return None
        t = re.search(r"<h1[^>]*>(.*?)</h1>", p, re.S) or re.search(r"<title[^>]*>(.*?)</title>", p, re.S)
        name = clean_title(t.group(1)) if t else ""
        if GENERIC.match(name):
            t2 = re.search(r"<title[^>]*>(.*?)</title>", p, re.S)
            name = clean_title(t2.group(1)) if t2 else ""
            if GENERIC.match(name):
                return None
        text = re.sub(r"<[^>]+>", " ", p)
        m = CITY_ZIP.search(text)
        town = (m.group(1).strip().split()[-1] if m else city) or "Zanesville"
        name = re.sub(rf"\s+(?:[A-Z][a-z]+ )?{re.escape(town)},? OH$|\s+OH$", "", name).strip()
        ph = PHONE.search(text)
        host = urllib.parse.urlparse(u).netloc
        links = [l for l in outbound(p, name) if host not in l and not re.search(
            r"microsoft\.com|visitzanesville|downtownzanesville|greaterspringfield|columbuszoo|ohio\.org", l)]
        ems = [e for e in EMAIL.findall(html.unescape(p)) if host.removeprefix("www.").split(".")[0] not in e
               and not re.search(r"\.(png|jpe?g|gif|webp)$|@email\.com$|@example\.|greaterspringfield|"
                                 r"microsoft\.com|visitzanesville|downtownzanesville|zmchamber", e)]
        return rec(source, name, m.group(0) if m else "", m.group(1).strip() if m else city,
                   ph.group(0) if ph else "", links[0] if links else "", category, ems[0] if ems else "")

    with cf.ThreadPoolExecutor(4) as ex:
        return [r for r in ex.map(one, urls) if r and r["name"]]


def link_only(source, urls, category="Food and drink"):
    """Pages that just link out to venue sites: the site's own homepage gives the name and an Ohio address."""
    out = []
    for u in urls:
        p = get(u)
        host = urllib.parse.urlparse(u).netloc
        for href, text in re.findall(r'<a[^>]+href="(https?://[^"]+)"[^>]*>(.*?)</a>', p, re.S):
            if SKIP_LINK.search(href) or host in href or re.search(r"\.(css|js|png|jpe?g|pdf)(\?|$)", href):
                continue
            out.append(rec(source, re.sub(r"<[^>]+>|\s+", " ", text).strip(), website=html.unescape(href),
                           category=category))
    seen = set()
    return resolve([x for x in out if not (x["website"] in seen or seen.add(x["website"]))])


def worthington():
    try:
        d = json.loads(get("https://embeddirectory.com/api/widget/widget_X6yFz6PuUgxcbVCr/items"))
    except ValueError:
        return []
    items = d if isinstance(d, list) else d.get("items") or d.get("data") or []
    out = []
    for x in items:
        if not isinstance(x, dict):
            continue
        name = x.get("name") or x.get("title") or ""
        addr = x.get("address") or x.get("formatted_address") or ""
        out.append(rec("Experience Worthington", name, str(addr), "Worthington", category="Food and drink"))
    return out


def mansfield_partners():
    urls = []
    for c in (2933, 5988, 12930):
        try:
            items = json.loads(get(f"https://destinationmansfield.com/wp-json/wp/v2/partner?partner-category={c}&per_page=100"))
        except ValueError:
            continue
        urls += [x.get("link") for x in items if isinstance(x, dict) and x.get("link")]
    return detail_urls("Destination Mansfield", list(dict.fromkeys(urls)), "Mansfield")


def detail_urls(source, urls, city):
    """Like details(), for a known list of detail-page URLs."""
    return details(source, [], r"$^", city) if not urls else _details_from(source, urls, city)


def _details_from(source, urls, city):
    page = "".join(f'<a href="{u}"></a>' for u in urls)
    import tempfile
    # reuse details() by giving it an in-memory listing: patch get for the fake listing URL
    global get
    real = get
    fake = "about:listing"
    get = lambda u, timeout=40: page if u == fake else real(u, timeout)  # noqa: E731
    try:
        return details(source, [fake], r"^https?://", city)
    finally:
        get = real


def harvest(refresh=False):
    if os.path.exists(CACHE) and not refresh:
        return json.load(open(CACHE))
    fns = [
        lambda: geodir("Uptown Westerville", "https://uptownwestervilleinc.com", ["food"], "Westerville"),
        lambda: geodir("Main Street Delaware", "https://www.mainstreetdelaware.com", ["dining"], "Delaware"),
        # Retired 2026-12-30: Downtown Newark Association (downtownnewarkoh.com) now answers 403. Rows kept.
        # Retired 2026-12-30: mansfield_partners (destinationmansfield.com): robots.txt disallows ClaudeBot and
        # anthropic-ai. Rows kept.
        lambda: link_only("Downtown Mansfield", ["https://www.shopdineexploreandmore.com/dine"]),
        lambda: details("Downtown Bellefontaine", ["https://www.downtownbellefontaine.com/food-drinks"],
                        r"/businesses/[a-z0-9-]+/?$", "Bellefontaine"),
        lambda: details("Visit Zanesville", [f"https://www.visitzanesville.com/Explore/Locations/{n}/" for n in
                                             (14, 13, 36, 37, 20)], r"/Explore/Destinations/\d+/", "Zanesville"),
        lambda: details("Downtown Zanesville",
                        ["https://www.downtownzanesville.com/Explore/Locations/45/Where-To-Eat/Downtown/"],
                        r"/Explore/Destinations/\d+/", "Zanesville"),
        lambda: details("Visit Greater Springfield", ["https://www.visitgreaterspringfield.com/where-to-eat"],
                        r"visitgreaterspringfield\.com/[a-z0-9]+(-[a-z0-9]+)+/?$", "Springfield"),
        lambda: details("Discover Perry County", ["https://discoverperrycounty.com/food-and-beverage/"],
                        r"/directory/[a-z0-9-]+/?$", ""),
        # Retired 2026-12-30: Explore Granville (squarespace): robots.txt names ClaudeBot and anthropic-ai. Rows kept.
        lambda: link_only("Denison University Granville guide",
                          ["https://denison.edu/campus/granville-and-beyond/restaurants"]),
        lambda: link_only("Historic Dublin Business Association", ["https://historicdublin.org/members/"]),
        lambda: link_only("Olde Pickerington Village", ["https://pickeringtonvillage.com/membership-directory"]),
        worthington,
    ]
    recs = []
    for fn in fns:
        try:
            got = fn()
            print(f"official3 source: {len(got)} records", file=sys.stderr)
            recs += got
        except Exception as e:  # noqa: BLE001 - one source failing must not stop the rest
            print(f"official3 source failed: {e}", file=sys.stderr)
    for x in recs:
        x["mixed"] = x["source"] in MIXED
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    json.dump(recs, open(CACHE, "w"))
    return recs


if __name__ == "__main__":
    import collections
    r = harvest(refresh=True)
    print(collections.Counter(x["source"] for x in r))
    for s in dict.fromkeys(x["source"] for x in r):
        for x in [y for y in r if y["source"] == s][:2]:
            print(s, "|", x["name"], "|", x["city"], "|", x["website"], "|", x["email"])
