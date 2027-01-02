"""Auto-GTM route 11: state, provincial and national "grown in / made in" food program member directories.

Public member lists that give each member's own website (robots.txt checked; no forms, no logins, no private
APIs):
  kansas     From the Land of Kansas member list (one page)
  alabama    Sweet Grown Alabama (member JSON embedded in the public finder page)
  colorado   Colorado Proud product finder (profile pages carry the website)
  quebec     Aliments du Quebec enterprises (sitemap -> profile pages)            -> CA
  maine      Real Maine members (sitemap -> profile pages, crawl-delay 10)
  minnesota  Minnesota Grown members (member URLs in the map data -> profile pages)
  vermont    Vermont Fresh Network member list
  wa_au      Buy West Eat Best (Western Australia) members                        -> AU
  gfi        Good Food Ireland makers                                             -> IE

The listed site is crawled live; a row ships only when the homepage reads as food or drink and is not a
restaurant, shop or service, and the email is on that domain (MX-checked, deduped against both lanes).
Research only: nothing is sent or submitted.
"""
import argparse
import concurrent.futures as cf
import datetime
import gzip
import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import gtm_hooks as gh  # noqa: E402
import gtm_wdc  # noqa: E402
import uk_brands as ub  # noqa: E402
import uk_ipo  # noqa: E402
from gtm_ttb import completed  # noqa: E402
from londonfood import emails, http, validate  # noqa: E402

DIR = os.path.join(gh.CACHE, "programs")
UA = {"User-Agent": "foodcontacts-research/1.0"}
SOCIAL = re.compile(r"facebook|instagram|twitter|x\.com|linkedin|tiktok|youtube|linktr|pinterest|google\.|"
                    r"yelp|tripadvisor|wa\.me|mailto:|tel:", re.I)


def fetch(url, delay=1.0):
    # 2026-12-30: every listing fetch is checked against robots.txt for *, ClaudeBot, anthropic-ai and our agent.
    if not http.allowed(url):
        raise http.RobotsDisallowed(f"robots.txt disallows {url}")
    time.sleep(delay)
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        body = r.read()
        if r.headers.get("Content-Encoding", "").lower() == "gzip":  # some servers gzip even when not asked
            body = gzip.decompress(body)
        return body.decode("utf-8", "replace")


def text(s):
    return html.unescape(re.sub(r"<[^>]+>", " ", s or "")).strip()


ASSET = re.compile(r"gmpg\.org|typekit|fonts\.|googleapis|gstatic|w3\.org|schema\.org|wordpress\.org|wp\.com|"
                   r"chimpstatic|mailchimp|cookie|cdn|jquery|cloudflare|gravatar|apple\.com|play\.google|"
                   r"mapbox|openstreetmap|maps\.|bit\.ly|eventbrite|squarespace\.com|wix\.com|shopify\.com|parastorage|forms\.gle|wixstatic", re.I)


def ext_links(page, own):
    """External <a> links on a profile page, minus social, asset and platform hosts."""
    return [h for h in re.findall(r'<a\b[^>]*\bhref="(https?://[^"]+)"', page)
            if own not in h and not SOCIAL.search(h) and not ASSET.search(h)]


def kansas():
    url = "https://www.fromthelandofkansas.com/member/list"
    page = fetch(url)
    out = []
    for block in re.split(r'<h2 class="h4', page)[1:]:
        n = re.search(r'<a [^>]*href="/member/[^"]+">(.*?)</a>', block, re.S)
        w = re.search(r'icon-communication-101.*?<a[^>]*target="_blank"[^>]*href="([^"]+)"', block, re.S) or \
            re.search(r'<a[^>]*href="([^"]+)"[^>]*target="_blank"', block)
        block = block.split("<h2", 1)[0]
        town = re.search(r">\s*([^<>]*, KS)\s*<", block)
        if n and w and not SOCIAL.search(w.group(1)):
            out.append({"name": text(n.group(1)), "website": w.group(1),
                        "city": town.group(1).strip() if town else "Kansas",
                        "src": url})
    return out


def alabama():
    url = "https://www.sweetgrownalabama.org/find-sweet-grown"
    page = fetch(url)
    i = page.find("[", page.find("var members"))
    members, _ = json.JSONDecoder().raw_decode(page[i:])
    out = []
    for m in members:
        site = (m.get("website") or "").strip()
        if site:
            site = site if site.startswith("http") else "https://" + site
            out.append({"name": m["name"], "website": site, "city": f"{m.get('city') or ''}, AL".strip(", "),
                        "src": url})
    return out


def profiles(urls, own, city_fn=None, delay=1.0, pick=None):
    """Profile pages -> member website. Links that recur across many profiles (site chrome, sponsors) are
    dropped, so only the member's own link is left."""
    rows, freq = [], {}
    for u in urls:
        try:
            page = fetch(u, delay)
        except Exception:  # noqa: BLE001
            continue
        t = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S) or re.search(r"<title>(.*?)</title>", page, re.S)
        links = list(dict.fromkeys(pick(page) if pick else ext_links(page, own)))
        for h in {ub.domain(x) for x in links}:
            freq[h] = freq.get(h, 0) + 1
        tt = re.search(r"<title>(.*?)</title>", page, re.S)
        if t and text(t.group(1)):
            rows.append((u, text(t.group(1)).split(" | ")[0].split(" - ")[0], links,
                         city_fn(page) if city_fn else "", text(tt.group(1)).split(" | ")[0].split(" - ")[0]
                         if tt else ""))
    limit = max(3, len(rows) // 20)
    names = {}
    for r in rows:
        names[r[1]] = names.get(r[1], 0) + 1
    out = []
    for u, name, links, city, title in rows:
        if names[name] > 3 and title:  # a heading shared by many profiles is page chrome, not the member
            name = title
        own_links = [h for h in links if freq.get(ub.domain(h), 0) <= limit]
        name = re.sub(r"\s*Verified listing\s*$", "", re.sub(r"\s+", " ", name)).strip()
        if own_links:
            out.append({"name": name, "website": own_links[0], "city": city, "src": u})
    return out


def sitemap(url, pattern):
    return re.findall(r"<loc>(" + pattern + r")</loc>", fetch(url))


def colorado():
    ids = []
    for p in range(1, 8):
        try:
            page = fetch(f"https://coloradoproud.com/product-finder/?paged={p}")
        except Exception:  # noqa: BLE001
            break
        new = [i for i in dict.fromkeys(re.findall(r"/business/\?bid=(business_profile_\d+)", page)) if i not in ids]
        if not new:
            break
        ids += new
    return profiles([f"https://coloradoproud.com/business/?bid={i}" for i in ids], "coloradoproud.com",
                    lambda p: "Colorado")


def quebec():
    urls = []
    for p in (1, 2, 3):
        try:
            urls += sitemap(f"https://alimentsduquebec.com/en/sitemaps-1-section-enterprises-2-sitemap-p{p}.xml",
                            r"https://alimentsduquebec\.com/en/enterprises/[^<]+")
        except Exception:  # noqa: BLE001
            pass
    pick = lambda pg: [h for h in re.findall(r'<a class="link"\s+target="_blank"\s+href="([^"]+)"', pg)  # noqa: E731
                       if not SOCIAL.search(h)]
    return profiles(urls, "alimentsduquebec.com", lambda p: "Quebec", pick=pick)


def maine():
    urls = []
    for s in ("organization-sitemap.xml", "organization-sitemap2.xml"):
        try:
            urls += sitemap(f"https://realmaine.com/{s}", r"https://realmaine\.com/member/[^<]+")
        except Exception:  # noqa: BLE001
            pass
    pick = lambda pg: [h for h in re.findall(r'fa-globe.*?<a[^>]*href="(https?://[^"]+)"', pg, re.S)  # noqa: E731
                       if "realmaine" not in h and not SOCIAL.search(h)]
    return profiles(urls, "realmaine.com", lambda p: "Maine", delay=10, pick=pick)


def minnesota():
    page = fetch("https://minnesotagrown.com/member/")
    urls = list(dict.fromkeys(u.replace("\\/", "/") for u in
                              re.findall(r'"url"\s*:\s*"(https?:\\?/\\?/minnesotagrown\.com\\?/member\\?/[^"]+)"', page)))
    pick = lambda pg: [h for h in re.findall(r'<a[^>]*href="(https?://[^"]+)"[^>]*>\s*Visit Website', pg, re.S)]  # noqa: E731
    return profiles(urls, "minnesotagrown.com", lambda p: "Minnesota", pick=pick)


def vermont():
    urls = []
    for start in range(0, 400, 10):
        try:
            page = fetch(f"https://www.vermontfresh.net/search-members/member-list?start={start}")
        except Exception:  # noqa: BLE001
            break
        new = [u for u in dict.fromkeys(re.findall(r'href="(/search-members/member-list/member/[^"]+)"', page))
               if u not in urls]
        if not new:
            break
        urls += new
    pick = lambda pg: re.findall(r"<strong>Website:</strong>\s*(https?://[^\s<]+)", pg)  # noqa: E731
    return profiles(["https://www.vermontfresh.net" + u for u in urls], "vermontfresh.net",
                    lambda p: "Vermont", pick=pick)


def wa_au():
    urls = []
    for p in range(1, 40):
        try:
            page = fetch(f"https://www.buywesteatbest.org.au/members/page/{p}/")
        except Exception:  # noqa: BLE001
            break
        new = [u for u in dict.fromkeys(re.findall(r'href="(https://www\.buywesteatbest\.org\.au/members/[a-z0-9-]+/)"',
                                                   page)) if u not in urls and "/page/" not in u]
        if not new:
            break
        urls += new
    return profiles(urls, "buywesteatbest.org.au", lambda p: "Western Australia")


def gfi():
    page = fetch("https://goodfoodireland.ie/the-makers/")
    urls = [u for u in dict.fromkeys(re.findall(r'href="(https://goodfoodireland\.ie/[a-z0-9-]+/)"', page))
            if not re.search(r"/(the-makers|about|contact|category|tag|blog|shop|cart|account)", u)]
    return profiles(urls, "goodfoodireland.ie", lambda p: "Ireland")


def paged(fmt, pattern, maxp, delay=1.0):
    urls = []
    for n in range(1, maxp + 1):
        try:
            page = fetch(fmt.format(n), delay)
        except Exception:  # noqa: BLE001
            break
        new = [u for u in dict.fromkeys(re.findall(pattern, page)) if u not in urls]
        if not new:
            break
        urls += new
    return urls


def href_after(marker):
    """Picker: first external href after a marker string on the profile page."""
    def pick(pg):
        i = pg.find(marker)
        return [h for h in re.findall(r'href=["\']?(https?://[^"\'\s>]+)', pg[i:i + 3000])
                if not SOCIAL.search(h)][:1] if i >= 0 else []
    return pick


def nc():
    urls = paged("https://gottobenc.com/product/page/{}/?filter=yes&member-category=product",
                 r'href="?(https://gottobenc\.com/member-list/[a-z0-9-]+/)', 120)
    urls += [u for u in paged("https://gottobenc.com/find-local/growers-producers/page/{}/?filter=yes&member-category="
                              "growers-producers", r'href="?(https://gottobenc\.com/member-list/[a-z0-9-]+/)', 80)
             if u not in urls]
    return profiles(urls, "gottobenc.com", lambda p: "NC", pick=href_after("<strong>Website</strong>"))


def oklahoma():
    urls = sitemap("https://www.madeinoklahoma.net/sitemap.xml", r"https://www\.madeinoklahoma\.net/producer/[^<]+")

    def pick(pg):
        return [h for h, cls in re.findall(r'<a href="(https?://[^"]+)" class="([^"]*c-product-buttons__link[^"]*)">'
                                           r'Learn More', pg) if "w-condition-invisible" not in cls
                and not SOCIAL.search(h)]
    return profiles(urls, "madeinoklahoma.net", lambda p: "OK", pick=pick)


def idaho():
    urls = sitemap("https://idahopreferred.com/organization-sitemap.xml", r"https://idahopreferred\.com/members/[^<]+")
    return profiles(urls, "idahopreferred.com", lambda p: "ID", pick=href_after('class="links"'))


def dakota():
    page = fetch("https://www.prideofdakota.nd.gov/foodandbeverage/")
    urls = ["https://www.prideofdakota.nd.gov/" + u for u in
            dict.fromkeys(re.findall(r'(companies/profile/[^"\' >]+)', page))]
    return profiles(urls, "prideofdakota.nd.gov", lambda p: "ND", pick=href_after("pnlWebsite"))


def mississippi():
    urls = sitemap("https://genuinems.com/directory-sitemap.xml", r"https://genuinems\.com/directory/[^<]+")
    return profiles(urls, "genuinems.com", lambda p: "MS", pick=href_after('class="prov-web"'))


def au_distillers():
    page = fetch("https://www.australiandistillers.org.au/distillery-members")
    urls = ["https://www.australiandistillers.org.au" + u for u in
            dict.fromkeys(re.findall(r'href="(/membership-directory/corporate/[^"]+)"', page))]
    return profiles(urls, "australiandistillers.org.au", lambda p: "Australia",
                    pick=href_after("Company Website Address"))


def utah():
    urls = paged("https://utahsown.org/member-directory/?_page={}&num=20&sort=",
                 r'href="(https://utahsown\.org/member-directory/listing/[^"]+/)"', 15, delay=10)
    return profiles(urls, "utahsown.org", lambda p: "UT", delay=10, pick=href_after("field_website"))


def nevada():
    urls = paged("https://madeinnevada.org/places/category/food-bev/page/{}/",
                 r'href="(https://madeinnevada\.org/places/[a-z0-9-]+/[a-z0-9-]*/?)"', 20)
    urls = [u for u in urls if "/category/" not in u]
    return profiles(urls, "madeinnevada.org", lambda p: "NV", pick=href_after("geodir-field-website"))


def novascotia():
    page = fetch("https://tasteofnovascotia.com/members/")
    urls = list(dict.fromkeys(re.findall(r'href="(https://tasteofnovascotia\.com/members/[a-z0-9-]+/)"', page)))
    return profiles(urls, "tasteofnovascotia.com", lambda p: "Nova Scotia",
                    pick=href_after("taste_single_member__website"))


def montana():
    url = "https://commerce.mt.gov/Business/Programs-and-Services/Made-in-Montana/Tradeshow/Exhibitors"
    page = fetch(url)
    out = []
    for card in page.split('class="wfcard"')[1:]:
        t = re.search(r'class="wfcard-title">(.*?)<', card, re.S)
        w = re.search(r'href="(https?://[^"]+)"[^>]*aria-label="Visit Exhibitor Website"', card) or \
            re.search(r'aria-label="Visit Exhibitor Website"[^>]*href="(https?://[^"]+)"', card) or \
            re.search(r'class="wfcard-title-link" href="(https?://[^"]+)"', card)
        if t and w:
            out.append({"name": text(t.group(1)), "website": w.group(1), "city": "MT", "src": url})
    return out


def hawaii():
    url = "https://dab.hawaii.gov/add/seals-of-quality/companies/"
    page = fetch(url, 10)
    out = []
    for h, name in re.findall(r'<li[^>]*>\s*<a[^>]*href="(https?://[^"]+)"[^>]*>(.*?)</a>', page, re.S):
        if "hawaii.gov" not in h and not SOCIAL.search(h):
            out.append({"name": text(name), "website": h, "city": "HI", "src": url})
    return out


FREEMAIL = re.compile(r"^(gmail|yahoo|aol|hotmail|outlook|icloud|msn|live|comcast|frontier|suddenlink|att|"
                      r"verizon|facebook|instagram|airbnb|wv|wvda|google|me|mac|ymail|charter|sbcglobal)\.", re.I)


def wv():
    import subprocess
    out = {}
    for url in ("https://agriculture.wv.gov/wp-content/uploads/WV-Grown-Directory.pdf",
                "https://agriculture.wv.gov/wp-content/uploads/WVG-Directory-2025-EP.pdf"):
        pdf = os.path.join(DIR, os.path.basename(url))
        try:
            with open(pdf, "wb") as fh:
                fh.write(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120).read())
            txt = subprocess.run(["pdftotext", "-layout", pdf, "-"], capture_output=True, text=True).stdout
        except Exception:  # noqa: BLE001
            continue
        for d in re.findall(r"(?:https?://)?(?:www\.)?([a-z0-9-]+\.(?:com|net|org|farm|us|co|biz))\b", txt, re.I):
            d = d.lower()
            if not FREEMAIL.search(d):
                out.setdefault(d, {"name": d.split(".")[0].replace("-", " ").title(), "website": f"https://{d}/",
                                   "city": "WV", "src": url})
    return list(out.values())


def oregon_wine():
    out = []
    for n in range(1, 70):
        try:
            page = fetch("https://www.oregonwine.org/wineries/" + (f"page/{n}/" if n > 1 else ""))
        except Exception:  # noqa: BLE001
            break
        cards = re.split(r'<h2 class="h2 text-moss', page)[1:]
        if not cards:
            break
        for c in cards:
            nm = re.search(r'<a href="https://www\.oregonwine\.org/wineries/[^"]+/"[^>]*>(.*?)</a>', c, re.S)
            w = re.search(r'fa-link.*?<a href="(https?://[^"]+)"', c, re.S)
            if nm and w and "oregonwine.org" not in w.group(1):
                out.append({"name": text(nm.group(1)), "website": w.group(1), "city": "OR",
                            "src": "https://www.oregonwine.org/wineries/"})
    return list({e["website"]: e for e in out}.values())


