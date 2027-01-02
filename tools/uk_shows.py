"""UK route 25: food show exhibitor lists that publish each exhibitor's own website.

Sources (public HTML, robots.txt allows; no bot checks):
  ludlow      Ludlow Food Festival exhibitors and vendors (one page, website per card)
  lcf         London Coffee Festival exhibitors (detail pages carry "Visit website")
  cakebake    Cake & Bake Show exhibitors (same platform)
  sfff        Speciality & Fine Food Fair / Pub Show shared exhibitor pool (gap filling only)
  (MORE)      Scottish Craft Butchers, Food NI, British Distillers Alliance, Dumfries & Galloway, Made in
              Gloucestershire, Scottish Wholesale Association, Arran, Central South expo, Burghley, Forth Valley,
              Welsh Perry & Cider Society, Bramham food hall, Honey Association
  investni    Invest NI Northern Ireland food and drink supplier guide 2026 (PDF: name, published email, website)
  dorset      Dorset Food & Drink food, drinks and farm listings (sitemaps -> profile -> website)
  happerley   Happerley provenance network brand and producer members (search pages -> profile -> website)
  qguild      Q Guild butcher and corporate members (member sitemaps -> profile -> website)
  foodmatterslive  Food Matters Live exhibitor brand sitemap (detail page -> "Visit website")
  sfff_sitemap, caffe_culture, lcf_sitemap
              asp.events exhibitor sitemaps: Speciality & Fine Food Fair (full pool), Caffe Culture Show, London
              Coffee Festival (sitemap -> detail page -> "Visit website")

The listed website is crawled live; a row ships only when the homepage reads as food or drink, a page shows a UK
address or +44 phone, and the email is on that domain (MX-checked, deduped against the UK list and suppression).
Research only: nothing is sent or submitted.
"""
import argparse
import concurrent.futures as cf
import datetime
import html
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import gtm_programs as gp  # noqa: E402
import gtm_ttb  # noqa: E402
import gtm_wdc  # noqa: E402
import uk_brands as ub  # noqa: E402
import uk_cc  # noqa: E402
import uk_ipo  # noqa: E402
from uk_namelist import UK_SIGNAL, fetch  # noqa: E402
from londonfood import emails, http, validate  # noqa: E402

DIR = os.path.join(ub.CACHE, "shows")
WEB = re.compile(r'aria-label="Visit website"[^>]*href="([^"]+)"|href="([^"]+)"[^>]*aria-label="Visit website"')
SOCIAL = re.compile(r"facebook|instagram|twitter|x\.com|linkedin|tiktok|youtube|linktr", re.I)
# 2026-12-30: trade shows also list suppliers to the trade (packaging, cups, software, instruments); their page title
# says so. Equipment for kitchens and coffee bars (machines, ovens, roasters) stays: kitchen brands are in scope.
SUPPLIER_TITLE = re.compile(r"packaging|\b(?:paper|printed|pet|disposable|takeaway) cups?\b|technolog|software|\bepos\b|\btill\b|payment|uniform|signage|"
                            r"furniture|cleaning|hygiene|logistic|recruit|consult|insurance|finance|printing", re.I)


def asp_events(base, pages, per_page_hint=""):
    """asp.events list pages -> detail pages -> 'Visit website' link."""
    slugs = []
    for p in range(1, pages + 1):
        try:
            page = fetch(f"{base}/exhibitors?page={p}")
        except Exception:  # noqa: BLE001
            break
        new = [s for s in re.findall(r"exhibitors/([a-z0-9-]+)", page) if not s.endswith("-logo")]
        new = [s for s in dict.fromkeys(new) if s not in slugs]
        if not new:
            break
        slugs += new
        time.sleep(1)
    out = []
    for s in slugs:
        try:
            page = fetch(f"{base}/exhibitors/{s}")
        except Exception:  # noqa: BLE001
            continue
        m = WEB.search(page)
        t = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S)
        name = html.unescape(re.sub(r"<[^>]+>", "", t.group(1))).strip() if t else s.replace("-", " ").title()
        if m:
            out.append({"name": name, "website": m.group(1) or m.group(2), "src": f"{base}/exhibitors/{s}"})
        time.sleep(1)
    return out


def asp_sitemap(base, skip_slugs=()):
    """asp.events shows publish every exhibitor in /__media/sitemap_exhibitors.xml (listed in the site's robots.txt
    Sitemap line); each detail page carries the exhibitor's own 'Visit website' link. Fuller than paging the list,
    which stops at the pages walked. Slugs already walked by an earlier source are skipped."""
    xml = fetch(f"{base}/__media/sitemap_exhibitors.xml")
    slugs = [s for s in dict.fromkeys(re.findall(r"<loc>\s*" + re.escape(base) + r"/exhibitors/([a-z0-9-]+)\s*</loc>", xml))
             if not s.endswith("-logo") and not re.search(r"reserved|meeting-space|stand-\d", s) and s not in skip_slugs]
    out = []
    for s in slugs:
        try:
            page = fetch(f"{base}/exhibitors/{s}")
        except Exception:  # noqa: BLE001
            continue
        m = WEB.search(page)
        t = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S)
        name = html.unescape(re.sub(r"<[^>]+>", "", t.group(1))).strip() if t else s.replace("-", " ").title()
        if m:
            out.append({"name": name, "website": html.unescape(m.group(1) or m.group(2)), "src": f"{base}/exhibitors/{s}"})
        time.sleep(1)
    return out


def asp_section_sitemaps(base, sections):
    """Same platform, other entity sitemaps (e.g. Food Matters Live publishes its exhibitors as /brand/<slug> and
    /partner/<slug>, each listed in /sitemap.xml). Detail pages carry the same 'Visit website' button."""
    out, seen = [], set()
    for sec in sections:
        try:
            xml = fetch(f"{base}/__media/sitemap_{sec}.xml")
        except Exception:  # noqa: BLE001
            continue
        for path in re.findall(r"<loc>\s*" + re.escape(base) + r"/([a-z0-9-]+/[a-z0-9-]+)\s*</loc>", xml):
            if path in seen or path.endswith("-logo"):
                continue
            seen.add(path)
            try:
                page = fetch(f"{base}/{path}")
            except Exception:  # noqa: BLE001
                continue
            m = WEB.search(page)
            t = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S)
            name = html.unescape(re.sub(r"<[^>]+>", "", t.group(1))).strip() if t else \
                path.rsplit("/", 1)[1].replace("-", " ").title()
            if m:
                out.append({"name": name, "website": html.unescape(m.group(1) or m.group(2)), "src": f"{base}/{path}"})
            time.sleep(1)
    return out


