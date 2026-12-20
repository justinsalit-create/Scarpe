"""Auto-GTM route 8: Web Data Commons schema.org extractions (open research data built from Common Crawl) for
food and drink brands in Australia, New Zealand, Ireland and Canada.

Same method as the UK lane's route (uk_wdc.py): stream the WDC part files that hold food-word .au / .nz / .ie /
.ca domains, keep schema.org "email" values published in a site's own markup, then require the live homepage to
read as a food or drink brand (strict food-site check, no restaurants, cafes or bars) and the email to pass MX.
Organization, LocalBusiness and Product classes are read; restaurants, cafes, bars and hotels are dropped.
"""
import argparse
import concurrent.futures as cf
import datetime
import json
import os
import re
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import gtm_hooks as gh  # noqa: E402
import uk_brands as ub  # noqa: E402
import uk_cc  # noqa: E402
import uk_wdc  # noqa: E402
from londonfood import emails, http, validate  # noqa: E402

TLD_COUNTRY = {"au": "AU", "nz": "NZ", "ie": "IE", "ca": "CA"}
CLASSES = ["Organization", "LocalBusiness", "Product"]
DIR = os.path.join(gh.CACHE, "wdc")
DONE = os.path.join(DIR, "done.json")
PENDING = os.path.join(gh.CACHE, "wdc_pending.jsonl")
VENUE = re.compile(r"\b(restaurant|cafe|café|bistro|bar & grill|pub\b|hotel|motel|book a table|reservations?|"
                   r"takeaway|pizzeria|wedding venue|accommodation)\b", re.I)
CAT = [("coffee roaster", r"coffee|roast"), ("chocolate maker", r"choc|cocoa|confection|candy|lolly|lollies|fudge"),
       ("brewery", r"brew|beer"), ("distillery", r"distill|\bgin\b|whisk|vodka|\brum\b"),
       ("winery", r"wine|vineyard|winery"), ("cidery", r"cider"), ("tea brand", r"\btea"),
       ("food maker", r".")]
NOT_BRAND = re.compile(r"pickleball|grooming|mutts|\bpets?\b|\bdogs?\b|\bcats?\b|fish feed|prawn feed|animal feed|"
                       r"stock ?feed|apothecary|gardening|catering|caterer|traiteur|\bclub\b|functions|transformation|"
                       r"coaching|grocery|groceries|supermarket|chinese food|restaurant|takeaway|order delivery", re.I)


RETAIL = re.compile(r"liquor|wine ?(&|and) ?spirits|wine (shop|store|merchants?|cellar)|fine wines?\b|bottle ?shop|"
                    r"\bgrocer|grocery|health food (shop|store)|supermarket|marketplace|coffee ?house|espresso bar|"
                    r"tea ?house|tea ?room|food ?box|meal kit|\bdeli\b|convenience|\bwine bar|whisky merchants?|"
                    r"spirits merchants?|beer (shop|store)|craft beer store|wine online", re.I)


