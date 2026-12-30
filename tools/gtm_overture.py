"""Auto-GTM route 4 (2026-12-18): Overture Maps food and drink makers in the US, Canada, Australia, Ireland and
New Zealand.

Overture Maps places (open data, CDLA-Permissive) in maker categories: chocolatiers, coffee roasters, food product
makers, distilleries, bottled water and beverage makers, breweries, wineries, cideries. Each place lists its own
website, so no name matching is needed. Emails only on that site's own domain, marketing / partnerships / press
first, no HR, security, privacy or investor inboxes, MX checked, deduped against every list in results/.
Research only: nothing is sent or submitted.
"""
import argparse
import concurrent.futures as cf
import datetime
import json
import os
import re
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import gtm_hooks as gh  # noqa: E402
import gtm_off  # noqa: E402
import uk_brands as ub  # noqa: E402
from londonfood import emails, http, overture, validate  # noqa: E402

LIST = os.path.join(gh.CACHE, "overture_makers.json")
DONE = os.path.join(gh.CACHE, "overture_done.jsonl")
PENDING = os.path.join(gh.CACHE, "overture_pending.jsonl")
# small makers first; wineries and breweries (many are tasting rooms) last
LEAVES = {"chocolatier": "chocolate maker", "coffee_roastery": "coffee roaster", "b2b_food_products": "food maker",
          "food_and_beverage_exporter": "food maker", "distillery": "distillery", "cidery": "cidery",
          "meadery": "meadery", "bottled_water_company": "drinks maker", "beverage_supplier": "drinks maker",
          "brewery": "brewery", "winery": "winery"}
CHAIN = re.compile(r"^(coca-?cola|pepsi|keurig|nestl|anheuser|molson|miller|constellation|e\. ?& ?j\. gallo|"
                   r"treasury wine|diageo|pernod|bacardi|brown-?forman|beam|primo|culligan|sparkletts|"
                   r"poland spring|arrowhead|ozarka|deer park|zephyrhills|ice mountain|reddy ice|starbucks|"
                   r"lindt|godiva|see'?s candies|rocky mountain chocolate|kilwins|purdy|laura secord)", re.I)


PAY_HOST = re.compile(r"paypal|stripe|venmo|cash\.app|toasttab|clover|doordash|grubhub|yelp|chownow|"
                      r"order\.online|menufy|slicelife|bentobox|popmenu|spoton|reservebar|bourbonoutfitter|drizly|totalwine|"
                      r"wine\.com|caskers|flaviar|minibar|geni\.us|bit\.ly|linktr|questoapp|liquor|majesticwine|lepointdevente|eventbrite|ticket|digest|news|trust\.org|trustees|airnav|mynorth", re.I)


# drinks makers only: water stores, delivery, ice, bottlers and distributors share these two map categories
DIST = re.compile(r"distribut|imports?\b|importer|delivery|water ?store|store\b|shop\b|\bice\b|culligan|bottling|pepsi|"
                  r"coca-?cola|storage|trading|\.gov\b|service|suppl(y|ies)|wholesale|refill|spas?\b|tech\b|vending|"
                  r"purif|filtration|treatment|\bbev\b|beverage (co|company|inc)\b|wines? (\+|&|and) spirits", re.I)
DRINK_BRAND = re.compile(r"kombucha|seltzer|tequila|soda co|sodas|cocktail|coffee|tea\b|juice|cold brew|kefir|cider", re.I)


def makers():
    if os.path.exists(LIST):
        return json.load(open(LIST))
    rel = overture.latest_release()
    con = overture.connect()
    places = overture.files(rel, "places", "place")
    leaves = ", ".join(f"'{x}'" for x in LEAVES)
    cur = con.execute(f"""SELECT names.primary, taxonomy.primary, websites[1], addresses[1].locality,
        addresses[1].region, addresses[1].country
        FROM read_parquet({places!r})
        WHERE addresses[1].country IN ('US', 'CA', 'AU', 'IE', 'NZ') AND websites IS NOT NULL
          AND confidence >= 0.5 AND coalesce(operating_status, 'open') = 'open' AND taxonomy.primary IN ({leaves})""")
    order = {k: i for i, k in enumerate(LEAVES)}
    rows = sorted(({"name": n, "leaf": l, "website": w, "city": c or "", "region": r or "", "country": cc}
                   for n, l, w, c, r, cc in cur.fetchall() if n and w), key=lambda x: order[x["leaf"]])
    json.dump(rows, open(LIST, "w"))
    gh.log(f"Overture makers route: {rel}: {len(rows)} places listed")
    return rows


