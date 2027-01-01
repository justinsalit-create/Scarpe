"""UK food, beverage and kitchen brand lane (food only since 2026-12-18; non-food parked separately): NEW UK brands with published business emails, beyond the existing lists.

Source: Overture Maps places in Great Britain / Northern Ireland whose category is a producer or brand-like
shop (breweries, distilleries, chocolatiers, roasters, delis, health food, farm shops, cosmetics makers...)
and that list a website. For each site: homepage plus up to 4 same-site contact / about / wholesale / press
pages. An email is kept only when it was published on the brand's own site and is on the brand's own domain
(or a free-mail box the site lists); it must pass an MX check. Nothing is guessed, nothing is sent.

Dedupe (by email and by website domain) against: the earlier UK files in results/ (food brands + health
brands, which the 5,262 send-ready list was built from), the US master list, the excluded brands, and every
earlier round. Output: muse-claude-handoffs/results/uk/uk_brands_roundNN.csv + STATUS.md, committed per round.

Run: python3 tools/uk_brands.py --max-minutes 100 [--round-size 250]
"""
import argparse
import concurrent.futures as cf
import csv
import datetime
import glob
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from londonfood import emails, http, overture, validate  # noqa: E402

REPO = "/home/user/hmm-partner-finder"
HANDOFF = os.path.join(REPO, "muse-claude-handoffs")
OUT = os.path.join(HANDOFF, "results", "uk")
CACHE = os.path.expanduser("~/.foodcontacts-cache/uk")
NONFOOD_DIR = os.path.join(OUT, "nonfood_separate")  # parked non-food rows: a different outreach, never mixed back
DONE = os.path.join(CACHE, "sites_done.jsonl")
EXCLUDED = {"gozney.com", "lovecocoa.com", "boojabooja.com"}

# Category -> lane label. Order is the crawl order (most brand-like first).
CATEGORIES = {
    "chocolatier": "Chocolate & confectionery", "coffee_roastery": "Coffee & tea", "coffee_and_tea_supplies": "Coffee & tea",
    "distillery": "Spirits", "brewery": "Beer & cider", "winery": "Wine", "b2b_food_products": "Food producer",
    "food_and_beverage_exporter": "Food producer", "beverage_supplier": "Drinks", "food_beverage_distributor": "Food producer",
    "honey_farm_shop": "Honey & preserves", "herb_and_spice_store": "Spices & sauces", "cheese_shop": "Cheese & dairy",
    "dairy_store": "Cheese & dairy", "dairy_farm": "Cheese & dairy", "specialty_foods_store": "Speciality food",
    "candy_store": "Chocolate & confectionery", "delicatessen": "Speciality food", "health_food_store": "Health food",
    "organic_grocery_store": "Health food", "ethical_grocery_store": "Health food", "health_market": "Health food",
    "vitamin_and_supplement_store": "Supplements & nutrition", "cosmetic_products_manufacturer": "Beauty & personal care",
    "food_and_beverage_store": "Speciality food", "food_and_drink": "Food producer", "patisserie_cake_shop": "Bakery",
    "custom_cakes_shop": "Bakery", "cupcake_shop": "Bakery", "bakery": "Bakery", "farm": "Farm & farm shop",
    "butcher_shop": "Meat & fish", "fishmonger": "Meat & fish", "meat_wholesaler": "Meat & fish",
    "seafood_wholesaler": "Meat & fish", "fish_farm": "Meat & fish", "candle_store": "Home & lifestyle",
    "beer_wine_spirits_store": "Drinks", "wine_wholesaler": "Wine", "frozen_foods_store": "Food producer",
    "smoothie_juice_bar": "Drinks", "skin_care_and_makeup": "Beauty & personal care",
    "beauty_product_supplier": "Beauty & personal care", "cosmetics_and_fragrance_store": "Beauty & personal care",
    # added 2026-12-17 after the first 44 categories were exhausted
    "tea_wholesaler": "Coffee & tea", "spices_wholesaler": "Spices & sauces", "imported_food_store": "Speciality food",
    "japanese_confectionery_shop": "Chocolate & confectionery", "indian_sweets_shop": "Chocolate & confectionery",
    "olive_oil_store": "Speciality food", "pasta_store": "Speciality food", "cidery": "Beer & cider",
    "wine_tasting_room": "Wine", "orchard": "Farm & farm shop", "apiary_beekeeper": "Honey & preserves",
    "b2b_dairy": "Cheese & dairy", "poultry_farm": "Farm & farm shop", "pick_your_own_farm": "Farm & farm shop",
    "urban_farm": "Farm & farm shop", "fish_farm_hatchery": "Meat & fish", "seafood_market": "Meat & fish",
    "donut_shop": "Bakery", "gelato_shop": "Ice cream", "ice_cream_shop": "Ice cream", "food_service": "Food producer",
    "brewing_supply_store": "Beer & cider", "corporate_gift_supplier": "Home & lifestyle",
    "jewelry_and_watches_manufacturer": "Jewellery", "jewelry_manufacturer": "Jewellery",
    "clothing_company": "Fashion", "designer_clothing": "Fashion", "home_decor_store": "Home & lifestyle",
    "cards_and_stationery_store": "Home & lifestyle", "craft_store": "Home & lifestyle",
}
RANK = ["marketing", "partnership", "partner", "collab", "social", "influencer", "pr@", "press", "media",
        "brand", "hello", "info", "enquir", "contact", "sales", "trade", "wholesale", "office", "admin", "shop",
        "orders", "customerservice", "support", "help"]
PAGE_HINT = re.compile(r"contact|about|wholesale|trade|stockist|press|media|partner|collab|ambassador|get-in-touch",
                       re.I)
SKIP_HOST = re.compile(r"facebook|instagram|linktr|google|wix(site)?\.com$|squarespace|shopify\.com|etsy|amazon|ebay|"
                       r"tripadvisor|yell\.com|justeat|deliveroo|ubereats|untappd|booking\.com|wordpress\.com$|"
                       r"tesco|sainsburys|waitrose|ocado|asda|morrisons|co-operative|coop\.co\.uk|hollandandbarrett|"
                       r"nhs\.uk|gov\.uk|business\.site|square\.site|weebly|godaddysites", re.I)
UK_SIGNAL = re.compile(r"\b[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}\b|united kingdom|\+44|\bengland\b|\bscotland\b|"
                       r"\bwales\b|northern ireland|\bltd\b|company (no|number)|registered in", re.I)
lock = threading.Lock()