def vt_maple():
    xml = fetch("https://www.vermontmaple.org/sitemap.xml")
    urls = ["https://www.vermontmaple.org/visit/find-a-sugarhouse/" + u for u in
            dict.fromkeys(re.findall(r"/visit/find-a-sugarhouse/([a-z0-9-]+)<", xml))]
    pick = lambda pg: [h.strip() for h in re.findall(r'<a href="\s*(https?://[^"]+)"\s+class="button secondary"', pg)  # noqa: E731
                       if not SOCIAL.search(h)]
    return profiles(urls, "vermontmaple.org", lambda p: "VT", pick=pick)


def mi_beer():
    page = fetch("https://www.mibeer.com/Breweries")
    blob = html.unescape(page[page.find("LocationsArray"):][:2_000_000])
    out = []
    for chunk in re.split(r"['\"]Name['\"]\s*:", blob)[1:]:
        n = re.match(r"\s*['\"]([^'\"]+)['\"]", chunk)
        w = re.search(r"['\"]WebsiteLink['\"]\s*:\s*['\"]([^'\"]*)['\"]", chunk)
        c = re.search(r"['\"]City['\"]\s*:\s*['\"]([^'\"]*)['\"]", chunk)
        if n and w and w.group(1).strip() and not SOCIAL.search(w.group(1)) and "facebook" not in w.group(1):
            site = re.sub(r"^https?:", "", w.group(1).strip()).lstrip("/")
            d = re.match(r"(?i)([a-z0-9.-]+?\.(?:com|net|org|beer|co|us|biz|info|io|pub|life|ale|xyz|mi\.us))", site)
            if not d:
                continue
            out.append({"name": n.group(1), "website": "https://" + d.group(1),
                        "city": f"{c.group(1) if c else ''}, MI".strip(", "), "src": "https://www.mibeer.com/Breweries"})
    return out


def domains_on(url, own, city):
    page = fetch(url)
    out = {}
    for h in re.findall(r'href="(https?://[^"]+)"', page):
        if own in h or SOCIAL.search(h) or ASSET.search(h):
            continue
        d = ub.domain(h)
        out.setdefault(d, {"name": d.split(".")[0].replace("-", " ").title(), "website": h, "city": city, "src": url})
    return list(out.values())


def vt_cheese():
    url = "https://www.vtcheese.com/members/"
    page = fetch(url)
    out = []
    for h, name in re.findall(r'<a title="[^"]*" href="(https?://[^"]+)"[^>]*>(.*?)</a>', page, re.S):
        if not SOCIAL.search(h) and "vtcheese" not in h:
            out.append({"name": text(name), "website": h, "city": "VT", "src": url})
    return out


def me_cheese():
    page = fetch("https://www.mainecheeseguild.org/cheesemakers")
    urls = ["https://www.mainecheeseguild.org" + u for u in dict.fromkeys(re.findall(r'href="(/farms/[a-z0-9-]+)"', page))]
    return profiles(urls, "mainecheeseguild.org", lambda p: "ME")



def href_before(marker):
    """Picker: the last external href just before a marker string on the profile page."""
    def pick(pg):
        i = pg.find(marker)
        hs = re.findall(r'href=["\']?(https?://[^"\'\s>]+)', pg[max(0, i - 600):i]) if i >= 0 else []
        return [h for h in hs if not SOCIAL.search(h)][-1:]
    return pick


def pairs(url, rx, city, name_first=True, delay=1.0):
    """Single listing page: each regex match gives a member name and website (re.S)."""
    out = []
    for a, b in re.findall(rx, fetch(url, delay), re.S):
        name, site = (a, b) if name_first else (b, a)
        site = site.strip()
        nm = text(name)
        if site.startswith("http") and re.search(r"https?:|www\.|\.(com|ca|net|org|co)\b|logo|KDA", nm, re.I):
            nm = ub.domain(site).split(".")[0].replace("-", " ").title()  # URL or logo text, not a name
        if site.startswith("http") and not SOCIAL.search(site) and nm:
            out.append({"name": nm, "website": site, "city": city, "src": url})
    return list({e["website"]: e for e in out}.values())


def listed(url, rx, base=""):
    return [base + u for u in dict.fromkeys(re.findall(rx, fetch(url)))]


CHAMBER = r'<span itemprop="name"><a href="/[^"]+">(.*?)</a>.*?ListingResults_Level3_VISITSITE[^>]*>[^<]*<a href="([^"]+)"'

MORE = {
    "nh_brewers": (lambda: pairs("https://nhbrewers.org/breweries/",
                                 r'<div class="brewery-title">(.*?)</div>.*?<div class="brewery-contacts">\s*<a href="([^"]+)"',
                                 "NH", delay=10), "US", "New Hampshire Brewers Association breweries"),
    "il_brewers": (lambda: pairs("https://web.illinoisbeer.org/members/Brewer-Members", CHAMBER, "IL", delay=10),
                   "US", "Illinois Craft Brewers Guild brewer members"),
    "sd_brewers": (lambda: pairs("https://web.sdbeer.com/atb/Brewery-Member", CHAMBER, "San Diego, CA", delay=10),
                   "US", "San Diego Brewers Guild brewery members"),
    "in_brewers": (lambda: profiles(listed("https://drinkin.beer/members/breweries/",
                                           r'href="(https://drinkin\.beer/members/breweries/entry/\d+/)"'),
                                    "drinkin.beer", lambda p: "IN", delay=10, pick=href_after('gv-field-9-6')),
                   "US", "Brewers of Indiana Guild breweries"),
    "bc_brewers": (lambda: profiles(listed("https://bccraftbeer.ca/breweries/",
                                           r'href="(https://bcaletrail\.ca/breweries/[a-z0-9-]+/)"'),
                                    "bcaletrail.ca", lambda p: "BC", pick=href_after('t-stakeholder')),
                   "CA", "BC Craft Brewers Guild breweries"),
    "tn_distillers": (lambda: pairs("https://www.tnwhiskeytrail.com/distilleries/",
                                    r'<h3 class="wpgb-block-3"><a[^>]*>(.*?)</a></h3>.*?<a class="wpgb-block-11" href="([^"]+)"',
                                    "TN"), "US", "Tennessee Distillers Guild whiskey trail distilleries"),
    "nw_cider": (lambda: pairs("https://www.nwcider.com/map/",
                               r'class="firstHeading[^"]*"[^>]*>([^<]*)</h2>(?:(?!firstHeading).)*?class="fa fa-globe" title="website" href="([^"]+)"',
                               "Pacific Northwest"), "US", "Northwest Cider Association members"),
    "wineamerica": (lambda: pairs("https://wineamerica.org/membership/current-members",
                                  r'<td>([^<]+)</td>\s*<td>Winery</td>\s*<td><a[^>]*href="([^"]+)"', "", delay=20),
                    "US", "WineAmerica winery members"),
    "sb_vintners": (lambda: profiles(listed("https://sbcountywines.com/wineries/",
                                            r'href="(https://sbcountywines\.com/portfolio_page/[a-z0-9-]+/)"'),
                                     "sbcountywines.com", lambda p: "Santa Barbara County, CA",
                                     pick=href_after('>Website</h6>')),
                    "US", "Santa Barbara Vintners wineries"),
    "ontario_wine": (lambda: pairs("https://winecountryontario.ca/winery-listings/",
                                   r'<p><a href="(https?://[^"]+)" target="_blank" rel="noopener">([^<]+)</a></p>', "ON",
                                   name_first=False), "CA", "Wine Country Ontario winery listings"),
    "wine_bc": (lambda: profiles(sitemap("https://winebc.com/winery-sitemap.xml", r"https://winebc\.com/[^<]+"),
                                 "winebc.com", lambda p: "BC", pick=href_after('class="external_link')),
                "CA", "Wines of British Columbia wineries"),
    "ar_grown": (lambda: profiles(sitemap("https://arkansasgrown.org/job_listing-sitemap.xml",
                                          r"https://arkansasgrown\.org/listing/[^<]+"),
                                  "arkansasgrown.org", lambda p: "AR", pick=href_before('<i class="fa fa-link')),
                 "US", "Arkansas Grown / Arkansas Made listings"),
    "mudgee_wine": (lambda: pairs("https://www.mudgeewine.com.au/wineries",
                                  r'<h5 class="eltdf-tab-title">(.*?)</h5>.*?icon-basic-world.*?<a href="([^"]+)"',
                                  "Mudgee, NSW"), "AU", "Mudgee Wine Grape Growers wineries"),
    "canberra_wine": (lambda: profiles(listed("https://www.canberrawines.com.au/explore/",
                                              r'href="(https://www\.canberrawines\.com\.au/explore/[a-z0-9-]+/)"'),
                                       "canberrawines.com.au", lambda p: "Canberra District",
                                       pick=href_before('>Visit website')), "AU", "Canberra District Wine Industry members"),
}


US_STATES = set("AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH "
                "OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC".split())


def us_states(rows):
    """Keep members tagged with a US state code, e.g. 'Brand (CT)', and drop the tag from the name."""
    out = []
    for e in rows:
        m = re.search(r"\(([A-Z]{2})\)\s*$", e["name"])
        if m and m.group(1) in US_STATES:
            out.append(dict(e, name=e["name"][:m.start()].strip(), city=m.group(1)))
    return out


def tempered(start, stop):
    """Regex piece: anything after `start` that does not run into the next `stop`."""
    return start + r"(?:(?!" + stop + r").)*?"


SABAI = (r'sabai-directory-title(?:(?!sabai-directory-title).)*?<a[^>]*title="([^"]+)"'
         r'(?:(?!sabai-directory-title).)*?sabai-directory-contact-website(?:(?!sabai-directory-title).)*?<a href="([^"]+)"')
KY = r'<div class="img-wrapper[^"]*">\s*<a href="(https?://[^"]+)"[^>]*>\s*<img[^>]*alt="([^"]*)"'

MORE2 = {
    "ky_distillers": (lambda: pairs("https://kybourbon.com/industry/members/craft-members/", KY, "KY", name_first=False) +
                      pairs("https://kybourbon.com/industry/members/heritage-members/", KY, "KY", name_first=False),
                      "US", "Kentucky Distillers' Association members"),
    "nh_maple": (lambda: pairs("https://nhmapleproducers.com/member-directory/", SABAI, "NH"), "US",
                 "New Hampshire Maple Producers Association members"),
    "kombucha": (lambda: us_states(pairs("https://kombuchabrewers.org/about-us/membership/",
                                         r'<div class="member_info"\s*>\s*<a href="(https?://[^"]+)"[^>]*>.*?<p>([^<]+)</p>',
                                         "", name_first=False)), "US", "Kombucha Brewers International members"),
    "ie_cheese": (lambda: pairs("https://irishcheese.ie/our-members/",
                                r'<h[23][^>]*>([^<]+)</h[23]>(?:(?!<h[23]).)*?<a class="wp-block-button__link[^"]*" href="(https?://[^"]+)"',
                                "IE"), "IE", "Cais Irish Farmhouse Cheesemakers members"),
    "eurotoques": (lambda: pairs("https://www.euro-toques.ie/producers-search/",
                                 r'producers-name[^"]*">([^<]+)</h4>(?:(?!producers-name).)*?<a target="_blank" rel="nofollow" href="(https?://[^"]+)"',
                                 "IE"), "IE", "Euro-Toques Ireland producers"),
    "tipperary": (lambda: profiles(listed("https://tipperaryfoodproducers.ie/our-producers/",
                                          r'href="(https://tipperaryfoodproducers\.ie/producers/[a-z0-9-]+/)"'),
                                   "tipperaryfoodproducers.ie", lambda p: "Tipperary", pick=href_after("Web:</strong>")),
                  "IE", "Tipperary Food Producers"),
    "certified_sc": (lambda: profiles(sum((sitemap(f"https://certifiedsc.com/member-sitemap{n}.xml",
                                                   r"https://certifiedsc\.com/member/[^<]+") for n in ("", "2", "3")), []),
                                      "certifiedsc.com", lambda p: "SC", delay=3,
                                      pick=href_before("VISIT WEBSITE")), "US", "Certified South Carolina members"),
    "nj_wine": (lambda: pairs("https://www.newjerseywines.com/directory/", SABAI, "NJ"), "US",
                "Garden State Wine Growers Association wineries"),
    "id_wine": (lambda: sum((pairs(f"https://www.idahowines.org/visit/{r}/",
                                   r'<h3 class="winery-title[^>]*>(.*?)</h3>(?:(?!winery-title).)*?<a class="icon icon-website" href="(https?://[^"]+)"',
                                   "ID") for r in ("boise-garden-city", "coeur-dalene-sandpoint", "eagle", "lewiston-moscow",
                                                   "south-central", "western-treasure-valley")), []),
                "US", "Idaho Wine Commission wineries"),
    "tn_wine": (lambda: profiles(listed("https://www.tennesseewines.com/wineries/",
                                        r'href="(https://(?:www\.)?tennesseewines\.com/wineries/[a-z0-9-]+/)"'),
                                 "tennesseewines.com", lambda p: "TN", pick=href_before(">Visit Website")),
                "US", "Tennessee Farm Winegrowers wineries"),
    "sonoma": (lambda: pairs("https://www.sonomawine.com/sonoma-county-wineries/",
                             r'<tr[^>]*ninja_table_row[^>]*>\s*<td[^>]*>\s*<a href="(https?://[^"]+)"[^>]*>([^<]+)</a>',
                             "Sonoma County, CA", name_first=False), "US", "Sonoma County Vintners wineries"),
    "amador": (lambda: pairs("https://amadorwine.com/amador-county-wineries/",
                             r'<h3[^>]*>([^<]+)</h3>(?:(?!<h3).)*?<a href="(https?://(?!goo\.gl|maps\.|www\.google)[^"]+)"', "Amador County, CA"),
               "US", "Amador Vintners wineries"),
    "lake_wine": (lambda: pairs("https://lakecountywineries.org/wineries/",
                                r'fa-link"></i></strong>\s*<span>\s*<a href="(https?://[^"]+)">([^<]+)</a>', city="Lake County, CA", name_first=False), "US", "Lake County Winery Association wineries"),
    "li_wine": (lambda: profiles(listed("https://liwines.com/visit/", r'href="(https://liwines\.com/visit/[a-z0-9-]+/)"'),
                                 "liwines.com", lambda p: "Long Island, NY", pick=href_before(">Check Out Their Website")),
                "US", "Long Island Wine Council members"),
    "hb_wine": (lambda: pairs("https://www.hawkesbaywine.co.nz/our-wineries/",
                              r'<a class="elementor-element[^"]*"[^>]*href="(https?://[^"]+)"[^>]*>(?:(?!</a>).)*?elementor-heading-title[^>]*>([^<]+)<',
                              "Hawke's Bay", name_first=False), "NZ", "Hawke's Bay Winegrowers wineries"),
    "clare_wine": (lambda: pairs("https://www.clarevalleywine.com.au/our-association/our-members",
                                 r'<h3 class="event-card__title">\s*<a href="(https?://[^"]+)"[^>]*>([^<]+)<',
                                 "Clare Valley, SA", name_first=False), "AU", "Clare Valley Wine & Grape Association members"),
}


def ofn(host, city):
    """Open Food Network producers: enterprises JSON embedded in the page (websites stored without a scheme)."""
    page = fetch(f"https://{host}/producers")
    i = page.find('value("enterprises",')
    if i < 0:
        return []
    data, _ = json.JSONDecoder().raw_decode(page[page.find("[", i):])
    out = []
    for e in data:
        w = (e.get("website") or "").strip()
        if not w or not e.get("is_primary_producer") or SOCIAL.search(w) or "openfoodnetwork" in w:
            continue
        out.append({"name": text(e.get("name") or ""), "website": w if w.startswith("http") else "https://" + w,
                    "city": city, "src": f"https://{host}/producers"})
    return out


def good_food_awards():
    out = []
    for y in range(2011, 2027):
        try:
            out += pairs(f"https://goodfoodfdn.org/awards/winners/{y}/",
                         r'<a href="(https?://(?!None)[^"]+)"[^>]*class="business-name"[^>]*>\s*([^<]+?)\s*</a>', "",
                         name_first=False)
        except Exception:  # noqa: BLE001
            continue
    return list({ub.domain(e["website"]): e for e in out}.values())


