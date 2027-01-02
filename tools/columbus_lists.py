"""Columbus lane: restaurant contacts from public local directories (visitor bureau, chambers, blogs).

Each source gives name, and where published: email, website, phone, address. Results are cached per source in
~/.foodcontacts-cache/columbus/lists/<source>.json; `--merge` folds them into the master: an entry that matches
a listed venue (same name nearby, or same website domain) fills that venue's blanks; an entry with no match is
added as a new venue. Every email must pass the MX check and is never invented. Research only: no forms sent.
"""

import argparse
import csv
import html
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from londonfood import emails, http, validate  # noqa: E402

OUT = "/home/user/hmm-partner-finder/muse-claude-handoffs/results/columbus"
CACHE = os.path.expanduser("~/.foodcontacts-cache/columbus")
LISTS = os.path.join(CACHE, "lists")
UA = {"User-Agent": "foodcontacts-research/1.0"}
FOOD_TYPES = {"FoodEstablishment", "Restaurant", "CafeOrCoffeeShop", "Bakery", "BarOrPub", "Brewery", "Winery",
              "Distillery", "FastFoodRestaurant", "IceCreamShop"}


def get(url, delay=2.0, timeout=30):
    time.sleep(delay)
    return http.get(url, timeout=timeout, headers=UA)[1]


def ld_blocks(page):
    out = []
    for blob in re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', page, re.S):
        try:
            d = json.loads(blob)
        except ValueError:
            continue
        stack = [d]
        while stack:
            x = stack.pop()
            if isinstance(x, list):
                stack += x
            elif isinstance(x, dict):
                out.append(x)
                stack += [v for k, v in x.items() if k == "@graph"]
    return out


def experience_columbus():
    base = "https://www.experiencecolumbus.com"
    sm = get(base + "/sitemap.xml")
    urls = list(dict.fromkeys(re.findall(r"<loc>(https://www\.experiencecolumbus\.com/listing/[^<]+)</loc>", sm)))
    out = []
    for n, u in enumerate(urls, 1):
        try:
            page = get(u)
        except Exception:  # noqa: BLE001
            continue
        biz = next((b for b in ld_blocks(page) if set([b.get("@type")] if isinstance(b.get("@type"), str)
                                                        else b.get("@type") or []) & FOOD_TYPES), None)
        if not biz:
            continue
        a = biz.get("address") or {}
        geo = biz.get("geo") or {}
        web = re.search(r'"weburl":"(https?:[^"]+)"', page)
        out.append({"name": biz.get("name", "").strip(), "email": (biz.get("email") or "").strip().lower(),
                    "website": web.group(1).replace("\\/", "/") if web else "", "phone": biz.get("telephone", ""),
                    "address": a.get("streetAddress", ""), "city": a.get("addressLocality", ""),
                    "lat": geo.get("latitude"), "lon": geo.get("longitude"), "source": u})
        if n % 100 == 0:
            print(f"  experiencecolumbus {n}/{len(urls)}: {len(out)} food listings", flush=True)
    return out


SOURCES = {"experiencecolumbus": (experience_columbus, "Experience Columbus visitor bureau listing")}


# x.com, tock, resy and apple.com only as the whole domain name: "hudsonandessex.com", "spiritroomphx.com",
# "woodstockbakery.com" and "bigapple.com" are venues' own sites
SKIP_DOMAINS = re.compile(r"google\.|facebook|instagram|twitter|(?<![\w-])x\.com|linkedin|youtube|tiktok|pinterest|"
                          r"yelp|tripadvisor|opentable|(?<![\w-])resy\.com|(?<![\w-])(?:explore)?tock\.com|"
                          r"doordash|ubereats|grubhub|amazon|(?<![\w-])apple\.com|"
                          r"wikipedia|dispatch\.com|columbusnavigator|chamberhive|wordpress|gravatar|"
                          r"eventbrite|ticketmaster|spotify|mailchimp|bit\.ly|linktr\.ee|squareup\.com/gift|(?<![\w-])order\.online", re.I)


def chamberhive(base, category):
    page = get(f"{base}/directory?category={category}")
    out = []
    for lid in dict.fromkeys(re.findall(r'href="/directory/listings/(\d+)"', page)):
        u = f"{base}/directory/listings/{lid}"
        try:
            pg = get(u)
        except Exception:  # noqa: BLE001
            continue
        name = re.search(r'<h1[^>]*>\s*([^<]+)', pg)
        own = urllib.parse.urlparse(base).netloc.removeprefix("www.")
        webs = [h for h in re.findall(r'href="(https?://[^"]+)"', pg) if own not in h and not SKIP_DOMAINS.search(h)
                and not re.search(r"worthington|businessworth|mcconnellarts", h)]
        mails = [m for m in re.findall(r'mailto:([^"?]+)', pg) if own.split(".")[0] not in m]
        out.append({"name": name.group(1).strip() if name else "", "email": (mails[0] if mails else "").lower(),
                    "website": webs[0] if webs else "", "phone": "", "address": "", "city": "", "source": u})
    return out


NAV_FOOD = re.compile(r"best-|restaurant|food|eat|brunch|coffee|bakery|bakeries|pizza|taco|burger|bbq|barbecue|"
                      r"diner|dessert|ice-cream|brew|bar|patio|dining|sushi|ramen|wing|chicken|sandwich|donut", re.I)


def navigator():
    base = "https://www.columbusnavigator.com"
    posts = []
    for n in range(1, 30):
        try:
            sm = get(f"{base}/post-sitemap{n}.xml")
        except Exception:  # noqa: BLE001
            break
        locs = re.findall(r"<loc>(https://www\.columbusnavigator\.com/[^<]+)</loc>", sm)
        if not locs:
            break
        posts += [u for u in locs if NAV_FOOD.search(u.rsplit("/", 2)[-2]) and "closures" not in u]
    out, seen = [], set()
    for u in posts:
        try:
            pg = get(u)
        except Exception:  # noqa: BLE001
            continue
        body = pg.split('class="entry-content', 1)[-1].split('class="entry-footer', 1)[0]
        for href, txt in re.findall(r'<a\s[^>]*?href="(https?://[^"]+)"[^>]*>(.*?)</a>', body, re.S):
            name = re.sub(r"<[^>]+>|&#\d+;|&amp;", lambda m: "&" if m.group(0) == "&amp;" else "", txt).strip()
            d = urllib.parse.urlparse(href).netloc.lower().removeprefix("www.")
            if SKIP_DOMAINS.search(href) or not name or len(name) > 60 or d in seen \
                    or re.search(r"^(here|this|website|menu|read|click|link|instagram|facebook)", name, re.I):
                continue
            seen.add(d)
            out.append({"name": name, "email": "", "website": href.split("?")[0], "phone": "", "address": "",
                        "city": "", "source": u})
    return out


SOURCES.update({
    "worthington_chamber": (lambda: chamberhive("https://www.worthingtonchamber.org", "restaurants-food-beverages"),
                            "Worthington Area Chamber of Commerce directory"),
    "navigator": (navigator, "Columbus Navigator restaurant guides"),
})


def mainstreet_delaware():
    """Main Street Delaware (downtown Delaware OH) "Dining & Spirits" directory. robots.txt allows all with
    Crawl-delay 10, which is kept. Each place page has schema.org LocalBusiness (name, address, geo, website in
    sameAs) and a tel: link; a published mailto is taken only if it is not the association's own."""
    base = "https://www.mainstreetdelaware.com"
    urls = []
    for n in range(1, 10):
        try:
            pg = get(f"{base}/places/category/dining-spirits/" + (f"page/{n}/" if n > 1 else ""), delay=10)
        except Exception:  # noqa: BLE001
            break
        got = [u for u in re.findall(r'href="(https://www\.mainstreetdelaware\.com/places/united-states/[^"]+)"', pg)
               if "/dining-spirits/" in u and u not in urls]
        if not got:
            break
        urls += list(dict.fromkeys(got))
    out = []
    for u in urls:
        try:
            pg = get(u, delay=10)
        except Exception:  # noqa: BLE001
            continue
        biz = next((b for b in ld_blocks(pg) if b.get("@type") == "LocalBusiness"), None)
        if not biz:
            continue
        a, geo = biz.get("address") or {}, biz.get("geo") or {}
        same = biz.get("sameAs") or []
        same = [same] if isinstance(same, str) else same
        webs = [h for h in same if h.startswith("http") and not SKIP_DOMAINS.search(h)]
        tel = re.search(r'href="tel:([^"]+)"', pg)
        mails = [m for m in re.findall(r'mailto:([^"?]+)', pg) if "mainstreetdelaware" not in m.lower()]
        out.append({"name": re.sub(r"&#8217;|&#039;", "'", biz.get("name", "")).replace("&amp;", "&").strip(),
                    "email": (mails[0] if mails else "").strip().lower(), "website": webs[0] if webs else "",
                    "phone": tel.group(1) if tel else "", "address": a.get("streetAddress", ""),
                    "city": a.get("addressLocality", "") or "Delaware", "lat": geo.get("latitude"),
                    "lon": geo.get("longitude"), "source": u})
    return out


SOURCES["mainstreet_delaware"] = (mainstreet_delaware, "Main Street Delaware dining directory")


def visit_zanesville():
    """Zanesville-Muskingum County Convention & Visitors Bureau "Where To Eat" and breweries/wineries listings
    (visitzanesville.com, plain HTML; the site serves no robots.txt, so nothing is disallowed). Each destination
    page shows the venue's address, tel: link, a mailto the venue published and its website; the map embed holds
    the coordinates. The bureau's own links (footer, partners) are left out."""
    base = "https://www.visitzanesville.com"
    cats = ["13/Where-To-Eat/Coffee-Shops--Bakeries", "14/Where-To-Eat/Restaurants",
            "20/What-To-Do/Breweries--Wineries", "36/Where-To-Eat/Hometown-Flavor"]
    urls = []
    for c in cats:
        try:
            pg = get(f"{base}/Explore/Locations/{c}/")
        except Exception:  # noqa: BLE001
            continue
        urls += [u for u in dict.fromkeys(re.findall(r'href="(/Explore/Destinations/\d+/[^"]+)"', pg)) if u not in urls]
    out = []
    for u in urls:
        try:
            pg = get(base + u)
        except Exception:  # noqa: BLE001
            continue
        main = pg[pg.find("<main"):pg.find("</main>")]
        name = re.search(r"<h3>([^<]+)</h3>", main)
        if not name:
            continue
        addr = re.search(r'fa-map-marker.*?<a href="[^"]*"[^>]*>([^<]+)</a>', main, re.S)
        tel = re.search(r'href="tel:([^"]+)"', main)
        mail = re.search(r'href="mailto:([^"?]+)"', main)
        web = re.search(r'fa-globe.*?<a href="(https?://[^"]+)"', main, re.S)
        geo = re.search(r"!2d(-?[0-9.]+)!3d(-?[0-9.]+)", main)
        parts = [x.strip() for x in (addr.group(1) if addr else "").replace("&nbsp;", " ").split(",")]
        website = web.group(1) if web and not SKIP_DOMAINS.search(web.group(1)) else ""
        out.append({"name": html_text(name.group(1)), "email": (mail.group(1) if mail else "").strip().lower(),
                    "website": website, "phone": tel.group(1) if tel else "", "address": parts[0],
                    "city": parts[1] if len(parts) > 2 else "Zanesville",
                    "lat": float(geo.group(2)) if geo else None, "lon": float(geo.group(1)) if geo else None,
                    "source": base + u})
    return out


def html_text(s):
    s = re.sub(r"&#8217;|&#039;|&#39;|&#x27;", "'", s).replace("&amp;", "&").replace("&nbsp;", " ")
    return s.replace("&quot;", '"').strip()


SOURCES["visit_zanesville"] = (visit_zanesville, "Visit Zanesville (Muskingum County CVB) dining listings")


# Retired 2026-12-30: visit_pickaway (pickaway.com). Its robots.txt now has "User-agent: ClaudeBot /
# Disallow: /" (and GPTBot). Not fetched again; the 10 master rows it gave are kept, not deleted.

EASTON_NONFOOD = re.compile(r"^amc\b|capital one|^rh\b|funny bone|^life time\b", re.I)


def easton():
    """Easton Town Center (Columbus) dining directory. robots.txt allows all but paginated, search and calendar
    URLs, names no AI agents, and asks Crawl-delay 10, which is kept. The /dining/ page lists the dining tenant
    pages; a tenant page is kept only if its main element carries a tenant-category-dining class. The page shows
    the tenant's name, phone, address and a "Connect online" link to its own website."""
    import html as _html
    base = "https://eastontowncenter.com"
    pg = get(base + "/dining/", delay=10)
    urls = list(dict.fromkeys(re.findall(r'href="(https://eastontowncenter\.com/tenant/[^"#?]+/)"', pg)))
    print(f"  easton: {len(urls)} dining tenant pages", flush=True)
    out = []
    for n, u in enumerate(urls, 1):
        if n % 20 == 0:
            print(f"  easton {n}/{len(urls)}, {len(out)} kept", flush=True)
        try:
            pg = get(u, delay=10, timeout=60)
        except Exception:  # noqa: BLE001
            continue
        if "tenant-category-dining" not in pg:
            continue
        name = re.search(r'<h1 class="elementor-heading-title[^"]*">([^<]+)</h1>', pg)
        if not name or EASTON_NONFOOD.search(_html.unescape(name.group(1))):
            continue
        tel = re.search(r'class="tenant-phone-h2">\s*<a href="tel:([^"]+)"', pg)
        addr = re.search(r'class="tenant-address-text-h2">\s*([^<]+?)\s*</h2>', pg)
        web = re.search(r'<a href="(https?://[^"]+)"[^>]*>Connect online with', pg)
        website = _html.unescape(web.group(1)) if web else ""
        if SKIP_DOMAINS.search(website) or "eastontowncenter.com" in website:
            website = ""
        website = re.sub(r"[?#].*$", "", website)
        a = _html.unescape(addr.group(1)) if addr else ""
        a = re.sub(r",?\s*Columbus,?\s*(?:OH|Ohio)\b.*$", "", a).strip(" ,")
        mails = [m for m in re.findall(r'mailto:([^"?]+)', pg) if "eastontowncenter" not in m.lower()]
        out.append({"name": _html.unescape(name.group(1)).replace("\u2019", "'").strip(),
                    "email": (mails[0] if mails else "").strip().lower(), "website": website,
                    "phone": tel.group(1).strip() if tel else "", "address": a, "city": "Columbus",
                    "lat": None, "lon": None, "source": u})
    return out


SOURCES["easton"] = (easton, "Easton Town Center dining directory")

NORTH_MARKET_SITES = {"Downtown": ("59 Spruce St", "Columbus"), "Bridge Park": ("6750 Longshore St", "Dublin")}