FOOD_CATEGORY = re.compile(r"food|drink|confection|chocolate|kitchen|cookware|wine|beer|spirits|\btea\b|coffee|"
                           r"artisanal|gourmet|baking|barware", re.I)


def asp_categories(page, rx=FOOD_CATEGORY):
    """Category filter ids (name="categories" checkboxes) on an asp.events /exhibitors page whose label matches rx."""
    out = {}
    for v, t in re.findall(r'name="categories" value="([0-9a-f-]+)"\s*/?>\s*<span[^>]*>([^<]+)</span>', page):
        label = re.sub(r"\s*\(\d+\)\s*$", "", html.unescape(t)).strip()
        if rx.search(label) and not re.search(r"spiritual|crystal", label, re.I):
            out.setdefault(v, label)
    return out


WEB2 = re.compile(r"""contacts__additional__website">\s*<h4[^>]*>\s*Website\s*</h4>\s*<a href=['"]([^'"]+)['"]""")


def asp_website(page):
    """The exhibitor's own site on an asp.events detail page: 'Visit website' button, else the newer template's
    'Website' contact block (Spring Fair / Autumn Fair 2027)."""
    m = WEB.search(page)
    if m:
        return html.unescape(m.group(1) or m.group(2))
    m = WEB2.search(page)
    return html.unescape(m.group(1)) if m else ""


def asp_by_category(base, rx=FOOD_CATEGORY):
    """2027-01-02: gift trade shows on asp.events (Spring Fair, Autumn Fair) list a few hundred food, drink and
    kitchen exhibitors among thousands; the list page's own category filter (?categories=<id>, allowed by
    robots.txt, which disallows only /themes/ and /sites/) gives just those. Detail page -> 'Visit website'."""
    cats = asp_categories(fetch(f"{base}/exhibitors"), rx)
    slugs = []
    for cid in cats:
        for p in range(1, 30):
            try:
                page = fetch(f"{base}/exhibitors?categories={cid}&page={p}")
            except Exception:  # noqa: BLE001
                break
            new = [s for s in dict.fromkeys(re.findall(r"exhibitors/([a-z0-9-]+)", page))
                   if not s.endswith("-logo") and s != "example-exhibitor" and s not in slugs]
            if not new:
                break
            slugs += new
            time.sleep(1)
    out = []
    for s in slugs:
        try:
            page = fetch(f"{base}/exhibitors/{s}")
        except Exception:  # noqa: BLE001
            continue
        site = asp_website(page)
        t = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S)
        name = html.unescape(re.sub(r"<[^>]+>", "", t.group(1))).strip() if t else s.replace("-", " ").title()
        if site:
            out.append({"name": name, "website": site, "src": f"{base}/exhibitors/{s}"})
        time.sleep(1)
    return out


def ludlow():
    url = "https://www.ludlowfoodfestival.co.uk/exhibitors-and-vendors"
    page = fetch(url)
    out = []
    for card in re.findall(r'<article class="card filter-item.*?</article>', page, re.S):
        t = re.search(r'<h1 class="title">(.*?)</h1>', card, re.S)
        w = re.search(r'class="portal-item-link" href="([^"]+)"', card)
        if t and w:
            site = w.group(1)
            site = "https:" + site if site.startswith("//") else site
            out.append({"name": html.unescape(re.sub(r"<[^>]+>", "", t.group(1))).strip(), "website": site,
                        "src": url})
    return out


def _profiles(urls, pick, delay=1.0):
    out = []
    for u in urls:
        try:
            page = fetch(u)
        except Exception:  # noqa: BLE001
            continue
        time.sleep(delay)
        t = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S)
        links = [h for h in pick(page) if not SOCIAL.search(h)]
        if t and links:
            out.append({"name": html.unescape(re.sub(r"<[^>]+>", "", t.group(1))).strip(), "website": links[0],
                        "src": u})
    return out


def kent():
    urls = re.findall(r"<loc>(https://www\.producedinkent\.co\.uk/producers/[^<]+)</loc>",
                      fetch("https://www.producedinkent.co.uk/sitemap_sections_9_0.xml"))
    return _profiles(urls, lambda pg: re.findall(r'<a href="(https?://[^"]+)" target="_blank" rel="noreferrer"', pg))


def hampshire():
    urls = re.findall(r"<loc>(https://hampshirefare\.co\.uk/member/[^<]+)</loc>",
                      fetch("https://hampshirefare.co.uk/wp-sitemap-posts-member-1.xml"))
    return _profiles(urls, lambda pg: re.findall(r'<a href="(https?://[^"]+)"[^>]*class="member-website-button"', pg) or
                     re.findall(r'class="member-website-button"[^>]*href="(https?://[^"]+)"', pg))


def lfm():
    page = fetch("https://www.lfm.org.uk/producers/")
    urls = ["https://www.lfm.org.uk" + u for u in dict.fromkeys(re.findall(r'href="(/producers/[a-z0-9-]+/)"', page))]
    return _profiles(urls, lambda pg: re.findall(r'class="producer-meta-link"[^>]*href="(https?://[^"]+)"', pg) or
                     re.findall(r'href="(https?://[^"]+)"[^>]*class="producer-meta-link"', pg))


def borough():
    idx = fetch("https://boroughmarket.org.uk/sitemap_index.xml")
    urls = []
    for sm in re.findall(r"<loc>([^<]+)</loc>", idx):
        if "trader" in sm:
            urls += re.findall(r"<loc>(https://boroughmarket\.org\.uk/traders/[^<]+)</loc>", fetch(sm))
    return _profiles(urls, lambda pg: [h for h in re.findall(r'href="(https?://[^"]+)"', pg)
                                      if "boroughmarket" not in h and not re.search(
                                          r"google|apple\.com|gstatic|schema|w3\.org|cookie|recaptcha", h)])


def nacm():
    url = "https://cideruk.com/meet-our-members/"
    page = fetch(url)
    out = []
    for h, name in re.findall(r'<a[^>]*href="(https?://[^"]+)"[^>]*>(.*?)</a>', page, re.S):
        if "cideruk" not in h and not SOCIAL.search(h) and not re.search(r"google|wordpress|w3\.org", h):
            out.append({"name": html.unescape(re.sub(r"<[^>]+>", "", name)).strip() or ub.domain(h), "website": h,
                        "src": url})
    return out