LIST2 = os.path.join(gh.CACHE, "overture_makers2.json")
STORE = re.compile(r"(\bmarkets?\b|market\.|marketplace|grocer|supermarket|co-?op\b|cooperative|\.coop\b|"
                   r"\bmart\b|halal meat|meat market|butcher shop|natural foods|whole foods|shoppe|convenience|"
                   r"coffee house|\bcafe\b|\bdeli\b|food ?service distribut)", re.I)
MAKER = re.compile(r"(\bmade\b|\bmakers?\b|handcrafted|small.batch|roaster|distillery|brewery|winery|cidery|"
                   r"meadery|chocolatier|manufactur|our products|farmers.? market|artisan|home.?made|house.?made|roast|"
                   r"creamery|confection|fudge|toffee|truffles)", re.I)
FOOD_NAME = (r"\b(foods?|bakery|bakers|baking|brew\w*|distill\w*|chocolate\w*|coffee|roast\w*|tea|sauces?|spices?|"
             r"cheese|dairy|creamery|meats?|smokehouse|jerky|preserves|confection\w*|candy|snacks?|drinks|beverages?|"
             r"gin|cider|juice|honey|granola|pasta|salsa|seasonings?|kombucha|bbq|ice cream|gelato|cookies?|"
             r"popcorn|nuts|tortillas?|pickles?|kitchen|provisions)\b")


def makers2():
    """Second pass: the same maker categories at confidence 0.3 to 0.5, and food-named companies filed under
    generic manufacturer / food product categories (confidence 0.5 and up)."""
    if os.path.exists(LIST2):
        return json.load(open(LIST2))
    con = overture.connect()
    places = overture.files(overture.latest_release(), "places", "place")
    leaves = ", ".join(f"'{x}'" for x in LEAVES)
    cur = con.execute(f"""SELECT names.primary, taxonomy.primary, websites[1], addresses[1].locality,
        addresses[1].region, addresses[1].country
        FROM read_parquet({places!r})
        WHERE addresses[1].country IN ('US', 'CA', 'AU', 'IE', 'NZ') AND websites IS NOT NULL
          AND coalesce(operating_status, 'open') = 'open'
          AND ((taxonomy.primary IN ({leaves}) AND confidence >= 0.3 AND confidence < 0.5)
               OR (taxonomy.primary IN ('manufacturer', 'food_beverage_distributor', 'wholesaler',
                                        'food_and_beverage_store', 'specialty_foods_store')
                   AND confidence >= 0.5 AND regexp_matches(lower(names.primary), '{FOOD_NAME}')))""")
    rows = [{"name": n, "leaf": l if l in LEAVES else "b2b_food_products", "website": w, "city": c or "",
             "region": r or "", "country": cc, "orig": l} for n, l, w, c, r, cc in cur.fetchall() if n and w]
    json.dump(rows, open(LIST2, "w"))
    gh.log(f"Overture makers route, second pass: {len(rows)} places listed")
    return rows


LIST3 = os.path.join(gh.CACHE, "overture_makers3.json")
MAKER_NAME = (r"(roasters|roasting co|creamery|chocolates|confections|confectionery|smokehouse|jerky|kombucha|"
              r"hot sauce|sauce co|preserves|apiary|apiaries|honey|spice co|spices|tea co|teas\b|"
              r"granola|salsa co|pickles\b|toffee|fudge|caramels|bakehouse|provisions co|food co\b|foods inc|"
              r"foods llc|food company|foods ltd|foods pty|beverage co|drinks co|syrup|maple syrup|sugarhouse|olive oil|seasoning|"
              r"rubs\b|mustard|cidery|meadery|distillery|brewing co|winery)")


