"""Harvest public local directories (chambers of commerce, visitor bureaus, food blogs) for the Columbus sweep.

Research only: pages are read, nothing is submitted. Each source is crawled within its own site, limited to
listing/detail paths, and every page yields (title, outbound websites, phones, mailto emails). The sweep then
matches these to its venues by phone, or by a website whose domain names the venue.
"""
import concurrent.futures as cf
import html
import json
import os
import re
import sys
import urllib.parse

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from londonfood import http  # noqa: E402

CACHE = os.path.expanduser("~/.foodcontacts-cache/columbus/sources")


def town_words():
    p = os.path.join(os.path.dirname(CACHE), "towns_done.json")
    towns = json.load(open(p)) if os.path.exists(p) else []
    return [t for t in towns if not t.startswith("Rest of")]


TOWNS = town_words()


# name: (seed urls, path regex for pages to follow, max pages)
SOURCES = {
    "dublinchamber": (["https://www.dublinchamber.org/restaurants"], r"^/restaurants", 5),
    "explorelc": ([f"https://explorelc.org/directory?page={i}" for i in range(1, 40)] +
                  ["https://explorelc.org/guide/eat-local"], r"^/directory/[^/?]+/?$", 1500),
    "visitzanesville": (["https://www.visitzanesville.com/Explore/Dining/"],
                        r"^/Explore/(Locations/\d+/Where-To-Eat|Dining|Listing|Business)", 600),
    "buckeyelake": (["https://escapetobuckeyelake.com/where-to-eat-drink/"],
                    r"^/(where-to-eat-drink|directory)/", 500),
    "fairfield": (["https://visitfairfieldcounty.org/listings/category/restaurants/",
                   "https://visitfairfieldcounty.org/listings/category/dining/",
                   "https://visitfairfieldcounty.org/eat-drink/"], r"^/(listings|eat|dining)", 900),
    "perry": (["https://discoverperrycounty.com/maps-more/activities-dining-lodging-map/",
               "https://discoverperrycounty.com/directory/"], r"^/directory/", 500),
    "delaware": (["https://www.visitdelohio.com/destinations/local-eats/"], r"^/(destinations|listing|directory|business|eat)", 600),
    "knox": (["https://www.visitknoxohio.org/eat-drink"], r"^/(eat-drink|listing|business|directory)", 800),
    "dublin": (["https://www.visitdublinohio.com/restaurants/"], r"^/(restaurants|listing)/", 900),
    "westerville": (["https://www.visitwesterville.org/eat/"], r"^/(eat|listing|business|directory)/", 800),
    "greene": (["https://www.greenecountyohio.org/restaurants/"], r"^/(restaurants|listing)/", 900),
    "hocking": (["https://www.hockinghills.com/dining.html"], r"^/(dining|members/)", 600),
    "columbusfoodadventures": (["https://columbusfoodadventures.com/sitemap.xml",
                                "https://columbusfoodadventures.com/"], r"^/(\d{4}/|[a-z0-9-]+/?$)", 2500),
    "columbusnavigator": (["https://www.columbusnavigator.com/sitemap.xml",
                           "https://www.columbusnavigator.com/new-restaurants-columbus/"], r"^/[a-z0-9-]+/?$", 2500),
    "ohiotraveler": (["https://www.ohiotraveler.com/restaurants-eateries/", "https://www.ohiotraveler.com/sitemap.xml"],
                     r"^/[a-z0-9-]+/?$", 2500),
    "thelocalmagazine": (["https://thelocalmagazine.com/sitemap.xml", "https://thelocalmagazine.com/"],
                         r"^/[a-z0-9-]+/?$|^/\d{4}/", 1500),
    "foodtruckfest": (["https://columbusfoodtruckfest.com/eat"], r"^/eat", 50),
    "614now": (["https://614now.com/sitemap.xml"], r"^/\d{4}/(food|eat|drink|stock-barrel|restaurants)", 2500),
    "eatlocalohio": (["https://eatlocalohio.com/sitemap.xml", "https://eatlocalohio.com/"], r"^/[a-z0-9-]+/?", 2500),
    "cbusfoodauthority": (["https://cbusfoodauthority.com/blog?category=Restaurant%20Reviews",
                           "https://cbusfoodauthority.com/sitemap.xml"], r"^/blog", 800),
    "areyoukitchenme": (["https://areyoukitchenme.com/sitemap.xml", "https://areyoukitchenme.com/"], r"^/[a-z0-9-]+/?", 1500),
    "mountvernonnews": (["https://mountvernonnews.com/directory"], r"^/directory", 1500),
    "worthingtonfm": (["https://www.worthingtonfarmersmarket.com/blog"], r"^/blog", 600),
    "streetfoodfinder": ([f"https://streetfoodfinder.com/c/oh/{t}?tab=vendors" for t in (
        "bexley", "dublin", "gahanna", "grove-city", "groveport", "hilliard", "westerville", "worthington",
        "delaware", "newark", "lancaster", "pickerington", "reynoldsburg", "upper-arlington", "powell",
        "new-albany", "marysville", "lewis-center", "canal-winchester", "whitehall", "sunbury")],
        r"^/(c/oh/|[A-Za-z0-9_-]+$)", 1500),
    "roaminghunger": (["https://roaminghunger.com/food-trucks/columbus-oh/"], r"^/[a-z0-9-]+/$", 400),
    "marysvillejt": (["https://www.marysvillejt.com/category/favorite-fare/"],
                     r"^/(category/favorite-fare|\d{4}/\d\d/\d\d/)", 800),
    "allmenus": ([f"https://www.allmenus.com/oh/{re.sub(r'[^a-z0-9]+', '-', t.lower()).strip('-')}/-/" for t in TOWNS],
                 r"^/oh/[a-z0-9-]+/(-/|\d+-[^/]+/menu/$)", 6000),
    "breakfastwithnick": (["https://breakfastwithnick.com/lickingcounty/", "https://breakfastwithnick.com/sitemap.xml"],
                          r"^/(\d{4}/\d\d/\d\d/|[a-z-]+county/|category/)", 2500),
}