def freefrom():
    out = {}
    for slug in ("2008-2013-winners", "2014-2019-winners", "2020-winners", "2021-winners", "winners-past",
                 "drinks-awards", "food-awards", "christmas-awards", "easter-awards", "foodservice-awards",
                 "halloween-medallists"):
        url = f"https://freefromfoodawards.co.uk/{slug}/"
        try:
            page = fetch(url)
        except Exception:  # noqa: BLE001
            continue
        time.sleep(1)
        for h in re.findall(r'href="(https?://[^"]+)"', page):
            d = ub.domain(h)
            if "freefromfoodawards" in d or SOCIAL.search(h) or re.search(r"google|wordpress|w3\.org|gravatar", h):
                continue
            out.setdefault(d, {"name": d.split(".")[0].replace("-", " ").title(), "website": f"https://{d}/",
                               "src": url})
    return list(out.values())



WIX = r'<a href="(https?://[^"]+)" target="_blank"[^>]*class="wixui-rich-text__text"[^>]*>(.*?)</a>'


def bda():
    out = []
    for part in ("a-e", "f-j", "k-o", "p-t", "u-z"):
        out += gp.pairs("https://britishdistillersalliance.com/" + part, WIX, "", name_first=False)
    return out


def burghley():
    rx = r'<h2 class="h4">(.*?)</h2>(?:(?!<h2\s).)*?<a\s+href="([^"]+)"\s+class="website"'
    return gp.pairs("https://burghley-horse.co.uk/food-drink", rx, "") + \
        gp.pairs("https://burghley-horse.co.uk/food-drink/p2", rx, "")


SWA = r'<div class="business-name">(.*?)</div>\s*<a href="([^"]+)" class="visit-the-website-link'

MORE = {
    "scot_butchers": (lambda: gp.profiles(gp.sitemap("https://www.craftbutchers.co.uk/wpsl_stores-sitemap.xml",
                                                     r"https://www\.craftbutchers\.co\.uk/stores/[^<]+"),
                                          "craftbutchers.co.uk", pick=gp.href_after("<strong>Url</strong>")),
                      "Scottish Craft Butchers shops"),
    "food_ni": (lambda: gp.profiles(gp.listed("https://www.nigoodfood.com/producers/",
                                              r'href="(https://www\.nigoodfood\.com/producers/[a-z0-9-]+/)"'),
                                    "nigoodfood.com", pick=gp.href_after('class="members-web"')),
                "Food NI producers"),
    "bda": (bda, "British Distillers Alliance members"),
    "dg_food": (lambda: gp.profiles(gp.sitemap("https://www.dgfoodanddrink.com/post_outlets-sitemap.xml",
                                               r"https://www\.dgfoodanddrink\.com/outlet/[^<]+"),
                                    "dgfoodanddrink.com", pick=gp.href_before('class="button-link">Visit Website')),
                "Dumfries & Galloway Food & Drink outlets"),
    "glos": (lambda: gp.profiles(gp.listed("https://www.madeingloucestershire.com/member-directory/",
                                           r'href="(/member-directory/[a-z0-9-]+/)"', "https://www.madeingloucestershire.com"),
                                 "madeingloucestershire.com", pick=gp.href_after("Website:")),
             "Made in Gloucestershire members"),
    "swa": (lambda: gp.pairs("https://www.scottishwholesale.co.uk/supplier-members", SWA, "") +
            gp.pairs("https://www.scottishwholesale.co.uk/wholesale-members", SWA, ""),
            "Scottish Wholesale Association members"),
    "arran": (lambda: gp.profiles(gp.listed("https://www.arransfoodjourney.com/",
                                            r'href="(https://www\.arransfoodjourney\.com/business/[a-z0-9-]+/?)"'),
                                  "arransfoodjourney.com", pick=gp.href_before('uk-icon="icon: social;"')),
              "Arran's Food Journey businesses"),
    "bsouth": (lambda: gp.pairs("https://businesssouth.org/events/central-south-food-drink-trade-expo-exhibitors/",
                                r'<p><a href="(https?://[^"]+)">([^<]+)</a></p>', "", name_first=False),
               "Central South Food & Drink Trade Expo exhibitors"),
    "burghley": (burghley, "Burghley Horse Trials food and drink exhibitors"),
    # forth retired 2026-12-30: forthvalleyfoodanddrink.org now answers 403 (StackProtect bot block).
    "welsh_cider": (lambda: gp.pairs("https://www.welshcider.co.uk/welsh-producers", WIX, "", name_first=False),
                    "Welsh Perry & Cider Society producers"),
    "bramham": (lambda: gp.pairs("https://bramham-horse.co.uk/foodhall/",
                                 r'<td data-mtr-content="Website"[^>]*><a href="([^"]+)">([^<]+)</a>', "",
                                 name_first=False, delay=20), "Bramham Horse Trials food hall"),
    "honey": (lambda: gp.pairs("https://www.honeyassociation.com/members/",
                               r'<p class="hmd-row"><a href="([^"]+)"[^>]*>([^<]+)</a>', "", name_first=False, delay=2),
              "Honey Association members"),
}


def domain_names(rows):
    """Logo grids give generic alt text ('Coffee'); name each row after its domain instead."""
    return [dict(e, name=ub.domain(e["website"]).split(".")[0].replace("-", " ").title()) for e in rows]


def gin_awards():
    rx = r'class="winnerTitle[^"]*"\s*>\s*<a\s+href="(https?://[^"]+)"[^>]*>\s*([^<]+?)\s*</a>'
    out = []
    for path in ["winners", "finalists"] + [f"winners/winners-{y}" for y in range(2017, 2026)]:
        try:
            for e in gp.pairs("https://www.scottishginawards.com/sga/" + path, rx, "", name_first=False):
                e["name"] = re.sub(r"^\s*(GOLD|SILVER|BRONZE|WINNER|FINALIST)\s*:\s*", "", e["name"], flags=re.I)
                e["name"] = re.split(r" [–-] ", e["name"])[0].strip()
                out.append(e)
        except Exception:  # noqa: BLE001
            continue
    return list({ub.domain(e["website"]): e for e in out}.values())