P3_CATS = ", ".join(f"'{x}'" for x in (
    "b2b_food_products", "farm", "candy_store", "coffee_and_tea_supplies", "herb_and_spice_store", "tea_wholesaler",
    "spices_wholesaler", "seafood_wholesaler", "meat_wholesaler", "olive_oil_store", "agriculture", "food_and_drink",
    "manufacturer", "food_beverage_distributor", "wholesaler", "agricultural_service", "beekeeper", "orchard",
    "dairy_farm", "ranch", "honey_farm", "food", "food_service"))


def makers3():
    """Third pass: any open place (confidence 0.5 and up, any category except restaurants, cafes, bars and
    stores) whose name says it makes food or drink, e.g. "... Roasters", "... Creamery", "... Foods LLC"."""
    if os.path.exists(LIST3):
        return json.load(open(LIST3))
    con = overture.connect()
    places = overture.files(overture.latest_release(), "places", "place")
    cur = con.execute(f"""SELECT names.primary, taxonomy.primary, websites[1], addresses[1].locality,
        addresses[1].region, addresses[1].country
        FROM read_parquet({places!r})
        WHERE addresses[1].country IN ('US', 'CA', 'AU', 'IE', 'NZ') AND websites IS NOT NULL
          AND coalesce(operating_status, 'open') = 'open' AND confidence >= 0.5
          AND regexp_matches(lower(names.primary), '{MAKER_NAME}')
          AND taxonomy.primary IN ({P3_CATS})""")
    rows = [{"name": n, "leaf": l if l in LEAVES else "b2b_food_products", "website": w, "city": c or "",
             "region": r or "", "country": cc, "orig": l or "", "pass3": 1} for n, l, w, c, r, cc in cur.fetchall() if n and w]
    json.dump(rows, open(LIST3, "w"))
    gh.log(f"Overture makers route, third pass: {len(rows)} places listed")
    return rows


OSM_LEAF = {"brewery": "brewery", "cider": "cidery", "cider_maker": "cidery", "distillery": "distillery",
            "winery": "winery", "winemaker": "winery", "vineyard": "winery", "mead": "meadery", "meadery": "meadery",
            "confectionery": "chocolatier", "chocolate": "chocolatier", "chocolatier": "chocolatier",
            "chocolate_maker": "chocolatier", "coffee_roaster": "coffee_roastery"}


def osm_list(kind="craft"):
    """OpenStreetMap craft makers (or, with kind="shop", chocolate, coffee, tea, cheese and spice shops whose site
    says they make their own) with a website in the US, CA, AU, IE and NZ (strict food-site check)."""
    import osm_makers
    rows = []
    for cc in ("NZ", "IE", "AU", "CA", "US"):
        try:
            ms = osm_makers.makers(cc, kind)
        except RuntimeError as e:  # Overpass busy: this country waits for the next run
            gh.log(f"OpenStreetMap makers route: {e}")
            continue
        for m in ms:
            if kind == "shop" and m["craft"] not in ("chocolate", "confectionery", "coffee", "tea", "cheese", "spices",
                                                     "pasta", "honey"):
                continue
            rows.append({"name": m["name"], "leaf": OSM_LEAF.get(m["craft"], "coffee_roastery" if m["craft"] == "coffee"
                                                                  else "b2b_food_products"),
                         "website": m["website"], "city": m["city"], "region": m["region"], "country": cc,
                         "orig": f"osm {kind}={m['craft']}", "pass3": 1, "shop": kind == "shop"})
    gh.log(f"OpenStreetMap makers route: {len(rows)} places listed")
    return rows