WINE_MAKER = re.compile(r"winery|vineyards?|cellar door|winemak|wine estate|\bestate\b|wine company|wines\b", re.I)
NOT_BRAND2 = re.compile(r"candles?|kitchen rentals?|food defense|bee homes|bee rescue|strategies|pool removal|woodworks|photo ?booth|food trailers?|guide service|retreat|sports grill|basket liners|sew shop|food walks|storage|racks?\b|consult|education|communicators|journeys|(wine|food|brewery|beer) tours?\b|\bcards?\b|"
                        r"\bpaw|companion|network|\bdirect\b|buy ?wines?|wines? ?online|winestore|wine ?(cow|envy|valet|"
                        r"station|square|central|republic|divine|wave|plus)|club\b|subscription box|gift baskets?|"
                        r"hampers?|vouchers?|equipment|packaging|soaps?\b|woollens|glass(es|ware)?\b|travel kits?|machines?\b|"
                        r"nutrition|protein (store|shop|powders?)|supplements?|juice bar|fast ?food|awards\b|decorating supplies|health shop|"
                        r"marketing|nappy|engineering|private chef|bird ?food|coffee ?shop|\bagency\b|"
                        r"\bmusic\b|branding|beer ?pong|\bart\b|\bdesign\b|allergy test|hygiene|\bluge\b|\bchef\b|"
                        r"phone|taprooms|gallery|card shop|spiking|accessor|association|industry|magazine|food ?bank|charity|"
                        r"non-?profit|\bhair\b|cabinets?|renovation|remodel|electrical|food carts?\b|commissary|"
                        r"drink ?(&|and) ?dine|ale ?house|nutritionist|creative studio|connections|drinkaware|"
                        r"4 ?less|for ?less|eatdrinkcheap|buy wine|school|nursery|dietitian|photograph|planners|\bmedia\b|"
                        r"tours\b|winetours|playbarn|saddlery|caves\b|plant cent|teacher|ceramics|care products|"
                        r"festival|\bfest\b|co-?op\b|foodcoop|food ?rescue|\bevents?\b|programs?\b|"
                        r"coffee ?(bar|lounge|school)|cafe ?bar|cafe\.|\bblog\b|diary\b|travel|fountains|aquatic|"
                        r"drinks van|beer bike|advocacy|dining|charters?\b|matters\b|cupboard|bath (and|&) body|\bpr\b|foodpr|"
                        r"soup kitchen|on the edge|foodbuy|photos|delivery\b|food market|plaice|takeaway|arcade|food ?hub|kebab|"
                        r"food ?security|collaborative|food ?trucks|\bnews\b|certification|courses?\b|\blab\b|kids\b|"
                        r"foodsafe|chefs\b|reptile|kitchen (and|&) bar|systems\b|e-?juice|vape|livestock|furniture|"
                        r"associates|portal\b|food cent(er|re)|ministry|food pantry|food ?share|justice|sommselect|\bcars?\b|"
                        r"brewpub|pizza (&|and) pasta|\binn\b|brewsterinn|\bbooks?\b|letters|sale\.com|foodstore|"
                        r"universestore|brew supply|cashmere|\bgolf|birdie|corkdelivers|plant ?food|fertili[sz]|\bsalon\b|"
                        r"landscap|foodscapes?|academy|beer ?spa|steak ?(&|and) ?seafood|seafood bar|castle|sportswear|"
                        r"\btogs\b|near ?me|icecreamnear", re.I)


NOT_FOOD_PAGE = re.compile(r"clothing|clothes|childrenswear|baby ?wear|fabrics?\b|camping|glamping|caravan|"
                           r"holiday (cottage|let|home)s?|food ?banks?|charity|jewellery|jewelry|skincare|cosmetics|"
                           r"wedding venue|self[- ]catering|mobile phone|music|art gallery|gift shop|drink spiking|"
                           r"design agency|branding agency|training course|private chef|caribbean cuisine|taprooms", re.I)


def page_summary(html):
    """Title plus meta description: what the site says it is."""
    t = re.search(r"<title[^>]*>(.*?)</title>", html or "", re.S | re.I)
    m = re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']*)', html or "", re.I)
    return " ".join(x.group(1) for x in (t, m) if x)


def wine_ok(text):
    """Wine-word sites must read as a winery (vineyard, cellar door, winemaker), not a shop or service."""
    if re.search(r"wine", text, re.I) and not re.search(r"winery|vineyard|cellar door|winemak", text, re.I):
        return False
    # Spirit-word sites must read as a distillery, not a bottle shop, glassware or gift seller.
    return not re.search(r"whiske?y|rum shop|spirits? (shop|safe|store)", text, re.I) or bool(re.search(r"distill", text, re.I))