SKIP_EXT = re.compile(r"facebook|twitter|x\.com|instagram|linkedin|google|goo\.gl|g\.page|youtube|pinterest|tiktok|"
                      r"apple\.com|cdn|fonts|jquery|gravatar|wp\.com|typekit|simpleview|ohio\.org|tripadvisor|yelp|"
                      r"opentable|doordash|ubereats|grubhub|issuu|bing\.com|mapquest|waze|addtoany|sharethis|"
                      r"wordpress\.org|w3\.org|schema\.org|cloudflare|jsdelivr|unpkg|amazon|bit\.ly|vimeo", re.I)
PHONE_RX = re.compile(r"\(?\b(\d{3})\)?[-. ]?(\d{3})[-. ](\d{4})\b")
MAIL_RX = re.compile(r"mailto:([^\"'?>\s]+)", re.I)
SKIP_PATH = re.compile(r"\.(jpg|jpeg|png|gif|pdf|svg|webp|css|js|ico|mp4|zip)(\?|$)|/wp-json|/feed|/tag/|/author/|"
                       r"/page/\d+/\?|replytocom|#", re.I)


def title_of(t):
    for rx in (r"<h1[^>]*>(.*?)</h1>", r'<meta[^>]+property="og:title"[^>]+content="([^"]+)"', r"<title>(.*?)</title>"):
        m = re.search(rx, t, re.I | re.S)
        if m:
            s = html.unescape(re.sub(r"<[^>]+>", " ", m.group(1)))
            return re.sub(r"\s+", " ", s).strip()[:150]
    return ""