def jersey():
    cats = gp.fetch("https://www.genuinejersey.com/find-producers/food-drink/")
    paths = dict.fromkeys(re.findall(r'href="(?:https://www\.genuinejersey\.com)?(/find-producers/food-drink/[a-z0-9-]+/)"', cats))
    urls = []
    for p in paths:
        for n in range(1, 6):
            try:
                pg = gp.fetch("https://www.genuinejersey.com" + p + (f"?page={n}" if n > 1 else ""))
            except Exception:  # noqa: BLE001
                break
            found = re.findall(r'href="(?:https://www\.genuinejersey\.com)?(/producers/[a-z0-9-]+/)"', pg)
            if not found or all(("https://www.genuinejersey.com" + f) in urls for f in found):
                break
            urls += ["https://www.genuinejersey.com" + f for f in found]
    return gp.profiles(list(dict.fromkeys(urls)), "genuinejersey.com", pick=gp.href_after("buttons--container"))


MORE3 = {
    "leamington": (lambda: gp.pairs("https://leamingtonfoodfestival.co.uk/exhibitors/",
                                    r'<td class="column-1">([^<]+)</td>\s*<td class="column-2">[^<]*</td>\s*<td class="column-3">\s*<a href="(https?://[^"]+)"',
                                    ""), "Leamington Food Festival exhibitors"),
    "cheltenham": (lambda: domain_names(gp.pairs("https://cheltenhamfooddrinkfestival.co.uk/exhibitors-cheltenham-food-drink-festival/",
                                    r'<a href="(https?://[^"]+)"[^>]*target="_blank"[^>]*>\s*<img[^>]*alt="([^"]*)"', "",
                                    name_first=False)), "Cheltenham Food & Drink Festival exhibitors"),
    "clitheroe": (lambda: gp.profiles(gp.listed("https://clitheroefoodfestival.com/exhibitors/",
                                                r'href="(https://clitheroefoodfestival\.com/exhibitors2024/[a-z0-9-]+/)"'),
                                      "clitheroefoodfestival.com", pick=gp.href_after("sc_button")),
                  "Clitheroe Food Festival exhibitors"),
    "gin_awards": (gin_awards, "Scottish Gin Awards winners and finalists"),
    "jersey": (jersey, "Genuine Jersey food and drink producers"),
    "lincs_coop": (lambda: gp.profiles(gp.listed("https://www.lincolnshire.coop/food/love-local",
                                                 r'href="(/local-producers/[a-z0-9-]+)"', "https://www.lincolnshire.coop"),
                                       "lincolnshire.coop", pick=gp.href_before(">Go to the")),
                   "Lincolnshire Co-op Love Local producers"),
    "peterley": (lambda: gp.pairs("https://peterleymanorfarm.co.uk/local-suppliers-at-the-farm-shop/",
                                  r'<p class="wp-block-paragraph">\s*<a href="(https?://[^"]+)"[^>]*>([^<]+)</a>', "",
                                  name_first=False, delay=10), "Peterley Manor Farm shop suppliers"),
    "csons": (lambda: gp.pairs("https://www.csons.uk/our-suppliers", r'<a title="([^"]+)" href="(https?://[^"]+)"', ""),
              "CSONS Shropshire suppliers"),
    "cheshire": (lambda: gp.profiles(gp.sitemap("https://tastecheshire.com/wp-sitemap-posts-tc_listing-1.xml",
                                                r"https://tastecheshire\.com/local-producers/[^<]+"),
                                     "tastecheshire.com", pick=gp.href_after("is-style-website")),
                 "Taste Cheshire local producers"),
    "crofting": (lambda: gp.pairs("https://www.crofting.org/croft_producers/",
                                  r'<p class="wp-block-paragraph">\s*\d+\s*<a href="(https?://[^"]+)"[^>]*>([^<]+)</a>', "",
                                  name_first=False), "Scottish Crofting Federation croft producers"),
    "staffs": (lambda: gp.profiles(gp.listed("http://madeinstaffordshire.co.uk/business/food-and-drink-producers/",
                                             r'href="(https?://madeinstaffordshire\.co\.uk/directory/[a-z0-9-]+/)"') +
                                   gp.listed("http://madeinstaffordshire.co.uk/business/food-and-drink-producers/page/2/",
                                             r'href="(https?://madeinstaffordshire\.co\.uk/directory/[a-z0-9-]+/)"'),
                                   "madeinstaffordshire.co.uk", pick=gp.href_before('class="btn btn--blue xl:text-xl"')),
               "Made in Staffordshire food and drink producers"),
    "visit_cheshire": (lambda: gp.profiles(sum((gp.listed(f"https://visitcheshire.com/directory/category/{c}",
                                                          r'href="(https://visitcheshire\.com/directory/(?!category)[a-z0-9-]+)"')
                                                for c in ("food-drink", "brewery", "farm-shop")), []),
                                           "visitcheshire.com", pick=gp.href_before("data-algoliaconversion")),
                       "Visit Cheshire food and drink directory"),
    "artisan_trail": (lambda: gp.profiles(gp.sitemap("https://artisanfoodtrail.co.uk/page-sitemap.xml",
                                                     r"https://artisanfoodtrail\.co\.uk/[^<]+"),
                                          "artisanfoodtrail.co.uk", pick=gp.href_before(">Visit the")),
                      "Artisan Food Trail producers"),
    "oswestry": (lambda: gp.pairs("http://oswestryfoodfestival.co.uk/exhibitors/",
                                  r'<strong>([^<]+)</strong>(?:(?!<strong>).)*?Visit\s*<a href="(https?://[^"]+)"', ""),
                 "Oswestry Food Festival exhibitors"),
}


def referrer_pick(pg):
    """NewMind/Simpleview pages wrap the site in /engine/referrer.asp?web=<urlencoded>."""
    import urllib.parse
    return [urllib.parse.unquote(m) for m in re.findall(r'referrer\.asp\?web=([^&"]+)[^"]*"[^>]*class="ProvClick WebsiteLink"', pg)]


def regex_pick(rx):
    def pick(pg):
        return [m for m in re.findall(rx, pg, re.S | re.I) if m.startswith("http")][:1]
    return pick