def north_market():
    """North Market (public food market, Downtown Columbus and Bridge Park Dublin) merchants. robots.txt allows
    all but WooCommerce/admin paths and names no AI agents. merchant-sitemap.xml lists the merchant pages; each
    shows the stall's name (h1), a "Website" button to its own site, a tel: button, and a "<Location> Merchant
    List" link naming which market it is in, so the market's street address is used as the stall's address."""
    import html as _html
    base = "https://northmarket.org"
    sm = get(base + "/merchant-sitemap.xml", delay=3)
    urls = list(dict.fromkeys(re.findall(r"<loc>(https://northmarket\.org/merchant/[^<]+/)</loc>", sm)))
    print(f"  north_market: {len(urls)} merchant pages", flush=True)
    out = []
    for n, u in enumerate(urls, 1):
        if n % 20 == 0:
            print(f"  north_market {n}/{len(urls)}, {len(out)} kept", flush=True)
        try:
            pg = get(u, delay=3, timeout=60)
        except Exception:  # noqa: BLE001
            continue
        name = re.search(r"<h1[^>]*>\s*([^<]+?)\s*</h1>", pg)
        if not name or re.search(r"blooms|florist", name.group(1), re.I):
            continue
        web = re.search(r'<a href="(https?://[^"]+)" class="[^"]*merchant-details-bar__btn[^"]*"[^>]*>\s*Website', pg)
        website = _html.unescape(web.group(1)) if web else ""
        if SKIP_DOMAINS.search(website) or re.search(r"northmarket\.org|toasttab\.com|order\.online", website):
            website = ""  # ordering platforms are not the venue's own site and are not fetched
        website = re.sub(r"[?#].*$", "", website)
        tel = re.search(r'href="tel:([^"]+)"[^>]*merchant-details-bar__btn', pg)
        loc = re.search(r">\s*(Downtown|Bridge Park) Merchant List\s*<", pg)
        addr, city = NORTH_MARKET_SITES[loc.group(1) if loc else "Downtown"]
        mails = [m for m in re.findall(r'mailto:([^"?]+)', pg) if "northmarket" not in m.lower()]
        out.append({"name": _html.unescape(name.group(1)).replace("\u2019", "'").strip(),
                    "email": (mails[0] if mails else "").strip().lower(), "website": website,
                    "phone": tel.group(1).strip() if tel else "", "address": addr, "city": city,
                    "lat": None, "lon": None, "source": u})
    return out


SOURCES["north_market"] = (north_market, "North Market merchant directory")


BUDD_DAIRY = ("1086 N 4th St", "Columbus", 39.9842, -82.9993)


def budd_dairy():
    """Budd Dairy Food Hall (Italian Village, Columbus) chef partners. robots.txt (Yoast) allows all and names no
    AI agents. partner-sitemap.xml lists the current partner pages; each shows the stall's name (title), and in
    its "Connect with Us" row the Instagram / Facebook / website links the stall published. The hall's own
    accounts and ordering platforms (meandu) are left out. Address and coordinates are the hall's."""
    import html as _html
    base = "https://budddairyfoodhall.com"
    sm = get(base + "/partner-sitemap.xml", delay=3)
    urls = list(dict.fromkeys(re.findall(r"<loc>\s*(https://budddairyfoodhall\.com/partner/[^<\s]+/)\s*</loc>", sm)))
    print(f"  budd_dairy: {len(urls)} partner pages", flush=True)
    out = []
    for u in urls:
        try:
            pg = get(u, delay=3, timeout=60)
        except Exception:  # noqa: BLE001
            continue
        t = re.search(r"<title>\s*([^<]+?)\s+-\s+Budd Dairy", pg)
        if not t:
            continue
        row = pg.split('social-label', 1)[1].split("</ul>", 1)[0] if "social-label" in pg else ""
        links = [_html.unescape(h) for h in re.findall(r'href="(https?://[^"]+)"', row)]
        ig = next((h for h in links if "instagram.com/" in h and "budddairy" not in h.lower()), "")
        fb = next((h for h in links if "facebook.com/" in h and "budddairy" not in h.lower()), "")
        web = next((h for h in links if not SKIP_DOMAINS.search(h) and not re.search(
            r"budddairy|meandu|toasttab|cameronmitchell", h)), "")
        mails = [m for m in re.findall(r'mailto:([^"?]+)', pg) if not re.search(r"budddairy|cameronmitchell", m, re.I)]
        out.append({"name": _html.unescape(t.group(1)).replace("\u2019", "'").strip(),
                    "email": (mails[0] if mails else "").strip().lower(), "website": re.sub(r"[?#].*$", "", web),
                    "instagram": re.sub(r"^https?://(www\.)?instagram\.com/([^/?#]+).*$", r"https://www.instagram.com/\2/", ig),
                    "facebook": re.sub(r"[?#].*$", "", fb),
                    "phone": "", "address": BUDD_DAIRY[0], "city": BUDD_DAIRY[1], "lat": BUDD_DAIRY[2],
                    "lon": BUDD_DAIRY[3], "source": u})
    return out


SOURCES["budd_dairy"] = (budd_dairy, "Budd Dairy Food Hall chef partners")


def destination_grandview():
    """Destination Grandview (Grandview Heights visitor bureau) Shop & Dine page, Dining and Breweries/Bars
    sections. robots.txt (Yoast) allows all and names no AI agents; it asks for a 10 s crawl delay, and the
    whole directory is one page. Each entry shows name, address, phone and the venue's own website link, and
    sometimes its Instagram / Facebook. The bureau's own accounts are left out. Addresses that name Columbus are
    kept as Columbus; the rest are Grandview Heights (the bureau covers Grandview Heights and Marble Cliff)."""
    import html as _html
    pg = get("https://www.destinationgrandview.org/shop-dine/", delay=10, timeout=60)
    secs = re.split(r'<h3 id="([^"]+)">', pg)
    out, seen = [], set()
    for sid, body in zip(secs[1::2], secs[2::2]):
        if sid not in ("dining", "breweries-bars-taprooms"):
            continue
        for e in re.split(r'<div class="content-shop-entry', body)[1:]:
            h4 = re.search(r"<h4>\s*(.*?)\s*<small>(.*?)</small>", e, re.S)
            if not h4:
                continue
            name = _html.unescape(re.sub(r"<[^>]+>", "", h4.group(1))).replace("\u2019", "'").strip()
            if not name or name.lower() in seen or re.search(r"\btours?\b|x-golf", name, re.I):
                continue  # food / brewery tour operators and golf simulators are not venues
            seen.add(name.lower())
            small = h4.group(2)
            parts = [_html.unescape(re.sub(r"<[^>]+>", "", p)).strip() for p in small.split("&bull;")]
            addr = parts[0].rstrip(",") if parts and not re.search(r"https?://|\d{3}\)?[-. ]\d{3}[-. ]\d{4}", parts[0]) else ""
            phone = next((p for p in parts if re.fullmatch(r"\(?\d{3}\)?[-. ]?\d{3}[-. ]\d{4}", p)), "")
            links = [_html.unescape(h) for h in re.findall(r"href=['\"](https?://[^'\"]+)['\"]", e)]
            ig = next((h for h in links if "instagram.com/" in h and "ingrandview" not in h.lower()), "")
            fb = next((h for h in links if "facebook.com/" in h and "destinationgrandview" not in h.lower()), "")
            web = next((h for h in links if not SKIP_DOMAINS.search(h) and not re.search(
                r"destinationgrandview|toasttab|order\.online|doordash|grubhub|ubereats|loc8nearme", h)), "")
            mails = [m for m in re.findall(r'mailto:([^"\'?]+)', e) if "destinationgrandview" not in m.lower()]
            city = "Columbus" if re.search(r"\bColumbus\b", addr) else "Grandview Heights"
            out.append({"name": name, "email": (mails[0] if mails else "").strip().lower(),
                        "website": re.sub(r"[?#].*$", "", web),
                        "instagram": re.sub(r"^https?://(www\.)?instagram\.com/([^/?#]+).*$",
                                            r"https://www.instagram.com/\2/", ig) if ig else "",
                        "facebook": re.sub(r"[?#].*$", "", fb), "phone": phone, "address": addr, "city": city,
                        "lat": None, "lon": None,
                        "source": "https://www.destinationgrandview.org/shop-dine/#" + sid})
    return out


SOURCES["destination_grandview"] = (destination_grandview, "Destination Grandview shop & dine directory")


def visit_dublin():
    """Visit Dublin Ohio (Dublin Convention & Visitors Bureau) listing pages. robots.txt allows all agents
    (only /plugins/crm/count/ is disallowed) with a 2 s crawl delay, and names no AI agents. The listing URLs
    come from the public sitemap.xml; each listing page carries its record (name, category, phone, street, town,
    the venue's own website, map point) in the page itself, so no search API is used. Only food and drink
    categories are kept. Listing pages show the bureau's own social links and email, never the venue's: those
    are left out."""
    sm = get("https://www.visitdublinohio.com/sitemap.xml", delay=2)
    urls = sorted(set(re.findall(r"<loc>(https://www\.visitdublinohio\.com/listing/[^<]+)</loc>", sm)))
    food = re.compile(r"restaurant|dining|food|brew|wine|winer|distill|coffee|cafe|bakery|bakeries|bar|pub|"
                      r"dessert|sweet|ice cream|tea|drink|tap|cider|deli|market", re.I)
    out = []
    for u in urls:
        try:
            pg = get(u, delay=2.5)
        except Exception:  # noqa: BLE001  a listing that fails is skipped, not retried around
            continue
        i = pg.find('var data = {"latitude"')
        if i < 0:
            continue
        try:
            d, _ = json.JSONDecoder().raw_decode(pg[i + len("var data = "):])
        except ValueError:
            continue
        cat = d.get("primaryCategory") or {}
        cats = f"{cat.get('catname', '')} {cat.get('subcatname', '')}"
        if not food.search(cats) or re.search(r"hotel|lodging|golf|salon|spa\b|shopping|retail", cats, re.I) \
                and not re.search(r"restaurant", cats, re.I):
            continue
        web = (d.get("weburl") or "").strip()
        if web and (SKIP_DOMAINS.search(web) or re.search(r"visitdublinohio|toasttab|order\.online|doordash|"
                                                          r"grubhub|ubereats", web)):
            web = ""
        out.append({"name": html_text(d.get("title") or "").strip(), "email": "",
                    "website": re.sub(r"[?#].*$", "", web), "instagram": "", "facebook": "",
                    "phone": (d.get("phone") or "").strip(), "address": (d.get("address1") or "").strip(),
                    "city": TOWN_FIX.get((d.get("city") or "Dublin").strip().title(),
                                         (d.get("city") or "Dublin").strip().title()),
                    "category": cat.get("subcatname", ""),
                    "lat": d.get("latitude"), "lon": d.get("longitude"), "source": u})
    return out


TOWN_FIX = {"Dubiln": "Dublin", "Shawnee Hills": "Rest of Delaware County"}  # typo; village outside the town list
SOURCES["visit_dublin"] = (visit_dublin, "Visit Dublin Ohio visitor bureau listing")

DOWNTOWN_NOT_VENUE = re.compile(r"cscc\.edu|columbusconventions\.com|columbusmuseum\.org|downtownservices|"
                                r"toasttab|order\.online|doordash|grubhub|ubereats")


def downtown_columbus():
    """Capital Crossroads & Discovery Special Improvement Districts (downtown Columbus, downtownservices.org):
    "Drink & Dine Downtown" restaurant directory. robots.txt allows all with Crawl-delay 10, which is kept (one
    page). Each entry is the venue name, cuisine line, street address and the venue's own website; no emails
    or social links are shown. The list dates from 2021, so every website is opened once (robots-aware) and an
    entry whose site no longer answers or is a parked/for-sale page is left out, never added as a venue."""
    pg = get("https://downtownservices.org/open-restaurants/", delay=10, timeout=60)
    out = []
    for title, sub, addr in re.findall(r'(?s)<h5 class="business-listing-title[^"]*">(.*?)</h5>\s*'
                                       r'(?:<p class="business-listing-subtitle">(.*?)</p>)?\s*'
                                       r'(?:<p class="business-listing-address">(.*?)</p>)?', pg):
        m = re.search(r'href="([^"]+)"', title)
        web = re.sub(r"[?#].*$", "", m.group(1).strip()) if m else ""
        if web and (SKIP_DOMAINS.search(web) or DOWNTOWN_NOT_VENUE.search(web)):
            web = ""
        if not web:
            continue  # nothing to contact and nothing to match by
        try:
            time.sleep(1.5)
            final, body = http.get(web, timeout=25, headers=UA)
        except Exception:  # noqa: BLE001  dead, blocked or robots-refused: not added from this list
            continue
        if emails.PARKED_RX.search(body) and len(re.sub(r"<[^>]+>", " ", body).split()) < 400:
            continue
        txt = lambda x: re.sub(r"\s+", " ", html_text(re.sub(r"<[^>]+>", "", x or ""))).strip()  # noqa: E731
        kind = txt(sub)
        cat = "Cafe" if re.search(r"coffee|cafe|bakery|breakfast", kind, re.I) else \
            "Bar" if re.search(r"\b(bar|pub|tavern|brew|wine|cocktail)", kind, re.I) else "Restaurant"
        out.append({"name": txt(title), "email": "", "website": web, "instagram": "", "facebook": "", "phone": "",
                    "address": txt(addr), "city": "Columbus", "category": cat,
                    "source": "https://downtownservices.org/open-restaurants/"})
    return out


SOURCES["downtown_columbus"] = (downtown_columbus, "Downtown Columbus SID Drink & Dine directory")

HILLIARD_FOOD = {"american", "bars-pubs", "breakfast-brunch", "breweries", "catering", "coffee-tea", "fast-casual",
                 "fast-food", "fine-dining", "food", "international", "subs-pizza", "sweets", "vegetarian", "wineries"}
HILLIARD_NOT_VENUE = re.compile(r"golf club|leap-n-lizard|nutrition$", re.I)  # tagged food, not a food venue
HILLIARD_TOWNS = {"hilliard", "columbus", "dublin", "upper arlington", "grove city", "plain city", "galloway"}