MORE3 = {
    "gfa": (good_food_awards, "US", "Good Food Awards winners"),
    "eatwild": (lambda: profiles(sitemap("https://eatwild.com/sitemap.xml", r"https://(?:www\.)?eatwild\.com/farm-profile\.php\?id=\d+"),
                                 "eatwild.com", pick=href_before("Visit Farm Website")), "US", "Eatwild grass-fed farm directory"),
    "ofn_au": (lambda: ofn("openfoodnetwork.org.au", "AU"), "AU", "Open Food Network Australia producers"),
    "ofn_ca": (lambda: ofn("openfoodnetwork.ca", "CA"), "CA", "Open Food Network Canada producers"),
    "ofn_us": (lambda: ofn("openfoodnetwork.net", "US"), "US", "Open Food Network USA producers"),
    "ofn_ie": (lambda: ofn("openfoodnetwork.ie", "IE"), "IE", "Open Food Network Ireland producers"),
    "ofn_nz": (lambda: ofn("openfoodnetwork.org.nz", "NZ"), "NZ", "Open Food Network New Zealand producers"),
    "kawartha": (lambda: profiles(sitemap("https://kawarthachoice.com/directory-sitemap.xml",
                                          r"https://kawarthachoice\.com/directory/[^<]+"),
                                  "kawarthachoice.com", lambda p: "Kawarthas, ON", pick=href_before("Visit Our Website")),
                 "CA", "Kawartha Choice FarmFresh directory"),
    "santa_cruz": (lambda: pairs("https://winesofthesantacruzmountains.com/wineries/",
                                 r'<a class="main-link"[^>]*href="(https?://[^"]+)"[^>]*>\s*</a>(?:(?!grid-card).)*?<h2[^>]*>\s*([^<]+?)\s*</h2>',
                                 "Santa Cruz Mountains, CA", name_first=False), "US", "Santa Cruz Mountains Winegrowers wineries"),
    "irish_whiskey": (lambda: profiles(listed("https://irishwhiskeyway.ie/discover-irelands-whiskey-distilleries/",
                                              r'href="(https://irishwhiskeyway\.ie/distilleries/[a-z0-9-]+/)"'),
                                       "irishwhiskeyway.ie", lambda p: "IE", pick=href_before(">Visit Website")),
                      "IE", "Irish Whiskey Way distilleries"),
    "fleurieu": (lambda: pairs("https://fleurieufood.com.au/members/",
                               r'<h3 class="font-serif[^"]*"[^>]*>([^<]+)<(?:(?!<h3 ).)*?<a href="(https?://[^"]+)" target="_blank"',
                               "Fleurieu, SA"), "AU", "Fleurieu Food members"),
    "cheese_trail": (lambda: profiles(sitemap("https://www.cheesetrail.org/sitemap.xml",
                                              r"https://www\.cheesetrail\.org/business-profile/[^<]+"),
                                      "cheesetrail.org", lambda p: "CA", delay=10), "US", "California Cheese Trail businesses"),
}


def loose_sitemap(url, pattern):
    """Sitemaps whose <loc> values carry whitespace."""
    return [u for u in re.findall(r"<loc>\s*(\S+?)\s*</loc>", fetch(url)) if re.fullmatch(pattern, u)]


def sfa():
    urls = []
    for n in range(1, 500):
        try:
            pg = fetch(f"https://www.specialtyfood.com/membership/member-directory/?type=Manufacturer%2FProducer&page={n}")
        except Exception:  # noqa: BLE001
            break
        new = [u for u in dict.fromkeys(re.findall(r'href="(?:https://www\.specialtyfood\.com)?(/organization/\d+/[a-z0-9-]+/?)"', pg))
               if "https://www.specialtyfood.com" + u not in urls]
        if not new:
            break
        urls += ["https://www.specialtyfood.com" + u for u in new]
    return profiles(urls, "specialtyfood.com", pick=href_after("#icon-globe"))


def vegan_org():
    out = []
    for n in range(1, 65):
        try:
            out += pairs(f"https://vegan.org/certified-products?_paged={n}",
                         r'wp-block-post-title[^>]*>([^<]+)</h2>(?:(?!wp-block-post-title).)*?vp_company_website(?:(?!wp-block-post-title).)*?href="(https?://[^"]+)"',
                         "", delay=10)
        except Exception:  # noqa: BLE001
            continue
    by_dom = {}
    for e in out:
        d = ub.domain(e["website"])
        by_dom.setdefault(d, dict(e, name=d.split(".")[0].replace("-", " ").title()))
    return list(by_dom.values())


MORE4 = {
    "sfa": (sfa, "US", "Specialty Food Association producer members"),
    "ccof": (lambda: profiles(sum((sitemap(f"https://www.ccof.org/directory-member-sitemap{n}.xml",
                                           r"https://www\.ccof\.org/directory-member/[^<]+") for n in ("", "2", "3", "4", "5")), []),
                              "ccof.org", pick=href_after("<strong>Website:</strong>")), "US", "CCOF certified organic members"),
    "real_organic": (lambda: profiles(sitemap("https://realorganicproject.org/directory-sitemap.xml",
                                              r"https://realorganicproject\.org/directory/[^<]+"),
                                      "realorganicproject.org", pick=href_before(">Visit the Website")),
                     "US", "Real Organic Project certified farms"),
    "ou_kosher": (lambda: [dict(e, name=re.sub(r"^Search OU Kosher certified\s+|\s+Products$", "", e["name"])) for e in profiles(sitemap("https://oukosher.org/companies-sitemap.xml", r"https://oukosher\.org/companies/[^<]+"),
                                   "oukosher.org", pick=href_after("<span>Website:</span>"))], "US", "OU Kosher certified companies"),
    "agw": (lambda: profiles(loose_sitemap("https://agreenerworld.org/wp-sitemap-posts-gd_place-1.xml",
                                           r"https://agreenerworld\.org/.+"),
                             "agreenerworld.org", delay=5, pick=href_after("geodir-field-website")),
            "US", "A Greener World certified listings"),
    "vegan_org": (vegan_org, "US", "vegan.org Certified Vegan brands"),
    "realmilk": (lambda: profiles(sum((sitemap(f"https://www.realmilk.com/wpbdp_listing-sitemap{n}.xml",
                                               r"https://www\.realmilk\.com/farm-directory/[^<]+") for n in ("", "2", "3", "4", "5")), []),
                                  "realmilk.com", delay=10, pick=href_after("wpbdp-field-website")),
                 "US", "RealMilk.com farm directory"),
}

SOURCES = {
    "kansas": (kansas, "US", "From the Land of Kansas members"),
    "alabama": (alabama, "US", "Sweet Grown Alabama members"),
    "colorado": (colorado, "US", "Colorado Proud members"),
    "quebec": (quebec, "CA", "Aliments du Quebec enterprises"),
    "maine": (maine, "US", "Real Maine members"),
    "minnesota": (minnesota, "US", "Minnesota Grown members"),
    "vermont": (vermont, "US", "Vermont Fresh Network members"),
    "wa_au": (wa_au, "AU", "Buy West Eat Best members"),
    "gfi": (gfi, "IE", "Good Food Ireland makers"),
    "nc": (nc, "US", "Got to Be NC members"),
    "oklahoma": (oklahoma, "US", "Made in Oklahoma producers"),
    "idaho": (idaho, "US", "Idaho Preferred members"),
    "dakota": (dakota, "US", "Pride of Dakota food and beverage companies"),
    "mississippi": (mississippi, "US", "Genuine MS members"),
    "au_distillers": (au_distillers, "AU", "Australian Distillers Association members"),
    "utah": (utah, "US", "Utah's Own members"),
    "nevada": (nevada, "US", "Made in Nevada food and beverage members"),
    "novascotia": (novascotia, "CA", "Taste of Nova Scotia members"),
    "montana": (montana, "US", "Made in Montana trade show exhibitors"),
    "hawaii": (hawaii, "US", "Hawaii Seals of Quality companies"),
    "wv": (wv, "US", "West Virginia Grown directory"),
    "oregon_wine": (oregon_wine, "US", "Oregon Wine Board winery directory"),
    "vt_maple": (vt_maple, "US", "Vermont Maple Sugar Makers' Association sugarhouses"),
    "mi_beer": (mi_beer, "US", "Michigan Brewers Guild breweries"),
    "ma_beer": (lambda: domains_on("https://www.massbrewersguild.org/breweries/", "massbrewersguild", "MA"), "US",
                "Massachusetts Brewers Guild breweries"),
    "wi_beer": (lambda: domains_on("https://www.wisconsinbrewersguild.com/breweries", "wisconsinbrewersguild", "WI"),
                "US", "Wisconsin Brewers Guild breweries"),
    "vt_cheese": (vt_cheese, "US", "Vermont Cheese Council members"),
    "me_cheese": (me_cheese, "US", "Maine Cheese Guild cheesemakers"),
}
SOURCES.update(MORE)
SOURCES.update(MORE2)
SOURCES.update(MORE3)
SOURCES.update(MORE4)


def _try(fn):
    try:
        return fn()
    except Exception:  # noqa: BLE001
        return []


def paged_pairs(fmt, rx, pages, city, start=1, name_first=True, delay=3.0):
    """Paginated pairs(): stop at the first page that adds nothing new (or errors)."""
    out = {}
    for n in range(start, start + pages):
        got = _try(lambda: pairs(fmt.format(n=n), rx, city, name_first, delay))
        new = [e for e in got if e["website"] not in out]
        if not new:
            break
        out.update({e["website"]: e for e in new})
    return list(out.values())


MIC_CATS = ["baking-products", "beer", "beverages", "bottled-water", "bread", "breakfast-products", "canned-foods",
            "chocolate-drinks", "cider", "coffee", "condiments", "dairy", "energy-drinks", "food", "frozen-food",
            "gluten-free-products", "ingredients", "juice", "kitchen-products", "liquor", "meal-preparation-products",
            "meat-fish-poultry", "owned-bakeries", "sauce", "smoothies", "snacks", "soft-drinks", "spreads", "tea",
            "vegan-products", "vegetarian-products", "wine"]
MIC_RX = (r'<div class="item-title">\s*<a href="[^"]+">\s*<h3>\s*([^<]+?)\s*</h3>'
          r'(?:(?!class="item-title").)*?<div class="item-web">.*?<a href="(https?://[^"]+)"')


def gotmead():
    urls = []
    for c in "abcdefghijklmnopqrstuvwxyz":
        urls += _try(lambda: listed(f"https://gotmead.com/directory-meaderies/?l={c}",
                                    r'href="(https://gotmead\.com/directory/[a-z0-9-]+/)"'))
    return profiles(list(dict.fromkeys(urls)), "gotmead.com", delay=3)


MORE5 = {
    "canada_brand": (lambda: paged_pairs("https://marque-canada-brand.agriculture.canada.ca/en-CA/home-accueil/directory-annuaire/?page={n}",
                                         r'<a href="(https?://[^"]+)"\s*target="_blank" class="learn-more uppercase">\s*([^<]+?)\s*<',
                                         60, "", name_first=False), "CA", "Canada Brand directory (AAFC)"),
    "alberta": (lambda: [{"name": a.strip(), "website": c, "city": "AB",
                          "src": "https://www.alberta.ca/lookup/agricultural-processing-industry-listings.aspx"}
                         for a, _, c in re.findall(r'goa-accordion-event-location-title-date">([^<]+)</span>'
                                                   r'((?:(?!goa-accordion-event-location-title-date).)*?)'
                                                   r"<a href='(https?://[^']+)' target=\"_blank\" itemprop=\"url\"",
                                                   fetch("https://www.alberta.ca/lookup/agricultural-processing-industry-listings.aspx"),
                                                   re.S)],
                "CA", "Alberta agricultural processing industry listings"),
    "made_in_canada": (lambda: [e for c in MIC_CATS for e in paged_pairs(
        "https://madeincanadadirectory.ca/cat/canadian-" + c + "/page/{n}/", MIC_RX, 40, "", delay=3)],
        "CA", "Made in Canada Directory food and drink categories"),
    "gotmead": (gotmead, "US", "Gotmead meadery directory"),
    "salmon_safe": (lambda: _try(lambda: pairs("https://salmonsafe.org/salmon-safe-wine/",
                                               r'<h4 class="p-h4">\s*<a href="(https?://[^"]+)"[^>]*>\s*([^<]+?)\s*<',
                                               "", name_first=False))
                    + [{"name": ub.domain(w).split(".")[0].replace("-", " ").title(), "website": w, "city": "", "src": u}
                       for u in ["https://salmonsafe.org/salmon-safe-beer/", "https://salmonsafe.org/salmonsafe-whiskey/"]
                       for w in dict.fromkeys(re.findall(r'<div class="logo">\s*<a href="(https?://[^"]+)"',
                                                         _try(lambda: fetch(u)) or ""))],
                    "US", "Salmon-Safe certified wine, beer and spirits"),
}
SOURCES.update(MORE5)


def roots_on(urls, own, city, delay=3.0):
    """Several listing pages -> one row per external domain, site root only (links often go to product pages)."""
    out = {}
    for u in urls:
        for e in _try(lambda: domains_on(u, own, city)):
            if re.search(r"\.(gov|edu|mil)(\.[a-z]{2})?$|wordpress|google|apple\.com|adobe|w3\.org|addtoany|mailchimp",
                         ub.domain(e["website"])):
                continue
            e["website"] = re.match(r"https?://[^/]+", e["website"]).group(0) + "/"
            out.setdefault(ub.domain(e["website"]), e)
        time.sleep(delay)
    return list(out.values())


MORE6 = {
    "bird_friendly": (lambda: roots_on([f"https://nationalzoo.si.edu/migratory-birds/buy-bird-friendly-coffee-online?page={n}"
                                        for n in range(17)], "si.edu", ""), "US", "Smithsonian Bird Friendly coffee roasters"),
    "stonybrook": (lambda: roots_on(["https://www.stonybrook.edu/food-business-incubator/companies/",
                                     "https://www.stonybrook.edu/food-business-incubator/companies/graduate-companies.html"],
                                    "stonybrook.edu", "NY"), "US", "Stony Brook Food Business Incubator companies"),
    "yspace": (lambda: roots_on([f"https://www.yorku.ca/yspace/news-story/meet-the-{y}-food-accelerator-cohort/"
                                 for y in range(2021, 2027)], "yorku.ca", "ON"), "CA", "YSpace Food Accelerator cohorts"),
    "demeter": (lambda: roots_on(["https://demeter-usa.org/2026/05/biodynamic-directory-spotlight-fresh-produce/",
                                  "https://demeter-usa.org/2026/02/biodynamic-directory-spotlight-fruits-and-nuts/",
                                  "https://demeter-usa.org/2026/03/biodynamic-directory-spotlight-herbs-supplements/"],
                                 "demeter-usa.org", ""), "US", "Demeter USA biodynamic directory spotlights"),
}
SOURCES.update(MORE6)


UB_RX = r'<td class=azienda><strong>\s*([^<]+?)\s*</strong>(?:(?!class=partner>).)*?<td class=sitoweb><a href="(https?://[^"]+)"'
MORE7 = {
    "unionbirrai": (lambda: [e for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" for e in
                             _try(lambda: pairs(f"https://www.unionbirrai.it/it/soci/?fa={c}", UB_RX, "", delay=3))],
                    "IT", "Unionbirrai Italian craft brewers"),
    "nobile": (lambda: roots_on(["https://www.consorziovinonobile.it/produttori/"], "consorziovinonobile.it", "Montepulciano"),
               "IT", "Consorzio Vino Nobile di Montepulciano producers"),
    "cerveceros": (lambda: roots_on(["https://cerveceros.org/nuestros-asociados"], "cerveceros.org", ""),
                   "ES", "Cerveceros de Espana members"),
    "dorueda": (lambda: pairs("https://dorueda.com/bodegas/",
                              r'class="bodega-field">\s*<a[^>]*>([^<]+)</a>\s*</td>\s*<td class="website-field">\s*<a href="(https?://[^"]+)"',
                              "Rueda"), "ES", "DO Rueda wineries"),
    "es_wine": (lambda: [e for u, own in [("https://vinosdemadrid.es/bodegas/", "vinosdemadrid.es"),
                                          ("https://utielrequena.org/nuestras-bodegas/", "utielrequena.org"),
                                          ("https://vinosalicantedop.org/nuestras-bodegas/", "vinosalicantedop.org")]
                         for e in roots_on([u], own, "")],
                "ES", "Vinos de Madrid, Utiel-Requena and Alicante DO wineries"),
    "on_cider": (lambda: roots_on(["https://ontariocidertrail.ca/"], "ontariocidertrail.ca", "ON"), "CA", "Ontario Cider Trail"),
    "ab_ale": (lambda: [{"name": html.unescape(n), "website": w.replace("\\/", "/"), "city": "AB",
                         "src": "https://albertaaletrail.ca/breweries/"}
                        for n, w in re.findall(r'"name":"([^"]+)","phone_number":"[^"]*","website":"(https?:[^"]+)"',
                                               fetch("https://albertaaletrail.ca/breweries/"))],
               "CA", "Alberta Ale Trail breweries"),
    "dest_ontario": (lambda: roots_on([f"https://www.destinationontario.com/en-ca/things-to-do/{k}?page={n}"
                                       for k in ("distilleries", "cideries") for n in range(0, 6)]
                                      + ["https://www.destinationontario.com/en-ca/articles/guide-southern-ontario-distilleries"],
                                      "destinationontario.com", "ON"), "CA", "Destination Ontario distilleries and cideries"),
}
SOURCES.update(MORE7)


def ivmf():
    url = "https://ivmf.syracuse.edu/buy-military-owned/"
    page = fetch(url)
    out = {}
    for m in re.finditer(r">\s*(Food &amp; Beverage|Beer &amp; Spirits|Coffee)\s*<", page):
        t = page.find("<table", m.end())
        tbl = page[t:page.find("</table>", t)]
        for href, name in re.findall(r'<td><a href="(https?://[^"]+)"[^>]*>([^<]+)</a></td>', tbl):
            out.setdefault(href, {"name": html.unescape(name).strip(), "website": href, "city": "", "src": url})
    return list(out.values())


def root_rows(rows):
    return [dict(e, website=re.match(r"https?://[^/]+", e["website"]).group(0) + "/") for e in rows]