def best_name(title, d):
    """The brand name: the title segment that matches the domain, else a name built from the domain."""
    import html as _html
    title = _html.unescape(_html.unescape(title or "")).strip()
    label = re.sub(r"[^a-z0-9]", "", d.split(".")[0].lower())
    for seg in re.split(r"\s+[|\-–—:•]\s+|\s*[|–—•]\s*", title):
        seg = re.sub(r"^(welcome to|home of|shop)\s+", "", seg.strip(" -"), flags=re.I)
        seg = re.sub(r"\s+(I|l)\s+(Home|Shop)$|\s+Home$", "", seg)
        comp = re.sub(r"[^a-z0-9]", "", seg.lower())
        hit = sum(len(w) for w in re.findall(r"[a-z0-9]+", seg.lower()) if len(w) >= 3 and w in label)
        # The segment must be mostly the brand: not a tagline that only contains the domain word
        # ("Kent Cobnuts For Sale Online", "Buy Premium Nuts Online UK").
        if 2 < len(seg) <= 60 and comp and (comp in label or (label in comp and len(comp) <= len(label) + 8)
                                            or (hit >= 0.5 * len(label) and hit >= 0.6 * len(comp))):
            return seg
    return " ".join(_split_label(w) for w in d.split(".")[0].split("-"))


SUFFIX = ("roasters", "roastery", "coffee", "tea", "teas", "wines", "wine", "winery", "vineyards", "foods", "food",
          "farms", "farm", "bakery", "bakehouse", "honey", "cakes", "kitchen", "chocolates", "chocolate", "brewing",
          "brewery", "distillery", "spirits", "kombucha", "co", "company", "organics", "organic", "nuts", "market",
          "seafoods", "seafood", "sauces", "spices", "creamery", "dairy", "drinks", "juice", "estate", "family",
          "biscuits", "beers", "brews", "water", "patisserie", "pantry", "kitchen", "snacks", "larder")


def _split_label(w):
    """moyeecoffee -> Moyee Coffee; meadowcreekfarms -> Meadowcreek Farms (one or two known end words)."""
    tail = []
    for _ in range(2):
        hit = next((x for x in SUFFIX if w.endswith(x) and len(w) > len(x) + 2), None)
        if not hit:
            break
        tail.insert(0, hit.capitalize() if hit != "co" else "Co")
        w = w[:-len(hit)]
    return " ".join([w.capitalize()] + tail)


def parts(cls):
    path = os.path.join(uk_wdc.DIR, f"{cls}_lookup.csv")  # same lookup files as the UK route
    if not os.path.exists(path):
        os.makedirs(uk_wdc.DIR, exist_ok=True)
        import urllib.request
        urllib.request.urlretrieve(uk_wdc.BASE + f"{cls}/{cls}_lookup.csv", path)
    import csv
    want = {}
    for r in csv.DictReader(open(path)):
        if r["tld"] in TLD_COUNTRY and uk_wdc.HOST_RX.search(r["pld"]) and not uk_cc.NOT_HOST.search(r["pld"]):
            want.setdefault(r["file_lookup"], set()).add(r["pld"])
    return want


US_ST = ("AL|AK|AZ|AR|CA|CO|CT|DE|DC|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|"
         "ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY")
CA_PROV = "AB|BC|MB|NB|NL|NS|NT|NU|ON|PE|QC|SK|YT"