AWARDS = os.path.join(gh.CACHE, "awards_list.json")
US_STATES = {"Alabama": "AL", "Alaska": "AK", "Arizona": "AZ", "Arkansas": "AR", "California": "CA", "Colorado": "CO",
             "Connecticut": "CT", "Delaware": "DE", "Florida": "FL", "Georgia": "GA", "Hawaii": "HI", "Idaho": "ID",
             "Illinois": "IL", "Indiana": "IN", "Iowa": "IA", "Kansas": "KS", "Kentucky": "KY", "Louisiana": "LA",
             "Maine": "ME", "Maryland": "MD", "Massachusetts": "MA", "Michigan": "MI", "Minnesota": "MN",
             "Mississippi": "MS", "Missouri": "MO", "Montana": "MT", "Nebraska": "NE", "Nevada": "NV",
             "New Hampshire": "NH", "New Jersey": "NJ", "New Mexico": "NM", "New York": "NY", "North Carolina": "NC",
             "North Dakota": "ND", "Ohio": "OH", "Oklahoma": "OK", "Oregon": "OR", "Pennsylvania": "PA",
             "Rhode Island": "RI", "South Carolina": "SC", "South Dakota": "SD", "Tennessee": "TN", "Texas": "TX",
             "Utah": "UT", "Vermont": "VT", "Virginia": "VA", "Washington": "WA", "West Virginia": "WV",
             "Wisconsin": "WI", "Wyoming": "WY", "District of Columbia": "DC"}


BLAS = os.path.join(gh.CACHE, "blas_list.json")
BLAS_PDFS = ["2020/01/Blas-award-directory-2019w.pdf", "2018/11/2018-Directory.pdf",
             "2018/01/2017-Blas-na-hEireann-Buyers-Directory.pdf", "2016/11/2016-Directory-Winners-Finalists.pdf",
             "2015/11/Blas-na-hEireann-Buyers-Directory-2015.pdf", "2015/03/Buyers-Directory-2014-Winners.pdf"]
FREEMAIL = re.compile(r"@(gmail|hotmail|yahoo|outlook|live|icloud|eircom|aol|msn|me|googlemail)\.", re.I)


def blas_list():
    """Blas na hEireann (Irish Food Awards) winners and finalists from the published buyers' directories (PDF):
    producer name, county and the website behind the producer's business email domain.

    Retired 2026-12-30 (robots audit): irishfoodawards.com now answers 403 to robots.txt and every page, so the
    directories are not fetched or used any more. Rows already written (50) are kept."""
    return []
    if os.path.exists(BLAS):
        return json.load(open(BLAS))
    import subprocess, tempfile
    rows, seen = [], set()
    for rel in BLAS_PDFS:
        url = "https://www.irishfoodawards.com/wp-content/uploads/" + rel
        with tempfile.TemporaryDirectory() as td:
            pdf = os.path.join(td, "d.pdf")
            try:
                urllib.request.urlretrieve(url, pdf)
                txt = subprocess.run(["pdftotext", "-layout", pdf, "-"], capture_output=True, text=True,
                                     timeout=300).stdout
            except Exception:
                continue
        lines = txt.splitlines()
        for i, ln in enumerate(lines):
            for m in re.finditer(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)", ln):
                e, dom = m.group(0), m.group(1).lower()
                if FREEMAIL.search(e) or "irishfoodawards" in dom or dom in seen:
                    continue
                # the column starts where the text chunk holding the email starts (after a run of 3+ spaces)
                gaps = [g.end() for g in re.finditer(r"\s{3,}", ln[:m.start()])]
                col = gaps[-1] if gaps else len(ln[:m.start()]) - len(ln[:m.start()].lstrip())
                block = []
                for k in range(i - 1, max(-1, i - 10), -1):
                    seg = re.split(r"\s{3,}", lines[k][max(0, col - 2):col + 70].strip())[0].strip()
                    if not seg or "irishfoodawards" in seg:
                        break
                    block.insert(0, seg)
                name = next((b for b in block if not re.match(r"(\d|tel|mob|m:|t:|e:|www|ph)", b, re.I)
                             and not re.search(r"\d{3}", b)), "")
                cm = next((re.search(r"Co\.?\s*([A-Z][a-z]+)", b) for b in block if re.search(r"Co\.?\s*[A-Z][a-z]+", b)), None)
                city = ("Co. " + cm.group(1)) if cm else ""
                if name == name.upper():
                    name = name.title()
                if len(re.sub(r"[^A-Za-z]", "", name)) < 3 or re.search(
                        r"@|www\.|\broad\b|\bstreet\b|\bst\.|\bco\.? [a-z]+$|,.*,|\bm:|\bt:", name, re.I):
                    continue  # an address or contact line, not the producer's name
                seen.add(dom)
                rows.append({"name": name.replace("’S", "’s").replace("'S", "'s").strip(), "leaf": "b2b_food_products",
                             "website": "https://" + dom.removeprefix("www.") + "/", "city": city, "region": "",
                             "country": "IE", "orig": "award Blas na hEireann Irish Food Awards winner or finalist",
                             "pass3": 1, "award_src": "irishfoodawards.com"})
        time.sleep(2)
    json.dump(rows, open(BLAS, "w"))
    gh.log(f"Awards route: {len(rows)} Blas na hEireann producers listed")
    return rows