def simpleview(base, path, pages):
    urls = []
    for n in range(1, pages + 1):
        try:
            pg = gp.fetch(f"{base}{path}?p={n}")
        except Exception:  # noqa: BLE001
            break
        urls += [base + u for u in re.findall(r'href="(/[a-z0-9/-]+-p\d+)"', pg)]
    return gp.profiles(list(dict.fromkeys(urls)), base.split("//")[1], pick=referrer_pick)


def buylocal(county):
    pg = gp.fetch(f"https://www.buylocalfoodanddrink.co.uk/{county}")
    urls = [u.replace("\\/", "/") for u in re.findall(r'"url":"(https?:[^"]+)"', pg)]
    urls = [u for u in dict.fromkeys(urls) if f"/{county}/" in u]
    return gp.profiles(urls, "buylocalfoodanddrink.co.uk", pick=gp.href_before('class="btn visit-website"'))


def paged_listed(fmt, rx, pages, base="", start=0):
    out = []
    for n in range(start, start + pages):
        try:
            got = gp.listed(fmt.format(n=n), rx, base)
        except Exception:  # noqa: BLE001
            break
        new = [u for u in got if u not in out]
        if not new:
            break
        out += new
    return out


MORE4 = {
    "goodfoodshow": (lambda: gp.profiles(paged_listed("https://www.goodfoodshow.com/festive/exhibitor-list/?pageOn={n}",
                                                      r'href="(?:https://www\.goodfoodshow\.com)?(/festive/exhibitor-list/[a-z0-9-]+/)"',
                                                      5, "https://www.goodfoodshow.com", start=1),
                                         "goodfoodshow.com", pick=regex_pick(r'website-title[^>]*>\s*<a href="([^"]+)"')),
                     "Good Food Show Festive exhibitors"),
    "buylocal_kent": (lambda: buylocal("kent"), "Buy Local Food & Drink Kent"),
    "buylocal_essex": (lambda: buylocal("essex"), "Buy Local Food & Drink Essex"),
    "spirit_xmas": (lambda: asp_events("https://www.spiritofchristmasfair.co.uk", 53), "Spirit of Christmas Fair exhibitors"),
    "monmouthshire": (lambda: simpleview("https://www.visitmonmouthshire.com", "/food-and-drink/producers", 3),
                      "Visit Monmouthshire producers"),
    "mid_wales": (lambda: simpleview("https://www.visitmidwales.co.uk", "/food-and-drink/local-produce/shop-local-produce", 3),
                  "Visit Mid Wales local produce"),
    "bath_xmas": (lambda: gp.profiles(paged_listed("https://www.bathchristmasmarket.co.uk/stallholders?field_stallholder_category_target_id=35&field_location_target_id=All&combine=&page={n}",
                                                   r'href="(/stallholder/[a-z0-9-]+)"', 6, "https://www.bathchristmasmarket.co.uk"),
                                      "bathchristmasmarket.co.uk", pick=regex_pick(r'class="web-link"[^>]*href="([^"]+)"')),
                  "Bath Christmas Market food and drink stallholders"),
    "csa": (lambda: gp.profiles(gp.sitemap("https://communitysupportedagriculture.org.uk/farms-sitemap.xml",
                                           r"https://communitysupportedagriculture\.org\.uk/farms/[^<]+"),
                                "communitysupportedagriculture.org.uk",
                                pick=regex_pick(r'<strong>Website:</strong>\s*<a\s+href="([^"]+)"')), "CSA Network UK farms"),
    "cranborne": (lambda: gp.profiles(gp.listed("https://cranbornechase.org.uk/exploring/food-producers-suppliers/",
                                                r'href="(https://cranbornechase\.org\.uk/explore/[a-z0-9-]+/)"') +
                                      gp.listed("https://cranbornechase.org.uk/exploring/food-producers-suppliers/page/2/",
                                                r'href="(https://cranbornechase\.org\.uk/explore/[a-z0-9-]+/)"'),
                                      "cranbornechase.org.uk",
                                      pick=regex_pick(r'Website:</span>(?:&nbsp;|\s)*<a[^>]*href="([^"]+)"')),
                  "Cranborne Chase food producers"),
    "three_counties": (lambda: gp.pairs("https://royalthreecounties.co.uk/whats-on/food-drink/",
                                        r'<td>([^<]+)</td>\s*<td>\s*<a href="(https?://[^"]+)"', ""),
                       "Royal Three Counties Show food and drink"),
}


def ife():
    xml = gp.fetch("https://www.ife.co.uk/__media/sitemap_exhibitors.xml")
    urls = [u for u in dict.fromkeys(re.findall(r"<loc>\s*(https://www\.ife\.co\.uk/exhibitors/[a-z0-9-]+)\s*</loc>", xml))]
    pick = regex_pick(r'"@type":"Organization"[^{}]*?"url":"(https?://(?!www\.ife\.co\.uk)[^"]+)"')
    return gp.profiles(urls, "ife.co.uk", pick=pick)


def root(rows):
    """Shop links point at /collections/... or bigcartel pages; keep the site root."""
    return [dict(e, website=re.match(r"https?://[^/]+", e["website"]).group(0) + "/") for e in rows]


def sfm():
    rx = r'class="directory-list-title">([^<]+)</div>.*?class="directory-list-links">((?:(?!directory-list-title).)*?)</ul>'
    out, seen = [], set()
    for off in range(0, 2000, 5):
        url = f"https://www.specialityfoodmagazine.com/directory/P{off}"
        try:
            page = gp.fetch(url, 10)
        except Exception:  # noqa: BLE001
            break
        got = 0
        for name, links in re.findall(rx, page, re.S):
            m = re.search(r'href="(https?://[^"]+)"[^>]*class="btn-simple"', links)
            if m and m.group(1) not in seen:
                seen.add(m.group(1))
                got += 1
                out.append({"name": html.unescape(name).strip(), "website": m.group(1), "city": "", "src": url})
        if not got:
            break
    return out


SFM_ARTICLES = ["food-and-drink/celebrating-welsh-food-drink-2026-meet-the-producers-part-one",
                "food-and-drink/celebrating-welsh-food-drink-2026-meet-the-producers-part-two",
                "industry/best-british-food-and-drink-regional-stars",
                "inspirations/uk-food-drink-shows-2026-must-see-exhibitors-part-1",
                "inspirations/uk-food-drink-shows-2026-must-see-exhibitors-part-2",
                "food-and-drink/the-best-hot-sauce-to-buy-uk"]