def country_of(text):
    """Country from a homepage's own address or phone: US (City, ST 12345), Canada (A1A 1A1 postal code),
    Australia, New Zealand or Ireland. None when the page gives no clear sign."""
    t = text[:200_000]
    if re.search(rf"\b({CA_PROV}),?\s+[A-Z]\d[A-Z]\s?\d[A-Z]\d\b", t):
        return "CA"
    if re.search(rf",\s*({US_ST})\.?\s+\d{{5}}(-\d{{4}})?\b", t):
        return "US"
    if re.search(r"\b(NSW|VIC|QLD|WA|SA|TAS|ACT|NT)\s+\d{4}\b", t) and re.search(r"\+61|Australia", t):
        return "AU"
    if re.search(r"\+64[\s\d]", t) and re.search(r"New Zealand|\bNZ\b", t):
        return "NZ"
    if re.search(r"\b[A-Z]{1,2}\d[A-Z\d]?\s?\d[ABD-HJLNP-UW-Z]{2}\b", t) and \
            re.search(r"\+44[\s\d(]|United Kingdom|\bEngland\b|\bScotland\b|\bWales\b|Northern Ireland", t):
        return "UK"
    if re.search(r"\+353[\s\d]|\b[AC-FHKNPRTV-Y]\d{2}\s?[0-9AC-FHKNPRTV-Y]{4}\b.*Ireland|Co\. (Cork|Kerry|Clare|Galway|Mayo|Donegal|Wexford|Wicklow|Kilkenny|Tipperary|Limerick|Waterford|Meath|Louth|Kildare)", t):
        return "IE"
    return None


def completed(ex, fn, items, width, deadline):
    """Results as they finish (not in submit order, so one slow site never holds up the rest), keeping
    `width` jobs in flight until the deadline."""
    it = iter(items)
    futs = {ex.submit(fn, x) for x, _ in zip(it, range(width))}
    while futs:
        done, futs = cf.wait(futs, return_when=cf.FIRST_COMPLETED)
        for f in done:
            if time.time() < deadline:
                nxt = next(it, None)
                if nxt is not None:
                    futs.add(ex.submit(fn, nxt))
            yield f.result()