def destination_hilliard():
    """Destination Hilliard (the city's visitor bureau, destinationhilliard.org) business directory. robots.txt
    only names the sitemap, nothing is disallowed. Business URLs come from the public sitemap.xml; each page
    carries a schema.org LocalBusiness block (name, phone, email, street address, sameAs social links) and a
    "Visit Our Website" button with the venue's own site. Only pages tagged with a food or drink category are
    kept. The bureau's own email, phone and social links (footer) are never taken."""
    from londonfood import social
    sm = get("https://www.destinationhilliard.org/sitemap.xml")
    urls = sorted(set(re.findall(r"<loc>(https://www\.destinationhilliard\.org/business/[^<]+)</loc>", sm)))
    out = []
    for u in urls:
        try:
            pg = get(u, delay=2.0)
        except Exception:  # noqa: BLE001  a page that fails is skipped
            continue
        tags = set(re.findall(r'href="/category/([a-z0-9-]+)" class="button-category', pg))
        if not tags & HILLIARD_FOOD:
            continue
        biz = next((b for b in ld_blocks(pg) if b.get("@type") == "LocalBusiness"), None)
        if not biz or not biz.get("name"):
            continue
        web = re.search(r'<a href="(https?://[^"]+)" target="_blank" class="button big w-button">Visit Our Website',
                        pg)
        web = re.sub(r"[?#].*$", "", web.group(1).strip()) if web else ""
        if web and (SKIP_DOMAINS.search(web) or re.search(r"destinationhilliard|toasttab|order\.online|doordash|"
                                                          r"grubhub|ubereats|hilliardohio\.gov|clover\.com|hungerrush|appfront\.app", web)):
            web = ""  # the bureau, the city, or an ordering platform: not the venue's own site
        em = (biz.get("email") or "").strip().lower()
        if "destinationhilliard" in em:
            em = ""
        ig = fb = ""
        for s in biz.get("sameAs") or []:
            ig = ig or (social.canonical_instagram(s) if s and "instagram" in s else "") or ""
            fb = fb or (social.canonical_facebook(s) if s and "facebook" in s else "") or ""
        if re.search(r"destinationhilliard|hilliardrecreation|hilliardgov", ig + fb):
            ig = fb = ""  # the bureau's or the city's own account, not the venue's
        if HILLIARD_NOT_VENUE.search(biz["name"]):
            continue
        street = ((biz.get("address") or {}).get("streetAddress") or "").strip()
        addr, town = re.sub(r",?\s*\b(OH|Ohio)\b.*$", "", street).strip(" ,"), "Hilliard"
        for t in sorted(HILLIARD_TOWNS, key=len, reverse=True):  # "5354 Center Street Hilliard, OH 43026"
            if addr.lower().endswith(" " + t) or addr.lower().endswith("," + t):
                addr, town = addr[: -len(t)].strip(" ,"), t.title()
                break
        cat = "Bar" if tags & {"bars-pubs", "breweries", "wineries"} else \
            "Cafe" if tags & {"coffee-tea", "breakfast-brunch", "sweets"} else \
            "Caterers" if tags == {"catering"} else "Restaurant"
        out.append({"name": html_text(biz["name"]), "email": em, "website": web, "instagram": ig, "facebook": fb,
                    "phone": (biz.get("telephone") or "").strip(), "address": addr, "city": town,
                    "category": cat, "source": u})
    return out


SOURCES["destination_hilliard"] = (destination_hilliard, "Destination Hilliard visitor bureau directory")

GCFM_NOT_FOOD = re.compile(r"candle|clothing|apparel|jewel|watercolor|note cards|skin care|soap|woodwork|cutting board|"
                           r"dog treat|non food|potted plant|succulent|flower pot|\bart\b|resin|^\(?flowers\)?$|"
                           r"cut flower|\(plants\)", re.I)
GCFM_NOT_VENUE = re.compile(r"chamber foundation|kona ice", re.I)  # the market's host; a national franchise brand
GCFM_PLATFORM = re.compile(r"hotplate\.com|etsy\.com|kona-ice\.com|growthzone", re.I)