def scm():
    rx = (r'text-2xl mt-1">\s*<button[^>]*>\s*([^<]+?)\s*</button>(?:(?!text-2xl mt-1).)*?'
          r'href="(https?://[^"]+)"\s*target="_blank"\s*class="btn btn-black-solid')
    out = []
    for n in range(1, 40):
        try:
            got = gp.pairs(f"https://specialistcheesemakers.co.uk/membership/member-directory?page={n}", rx, "", delay=5)
        except Exception:  # noqa: BLE001
            break
        new = [e for e in got if e["website"] not in {o["website"] for o in out}]
        if not new:
            break
        out += new
    for e in out:
        e["name"] = re.sub(r"^(.*), (The)$", r"\2 \1", html.unescape(e["name"]))
    return out


CHOC_RX = r'<a href="(https?://[^"]+)" title="([^"]+)" target="_blank"'
MORE5 = {
    "sfm": (sfm, "Speciality Food Magazine directory"),
    "sfm_articles": (lambda: [e for a in SFM_ARTICLES for e in gp.pairs("https://www.specialityfoodmagazine.com/" + a,
                                                                        r'<p><a href="(https?://[^"]+)"[^>]*>([^<]+)</a></p>',
                                                                        "", name_first=False, delay=10)],
                     "Speciality Food Magazine producer features"),
    "scm": (scm, "Specialist Cheesemakers Association members"),
    "chocolatier": (lambda: root([e for path in ["bean-to-bar/", "south-west-england", "south-east-england", "london",
                                                  "scotland", "wales", "north-west-england", "north-east-england",
                                                  "yorkshire", "east-midlands", "west-midlands", "east-of-england"]
                                  for e in _safe(lambda: gp.pairs("https://www.chocolatier.co.uk/local-chocolate-shops/" + path,
                                                                  CHOC_RX, "", name_first=False, delay=5))]),
                    "Chocolatier.co.uk UK chocolate makers"),
    "makeitbritish": (lambda: gp.pairs("https://makeitbritish.co.uk/?p=25890",
                                       r'<h3 class="wp-block-heading"><a href="(https?://[^"]+)"[^>]*>([^<]+)</a>', "",
                                       name_first=False), "Make It British chocolate brands"),
}


def _safe(fn):
    try:
        return fn()
    except Exception:  # noqa: BLE001
        return []


UK_ARTICLES = ["https://www.bartongrange.co.uk/farm-shop-local-suppliers/",
               "https://rivercottage.net/suppliers-and-producers/",
               "https://www.cpft.nhs.uk/farm-shop/",
               "https://www.veganrecipeclub.org.uk/articles/big-list-vegan-food-companies/",
               "https://www.bradtguides.com/best-gin-distilleries-britain/",
               "https://www.thegoodwebguide.co.uk/food-drink/10-best-crisps-in-the-uk/23207",
               "https://foodism.co.uk/guides/best-british-produce/"] + [
    "https://www.greatbritishfoodawards.com/best-british-food-and-drink/" + a for a in
    ["british-condiments", "british-biscuits", "british-soft-drinks", "free-from-british-products",
     "british-charcuterie", "best-british-chocolate-reviews",
     "best-british-kombucha-brands-7-top-uk-picks-and-kombucha-faqs"]]
SKIP_LINK = re.compile(r"linkedin|amazon\.|ocado|waitrose|sainsbury|tesco|bbc\.|guardian|gov\.uk|nhs\.uk|wikipedia|"
                       r"greatbritishfoodawards|bradtguides|goodwebguide|foodism|rivercottage|bartongrange|veganrecipeclub|camra|stay22|"
                       r"lovefromscotland|visitwales|cideruk|booking\\.com|tripadvisor|awin|skimlinks", re.I)


def uk_articles(urls=None):
    out = {}
    for u in urls or UK_ARTICLES:
        try:
            page = gp.fetch(u, 3)
        except Exception:  # noqa: BLE001
            continue
        for href, txt in re.findall(r'<a\s[^>]*?href="(https?://[^"]+)"[^>]*>(.*?)</a>', page, re.S):
            if gp.SOCIAL.search(href) or gp.ASSET.search(href) or SKIP_LINK.search(href):
                continue
            d = ub.domain(href)
            name = html.unescape(re.sub(r"<[^>]+>", "", txt)).strip(" :\n\t")
            if not name or len(name) > 50 or re.search(r"^(shop|buy|read more|visit|website|here|click)", name, re.I) \
                    or "." in name:
                name = d.split(".")[0].replace("-", " ").title()
            out.setdefault(d, {"name": name, "website": re.match(r"https?://[^/]+", href).group(0) + "/",
                               "city": "", "src": u})
    return list(out.values())


MORE6 = {"uk_articles": (uk_articles, "UK producer lists and brand round-up articles")}

UK_LISTS2 = ["https://www.lovefromscotland.co.uk/independent-coffee-roasters-in-scotland/",
             "https://www.lovefromscotland.co.uk/scottish-food-producers-farms-veg-boxes/",
             "https://www.lovefromscotland.co.uk/new-scottish-distilleries-to-visit/",
             "https://bristol.camra.org.uk/breweries", "https://sussex.camra.org.uk/breweries",
             "https://colchester.camra.org.uk/breweries", "https://cideruk.com/meet-our-members",
             "https://traveltrade.visitwales.com/node/64",
             "https://www.kent.camra.org.uk/viewnode.php?id=150026", "https://nottingham.camra.org.uk/breweries",
             "https://www.traveltrade.visitwales.com/fact-sheets/food-and-drink/vineyards-breweries-distilleries-in-north-and-mid-wales",
             "https://cambridge.camra.org.uk/breweries", "https://norwich.camra.org.uk/beercider/cider/producers",
             "https://rob.camra.org.uk/viewnode.php?id=54"]
MORE6["uk_lists2"] = (lambda: uk_articles(UK_LISTS2), "UK coffee roaster, brewery, cider and producer lists")
MORE6["winegb"] = (lambda: gp.pairs("https://winegb.co.uk/producer-directory/",
                                    r'class="entry-title[^"]*">\s*([^<]+?)\s*</h3>(?:(?!entry-title).)*?producer-website">'
                                    r'(?:(?!entry-title).)*?<a href="(https?://[^"]+)"', ""),
                   "WineGB producer directory")