def crawl_domains(a):
    """Second mode: the WDC lookups list every food-word AU/NZ/IE/CA domain that publishes schema.org Product or
    Organization markup (online shops and brand sites). Crawl each site for an email on its own domain."""
    gen = getattr(a, "generic", False)
    com = getattr(a, "com", False) or gen  # generic TLDs work like .com: country from the site itself
    uk = getattr(a, "uk", False)
    done_path = os.path.join(DIR, "gen_done.jsonl" if gen else "com_done.jsonl" if com else
                             "uk_done.jsonl" if uk else "domains_done.jsonl")
    pend = os.path.join(gh.CACHE, "wdc_gen_pending.jsonl" if gen else "wdc_com_pending.jsonl" if com else "wdc_ukmode_pending.jsonl" if uk
                        else "wdc_domains_pending.jsonl")  # each mode its own queue (they run side by side)
    uk_pend = os.path.join(ub.CACHE, "wdc_uk_gen_pending.jsonl" if gen else "wdc_uk_com_pending.jsonl" if com
                           else "wdc_domains_pending.jsonl")
    uk_known = ub.known() if (uk or com) else (set(), set())
    uk_batch = [json.loads(line) for line in open(uk_pend)] if os.path.exists(uk_pend) else []
    t0 = time.time()
    mx = validate.MXChecker(os.path.join(ub.CACHE, "mx.jsonl"))
    em_known, dom_known = gh.known()
    done = {json.loads(line)["d"] for line in open(done_path)} if os.path.exists(done_path) else set()
    todo, seen = [], set()
    for cls in ("Product", "Organization", "LocalBusiness"):
        try:
            got = parts_com(cls, GENERIC if gen else ("com", "us")) if com else parts_uk(cls) if uk else parts(cls)
        except Exception as e:  # noqa: BLE001  (older releases may lack a class lookup)
            gh.log(f"WDC lookup {cls} not available ({e})")
            continue
        for plds in got.values():
            for d in sorted(plds):
                if d in seen or d in done or d in dom_known or d in uk_known[1] or ub.SKIP_HOST.search(d):
                    continue
                seen.add(d)
                todo.append((d, cls))
    (ub.log if uk else gh.log)(f"WDC domains route: {len(todo)} food-word "
           f"{'generic-TLD' if gen else '.com/.us' if com else '.uk' if uk else 'AU/NZ/IE/CA'} sites to check "
           f"({len(done)} already checked)")
    batch = [json.loads(line) for line in open(pend)] if os.path.exists(pend) else []

    def work(item):
        return item, ub.crawl(f"https://{item[0]}/")

    with cf.ThreadPoolExecutor(16) as ex:
        for (d, cls), rec in completed(ex, work, todo, 64, t0 + a.max_minutes * 60):
            with open(done_path, "a") as fh:
                fh.write(json.dumps({"d": d, "s": rec["status"]}) + "\n")
            if rec["status"] != "ok" or ub.domain(rec["final"]) != d:
                continue
            title = rec.get("title") or ""
            name = best_name(title, d)
            if VENUE.search(title + " " + d.replace("-", " ")) or re.search(r"bistro|brasserie|tavern|eatery", d) \
                    or gh.NON_FOOD.search(title + " " + name) or NOT_BRAND.search(title + " " + d) \
                    or RETAIL.search(title + " " + d.replace("-", " ")) or NOT_BRAND2.search(title + " " + d) \
                    or not wine_ok(title + " " + d):
                continue
            src = {}
            for e, purl in rec["found"]:
                src.setdefault(emails.clean(e) or "", purl)
            good = [e for e in src if e and (e.split("@")[1] == d or e.split("@")[1].endswith("." + d))
                    and not emails.NO_OUTREACH.search(e) and not gh.HR.search(e) and e not in em_known
                    and not gh.PLACEHOLDER.search(e) and "@www." not in e and e not in uk_known[0]]
            good = [e for e in sorted(dict.fromkeys(good), key=ub.rank) if mx.check(e) == "valid"]
            if not good or not gh.food_site(rec["final"], name):
                continue
            pc = None
            if com or uk:
                try:
                    _, home = http.get(rec["final"], timeout=15)
                except Exception:  # noqa: BLE001
                    continue
                if NOT_FOOD_PAGE.search(page_summary(home)):
                    continue
                text = emails.visible_text(home)
                cc = "UK" if uk else country_of(text)
                if not cc:
                    continue  # .com site with no address or phone that places it in a lane country
                pc = re.search(r"\b[A-Z]{1,2}\d[A-Z\d]?\s?\d[ABD-HJLNP-UW-Z]{2}\b", text)
            else:
                cc = TLD_COUNTRY[d.rsplit(".", 1)[-1]]
            em_known.update(good)
            dom_known.add(d)
            if cc == "UK":  # UK lane, not Auto-GTM: same round files and dedupe as the other UK routes
                uk_known[0].update(good)
                uk_known[1].add(d)
                site = rec["final"].split("?")[0].split("#")[0]
                uk_batch.append({"brand": name, "website": site, "email": good[0],
                                 "other_emails": "; ".join(good[1:4]), "category": uk_cc.category(d + " " + name),
                                 "city": "", "region": "", "country": "UK", "postcode": pc.group(0) if pc else "",
                                 "phone": "", "source_url": src.get(good[0], rec["final"]),
                                 "found_via": f"Web Data Commons {cls} site list (schema.org markup); "
                                              "email on the brand's own site",
                                 "mx": "ok", "verified_date": datetime.date.today().isoformat()})
                with open(uk_pend, "a") as fh:
                    fh.write(json.dumps(uk_batch[-1]) + "\n")
                if len(uk_batch) >= a.round_size:
                    ub.write_round(uk_batch, "Web Data Commons sites")
                    uk_batch = []
                    open(uk_pend, "w").close()
                continue
            cat = next(c for c, rx in CAT if re.search(rx, (d + " " + title).lower()))
            batch.append({"name": name, "email": good[0], "website": rec["final"].split("?")[0].split("#")[0],
                          "city": "", "country": cc, "category": cat,
                          "contact_name": "", "role": "", "hook": "", "source": src.get(good[0], rec["final"]),
                          "instagram": "", "kind": "brand", "hook_url": "",
                          "found_via": f"Web Data Commons {cls} site list (schema.org markup); email on the brand's own site",
                          "mx": "ok", "verified_date": datetime.date.today().isoformat()})
            with open(pend, "a") as fh:
                fh.write(json.dumps(batch[-1]) + "\n")
            if len(batch) >= a.round_size:
                gh.write_round(batch, "food and drink brands (Web Data Commons sites)")
                batch = []
                open(pend, "w").close()
    if batch:
        gh.write_round(batch, "food and drink brands (Web Data Commons sites)")
        open(pend, "w").close()
    if uk_batch:
        ub.write_round(uk_batch, "Web Data Commons sites")
        open(uk_pend, "w").close()