IG_LINK = re.compile(r"instagram\.com/([A-Za-z0-9._]{2,30})/?(?:[\"'?#]|$)", re.I)
IG_NOT = {"p", "reel", "reels", "explore", "accounts", "stories", "tv", "about", "developer", "legal", "direct"}




def page_record(url, t):
    host = urllib.parse.urlparse(url).netloc.lower().removeprefix("www.")
    base = host.split(".")[-2] if "." in host else host
    links = set(html.unescape(x) for x in re.findall(r'href=["\']([^"\'#]+)', t))
    ext = sorted({l for l in links if l.startswith("http") and base not in urllib.parse.urlparse(l).netloc
                  and not SKIP_EXT.search(l) and not l.startswith(("http://tel:", "http://mailto:"))})
    phones = sorted({"".join(m) for m in PHONE_RX.findall(re.sub(r"<[^>]+>", " ", t))})
    mails = sorted({urllib.parse.unquote(m).strip().lower() for m in MAIL_RX.findall(t)})
    ig = sorted({h.lower().rstrip(".") for h in IG_LINK.findall(t)} - IG_NOT)
    text = re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(script|style).*?</\1>", " ", t))
    towns = [w for w in TOWNS if re.search(r"\b" + re.escape(w) + r"\b", text)]
    return {"url": url, "title": title_of(t), "ext": ext[:40], "phones": phones[:20], "mails": mails[:10],
            "ig": ig[:40], "towns": towns}


def crawl(name, seeds, path_rx, max_pages, workers=8):
    os.makedirs(CACHE, exist_ok=True)
    out_path = os.path.join(CACHE, f"{name}.jsonl")
    if os.path.exists(out_path):
        return [json.loads(l) for l in open(out_path)]
    prx = re.compile(path_rx)
    seen, queue, recs = set(seeds), list(seeds), []
    host0 = urllib.parse.urlparse(seeds[0]).netloc

    def fetch(u):
        try:
            f, t = http.get(u, timeout=25)
            return u, f, t
        except Exception:
            return u, None, None

    with cf.ThreadPoolExecutor(workers) as ex:
        while queue and len(recs) < max_pages:
            batch, queue = queue[:workers * 4], queue[workers * 4:]
            for u, f, t in ex.map(fetch, batch):
                if not t:
                    continue
                recs.append(page_record(f, t))
                locs = re.findall(r"<loc>([^<]+)</loc>", t) if u.endswith(".xml") else []
                for l in locs + re.findall(r'href=["\']([^"\'#]+)', t):
                    l = urllib.parse.urljoin(f, html.unescape(l.strip()))
                    p = urllib.parse.urlparse(l)
                    if p.netloc.removeprefix("www.") != host0.removeprefix("www.") or SKIP_PATH.search(l):
                        continue
                    if not (prx.search(p.path) or (l.endswith(".xml") and "sitemap" in l)):
                        continue
                    l = p._replace(fragment="").geturl()
                    if l not in seen:
                        seen.add(l)
                        queue.append(l)
    with open(out_path, "w") as fh:
        for r in recs:
            fh.write(json.dumps(r) + "\n")
    return recs


def main(names=None):
    total = {}
    with cf.ThreadPoolExecutor(6) as ex:
        futs = {ex.submit(crawl, n, *SOURCES[n]): n for n in (names or SOURCES)}
        for fu in cf.as_completed(futs):
            n = futs[fu]
            try:
                recs = fu.result()
            except Exception as e:  # one bad source never stops the rest
                print(f"{n}: failed {e}", flush=True)
                continue
            total[n] = len(recs)
            print(f"{n}: {len(recs)} pages, {sum(len(r['ext']) for r in recs)} outbound links, "
                  f"{sum(len(r['phones']) for r in recs)} phones, {sum(len(r['mails']) for r in recs)} emails",
                  flush=True)
    return total


if __name__ == "__main__":
    main(sys.argv[1:] or None)