MORE8 = {
    "regen_organic": (lambda: [dict(e, name=html.unescape(e["name"]).split(" \u2013 ")[-1].strip())
                               for e in pairs("https://regenorganic.org/product-directory/",
                                              r'vcex-page-title__text">([^<]+)</span></h2>(?:(?!vcex-page-title__text).)*?<a href="(https?://[^"]+)"',
                                              "")], "US", "Regenerative Organic Certified product directory"),
    "ivmf": (ivmf, "US", "IVMF veteran-owned food, beverage and coffee businesses"),
    "certified_humane": (lambda: root_rows(pairs("https://certifiedhumane.org/take-action-for-farm-animals/shop/",
                                                 r'<td class="column-1">([^<]+)</td>\s*<td class="column-2"><a href="(https?://[^"]+)"',
                                                 "")), "US", "Certified Humane brands"),
    "walla_walla": (lambda: root_rows(pairs("https://www.wallawallawine.com/wineries/winery-list/",
                                            r'<h5 class="title">([^<]+)</h5>(?:(?!<h5 class="title">).)*?<a href="(https?://[^"]+)" class="loc-link-reservation"',
                                            "Walla Walla, WA")), "US", "Walla Walla Valley wineries"),
    "us_lists": (lambda: [e for u, own in [
        ("https://ultimatechocolateblog.blogspot.com/2014/03/bean-to-bar-craft-chocolate-makers-in.html", "blogspot.com"),
        ("https://spoonuniversity.com/lifestyle/aapi-owned-food-brands-to-add-to-your-kitchen-asap", "spoonuniversity.com"),
        ("https://spoonuniversity.com/lifestyle/latinx-hispanic-owned-food-brands", "spoonuniversity.com"),
        ("https://spoonuniversity.com/lifestyle/best-black-owned-food-brands", "spoonuniversity.com"),
        ("https://www.tastingtable.com/1376345/black-owned-food-brands-should-be-radar", "tastingtable.com"),
        ("https://utahbrewersguild.org/our-members", "utahbrewersguild.org"),
        ("https://www.virginiacider.org/", "virginiacider.org"),
        ("https://keukawinetrail.com/member-wineries", "keukawinetrail.com"),
        ("https://equitablefood.org/efi-certified-farms/", "equitablefood.org"),
        ("https://www.americanhumane.org/what-we-do/certify-humane-treatment/farms/", "americanhumane.org")]
        for e in roots_on([u], own, "")], "US", "US brand lists and member pages"),
}
SOURCES.update(MORE8)


MKT_ROLE = re.compile(r"marketing|brand|social|influencer|partnership|(?<!talent )community|content|creative|pr\b|"
                      r"communications|collab|growth|e-?commerce|shopper", re.I)
# Food/drink brands with a public job board on a documented ATS API (Greenhouse job board API, Lever postings API,
# Ashby posting API). Board tokens were checked by hand against the brand, since tokens are not unique to a brand.
MKT_BOARDS = [("gh", "olipop", "OLIPOP", "https://drinkolipop.com/"),
              ("gh", "misfitsmarket", "Misfits Market", "https://www.misfitsmarket.com/"),
              ("gh", "vitalfarms", "Vital Farms", "https://vitalfarms.com/"),
              ("gh", "zevia", "Zevia", "https://www.zevia.com/"),
              ("gh", "banza", "Banza", "https://eatbanza.com/"),
              ("gh", "hungryroot", "Hungryroot", "https://www.hungryroot.com/"),
              ("gh", "kindsnacks", "KIND Snacks", "https://www.kindsnacks.com/"),
              ("gh", "liquiddeath", "Liquid Death", "https://liquiddeath.com/"),
              ("gh", "feastables", "Feastables", "https://feastables.com/"),
              ("gh", "ag1", "AG1", "https://drinkag1.com/"),
              ("lever", "skinny-dipped", "SkinnyDipped", "https://skinnydipped.com/"),
              ("lever", "goodeggs", "Good Eggs", "https://www.goodeggs.com/"),
              ("lever", "onceuponafarm", "Once Upon a Farm", "https://onceuponafarmorganics.com/"),
              ("lever", "tovala", "Tovala", "https://www.tovala.com/"),
              ("lever", "factor", "Factor", "https://www.factor75.com/"),
              ("lever", "bluebottlecoffee", "Blue Bottle Coffee", "https://bluebottlecoffee.com/"),
              ("ashby", "koro", "KoRo", "https://www.korodrogerie.de/", "DE")]
ATS = {"gh": ("https://boards-api.greenhouse.io/v1/boards/{t}/jobs", lambda d: [j["title"] for j in d.get("jobs", [])]),
       "lever": ("https://api.lever.co/v0/postings/{t}?mode=json", lambda d: [j["text"] for j in d]),
       "ashby": ("https://api.ashbyhq.com/posting-api/job-board/{t}", lambda d: [j["title"] for j in d.get("jobs", [])])}


def marketing_jobs(boards=MKT_BOARDS):
    """Brands currently hiring marketing, brand, social or partnership staff (public job-board APIs only)."""
    out = []
    for ats, tok, name, site, *cc in boards:
        url, titles = ATS[ats]
        url = url.format(t=tok)
        roles = [t for t in _try(lambda: titles(json.loads(fetch(url, delay=1.5)))) if MKT_ROLE.search(t)]
        if roles:
            out.append({"name": name, "website": site, "city": "", "src": url, "roles": roles[:3], **({"country": cc[0]} if cc else {})})
    return out


MORE9 = {"marketing_jobs": (marketing_jobs, "US", "Food and drink brands hiring marketing staff (public job boards)")}
SOURCES.update(MORE9)


MORE10 = {"fair_trade": (lambda: [e for e in roots_on(["https://www.fairtradecertified.org/our-community/shop-fair-trade/"],
                                                     "fairtradecertified.org", "")
                                  if not re.search(r"fairtrade|bill\.com|jsdelivr|gap\.com|arcteryx", e["website"])],
                         "US", "Fair Trade USA shop Fair Trade Certified brands")}
SOURCES.update(MORE10)


# FreeFrom Food Awards (UK): winner and shortlist pages link each brand's own site (robots.txt allows all).
FF_PAGES = ["2008-2013-winners", "2014-2019-winners", "2020-winners", "2021-winners", "winners-past",
            "overall-awards", "food-awards", "drinks-awards", "christmas-awards", "easter-awards", "halloween-awards",
            "halloween-medallists", "special-awards", "start-up", "sustainability-award", "foodservice-awards",
            "free-from-hero-award"]
FF_NOT_BRAND = re.compile(r"byglee|allergyshow|romerlabs|oakland-international|coeliac|allergyuk|anaphylaxis|"
                          r"foodsmatter|bbc\.|theguardian|telegraph|amazon\.|tesco|sainsburys|waitrose|ocado|asda|"
                          r"morrisons|holland|boots\.com|wholefoods|justgiving|eventbrite", re.I)
MORE11 = {"freefrom_awards": (lambda: [e for e in roots_on([f"https://freefromfoodawards.co.uk/{p}/" for p in FF_PAGES],
                                                           "freefromfoodawards.co.uk", "")
                                       if not FF_NOT_BRAND.search(e["website"])],
                              "UK", "FreeFrom Food Awards winners and shortlisted brands")}
SOURCES.update(MORE11)


# Georgia Grown (Georgia Department of Agriculture): public member directory, 10 per page; each listing shows its
# business categories, and the profile page links the member's own website (robots.txt allows all).
GG = "https://georgiagrown.com/membership/member-directory/"


def georgia_grown(max_pages=400):
    out, misses = {}, 0
    for p in range(1, max_pages + 1):
        url = GG if p == 1 else f"{GG}page/{p}/"
        blocks = []
        for wait in (1, 10, 30):  # the server sometimes sends a cut-off page: retry before taking it as the end
            page = _try(lambda: fetch(url, delay=wait)) or ""
            blocks = page.split('<div class="membership-directory--member">')[1:]
            if blocks:
                break
        misses = 0 if blocks else misses + 1
        if misses >= 2:
            break
        for b in blocks:
            name = re.search(r'<h3 class="titleSmall">([^<]+)</h3>', b)
            cats = re.search(r"Business Categories:</strong>([^<]*)", b)
            prof = re.search(r'href="(https://georgiagrown\.com/member/[^"]+)"', b)
            if not (name and cats and prof and "Gourmet Food" in html.unescape(cats.group(1))):
                continue
            pp = _try(lambda: fetch(prof.group(1))) or ""
            if "</html>" not in pp:
                pp = _try(lambda: fetch(prof.group(1), delay=10)) or ""
            site = re.search(r'<a href="(https?://[^"]+)" class="btn" target="_blank">Visit Website</a>', pp)
            if site and not SOCIAL.search(site.group(1)):
                out.setdefault(site.group(1), {"name": html.unescape(name.group(1)).strip(), "website": site.group(1),
                                               "city": "GA", "src": prof.group(1)})
    return list(out.values())


MORE12 = {"georgia_grown": (georgia_grown, "US", "Georgia Grown member directory (Gourmet Food & Beverage)")}
SOURCES.update(MORE12)


# Indiana Grown (Indiana State Department of Agriculture): the public member directory on indianagrown.org is
# drawn from the State of Indiana's public ArcGIS layer "IGmembersForPublicWeb", read here through the documented
# ArcGIS REST query API (gisdata.in.gov has no robots.txt). Only the fields the public site itself shows are asked
# for; members in the Food & Beverage, Craft Beverages or Food Co-Manufacturer categories are kept.
IG = "https://gisdata.in.gov/server/rest/services/Hosted/IGmembersForPublicWeb/FeatureServer/9/query"
IG_FIELDS = "objectid,user_display_name,user_physical_address___city,user_select_all_categories_that,user_business_website_"
IG_FOOD = re.compile(r"food\s*(&|and|_)?\s*beverage|craft\s*beverage|co.?manufactur", re.I)


def indiana_grown(page_size=500):
    out, offset = {}, 0
    while True:
        url = (f"{IG}?where=1%3D1&outFields={IG_FIELDS}&returnGeometry=false&orderByFields=objectid"
               f"&resultOffset={offset}&resultRecordCount={page_size}&f=json")
        feats = None
        for wait in (1, 10, 30):  # retry a failed or cut-off answer before taking it as the end
            data = _try(lambda: json.loads(fetch(url, delay=wait))) or {}
            if "features" in data:
                feats = data["features"]
                break
        if not feats:
            break
        for f in feats:
            a = f.get("attributes") or {}
            site = (a.get("user_business_website_") or "").strip()
            if site and not site.startswith("http"):
                site = "https://" + site.lstrip("/")
            if not (site and a.get("user_display_name") and IG_FOOD.search(a.get("user_select_all_categories_that") or "")
                    and not SOCIAL.search(site)):
                continue
            out.setdefault(site, {"name": html.unescape(a["user_display_name"]).strip(), "website": site,
                                  "city": ((a.get("user_physical_address___city") or "").strip() + ", IN").lstrip(", "),
                                  "src": "https://www.indianagrown.org/indiana-grown/find-local-businesses/"
                                         f"member-profile/?id={a.get('objectid')}"})
        if len(feats) < page_size and not data.get("exceededTransferLimit"):
            break
        offset += len(feats)
    return list(out.values())


MORE13 = {"indiana_grown": (indiana_grown, "US", "Indiana Grown member directory (Food & Beverage, Craft Beverages)")}
SOURCES.update(MORE13)


# Buy BC (B.C. Ministry of Agriculture and Food): every featured product page lists the member company's name,
# town and own website. Product pages come from the site's public product sitemap (robots.txt disallows only
# /wp-admin/); one entry per company website is kept.
BBC = "https://buybc.gov.bc.ca/fbc-product-sitemap.xml"


def buy_bc():
    out = {}
    urls = re.findall(r"https://buybc\.gov\.bc\.ca/product/[^\]<\s]+", _try(lambda: fetch(BBC)) or "")
    for u in dict.fromkeys(urls):
        page = _try(lambda: fetch(u)) or ""
        m = re.search(r'Company</h2>\s*<h3[^>]*>([^<]+)</h3>(.*?)</div>', page, re.S)
        if not m:
            continue
        site = re.search(r'class="icon icon-website"><a href="(https?://[^"]+)"', m.group(2))
        town = re.search(r'class="icon icon-location">([^<]+)</p>', m.group(2))
        if site and not SOCIAL.search(site.group(1)):
            city = html.unescape(town.group(1)).replace("British Columbia", "BC").strip() if town else "BC"
            out.setdefault(site.group(1), {"name": html.unescape(m.group(1)).strip(), "website": site.group(1),
                                           "city": city, "src": u})
    return list(out.values())


MORE14 = {"buy_bc": (buy_bc, "CA", "Buy BC featured products (company websites)")}
SOURCES.update(MORE14)


# Wine Tasmania (the state wine industry body) wine-trail producer pages: the vineyards section of the site's
# public sitemap lists each producer page, whose "visit website / shop / cellar door" button links the producer's own
# site (robots.txt disallows only /cpresources/, /vendor/, /.env and /cache/; checked 2026-12-30).
def wine_tas():
    urls = sitemap("https://winetasmania.com.au/sitemaps-1-section-vineyards-1-sitemap.xml",
                   r"https://winetasmania\.com\.au/wine-trails/[a-z0-9-]+/[a-z0-9-]+")

    def pick(pg):
        return [re.match(r"https?://[^/]+", h).group(0) + "/" for h in
                re.findall(r'class="btn btn-secondary[^"]*"\s+href="(https?://[^"]+)"', pg)
                if not SOCIAL.search(h) and "winetasmania" not in h][:1]
    trail = lambda pg: "TAS"  # noqa: E731
    return profiles(urls, "winetasmania.com.au", trail, delay=3, pick=pick)


MORE15 = {"wine_tas": (wine_tas, "AU", "Wine Tasmania wine-trail producers")}
SOURCES.update(MORE15)


# Adelaide Hills Wine Region (the regional winegrowers' association, South Australia): the public sitemap lists
# every member profile page, whose "weblink" anchor is the member's own website and whose <title> reads
# "Adelaide Hills Wine | <member> | South Australia." (no robots.txt on the host, checked 2026-12-30). Supplier
# members (finance, logistics, viticulture services) fail the food-site check in check().
AHW = "https://www.adelaidehillswine.com.au"
AHW_SUPPLIER = re.compile(r"finance|logistics|grower-services|viticulture-pty", re.I)


def ahw_wine():
    out = {}
    for u in dict.fromkeys(sitemap(AHW + "/sitemap.xml", re.escape(AHW) + r"/profiles/\d+/[^<\s]+")):
        if AHW_SUPPLIER.search(u):
            continue
        page = _try(lambda: fetch(u, 2)) or ""
        site = re.search(r'<a class="weblink" href="(https?://[^"]+)"', page)
        t = re.search(r"<title>(.*?)</title>", page, re.S)
        if site and t and not SOCIAL.search(site.group(1)):
            parts = [x.strip() for x in text(t.group(1)).split("|")]
            name = parts[1] if len(parts) >= 3 else parts[0]
            out.setdefault(ub.domain(site.group(1)), {"name": name, "website": site.group(1),
                                                      "city": "Adelaide Hills, SA", "src": u})
    return list(out.values())


MORE16 = {"ahw_wine": (ahw_wine, "AU", "Adelaide Hills Wine Region member producers")}
SOURCES.update(MORE16)


# McLaren Vale Grape Wine & Tourism Association visitor site (South Australia): the public ATDW-listings sitemap
# mixes producers with events, tours, stays and restaurants, so listings are filtered by slug to producers
# (wineries, distilleries, brewery, chocolate, coffee) before any page is fetched; each listing's "Visit Website"
# button is the producer's own site. robots.txt sets Crawl-delay: 30 for * and disallows only /cpresources/,
# /vendor/, /.env and /cache/ (checked 2026-12-30), so every fetch waits 30 s.
MV = "https://mclarenvale.info"
MV_NOT = re.compile(
    r"wedding|function|event|experience|tour|session|sunday|friday|summer|festival|market|music|beach|hike|trail|"
    r"walk|park|accommodation|retreat|cottage|motel|hotel|getaway|bike|tuktuk|restaurant|dining|lunch|degustation|"
    r"osteria|exhibition|workshop|concert|quiz|party|pop-up|tasting|masterclass|private|deck-days|weekend|twilight|"
    r"yappy|maze|cube|chauffeur|charter|biplane|radio|suites|domes|bed-and-breakfast|garden|20\d\d|loop|santos|"
    r"letting-go|carving|tribute|kaurna|disco|sounds|knock-offs|anniversary|clink|bespoke|gallery|lounge|verandah|"
    r"deli|taphouse|inn$|star-of-greece|eye$|shed$|wine-region|my-mclaren|gone-awol|sup-down|lino|willunga-100|"
    r"samson|amandas|bellevue|ramble|creating|full-circle|underground|funk|from-the|in-praise|porchetta|stomp|"
    r"odyssey|daily-grind|pizzateca|main-cherry|vale-194|frankie|pearl|arthouse|cocktail|little-plate|mirth|"
    r"boots-on|bubbles|ambler|off-piste|integrity|trailhopper|vicary|chooks|holy-daze|picnic|charlee|award-winning|"
    r"resort|monapilla|never-never-i-|treehouse|elephant-door|sauerbier|fiore-at|food-drink")