def _lookup(cls):
    path = os.path.join(uk_wdc.DIR, f"{cls}_lookup.csv")
    if not os.path.exists(path):
        import urllib.request
        os.makedirs(uk_wdc.DIR, exist_ok=True)
        urllib.request.urlretrieve(uk_wdc.BASE + f"{cls}/{cls}_lookup.csv", path + ".part")
        os.replace(path + ".part", path)
    return path


def parts_uk(cls):
    """Food-word .uk domains in the WDC lookup (UK lane: crawled live, not only their schema.org markup)."""
    import csv
    _lookup(cls)
    want = {}
    for r in csv.DictReader(open(os.path.join(uk_wdc.DIR, f"{cls}_lookup.csv"))):
        if r["tld"] == "uk" and uk_wdc.HOST_RX.search(r["pld"]) and not uk_cc.NOT_HOST.search(r["pld"]):
            want.setdefault(r["file_lookup"], set()).add(r["pld"])
    return want


GENERIC = ("net", "co", "shop", "coffee", "info", "store", "wine", "cafe", "biz", "online", "io", "me",
           "bio", "kitchen", "beer", "farm", "london", "scot", "wales", "cymru", "tea", "pizza", "cooking", "bar",
           "vin", "organic", "eco", "food", "recipes", "delivery", "restaurant", "health", "life", "world", "global")