def grove_city_fm():
    """Grove City Farmers' Market (run by the Grove City Area Chamber of Commerce) "Vendors by Booth" list on
    gcchamber.org/farmers-market/ (WordPress page; robots.txt allows all). Each line is "<booth> - <name>
    (<what they sell>)", the name linked to the vendor's own site, Facebook or Instagram where the chamber
    published one. Non-food vendors (candles, clothing, art, plants ...) are left out. The vendors' home towns are
    not listed: the merge matches them by website, phone or a unique name; new ones are filed under Grove City,
    where the market is held."""
    from londonfood import social
    pg = get("https://www.gcchamber.org/farmers-market/")
    i = pg.find("Vendors by Booth")
    j = pg.find("</article>", i)
    if i < 0:
        return []
    out = []
    for p in re.findall(r"<p[^>]*>(.*?)</p>", pg[i:j], re.S):
        m = re.match(r"\s*(?:<[^>]+>\s*)*\d+(?:\s*-\s*\d+)?\s*-\s*(.*)$", p, re.S)
        if not m:
            continue
        body = m.group(1)
        href = re.search(r'<a href="([^"]+)"', body)
        text = html_text(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", body)))
        nm = re.match(r"(.*?)\s*(\(.*\))?\s*$", text)
        name, desc = nm.group(1).strip(" -|"), (nm.group(2) or "")
        if not name or GCFM_NOT_FOOD.search(desc) or GCFM_NOT_VENUE.search(name):
            continue
        web = ig = fb = em = ""
        if href:
            h = href.group(1).strip()
            if h.lower().startswith("mailto:"):
                found = emails.extract_emails(h[7:])
                em = found[0] if found else ""
            elif "instagram.com" in h:
                ig = social.canonical_instagram(h) or ""
            elif "facebook.com" in h:
                fb = social.canonical_facebook(h) or ""  # share and search links give no page: left blank
            elif not (SKIP_DOMAINS.search(h) or GCFM_PLATFORM.search(h)):
                web = re.sub(r"[?#].*$", "", h)
                web = re.sub(r"^(https?://)([^/]+)", lambda x: (x.group(1) + x.group(2)).lower(), web)
        d = desc.lower()
        cat = "Cafe" if re.search(r"coffee|drink|lemonade|boba", d + name.lower()) else \
            "Bakery" if re.search(r"bak|bread|dessert|cookie|pie|donut|cheesecake|pop tart", d + name.lower()) else \
            "Food truck" if "truck" in (d + name.lower()) else "Farmers market vendor"
        out.append({"name": name, "email": em, "website": web, "instagram": ig, "facebook": fb, "phone": "",
                    "address": "", "city": "Grove City", "category": cat,
                    "source": "https://www.gcchamber.org/farmers-market/ (Grove City Farmers' Market vendor)"})
    for e in out:
        e["name"] = e["name"].replace("\u2019", "'")
        if dom(e["website"]) == "greatharvestua.com":  # the store's own domain; it opens the franchise's
            e.update(address="4723 Reed Rd", city="Upper Arlington")  # Upper Arlington store page (4723 Reed Rd)
    # No home town is listed: when exactly one master venue has the same full name, take its town so the merge can
    # match the two (a name shared by two or more venues is left alone).
    rows = list(csv.DictReader(open(os.path.join(OUT, "columbus_claude_master.csv"), newline="")))
    towns = {}
    for r in rows:
        towns.setdefault(norm(r["name"]), set()).add(r["city"])
    for e in out:
        t = towns.get(norm(e["name"]), set())
        if len(norm(e["name"])) >= 6 and len(t) == 1:
            e["city"] = next(iter(t))
    return out


SOURCES["grove_city_fm"] = (grove_city_fm, "Grove City Farmers' Market vendor list (Grove City Area Chamber)")


GREENE_TOWNS = {"beavercreek", "bellbrook", "bowersville", "cedarville", "clifton", "fairborn", "jamestown",
                "spring valley", "sugarcreek township", "wilberforce", "xenia", "yellow springs"}
GREENE_FOOD_CATS = re.compile(r"restaurant|dining|food|brew|winer|distill|coffee|bakery|ice cream|"
                              r"wine|spirits|farm market", re.I)
GREENE_NOT_FOOD_SUB = re.compile(r"golf|catering hall|banquet|venue|hotel|lodging|shopping|retail", re.I)


def greene_cvb():
    """Greene County Ohio Convention & Visitors Bureau (greenecountyohio.org, Simpleview CMS; robots.txt allows
    all but /plugins/crm/count/, Crawl-delay 2, kept as 2.5 s). The listing pages named in its sitemap.xml are
    server-rendered with schema.org LocalBusiness (name, address, geo, phone and the email the venue gave the
    bureau) and the venue's own Facebook / Instagram links. The category ("Restaurants", subcategory "Indian")
    is in the page's analytics variables. The "Visit Website" button goes through /plugins/crm/count/, which
    robots.txt disallows, so websites are not taken from here. Whole of Greene County is inside the ring; places
    are kept only when the listed town is a Greene County town (the bureau also lists a few Dayton-side
    places), and filed under their own town when the sweep has it, else under "Rest of Greene County"."""
    from londonfood import social
    base = "https://www.greenecountyohio.org"
    sm = get(base + "/sitemap.xml", delay=2.5)
    urls = list(dict.fromkeys(re.findall(r"<loc>(https://www\.greenecountyohio\.org/listing/[^<]+)</loc>", sm)))
    ring_towns = {"xenia": "Xenia", "yellow springs": "Yellow Springs", "cedarville": "Cedarville"}
    out = []
    for n, u in enumerate(urls, 1):
        if n % 100 == 0:
            print(f"  greene_cvb {n}/{len(urls)}: {len(out)} food listings", flush=True)
        try:
            page = get(u, delay=2.5)
        except Exception:  # noqa: BLE001
            continue
        cat = re.search(r'var catname = _escapeMeta\("([^"]*)"\)', page)
        sub = re.search(r'var subcatname = _escapeMeta\("([^"]*)"\)', page)
        cat, sub = (cat.group(1) if cat else ""), (sub.group(1) if sub else "")
        if not GREENE_FOOD_CATS.search(cat + " " + sub) or GREENE_NOT_FOOD_SUB.search(sub):
            continue
        biz = next((b for b in ld_blocks(page) if b.get("@type") == "LocalBusiness"), None)
        if not biz:
            continue
        a = biz.get("address") or {}
        town = (a.get("addressLocality") or "").strip()
        if town.lower() not in GREENE_TOWNS:
            continue
        geo = biz.get("geo") or {}
        em = (biz.get("email") or "").strip().lower()
        if em and ("greenecountyohio" in em or not emails.extract_emails(em)):
            em = ""
        ig = fb = ""
        i = page.find("info-list-social")
        for h in re.findall(r'href="([^"]+)"', page[i:page.find("</ul>", i)] if i >= 0 else ""):
            if "instagram.com" in h and not ig:
                ig = social.canonical_instagram(h) or ""
            elif "facebook.com" in h and "sharer" not in h and not fb:
                fb = social.canonical_facebook(h) or ""
        s = (cat + " " + sub + " " + biz.get("name", "")).lower()
        if "golf" in s:
            continue  # a golf club's grill room
        category = "Brewery" if "brew" in s else "Winery" if "winer" in s or "wine" in s else \
            "Cafe" if "coffee" in s else "Bakery" if "bak" in s else "Ice cream" if "ice cream" in s else \
            (sub or "Restaurant")
        out.append({"name": html_text(biz.get("name", "")).strip().replace("\u2019", "'"), "email": em,
                    "website": "", "instagram": ig, "facebook": fb, "phone": biz.get("telephone", ""),
                    "address": a.get("streetAddress", ""),
                    "city": ring_towns.get(town.lower(), "Rest of Greene County"), "category": category,
                    "lat": geo.get("latitude"), "lon": geo.get("longitude"), "source": u})
    return out


SOURCES["greene_cvb"] = (greene_cvb, "Greene County Ohio CVB listing")


KNOX_RING_TOWNS = {"mount vernon": "Mount Vernon", "fredericktown": "Fredericktown", "gambier": "Gambier",
                   "centerburg": "Centerburg", "utica": "Utica"}
KNOX_TOWNS = {"danville", "howard", "martinsburg", "brinkhaven", "bladensburg", "millwood", "gann", "apple valley",
              "glenmont", "mt. vernon", "mt vernon", "mount liberty", "democracy", "amity", "palmyra"}
KNOX_PLATFORM = re.compile(r"visitknoxohio|toasttab|order\.online|doordash|grubhub|ubereats|square\.site|"
                           r"clover\.com|hotplate|linktr\.ee|business\.site|dinerdashers|food62\.com|heartland\.us|"
                           r"twistnshakeorder", re.I)
KNOX_CHAIN = re.compile(r"dominos\.com|papajohns\.com|littlecaesars\.com|donatos\.com|krispykrunchy\.com", re.I)
KNOX_CHAIN_FB = {"https://www.facebook.com/papajohns"}
KNOX_NOT_VENUE = re.compile(r"bookstore|nutrition|herbalife", re.I)
KNOX_GENERIC = {"the", "and", "of", "pizza", "cafe", "coffee", "bar", "grill", "grille", "restaurant", "food", "kitchen",
                "market", "llc", "ohio", "mount", "vernon", "deli", "pub", "tavern", "house", "shop", "woodfired",
                "wood", "fired"}


def knox_clean(entries):
    """Second pass over visit_knox entries. Leaves out non-food listings (a college bookstore, nutrition shops);
    clears ordering platforms and chain head-office pages; clears a website no part of the venue's name appears
    in (Centerbean Coffee listed with a golf club's site), and one shared by differently named venues (three
    venues listed with one restaurant group's homepage). Nothing is guessed in their place."""
    from londonfood import social
    out = [dict(e) for e in entries if not KNOX_NOT_VENUE.search(e["name"] + " " + e.get("category", ""))]
    for e in out:
        e["facebook"] = social.canonical_facebook(e.get("facebook", "")) if e.get("facebook") else ""
        if e["facebook"] in KNOX_CHAIN_FB:
            e["facebook"] = ""
        w = e.get("website", "")
        if w and (KNOX_PLATFORM.search(w) or KNOX_CHAIN.search(w) or SKIP_DOMAINS.search(w)):
            e["website"] = ""
        w = e["website"]
        if w:
            flat = norm(w)
            toks = [t for t in (norm(x) for x in re.split(r"[\s\-/&+()]+", e["name"]))
                    if len(t) >= 3 and t not in KNOX_GENERIC]
            if toks and not any(t[:6] in flat for t in toks):
                e["website"] = ""
        if re.search(r"ice cream|custard|frozen|scoop|dairy", e["name"], re.I):
            e["category"] = "Ice cream"
    by_site = {}
    for e in out:
        if e["website"]:
            by_site.setdefault(dom(e["website"]) + urllib.parse.urlparse(
                e["website"] if "://" in e["website"] else "http://" + e["website"]).path.rstrip("/"), []).append(e)
    for group in by_site.values():
        if len({norm(e["name"])[:5] for e in group}) > 1:
            for e in group:
                e["website"] = ""
    return out


def knox_place(page, url):
    """One visitknoxohio.org place page -> list entry, or None when it is not an Eat & Drink place in Knox County
    (or the village of Utica, on the Knox line). The page carries the place's record as JSON in its map
    component's :location attribute: name, address, map point, phone, the venue's own website, Facebook and
    Instagram as the bureau published them. The bureau's own links and ordering platforms are not taken."""
    import html as htmlmod
    from londonfood import social
    m = re.search(r':location="([^"]*)"', page)
    if not m:
        return None
    try:
        d = json.loads(htmlmod.unescape(m.group(1)))
    except ValueError:
        return None
    if "eat-drink" not in (d.get("sections") or []) or d.get("status", "published") != "published":
        return None
    a = d.get("address_main") or {}
    town = (a.get("city") or d.get("import_city") or "").strip()
    tl = town.lower()
    if tl in ("mt. vernon", "mt vernon"):
        tl = "mount vernon"
    if tl in KNOX_RING_TOWNS:
        city = KNOX_RING_TOWNS[tl]
    elif tl in KNOX_TOWNS:
        city = "Rest of Knox County"
    else:
        return None
    web = (d.get("import_url_main") or "").strip()
    fb = (d.get("import_url_facebook") or "").strip()
    ig = (d.get("import_url_instagram") or "").strip()
    em = ""
    for link in d.get("external_links") or []:
        u = (link.get("url") or "").strip()
        if link.get("email") and not em:
            found = emails.extract_emails(link["email"])
            em = found[0].lower() if found else ""
        elif u.lower().startswith("mailto:") and not em:
            found = emails.extract_emails(u[7:])
            em = found[0].lower() if found else ""
        elif "instagram.com" in u and not ig:
            ig = u
        elif "facebook.com" in u and not fb:
            fb = u
        elif u.startswith("http") and not web and not SKIP_DOMAINS.search(u):
            web = u
    if em and "visitknoxohio" in em:
        em = ""
    if web and (SKIP_DOMAINS.search(web) or KNOX_PLATFORM.search(web)):
        web = ""
    web = re.sub(r"[?#].*$", "", web)
    ig = social.canonical_instagram(ig) if ig and "visitknoxohio" not in ig.lower() else ""
    fb = social.canonical_facebook(fb) if fb and "visitknoxohio" not in fb.lower() else ""
    cats = " ".join(d.get("categories") or []) + " " + (d.get("import_subcategory") or "")
    category = "Cafe" if "coffee" in cats else "Bakery" if "bakeries" in cats or "bakery" in cats.lower() else \
        "Bar" if "bars-pubs" in cats else "Pizza" if "pizza" in cats else "Caterers" if "catering" in cats else \
        "Food truck" if "food-trucks" in cats else "Farmers market" if "farmers-markets" in cats else "Restaurant"
    name = html_text(d.get("title") or d.get("import_name") or "").strip().replace("\u2019", "'")
    if not name:
        return None
    return {"name": name, "email": em, "website": web, "instagram": ig or "", "facebook": fb or "",
            "phone": (d.get("phone_number") or d.get("import_phone_main") or "").strip(),
            "address": (a.get("address_line_1") or "").strip(), "city": city, "category": category,
            "lat": a.get("latitude"), "lon": a.get("longitude"), "source": url}


def visit_knox():
    """Knox County Convention & Visitors Bureau (visitknoxohio.org, Statamic CMS). robots.txt allows all agents
    and names no AI agents. The place pages come from the public sitemap.xml (the category lists are drawn by
    script, so they are not used); each page is fetched once, 2.5 s apart, and read by knox_place()."""
    sm = get("https://visitknoxohio.org/sitemap.xml", delay=2.5)
    urls = list(dict.fromkeys(re.findall(r"<loc>(https://visitknoxohio\.org/places/[^<]+)</loc>", sm)))
    out = []
    for n, u in enumerate(urls, 1):
        if n % 100 == 0:
            print(f"  visit_knox {n}/{len(urls)}: {len(out)} food places", flush=True)
        try:
            e = knox_place(get(u, delay=2.5), u)
        except Exception:  # noqa: BLE001  a page that fails is skipped, not retried around
            continue
        if e:
            out.append(e)
    return knox_clean(out)


SOURCES["visit_knox"] = (visit_knox, "Visit Knox County Ohio (Knox County CVB) place listing")


# Hocking Hills Tourism Association (explorehockinghills.com). Only places whose listed town is inside the ring:
# Logan, Laurelville and Lancaster are sweep towns; other Hocking, Fairfield and Perry County villages go to the
# county bucket. Nelsonville, Athens, Shade (Athens County), McArthur and Creola (Vinton County) are outside the
# ring and are left out.
HH_TOWNS = {"logan": "Logan", "laurelville": "Laurelville", "lancaster": "Lancaster", "kingston": "Kingston",
            "rockbridge": "Rest of Hocking County", "south bloomingville": "Rest of Hocking County",
            "murray city": "Rest of Hocking County", "haydenville": "Rest of Hocking County",
            "union furnace": "Rest of Hocking County", "carbon hill": "Rest of Hocking County",
            "gibisonville": "Rest of Hocking County", "ilesboro": "Rest of Hocking County",
            "bremen": "Rest of Fairfield County", "sugar grove": "Rest of Fairfield County",
            "shawnee": "Rest of Perry County", "new straitsville": "Rest of Perry County",
            "new lexington": "New Lexington", "somerset": "Somerset", "adelphi": "Rest of Ross County"}
HH_CHAIN = re.compile(r"dairyqueen\.com|sunoco\.com|explorehockinghills", re.I)
HH_NOT_VENUE = re.compile(r"amvets|fraternal order|eagles \d|american legion|vfw\b|personal & private chef", re.I)
HH_FREEMAIL = ("myfrontiermail.com", "insight.rr.com", "frontier.com")


def hh_place(page, url):
    """One explorehockinghills.com food & drink page -> list entry, or None. The page carries the place's
    schema.org record (Restaurant / FoodEstablishment / BarOrPub): name, address, map point, phone, the email
    the venue gave the bureau, its own website ("url", the listing page itself when it has none) and its
    Facebook / Instagram links ("sameAs")."""
    from londonfood import social
    biz = next((b for b in ld_blocks(page) if b.get("@type") in FOOD_TYPES), None)
    if not biz:
        return None
    a = biz.get("address") or {}
    town = (a.get("addressLocality") or "").strip().lower()
    if town not in HH_TOWNS:
        return None
    name = html_text(biz.get("name", "")).strip().replace("\u2019", "'")
    name = re.sub(r"\s*\((?:Dining)\)\s*$", "", name)
    if not name or HH_NOT_VENUE.search(name):
        return None
    found = emails.extract_emails(biz.get("email") or "")
    em = found[0].lower() if found else ""  # "a@x.com OR b@y.com": the first one only
    web = (biz.get("url") or "").strip()
    if web and (HH_CHAIN.search(web) or SKIP_DOMAINS.search(web)):
        web = ""
    web = re.sub(r"[?#].*$", "", web)
    same = biz.get("sameAs") or []
    same = [same] if isinstance(same, str) else same
    ig = fb = ""
    for h in same:
        if "instagram.com" in h and not ig:
            ig = social.canonical_instagram(h) or ""
        elif "facebook.com" in h and not fb:
            fb = social.canonical_facebook(h) or ""
    if "explorehockinghills" in ig.lower() or "myhockinghills" in fb.lower():
        ig = fb = ""
    s, sect = name.lower(), url.split("/food-drink/", 1)[-1].split("/", 1)[0]
    category = "Brewery" if "brew" in s else "Winery" if "winer" in s or "wine" in s or "cellars" in s else \
        "Distillery" if "distill" in s or "moonshine" in s else "Cafe" if "coffee" in s else \
        "Bakery" if "bak" in s or "donut" in s else "Ice cream" if "ice cream" in s or "slush" in s else \
        "Pizza" if "pizza" in s else {"catering": "Caterers", "pizzarias": "Pizza", "taverns-pubs": "Bar",
                                      "wineries-breweries-distilleries": "Winery",
                                      "bakeries-delis-specialty-foods": "Specialty food"}.get(sect, "Restaurant")
    geo = biz.get("geo") or {}
    return {"name": name, "email": em, "website": web, "instagram": ig, "facebook": fb,
            "phone": re.split(r"\s*/\s*", biz.get("telephone") or "")[0].strip(), "address": a.get("streetAddress", ""),
            "city": HH_TOWNS[town], "category": category, "lat": geo.get("latitude"), "lon": geo.get("longitude"),
            "source": url}


def _name_tokens(name):
    return [t for t in (norm(x) for x in re.split(r"[\s\-/&+()]+", name)) if len(t) >= 3 and t not in KNOX_GENERIC]


def _names_it(text, toks):
    flat = norm(text)
    return any(t[:6] in flat for t in toks)


def hh_clean(entries):
    """Second pass over hocking_hills entries, nothing guessed in place of what is cleared:
    - a website, or a named Facebook / Instagram handle, that no word of the venue's name appears in (The Cave
      listed with another pizza place's site and page; Amy's Simple Sandwiches with Brewery33's);
    - a business-domain email that names neither the venue nor its website (a lodge group's, a campground's or
      the county's address on a venue);
    - map points that are plainly off (outside 0.3 degrees of the town's area, or one point given to two
      different street addresses);
    - a website on a domain that two differently named venues share, unless the domain itself names the venue
      (the Inn at Cedar Falls site also carries its golf club's Urban Grille page);
    - a second listing of one venue (its catering page: same phone, same start of name)."""
    sys.path.insert(0, os.path.dirname(__file__))
    import columbus_sweep as cs
    out, seen = [], set()
    entries = sorted(entries, key=lambda e: bool(re.search(r"\bcatering\b", e["name"], re.I)))  # own listing first
    for e in entries:
        k = (phone10(e.get("phone")), norm(e["name"])[:8])
        if k[0] and k in seen:
            continue
        seen.add(k)
        out.append(dict(e))
    pts = {}
    for e in out:
        if e.get("lat") is not None:
            pts.setdefault((e["lat"], e["lon"]), set()).add(street_key(e.get("address")))
    names_on = {}
    for e in out:
        if e["website"]:
            names_on.setdefault(dom(e["website"]), set()).add(norm(e["name"])[:6])
    for e in out:
        toks = _name_tokens(e["name"])
        if e["website"] and toks and not _names_it(e["website"], toks):
            e["website"] = ""
        if e["website"] and len(names_on[dom(e["website"])]) > 1 and not (toks and _names_it(dom(e["website"]), toks)):
            e["website"] = ""
        for key in ("facebook", "instagram"):
            h = e.get(key) or ""
            tail = h.rstrip("/").rsplit("/", 1)[-1]
            named = re.search(r"[a-z]{4}", re.sub(r"profile\.php.*|\d+", "", tail.lower()))
            if h and named and toks and not _names_it(tail, toks):
                e[key] = ""
        em = e.get("email") or ""
        if em:
            d = em.split("@")[1]
            free = d in emails.FREEMAIL or d in cs.US_FREEMAIL or d in HH_FREEMAIL
            if not free and not (toks and _names_it(d, toks)) and not (e["website"] and dom(e["website"]) == d):
                e["email"] = ""
        anchor = cs.TOWNS.get(e["city"]) or {"Rest of Hocking County": (39.48, -82.52),
                                             "Rest of Fairfield County": (39.72, -82.55),
                                             "Rest of Perry County": (39.70, -82.25),
                                             "Rest of Ross County": (39.40, -82.85)}.get(e["city"])
        try:
            lat, lon = float(e["lat"]), float(e["lon"])
            off = abs(lat - anchor[0]) > 0.3 or abs(lon - anchor[1]) > 0.3
        except (TypeError, ValueError):
            off = True
        if off or len(pts.get((e.get("lat"), e.get("lon")), ())) > 1:
            e["lat"] = e["lon"] = None
    return out


def hocking_hills():
    """Hocking Hills Tourism Association (explorehockinghills.com, Umbraco CMS). robots.txt allows all agents
    (an empty Disallow) and names no AI agents. The food & drink pages come from the public /sitemap; each is
    fetched once, 2.5 s apart, and read by hh_place(), then hh_clean()."""
    sm = get("https://www.explorehockinghills.com/sitemap", delay=2.5)
    urls = [u for u in dict.fromkeys(re.findall(r"<loc>(https://www\.explorehockinghills\.com/food-drink/[^<]+)</loc>",
                                                sm)) if u.rstrip("/").count("/") >= 5]
    out = []
    for u in urls:
        try:
            e = hh_place(get(u, delay=2.5), u)
        except Exception:  # noqa: BLE001  a page that fails is skipped, not retried around
            continue
        if e:
            out.append(e)
    return hh_clean(out)


SOURCES["hocking_hills"] = (hocking_hills, "Explore Hocking Hills (Hocking Hills Tourism Association) listing")


MADISON_BASE = "https://www.madisoncountyohio.org"
MADISON_FOOD_CATS = ("restaurants-food-beverage", "restaurants", "restaurants-specialty-dining", "food-trucks",
                     "bakery", "bar-pub", "coffee-shop", "food-beverage-catering")
MADISON_TOWNS = {"sedalia", "midway", "south solon", "lafayette", "choctaw lake", "range", "big plain",
                 "summerford", "georgesville", "west jeff"}
MADISON_NOT_VENUE = re.compile(r"\benterprises\b", re.I)  # a franchisee's office (Holowicki Enterprises, McDonalds)
MADISON_CHAIN = re.compile(r"starbucks\.com|dairyqueen\.com|mcdonalds\.com|scooterscoffee\.com", re.I)


def madison_place(page, url):
    """One madisoncountyohio.org directory listing -> list entry, or None. The page carries a schema.org
    Organization record (name, telephone, the email the member gave the chamber, one-line address) and, in the
    listing block above "Want your business listed here?", the member's own Website button and any Facebook /
    Instagram links. The chamber's own footer links are outside that block and never taken. The town is read
    from the address: a sweep town keeps its name (a Springfield food truck stays Springfield), any other
    Madison County place goes to "Rest of Madison County", anything else is dropped as not placed in the ring."""
    sys.path.insert(0, os.path.dirname(__file__))
    import columbus_sweep as cs
    from londonfood import social
    biz = next((b for b in ld_blocks(page) if b.get("@type") in {"Organization", "LocalBusiness"} | FOOD_TYPES), None)
    if not biz:
        return None
    name = html_text(biz.get("name", "")).strip().replace("\u2019", "'")
    name = re.sub(r"\s*\(DBA\).*$", "", name, flags=re.I)  # "The Historic Red Brick Tavern (DBA) Stagecoach ..."
    name = re.sub(r",?\s+(LLC|Inc\.?)$", "", name).strip()
    if not name or MADISON_NOT_VENUE.search(name):
        return None
    a = biz.get("address") or {}
    one = (a.get("streetAddress") if isinstance(a, dict) else str(a)) or ""
    parts = [p.strip() for p in one.split(",")]
    parts = [p for p in parts if p and p.upper() not in ("US", "USA", "UNITED STATES")]
    town = street = ""
    if len(parts) >= 3:
        street, town = ", ".join(parts[:-2]), parts[-2]
    elif len(parts) == 2 and re.match(r"(OH|Ohio)\b", parts[1]):
        street, town = "", parts[0]
    towns = {t.lower(): t for t in cs.TOWNS if cs.TOWNS[t]}
    tl = re.sub(r"^mt\.? ", "mount ", town.lower())
    if tl in towns:
        city = towns[tl]
    elif tl in MADISON_TOWNS:
        city = "Rest of Madison County"
    else:
        return None
    i = page.find("<h1")
    j = page.find("Want your business listed here", i)
    block = page[i:j] if i >= 0 and j > i else ""
    own = "madisoncountyohio"
    web = ig = fb = ""
    for h in re.findall(r'href="([^"]+)"', block):
        h = html_text(h).strip()
        if "instagram.com" in h and not ig:
            ig = social.canonical_instagram(h) or ""
        elif "facebook.com" in h and "sharer" not in h and not fb:
            fb = social.canonical_facebook(h) or ""
        elif h.startswith("http") and not web and own not in h and not SKIP_DOMAINS.search(h) \
                and "google." not in h and "chamberhive" not in h:
            web = re.sub(r"[?#].*$", "", h)
    if own in ig.lower() or own in fb.lower() or "MadisonCountyChamber" in fb:
        ig = fb = ""
    if web and (MADISON_CHAIN.search(web) or HH_CHAIN.search(web)):
        web = ""
    found = emails.extract_emails(biz.get("email") or "")
    em = found[0].lower() if found else ""
    if own in em:
        em = ""
    cat_txt = html_text(re.sub(r"<[^>]+>", " ", block[:3000])).lower()
    s = name.lower()
    category = "Food truck" if "food truck" in cat_txt or "concession" in s else \
        "Cafe" if "coffee" in s or "tea" in s.split() or "steep" in s else "Bakery" if "bak" in s else \
        "Ice cream" if "scoops" in s or "treats" in s else "Bar" if "bar & grill" in s or "tavern" in s else \
        "Pizza" if "pizza" in s else "Restaurant"
    return {"name": name, "email": em, "website": web, "instagram": ig, "facebook": fb,
            "phone": (biz.get("telephone") or "").strip(), "address": street, "city": city, "category": category,
            "lat": None, "lon": None, "source": url}


def madison_chamber():
    """Madison County Chamber of Commerce public member directory (madisoncountyohio.org, ChamberHive on the
    chamber's own domain, not GrowthZone / ChamberMaster and not a members.* site). robots.txt allows all
    agents except calendar views and directory search queries (?q=), which are not used, and names no AI
    agents. The food category pages (?category=<slug>) are read for listing ids; each listing is fetched once,
    2.5 s apart, read by madison_place(), then the hh_clean() second pass (another business's site, handle or
    email on a venue is cleared, not guessed)."""
    ids = []
    for c in MADISON_FOOD_CATS:
        try:
            pg = get(f"{MADISON_BASE}/directory?category={c}", delay=2.5)
        except Exception:  # noqa: BLE001
            continue
        ids += re.findall(r'href="/directory/listings/(\d+)"', pg)
    out = []
    for lid in dict.fromkeys(ids):
        u = f"{MADISON_BASE}/directory/listings/{lid}"
        try:
            e = madison_place(get(u, delay=2.5), u)
        except Exception:  # noqa: BLE001
            continue
        if e:
            out.append(e)
    return hh_clean(out)


SOURCES["madison_chamber"] = (madison_chamber, "Madison County Chamber of Commerce directory")


GAHANNA_BASE = "https://www.visitgahanna.com"
GAHANNA_CATS = {"Breweries-Distilleries-57": "Brewery", "Coffee-Shops-Bakeries-13": "Cafe", "Desserts-82": "Dessert",
                "Pizza-67": "Pizza", "Restaurants-14": "Restaurant", "Hometown-Flavor-36": "Restaurant",
                "Herbal-Cocktail-Trail-52": "Bar"}
GAHANNA_NOT_VENUE = re.compile(r"mixers\b", re.I)  # Simple Times Mixers: a cocktail-mixer maker, not a venue
# a chain's head-office site is not the branch's own (cleared, not guessed)
GAHANNA_CHAIN = re.compile(r"baskinrobbins\.com|dairyqueen\.com|coldstonecreamery\.com|citybbq\.com|modpizza\.com|"
                           r"mypiada\.com|nothingbundtcakes\.com|udfinc\.com|ritasice\.com|graeters\.com", re.I)


def gahanna_place(page, url, category=""):
    """One visitgahanna.com destination page -> list entry, or None. The page's own schema.org block is the
    bureau's (name "Visit Gahanna", 110 Mill Street), so it is never read; the listing is the <h3> name after
    the breadcrumb, then the address (map link text), phone (tel: link) and the "View Website" button. The town
    is read from the address and must be a sweep town (Gahanna, Columbus, ...); the bureau's own site, social
    pages and email are never taken; a mailto: link in the listing box is the email the venue gave the bureau.
    A " - <street>" branch suffix is cut from the name ("United Dairy Farmers -
    Cherry Bottom Rd.")."""
    sys.path.insert(0, os.path.dirname(__file__))
    import columbus_sweep as cs
    i = page.find("breadcrumbs-custom-path")
    j = page.find("Explore Further", i)
    if i < 0 or j < 0:
        return None
    block = page[i:j]
    m = re.search(r"<h3[^>]*>(.*?)</h3>", block, re.S)
    if not m:
        return None
    name = html_text(re.sub(r"<[^>]+>", "", m.group(1))).strip().replace("\u2019", "'")
    name = re.sub(r"\s+-\s+[^-]*\b(Rd|St|Ave|Road|Street|Avenue|Blvd|Pike)\.?$", "", name, flags=re.I).strip()
    if not name or name.lower() == "visit gahanna" or GAHANNA_NOT_VENUE.search(name):
        return None
    k = block.find("fa-map-marker")  # the address is the link text in the map-marker box (goo.gl or g.page)
    am = re.search(r'<a href="[^"]*"[^>]*>(.*?)</a>', block[k:], re.S) if k >= 0 else None
    addr = html_text(re.sub(r"<[^>]+>", "", am.group(1))).strip() if am else ""
    parts = [p.strip() for p in addr.split(",") if p.strip()]
    if len(parts) < 3:
        return None
    street, town = ", ".join(parts[:-2]), parts[-2]
    towns = {t.lower(): t for t in cs.TOWNS if cs.TOWNS[t]}
    city = towns.get(town.lower())
    if not city:
        return None
    pm = re.search(r'href="tel:([^"]+)"', block)
    wm = re.search(r'<a href="(https?://[^"]+)"[^>]*>\s*View Website\s*</a>', block, re.I)
    web = wm.group(1).strip() if wm else ""
    if web and ("visitgahanna" in web or SKIP_DOMAINS.search(web) or GAHANNA_CHAIN.search(web)):
        web = ""
    found = emails.extract_emails(" ".join(re.findall(r'href="mailto:([^"?]+)', block)))
    em = next((x.lower() for x in found if "visitgahanna" not in x.lower()), "")
    return {"name": name, "email": em, "website": web, "instagram": "", "facebook": "",
            "phone": pm.group(1).strip() if pm else "", "address": street, "city": city,
            "category": category or "Restaurant", "lat": None, "lon": None, "source": url}


def visit_gahanna():
    """Visit Gahanna (the Gahanna Convention & Visitors Bureau, visitgahanna.com). There is no robots.txt (the
    path returns the home page), the pages carry robots "index, follow", and no AI or training restriction is
    published. The Dine & Drink page and its category pages list the destination pages; each is fetched once,
    2.5 s apart, read by gahanna_place(), then the hh_clean() second pass."""
    links = {}
    for slug, cat in [("", "")] + list(GAHANNA_CATS.items()):
        u = f"{GAHANNA_BASE}/Explore/Locations/{slug}/" if slug else f"{GAHANNA_BASE}/Explore/Dining/"
        try:
            pg = get(u, delay=2.5)
        except Exception:  # noqa: BLE001
            continue
        for h in re.findall(r'href="(/Explore/Destinations/[^"]+/)"', pg):
            if not links.get(h):  # the first category a page is listed under
                links[h] = cat
    out = []
    for h, cat in links.items():
        u = GAHANNA_BASE + h
        try:
            e = gahanna_place(get(u, delay=2.5), u, cat)
        except Exception:  # noqa: BLE001
            continue
        if e:
            out.append(e)
    return hh_clean(out)


SOURCES["visit_gahanna"] = (visit_gahanna, "Visit Gahanna (Gahanna CVB) Dine & Drink listing")


LOGAN_BASE = "https://www.experiencelogancounty.com"
# the listing pages; /savor.html (the Savor landing page) is disallowed in robots.txt, so it is never fetched
LOGAN_PAGES = {"breakfast": "Restaurant", "lunch": "Restaurant", "dinner": "Restaurant", "dessert": "Dessert",
               "drinks": "Bar", "savor-in-indian-lake": "Restaurant"}
# Logan County places outside the sweep towns (Bellefontaine is one): they go to the county bucket
LOGAN_TOWNS = {"russells point", "russels point", "lakeview", "huntsville", "belle center", "west liberty", "degraff",
               "de graff", "zanesfield", "west mansfield", "quincy", "rushsylvania", "east liberty", "ridgeway",
               "lewistown", "middleburg", "indian lake"}


# the bureau's own pages, an online-store platform, a chain's head-office site (not the branch's own), and a
# lapsed domain that now redirects to an unrelated site (vicariospizzaandpasta.com, checked 2027-01-01)
LOGAN_SKIP = re.compile(r"experiencelogancounty|shopsettings\.com|cassanos\.com|whitscustard\.com|"
                        r"vicariospizzaandpasta\.com", re.I)


def logan_town(addr):
    """"2527 US 68 South, Suite 4, Bellefontaine" -> ("2527 US 68 South, Suite 4", "Bellefontaine");
    "13627 St. Rt. 235-Lakeview" -> ("13627 St. Rt. 235", "Rest of Logan County"). The town must be written at
    the end; a sweep town keeps its name, another Logan County place goes to the county bucket, and anything
    else (no town, or a town outside the ring) gives ("", "")."""
    sys.path.insert(0, os.path.dirname(__file__))
    import columbus_sweep as cs
    a = re.sub(r"[,\s]+(OH|Ohio)\.?(\s+\d{5}(-\d{4})?)?\s*$", "", (addr or "").strip(), flags=re.I).strip(" ,.")
    towns = {t.lower(): t for t in cs.TOWNS if cs.TOWNS[t] and t != "Logan"}  # Logan is the Hocking County town
    towns.update({t: "Rest of Logan County" for t in LOGAN_TOWNS})
    low = a.lower()
    for t in sorted(towns, key=len, reverse=True):
        if low.endswith(t) and (len(low) == len(t) or not low[-len(t) - 1].isalnum()):
            street = a[:-len(t)].strip(" ,.-\u2013")
            return (street, towns[t]) if re.match(r"\d", street) else ("", "")
    return "", ""


def logan_title(name):
    """The bureau writes many names in lower or upper case ("vicario's pizza & pasta"): first letters up."""
    if name != name.lower() and name != name.upper():
        return name
    return " ".join(w[:1].upper() + w[1:].lower() for w in name.split())


def logan_cells(page, url, category="Restaurant"):
    """One Logan County Visitors Bureau listing page (Weebly) -> entries. Each venue is one column cell: the first
    title is the name, the next the address, and the cell's button is its link (the venue's site, its Facebook
    page, or a tel: number). Ordering platforms and the bureau's own pages are not taken as websites."""
    import html as _html
    page = re.sub(r"<script.*?</script>", "", page, flags=re.S)
    out = []
    for cell in re.split(r'<td class="wsite-multicol-col"', page)[1:]:
        heads = [_html.unescape(re.sub(r"<[^>]+>", " ", h)).replace("\u200b", "").replace("\u2019", "'")
                 for h in re.findall(r"<h2[^>]*>(.*?)</h2>", cell, re.S)]
        heads = [re.sub(r"\s+", " ", h).strip() for h in heads if h.strip(" \u200b")]
        if len(heads) < 2:
            continue
        street, city = logan_town(heads[1])
        if not city:
            continue
        name = logan_title(heads[0])
        btn = re.search(r'<a class="wsite-button[^"]*" href="([^"]+)"', cell)
        link = btn.group(1).strip() if btn else ""
        phone = web = fb = ""
        if link.startswith("tel:"):
            phone = link[4:]
        elif re.search(r"facebook\.com", link, re.I):
            fb = re.sub(r"/photos/?$", "", re.sub(r"[?&](fbclid|ref)=[^&]*", "", link)).rstrip("/")
        elif link.startswith("http") and not (SKIP_DOMAINS.search(link) or KNOX_PLATFORM.search(link)
                                              or KNOX_CHAIN.search(link) or LOGAN_SKIP.search(link)):
            web = re.sub(r"\?fbclid=.*$", "", link)
        out.append({"name": name, "email": "", "website": web, "instagram": "", "facebook": fb, "phone": phone,
                    "address": street, "city": city, "category": category, "lat": None, "lon": None,
                    "source": url})
    return out


def logan_dedupe(entries):
    """One venue is listed on several pages (breakfast, lunch, the Indian Lake page), sometimes with another
    town or a typo in the house number: the same name, or the same street address with the same start of name,
    is one venue, and so is the same Facebook page or website ("Tilton Hilton" and "Tilton Hilton Ice Cream");
    blanks are filled from its other listings."""
    out = []
    for e in entries:
        k = norm(e["name"]).replace(" ", "")
        hit = next((o for o in out if norm(o["name"]).replace(" ", "") == k
                    or (e["facebook"] and e["facebook"].lower() == o["facebook"].lower())
                    or (e["website"] and dom(e["website"]) == dom(o["website"]))
                    or (street_key(e["address"]) and street_key(e["address"]) == street_key(o["address"])
                        and norm(e["name"])[:4] == norm(o["name"])[:4])), None)
        if not hit:
            out.append(dict(e))
            continue
        for f in ("website", "facebook", "phone"):
            hit[f] = hit[f] or e[f]
    return out


def visit_logan():
    """Logan County Visitors Bureau (experiencelogancounty.com, a Weebly site). robots.txt names no AI agents and
    disallows only a few paths for all agents (among them /savor.html, which is left alone); no AI or training
    restriction is published. The six dining pages are fetched once, 3 s apart (no per-venue pages), read by
    logan_cells(), merged by logan_dedupe(), then the hh_clean() second pass (links that name another venue)."""
    out = []
    for slug, cat in LOGAN_PAGES.items():
        u = f"{LOGAN_BASE}/{slug}.html"
        try:
            out += logan_cells(get(u, delay=3.0), u, cat)
        except Exception:  # noqa: BLE001
            continue
    return hh_clean(logan_dedupe(out))


SOURCES["visit_logan"] = (visit_logan, "Logan County Visitors Bureau (experiencelogancounty.com) dining listings")


UWI_BASE = "https://uptownwestervilleinc.com"
# a chain's head-office site is not the Uptown branch's own (cleared, not guessed)
UWI_CHAIN = re.compile(r"dairyqueen\.com|whitscustard\.com|whitsfrozencustard\.com", re.I)


def uwi_place(page, url):
    """One uptownwestervilleinc.com place page -> list entry, or None. The venue's own schema.org LocalBusiness
    block (GeoDirectory) gives the name, telephone, street address, town and sameAs links (website, Facebook,
    Instagram); the site's own Organization block and its header social links (UptownWvilleInc,
    uptownwestervilleinc) are never read. The town must be a sweep town. No email is published on these pages."""
    sys.path.insert(0, os.path.dirname(__file__))
    import columbus_sweep as cs
    biz = next((b for b in ld_blocks(page) if b.get("@type") == "LocalBusiness" and b.get("name")), None)
    if not biz:
        return None
    name = html_text(biz["name"]).strip().replace("\u2019", "'")
    addr = biz.get("address") or {}
    towns = {t.lower(): t for t in cs.TOWNS if cs.TOWNS[t]}
    city = towns.get(str(addr.get("addressLocality") or "").strip().lower())
    if not name or not city:
        return None
    web = fb = ig = ""
    same = biz.get("sameAs") or []
    for u in [same] if isinstance(same, str) else same:
        u = str(u).strip()
        if re.search(r"uptownwestervilleinc|uptownwvilleinc", u, re.I):
            continue
        if re.search(r"facebook\.com/", u, re.I):
            fb = fb or u
        elif re.search(r"instagram\.com/", u, re.I):
            ig = ig or u
        elif re.match(r"https?://", u) and not SKIP_DOMAINS.search(u) and not UWI_CHAIN.search(u):
            web = web or u
    return {"name": name, "email": "", "website": web, "instagram": ig, "facebook": fb,
            "phone": str(biz.get("telephone") or "").strip(), "address": str(addr.get("streetAddress") or "").strip(),
            "city": city, "category": "Restaurant", "lat": None, "lon": None, "source": url}


def uptown_westerville():
    """Uptown Westerville Inc (the Uptown Westerville business district organisation, uptownwestervilleinc.com)
    Food & Beverage business directory. robots.txt (checked 2027-01-01) names no AI agents and disallows only
    admin, API and search paths; no Content-Signal or training restriction is published. The category page is
    read once and each place page once, 3 s apart, by uwi_place(), then the hh_clean() second pass."""
    pg = get(f"{UWI_BASE}/places/category/food-bev/", delay=3)
    links = []
    for h in re.findall(r'href="(https://uptownwestervilleinc\.com/places/[^"#?]+/)"', pg):
        tail = h[len(UWI_BASE) + len("/places/"):].strip("/")
        if tail and "/" not in tail and tail not in ("feed",) and h not in links:
            links.append(h)
    out = []
    for u in links:
        try:
            e = uwi_place(get(u, delay=3), u)
        except Exception:  # noqa: BLE001
            continue
        if e:
            out.append(e)
    return hh_clean(out)


SOURCES["uptown_westerville"] = (uptown_westerville, "Uptown Westerville Inc Food & Beverage business directory")


DMI_BASE = "https://www.shopdineexploreandmore.com"
# the organisation's own pages and social accounts are never taken as a venue's
DMI_OWN = re.compile(r"shopdineexploreandmore|downtownmansfield|officialdmi", re.I)


def dmi_rows(page, url):
    """One shopdineexploreandmore.com/dine table page -> list entries. Each Wix table row is ORGANIZATION (the
    name, linked to the venue's own website, Facebook or Instagram page), ADDRESS (street only: every listing is
    in downtown Mansfield) and PHONE NUMBER."""
    out = []
    for row in re.findall(r'<tr class="[^"]*wixui-table__row"[^>]*>(.*?)</tr>', page, re.S):
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        if len(cells) < 3:
            continue
        text = [html_text(re.sub(r"<[^>]+>", " ", c)).strip() for c in cells]
        name = re.sub(r"\s+", " ", text[0]).replace("\u2019", "'").strip()
        if not name or DMI_OWN.search(name) or re.match(r"(?i)organization$", name):
            continue
        lm = re.search(r'href="(https?://[^"]+)"', cells[0])
        link = lm.group(1).strip() if lm and not DMI_OWN.search(lm.group(1)) else ""
        web = fb = ig = ""
        if re.search(r"facebook\.com/", link, re.I):
            fb = link
        elif re.search(r"instagram\.com/", link, re.I):
            ig = link
        elif link and not SKIP_DOMAINS.search(link):
            web = link
        out.append({"name": name, "email": "", "website": web, "instagram": ig, "facebook": fb,
                    "phone": re.sub(r"\s+", " ", text[2]), "address": re.sub(r"\s+", " ", text[1]),
                    "city": "Mansfield", "category": "Restaurant", "lat": None, "lon": None, "source": url})
    return out


def downtown_mansfield():
    """Downtown Mansfield Inc (DMI), the downtown Mansfield business district organisation: the Dine table on
    its Shop Dine Explore site (shopdineexploreandmore.com, linked from downtownmansfield.com as the
    interactive map). robots.txt (checked 2027-01-01) allows all agents, disallows only ?lightbox= links and
    publishes "Content-Signal: search=yes, ai-input=yes"; it names no AI agents. The table is paged
    (?comp-kcnr3qrs_page=N); each page is read once, 3 s apart, until a page adds no new row, then the
    hh_clean() second pass (links that name another venue are cleared)."""
    out, seen = [], set()
    for n in range(1, 11):
        u = f"{DMI_BASE}/dine" + (f"?comp-kcnr3qrs_page={n}" if n > 1 else "")
        try:
            rows = dmi_rows(get(u, delay=3), u)
        except Exception:  # noqa: BLE001
            break
        new = [e for e in rows if (norm(e["name"]), e["address"]) not in seen]
        if not new:
            break
        for e in new:
            seen.add((norm(e["name"]), e["address"]))
        out += new
    return hh_clean(out)


SOURCES["downtown_mansfield"] = (downtown_mansfield, "Downtown Mansfield Inc Shop Dine Explore dining table")


VDO_BASE = "https://www.visitdublinohio.com"
# whole words only: "Public Art" is not a pub, "Barber" is not a bar
VDO_FOOD = re.compile(r"\b(?:restaurants?|food|dining|drinks?|brew\w*|bars?|pubs?|taverns?|winer\w*|distill\w*|"
                      r"coffee|caf[eé]s?|bakery|bakeries|desserts?|ice cream|sweets|treats)\b", re.I)
VDO_OWN = re.compile(r"visitdublinohio|dublincvb|simpleview", re.I)
# listed under dining but not a venue to contact as one: museums, private golf clubs, a restaurant group's office
VDO_NONFOOD = re.compile(r"^cosi$|history center|golf club|^the club at|^cameron mitchell restaurants$", re.I)


def vdo_place(page, url):
    """One visitdublinohio.com /listing/<slug>/<id>/ page -> list entry, or None. The Simpleview detail page
    carries the venue's record as `var data = {...};`: title, primaryCategory (catname / subcatname), phone,
    address1, city, latitude / longitude, weburl and a social list (smserviceid 4 Facebook, 13 Instagram).
    The site's own header links (DublinCVB, visitdublinohio) are never read. Only food and drink categories,
    and only towns the sweep covers. No email is published on these pages."""
    sys.path.insert(0, os.path.dirname(__file__))
    import columbus_sweep as cs
    m = re.search(r"var data = (\{.*?\});\s*\n", page)
    if not m:
        return None
    try:
        d = json.loads(m.group(1))
    except ValueError:
        return None
    cat = d.get("primaryCategory") or {}
    cats = f"{cat.get('catname') or ''} {cat.get('subcatname') or ''}"
    if not VDO_FOOD.search(cats):
        return None
    name = html_text(str(d.get("title") or "")).replace("\u2019", "'").strip()
    towns = {t.lower(): t for t in cs.TOWNS if cs.TOWNS[t]}
    city = towns.get(str(d.get("city") or "").strip().lower())
    if not name or not city or VDO_NONFOOD.search(name):
        return None
    web = str(d.get("weburl") or "").strip()
    if not re.match(r"https?://", web) or SKIP_DOMAINS.search(web) or VDO_OWN.search(web):
        web = ""
    fb = ig = ""
    for s in d.get("social") or []:
        v = str((s or {}).get("value") or "").strip()
        if not v or VDO_OWN.search(v):
            continue
        if re.search(r"facebook\.com/", v, re.I):
            fb = fb or v
        elif re.search(r"instagram\.com/", v, re.I):
            ig = ig or v
    return {"name": name, "email": "", "website": web, "instagram": ig, "facebook": fb,
            "phone": str(d.get("phone") or "").strip(), "address": str(d.get("address1") or "").strip(),
            "city": city, "category": "Restaurant", "lat": d.get("latitude"), "lon": d.get("longitude"),
            "source": url}


def visit_dublin():
    """Visit Dublin Ohio (Dublin Convention & Visitors Bureau, visitdublinohio.com, Simpleview CMS). robots.txt
    (checked 2027-01-01) is "User-agent: *", disallows only /plugins/crm/count/, asks Crawl-delay: 2 and names
    no AI agents; no llms.txt or Content-Signal. The /listing/ pages come from the public sitemap.xml; each is
    read once, 3 s apart, by vdo_place(), then the hh_clean() second pass."""
    sm = get(f"{VDO_BASE}/sitemap.xml", delay=3)
    urls = list(dict.fromkeys(re.findall(r"<loc>(https://www\.visitdublinohio\.com/listing/[^<]+)</loc>", sm)))
    out = []
    for n, u in enumerate(urls, 1):
        try:
            e = vdo_place(get(u, delay=3), u)
        except Exception:  # noqa: BLE001  a page that fails is skipped, not retried around
            continue
        if e:
            out.append(e)
        if n % 50 == 0:
            print(f"  visit_dublin {n}/{len(urls)}: {len(out)} food listings", flush=True)
    return hh_clean(out)


SOURCES["visit_dublin"] = (visit_dublin, "Visit Dublin Ohio (Dublin CVB) listing")


DCH_URL = "https://downtownchillicothe.com/where-to-shop/"
DCH_OWN = re.compile(r"downtownchillicothe|chaddesignsit|gcrcd|chillicothe(?:ohio)?\.com|visitchillicotheohio", re.I)


def dch_items(page, url=DCH_URL):
    """The rendered store-locator list on downtownchillicothe.com/where-to-shop/ -> list entries. Each
    `<div class="item" data-id="N">` carries p-title (name), the first p-area (street <br> town, state, zip),
    "Phone: ..." and p-category. Only the Dining category is kept (Shop, Professional, Available Spaces and the
    rest are not venues); the unfilled list template ({{:title}}) is skipped. A link on the item is taken only
    when it is the venue's own (never the organisation's, its designer's or the town's sites)."""
    out, seen = [], set()
    for it in re.split(r'<div class="item" data-id="', page)[1:]:
        cat = re.search(r'p-category">(?:<[^>]+>|\s)*([^<]+)', it)
        if not cat or not re.search(r"\bDining\b", cat.group(1)):
            continue
        t = re.search(r'p-title">([^<]+)', it)
        name = html_text(t.group(1)).replace("\u2019", "'") if t else ""
        if not name or "{{" in name:
            continue
        a = re.search(r'p-area">(.*?)</p>', it, re.S)
        parts = [html_text(re.sub(r"<[^>]+>", "", p)).strip(" ,") for p in re.split(r"<br\s*/?>", a.group(1))] if a else []
        street = parts[0] if parts else ""
        town = (parts[1].split(",")[0].strip() if len(parts) > 1 else "") or "Chillicothe"
        ph = re.search(r"Phone:\s*([^<]+)", it)
        phone = re.split(r"\s+or\s+", ph.group(1).strip())[0] if ph else ""
        web = fb = ig = ""
        for h in re.findall(r'href="(https?://[^"]+)"', it):
            if DCH_OWN.search(h):
                continue
            if re.search(r"facebook\.com/", h, re.I):
                fb = fb or h
            elif re.search(r"instagram\.com/", h, re.I):
                ig = ig or h
            elif not SKIP_DOMAINS.search(h):
                web = web or h
        k = (norm(name), street_key(street))
        if k in seen:
            continue
        seen.add(k)
        out.append({"name": name, "email": "", "website": web, "instagram": ig, "facebook": fb, "phone": phone,
                    "address": street, "city": town, "category": "Restaurant", "lat": None, "lon": None,
                    "source": url})
    return out


def downtown_chillicothe():
    """Downtown Chillicothe / Main Street Chillicothe (downtownchillicothe.com, the downtown business district
    organisation). robots.txt (checked 2027-01-01) is the Yoast default, "User-agent: *" with an empty
    Disallow; no AI agent named, no Content-Signal; its llms.txt is Yoast's page index "meant for consumption
    by LLMs", not a restriction. The Where to Shop page builds its list in the browser (Agile Store Locator),
    so the page is rendered once in a real browser with the honest research user agent (tools/render_page.js)
    and the rendered list is read by dch_items(); no plugin endpoint is called directly."""
    env = dict(os.environ, NODE_PATH=subprocess.run(["npm", "root", "-g"], capture_output=True,
                                                    text=True).stdout.strip())
    r = subprocess.run(["node", os.path.join(os.path.dirname(__file__), "render_page.js"), DCH_URL, UA["User-Agent"]],
                       capture_output=True, text=True, timeout=180, env=env)
    return dch_items(r.stdout, DCH_URL)


SOURCES["downtown_chillicothe"] = (downtown_chillicothe, "Downtown Chillicothe (Main Street Chillicothe) dining list")


DBP_BASE = "https://www.downtownbellefontaine.com"
# the Partnership's own pages, accounts and the sites in its footer are never taken as a venue's
DBP_OWN = re.compile(r"downtownbellefontaine|mostloveableoh|downtowndaysbtown|ohiochristmascapital|smallnation|"
                     r"experiencelogancounty|logancountyohio|UC-FzBz5XmCKookpUvEtdveA", re.I)
# not the venue's own site: a chain's head-office site (Whit's), a local listing page (We Spend Local)
DBP_NOT_OWN = re.compile(r"whitscustard\.com|whitsfrozencustard\.com|wespendlocal\.com", re.I)


def dbp_place(page, url):
    """One downtownbellefontaine.com/businesses/<slug> page -> list entry, or None. The venue's own schema.org
    LocalBusiness block gives the name, street, town and map point (the site's Organization / TouristDestination
    blocks are never read). Phone, published email, website and the venue's Facebook / Instagram links are read
    only from the page's "Contact Information" box (up to "Is this your business?"), so header and footer links
    are never taken. The town must be a sweep town."""
    sys.path.insert(0, os.path.dirname(__file__))
    import columbus_sweep as cs
    biz = next((b for b in ld_blocks(page) if b.get("@type") == "LocalBusiness" and b.get("name")), None)
    if not biz:
        return None
    name = re.sub(r"\s+", " ", html_text(str(biz["name"]))).strip().replace("\u2019", "'").replace("\u2018", "'")
    addr = biz.get("address") or {}
    towns = {t.lower(): t for t in cs.TOWNS if cs.TOWNS[t]}
    city = towns.get(str(addr.get("addressLocality") or "").strip().lower())
    if not name or not city:
        return None
    i = page.find("Contact Information")
    j = page.find("Is this your business?", i)
    box = page[i:j] if i >= 0 else ""
    if i >= 0 and j < 0:
        box = page[i:i + 6000]
    tel = re.search(r'href="tel:([^"]+)"', box)
    em = ""
    for m in re.findall(r'href="mailto:([^"?]+)', box):
        got = emails.extract_emails(urllib.parse.unquote(m))
        if got:
            em = got[0]
            break
    web = fb = ig = ""
    for h in re.findall(r'href="(https?://[^"]+)"', box):
        h = html_text(h).strip()
        if DBP_OWN.search(h) or re.search(r"google\.[a-z.]+/maps", h, re.I):
            continue
        if re.search(r"facebook\.com/", h, re.I):
            fb = fb or h
        elif re.search(r"instagram\.com/", h, re.I):
            ig = ig or h
        elif not SKIP_DOMAINS.search(h) and not DBP_NOT_OWN.search(h):
            web = web or h
    geo = biz.get("geo") or {}
    try:
        lat, lon = float(geo.get("latitude")), float(geo.get("longitude"))
    except (TypeError, ValueError):
        lat = lon = None
    return {"name": name, "email": em, "website": web, "instagram": ig, "facebook": fb,
            "phone": tel.group(1).strip() if tel else "", "address": str(addr.get("streetAddress") or "").strip(),
            "city": city, "category": "Restaurant", "lat": lat, "lon": lon, "source": url}


def dbp_links(page):
    """Business page links on a downtownbellefontaine.com category page (category and paging links left out)."""
    out = []
    for h in re.findall(r'href="(https://www\.downtownbellefontaine\.com/businesses/[^"/?#]+)"', page):
        if h.rsplit("/", 1)[-1] != "category" and h not in out:
            out.append(h)
    return out


def downtown_bellefontaine():
    """Downtown Bellefontaine Partnership (downtownbellefontaine.com, the downtown Bellefontaine business district
    organisation, Logan County). robots.txt (checked 2027-01-02) allows all agents, disallows only portal, admin,
    login and register paths, and welcomes AI assistants by name (ClaudeBot: Allow /); its llms.txt is a page
    index, not a restriction; no Content-Signal. The Food & Drink category page (and its ?page=N pages, if any)
    is read once, then each business page once, 3 s apart, by dbp_place(), then the hh_clean() second pass."""
    links = []
    for n in range(1, 6):
        u = f"{DBP_BASE}/businesses/category/food-drink" + (f"?page={n}" if n > 1 else "")
        try:
            new = [h for h in dbp_links(get(u, delay=3)) if h not in links]
        except Exception:  # noqa: BLE001
            break
        if not new:
            break
        links += new
    out = []
    for u in links:
        try:
            e = dbp_place(get(u, delay=3), u)
        except Exception:  # noqa: BLE001
            continue
        if e:
            out.append(e)
    return hh_clean(out)


SOURCES["downtown_bellefontaine"] = (downtown_bellefontaine, "Downtown Bellefontaine Partnership Food & Drink directory")


FCVB_BASE = "https://www.visitfayco.com"
FCVB_PAGES = {"/dining/": "Restaurant", "/dining/coffee/": "Cafe", "/dining/pubs/": "Bar",
              "/dining/sweet-treats/": "Dessert"}
# Fayette County villages with no town of their own in the sweep; Sabina, Wilmington and the like (Clinton
# County) are outside the ring and dropped
FCVB_TOWNS = {"washington ch": "Washington Court House", "washington court house": "Washington Court House",
              "wch": "Washington Court House", "new holland": "New Holland", "mount sterling": "Mount Sterling",
              "mt sterling": "Mount Sterling", "jeffersonville": "Rest of Fayette County",
              "bloomingburg": "Rest of Fayette County", "milledgeville": "Rest of Fayette County",
              "octa": "Rest of Fayette County", "good hope": "Rest of Fayette County",
              "staunton": "Rest of Fayette County", "jasper mills": "Rest of Fayette County"}
FCVB_OWN = re.compile(r"visitfayco|fayettecountyohio|curator\.io", re.I)
FCVB_NOT_OWN = re.compile(r"roosterswings\.com|dairyqueen\.com|mcdonalds\.com|wendys\.com|bobevans\.com", re.I)


def fcvb_cards(page, url, category="Restaurant"):
    """Listing cards on a visitfayco.com dining page -> list entries. Each card is a `col-md-4` block: an optional
    "Visit Website" link around it (the venue's website, Facebook or Instagram, tracking query dropped), the
    card title, the street and "Town, OH zip" lines and the phone. A chain's head-office site is never taken as
    the venue's. Towns outside Fayette County's ring towns are dropped."""
    out = []
    for chunk in re.split(r'<div class="col-md-4">', page)[1:]:
        t = re.search(r'class="serv_card_title"[^>]*>(.*?)</h2>', chunk, re.S)
        if not t:
            continue
        name = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", t.group(1)))).strip()
        name = name.replace("\u2019", "'").replace("\u2018", "'")
        a = re.search(r'<p class="address">(.*?)</p>', chunk, re.S)
        lines = [re.sub(r"\s+", " ", html_text(x)).strip(" ,") for x in re.split(r"<br\s*/?>", a.group(1))] if a else []
        lines = [x for x in lines if x]
        m = re.match(r"(.+?),\s*OH\b", lines[-1], re.I) if lines else None
        town = re.sub(r"\.", "", m.group(1)).strip().lower() if m else ""
        city = FCVB_TOWNS.get(town)
        if not name or not city:
            continue
        ph = re.search(r'<p class="phone">([^<]*)</p>', chunk)
        web = fb = ig = ""
        for h in re.findall(r'class="quest-tracked-website" href="([^"]+)"', chunk):
            h = html.unescape(h)
            if "profile.php" not in h:  # the tracking query (and any stray search-box query) is not the link
                h = h.split("?", 1)[0]
            h = re.sub(r"[?&]utm_source=.*$", "", h)
            if FCVB_OWN.search(h):
                continue
            if re.search(r"facebook\.com/", h, re.I):
                fb = fb or h
            elif re.search(r"instagram\.com/", h, re.I):
                ig = ig or h
            elif not SKIP_DOMAINS.search(h) and not FCVB_NOT_OWN.search(h):
                web = web or h
        out.append({"name": name, "email": "", "website": web, "instagram": ig, "facebook": fb,
                    "phone": ph.group(1).strip() if ph else "", "address": lines[0] if len(lines) > 1 else "",
                    "city": city, "category": category, "lat": None, "lon": None, "source": url})
    return out


def visit_fayette():
    """Fayette County Visitors Bureau (visitfayco.com, Washington Court House; not fayettecountyohio.com, which
    is skipped for Content-Signal reservations). robots.txt (checked 2027-01-02) is "User-agent: * / Disallow:"
    (allows all), names no AI agent and has no Content-Signal; no llms.txt, no AI-use meta or header. The four
    dining pages are each read once, 3 s apart, by fcvb_cards(), then the hh_clean() second pass. A venue on two
    pages is kept once (same phone and name start, first page wins)."""
    out = []
    for path, cat in FCVB_PAGES.items():
        u = FCVB_BASE + path
        try:
            out += fcvb_cards(get(u, delay=3), u, cat)
        except Exception:  # noqa: BLE001
            continue
    return hh_clean(out)


SOURCES["visit_fayette"] = (visit_fayette, "Fayette County Visitors Bureau dining listings")


# Nationwide Realty Investors' two mixed-use district sites. Their own accounts and footer sites are never taken.
NRI_OWN = re.compile(r"arenadistrict|grandviewyard|nationwiderealtyinvestors|apartmentsattheyard|mailchi\.mp", re.I)
AD_BASE = "https://www.arenadistrict.com"
GY_BASE = "https://www.grandviewyard.com"
AD_NOT_FOOD = {"midwest-cards", "nelsons-convenience-store"}  # a card shop and a convenience store on Food & Drink
# a chain's head-office site or brand-wide account, not the branch's own (branch pages such as
# facebook.com/sunnystreetcafearena or instagram.com/rodiziogrillcbus are kept)
NRI_CHAIN = re.compile(r"jimmyjohns|dineatbuca\.com|bucadibeppo|tedsmontanagrill|rodiziogrill\.com|"
                       r"facebook\.com/RodizioGrill/?$|bostons\.com|bostonspizzausa|sunnystreetcafe\.com|"
                       r"instagram\.com/sunnystreetcafe/?$|panerabread\.com|winanschocolate\.com|instagram\.com/winanschocolate/?$",
                       re.I)


def nri_unchain(e):
    """Clear a chain's head-office website and brand-wide Facebook / Instagram from a branch's entry."""
    for k in ("website", "facebook", "instagram"):
        if e.get(k) and NRI_CHAIN.search(e[k]):
            e[k] = ""
    return e


def _nri_socials(box):
    fb = ig = ""
    for h in re.findall(r'href="(https?://[^"]+)"', box):
        h = html_text(h).strip()
        if NRI_OWN.search(h):
            continue
        if re.search(r"facebook\.com/", h, re.I):
            fb = fb or h
        elif re.search(r"instagram\.com/", h, re.I):
            ig = ig or h
    return fb, ig


def ad_place(page, url):
    """One arenadistrict.com/listing/<slug>/ page -> list entry, or None. The page carries the district map's
    listing records inline; only the record whose detailPageUrl is this page is read (name, street, phone,
    website, map point), and it must be in the "food" category. Facebook / Instagram come only from the page's
    own directory-details__social box (the district's own links in the footer are never read)."""
    rec = None
    for m in re.finditer(r'\{"id":\d+,"lat":.*?"cta":(?:true|false)\}', page):
        try:
            d = json.loads(m.group(0))
        except ValueError:
            continue
        if d.get("detailPageUrl", "").rstrip("/") == url.rstrip("/"):
            rec = d
            break
    if not rec or rec.get("category") != "food":
        return None
    name = re.sub(r"\s+", " ", html_text(rec.get("name") or "")).replace("\u2019", "'").replace("\u2018", "'").strip()
    addr = re.split(r"<br\s*/?>|,\s*Columbus", rec.get("address") or "", flags=re.I)[0]
    addr = re.sub(r"\s+", " ", html_text(addr)).strip(" ,")
    web = ((rec.get("website") or {}).get("url") or "").strip()
    if not web or NRI_OWN.search(web) or SKIP_DOMAINS.search(web):
        web = ""
    i = page.find('class="directory-details__social"')
    box = page[i:page.find("</div>", i)] if i >= 0 else ""
    fb, ig = _nri_socials(box)
    try:
        lat, lon = float(rec.get("lat")), float(rec.get("lng"))
    except (TypeError, ValueError):
        lat = lon = None
    if not name:
        return None
    return {"name": name, "email": "", "website": web, "instagram": ig, "facebook": fb,
            "phone": (rec.get("phone") or "").strip(), "address": addr, "city": "Columbus", "category": "Restaurant",
            "lat": lat, "lon": lon, "source": url}


def gy_place(page, url):
    """One grandviewyard.com/business/<slug>/ page -> list entry, or None. Name from the page title, street,
    phone, website and Facebook / Instagram only from the page's details_contact box. Grandview Yard lies in
    Grandview Heights (the site's own description), though its addresses are written "Columbus, Ohio 43212"."""
    t = re.search(r"<title>(.*?)\s*(?:&#8211;|\u2013|-)\s*Grandview Yard", page, re.S)
    name = re.sub(r"\s+", " ", html_text(t.group(1))).replace("\u2019", "'").strip() if t else ""
    i = page.find('class="details_contact"')
    j = page.find('class="details_content"', i)
    box = page[i:j] if i >= 0 and j > i else ""
    if not name or not box:
        return None
    street = re.search(r'contact_address line-1">\s*(.*?)\s*</div>', box, re.S)
    phone = re.search(r'contact_phone">\s*(.*?)\s*</div>', box, re.S)
    web = ""
    for h in re.findall(r'href="(https?://[^"]+)"', box):
        h = html_text(h).strip()
        if not NRI_OWN.search(h) and not SKIP_DOMAINS.search(h):
            web = h
            break
    fb, ig = _nri_socials(box)
    return {"name": name, "email": "", "website": web, "instagram": ig, "facebook": fb,
            "phone": html_text(phone.group(1)) if phone else "",
            "address": re.sub(r"\s+", " ", html_text(street.group(1))) if street else "",
            "city": "Grandview Heights", "category": "Restaurant", "lat": None, "lon": None, "source": url}


def nri_links(page, base, kind):
    out = []
    for h in re.findall(r'href="(%s/%s/[^"/?#]+/?)"' % (re.escape(base), kind), page):
        h = h.rstrip("/") + "/"
        if h not in out:
            out.append(h)
    return out


def nri_districts():
    """Nationwide Realty Investors' district directories: the Arena District (arenadistrict.com, downtown
    Columbus) Food & Drink page and the Grandview Yard (grandviewyard.com) Restaurants page. robots.txt on both
    (checked 2027-01-02) allows all agents (the Arena District disallows only admin, feed and ?query paths;
    Grandview Yard is the Yoast default with Crawl-delay: 10), names no AI agent, no Content-Signal; both llms.txt
    files are page indexes, not restrictions. Each directory page and each venue page is read once, 10 s apart
    (the Crawl-delay), by ad_place() / gy_place(), then the hh_clean() second pass."""
    out = []
    for base, path, kind, parse in ((AD_BASE, "/food-drink/", "listing", ad_place),
                                    (GY_BASE, "/shop-dine-host/restaurants/", "business", gy_place)):
        try:
            links = nri_links(get(base + path, delay=10), base, kind)
        except Exception:  # noqa: BLE001
            continue
        for u in links:
            if u.rstrip("/").rsplit("/", 1)[-1] in AD_NOT_FOOD:
                continue
            try:
                e = parse(get(u, delay=10), u)
            except Exception:  # noqa: BLE001
                continue
            if e:
                out.append(nri_unchain(e))
    return hh_clean(out)


SOURCES["nri_districts"] = (nri_districts, "Arena District / Grandview Yard (Nationwide Realty Investors) dining directory")


OBDB_CACHE = os.path.expanduser("~/.foodcontacts-cache/gtm/obdb/breweries.jsonl")
OBDB_RING_ZIP = re.compile(r"^(43[0-3]\d\d|437\d\d|456\d\d)")
OBDB_SKIP_TYPES = {"closed", "planning", "large", "contract", "bar"}  # no taproom to contact, or not open
# refused by hand (2027-01-02): the listed domain no longer belongs to the brewery
OBDB_REFUSED = {"elevatorbrewery.com",  # parked page ("/lander")
                "lineagebrew.com"}  # redirects to an unrelated gambling site


def obdb_site(u):
    """A brewery's listed website, tidied: query and fragment dropped ("?utm_source=gmb"); a mistyped host
    ("wwww.actualbeer.com") or a social/booking page is not a website, and is left out rather than corrected."""
    u = (u or "").strip().split("?")[0].split("#")[0]
    if not u:
        return ""
    host = urllib.parse.urlparse(u if "://" in u else "http://" + u).netloc.lower()
    if not host or "." not in host or host.startswith("wwww.") or SKIP_DOMAINS.search(host) \
            or host.removeprefix("www.") in OBDB_REFUSED:
        return ""
    return u


def obdb_entries(rows, ledger, towns):
    """Open Brewery DB rows -> list entries for the Columbus ring. A row with a map point is kept only when its
    H3 res-7 cell is in the ring ledger (the ring is not extended); one without a point only when its ZIP is a
    ring ZIP and its town is already a master town. The town is the brewery's own when the master has that
    town, otherwise the ledger cell's bucket ("Rest of Hocking County")."""
    import h3
    out = []
    for b in rows:
        if b.get("state_province") != "Ohio" or (b.get("brewery_type") or "") in OBDB_SKIP_TYPES:
            continue
        city = (b.get("city") or "").strip()
        try:
            lat, lon = float(b["latitude"]), float(b["longitude"])
        except (KeyError, TypeError, ValueError):
            lat = lon = None
        if lat is not None:
            bucket = ledger.get(h3.latlng_to_cell(lat, lon, 7))
            if not bucket:
                continue
            town = city if city in towns else bucket
        else:
            if not OBDB_RING_ZIP.match(b.get("postal_code") or "") or city not in towns:
                continue
            town = city
        out.append({"name": (b.get("name") or "").strip(), "email": "", "website": obdb_site(b.get("website_url")),
                    "phone": b.get("phone") or "", "address": (b.get("address_1") or b.get("street") or "").strip(),
                    "city": town, "category": "Brewery", "lat": lat if lat is not None else "",
                    "lon": lon if lon is not None else "",
                    "source": "https://api.openbrewerydb.org/v1/breweries/" + b.get("id", "")})
    return out


def obdb():
    """Open Brewery DB (public, documented API, CC0 data), Ohio breweries inside the ring. Read from the copy the
    Auto-GTM lane already keeps (tools/gtm_obdb.py, refreshed every 30 days); nothing new is downloaded when it
    is there. Fill-only (see FILL_ONLY): the data is community-kept and lags closures (Gordon Biersch, Barley's
    Ale House), so an unmatched brewery is not added as a new venue on this one source."""
    if os.path.exists(OBDB_CACHE):
        rows = [json.loads(line) for line in open(OBDB_CACHE)]
    else:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import gtm_obdb
        rows = gtm_obdb.load()
    ledger = {r["cell"]: r["bucket"] for r in csv.DictReader(open(os.path.join(OUT, "h3_cells.csv"))) if r["res"] == "7"}
    towns = {r["city"] for r in csv.DictReader(open(os.path.join(OUT, "columbus_claude_master.csv"), newline=""))}
    return obdb_entries(rows, ledger, towns)


SOURCES["obdb"] = (obdb, "Open Brewery DB (CC0)")
FILL_ONLY = {"obdb"}  # sources whose unmatched entries are not added as new venues


def norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower().replace("&", "and"))