def mv_wine():
    urls = [u for u in sitemap(MV + "/sitemaps-1-section-atdw-1-sitemap.xml", re.escape(MV) + r"/[^<\s/]+")
            if not MV_NOT.search(u.rsplit("/", 1)[1])]
    out = {}
    for u in dict.fromkeys(urls):
        page = _try(lambda: fetch(u, 30)) or ""
        site = re.search(r'<a class="btn\s+btn-dark" href="(https?://[^"]+)"[^>]*>\s*Visit Website', page)
        t = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S)
        if site and t and not SOCIAL.search(site.group(1)) and "mclarenvale" not in site.group(1):
            out.setdefault(ub.domain(site.group(1)), {"name": text(t.group(1)), "website": site.group(1),
                                                      "city": "McLaren Vale, SA", "src": u})
    return list(out.values())


MORE17 = {"mv_wine": (mv_wine, "AU", "McLaren Vale wine and tourism producer listings")}
SOURCES.update(MORE17)


# Paleo Foundation certification registry (Certified Paleo, Grain-Free, KETO Certified and related marks): the
# public sitemap lists every certified brand page, whose "visit website" link (rel="nofollow ...", the only
# external link in the brand block) is the brand's own site. robots.txt allows / and disallows only /portal/,
# /admin/ and /api/ for * (checked 2026-12-30). Supplement-only brands fail the food-site check in check().
# (Tried first the same day: americancraftspirits.org answers 403 to our robots.txt request, so it is skipped.)
PALEO = "https://paleofoundation.com"
PALEO_TLD = ((".co.uk", "UK"), (".uk", "UK"), (".ca", "CA"), (".com.au", "AU"), (".au", "AU"), (".nz", "NZ"),
             (".ie", "IE"))
PALEO_OWN = re.compile(r"paleofoundation|ketocertified|heavymetal|grainfree|certifiedpaleo", re.I)


def paleo_certified():
    out = {}
    for u in dict.fromkeys(sitemap(PALEO + "/sitemap.xml", re.escape(PALEO) + r"/brands/[a-z0-9-]+")):
        page = _try(lambda: fetch(u, 2)) or ""
        t = re.search(r"<title>(.*?)</title>", page, re.S)
        sites = [h for h in re.findall(r'<a href="(https?://[^"]+)" target="_blank" rel="nofollow noopener noreferrer"',
                                       page) if not SOCIAL.search(h) and not PALEO_OWN.search(h) and not ASSET.search(h)]
        if t and sites:
            d = ub.domain(sites[0])
            cc = next((c for tld, c in PALEO_TLD if d.endswith(tld)), "US")
            out.setdefault(d, {"name": text(t.group(1)).split("|")[0].strip(), "website": sites[0], "city": "",
                               "country": cc, "src": u})
    return list(out.values())


MORE18 = {"paleo_certified": (paleo_certified, "US", "Paleo Foundation certified brands (Paleo, Grain-Free, KETO)")}
SOURCES.update(MORE18)


# Colorado Wine Industry Development Board (coloradowine.com, state program): the public Yoast winery sitemap lists
# every winery profile, whose "View Website" button is the winery's own site and whose address block gives the
# town. robots.txt disallows only /wp-admin/ for * (checked 2026-12-30). (Tried first the same day and dropped:
# gfco.org manufacturer pages and the Oregon Cheese Guild cheese-trail pages carry a name only, no website, and
# washingtonwine.org location pages and its REST data carry no winery website either.)
CO_WINE = "https://coloradowine.com"


def co_wine():
    out = {}
    for u in dict.fromkeys(sitemap(CO_WINE + "/winery-sitemap.xml", re.escape(CO_WINE) + r"/winery/[a-z0-9-]+/")):
        page = _try(lambda: fetch(u, 2)) or ""
        site = re.search(r'<a class="btn[^"]*" href="(https?://[^"]+)" target="_blank">\s*View Website', page)
        t = re.search(r'<h1 class="display-2[^"]*">(.*?)</h1>', page, re.S)
        town = re.search(r"<br />\s*([^<>,]+), CO \d{5}", page)
        if site and t and not SOCIAL.search(site.group(1)) and "coloradowine" not in site.group(1):
            out.setdefault(ub.domain(site.group(1)), {"name": text(t.group(1)), "website": site.group(1),
                                                      "city": f"{text(town.group(1))}, CO" if town else "CO", "src": u})
    return list(out.values())


MORE19 = {"co_wine": (co_wine, "US", "Colorado Wine Industry Development Board winery directory")}
SOURCES.update(MORE19)


# New Mexico Wine (nmwine.com, the New Mexico Wine Growers Association): the WordPress core winery sitemap lists
# every winery page, whose header block (phone, then <strong><a href=URL target=_blank>URL</a></strong>) gives the
# winery's own website, and whose map marker gives the street address and town. robots.txt disallows only
# /wp-admin/ for * (checked 2026-12-31). (Tried the same day and skipped: ohiowines.org robots.txt disallows
# ClaudeBot and anthropic-ai, pennsylvaniawine.com answers 403 to our robots.txt request, and virginiawine.org's winery
# sitemap sits on an S3 host whose robots.txt answers 403 while its /wineries list is built by script.)
NM_WINE = "https://nmwine.com"


def nm_wine():
    out = {}
    for u in dict.fromkeys(sitemap(NM_WINE + "/wp-sitemap-posts-winery-1.xml",
                                   re.escape(NM_WINE) + r"/winery/[a-z0-9-]+/")):
        page = _try(lambda: fetch(u, 2)) or ""
        site = re.search(r'<strong><a href="(https?://[^"]+)" target="_blank">', page)
        t = re.search(r'<h1 class="page-title"[^>]*>(.*?)</h1>', page, re.S)
        town = re.search(r"<strong>Address:</strong>[^<]*?,\s*([^,<]+), NM", page)
        if site and t and not SOCIAL.search(site.group(1)) and "nmwine" not in site.group(1):
            out.setdefault(ub.domain(site.group(1)), {"name": text(t.group(1)), "website": site.group(1),
                                                      "city": f"{text(town.group(1))}, NM" if town else "NM", "src": u})
    return list(out.values())


MORE20 = {"nm_wine": (nm_wine, "US", "New Mexico Wine Growers Association winery directory")}
SOURCES.update(MORE20)


# Scovie Awards (fiery foods and barbecue awards, scovieawards.com): the public winners archive links one winners
# catalog PDF per year, each entry giving product, company, contact, address, email and website. We keep the
# company website and town only; emails still come from the brand's own site. robots.txt disallows only
# /wp-admin/ for * (checked 2026-12-31). The 2026 directory and the 2017 catalog are skipped: the 2026 PDF's text
# layer drops "tt"/"fi" ligatures (h[ps://www.fatcahoods.com), so its domains cannot be trusted, and the 2017
# catalog carries almost no websites. (Tried the same day and skipped: coffeereview.com and americangrassfed.org
# robots.txt disallow ClaudeBot/anthropic-ai; bcorporation.net, changeclimate.org and onepercentfortheplanet
# directories disallow us; cheesesociety.org, buynz.org.nz and australianmade.com.au member search is script-built;
# regenorganic.org brands are already covered by regen_organic.)
SCOVIE = "https://www.scovieawards.com/winners-archive"
SCOVIE_SKIP = re.compile(r"2026ScovieWinnerDirectory|2017WinnerCatalog|FAQ|PressRelease", re.I)
SCOVIE_URL = re.compile(r"^\s*((?:https?://)?(?:www\.)?[a-z0-9][a-z0-9-]*(?:\.[a-z0-9-]+)*\.[a-z]{2,6})(?:/\S*)?\s*$", re.I)
SCOVIE_TOWN = re.compile(r"^\s*([A-Za-z .'-]+),?\s+([A-Za-z .]+?)\.?\s+([0-9]{5}|[A-Z][0-9][A-Z] ?[0-9][A-Z][0-9])\b")
SCOVIE_STREET = re.compile(r"^\s*(\d|p\.?\s*o\.?\s*box|suite|ste\b|unit|#)", re.I)
CA_PROV = set("AB BC MB NB NL NS NT NU ON PE QC SK YT".split())


def scovie_entries(txt, src):
    lines = [x.strip() for x in txt.splitlines()]
    out = {}
    for i, ln in enumerate(lines):
        m = SCOVIE_URL.match(ln)
        if not m or "@" in ln or "[" in ln or "scovie" in ln.lower():
            continue
        d = re.sub(r"^(https?://)?(www\.)?", "", m.group(1).lower())
        if FREEMAIL.search(d) or SOCIAL.search(d) or d.count(".") > 2:
            continue
        name, town, cc = "", "", "US"
        for j in range(i - 1, max(i - 8, -1), -1):
            t = SCOVIE_TOWN.match(lines[j])
            if not t:
                continue
            st = t.group(2).strip()
            cc = "CA" if st.upper() in CA_PROV else "US"
            town = f"{t.group(1).strip().title()}, {st.upper() if len(st) == 2 else st.title()}"
            k = j - 1
            while k >= 0 and lines[k] and SCOVIE_STREET.match(lines[k]):
                k -= 1
            if k - 1 >= 0 and lines[k - 1] and not re.search(r"\b(1st|2nd|3rd|place)\b|->", lines[k - 1], re.I):
                name = lines[k - 1]
            break
        tld = d.rsplit(".", 1)[-1]
        if len(tld) == 2 and tld not in ("co", "us", "io", "me", "tv"):
            cc, town = ("UK" if tld == "uk" else tld.upper()), (town if tld == "ca" else "")
        out.setdefault(d, {"name": name or d.split(".")[0].replace("-", " ").title(), "website": f"https://{d}/",
                           "city": town, "country": cc, "src": src})
    return out


def scovie():
    import subprocess
    out = {}
    pdfs = sorted(set(re.findall(r'href="(https://www\.scovieawards\.com/wp-content/uploads/[^"]+\.pdf)"', fetch(SCOVIE))))
    for url in pdfs:
        if SCOVIE_SKIP.search(url):
            continue
        pdf = os.path.join(DIR, "scovie_" + os.path.basename(url))
        try:
            if not http.allowed(url):
                continue
            time.sleep(2)
            with open(pdf, "wb") as fh:
                fh.write(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120).read())
            txt = subprocess.run(["pdftotext", "-layout", pdf, "-"], capture_output=True, text=True).stdout
        except Exception:  # noqa: BLE001
            continue
        for d, e in scovie_entries(txt, url).items():
            out.setdefault(d, e)
    return list(out.values())


MORE21 = {"scovie": (scovie, "US", "Scovie Awards winners (fiery foods and barbecue)")}
SOURCES.update(MORE21)


# International Chocolate Awards (chocolateawards.com): the post sitemap lists about 170 public results pages
# (/results/winners/..., national and world competitions 2012-2022). Each prize line links the maker's own site
# (class="results-link") and gives the maker's country in brackets. robots.txt is "Disallow:" for * (checked
# 2026-12-31). Results after 2022 sit in the entry system (enter.chocolateawards.com) and are not used.
ICA_SM = "https://www.chocolateawards.com/post-sitemap.xml"
ICA_LINK = re.compile(r'<a href="(https?://[^"]+)"[^>]*class="results-link">([^<]+)</a>(?:</span>)?(?:</em>)?'
                      r'(?:&nbsp;|\s)*\(([^)<]+)\)')
ICA_CC = {"united kingdom": "UK", "uk": "UK", "england": "UK", "scotland": "UK", "wales": "UK",
          "northern ireland": "UK", "united states": "US", "usa": "US", "canada": "CA", "australia": "AU",
          "new zealand": "NZ", "ireland": "IE", "italy": "IT", "spain": "ES", "germany": "DE", "austria": "AT",
          "peru": "PE", "france": "FR", "belgium": "BE", "japan": "JP", "hungary": "HU", "sweden": "SE",
          "mexico": "MX", "taiwan": "TW", "denmark": "DK", "ecuador": "EC", "brazil": "BR", "czech republic": "CZ",
          "switzerland": "CH", "costa rica": "CR", "norway": "NO", "russia": "RU", "nicaragua": "NI",
          "finland": "FI", "colombia": "CO", "slovakia": "SK", "hong kong": "HK", "guatemala": "GT",
          "bulgaria": "BG", "south korea": "KR", "india": "IN", "venezuela": "VE", "honduras": "HN",
          "el salvador": "SV", "israel": "IL", "croatia": "HR", "philippines": "PH", "vietnam": "VN",
          "thailand": "TH", "malaysia": "MY", "argentina": "AR", "estonia": "EE", "singapore": "SG",
          "china": "CN", "netherlands": "NL", "madagascar": "MG", "dominican republic": "DO",
          "trinidad and tobago": "TT", "poland": "PL", "serbia and montenegro": "RS", "serbia": "RS",
          "panama": "PA", "portugal": "PT", "greece": "GR", "belarus": "BY", "zambia": "ZM", "iceland": "IS",
          "south africa": "ZA", "united arab emirates": "AE", "uganda": "UG", "slovenia": "SI", "belize": "BZ",
          "vanuatu": "VU", "tunisia": "TN", "cyprus": "CY", "barbados": "BB", "lithuania": "LT", "malta": "MT",
          "bolivia": "BO", "kuwait": "KW", "ukraine": "UA", "chile": "CL"}


def ica_entries(page, src):
    out = {}
    for url, name, country in ICA_LINK.findall(page):
        if SOCIAL.search(url) or "chocolateawards" in url:
            continue
        d = ub.domain(url)
        if not d:
            continue
        c = country.strip().lower()
        cc = ICA_CC.get(c) or ICA_CC.get(c.split(",")[-1].strip()) or ""
        root = re.match(r"https?://[^/?#]+", url).group(0) + "/"
        out.setdefault(d, {"name": text(name), "website": root, "city": "",
                           "country": cc or country.strip().title(), "src": src})
    return out


def chocolate_awards():
    sm = fetch(ICA_SM)
    out = {}
    for u in re.findall(r"<loc>(https://www\.chocolateawards\.com/results/winners/[^<]+)</loc>", sm):
        try:
            page = fetch(u, delay=2)
        except Exception:  # noqa: BLE001
            continue
        for d, e in ica_entries(page, u).items():
            out.setdefault(d, e)
    return list(out.values())


MORE22 = {"chocolate_awards": (chocolate_awards, "US", "International Chocolate Awards winners and finalists")}
SOURCES.update(MORE22)


# Official Guide to the World's Best Olive Oils (bestoliveoils.org, NYIOOC World Olive Oil Competition winners;
# bestoliveoils.com redirects here). The producer sitemaps list about 1,700 English producer pages; each page's
# server-rendered JSON-LD gives the producer Organization with its own site in "sameAs" and the brands'
# countryOfOrigin. robots.txt allows / for * (only /admin, /dashboard, /sso, /login, /select-producer
# disallowed; checked 2026-12-31). The page's data API is not used.
BOO_SM = "https://bestoliveoils.org/sitemap.xml"
BOO_CC = {"uruguay": "UY", "turkey": "TR", "türkiye": "TR", "turkiye": "TR", "morocco": "MA", "albania": "AL",
          "lebanon": "LB", "jordan": "JO", "palestine": "PS", "egypt": "EG", "saudi arabia": "SA", "montenegro": "ME",
          "north macedonia": "MK", "syria": "SY", "algeria": "DZ", "libya": "LY", "iran": "IR", "georgia": "GE",
          "grenada": "GD"}
BOO_JSONLD = re.compile(r'<script[^>]*data-page-jsonld[^>]*>(.*?)</script>', re.S)


def boo_entry(page, src):
    m = BOO_JSONLD.search(page)
    if not m:
        return None
    try:
        graph = json.loads(m.group(1)).get("@graph", [])
    except ValueError:
        return None
    org = next((x for x in graph if x.get("@type") == "Organization" and "/producer/" in x.get("@id", "")), None)
    if not org:
        return None
    site = next((u for u in org.get("sameAs", []) if u.startswith("http") and not SOCIAL.search(u)
                 and "bestoliveoils" not in u and "nyiooc" not in u), "")
    if not site or not ub.domain(site):
        return None
    cm = re.search(r'"countryOfOrigin":\{"@type":"Country","name":"([^"]+)"', m.group(1))
    country = cm.group(1).strip() if cm else ""
    root = re.match(r"https?://[^/?#]+", site).group(0) + "/"
    return {"name": text(org.get("name", "")), "website": root, "city": "",
            "country": BOO_CC.get(country.lower()) or ICA_CC.get(country.lower()) or country, "src": src}


def best_olive_oils():
    out = {}
    for sm in re.findall(r"<loc>(https://bestoliveoils\.org/sitemap-producers-\d+\.xml)</loc>", fetch(BOO_SM)):
        for u in re.findall(r"<loc>(https://bestoliveoils\.org/producer/[^<]+)</loc>", fetch(sm, delay=2)):
            try:
                e = boo_entry(fetch(u, delay=1.5), u)
            except Exception:  # noqa: BLE001
                continue
            if e:
                out.setdefault(ub.domain(e["website"]), e)
    return list(out.values())


MORE23 = {"best_olive_oils": (best_olive_oils, "US", "World's Best Olive Oils guide (NYIOOC winners) producers")}
SOURCES.update(MORE23)