# Food only since 2026-12-18: lifestyle Overture categories are no longer crawled.
CATEGORIES = {k: v for k, v in CATEGORIES.items()
              if v not in ("Home & lifestyle", "Fashion", "Jewellery", "Beauty & personal care", "Beauty")}


def log(msg):
    print(f"[{datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-5))):%m-%d %H:%M} EST] {msg}",
          flush=True)


def domain(url):
    try:
        h = urllib.parse.urlparse(url if "//" in url else "https://" + url).netloc.lower()
    except ValueError:  # malformed link (e.g. a stray "[" in the host)
        return ""
    return h.removeprefix("www.").split(":")[0]


# ---------------------------------------------------------------- dedupe base
def known():
    """Emails and site domains already in a list (earlier UK files, US master, excluded, earlier rounds)."""
    em, dom = set(), set(EXCLUDED)
    files = [os.path.join(HANDOFF, "results", f) for f in ("au-ca-uk-food-brands-UK.csv", "health-brands-UK.csv")]
    files += sorted(glob.glob(os.path.join(OUT, "uk_brands_round*.csv")))
    files += sorted(glob.glob(os.path.join(NONFOOD_DIR, "*.csv")))
    files += sorted(glob.glob(os.path.join(OUT, "removed_*.csv")))  # rows taken out (non-UK, wrong site) stay out
    files += sorted(glob.glob(os.path.join(HANDOFF, "**", "*suppress*.csv"), recursive=True))
    files += sorted(glob.glob(os.path.join(HANDOFF, "**", "*UK*SEND*READY*.csv"), recursive=True))
    for f in files:
        if not os.path.exists(f):
            continue
        for r in csv.DictReader(open(f, encoding="utf-8", errors="replace")):
            for k, v in r.items():
                v = urllib.parse.unquote(v or "").strip().lower()
                if not k or not v:
                    continue
                if "@" in v and re.match(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", v):
                    em.add(v)
                    if v.split("@")[1] not in emails.FREEMAIL:
                        dom.add(v.split("@")[1])
                elif k.lower() in ("website", "site", "domain", "url"):
                    dom.add(domain(v))
    us = os.path.join(HANDOFF, "tasks", "us_master_emails.txt")
    if os.path.exists(us):
        for line in open(us, errors="replace"):
            v = urllib.parse.unquote(line.strip().lower())
            if "@" in v:
                em.add(v)
            elif v:
                dom.add(domain(v))
    return em, dom


# ---------------------------------------------------------------- sources
EXTRA2 = {"caterer": "Caterer", "kitchen_supply_store": "Kitchen & cookware", "wholesale_grocer": "Food wholesaler",
          "greengrocer": "Fruit & veg", "international_grocery_store": "World food", "korean_grocery_store": "World food"}


def overture_extra2():
    """Second pass (Dec 18): food categories the brand route never listed: caterers, kitchen supply (cookware)
    shops, wholesale grocers, greengrocers, world-food grocers. Confidence 0.5 and up, with a website."""
    path = os.path.join(CACHE, "overture_gb_extra2.json")
    if os.path.exists(path):
        return json.load(open(path))
    con = overture.connect()
    places = overture.files(overture.latest_release(), "places", "place")
    cats = ", ".join(f"'{c}'" for c in EXTRA2)
    cur = con.execute(f"""SELECT names.primary, taxonomy.primary, websites, emails, phones,
               addresses[1].locality, addresses[1].region, addresses[1].postcode
        FROM read_parquet({places!r})
        WHERE bbox.xmin > -8.7 AND bbox.xmax < 1.9 AND bbox.ymin > 49.8 AND bbox.ymax < 60.9
          AND addresses[1].country = 'GB' AND websites IS NOT NULL AND confidence >= 0.5
          AND coalesce(operating_status, 'open') = 'open' AND taxonomy.primary IN ({cats})""")
    rows = [{"name": n, "category": c, "website": (w or [""])[0], "listed_emails": list(e or []),
             "phone": (p or [""])[0], "city": loc or "", "region": reg or "", "postcode": pc or ""}
            for n, c, w, e, p, loc, reg, pc in cur.fetchall()]
    json.dump(rows, open(path, "w"))
    log(f"Overture second pass: {len(rows)} GB places (caterers, cookware shops, grocers)")
    return rows


EXTRA3 = {"coffee_shop": "Coffee roaster", "food_delivery_service": "Meal kits & prepared food",
          "wholesaler": "Food wholesaler", "shopping": "Speciality food"}
EXTRA3_NAME = {"coffee_shop": r"\b(roast\w*|coffee (co|company|roasters?))\b",
               "food_delivery_service": r"\b(meal ?prep|meals|kitchen|foods?|bakes?|bakery|cakes|deli|pantry|larder)\b",
               "wholesaler": r"\b(foods?|bakery|drinks|beverages?|coffee|tea|spices?|cheese|meats?|seafood|fish|wines?|"
                             r"confectionery|sweets|snacks?|produce|fruit|veg\w*|halal|grocer\w*)\b",
               "shopping": r"\b(foods?|bakery|chocolate\w*|coffee|tea|sauces?|spices?|cheese|deli|preserves|fudge|"
                           r"sweets|snacks?|gin|cider|honey|granola|pasta|larder|pantry)\b"}


UK_POSTCODE = re.compile(r"^(GIR ?0AA|[A-Z]{1,2}\d[A-Z\d]? ?\d[A-Z]{2})$", re.I)
OSM_CAT = {"brewery": "brewery", "cider": "brewery", "cider_maker": "brewery", "distillery": "distillery",
           "winery": "winery", "winemaker": "winery", "vineyard": "winery", "confectionery": "chocolatier",
           "chocolate": "chocolatier", "chocolatier": "chocolatier", "chocolate_maker": "chocolatier",
           "coffee_roaster": "coffee_roastery", "tea": "coffee_and_tea_supplies", "beekeeper": "honey_farm_shop",
           "bee_keeper": "honey_farm_shop", "beekeeping": "honey_farm_shop", "honey": "honey_farm_shop",
           "jam": "honey_farm_shop", "preserves": "honey_farm_shop", "bakery": "bakery", "cheese": "dairy_farm",
           "cheese_maker": "dairy_farm", "spices": "herb_and_spice_store", "sauce": "herb_and_spice_store"}


OSM_SHOP_CAT = {"chocolate": "candy_store", "confectionery": "candy_store", "coffee": "coffee_and_tea_supplies",
                "tea": "coffee_and_tea_supplies", "cheese": "cheese_shop", "spices": "herb_and_spice_store",
                "bakery": "bakery", "pastry": "patisserie_cake_shop", "deli": "delicatessen", "butcher": "butcher_shop",
                "seafood": "fishmonger", "farm": "farm", "honey": "honey_farm_shop", "pasta": "specialty_foods_store"}


def overture_extra3():
    """Third pass (Dec 18): brand-like places filed under general categories, picked by a food name: roasters
    filed as coffee shops, meal-prep and food delivery brands, food wholesalers, food-named shops."""
    path = os.path.join(CACHE, "overture_gb_extra3.json")
    if os.path.exists(path):
        return json.load(open(path))
    con = overture.connect()
    places = overture.files(overture.latest_release(), "places", "place")
    rows = []
    for cat, rx in EXTRA3_NAME.items():
        cur = con.execute(f"""SELECT names.primary, taxonomy.primary, websites, emails, phones,
                   addresses[1].locality, addresses[1].region, addresses[1].postcode
            FROM read_parquet({places!r})
            WHERE bbox.xmin > -8.7 AND bbox.xmax < 1.9 AND bbox.ymin > 49.8 AND bbox.ymax < 60.9
              AND addresses[1].country = 'GB' AND websites IS NOT NULL AND confidence >= 0.4
              AND coalesce(operating_status, 'open') = 'open' AND taxonomy.primary = '{cat}'
              AND regexp_matches(lower(names.primary), '{rx}')""")
        rows += [{"name": n, "category": c, "website": (w or [""])[0], "listed_emails": list(e or []),
                  "phone": (p or [""])[0], "city": loc or "", "region": reg or "", "postcode": pc or ""}
                 for n, c, w, e, p, loc, reg, pc in cur.fetchall()]
    json.dump(rows, open(path, "w"))
    log(f"Overture third pass: {len(rows)} GB places (roasters, meal prep, food wholesalers, food shops)")
    return rows


def overture_extra():
    """Overture GB places in the same food categories that the main route left out: confidence 0.25 to 0.5
    with a website, or no website but a listed email (the site is then the email's own domain)."""
    rows = json.load(open(os.path.join(CACHE, "overture_gb_extra.json")))
    for r in rows:
        if not r["website"]:
            own = [e for e in r["listed_emails"] if "@" in e and e.split("@")[1].lower() not in emails.FREEMAIL]
            r["website"] = "https://" + own[0].split("@")[1].lower() + "/" if own else ""
    return rows


def overture_brands():
    path = os.path.join(CACHE, f"overture_gb_brands_{len(CATEGORIES)}.json")
    if len(CATEGORIES) == 44:
        path = os.path.join(CACHE, "overture_gb_brands.json")
    if os.path.exists(path):
        return json.load(open(path))
    rel = overture.latest_release()
    con = overture.connect()
    places = overture.files(rel, "places", "place")
    cats = ", ".join(f"'{c}'" for c in CATEGORIES)
    cur = con.execute(f"""SELECT names.primary, taxonomy.primary, websites, emails, phones,
               addresses[1].locality, addresses[1].region, addresses[1].postcode
        FROM read_parquet({places!r})
        WHERE bbox.xmin > -8.7 AND bbox.xmax < 1.9 AND bbox.ymin > 49.8 AND bbox.ymax < 60.9
          AND addresses[1].country = 'GB' AND websites IS NOT NULL AND confidence >= 0.5
          AND coalesce(operating_status, 'open') = 'open' AND taxonomy.primary IN ({cats})""")
    rows = [{"name": n, "category": c, "website": (w or [""])[0], "listed_emails": list(e or []),
             "phone": (p or [""])[0], "city": loc or "", "region": reg or "", "postcode": pc or ""}
            for n, c, w, e, p, loc, reg, pc in cur.fetchall()]
    json.dump(rows, open(path, "w"))
    log(f"Overture {rel}: {len(rows)} GB places in {len(CATEGORIES)} brand-like categories")
    return rows


# ---------------------------------------------------------------- crawl
def crawl(url):
    """{'status', 'final', 'found': [(email, page_url)], 'uk': bool, 'title'}"""
    url = emails.normalize_url(url)
    out = {"status": "ok", "final": url, "found": [], "uk": False, "title": ""}
    try:
        final, page = http.get(url, timeout=15)
    except Exception as e:  # noqa: BLE001
        out["status"] = emails.fetch_status(e, url)
        return out
    st = emails.site_status(page)
    if st != "ok":
        out["status"] = st
        return out
    out["final"] = final
    m = re.search(r"<title[^>]*>(.*?)</title>", page, re.I | re.S)
    out["title"] = re.sub(r"\s+", " ", m.group(1)).strip()[:120] if m else ""
    pages = [(final, page)]
    links = emails.contact_links(page, final, limit=6)
    for h in re.findall(r'href="([^"#]+)"', page):
        if not PAGE_HINT.search(h):
            continue
        try:
            u = urllib.parse.urljoin(final, h)
        except ValueError:  # malformed href, e.g. "http://[contact-form-7 id=23]"
            continue
        if domain(u) == domain(final):
            links.append(u)
    for link in list(dict.fromkeys(links))[:5]:
        try:
            pages.append(http.get(link, timeout=12))
        except Exception:  # noqa: BLE001
            continue
    for purl, p in pages:
        if UK_SIGNAL.search(emails.visible_text(p)[:200_000]):
            out["uk"] = True
        for e in emails.extract_emails(p):
            out["found"].append((e, purl))
    return out


GENERIC_WORDS = {"the", "and", "ltd", "limited", "company", "bakery", "bakers", "cafe", "coffee", "shop", "store",
                 "farm", "foods", "food", "kitchen", "cakes", "cake", "deli", "brewery", "brewing", "distillery",
                 "roasters", "roastery", "house", "uk", "co", "of", "&"}


FARM_FOOD = re.compile(r"farm ?shop|butcher|meat|beef|pork|lamb|mutton|venison|poultry|chicken|eggs?\b|dairy|milk|"
                       r"cheese|ice cream|honey|bees?\b|apiar|produce|veg|fruit|berr|apple|orchard|cider|juice|"
                       r"potato|pick your own|\bpyo\b|asparagus|mushroom|herbs?\b|flour|mill\b|oats|grain|"
                       r"smokehouse|charcuterie|organic box|veg box|food|kitchen|bakery|preserves|jam\b", re.I)
NOT_FOOD_FARM = re.compile(r"alpaca|llama|haylage|\bhay\b|straw|christmas tree|cattle sales|livestock|breed|"
                           r"society|holiday|cottage|glamping|camping|caravan|\bstay\b|wedding|petting|mobile farm|"
                           r"care farm|experiences?\b|equestrian|livery|stables|horse|pony|travel|contractor|"
                           r"machinery|agricultural (services|engineer)|lavender|flowers?\b|nursery|garden centre|"
                           r"tree surgeon|fencing|kennels|cattery|dog|pet\b", re.I)


EXTRA_FOOD = re.compile(r"cake|bak|bread|patisser|chocolat|sweet|fudge|toffee|confection|coffee|roast|tea\b|brew|"
                        r"beer|ale\b|gin\b|distill|spirit|whisky|vodka|rum\b|wine|vineyard|cider|kombucha|deli|"
                        r"cheese|sauce|spice|chutney|pickle|preserve|granola|snack|crisps|nut butter|pasta|"
                        r"dumpling|pie|sausage|cater|treats|brownie|cookie|biscuit|ice cream|gelato|dessert|"
                        r"vegan|organic|grocer|larder|pantry|foods?\b|drinks?\b|eat", re.I)


PET_FOOD = re.compile(r"\b(raw dog|dog ?food|dog ?bakery|dog ?deli|doggy|pet ?foods?|petfood|pet supplies|canine|"
                      r"feline|animal feeds?|equine|horse feed|k9|for dogs|dog biscuits|paws? for)\b|pawsome|"
                      r"rawdog|dogfood|petfood|doggydeli|dogdeli|dogbakery|cavies|guinea pig|rabbit food|horse treats", re.I)
EXTRA_NOT = re.compile(r"\bcbd\b|sarms?\b|peptide|healthcare|coaching|golf|travel|packaging|entertainment|"
                       r"\btrust\b|apothecary|herbalis|shilajit|hair care|skin care|florist|flowers|discount store|"
                       r"development|consult|recruit|nad\+|engineer|dubai|\bpark\b|equipment|\bhire\b|technolog", re.I)


def farm_is_food(name, title):
    """Farms count only when they sell food: farm shop, meat, eggs, dairy, honey, produce. Livestock breeders,
    alpacas, hay, Christmas trees, holiday lets and petting farms are not food brands."""
    hay = f"{name} {title}"
    return bool(FARM_FOOD.search(hay)) and not NOT_FOOD_FARM.search(hay)


def name_on_site(name, dom, title):
    """True when a distinctive word of the listed name is in the domain or the homepage title."""
    words = [w for w in re.findall(r"[a-z0-9]+", name.lower().replace("'", "")) if len(w) >= 4 and w not in GENERIC_WORDS]
    if not words:
        words = [w for w in re.findall(r"[a-z0-9]+", name.lower()) if len(w) >= 3]
    hay = re.sub(r"[^a-z0-9]", "", dom.lower()) + " " + title.lower()
    return any(w in hay for w in words) or not words


def rank(e):
    local = e.split("@")[0]
    for i, r in enumerate(RANK):
        if local.startswith(r.rstrip("@")):
            return (0 if i < 9 else 1, i)
    return (1, 50) if "." in local or len(local) < 12 else (2, 0)


# ---------------------------------------------------------------- output
def next_round():
    nums = [int(m.group(1)) for f in glob.glob(os.path.join(OUT, "uk_brands_round*.csv"))
            if (m := re.search(r"round(\d+)", f))]
    return max(nums, default=0) + 1


FIELDS = ["brand", "website", "email", "other_emails", "category", "city", "region", "country", "postcode",
          "phone", "source_url", "found_via", "mx", "verified_date"]


NOT_BRAND = re.compile(r"\.ac\.uk$|\.gov\.uk$|\.nhs\.uk$|\.sch\.uk$|\.police\.uk$|(^|\.)camra\.org\.uk$|theguardian|"
                       r"farmersguardian|council|^visit[a-z]+\.(com|co\.uk)$|magazine|stormcouriers|dairycouncil|"
                       r"bbc\.co\.uk|telegraph\.co\.uk|independent\.co\.uk|dailymail|mirror\.co\.uk|thetimes", re.I)
PLATFORM_EMAIL = re.compile(r"@(wordpress\.com|wix\.com|squarespace\.com|shopify\.com|godaddy\.com|ueni\.com)$", re.I)
SERVICE = re.compile(r"salon|\bhair|barber|\bnails?\b|\blash|\bbrows?\b|aesthetic|clinic|therap|massage|tanning|"
                     r"\bmua\b|makeup artist|make-up artist|beautician|hair removal|\bspa\b|beauty room|"
                     r"\bfones?\b|lubricant|watercraft|cycling|kayak|\bboats?\b|swimming|\bclub\b|entertainment|propert(y|ies)|lettings|fire stop|fire protection|stock sales|fireplace|\bgrates\b|\bblinds\b|\bprojects\b|glazing|\bwindows\b|\bdoors\b|removals|plumb|electrical|pawnbrok|bullion|we buy gold|gold buyer|training|academy|holistic|waxing\b|\bhotel|\bgallery|museum|\binn\b|b&b|guest ?house|tattoo|piercing|\bpet\b|\bpets\b|dog food|animal feed", re.I)
PRODUCT = re.compile(r"dairy|jewel|furniture|chair|distill|cake|food|tea\b|wine|candle|melts?\b|wax\b|butcher|mushroom|sweet|probiotic|ferment|brew|"
                     r"bakery|coffee|choc|christmas|fragrance|herbal|gin\b|cider|honey|cheese|deli\b", re.I)


# Food-only outreach (Justin, 2026-12-18): food, beverage and kitchen / cookware brands only. Non-food rows found
# before that date are parked in results/uk/nonfood_separate/ and never written to food round files again.
NONFOOD_CAT = re.compile(r"flowers|clothing|apparel|wearing|jewel|watch|perfume|cosmetic|toilet|furniture|lighting|"
                         r"textile|footwear|leather|sports|toys|games|lifestyle|beauty|fashion|soap|workwear|"
                         r"design activities|glass|ceramic|pottery|stationery|paper|household|hardware|china|"
                         r"skin|personal care|homeware|craft|gift|candle|art\b|pet\b", re.I)
FOOD_CAT = re.compile(r"food|bak|bread|cake|confection|beer|cider|wine|spirit|distill|brew|meat|fish|coffee|tea\b|"
                      r"cocoa|choc|drink|beverage|juice|water|dairy|cheese|ice cream|honey|preserve|spice|sauce|"
                      r"farm|supplement|nutrition|fruit|veg|egg|oils and fats|sugar|deli|butcher|grocer|kitchen|"
                      r"cookware", re.I)
MIXED_CAT = re.compile(r"mail order|internet|non-specialised stores|other retail sale of new goods|"
                       r"other manufacturing|stalls and markets of other", re.I)
FOOD_WORDS = re.compile(r"food|bak|bread|cake|brownie|cookie|biscuit|choc|cocoa|sweet|fudge|candy|confection|"
                        r"coffee|roast|\btea\b|teas\b|brew|beer|\bales?\b|cider|wine|\bgin\b|\brum\b|vodka|"
                        r"whisk|spirit|distill|drink|juice|kombucha|soda|\bwater\b|milk|dairy|cheese|yogh|butter|"
                        r"honey|\bjams?\b|preserve|chutney|pickle|sauce|spice|chill?i|olive|vinegar|pasta|pizza|"
                        r"granola|snack|crisp|\bnuts?\b|grain|flour|meat|butcher|bacon|sausage|charcut|\bfish|"
                        r"smokehouse|deli\b|farm|orchard|kitchen|\bcook|\bchef|\bbbq|grill|pantry|larder|grocer|"
                        r"vegan|nutrition|protein|tasty|\beats?\b|bites?\b|treats?\b|patisserie|gelato|ice ?cream|"
                        r"bakery|creamery|cellar|vineyard|brewery|bistro|catering", re.I)
KITCHEN_WORDS = re.compile(r"kitchen(?!s\b)|cookware|bakeware|knife|knives|\bpans?\b|\bovens?\b|cutlery|cast.?iron|"
                           r"\bgrills?\b|\bbbq\b|barbecue|utensil|cookshop|kitchen ?shop|kitchen ?store|chef", re.I)


FITTED = re.compile(r"kitchens|kitchen ?(centre|center|design|fitter|construct|studio)|bathroom|fitted|joinery|"
                    r"worktop|plykitchen|candle|scent|\bwax\b|construct|interiors|bedroom|flooring", re.I)
COOKWARE = re.compile(r"cookware|kitchenware|bakeware|knives|cutlery|cast.?iron|utensil|cookshop|\bpans\b", re.I)


def food_class(brand, url, category):
    """'food' (food, beverage or kitchen / cookware brand) or 'nonfood'."""
    text = f"{brand} {domain(url)}"
    if FITTED.search(text):
        return "nonfood"  # fitted kitchens, kitchen-scented candles and the like are not kitchen brands
    if NONFOOD_CAT.search(category or ""):
        return "food" if COOKWARE.search(text) else "nonfood"
    if KITCHEN_WORDS.search(text):
        return "food"
    if FOOD_CAT.search(category or "") and not MIXED_CAT.search(category or ""):
        return "food"
    return "food" if FOOD_WORDS.search(text) else "nonfood"


def is_service(brand, url):
    """Salons, clinics, therapists and similar services (not brands). Product words win, except clinics."""
    text = brand + " " + domain(url)
    if not SERVICE.search(text):
        return False
    if re.search(r"aesthetic|clinic|salon|barber|botox|filler", text, re.I):
        return True
    return not PRODUCT.search(text)
GENERIC_TITLE = re.compile(r"^(age gate|age verification|home|homepage|home page|main home|main page|welcome|index|shop|about|about us|contact|contact us|"
                           r"official site|official website)\b", re.I)


def clean_brand(name, url):
    """A short brand name: drop page words ("Home"), pick the title part that matches the domain."""
    import html as _h
    name = re.sub(r"\s+", " ", _h.unescape(name or "")).strip()
    name = re.sub(r"\s*\((uk|gb|europe|holdings|trading|procurement|blackburn|london|scotland|wales|[a-z ]+ branch)\)$",
                  "", name, flags=re.I) or name
    stem = re.sub(r"^www\.", "", domain(url)).split(".")[0].replace("-", "")
    parts = [p.strip() for p in re.split(r"\s+[|\-–—:•»]\s+", name) if p.strip()]
    parts = [p for p in parts if not GENERIC_TITLE.match(p)] or parts
    def score(p):
        letters = re.sub(r"[^a-z]", "", p.lower())
        return sum(1 for w in re.findall(r"[a-z]{3,}", p.lower()) if w in stem) - len(p) / 200 - (5 if not letters else 0)
    best = max(parts, key=score) if parts else ""
    if not best or GENERIC_TITLE.match(best) and len(best) < 12 or score(best) < 0.5 and (
            len(best.split()) > 3 or len(best) < 7):
        best = re.sub(r"[-_]", " ", re.sub(r"^www\.", "", domain(url)).split(".")[0]).title()
    return re.sub(r"[,\s]+(limited|ltd\.?|llp|plc)$", "", best, flags=re.I)[:80]


def write_round(rows, route="Overture Maps"):
    """Next round file. Numbering is under a lock because several UK routes run side by side."""
    import fcntl
    os.makedirs(OUT, exist_ok=True)
    with open("/tmp/uk_round.lock", "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        # Several routes run at once, each deduping against what it loaded at its start: check again here
        # against every round already written, so the same brand never lands in two rounds.
        ems, doms = set(), set()
        for f in glob.glob(os.path.join(OUT, "uk_brands_round*.csv")) + glob.glob(os.path.join(NONFOOD_DIR, "*.csv")):
            for r in csv.DictReader(open(f)):
                ems.update(e.strip().lower() for e in [r["email"]] + r["other_emails"].split(";") if e.strip())
                doms.add(domain(r["website"]))
        fresh, nonfood, parked = [], 0, []
        for r in rows:
            if NOT_BRAND.search(domain(r["website"])) or PLATFORM_EMAIL.search(r["email"]) or \
                    is_service(r["brand"], r["website"]) or \
                    re.search(r"/password/?$", r["website"]):
                continue
            if food_class(r["brand"], r["website"], r.get("category", "")) != "food" or \
                    PET_FOOD.search(r["brand"] + " " + domain(r["website"])):
                nonfood += 1
                k = {r["email"].lower()} | {e.strip().lower() for e in r["other_emails"].split(";") if e.strip()}
                if not (k & ems or domain(r["website"]) in doms):
                    ems |= k
                    doms.add(domain(r["website"]))
                    parked.append(r)  # parked in nonfood_separate/, never mixed in and never deleted
                continue  # food, beverage and kitchen only (Justin, 2026-12-18)
            r["brand"] = clean_brand(r["brand"], r["website"])
            k = {r["email"].lower()} | {e.strip().lower() for e in r["other_emails"].split(";") if e.strip()}
            if k & ems or domain(r["website"]) in doms:
                continue
            ems |= k
            doms.add(domain(r["website"]))
            fresh.append(r)
        if nonfood:
            log(f"write_round: {nonfood} non-food rows kept out of the food round (food, beverage and kitchen only)")
        if len(fresh) + nonfood < len(rows):
            log(f"write_round: {len(rows) - len(fresh) - nonfood} rows already in an earlier round or not brands, dropped")
        rows = fresh
        n = next_round()
        if parked:
            park_nonfood(parked, n)
        if not rows:
            return
        path = os.path.join(OUT, f"uk_brands_round{n:02d}.csv")
        with open(path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            w.writeheader()
            w.writerows(rows)
        status()
        git_commit(f"UK lane: round {n:02d}, {len(rows)} new brands ({route})")
    log(f"round {n:02d}: {len(rows)} brands written" + ("" if os.environ.get("UK_NO_COMMIT") == "1" else " and pushed")
        + f" ({route})")


def park_nonfood(rows, n):
    """Non-food rows go to nonfood_separate/uk_nonfood_roundNN.csv (appended when that file already exists),
    so they are kept for a different outreach and never mixed into the food rounds.
    2027-01-01: write_round used to count and drop them; now they are parked as the standing rule says."""
    os.makedirs(NONFOOD_DIR, exist_ok=True)
    path = os.path.join(NONFOOD_DIR, f"uk_nonfood_round{n:02d}.csv")
    new = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        if new:
            w.writeheader()
        w.writerows(rows)
    log(f"write_round: {len(rows)} non-food rows parked in nonfood_separate/{os.path.basename(path)}")
    return path


def git_commit(msg):
    """Commit and push results/uk only, under the lock the Columbus lane also takes. UK_NO_COMMIT=1 leaves the
    files written but uncommitted (a supervised run that the caller commits itself)."""
    import fcntl
    if os.environ.get("UK_NO_COMMIT") == "1":
        log("git commit skipped (UK_NO_COMMIT=1)")
        return
    path = "muse-claude-handoffs/results/uk"
    with open("/tmp/hmm-partner-finder.git.lock", "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        subprocess.run(["git", "-C", REPO, "add", path], check=True)
        if subprocess.run(["git", "-C", REPO, "diff", "--cached", "--quiet", "--", path]).returncode == 0:
            return
        subprocess.run(["git", "-C", REPO, "commit", "-qm", msg + "\n\nCo-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>\n"
                        "Claude-Session: https://claude.ai/code/session_01YDdpQgmmn1DfyfSPQzXwa7", "--", path], check=True)
        for i in range(4):
            subprocess.run(["git", "-C", REPO, "pull", "-q", "--rebase", "--autostash", "origin", "main"])
            if subprocess.run(["git", "-C", REPO, "push", "-q", "origin", "HEAD:main"]).returncode == 0:
                return
            time.sleep(2 ** (i + 1))
        log("push failed")


def status():
    files = sorted(glob.glob(os.path.join(OUT, "uk_brands_round*.csv")))
    rows = [r for f in files for r in csv.DictReader(open(f))]
    cats = {}
    for r in rows:
        cats[r["category"]] = cats.get(r["category"], 0) + 1
    done = sum(1 for _ in open(DONE)) if os.path.exists(DONE) else 0
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-5)))
    lines = [f"# UK brand lane (Claude), status {now:%Y-%m-%d %I:%M %p} EST", "",
             f"**{len(rows)} new UK brands with a published, MX-checked email** in {len(files)} round files "
             f"(`uk_brands_roundNN.csv`). Sites checked so far: {done}.", "",
             "Every row: brand, live website, email published on the brand's own site (source_url is the page),",
             "UK signal on the site (postcode, +44, UK company details), MX record present. Research only: nothing",
             "was sent, no forms, no DMs.", "",
             "Deduped by email and by website domain against: au-ca-uk-food-brands-UK.csv and health-brands-UK.csv",
             "(the files the 5,262 send-ready list came from), us_master_emails.txt, earlier rounds, and the",
             "excluded brands (Gozney, Love Cocoa, Booja Booja), and Muse's suppression keys",
             "(results/uk/suppress_keys_part*.csv, read at every start). Rounds 01-18 were written before those keys",
             "arrived and were rechecked on 2026-12-17: 37 rows removed (listed in suppressed_from_rounds.csv).", "",
             "| Category | Brands |", "|---|---:|"]
    lines += [f"| {c} | {n} |" for c, n in sorted(cats.items(), key=lambda kv: -kv[1])]
    via = {}
    for r in rows:
        k = re.sub(r"\s*\(.*", "", r.get("found_via") or "")
        k = re.sub(r"CC-MAIN-\S+ ", "", k)
        via[k] = via.get(k, 0) + 1
    lines += ["", "| Route | Brands |", "|---|---:|"] + [f"| {k} | {n} |" for k, n in sorted(via.items(), key=lambda kv: -kv[1])]
    lines += ["", "## Food only (since Dec 18, 2026)", "",
              "Justin: keep non-food separate; this outreach is food, beverage and kitchen / cookware only. The",
              "non-food rows found before that (15,837) are parked in nonfood_separate/ (nothing deleted) and every",
              "new round is filtered to food before it is written. Routes below marked lifestyle are stopped; mixed",
              "routes now run on food codes only (Companies House pass 2 without perfume and jewellery, pass 6 food",
              "sales agents only, pass 9 food market stalls only).",
              "", "## Routes", "",
              "1. **Overture Maps places** (open map data): GB places in 44 brand-like categories that list a website;",
              "   each brand's own homepage plus contact, about, wholesale, trade, press and partner pages.",
              "2. **Common Crawl** (open web archive, 3 most recent crawls): .uk contact, about, wholesale and press",
              "   pages on sites whose name has a food, drink or lifestyle word. The archived page gives the email;",
              "   the live homepage is then checked once so dead sites are dropped.",
              "3. **Food and drink directories** (22 member, regional food body, show and trade lists, e.g. Roasterlist,",
              "   Sussex, Wales, Hampshire Fare, Kent, Beer Today, Speciality Food, LFM, Borough Market, SWA, Free From):",
              "   each listed brand's own website is crawled for its published email.",
              "4. **Web Data Commons** (schema.org email records extracted from Common Crawl, LocalBusiness,",
              "   Restaurant, Organization and Product): .uk sites whose live homepage is a food or drink business.",
              "5. **FSA food hygiene register** (Open Government Licence): every Manufacturer/packer, Importer/exporter",
              "   and Farmer/grower (16,416). The website is found from the name and accepted only if the site shows",
              "   the same postcode or phone; then crawled for its published email.",
              "6. **Companies House** (Basic Company Data, Open Government Licence): 29,696 active companies with a",
              "   food or drink manufacturing SIC code (10xxx, 11xxx). Website found from the name, accepted only if the",
              "   site shows the registered postcode; then crawled for its published email.",
              "7. **SALSA approved supplier directory** (small UK food and drink producers): each public supplier",
              "   profile gives the website and email; the brand's own site is crawled and MX-checked.",
              "8. Directories added from research: Specialist Cheesemakers, Love British Food, Surrey Hills, Visit",
              "   Lancashire, Somerset Farmers' Markets, Pasture for Life, Made in Britain, county vineyard trails and more.",
              "9. Research wave 2: Make It British round-ups, Free From Skincare finalists, UKFT members, Artisan Founder,",
              "   Highland Food & Drink, Scottish Food Guide, Dumfries & Galloway, Burghley exhibitors, Fairtrade brands,",
              "   Positive Luxury, Undiscovered Scotland, Wikidata breweries/wineries/distilleries and more.",
              "10. Overture widened to 74 categories; Common Crawl widened to 33 crawls (2024-10 to 2026-47), with a",
              "   second lifestyle lane (jewellery, fashion, beauty, home) on the same archive.",
              "11. **Companies House, second pass**: active food and drink wholesalers (tea, coffee, chocolate, wine,",
              "   specialist food), specialist food and drink shops, cosmetics and jewellery makers; website verified",
              "   by registered postcode, then crawled for a published email.",
              "12. **Companies House, third pass**: lifestyle makers (clothing, textiles, leather, soap, candles,",
              "   furniture) and online-only shops whose name says food, drink or a lifestyle product.",
              "13. **Directories wave 3**: Open Food Network, Real Bread Campaign map, SIBA brewery finder, Hampshire",
              "   Fare, Produced in Kent, Food & Drink Devon, London Farmers' Markets, Happerley, Specialist",
              "   Cheesemakers, Love From Scotland guides, Bath Farmers Market, Taste of Northumberland and more.",
              "14. **Directories wave 4**: FarmFirst county producers, Love British Food county directories,",
              "   Chocolatier.co.uk, Dorset and Shropshire Food & Drink, Food from Argyll, Edinburgh and Hampshire",
              "   farmers' markets, BBC Good Food Show, London Coffee Festival, Cake & Bake Show, Top Drawer, Find a",
              "   Maker, Cockpit Studios, Design Nation, Craft NI, Ceramic Art London, Handmade in Britain, Made in",
              "   Cumbria, Visit Lancashire and Visit Worcestershire directories, Folksy maker shops.",
              "15. **Web Data Commons, older releases** (2023-12 and 2022-12): schema.org email records of .uk",
              "   food and lifestyle sites that may have dropped out of the 2024 extraction. Checked and retired:",
              "   1 new brand in 2.5 hours (nearly all of its domains were already on the list).",
              "16. **Companies House, fourth pass**: farms and growers (crops, fruit, dairy, livestock, mixed",
              "   farming, fish farming) whose name says food (farm, vineyard, dairy, honey, meat...), website",
              "   verified by registered postcode. Nurseries, lawn firms, aviaries and contractors excluded.",
              "17. **Companies House, fifth pass**: cosmetics and jewellery retailers, and gift or homeware shops",
              "   whose name says a lifestyle or food product.",
              "18. **Companies House, sixth pass**: brand wholesalers (perfume and cosmetics, watches and",
              "   jewellery, clothing and footwear, household goods) and food and drink sales agents.",
              "19. **Companies House, seventh pass**: household ceramics and pottery, glassware, stationery and",
              "   paper goods, toys and games, sports goods and cutlery makers.",
              "20. **Companies House, eighth pass**: independent clothing and footwear boutiques, homeware,",
              "   furniture and lighting shops, and toy shops.",
              "21. **Companies House, ninth pass**: market stall traders, independent gift and sports shops,",
              "   florists, and fashion and product designers whose company name says a product.",
              "22. **Web Data Commons sites, crawled live** (from 2026-12-19): about 8,500 food-word .uk domains",
              "   that publish schema.org Product or Organization markup, not yet on the list, each crawled for an",
              "   email on its own domain. UK-addressed .com sites from the Auto-GTM .com crawl (UK postcode plus",
              "   +44 or a UK country name on the homepage) land here too. Venues, shops, services and non-food",
              "   pages (clothing, camping, charities) are dropped; names come from the page title or the domain.",
              "23. **UK IPO trade mark owners** (from 2026-12-19): registered UK marks filed since 2013 in the food",
              "   and drink classes (29, 30, 32, 33), about 13,000 owners (IPO open data, Open Government Licence).",
              "   The brand site is found from the mark or company name and kept only when its domain carries that",
              "   name and its own pages show the company name with Ltd / Limited / plc and a UK address or phone.",
              "24. **Brands hiring marketing staff** (from 2026-12-30): schema.org JobPosting markup in Web Data",
              "   Commons 2024-12; UK marketing, brand, social, partnerships, PR and ecommerce roles. The employer's",
              "   own published url (or careers domain carrying its name) is crawled; recruiters and job boards skipped.",
              "25. **Retail range reviews** (from 2026-12-30): Grocery Gazette news posts (2025 on) where a brand",
              "   secures or lands a listing at a UK retailer or launches a new line; the brand's own site linked",
              "   from the article (else found from the brand named in the headline) must read as food or drink",
              "   and show a UK address or phone. 2023-2024 posts (short editorial slugs) are taken when the slug",
              "   names a product, range or brand and not corporate news; publishers, research firms, trade bodies,",
              "   charities and awards sites linked from a story are not brands and are left out.",
              "Every round passes a final check: not already in an earlier round, not a service business (salon,",
              "clinic, therapist), not a college, council or media site, website not a closed shop page.",
              "Checked and dropped: Great Taste (bot check), asp.events list pages (the detail pages and exhibitor sitemaps are used instead),",
              "wholesaler brand pages (no links), sites behind 403 or Cloudflare."]
    path = os.path.join(OUT, "STATUS.md")
    # The dated run lines each scheduled run appends live under "## Run log": keep them when regenerating.
    old = open(path).read() if os.path.exists(path) else ""
    keep = old[old.index("## Run log"):].rstrip("\n") if "## Run log" in old else "## Run log"
    open(path, "w").write("\n".join(lines) + "\n\n" + keep + "\n")


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-minutes", type=float, default=100)
    ap.add_argument("--round-size", type=int, default=250)
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--extra", action="store_true", help="lower-confidence and email-only Overture places")
    ap.add_argument("--extra2", action="store_true", help="caterers, cookware shops and grocers")
    ap.add_argument("--extra3", action="store_true", help="food-named places in general categories")
    ap.add_argument("--osm", action="store_true", help="OpenStreetMap craft makers (breweries, roasters, ...)")
    ap.add_argument("--osm-shops", action="store_true", help="OpenStreetMap speciality food shops")
    a = ap.parse_args()
    t0 = time.time()
    os.makedirs(CACHE, exist_ok=True)
    mx = validate.MXChecker(os.path.join(CACHE, "mx.jsonl"))
    em_known, dom_known = known()
    log(f"dedupe base: {len(em_known)} emails, {len(dom_known)} domains")
    done = set()
    if os.path.exists(DONE):
        done = {json.loads(l)["d"] for l in open(DONE)}
    order = {c: i for i, c in enumerate(CATEGORIES)}
    if a.osm_shops:
        import osm_makers
        a.extra = True
        places = [{**m, "category": OSM_SHOP_CAT.get(m["craft"], "specialty_foods_store")}
                  for m in osm_makers.makers("GB", "shop")]
    elif a.osm:
        import osm_makers
        a.extra = True  # same food checks as the lower-confidence pass
        places = [{**m, "category": OSM_CAT.get(m["craft"], "b2b_food_products")} for m in osm_makers.makers("GB")]
    elif a.extra3:
        a.extra = a.extra2 = True  # same checks as the other passes
        places = overture_extra3()
    elif a.extra2:
        a.extra = True  # same checks as the lower-confidence pass
        places = overture_extra2()
    else:
        places = sorted(overture_extra() if a.extra else overture_brands(), key=lambda r: order.get(r["category"], 99))
    todo, seen = [], set()
    for p in places:
        d = domain(p["website"])
        if not d or d in seen or d in done or d in dom_known or SKIP_HOST.search(d) or "." not in d:
            continue
        seen.add(d)
        todo.append(p)
    log(f"{len(todo)} new brand sites to check ({len(done)} already checked)")
    pending = os.path.join(CACHE, "pending_osm_shops.jsonl" if a.osm_shops else "pending_osm.jsonl" if a.osm else "pending_extra3.jsonl" if a.extra3 else "pending_extra2.jsonl" if a.extra2 else "pending_extra.jsonl" if a.extra else "pending.jsonl")  # rows found but not yet in a round file (survive a kill)
    batch = [json.loads(l) for l in open(pending)] if os.path.exists(pending) else []
    if len(batch) >= a.round_size:
        write_round(batch)
        batch = []
        open(pending, "w").close()

    def work(p):
        return p, crawl(p["website"])

    with cf.ThreadPoolExecutor(a.workers) as ex:
        futs = []
        it = iter(todo)
        for p in it:
            futs.append(ex.submit(work, p))
            if len(futs) >= a.workers * 4:
                break
        while futs:
            f = futs.pop(0)
            p, rec = f.result()
            if time.time() - t0 < a.max_minutes * 60:
                nxt = next(it, None)
                if nxt:
                    futs.append(ex.submit(work, nxt))
            d = domain(p["website"])
            with open(DONE, "a") as fh:
                fh.write(json.dumps({"d": d, "s": rec["status"], "n": len(rec["found"])}) + "\n")
            if rec["status"] != "ok" or not (rec["uk"] or d.endswith(".uk") or p["postcode"]):
                continue
            if (a.osm or a.osm_shops) and not (UK_POSTCODE.match(p["postcode"].strip()) or d.endswith(".uk")
                                               or p["phone"].strip().startswith("+44")):
                continue  # OSM map tiles reach Ireland, Belgium and France
            fd = domain(rec["final"])
            if fd in dom_known and fd != d:
                continue
            if p["category"] == "farm" and not farm_is_food(p["name"], rec.get("title") or ""):
                continue
            if p["category"] == "kitchen_supply_store" and (not COOKWARE.search(rec.get("title") or "")
                                                            or FITTED.search(p["name"] + " " + (rec.get("title") or ""))):
                continue  # cookware shops only, not kitchen fitters
            if a.extra and p["category"] != "kitchen_supply_store" and not (FARM_FOOD.search(p["name"] + " " + (rec.get("title") or "")) or EXTRA_FOOD.search(
                    p["name"] + " " + (rec.get("title") or ""))):
                continue  # lower-confidence map rows: the name or title must read as food or drink
            if a.extra and EXTRA_NOT.search(p["name"] + " " + (rec.get("title") or "")):
                continue
            if not name_on_site(p["name"], fd, rec.get("title") or ""):
                continue  # map data sometimes links another business's site
            src = {}
            for e, purl in rec["found"]:
                src.setdefault(emails.clean(e) or "", purl)
            good = [e for e in emails.valid_emails(list(src), [p["website"], rec["final"]])
                    if not emails.NO_OUTREACH.search(e) and e not in em_known]
            good = sorted(dict.fromkeys(good), key=rank)
            good = [e for e in good if mx.check(e) == "valid"]
            if not good:
                continue
            with lock:
                for e in good:
                    em_known.add(e)
                dom_known.update({d, fd})
            site = urllib.parse.urlunparse(urllib.parse.urlparse(rec["final"])._replace(query="", fragment=""))
            batch.append({"brand": p["name"], "website": site, "email": good[0],
                          "other_emails": "; ".join(good[1:4]), "category": CATEGORIES.get(p["category"]) or EXTRA2.get(p["category"]) or EXTRA3.get(p["category"], ""),
                          "city": p["city"], "region": p["region"], "country": "UK", "postcode": p["postcode"],
                          "phone": p["phone"], "source_url": src.get(good[0], rec["final"]),
                          "found_via": f"OpenStreetMap (shop={p['craft']})" if a.osm_shops else f"OpenStreetMap (craft={p['craft']})" if a.osm else f"Overture Maps{', third pass' if a.extra3 else ', second pass' if a.extra2 else ', lower-confidence or email-only' if a.extra else ''} ({p['category']})", "mx": "ok",
                          "verified_date": datetime.date.today().isoformat()})
            with open(pending, "a") as fh:
                fh.write(json.dumps(batch[-1]) + "\n")
            if len(batch) >= a.round_size:
                write_round(batch)
                batch = []
                open(pending, "w").close()
    if batch:
        write_round(batch)
        open(pending, "w").close()
    status()
    log("stopped (time limit or list exhausted)")


if __name__ == "__main__":
    main()