def dom(u):
    return urllib.parse.urlparse(u if "://" in u else "http://" + u).netloc.lower().removeprefix("www.")


def phone10(p):
    d = re.sub(r"\D", "", p or "")
    d = d[1:] if len(d) == 11 and d.startswith("1") else d
    return d if len(d) == 10 else ""


def street_key(a):
    """House number + first street word ("945 King Ave, Columbus" -> "945king"), to match one venue whose two
    listings name different towns (Grandview Heights addresses are often written as Columbus). A numbered state
    or US route is one key however it is written ("7340 OH-161" and "7340 State Route 161 W" -> "7340route161")."""
    r = re.match(r"\s*(\d+)\s+(?:(?:[NSEW]|North|South|East|West)\.?\s+)?(?:State\s+(?:Route|Rte|Rt|Road|Rd|Highway|Hwy)|"
                 r"S\.?R\.?|St\.?\s*Rt\.?|OH|Ohio|US|U\.S\.|Route|Rte)[\s-]*(\d+)\b", a or "", re.I)
    if r:
        return f"{r.group(1)}route{r.group(2)}"
    m = re.match(r"\s*(\d+)\s+(?:(?:[NSEW]|North|South|East|West)\.?\s+)?([A-Za-z0-9]+)", a or "")
    return (m.group(1) + m.group(2).lower()) if m else ""