# London International Honey Awards and its sister competition, results on globalhoneystars.com (one subdomain
# per edition, e.g. liha2025, liha2026, piha2026). Each edition's product sitemap lists the awarded honeys; each
# product page names the producer ("by ..."), the producer's own site ("Visit Website" button), the country and
# the competition (QUALITY, DESIGN, INFUSED, ...; COSMETIC entries are not food and are skipped). robots.txt
# on every edition allows / for * (only WooCommerce internals and /wp-admin/ disallowed; checked 2026-12-31).
# Academy of Chocolate Awards (academyofchocolate.org.uk) was checked first and skipped: its winner tables give
# names only, with no maker links.
GHS = "https://globalhoneystars.com/"
GHS_ED = re.compile(r"https://([a-z]+20\d\d)\.globalhoneystars\.com")
GHS_NAME = re.compile(r'<h2 class="elementor-heading-title[^"]*">\s*by\s+([^<]+?)\s*</h2>')
GHS_SITE = re.compile(r'<a class="elementor-button[^"]*" href="(https?://[^"]+)"[^>]*>\s*'
                      r'<span class="elementor-button-content-wrapper">\s*<span class="elementor-button-text">'
                      r'Visit Website</span>')
GHS_ATTR = re.compile(r'<li>(Country|Competition): <strong><a [^>]*>([^<]+)</a>')


def ghs_entry(page, src):
    m = GHS_SITE.search(page)
    if not m or SOCIAL.search(m.group(1)) or "globalhoneystars" in m.group(1) or not ub.domain(m.group(1)):
        return None
    attrs = {k: text(v) for k, v in GHS_ATTR.findall(page)}
    if "cosmetic" in attrs.get("Competition", "").lower():
        return None
    n = GHS_NAME.search(page)
    name = text(n.group(1)) if n else text((re.search(r"<h1[^>]*>([^<]+)</h1>", page) or [None, ""])[1])
    country = re.sub(r"\s*\([^)]*\)", "", attrs.get("Country", "")).strip()  # "United Kingdom (UK)"
    root = re.match(r"https?://[^/?#]+", m.group(1)).group(0) + "/"
    return {"name": name, "website": root, "city": "",
            "country": BOO_CC.get(country.lower()) or ICA_CC.get(country.lower()) or country, "src": src}


def honey_awards():
    eds = sorted(set(GHS_ED.findall(fetch(GHS))) | {"liha2025", "liha2026"})
    out = {}
    for ed in eds:
        try:
            sm = fetch(f"https://{ed}.globalhoneystars.com/product-sitemap1.xml", delay=2)
        except Exception:  # noqa: BLE001
            continue
        for u in re.findall(rf"<loc>(https://{ed}\.globalhoneystars\.com/product/[^<]+)</loc>", sm):
            try:
                e = ghs_entry(fetch(u, delay=1.5), u)
            except Exception:  # noqa: BLE001
                continue
            if e:
                out.setdefault(ub.domain(e["website"]), e)
    return list(out.values())


MORE24 = {"honey_awards": (honey_awards, "US", "London International Honey Awards winners (globalhoneystars.com)")}
SOURCES.update(MORE24)


# California Olive Oil Council member directory (cooc.com, the COOC Seal certification body). The member sitemap
# lists about 175 member pages; each page gives the member type (Producer, Grower, Private Label Entity,
# Retailer, Service Provider) as a "member-category-..." class and the member's own site as its "Website" link.
# Producers, growers and private-label brands are kept; retailers, service providers and members with no type
# (mostly individuals) are skipped. robots.txt allows / for * (only WooCommerce internals and /wp-admin/
# disallowed; no ClaudeBot or anthropic-ai lines; checked 2026-12-31). Emails come from the member's own site,
# never from the directory page. Whole Grains Council (members page has no member links) and Non-GMO Project
# (verified-product search is built by a site JS data API) were checked first and skipped.
COOC_SM = "https://cooc.com/cooc-member-sitemap.xml"
COOC_KEEP = re.compile(r"member-category-(producer|grower|private-label-entity)\b")
COOC_SITE = re.compile(r'<span class="meta meta--cf-link"><a href="(https?://[^"]+)"[^>]*>\s*Website\s*</a>', re.I)


def cooc_entry(page, src):
    art = re.search(r'<article [^>]*class="([^"]*)"', page)
    m = COOC_SITE.search(page)
    if not art or not COOC_KEEP.search(art.group(1)) or not m or SOCIAL.search(m.group(1)) or \
            "cooc.com" in m.group(1) or not ub.domain(m.group(1)):
        return None
    n = re.search(r'<h1 class="doc-title[^"]*">(.*?)</h1>', page, re.S)
    if not n:
        return None
    root = re.match(r"https?://[^/?#]+", m.group(1)).group(0) + "/"
    return {"name": text(n.group(1)), "website": root, "city": "", "country": "US", "src": src}


def cooc_members():
    out = {}
    for u in sitemap(COOC_SM, r"https://cooc\.com/members/[a-z0-9-]+/"):
        try:
            e = cooc_entry(fetch(u, delay=3), u)
        except Exception:  # noqa: BLE001
            continue
        if e:
            out.setdefault(ub.domain(e["website"]), e)
    return list(out.values())


MORE25 = {"cooc_members": (cooc_members, "US", "California Olive Oil Council member producers (COOC Seal)")}
SOURCES.update(MORE25)


# The Detox Project "Glyphosate Residue Free" certified products list (a certification directory). One public
# table: each row gives the brand, its own website (linked from the brand name), the certified products and a
# category. Supplements, extracts, CBD / hemp tinctures and cosmetic oils are not food brands and are skipped.
# robots.txt allows / for * (only /feed/, /wp-admin/, /wp-includes/ disallowed; no ClaudeBot or anthropic-ai
# lines; checked 2027-01-01). Brands listed under a New Zealand "Manuka" honey name keep a .com site, so the
# country is also NZ when the name says NZ / New Zealand. The country is read from the brand's own domain (.co.uk -> UK, .ca -> CA ...),
# else US. Bee Better Certified (403) was checked first and skipped.
DETOX_URL = "https://detoxproject.org/certification/glyphosate-residue-free/certified-products/"
DETOX_SKIP = re.compile(r"supplement|extract|\bcbd\b|tincture|ashwagandha|probiotic|seed oil|creatine|whey|"
                        r"serum|skin|^\s*creams?\s*$", re.I)  # "Cream" alone is skincare (Tzo Natural, round 429)
TLD_CC = {"uk": "UK", "ca": "CA", "au": "AU", "nz": "NZ", "ie": "IE", "de": "DE", "it": "IT", "fr": "FR",
          "es": "ES", "nl": "NL", "gr": "GR", "ch": "CH", "at": "AT", "be": "BE", "dk": "DK", "se": "SE",
          "pt": "PT", "il": "IL", "in": "IN", "za": "ZA", "mx": "MX", "br": "BR", "jp": "JP"}


def detox_rows(page, src=DETOX_URL):
    out = {}
    for r in re.findall(r'<tr class="row-\d+">(.*?)</tr>', page, re.S):
        m = re.search(r'<h2>.*?<a href="(https?://[^"]+)"[^>]*>(.*?)</a>', r, re.S)
        cat = re.search(r'<td class="column-3">(.*?)</td>', r, re.S)
        cat = text(cat.group(1)) if cat else ""
        if not m or DETOX_SKIP.search(cat) or SOCIAL.search(m.group(1)) or "detoxproject" in m.group(1):
            continue
        root = re.match(r"https?://[^/?#]+", m.group(1)).group(0).lower() + "/"
        d = ub.domain(root)
        if not d:
            continue
        out.setdefault(d, {"name": text(m.group(2)), "website": root, "city": "",
                           "country": TLD_CC.get(d.rsplit(".", 1)[-1]) or
                           ("NZ" if re.search(r"\bnz\b|new zealand", text(r), re.I) else "US"), "src": src})
    return list(out.values())


def detox_project():
    return detox_rows(fetch(DETOX_URL, delay=2))


MORE26 = {"detox_project": (detox_project, "US", "The Detox Project Glyphosate Residue Free certified brands")}
SOURCES.update(MORE26)


# Clean Label Project certified brands (cleanlabelproject.org, a purity certification: products tested for heavy
# metals, pesticides and plasticizers). The brand sitemap lists about 155 brand pages; each page names the brand
# in "Brand: ..." and links the brand's own site as the first plain "Link" social icon. Supplements, capsules,
# protein powders, pet food and personal care are not food brands and are skipped (read from the brand's own
# description and certified product names on the page). robots.txt allows / for * (only /wp-json/ and
# ?rest_route= disallowed; no ClaudeBot or anthropic-ai lines; checked 2027-01-01). Gluten-Free Certification
# Organization (manufacturer pages carry no website), B Corp (robots names ClaudeBot) and Land to Market (robots
# disallows all) were checked first and skipped.
CLP_SM = "https://cleanlabelproject.org/product_brand-sitemap.xml"
CLP_SKIP = re.compile(r"supplement|capsule|softgel|gumm(y|ies)\b.*vitamin|vitamins?\b|multivitamin|protein powder|"
                      r"\bwhey\b|collagen|creatine|pre-?workout|probiotic|\bcbd\b|hemp extract|\bpet\b|\bpets\b|"
                      r"\bdogs?\b|\bcats?\b food|cat food|dog food|skin ?care|sunscreen|lotion|shampoo|cosmetic|"
                      r"deodorant|toothpaste|diaper|\bwipes\b|menstrual|tampon", re.I)


# Listed brands whose pages did not name the product type but whose own sites are not food brands (checked
# 2027-01-01): a retailer, a cleaning brand, supplement and remedy makers, baby gear and cat food.
CLP_NOT_FOOD = {"walmart.com", "forceofnatureclean.com", "immunotec.com", "munchkin.com", "smalls.com",
                "pinkstork.com", "veracityhealth.co", "wonderbelly.com", "oziva.in", "mommysbliss.com"}
CLP_COUNTRY = {"en.angelyeast.com": "CN", "mirugo.id": "ID"}


def clp_entry(page, src):
    n = re.search(r"<h1[^>]*>\s*Brand:\s*(.*?)</h1>", page, re.S)
    m = re.search(r'elementor-social-icon-link\b[^"]*" href="(https?://[^"]+)"', page)
    if not n or not m or SOCIAL.search(m.group(1)) or "cleanlabelproject" in m.group(1):
        return None
    body = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", page, flags=re.S)
    body = text(body[body.find(n.group(0)):])
    body = body[:body.find("Join our community")] if "Join our community" in body else body[:3000]
    if CLP_SKIP.search(body):
        return None
    root = re.match(r"https?://[^/?#]+", m.group(1)).group(0).lower() + "/"
    d = ub.domain(root)
    if not d or d in CLP_NOT_FOOD:
        return None
    return {"name": text(n.group(1)), "website": root, "city": "",
            "country": CLP_COUNTRY.get(d) or TLD_CC.get(d.rsplit(".", 1)[-1], "US"), "src": src}


def clean_label():
    out = {}
    for u in sitemap(CLP_SM, r"https://cleanlabelproject\.org/brand/[a-z0-9-]+/"):
        try:
            e = clp_entry(fetch(u, delay=3), u)
        except Exception:  # noqa: BLE001
            continue
        if e:
            out.setdefault(ub.domain(e["website"]), e)
    return list(out.values())


MORE27 = {"clean_label": (clean_label, "US", "Clean Label Project certified brands (purity certification)")}
SOURCES.update(MORE27)


# Choose Iowa (chooseiowa.com, the Iowa Department of Agriculture's state "grown / made in Iowa" brand program).
# The public sitemap lists every member profile at the site root (chooseiowa.com/<slug>); each profile names the
# member in the page <h1>, gives a "Business Classification" list, the town in the mailing address and the
# member's own site as the "Visit Website" button (field-link). Members are kept only when a classification says
# they make or grow food or drink (farms/growers, orchards, dairies, meat lockers, CSAs, bakeries, breweries,
# cideries, distilleries, wineries); farmers markets, food hubs, restaurants, retail, flowers, nurseries, fibers
# and holiday greens alone are skipped. News and grant pages in the sitemap carry no field-link and drop out.
# robots.txt (Drupal default) allows member pages for * (only /profiles/ core files, /admin/, /search/, /user/
# and similar disallowed; no ClaudeBot or anthropic-ai lines, no Content-Signal; checked 2027-01-01). Emails come
# from the member's own site, never from the profile's contact block. Checked first the same day and skipped:
# ketocertified.com (the same Paleo Foundation registry as paleo_certified), hfsaa.org (robots names ClaudeBot
# and anthropic-ai), ohioproud.org (no robots.txt, 404 page), certifiedny.com (robots.txt 404).
CHOOSE_IOWA = "https://www.chooseiowa.com"
CI_KEEP = {"farms/growers", "orchard", "dairies", "meat lockers", "community supported agriculture (csas)",
           "bakeries", "breweries", "cideries", "distilleries", "wineries"}


def choose_iowa_entry(page, src):
    n = re.search(r'<h1><span class="field field--name-title[^"]*">(.*?)</span>', page, re.S)
    m = re.search(r'field--name-field-link\b[^>]*>\s*<a href="(https?://[^"]+)"', page)
    if not n or not m or SOCIAL.search(m.group(1)) or "chooseiowa" in m.group(1) or not ub.domain(m.group(1)):
        return None
    i = page.find("field--name-field-profile-categories")
    block = page[i:i + 3000].split("field--name-field-", 2)[1] if i >= 0 else ""  # up to the next field
    cats = {text(x).lower() for x in re.findall(r'<div class="field__item">(.*?)</div>', block, re.S)}
    if not cats & CI_KEEP:
        return None
    town = re.search(r'<span class="locality">(.*?)</span>', page)
    root = re.match(r"https?://[^/?#]+", m.group(1)).group(0).lower() + "/"
    return {"name": text(n.group(1)), "website": root, "city": text(town.group(1)) if town else "",
            "country": "US", "src": src}


def choose_iowa():
    out = {}
    for u in dict.fromkeys(sitemap(CHOOSE_IOWA + "/sitemap.xml", re.escape(CHOOSE_IOWA) + r"/[A-Za-z0-9-]+")):
        e = choose_iowa_entry(_try(lambda: fetch(u, delay=2)) or "", u)
        if e:
            out.setdefault(ub.domain(e["website"]), e)
    return list(out.values())


MORE28 = {"choose_iowa": (choose_iowa, "US", "Choose Iowa state program members (Iowa Department of Agriculture)")}
SOURCES.update(MORE28)


# Paso Robles Wine Country Alliance (pasowine.com), the regional winery trade association. Members are listed by
# type on paginated /member_type/<type>/ pages (9 per page, a "next" link to /page/N/); only the "winery" and
# "emerging_wineries" types are read (growers sell grapes, associate and hospitality members are suppliers, lodging
# and restaurants). Each /member/<slug>/ profile is schema.org microdata: itemprop="name" on the h1, the member's
# own site as itemprop="url" and the town as addressLocality. Profiles without a site (test entries, placeholders)
# drop out. robots.txt (Yoast) allows all but /wp-admin/ for *, no ClaudeBot or anthropic-ai lines, no
# Content-Signal; Crawl-delay 10 is honoured (checked 2027-01-01). Emails come from the winery's own site, never
# from the profile's email field. Checked first the same day and skipped: alaskagrown.org, lodiwine.com,
# oregoncraftbeer.org, tastemichigan.org, marylandsbest.net (robots block), virginiasfinest.com (parked lander),
# coloradobeer.org (MembershipWorks widget only), prideofnewyork.org, pennsylvaniapreferred.com (502),
# kentuckyproud.com (connection reset), washingtonbeer.com (redirects to a gambling site).
PASO = "https://pasowine.com"
PASO_TYPES = ("winery", "emerging_wineries")


def paso_entry(page, src):
    n = re.search(r'itemprop="name"[^>]*class="member-name">(.*?)</h1>', page, re.S)
    m = re.search(r'itemprop="url" content="(https?://[^"]+)"', page)
    if not n or not m or SOCIAL.search(m.group(1)) or "pasowine" in m.group(1) or not ub.domain(m.group(1)):
        return None
    town = re.search(r'itemprop="addressLocality" content="([^"]*)"', page)
    root = re.match(r"https?://[^/?#]+", m.group(1)).group(0).lower() + "/"
    return {"name": text(n.group(1)), "website": root, "city": text(town.group(1)) if town else "",
            "country": "US", "src": src}


def paso_members(page):
    return sorted(set(re.findall(r'href="(' + re.escape(PASO) + r'/member/[a-z0-9-]+/)"', page)))


def paso_wine(progress=None):
    # Crawl-delay 10 makes this a long crawl (about an hour), so progress is saved after every page and a restart
    # picks up where it stopped.
    progress = progress or os.path.join(DIR, "paso_wine_progress.json")
    st = json.load(open(progress)) if os.path.exists(progress) else {"listed": [], "urls": [], "done": {}}

    def save():
        os.makedirs(os.path.dirname(progress), exist_ok=True)
        json.dump(st, open(progress, "w"))
    for t in PASO_TYPES:
        for p in range(1, 60):
            u = f"{PASO}/member_type/{t}/" + (f"page/{p}/" if p > 1 else "")
            if t in st.setdefault("ended", []):
                break
            if u in st["listed"]:
                continue
            try:
                page = fetch(u, delay=10)
            except urllib.error.HTTPError as ex:  # past the last page the site answers 404
                page = "" if ex.code == 404 else None
            except Exception:  # noqa: BLE001
                page = None
            if page is None:  # fetch failed: leave it for the next run
                break
            got = [x for x in paso_members(page) if x not in st["urls"]]
            st["listed"].append(u)
            st["urls"] += got
            if not got:
                st["ended"].append(t)
            save()
    for u in st["urls"]:
        if u not in st["done"]:
            page = _try(lambda: fetch(u, delay=10))
            if page:
                st["done"][u] = paso_entry(page, u)
                save()
    out = {}
    for u in st["urls"]:
        e = st["done"].get(u)
        if e:
            out.setdefault(ub.domain(e["website"]), e)
    return list(out.values())