def dorset():
    """Dorset Food & Drink member listings: food, drinks and farm listing sitemaps -> profile -> member website."""
    urls = []
    for kind in ("food", "drinks", "farm"):
        urls += _safe(lambda: gp.sitemap(f"https://dorsetfoodanddrink.org/{kind}_listings-sitemap.xml",
                                         rf"https://dorsetfoodanddrink\.org/{kind}_listings/[^<]+"))
    return gp.profiles(list(dict.fromkeys(urls)), "dorsetfoodanddrink.org")


MORE6["dorset"] = (dorset, "Dorset Food & Drink producer listings")


def happerley(max_pages=150):
    """Happerley provenance network: brand (intermediary) and producer members from the public GET search form
    (browse_members?user_type[...]&page=N; past the end it repeats page 1) -> profile -> member website."""
    urls = []
    for kind, path in (("intermediary", "intermediaries"), ("producer", "producers")):
        seen = set()
        for n in range(1, max_pages + 1):
            try:
                page = gp.fetch(f"https://happerley.co.uk/browse_members?user_type%5B{kind}%5D={kind}&page={n}", 1.0)
            except Exception:  # noqa: BLE001
                break
            ids = set(re.findall(rf"https://happerley\.co\.uk/browse_{path}/profile/[A-Z0-9]+", page))
            if not ids - seen:
                break
            seen |= ids
            urls += sorted(ids)
    pick = lambda pg: [h for h in gp.ext_links(pg, "happerley.co.uk")  # noqa: E731
                       if not re.search(r"softwarefarm|feedmetruth|https?://@", h)][:1]
    rows = gp.profiles(list(dict.fromkeys(urls)), "happerley.co.uk", pick=pick)
    for r in rows:
        r["name"] = re.sub(r"\s*\((brand|producer)\)\s*$", "", r["name"])
    return rows


MORE6["happerley"] = (happerley, "Happerley provenance network brand and producer members")


def cumbria_norfolk():
    """Made in Cumbria and Buy Local Norfolk member directories (plain WordPress, robots allow all): directory /
    listing sitemaps -> profile -> member website. Both list non-food members too; check() keeps food and drink only."""
    urls = _safe(lambda: gp.sitemap("https://madeincumbria.co.uk/directory-sitemap.xml",
                                    r"https://madeincumbria\.co\.uk/directory/[^<]+"))
    rows = gp.profiles(list(dict.fromkeys(urls)), "madeincumbria.co.uk")
    urls = _safe(lambda: gp.sitemap("https://buylocalnorfolk.org.uk/job_listing-sitemap.xml",
                                    r"https://buylocalnorfolk\.org\.uk/listing/[^<]+"))
    urls = [u for u in dict.fromkeys(urls) if not re.search(r"networking|event|meeting", u)]
    return rows + gp.profiles(urls, "buylocalnorfolk.org.uk")


MORE6["cumbria_norfolk"] = (cumbria_norfolk, "Made in Cumbria and Buy Local Norfolk member directories")

INVESTNI_PDF = "https://www.investni.com/sites/default/files/2026-04/northern-ireland-food-and-drink-supplier-guide.pdf"
DOMAIN_LINE = re.compile(r"^(?:https?://)?(?:www\.)?([a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:co\.uk|uk|com|ie|net|org|co|shop|farm|"
                         r"coffee|beer|wine|scot|eu|biz|info))/?$", re.I)
PHONE_LINE = re.compile(r"^\+?[\d ()]{9,}$")
EMAIL_LINE = re.compile(r"^[\w.+-]+@[\w-]+(?:\.[\w-]+)+$")


def investni_cards(txt):
    """Invest NI supplier guide, `pdftotext -raw` order: each card is name, Contact/Profile, profile text, then the
    published email(s), phone, website and social handles. The website is the first bare domain line that follows an
    email or phone line (profile text never sits there)."""
    lines = [ln.strip() for ln in txt.splitlines()]
    out, cur, prev = [], None, ""
    for i, ln in enumerate(lines):
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        if ln and ln not in ("Contact", "Profile") and prev != "Contact" and nxt in ("Contact", "Profile"):
            cur = {"name": ln, "website": "", "emails": [], "src": INVESTNI_PDF}
            out.append(cur)
        elif cur is not None:
            if EMAIL_LINE.match(ln):
                cur["emails"].append(ln.lower())
            elif not cur["website"] and (EMAIL_LINE.match(prev) or PHONE_LINE.match(prev)) and DOMAIN_LINE.match(ln):
                cur["website"] = "https://" + DOMAIN_LINE.match(ln).group(1).lower() + "/"
        prev = ln
    return [c for c in out if c["website"]]


def investni():
    """Invest NI Northern Ireland food and drink supplier guide (2026 PDF for retail buyers; robots allows /sites/)."""
    import subprocess
    import urllib.request
    pdf = os.path.join(DIR, os.path.basename(INVESTNI_PDF))
    os.makedirs(DIR, exist_ok=True)
    if not os.path.exists(pdf):
        with open(pdf, "wb") as fh:
            fh.write(urllib.request.urlopen(urllib.request.Request(INVESTNI_PDF, headers=gp.UA), timeout=120).read())
    txt = subprocess.run(["pdftotext", "-raw", pdf, "-"], capture_output=True, text=True).stdout
    return investni_cards(txt)


MORE6["investni"] = (investni, "Invest NI food and drink supplier guide 2026")

def qguild():
    """Q Guild of independent butchers (plain WordPress, robots allow all): member and corporate-member sitemaps ->
    profile -> member website. Corporate members include non-food suppliers; check() keeps food and drink only."""
    rows = []
    for kind in ("member", "corporate-member"):
        urls = _safe(lambda: gp.sitemap(f"https://qguild.co.uk/{kind}-sitemap.xml",
                                        rf"https://qguild\.co\.uk/{kind}/[^<]+"))
        rows += gp.profiles(list(dict.fromkeys(urls)), "qguild.co.uk")
    return rows


# qguild retired 2026-12-30: qguild.co.uk now answers 403 (StackProtect bot block), robots.txt included.

SOURCES_IFE = {"ife": (ife, "IFE / Speciality & Fine Food Fair exhibitors")}