def same_place(e, r):
    """False when a list entry and a master row are plainly two different branches: different towns, and the
    street address or the phone number also disagree (both given). Used for domain matches, where chains share
    one website across every branch (whitscustard.com in Hilliard and in Delaware)."""
    se, sr = street_key(e.get("address")), street_key(r.get("address"))
    pe, pr = phone10(e.get("phone")), phone10(r.get("phone"))
    if se and sr and se != sr and pe and pr and pe != pr:
        return False  # same town too: two branches of a chain on one site (McDonald's Perimeter / Metro Center)
    town = (e.get("city") or "").lower()
    if not town or town in (r.get("city") or "").lower():
        return True
    if (se and se == sr) or (pe and pe == pr):
        return True
    return not ((se and sr) or (pe and pr))


def far_in_bucket(e, r):
    """True when a list entry and a master row both sit in a "Rest of <county>" bucket but their map points are
    over ~1 km apart: two branches of one name in different villages (Whit's of Apple Valley and of Danville)."""
    if not (e.get("city") or "").startswith("Rest of"):
        return False
    try:
        return abs(float(e["lat"]) - float(r["lat"])) > 0.01 or abs(float(e["lon"]) - float(r["lon"])) > 0.01
    except (KeyError, TypeError, ValueError):
        return False