MORE29 = {"paso_wine": (paso_wine, "US", "Paso Robles Wine Country Alliance winery members")}
SOURCES.update(MORE29)



# Napa Valley Vintners (napavalley.wine, the consumer site of the Napa Valley Vintners trade association). The
# public winery map /visit/map?f=winery is one server-rendered page holding a card per member winery (about 520):
# a "map-list-item" div whose data-filters list includes "winery", the name in the card title, the street address
# ending in the town, and the winery's own site as the "<name> Website" link (utm tags dropped). One page, so no
# profile pages are fetched. robots.txt is 404 (nothing disallowed), the pages carry meta robots index,follow,
# no Content-Signal (checked 2027-01-01). Emails come from the winery's own site. Checked first the same day:
# napavintners.com (no member list, links to napavalley.wine), willamettewines.com (allowed, but overlaps the
# oregon_wine source already used), dundeehills.org (403), temeculawines.org (Crawl-delay 10, left for later).
NAPA_MAP = "https://napavalley.wine/visit/map?f=winery"


def napa_cards(page):
    out = {}
    for chunk in re.split(r'(?=<div id="location-\d+")', page)[1:]:
        f = re.search(r'data-filters="([^"]*)"', chunk)
        if not f or "&quot;winery&quot;" not in f.group(1) and '"winery"' not in html.unescape(f.group(1)):
            continue
        n = re.search(r'<h3 class="map-list-card-title[^"]*">(.*?)</h3>', chunk, re.S)
        m = re.search(r'<a href="(https?://[^"]+)"[^>]*title="[^"]*Website"', chunk)
        if not n or not m or SOCIAL.search(m.group(1)) or "napavalley.wine" in m.group(1) or \
                not ub.domain(m.group(1)):
            continue
        a = re.search(r'map-list-card-address[^"]*">([^<]*)', chunk)
        addr = text(a.group(1)) if a else ""
        city = addr.rsplit(",", 1)[1].strip() if "," in addr else ""
        root = re.match(r"https?://[^/?#]+", m.group(1)).group(0).lower() + "/"
        out.setdefault(ub.domain(root), {"name": text(n.group(1)), "website": root, "city": city,
                                         "country": "US", "src": NAPA_MAP})
    return list(out.values())


def napa_wine():
    return napa_cards(fetch(NAPA_MAP, delay=2))


MORE30 = {"napa_wine": (napa_wine, "US", "Napa Valley Vintners member wineries (napavalley.wine winery map)")}
SOURCES.update(MORE30)


# Temecula Valley Winegrowers Association (temeculawines.org). The public /wineries/ page links every member
# winery's profile (/winery/<slug>/, about 45); each profile has the name in the <h1> span, the winery's own site
# as the "Website" fancy_button link, and the street address in the map info window. robots.txt allows everything
# for * with Crawl-delay 10 (honored: one request every 10 s, so progress is saved after every page and a restart
# picks up where it stopped, as paso_wine does). No llms.txt / ai.txt, no meta robots noindex, no Content-Signal
# (checked 2027-01-01). Emails come from the winery's own site.
TEMECULA = "https://www.temeculawines.org"


def temecula_entry(page, src):
    n = re.search(r"<h1[^>]*>(?:(?!</h1>).)*?<span>(.*?)</span>", page, re.S)
    m = re.search(r'<a href="(https?://[^"]+)"[^>]*class="fancy_button">\s*Website', page)
    if not n or not m or SOCIAL.search(m.group(1)) or "temeculawines" in m.group(1) or not ub.domain(m.group(1)):
        return None
    town = re.search(r"google_map_info_window.*?<br/>[^<]*<br/>\s*([A-Za-z .'-]+?)\s*,", page, re.S)
    root = re.match(r"https?://[^/?#]+", m.group(1)).group(0).lower() + "/"
    return {"name": text(n.group(1)), "website": root, "city": town.group(1).strip() if town else "Temecula",
            "country": "US", "src": src}


def temecula_members(page):
    return sorted(set(TEMECULA + x for x in re.findall(r'href="(/winery/[a-z0-9-]+/)"', page)))


def temecula_wine(progress=None):
    progress = progress or os.path.join(DIR, "temecula_wine_progress.json")
    st = json.load(open(progress)) if os.path.exists(progress) else {"urls": [], "done": {}}

    def save():
        os.makedirs(os.path.dirname(progress), exist_ok=True)
        json.dump(st, open(progress, "w"))
    if not st["urls"]:
        page = _try(lambda: fetch(TEMECULA + "/wineries/", delay=10))
        if not page:  # listing failed: nothing saved, the next run tries again
            return []
        st["urls"] = temecula_members(page)
        save()
    for u in st["urls"]:
        if u not in st["done"]:
            page = _try(lambda: fetch(u, delay=10))
            if page:
                st["done"][u] = temecula_entry(page, u)
                save()
    out = {}
    for u in st["urls"]:
        e = st["done"].get(u)
        if e:
            out.setdefault(ub.domain(e["website"]), e)
    return list(out.values())


MORE31 = {"temecula_wine": (temecula_wine, "US", "Temecula Valley Winegrowers Association member wineries")}
SOURCES.update(MORE31)


# Wisconsin Cheese (Dairy Farmers of Wisconsin, wisconsincheese.com) cheese company directory. The public
# /our-cheese/our-makers page links every company profile (/wi-cheese-companies/<id>/<slug>, about 114); each
# profile has the company name in the <h1>, the headquarters address ("<town>, WI <zip>") and the company's own
# site as the "Visit Website" link. Cheese makers are a food category the TTB and wine-region routes do not
# reach. robots.txt allows the pages for * (only /account/, /admin/, /cmspages/ and *.axd are disallowed), no
# crawl-delay, no llms.txt / ai.txt, no Content-Signal, pages are indexable (checked 2027-01-02). One request
# every 2 s; progress is saved after each page. Emails come from the company's own site.
# Checked first the same day and left: picktnproducts.org (Coveo JS search, pages noindex),
# members.somethingspecialwi.com (403), search.gotexan.org (Blazor app, no HTML list), wholegrainscouncil.org
# (list only through a nonce-gated admin-ajax call), craftmalting.com (members-only), greattasteawards.co.uk /
# gff.co.uk (Cloudflare challenge), cacheeseguild.org and nyscheeseguild.org (403), ifanca.org (403),
# louisianamade.com (parked domain).
WI_CHEESE = "https://www.wisconsincheese.com"


def wi_cheese_members(page):
    return sorted(set(WI_CHEESE + x for x in re.findall(r'href="(/wi-cheese-companies/\d+/[^"]+)"', page)))


def wi_cheese_entry(page, src):
    n = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S)
    info = re.search(r'<div class="information">(.*?)</div>\s*</div>', page, re.S)
    block = info.group(1) if info else page
    m = re.search(r'<a href="(https?://[^"]+)"[^>]*>\s*<span[^>]*>\s*Visit Website', block) or \
        re.search(r'<a href="(https?://[^"]+)"[^>]*>\s*SEE ALL CHEESES', page)
    if not n or not m or SOCIAL.search(m.group(1)) or "wisconsincheese" in m.group(1) or not ub.domain(m.group(1)):
        return None
    town = re.search(r"<div>\s*([A-Za-z .'-]+?),\s*WI\b", block)
    root = re.match(r"https?://[^/?#]+", m.group(1)).group(0).lower() + "/"
    return {"name": text(n.group(1)), "website": root, "city": town.group(1).strip() if town else "",
            "country": "US", "src": src}


def wi_cheese(progress=None):
    progress = progress or os.path.join(DIR, "wi_cheese_progress.json")
    st = json.load(open(progress)) if os.path.exists(progress) else {"urls": [], "done": {}}

    def save():
        os.makedirs(os.path.dirname(progress), exist_ok=True)
        json.dump(st, open(progress, "w"))
    if not st["urls"]:
        page = _try(lambda: fetch(WI_CHEESE + "/our-cheese/our-makers", delay=2))
        if not page:  # listing failed: nothing saved, the next run tries again
            return []
        st["urls"] = wi_cheese_members(page)
        save()
    for u in st["urls"]:
        if u not in st["done"]:
            page = _try(lambda: fetch(u, delay=2))
            if page:
                st["done"][u] = wi_cheese_entry(page, u)
                save()
    out = {}
    for u in st["urls"]:
        e = st["done"].get(u)
        if e:
            out.setdefault(ub.domain(e["website"]), e)
    return list(out.values())


MORE32 = {"wi_cheese": (wi_cheese, "US", "Wisconsin Cheese (Dairy Farmers of Wisconsin) cheese company directory")}
SOURCES.update(MORE32)


# State cheese guild cheesemaker directories (Oregon and Pennsylvania). Oregon Cheese Guild
# (oregoncheeseguild.org/cheesemakers/) links each cheese-trail profile (/cheesetrail/<slug>/, about 22); each
# profile has the name in <h1 class="cheesetrail_title"> and a "Visit website" link plus FoodEstablishment JSON-LD
# with the maker's own url and town. Pennsylvania Cheese Guild (pacheeseguild.org/cheesemakers-directory/) links
# /cheesemaker/<slug>/ profiles (about 27) with the name in the <h1>, a "Website" <dd> link and the address
# ("<town>, PA <zip>"). Cheese makers outside Wisconsin/Vermont/Maine/Ireland are not reached by earlier routes.
# robots.txt: oregoncheeseguild.org disallows only calendar/exporter paths for *, pacheeseguild.org only
# /wp-admin/; neither names ClaudeBot or anthropic-ai, no crawl-delay, no llms.txt / ai.txt (404), no
# Content-Signal headers (checked 2027-01-02). One request every 2 s; progress saved after each page.
# Checked first the same day and left: finechocolateindustry.org (member directory behind login),
# nysmaple.com/producers (list only through FacetWP ajax refresh), mainemapleproducers.com member directory
# (no producer links in the HTML, about 2 on the buy page), ohiomapleproducers.com (members only on a batchgeo
# map), michiganmaple.org (no public producer directory).
OR_CHEESE = "https://oregoncheeseguild.org"
PA_CHEESE = "https://pacheeseguild.org"


def state_cheese_members(page, base):
    rx = r'href="(%s/(?:cheesetrail|cheesemaker)/[a-z0-9-]+/)"' % re.escape(base)
    return sorted(set(re.findall(rx, page)))


def state_cheese_entry(page, src):
    if "/cheesetrail/" in src:
        n = re.search(r'<h1 class="cheesetrail_title">(.*?)</h1>', page, re.S) or re.search(r"<h1[^>]*>(.*?)</h1>",
                                                                                           page, re.S)
        m = re.search(r"<a href=['\"](https?://[^'\"]+)['\"][^>]*>\s*Visit website", page, re.I) or \
            re.search(r'"url":\s*"(https?://[^"]+)"', page.split('"FoodEstablishment"', 1)[-1]
                      if '"FoodEstablishment"' in page else "")
        town = re.search(r'"addressLocality":\s*"([^"]+)"', page) or re.search(r"\n\s*([A-Za-z .'-]+?),\s*OR \d{5}",
                                                                              page)
    else:
        n = re.search(r"<h1[^>]*>(.*?)(?:</h1>|<)", page, re.S)
        m = re.search(r"<h3>\s*Website\s*</h3>\s*</dt>\s*<dd>\s*<a href=\"(https?://[^\"]+)\"", page)
        town = re.search(r"([A-Za-z .'-]+?),\s*PA \d{5}", page)
    if not n or not m:
        return None
    site = m.group(1)
    if SOCIAL.search(site) or "cheeseguild" in site or not ub.domain(site):
        return None
    root = re.match(r"https?://[^/?#]+", site).group(0).lower() + "/"
    return {"name": text(n.group(1)), "website": root, "city": town.group(1).strip() if town else "",
            "country": "US", "src": src}


def state_cheese(progress=None):
    progress = progress or os.path.join(DIR, "state_cheese_progress.json")
    st = json.load(open(progress)) if os.path.exists(progress) else {"urls": [], "done": {}, "listed": []}

    def save():
        os.makedirs(os.path.dirname(progress), exist_ok=True)
        json.dump(st, open(progress, "w"))
    for base, path in ((OR_CHEESE, "/cheesemakers/"), (PA_CHEESE, "/cheesemakers-directory/")):
        if base in st.get("listed", []):
            continue
        page = _try(lambda: fetch(base + path, delay=2))
        if page:  # a failed listing is not saved, the next run tries it again
            st["urls"] = sorted(set(st["urls"]) | set(state_cheese_members(page, base)))
            st.setdefault("listed", []).append(base)
            save()
    for u in st["urls"]:
        if u not in st["done"]:
            page = _try(lambda: fetch(u, delay=2))
            if page:
                st["done"][u] = state_cheese_entry(page, u)
                save()
    out = {}
    for u in st["urls"]:
        e = st["done"].get(u)
        if e:
            out.setdefault(ub.domain(e["website"]), e)
    return list(out.values())


MORE33 = {"state_cheese": (state_cheese, "US", "Oregon and Pennsylvania Cheese Guild cheesemaker directories")}
SOURCES.update(MORE33)


# Cheesemaker member directories: the Specialist Cheesemakers Association (UK) and the Connecticut Cheese Guild.
# specialistcheesemakers.co.uk/membership/member-directory is a server-rendered page (32 pages of cards) that also
# carries the whole directory (about 246 members) in one inline <script type="application/json" id="members_json">
# block, with title, membership_type (Cheesemaker / Retailer / Wholesaler / Supplier, "(Irish Member)", "(NonUK)"),
# website and postal_address (ending in the ISO country code). One page fetch is enough; only members with a
# Cheesemaker type and a website are kept (about 145; retailers, wholesalers and suppliers are left out).
# cheeseguild.cahnr.uconn.edu/cheese-makers-directory/ links /cheese-makers-directory/<slug>/ profiles (about 12)
# with the name in <h1 class="entry-title">, a "<br>TOWN, CT 06xxx" address and the maker's own site as a link.
# UK and Irish cheesemakers are not reached by earlier GTM routes (ie_cheese covers the Cais Irish list only).
# robots.txt: specialistcheesemakers.co.uk "User-agent: * / Disallow:" (nothing disallowed), cheeseguild.cahnr.
# uconn.edu the same; neither names ClaudeBot or anthropic-ai, no crawl-delay, no llms.txt / ai.txt (404), no
# Content-Signal headers (checked 2027-01-02). One request every 2 s. The directory's own email_address field is
# not used: emails come only from each maker's own site, as on every program route.
# Checked first the same day and left: southerncheese.com (Southern Cheesemakers' Guild; robots.txt names an
# LLM-Policy file, llms.txt and ai.txt published), washingtoncheese.org (not the guild: a generic where-to-buy
# page, no member list), michigancheeseanddairyguild.org, coloradocheesemakers.org, nhcheesemakers.org,
# ontariocheese.org (no such host), Michigan Cheese and Dairy Guild (no public member directory found).
# Run 2027-01-02 (round 437): the Connecticut listing reset the connection during the run, so per the
# dropped-connection rule it was left out of the cached member list (cheese_makers.json holds the 144 SCA rows);
# round 437 is SCA only.
# 2027-01-02 later: the guild answered cleanly (robots.txt unchanged), its 12 profiles were fetched (UConn Creamery
# dropped: uconn.edu site; Arethusa Farm Dairy's link is an Outlook safelink, unwrapped) and round 439 added 1 row.
SCA_CHEESE = "https://specialistcheesemakers.co.uk/membership/member-directory"
CT_CHEESE = "https://cheeseguild.cahnr.uconn.edu"
SCA_CC = {"GB": "UK", "GG": "UK", "JE": "UK", "IM": "UK"}
UK_POSTCODE = re.compile(r"^[A-Z]{1,2}[0-9][A-Z0-9]? ?[0-9][A-Z]{2}$", re.I)


def sca_rows(page, src=SCA_CHEESE):
    m = re.search(r'<script type="application/json" id="members_json">(.*?)</script>', page, re.S)
    if not m:
        return []
    try:
        data = json.loads(m.group(1))
    except ValueError:
        return []
    out = []
    for x in data:
        kinds = x.get("membership_type") or []
        site = (x.get("website") or "").strip()
        if not any(str(k).startswith("Cheesemaker") for k in kinds) or not site:
            continue
        if not site.startswith("http"):
            site = "http://" + site
        if SOCIAL.search(site) or "specialistcheesemakers" in site or not ub.domain(site):
            continue
        parts = [p.strip() for p in (x.get("postal_address") or "").split(",") if p.strip()]
        cc = parts[-1].upper() if parts and re.fullmatch(r"[A-Za-z]{2}", parts[-1]) else ""
        pc = [i for i, p in enumerate(parts) if UK_POSTCODE.match(p)]
        city = parts[pc[0] - 2] if pc and pc[0] >= 2 else ""
        root = re.match(r"https?://[^/?#]+", site).group(0).lower() + "/"
        out.append({"name": text(x.get("title") or ""), "website": root, "city": city,
                    "country": SCA_CC.get(cc, cc or "UK"), "src": src})
    return [e for e in out if e["name"]]