SOURCES = {
    "ludlow": (ludlow, "Ludlow Food Festival exhibitors"),
    "lcf": (lambda: asp_events("https://www.londoncoffeefestival.com", 1), "London Coffee Festival exhibitors"),
    "cakebake": (lambda: asp_events("https://www.thecakeandbakeshow.co.uk", 5), "Cake & Bake Show exhibitors"),
    "sfff": (lambda: asp_events("https://www.thepubshow.co.uk", 14), "Speciality & Fine Food Fair / Pub Show exhibitors"),
    "kent": (kent, "Produced in Kent producers"),
    "hampshire": (hampshire, "Hampshire Fare members"),
    "lfm": (lfm, "London Farmers' Markets producers"),
    "borough": (borough, "Borough Market traders"),
    "nacm": (nacm, "National Association of Cider Makers members"),
    "freefrom": (freefrom, "Free From Food Awards winners"),
}
SOURCES.update(MORE)
SOURCES.update(MORE3)
SOURCES.update(MORE4)
SOURCES.update(SOURCES_IFE)
SOURCES.update(MORE5)
SOURCES.update(MORE6)
# 2026-12-30: asp.events exhibitor sitemaps (robots.txt on each show disallows only /themes/ and /sites/). The
# Speciality & Fine Food Fair and Pub Show share one 772-exhibitor pool; "sfff" paged only its first 14 list pages.
SOURCES["sfff_sitemap"] = (lambda: asp_sitemap("https://www.specialityandfinefoodfairs.co.uk"),
                           "Speciality & Fine Food Fair exhibitors (full exhibitor sitemap)")
SOURCES["caffe_culture"] = (lambda: asp_sitemap("https://www.caffecultureshow.com"), "Caffe Culture Show exhibitors")
SOURCES["lcf_sitemap"] = (lambda: asp_sitemap("https://www.londoncoffeefestival.com"),
                          "London Coffee Festival exhibitors (full exhibitor sitemap)")
# 2026-12-31: Food Matters Live (ExCeL London food and drink trade show; robots.txt disallows only /themes/ and
# /sites/). Exhibitor brands are in its brand sitemap (about 300 /brand/<slug> pages, each with a "Visit website"
# button). The partner, NPD-zone and sponsor sitemaps were sampled: their pages carry no website button, so they
# are not walked. Many brands are ingredient suppliers, consultancies and trade bodies: check() keeps food and
# drink sites, and every row is hand-checked.
SOURCES["foodmatterslive"] = (lambda: asp_section_sitemaps("https://foodmatterslive.com", ("brand",)),
                              "Food Matters Live exhibitor brands")

# 2027-01-02: Spring Fair 2027 (NEC, February) and Autumn Fair (NEC) gift trade shows, food, drink and kitchen
# categories only (robots.txt on both disallows only /themes/ and /sites/; no AI-use signal).
SOURCES["springfair"] = (lambda: asp_by_category("https://www.springfair.com"),
                         "Spring Fair 2027 food, drink and kitchen exhibitors")
SOURCES["autumnfair"] = (lambda: asp_by_category("https://www.autumnfair.com"),
                         "Autumn Fair food, drink and kitchen exhibitors")


def check(entry):
    site = entry["website"]
    if SOCIAL.search(site) or not site.startswith("http"):
        return entry, None
    try:
        final, page = http.get(site, timeout=15)
    except Exception:  # noqa: BLE001
        return entry, None
    summ = gtm_wdc.page_summary(page)
    title = re.search(r"<title[^>]*>(.*?)</title>", page, re.S | re.I)
    if title and SUPPLIER_TITLE.search(html.unescape(title.group(1))):
        return entry, None
    if emails.is_aggregator(final) or uk_ipo.NOT_BRAND.search(summ) or gtm_wdc.NOT_FOOD_PAGE.search(summ) or \
            gtm_wdc.VENUE.search(summ):
        return entry, None
    if not uk_ipo.food_site(summ + " " + emails.visible_text(page), ub.domain(final).split(".")[0]):
        return entry, None
    rec = ub.crawl(final)
    if not rec or rec["status"] != "ok":
        return entry, None
    pages = [page]
    for link in emails.contact_links(page, final, limit=3):
        try:
            pages.append(http.get(link, timeout=12)[1])
        except Exception:  # noqa: BLE001
            continue
    if not (ub.domain(final).endswith(".uk") or any(UK_SIGNAL.search(emails.visible_text(p)) for p in pages)):
        return entry, None
    return entry, rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True, choices=sorted(SOURCES))
    ap.add_argument("--workers", type=int, default=12)
    a = ap.parse_args()
    os.makedirs(DIR, exist_ok=True)
    loader, label = SOURCES[a.source]
    entries = loader()
    ub.log(f"Show route ({a.source}): {len(entries)} exhibitors with a website")
    mx = validate.MXChecker(os.path.join(ub.CACHE, "mx.jsonl"))
    em_known, dom_known = ub.known()
    batch, stats = [], {"listed": len(entries), "ok": 0, "new": 0}
    with cf.ThreadPoolExecutor(a.workers) as ex:
        for e, rec in gtm_ttb.completed(ex, check, entries, a.workers * 2, time.time() + 6000):
            if not rec:
                continue
            stats["ok"] += 1
            d = ub.domain(rec["final"])
            if d in dom_known:
                continue
            src = {}
            for em, purl in rec["found"]:
                src.setdefault(emails.clean(em) or "", purl)
            for em in e.get("emails", []):  # addresses the source itself publishes for this business
                src.setdefault(emails.clean(em) or "", e["src"])
            good = [x for x in src if x and (x.split("@")[1] == d or x.split("@")[1].endswith("." + d))
                    and not emails.NO_OUTREACH.search(x) and x not in em_known]
            good = [x for x in sorted(dict.fromkeys(good), key=ub.rank) if mx.check(x) == "valid"]
            if not good:
                continue
            em_known.update(good)
            dom_known.add(d)
            stats["new"] += 1
            batch.append({"brand": e["name"], "website": rec["final"].split("?")[0].split("#")[0], "email": good[0],
                          "other_emails": "; ".join(good[1:4]), "category": uk_cc.category(d + " " + e["name"]),
                          "city": "", "region": "", "country": "UK", "postcode": "", "phone": "",
                          "source_url": src.get(good[0], rec["final"]),
                          "found_via": f"{label} ({e['src']}); website listed by the show, UK address on site",
                          "mx": "ok", "verified_date": datetime.date.today().isoformat()})
    if batch:
        ub.write_round(batch, label)
    ub.log(f"Show route done ({a.source}): {stats}")


if __name__ == "__main__":
    main()