def same_line(e, r):
    """True when a list entry and a master row give the same phone number or the same street address."""
    pe, se = phone10(e.get("phone")), street_key(e.get("address"))
    return bool((pe and pe == phone10(r.get("phone"))) or (se and se == street_key(r.get("address"))))


def prefix_only_conflict(e, r):
    """True when two names only share their first 14 letters (Hocking Hills Bakery / Hocking Hills Bagel
    Company) and the two street addresses are both given and differ: two businesses, not one."""
    if norm(e.get("name")) == norm(r.get("name")) or same_line(e, r):
        return False
    se, sr = street_key(e.get("address")), street_key(r.get("address"))
    return bool(se and sr and se != sr)


def name_starts(a, b):
    """True when one business name, letters only, is the start of the other and at least 6 letters long
    ("Los Mariachis" / "Los Mariachis Mexican Restaurant"); for rows already known to share a street address."""
    x, y = sorted((norm(re.sub(r"^the\s+", "", a or "", flags=re.I)), norm(re.sub(r"^the\s+", "", b or "", flags=re.I))),
                  key=len)
    return len(x) >= 6 and y.startswith(x)


def branch_base(name):
    """A listing name without its branch label: "El Vaquero - Perimeter" and "El Vaquero (Dublin)" -> "El Vaquero"."""
    return re.sub(r"\s+[-\u2013]\s+.*$|\s*\([^)]*\)\s*$", "", name or "").strip()