def ct_cheese_members(page):
    rx = r'href="(%s/cheese-makers-directory/[a-z0-9-]+/)"' % re.escape(CT_CHEESE)
    return sorted(set(re.findall(rx, page)))


def unwrap_safelink(u):
    """An Outlook safelinks href (copied from an email) carries the real link in its url= parameter."""
    if "safelinks.protection.outlook.com" in u:
        q = urllib.parse.parse_qs(urllib.parse.urlparse(html.unescape(u)).query).get("url")
        return q[0] if q else ""
    return u


def ct_cheese_entry(page, src):
    n = re.search(r'<h1 class="entry-title">(.*?)</h1>', page, re.S)
    body = page.split('class="entry-title"', 1)[-1]
    sites = [u for u in map(unwrap_safelink, re.findall(r'<a href="(https?://[^"]+)"', body))
             if u.count("http") == 1 and not SOCIAL.search(u) and "uconn.edu" not in u and ub.domain(u)]
    if not n or not sites:
        return None
    town = re.search(r"<br\s*/?>\s*([A-Za-z .'-]+?),\s*CT\.?\s+\d{5}", body, re.I)
    root = re.match(r"https?://[^/?#]+", sites[0]).group(0).lower() + "/"
    return {"name": text(n.group(1)), "website": root,
            "city": town.group(1).strip().title() if town else "", "country": "US", "src": src}


def cheese_makers(progress=None):
    progress = progress or os.path.join(DIR, "cheese_makers_progress.json")
    st = json.load(open(progress)) if os.path.exists(progress) else {"sca": None, "urls": [], "done": {}}

    def save():
        os.makedirs(os.path.dirname(progress), exist_ok=True)
        json.dump(st, open(progress, "w"))
    if not st.get("sca"):
        page = _try(lambda: fetch(SCA_CHEESE, delay=2))
        rows = sca_rows(page) if page else []
        if rows:  # a failed listing is not saved, the next run tries again
            st["sca"] = rows
            save()
    if not st["urls"]:
        page = _try(lambda: fetch(CT_CHEESE + "/cheese-makers-directory/", delay=2))
        if page:
            st["urls"] = ct_cheese_members(page)
            save()
    for u in st["urls"]:
        if u not in st["done"]:
            page = _try(lambda: fetch(u, delay=2))
            if page:
                st["done"][u] = ct_cheese_entry(page, u)
                save()
    out = {}
    for e in (st.get("sca") or []) + [st["done"].get(u) for u in st["urls"]]:
        if e:
            out.setdefault(ub.domain(e["website"]), e)
    return list(out.values())


MORE34 = {"cheese_makers": (cheese_makers, "UK",
                            "Specialist Cheesemakers Association and Connecticut Cheese Guild cheesemaker directories")}
SOURCES.update(MORE34)


# New York State Distillers Guild producer directory (nydistilled.com "Find Our Producers", the guild's SpiritTrails
# site). /distilleries-sitemap.xml lists every /distilleries/<slug>/ profile (about 90); each profile is
# server-rendered with the name in <h1> inside <div class="place__content"> and a <div class="place__contact"> block
# holding a Google Maps link ("?q=STREET TOWN, NY 12xxx") and the distillery's own website. Craft distillers were
# reached before only through TTB permits and the Kentucky and Tennessee guilds; a 15-profile sample (2027-01-02)
# had 7 of 15 domains not yet known to any GTM or UK round.
# robots.txt: "User-agent: * / Disallow:" (Yoast block, nothing disallowed), no ClaudeBot or anthropic-ai group,
# no crawl-delay, no Content-Signal header; llms.txt is an All in One SEO site index (no use restriction), ai.txt
# 404 (checked 2027-01-02). One request every 2 s. Emails come only from each distillery's own site.
# Checked first the same day and left: oregondistillersguild.org (robots.txt Content-Signal ai-train=no and
# ClaudeBot Disallow: /), virginiaspirits.org (403), cadistillers.org (429), texasbeekeepers.org (robots.txt names
# ClaudeBot and anthropic-ai), alabamamade.com (robots.txt LLM-Policy), ontariobee.com (honey list is a third-party
# membee widget), albertabeekeepers.ca (12 honey sellers only), saskmade.ca and nhmade.com (Shopify shops, no
# brand websites), ontariocraftdistillers.com, bcdistillersguild.ca, wadistillers.org, pennsylvaniadistillers.org,
# bchpa.ca, tastepei.ca, manitobahoney.ca (proxy 502 / no answer / expired certificate).
NY_DIST = "https://nydistilled.com"


def ny_dist_members(sitemap):
    rx = r"<loc>\s*(%s/distilleries/[a-z0-9-]+/)\s*</loc>" % re.escape(NY_DIST)
    return sorted(set(re.findall(rx, sitemap)))


def ny_dist_entry(page, src):
    content = page.split('class="place__content"', 1)
    contact = page.split('class="place__contact"', 1)
    if len(content) < 2 or len(contact) < 2:
        return None
    n = re.search(r"<h1[^>]*>(.*?)</h1>", content[1], re.S)
    links = re.findall(r'<a href="(https?://[^"]+)"', contact[1].split("</div>", 1)[0])
    sites = [u for u in links if not SOCIAL.search(u) and not ASSET.search(u) and "nydistilled" not in u
             and u.count("http") == 1 and ub.domain(u)]
    if not n or not sites:
        return None
    town = ""
    for u in links:
        m = re.search(r"[?&]q=([^&]+)", html.unescape(u))
        if "maps.google" in u and m:
            # "STREET, TOWN, NY 12xxx": the town only when a comma separates it from the street
            t = re.search(r",\s*([A-Za-z .'-]+),\s*NY\.?\s+\d{5}", urllib.parse.unquote_plus(m.group(1)))
            town = t.group(1).strip() if t else ""
    root = re.match(r"https?://[^/?#]+", sites[0]).group(0).lower() + "/"
    return {"name": text(n.group(1)), "website": root, "city": town, "country": "US", "src": src}


def ny_distillers(progress=None):
    progress = progress or os.path.join(DIR, "ny_distillers_progress.json")
    st = json.load(open(progress)) if os.path.exists(progress) else {"urls": [], "done": {}}

    def save():
        os.makedirs(os.path.dirname(progress), exist_ok=True)
        json.dump(st, open(progress, "w"))
    if not st["urls"]:
        sm = _try(lambda: fetch(NY_DIST + "/distilleries-sitemap.xml", delay=2))
        if sm:
            st["urls"] = ny_dist_members(sm)
            save()
    for u in st["urls"]:
        if u not in st["done"]:
            page = _try(lambda: fetch(u, delay=2))
            if page:
                st["done"][u] = ny_dist_entry(page, u)
                save()
    out = {}
    for u in st["urls"]:
        e = st["done"].get(u)
        if e:
            out.setdefault(ub.domain(e["website"]), e)
    return list(out.values())


MORE35 = {"ny_distillers": (ny_distillers, "US", "New York State Distillers Guild producer directory (nydistilled.com)")}
SOURCES.update(MORE35)


# DISCUS (Distilled Spirits Council of the United States) Craft Members page, distilledspirits.org/craft-members/:
# one server-rendered WordPress page, each member a <div class="company-logo"> holding a logo link to the member's
# own website (no name text, so the name comes from the domain, as in domains_on). About 150 small and mid-size
# distilleries and spirits brands; 89 of 152 domains were not yet known to any GTM or UK round (checked
# 2027-01-02). robots.txt: "User-agent: *" disallows only /wp-admin/ and one hand-sanitizer opt-out page, no
# ClaudeBot or anthropic-ai group, no crawl-delay, no Content-Signal header; llms.txt and ai.txt 404 (checked
# 2027-01-02). One page, one request. The Partner Members page (suppliers) is not used. Emails come only from
# each member's own site.
# Checked first the same day and left (state distillers guilds): missouricraftdistillersguild.com (HTML member
# list, but the run's fetch got 429 Too Many Requests), coloradodistillers.org (no member list; the spirits
# trail is a third-party app), texasdistilledspirits.org and danc.wildapricot.org (NC) (Wild Apricot, members
# load from a JS directory widget), michigancraftdistillers.com (no member directory), montanadistillersguild.com
# and indianadistillersguild.com (robots.txt LLM-Policy), distilling.com (ADI, robots.txt disallows ClaudeBot
# and anthropic-ai), mainedistillersguild.org (proxy 502), marylanddistillers.org (hosting account suspended),
# georgiadistillers.org and illinoisdistillers.org (no answer).
DISCUS_CRAFT = "https://distilledspirits.org/craft-members/"


def discus_members(page, src):
    """<div class="company-logo"><a href=SITE> blocks -> one row per domain, site root only."""
    out = {}
    for u in re.findall(r'<div class="company-logo">\s*<a[^>]*\bhref="(https?://[^"]+)"', page):
        if SOCIAL.search(u) or ASSET.search(u) or "distilledspirits.org" in u:
            continue
        root = re.match(r"https?://[^/?#]+", u).group(0).lower() + "/"
        d = ub.domain(root)
        if d:
            out.setdefault(d, {"name": d.split(".")[0].replace("-", " ").title(), "website": root, "city": "",
                               "country": "US", "src": src})
    return list(out.values())


MORE36 = {"discus_craft": (lambda: discus_members(fetch(DISCUS_CRAFT, delay=2), DISCUS_CRAFT), "US",
                           "DISCUS Craft Members (distilledspirits.org)")}
SOURCES.update(MORE36)


# Michigan Brewers Guild brewery map, mibeer.com/breweries: one server-rendered DNN page whose hidden
# <div id="LocationsArray"> holds every member brewery as a JS-style literal (Name, Address, City, State, PostalCode,
# WebsiteLink, PhoneNumber, LatLng), HTML-escaped. 239 breweries, 228 with a WebsiteLink (checked 2027-01-02).
# The links are stored with the slash after the host lost ("www.aberrantales.comhome", "arborbrewing.combrewery/"),
# so the host is cut at the first known TLD and only the site root is kept; Facebook and other social links are
# dropped. The first US state craft-brewers guild list: beer was reached before only through the retired Open
# Brewery DB, TTB permits and non-US trails. robots.txt: "User-agent: *" disallows only /pdfs/members and /MiBrew/,
# no ClaudeBot or anthropic-ai group, no crawl-delay, no Content-Signal or LLM-Policy header; llms.txt and ai.txt
# 404 (checked 2027-01-02). One page, one request. Emails come only from each brewery's own site.
# Checked first the same day and left: ohiocraftbeer.org (robots.txt disallows ClaudeBot and anthropic-ai),
# vermontbrewers.com and virginiacraftbrewers.org (403), cabrewers.org and pabrewersguild.org (proxy 502),
# coloradobeer.org (members/breweries page carries no brewery website links in its HTML).
MI_BEER = "https://www.mibeer.com/breweries"
MI_HOST = re.compile(r"^(?:https?://)?([a-z0-9][a-z0-9.-]*?\.(?:com|net|org|us|beer|biz|info|pub|co|bar|ca))"
                     r"(?=[/#?:]|$|[a-z0-9])", re.I)


def mi_site(raw):
    """Stored WebsiteLink -> https://host/ root, or "" when missing or social."""
    raw = html.unescape(raw or "").strip().lower()
    m = MI_HOST.match(raw)
    if not m or SOCIAL.search(m.group(1)) or ASSET.search(m.group(1)):
        return ""
    return "https://" + m.group(1) + "/"


def mi_beer_rows(page, src=MI_BEER):
    arr = page.split('id="LocationsArray"', 1)
    if len(arr) < 2:
        return []
    arr = html.unescape(arr[1].split(">", 1)[1].split("</div>", 1)[0])
    out = {}
    for rec in re.findall(r"\{'Name':(.*?)'LatLng'", arr, re.S):
        f = dict((k, v.strip()) for k, v in re.findall(r"'?(\w+)'?:\s*'(.*?)'\s*,", "'Name':" + rec, re.S))
        site = mi_site(f.get("WebsiteLink"))
        d = ub.domain(site) if site else ""
        if d and f.get("Name"):
            out.setdefault(d, {"name": f["Name"].strip(), "website": site, "city": f.get("City", ""),
                               "country": "US", "src": src})
    return list(out.values())


MORE37 = {"mi_beer": (lambda: mi_beer_rows(fetch(MI_BEER, delay=2)), "US",
                      "Michigan Brewers Guild member breweries (mibeer.com)")}
SOURCES.update(MORE37)


# Robots audit 2026-12-30: these listing sources disallow us in robots.txt and are retired. Their cached member
# lists are not crawled again; rows already written are kept (counts as of the audit).
RETIRED = {
    "minnesota": "minnesotagrown.com robots.txt disallows / for ClaudeBot and anthropic-ai (42 rows)",
    "vermont": "vermontfresh.net robots.txt disallows / for ClaudeBot and anthropic-ai (0 rows)",
    "canada_brand": "marque-canada-brand.agriculture.canada.ca robots.txt disallows /*?page= for * (52 rows)",
    "bird_friendly": "nationalzoo.si.edu robots.txt disallows /migratory-birds/buy-bird-friendly-coffee-online? "
                     "for * (6 rows)",
}
for _k in RETIRED:
    SOURCES.pop(_k, None)


NOT_MEMBER = re.compile(r"farmers'? ?market|market\b|flower|florist|nursery|seeds?\b|soil|school|university|"
                        r"college|church|association|council|county|city of|extension|\bcbd\b|hemp|\bpets?\b|\bdogs?\b|"
                        r"compost|apothecary|\bspa\b|woodwork|distribution|alliance|grocery|stores?\b|energy|labs?\b|"
                        r"extracts?|botanicals|medic", re.I)


def check(e):
    site = e["website"]
    if SOCIAL.search(site) or not site.startswith("http") or NOT_MEMBER.search(e["name"]) or \
            re.search(r"\.(gov|edu|org|us)(/|$)", site.split("?")[0]):
        return e, None
    try:
        final, page = http.get(site, timeout=15)
    except Exception:  # noqa: BLE001
        return e, None
    summ = gtm_wdc.page_summary(page)
    if emails.is_aggregator(final) or gtm_wdc.NOT_FOOD_PAGE.search(summ) or gtm_wdc.VENUE.search(summ) or \
            gtm_wdc.NOT_BRAND2.search(e["name"] + " " + summ) or gtm_wdc.RETAIL.search(summ):
        return e, None
    if not uk_ipo.food_site(summ + " " + emails.visible_text(page), ub.domain(final).split(".")[0]):
        return e, None
    rec = ub.crawl(final)
    return e, (rec if rec and rec["status"] == "ok" else None)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True, choices=sorted(SOURCES))
    ap.add_argument("--workers", type=int, default=16)
    a = ap.parse_args()
    os.makedirs(DIR, exist_ok=True)
    loader, country, label = SOURCES[a.source]
    cache = os.path.join(DIR, f"{a.source}.json")
    entries = json.load(open(cache)) if os.path.exists(cache) else loader()
    json.dump(entries, open(cache, "w"))
    gh.log(f"Program route ({a.source}): {len(entries)} members with a website")
    mx = validate.MXChecker(os.path.join(ub.CACHE, "mx.jsonl"))
    g_em, g_dom = gh.known()
    u_em, u_dom = ub.known()
    em_known, dom_known = g_em | u_em, g_dom | u_dom
    batch, stats = [], {"listed": len(entries), "ok": 0, "new": 0}
    with cf.ThreadPoolExecutor(a.workers) as ex:
        for e, rec in completed(ex, check, entries, a.workers * 2, time.time() + 6 * 3600):
            if not rec:
                continue
            stats["ok"] += 1
            d = ub.domain(rec["final"])
            if d in dom_known:
                continue
            src = {}
            for em, purl in rec["found"]:
                src.setdefault(emails.clean(em) or "", purl)
            good = [x for x in src if x and (x.split("@")[1] == d or x.split("@")[1].endswith("." + d))
                    and not emails.NO_OUTREACH.search(x) and not gh.HR.search(x) and x not in em_known
                    and not gh.PLACEHOLDER.search(x)]
            good = [x for x in sorted(dict.fromkeys(good), key=ub.rank) if mx.check(x) == "valid"]
            if not good:
                continue
            em_known.update(good)
            dom_known.add(d)
            stats["new"] += 1
            batch.append({"name": e["name"], "email": good[0], "website": rec["final"].split("?")[0].split("#")[0],
                          "city": e.get("city", ""), "country": e.get("country", country), "category": "food producer",
                          "contact_name": "", "role": "", "hook": "", "source": src.get(good[0], rec["final"]),
                          "instagram": "", "kind": "brand", "hook_url": "",
                          "found_via": f"{label} ({e['src']}); website listed by the program; email on own site",
                          "mx": "ok", "verified_date": datetime.date.today().isoformat()})
            if len(batch) >= 100:
                gh.write_round(batch, label)
                batch = []
    if batch:
        gh.write_round(batch, label)
    gh.log(f"Program route done ({a.source}): {stats}")


if __name__ == "__main__":
    main()