def awards_list():
    """Good Food Awards winners, every year on the public winners pages (brand, website, city and state), plus
    Blas na hEireann producers from the Irish Food Awards directories."""
    if os.path.exists(AWARDS):
        return json.load(open(AWARDS)) + blas_list()
    import html as _html
    rows, seen = [], set()
    for year in range(2011, 2027):
        try:
            _, page = http.get(f"https://www.goodfoodfdn.org/awards/winners/{year}/", timeout=40)
        except Exception:
            continue
        for w, n, place in re.findall(r'<a href="(https?://[^"]+)"[^>]*class="business-name">([^<]+)</a>\s*<br>\s*'
                                      r'<span class="city-state[^"]*">([^<]*)</span>', page):
            n = _html.unescape(n).strip()
            if (n, w) in seen:
                continue
            seen.add((n, w))
            city, _, st = _html.unescape(place).rpartition(",")
            rows.append({"name": n, "leaf": "b2b_food_products", "website": w, "city": city.strip(),
                         "region": US_STATES.get(st.strip(), st.strip()), "country": "US",
                         "orig": f"award Good Food Awards winner {year}", "pass3": 1})
        time.sleep(2)
    json.dump(rows, open(AWARDS, "w"))
    gh.log(f"Awards route: {len(rows)} Good Food Awards winners listed")
    return rows + blas_list()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-minutes", type=float, default=100)
    ap.add_argument("--round-size", type=int, default=100)
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--pass2", action="store_true")
    ap.add_argument("--pass3", action="store_true")
    ap.add_argument("--osm", action="store_true")
    ap.add_argument("--osm-shops", action="store_true")
    ap.add_argument("--awards", action="store_true")
    a = ap.parse_args()
    global PENDING
    if a.pass2:
        PENDING = os.path.join(gh.CACHE, "overture_pending2.jsonl")
    if a.pass3:
        PENDING = os.path.join(gh.CACHE, "overture_pending3.jsonl")
    if a.osm:
        PENDING = os.path.join(gh.CACHE, "osm_pending.jsonl")
    if a.osm_shops:
        PENDING = os.path.join(gh.CACHE, "osm_shops_pending.jsonl")
    if a.awards:
        PENDING = os.path.join(gh.CACHE, "awards_pending.jsonl")
    t0 = time.time()
    mx = validate.MXChecker(os.path.join(ub.CACHE, "mx.jsonl"))
    em_known, dom_known = gh.known()
    done = {json.loads(l)["d"] for l in open(DONE)} if os.path.exists(DONE) else set()
    todo, seen = [], set()
    for p in (awards_list() if a.awards else osm_list("shop") if a.osm_shops else osm_list() if a.osm else makers3() if a.pass3 else makers2() if a.pass2 else makers()):
        d = ub.domain(p["website"])
        if not d or "." not in d or PAY_HOST.search(d) or d in seen or d in done or d in dom_known or ub.SKIP_HOST.search(d) \
                or emails.is_aggregator(p["website"]) or CHAIN.search(p["name"]) or gh.GOV.search(p["name"]):
            continue
        seen.add(d)
        todo.append(p)
    gh.log(f"Overture makers route: {len(todo)} maker sites to check ({len(done)} already checked)")
    batch = [json.loads(l) for l in open(PENDING)] if os.path.exists(PENDING) else []

    def work(p):
        return p, ub.crawl(p["website"])

    found = 0
    with cf.ThreadPoolExecutor(a.workers) as ex:
        it = iter(todo)
        futs = [ex.submit(work, m) for m in [next(it, None) for _ in range(a.workers * 3)] if m]
        while futs:
            p, rec = futs.pop(0).result()
            if time.time() - t0 < a.max_minutes * 60:
                nxt = next(it, None)
                if nxt:
                    futs.append(ex.submit(work, nxt))
            d = ub.domain(p["website"])
            with open(DONE, "a") as fh:
                fh.write(json.dumps({"d": d, "s": rec["status"], "n": len(rec["found"])}) + "\n")
            if rec["status"] != "ok" or ub.domain(rec["final"]) != d:
                continue
            tld = d.rsplit(".", 1)[-1]
            if len(tld) == 2 and tld not in ("ca", "au", "ie", "nz", "us", "co", "io", "me"):
                continue
            title = rec.get("title") or ""
            if (p["leaf"] in ("bottled_water_company", "beverage_supplier") or p.get("orig") in (
                    "food_beverage_distributor", "wholesaler", "food_and_beverage_store", "specialty_foods_store")) \
                    and DIST.search(
                    p["name"] + " " + d + " " + title) and not DRINK_BRAND.search(p["name"]):
                continue
            if STORE.search(p["name"] + " " + d + " " + title) and not MAKER.search(p["name"] + " " + title):
                continue  # grocery, meat market or retail shop, not a maker brand
            if p.get("pass3") and not gh.food_site(p["website"], p["name"]):
                continue
            if p.get("shop") and not MAKER.search(p["name"] + " " + title):
                continue  # shops: only those that make their own (roasters, chocolatiers, ...)
            if not ub.name_on_site(p["name"], d, title):
                continue  # map data sometimes links another business's site
            if gtm_off.NOT_BRAND.search(title) or gtm_off.NOT_BRAND.search(p["name"]) \
                    or gh.NON_FOOD.search(title + " " + p["name"]):
                continue
            src = {}
            for e, purl in rec["found"]:
                src.setdefault(emails.clean(e) or "", purl)
            good = [e for e in src if e and (e.split("@")[1] == d or e.split("@")[1].endswith("." + d))
                    and not emails.NO_OUTREACH.search(e) and not gh.HR.search(e) and e not in em_known
                    and not gh.PLACEHOLDER.search(e)]
            good = [e for e in good if not re.match(r"(stay|bookings?|reservations?|rooms|events?|weddings?)@", e)]
            good = [e for e in sorted(dict.fromkeys(good), key=ub.rank) if mx.check(e) == "valid"]
            if not good:
                continue
            em_known.update(good)
            dom_known.add(d)
            batch.append({"name": p["name"], "email": good[0], "website": re.sub(r":(443|80)(?=/|$)", "", rec["final"].split("?")[0].split("#")[0]),
                          "city": p["city"], "country": p["country"], "category": LEAVES[p["leaf"]],
                          "contact_name": "", "role": "", "hook": "", "source": src.get(good[0], rec["final"]),
                          "instagram": "", "kind": "brand", "hook_url": "",
                          "found_via": (p["orig"][6:] + f" ({p.get('award_src', 'goodfoodfdn.org')})" if p.get("orig", "").startswith("award ") else
                                        f"OpenStreetMap ({p['orig'][4:] if '=' in p['orig'] else 'craft=' + p['orig'][4:]})" if p.get("orig", "").startswith("osm ")
                                        else f"Overture Maps ({p.get('orig') or p['leaf']})") + "; email on the maker's own site",
                          "mx": "ok", "verified_date": datetime.date.today().isoformat()})
            found += 1
            with open(PENDING, "a") as fh:
                fh.write(json.dumps(batch[-1]) + "\n")
            if len(batch) >= a.round_size:
                gh.write_round(batch, "food and drink makers (Overture Maps)")
                batch = []
                open(PENDING, "w").close()
    if batch:
        gh.write_round(batch, "food and drink makers (Overture Maps)")
        open(PENDING, "w").close()
    gh.log(f"Overture makers route: +{found} contacts this run")


if __name__ == "__main__":
    main()