def parts_com(cls, tlds=("com", "us")):
    """Food-word .com and .us domains in the WDC lookup (country checked later from the site itself)."""
    import csv
    _lookup(cls)
    want = {}
    for r in csv.DictReader(open(os.path.join(uk_wdc.DIR, f"{cls}_lookup.csv"))):
        if r["tld"] in tlds and uk_wdc.HOST_RX.search(r["pld"]) and not uk_cc.NOT_HOST.search(r["pld"]):
            want.setdefault(r["file_lookup"], set()).add(r["pld"])
    return want


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-minutes", type=float, default=100)
    ap.add_argument("--round-size", type=int, default=100)
    ap.add_argument("--domains", action="store_true", help="crawl the listed sites instead of streaming markup")
    ap.add_argument("--com", action="store_true", help="with --domains: .com and .us sites, country from the site")
    ap.add_argument("--uk", action="store_true", help="with --domains: .uk sites, written to the UK lane")
    ap.add_argument("--generic", action="store_true", help="with --domains: generic TLDs (.org, .net, .co, .shop...)")
    ap.add_argument("--release", default="2024-12", help="with --domains: WDC release whose lookups list the sites")
    a = ap.parse_args()
    if a.release != "2024-12":  # older lookups list sites that dropped out of the newest extraction
        uk_wdc.BASE = uk_wdc.ROOT.format(a.release)
        uk_wdc.DIR = os.path.join(ub.CACHE, f"wdc_{a.release}")
    if a.domains:
        return crawl_domains(a)
    os.makedirs(DIR, exist_ok=True)
    t0 = time.time()
    mx = validate.MXChecker(os.path.join(ub.CACHE, "mx.jsonl"))
    em_known, dom_known = gh.known()
    done = json.load(open(DONE)) if os.path.exists(DONE) else []
    batch = [json.loads(line) for line in open(PENDING)] if os.path.exists(PENDING) else []
    for cls in CLASSES:
        want = parts(cls)
        gh.log(f"WDC {cls}: {len(want)} parts with food-word AU/NZ/IE/CA domains "
               f"({sum(len(v) for v in want.values())} domains)")
        for part, plds in sorted(want.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            key = f"{cls}/{part}"
            if key in done:
                continue
            if time.time() - t0 > a.max_minutes * 60:
                gh.log("WDC: time limit")
                if batch:
                    gh.write_round(batch, "food and drink brands (Web Data Commons)")
                    open(PENDING, "w").close()
                return
            plds = {p for p in plds if p not in dom_known}
            try:
                hits = uk_wdc.stream(cls, part, plds) if plds else {}
            except Exception as e:  # noqa: BLE001
                gh.log(f"WDC {key} failed ({e}); will retry next run")
                continue
            found = 0
            for dom, (ems, page) in hits.items():
                good = [e for e in emails.valid_emails(list(ems), [f"https://{dom}"])
                        if not emails.NO_OUTREACH.search(e) and not gh.HR.search(e) and e not in em_known
                        and not gh.PLACEHOLDER.search(e) and (e.split("@")[1] == dom or e.split("@")[1].endswith("." + dom))]
                good = [e for e in sorted(dict.fromkeys(good), key=ub.rank) if mx.check(e) == "valid"]
                if not good:
                    continue
                try:
                    final, home = http.get(f"https://{dom}/", timeout=15)
                except Exception:  # noqa: BLE001
                    continue
                if emails.site_status(home) != "ok" or ub.domain(final) != dom:
                    continue
                t = uk_cc.NAME_RX.search(home)
                title = re.sub(r"\s+", " ", t.group(1)).strip() if t else ""
                name = re.split(r"\s+[|\-–:]\s+", title)[0][:80] if title else ""
                if name.lower() in ("home", "homepage", "welcome", "shop", ""):
                    name = dom.split(".")[0].replace("-", " ").title()
                if VENUE.search(title) or not gh.food_site(final, name) or gh.NON_FOOD.search(title) \
                        or NOT_BRAND.search(title + " " + dom) or RETAIL.search(title + " " + dom) \
                        or NOT_BRAND2.search(title + " " + dom) or not wine_ok(title + " " + dom) \
                        or NOT_FOOD_PAGE.search(page_summary(home)):
                    continue
                cc = TLD_COUNTRY[dom.rsplit(".", 1)[-1]]
                em_known.update(good)
                dom_known.add(dom)
                site = urllib.parse.urlunparse(urllib.parse.urlparse(final)._replace(query="", fragment=""))
                cat = next(c for c, rx in CAT if re.search(rx, (dom + " " + title).lower()))
                batch.append({"name": name, "email": good[0], "website": site, "city": "", "country": cc,
                              "category": cat, "contact_name": "", "role": "", "hook": "", "source": page,
                              "instagram": "", "kind": "brand", "hook_url": "",
                              "found_via": f"Web Data Commons schema.org {cls} email (site's own markup)",
                              "mx": "ok", "verified_date": datetime.date.today().isoformat()})
                found += 1
                with open(PENDING, "a") as fh:
                    fh.write(json.dumps(batch[-1]) + "\n")
                if len(batch) >= a.round_size:
                    gh.write_round(batch, "food and drink brands (Web Data Commons)")
                    batch = []
                    open(PENDING, "w").close()
            done.append(key)
            json.dump(done, open(DONE, "w"))
            gh.log(f"WDC {key}: {len(plds)} candidate domains, {len(hits)} with an email, +{found} brands")
    if batch:
        gh.write_round(batch, "food and drink brands (Web Data Commons)")
        open(PENDING, "w").close()


if __name__ == "__main__":
    main()