ADDR_NAME_GENERIC = {"the", "pizza", "cafe", "coffee", "bar", "grill", "restaurant", "food", "kitchen", "la", "el",
                     "los", "las", "new", "old", "big", "little", "china", "taco", "tacos", "ice", "sweet", "main",
                     "street", "golden", "royal", "super", "mr", "best", "great", "happy", "lucky", "first"}


def same_address_names(a, b):
    """For an entry and a row already known to share a street address in the same town: True when the names
    say one business. One name is the start of the other (name_starts), or one name, at least 6 letters, is
    inside the other ("Dairy Corner" / "Belle Center Dairy Corner"), or both start with the same word of 3+
    letters that is not a generic one ("2g's Barbeque" / "2Gs", "Bobbers Drive Thru & Deli" / "Bobbers Pizzeria
    and Drive-Thru"; not "Pizza Hut" / "Pizza King")."""
    if name_starts(a, b) or name_starts(branch_base(a), branch_base(b)):
        return True
    x, y = sorted((norm(re.sub(r"^the\s+", "", a or "", flags=re.I)), norm(re.sub(r"^the\s+", "", b or "", flags=re.I))),
                  key=len)
    if len(x) >= 6 and x in y:
        return True

    def first(s):
        w = re.findall(r"[a-z0-9]+", re.sub(r"^the\s+", "", (s or "").lower().replace("'", "").replace("\u2019", "")))
        return w[0] if w else ""
    fa, fb = first(a), first(b)
    return len(fa) >= 3 and fa == fb and fa not in ADDR_NAME_GENERIC


NAME_STOP = {"the", "and", "llc", "inc", "co"}


def names_overlap(a, b):
    """True when two business names share a word of 3+ letters ("The Pub" / "The Bad Apple Pub")."""
    def words(s):
        return {w for w in re.findall(r"[a-z0-9]+", (s or "").lower().replace("'", "")) if len(w) >= 3} - NAME_STOP
    return bool(words(a) & words(b))


def merge(only=None):
    mp = os.path.join(OUT, "columbus_claude_master.csv")
    rows = list(csv.DictReader(open(mp, newline="")))
    fields = list(rows[0].keys())
    mx = validate.MXChecker(os.path.join(CACHE, "mx.jsonl"))
    by_dom, by_name, by_phone, by_street = {}, {}, {}, {}
    for r in rows:
        if r["website"]:
            by_dom.setdefault(dom(r["website"]), r)
        by_name.setdefault(norm(r["name"])[:14], []).append(r)
        if phone10(r["phone"]):
            by_phone.setdefault(phone10(r["phone"]), r)
        if street_key(r["address"]):
            by_street.setdefault((street_key(r["address"]), r["city"].lower()), []).append(r)
    stats = {"matched": 0, "filled_email": 0, "filled_website": 0, "added": 0, "added_with_email": 0}
    seen_new = set()
    for src in sorted(os.listdir(LISTS)):
        if only is not None and src[:-5] not in only:
            continue
        label = SOURCES.get(src[:-5], (None, src[:-5]))[1]
        for e in json.load(open(os.path.join(LISTS, src))):
            em = e.get("email", "")
            if em and (not emails.extract_emails(em) or emails.NO_OUTREACH.search(em) or mx.check(em) != "valid"):
                em = ""
            m = by_dom.get(dom(e["website"])) if e.get("website") else None
            if m and not same_place(e, m):
                m = None  # a chain's shared domain on another town's branch: match by name or phone instead
            if not m:
                for r in sorted(by_name.get(norm(e["name"])[:14], []), key=lambda r: not same_line(e, r)):
                    if prefix_only_conflict(e, r):
                        continue
                    try:
                        near = e.get("lat") and r["lat"] and abs(float(r["lat"]) - float(e["lat"])) < 0.01 \
                            and abs(float(r["lon"]) - float(e["lon"])) < 0.01
                    except ValueError:
                        near = False
                    same_street = street_key(e.get("address")) and street_key(e.get("address")) == street_key(r["address"])
                    if near or same_street or (e.get("city", "").lower() in r["city"].lower() and e.get("city")
                                               and not far_in_bucket(e, r)):
                        m = r
                        break
            if not m:  # same street address in the same town, one name the start of the other
                m = next((r for r in by_street.get((street_key(e.get("address")), (e.get("city") or "").lower()), [])
                          if same_address_names(e["name"], r["name"])), None)  # "Casa Jalisco" / "Casa Jalisco Plain City"
            by_ph = False
            if not m:
                m = by_phone.get(phone10(e.get("phone")))  # same phone number: the same venue (or chain line)
                by_ph = bool(m)
            if m and by_ph and not names_overlap(e["name"], m["name"]):
                stats["matched"] += 1  # one phone line shared by two named businesses (a food hall's stalls):
                continue  # the listing is not added again, and nothing of it is put on the other business
            if m:
                stats["matched"] += 1
                if em and not m["email"]:
                    m["email"], m["source"] = em, f"{label}: {e['source']}"
                    stats["filled_email"] += 1
                elif em and em != m["email"] and em not in m.get("other_emails", ""):
                    m["other_emails"] = "; ".join(x for x in [m.get("other_emails", ""), em] if x)
                shared = src[:-5] in FILL_ONLY and e.get("website") and by_dom.get(dom(e["website"])) not in (None, m)
                if e.get("website") and not m["website"] and not shared:  # fill-only lists: a site already on
                    m["website"] = e["website"]  # another row (another branch, or a duplicate row) is not copied
                    m["form_status"] = ""
                    m["source"] = m["source"] + f" + website from {label}"
                    stats["filled_website"] += 1
                m["phone"] = m["phone"] or e.get("phone", "")
                for k in ("instagram", "facebook"):  # handles the listing shows the venue published
                    if e.get(k) and not m.get(k):
                        m[k] = e[k]
                        stats["filled_" + k] = stats.get("filled_" + k, 0) + 1
                continue
            if src[:-5] in FILL_ONLY:
                stats["unmatched"] = stats.get("unmatched", 0) + 1
                continue
            k = norm(e["name"]) + norm(e.get("address", ""))[:10]
            if k in seen_new or not (em or e.get("website") or e.get("instagram") or e.get("facebook")):
                continue
            seen_new.add(k)
            new = {f: "" for f in fields}
            new.update({"name": e["name"], "email": em, "website": e.get("website", ""), "phone": e.get("phone", ""),
                        "address": e.get("address", ""), "city": e.get("city", "") or "Columbus",
                        "category": e.get("category") or "Restaurant", "source": f"{label}: {e['source']}",
                        "verified_date": time.strftime("%Y-%m-%d"),
                        "instagram": e.get("instagram", ""), "facebook": e.get("facebook", ""),
                        "lat": e.get("lat") or "", "lon": e.get("lon") or ""})
            rows.append(new)
            if e.get("website"):
                by_dom.setdefault(dom(e["website"]), new)
            stats["added"] += 1
            stats["added_with_email"] += bool(em)
    with open(mp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    print(json.dumps(stats))


def enrich(workers=24, select=None):
    """Website crawl + contact-form check (the sweep's own code) for master rows from these lists that have a
    website but no email or form yet. `select(row)` picks other rows instead (columbus_geo's new venues)."""
    sys.path.insert(0, os.path.dirname(__file__))
    import columbus_sweep as cs
    mp = os.path.join(OUT, "columbus_claude_master.csv")
    rows = list(csv.DictReader(open(mp, newline="")))
    fields = list(rows[0].keys())
    labels = tuple(v[1] for v in SOURCES.values())
    todo = [r for r in rows if r["website"] and not r["email"] and not r.get("form_status")
            and (select(r) if select else (r["source"].startswith(labels) or " + website from " in r["source"]))]
    print(f"enrich: {len(todo)} rows to crawl", flush=True)
    if not todo:
        return
    vs = [{"name": r["name"], "website": r["website"], "email": "", "instagram": r.get("instagram", ""),
           "phone": r["phone"], "address": r["address"], "source": r["source"], "tags": {}, "category": r["category"],
           "lat": float(r["lat"]) if r["lat"] else None, "lon": float(r["lon"]) if r["lon"] else None,
           "city": "_lists", "postcode": "", "locality": ""} for r in todo]
    sites = cs.SiteCache(os.path.join(CACHE, "sites.jsonl"))
    mx = validate.MXChecker(os.path.join(CACHE, "mx.jsonl"))
    got = cs.town_rows("_lists", vs, [], sites, mx, workers)
    by = {(norm(g["name"]), dom(g["website"])): g for g in got if g["website"]}
    n_e = n_f = 0
    for r in todo:
        g = by.get((norm(r["name"]), dom(r["website"])))
        if not g:
            continue
        if g["email"]:
            r["email"], r["other_emails"] = g["email"], g["other_emails"]
            r["source"] += " + venue website"
            n_e += 1
        if g["contact_form_url"]:
            r["contact_form_url"], r["form_status"] = g["contact_form_url"], "working"
            n_f += 1
        elif g["form_status"]:
            r["form_status"] = g["form_status"]
        r["instagram"] = r["instagram"] or g["instagram"]
        if not r["website"] or not g["website"]:
            r["website"] = g["website"]
    with open(mp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    print(json.dumps({"crawled": len(todo), "emails_found": n_e, "forms_found": n_f}))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", nargs="*")
    ap.add_argument("--merge", action="store_true")
    ap.add_argument("--enrich", action="store_true")
    ap.add_argument("--only", nargs="*", help="cached sources to merge")
    a = ap.parse_args()
    os.makedirs(LISTS, exist_ok=True)
    for s in a.source or []:
        got = SOURCES[s][0]()
        json.dump(got, open(os.path.join(LISTS, s + ".json"), "w"))
        print(f"{s}: {len(got)} entries, {sum(1 for e in got if e.get('email'))} with email", flush=True)
    if a.merge or a.enrich:
        sys.path.insert(0, os.path.dirname(__file__))
        import columbus_deliver
        lock = columbus_deliver.master_lock()  # noqa: F841
    if a.merge:
        if not a.only:
            sys.exit("--merge needs --only <source ...> (merging every cached list would re-add rows removed by review)")
        merge(a.only)
    if a.enrich:
        enrich()
    if a.merge or a.enrich:  # rewrite the exclusive-lane deliverables from the updated master
        mp = os.path.join(OUT, "columbus_claude_master.csv")
        rows = list(csv.DictReader(open(mp, newline="")))
        print(json.dumps({"lanes": columbus_deliver.write(rows), "overlap": columbus_deliver.overlap()}))


if __name__ == "__main__":
    main()
