"""UK brand lane, route 5: Food Standards Agency hygiene-rating open data (Open Government Licence).

Every UK food business registered with a council is in the FHRS. Business type "Manufacturers/packers" (plus
"Importers/Exporters" and "Farmers/growers") lists the food makers: name, address, postcode, no website. For
each one the website is found by name (candidate domains from the name, then the site must show the business's
postcode or phone, as in the London venue pipeline: tools never guess a website without that proof). The site is
then checked like every other UK route (own-domain email, MX, dedupe) and written to round files.
"""
import argparse
import concurrent.futures as cf
import datetime
import glob
import json
import os
import re
import sys
import time
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
from londonfood import discover, emails, http, validate  # noqa: E402
import uk_brands as ub  # noqa: E402

TYPES = {7839: "Food producer", 14: "Food producer", 7838: "Farm & farm shop"}
API = "https://api.ratings.food.gov.uk/Establishments?businessTypeId={t}&pageSize=1000&pageNumber={n}"
LIST = os.path.join(ub.CACHE, "fhrs_makers.json")
DONE = os.path.join(ub.CACHE, "fhrs_done.jsonl")
SKIP_NAME = re.compile(r"\b(school|academy|hospital|nhs|prison|council|church|club|hotel|nursery|care home|"
                       r"tesco|sainsbury|asda|morrisons|aldi|lidl|waitrose|co-?op|greggs|mcdonald|kfc|subway|"
                       r"domino|pizza hut|costa|starbucks|unit \d|ltd t/a)\b", re.I)


# Second FHRS pass (Dec 19): other food retailers, distributors, mobile caterers and home or other catering
# premises (home bakers and cake makers register here), picked by a maker or speciality-food name.
TYPES2 = {4613: "Speciality food", 7: "Food producer", 7846: "Food producer", 7841: "Bakery"}
LIST2 = os.path.join(ub.CACHE, "fhrs2_makers.json")
FHRS2_NAME = re.compile(r"\bfoods\b|roast(ers|ery)|chocolat|confection|sauces?\b|\bdrinks\b|beverage|distill|"
                        r"brew(ing|ery|ers)\b|kombucha|granola|snacks\b|preserves|jerky|charcuter|creamery|condiment|"
                        r"seasoning|bakery|bakehouse|\bbakes\b|\bcakes?\b|cake co|brownies?|cookies?|patisserie|"
                        r"delicatessen|\bdeli\b|cheese|butchers?\b|fishmonger|sweets?\b|fudge|tea merchant|"
                        r"coffee co|farm shop|greengrocer|\bhoney\b|\bjams?\b|chutney|spice (shop|merchants?|co\b|company)|gin\b|cider|"
                        r"wines?\b|vineyard|dairy|ice cream|gelato|macarons?|biscuits?|treats?\b|pantry|larder", re.I)
FHRS2_NOT = re.compile(r"burger|grill|wings|chicken|restaurant|\bcafe\b|caf\u00e9|takeaway|take away|pizza|kebab|chips|\bpub\b|\bbar\b|"
                       r"hotel|\binn\b|tandoori|curry|balti|chinese|school|nursery|care|hospital|club|church|"
                       r"centre|center|garage|petrol|service station|newsagent|convenience|off licen|express|"
                       r"local\b|stores?\b|mini ?market|supermarket|food (and|&) wine|foods? (and|&) wines|cigar|"
                       r"tobacco|vape|retreat|cottages?|holiday|lodge|camping|caravan|glamping", re.I)


def makers2():
    if os.path.exists(LIST2):
        return [m for m in json.load(open(LIST2)) if FHRS2_NAME.search(m["name"]) and not FHRS2_NOT.search(m["name"])]
    out = []
    for t in TYPES2:
        n = 1
        while True:
            _, body = http.get(API.format(t=t, n=n), timeout=120, headers={"x-api-version": "2"}, max_bytes=60_000_000)
            est = json.loads(body).get("establishments", [])
            for e in est:
                nm = (e.get("BusinessName") or "").strip()
                if not FHRS2_NAME.search(nm) or FHRS2_NOT.search(nm):
                    continue
                area = next((e.get(k) for k in ("AddressLine4", "AddressLine3", "AddressLine2") if e.get(k)), "")
                out.append({"name": nm, "postcode": e.get("PostCode") or "",
                            "phone": e.get("Phone") or "", "area": area.strip(), "type": t,
                            "address": ", ".join(x for x in (e.get(f"AddressLine{i}") for i in range(1, 5)) if x),
                            "id": e.get("FHRSID")})
            if len(est) < 1000:
                break
            n += 1
            time.sleep(1)
    json.dump(out, open(LIST2, "w"))
    return out


def makers():
    if os.path.exists(LIST):
        return json.load(open(LIST))
    out = []
    for t in TYPES:
        n = 1
        while True:
            _, body = http.get(API.format(t=t, n=n), timeout=120, headers={"x-api-version": "2"}, max_bytes=60_000_000)
            est = json.loads(body).get("establishments", [])
            for e in est:
                area = next((e.get(k) for k in ("AddressLine4", "AddressLine3", "AddressLine2") if e.get(k)), "")
                out.append({"name": (e.get("BusinessName") or "").strip(), "postcode": e.get("PostCode") or "",
                            "phone": e.get("Phone") or "", "area": area.strip(), "type": t,
                            "address": ", ".join(x for x in (e.get(f"AddressLine{i}") for i in range(1, 5)) if x),
                            "id": e.get("FHRSID")})
            if len(est) < 1000:
                break
            n += 1
            time.sleep(1)
    json.dump(out, open(LIST, "w"))
    return out


CH_URL = "https://download.companieshouse.gov.uk/"
CH_LIST = os.path.join(ub.CACHE, "ch_food.json")
CH_SIC = re.compile(r"^(10\d\d\d|11\d\d\d) ")
# Second Companies House pass: food and drink wholesalers (tea, coffee, sugar, chocolate, wine, specialist food),
# specialist food and drink retailers, and lifestyle makers (cosmetics and toiletries, jewellery).
CH2_LIST = os.path.join(ub.CACHE, "ch2_food_retail.json")
CH2_SIC = re.compile(r"^(4631\d|4632\d|4633\d|4634\d|4636\d|4637\d|4638\d|4639\d|4721\d|4722\d|4723\d|4724\d|"
                     r"4725\d|4729\d) ")


# Third pass: lifestyle makers (clothing, leather goods, textiles, soap, candles and other makers, furniture) and
# online-only shops (mail order / internet retail) whose company name says food, drink or a lifestyle product.
CH3_LIST = os.path.join(ub.CACHE, "ch3_lifestyle.json")
CH3_SIC = re.compile(r"^(13\d\d\d|14\d\d\d|15120|15200|20411|20412|31090|32990|47910) ")
CH3_NAME = re.compile(r"food|kitchen|bake|cake|choc|sweet|coffee|tea\b|gin\b|spirit|wine|brew|cider|drink|snack|"
                      r"sauce|spice|honey|jam|preserve|cheese|deli|organic|vegan|nutrition|candle|soap|skin|beauty|"
                      r"cosmetic|fragrance|jewel|home|living|interior|decor|gift|craft|clothing|apparel|fashion|wear|"
                      r"knit|wool|leather|ceramic|pottery|design", re.I)
CH3_ALWAYS = re.compile(r"wearing apparel|outerwear|underwear|workwear|knitted|leather|luggage|handbag|footwear|soap|"
                        r"detergent|perfume|furniture", re.I)
CH3_INDUSTRIAL = re.compile(r"sign|print|coat|fibreglass|plastic|metal|engineer|steel|industrial|diving|adhesive|label|"
                            r"packag|foam|rubber|cable|electr|machin|tool|fabricat|weld", re.I)


# Fourth pass: farms and growers (crops, fruit, vegetables, dairy, livestock, mixed farming, aquaculture) that
# sell their own produce; the site must still be verified by registered postcode.
CH4_LIST = os.path.join(ub.CACHE, "ch4_farms.json")
CH4_SIC = re.compile(r"^(011\d\d|012\d\d|014\d\d|01500|03220|03210) ")
CH4_FOOD = re.compile(r"farm|vineyard|winery|wine|orchard|dairy|creamery|cheese|honey|apiar|\bbees?\b|cider|brew|"
                      r"meat|beef|lamb|pork|butcher|venison|\beggs?\b|veg|fruit|berry|berries|mushroom|herb|produce|"
                      r"larder|kitchen|food|organic|\bmill\b|bakery|smokehouse|shellfish|oyster|mussel|seafood|trout|"
                      r"salmon|garlic|tomato|asparagus|potato|apple|lavender|grower|harvest|pantry|grazing|graziers", re.I)
CH4_NOT = re.compile(r"contract|haulage|\bhire\b|services|\btrust\b|consult|agronom|machinery|plant\b|"
                     r"property|properties|investment|holdings|management|developments?\b|energy|solar|equestrian|"
                     r"livery|stud\b|racing|kennels|nurser|lawn|turf|aviar|landscap|garden centre|tree|seed|cattle sales|"
                     r"auction|fisheries|angling|alpaca|equine|pet\b", re.I)


# Fifth pass: cosmetics and jewellery retailers (often their own small brands), and other specialised shops
# (gifts, homeware, candles) whose company name says a lifestyle or food product.
CH5_LIST = os.path.join(ub.CACHE, "ch5_retail_lifestyle.json")
CH5_SIC = re.compile(r"^(47750|47770|47789) ")


# Sixth pass: brand wholesalers (perfume and cosmetics, watches and jewellery, clothing and footwear, household
# goods) and food and drink sales agents; many small brands register under these codes.
CH6_LIST = os.path.join(ub.CACHE, "ch6_brand_wholesale.json")
CH6_NOT = re.compile(r"medical|pharma|kitchens?\b|bathroom|suppl(y|ies)|volts?|electric|vape|cbd|\b420\b|hemp|"
                     r"uniform|workwear|promotion|custom|merch|trading|import|export|global|international|"
                     r"logistic|distribution|wholesale|solutions|services|group|enterprises?|ventures?|sourcing|music|"
                     r"agency|agents?\b|freight|packaging", re.I)
CH6_SIC = re.compile(r"^(46170) ")


# Seventh pass: more lifestyle makers: household ceramics and pottery, glassware, stationery and paper goods,
# toys and games, sports goods, cutlery.
CH7_LIST = os.path.join(ub.CACHE, "ch7_lifestyle_makers.json")
CH7_SIC = re.compile(r"^(23410|23130|17230|17220|32400|32300|25710) ")


# Eighth pass: independent clothing and footwear boutiques, homeware / furniture / lighting shops and toy shops.
CH8_LIST = os.path.join(ub.CACHE, "ch8_boutiques.json")
CH8_SIC = re.compile(r"^(47710|47720|47599|47650) ")


# Ninth pass: market stall traders (food and other goods), gift and general independent shops, sports shops,
# florists, and fashion / product designers whose company name says a product.
CH9_LIST = os.path.join(ub.CACHE, "ch9_stalls_gifts.json")
CH9_SIC = re.compile(r"^(47810) ")
CH9_NOT = re.compile(r"convenience|supermarket|\bnews|off.?licen|mini.?market|express\b|food and wine|\bcash\b|"
                     r"\bpets?\b|aquatic|reptile|garden cent|nurser|bike|cycl|fone|lubricant|watercraft|kayak|golf|gun|fishing|tackle|angling|"
                     r"medical|dental|carpet|flooring|discount|pound|vape|tobacco|phone|mobile|computer|stock|clearance|swim|club\b|"
                     r"entertain|events?\b|fire|marine|feeds?\b|saddler|equestrian|tents?\b|propert|darts|pool tables?|"
                     r"\blocal\b|stores?\b|mart\b|motor|tyre|auto|caravan|scooter|mobility|hobbies|models?\b|"
                     r"airsoft|paintball|fitness|gym|martial|boxing|horse|tack\b", re.I)
CH9_SHOP = re.compile(r"emporium|craft|gift|deli\b|farm shop|home|living|vintage|antique|curio|boutique|candle|"
                      r"sweet|choc|cake|bake|coffee|tea\b|cheese|wine|gin\b|soap|beauty|toy|book|art\b|maker|"
                      r"handmade|artisan|eco|zero waste|refill|organic", re.I)
CH9_DESIGN = re.compile(r"fashion|clothing|apparel|knit|textile|jewel|ceramic|pottery|homeware|interior|candle|"
                        r"leather|shoe|bag|accessor|swim|lingerie|bridal|millin|print|stationer|wallpaper|rug", re.I)


AE_CSV = "https://fsaopendata.blob.core.windows.net/fsaopendatacatalog/source_data.ApprovedEstPublication_Daily.csv"
AE_LIST = os.path.join(ub.CACHE, "approved_est.csv")
AE_SCOT = os.path.join(ub.CACHE, "approved_est_scot.csv")  # foodstandards.gov.scot open data portal, monthly


def approved_establishments():
    """FSA approved food establishments (England and Wales; meat, dairy, fish and egg plants), daily CSV under
    the Open Government Licence. Cold stores and re-wrapping depots only are left out: they make nothing."""
    import csv
    if not os.path.exists(AE_LIST):
        import urllib.request
        urllib.request.urlretrieve(AE_CSV, AE_LIST)
    out = []
    for r in csv.DictReader(open(AE_LIST, encoding="utf-8-sig", errors="replace")):
        acts = [a.strip() for a in (r.get("All_Activities") or "").split("||") if a.strip()]
        if not acts or all(re.match(r"Cold Store|Re-?Wrapping|Wholesale Market|Auction|Collection Centre", a, re.I)
                           for a in acts):
            continue
        a = " ".join(acts).lower()
        cat = ("Cheese & dairy" if "milk" in a or "dairy" in a else "Meat & fish" if re.search(r"fish|mollusc|shell", a)
               else "Food producer" if "egg" in a else "Meat & fish")
        out.append({"name": (r.get("TradingName") or "").strip(), "postcode": (r.get("Postcode") or "").strip(),
                    "phone": "", "area": (r.get("Town") or "").strip(), "type": 7839,
                    "address": ", ".join(x for x in (r.get("Address1"), r.get("Town")) if x),
                    "id": "AE" + (r.get("AppNo") or "").strip(), "sic": cat})
    # Scotland: Food Standards Scotland's monthly register (separate since 2022), same activity codes
    if os.path.exists(AE_SCOT):
        rows = list(csv.reader(open(AE_SCOT, encoding="utf-8-sig", errors="replace")))
        hi = next((i for i, r in enumerate(rows) if "Approval Number" in r), None)
        if hi is not None:
            h = [c.strip() for c in rows[hi]]
            for r in rows[hi + 1:]:
                d = dict(zip(h, r))
                acts = [a.strip() for a in re.split(r"[\n;]", d.get("All Activities Approved") or "") if a.strip()]
                if not acts or all(re.search(r"Cold Store|Re-?wrapping|Wholesale Market|Auction|Collection Centre", a,
                                             re.I) for a in acts):
                    continue
                a = " ".join(acts).lower()
                cat = ("Cheese & dairy" if "milk" in a or "dairy" in a else
                       "Meat & fish" if re.search(r"fish|mollusc|shell|meat|poultry|game", a) else "Food producer")
                addr = [d.get(f"Address {i}", "").strip() for i in range(1, 5)]
                town = next((x for x in reversed(addr) if x), "")
                out.append({"name": (d.get("Trading Name") or "").strip(), "postcode": (d.get("Post Code") or "").strip(),
                            "phone": "", "area": town, "type": 7839, "address": ", ".join(x for x in addr if x),
                            "id": "AES" + (d.get("Approval Number") or "").strip(), "sic": cat})
    return out


# Tenth pass (Dec 18): event caterers and other food service companies (street food, meal prep, contract
# catering); staffing, cleaning, equipment, vending and property companies under these codes are left out.
CH10_LIST = os.path.join(ub.CACHE, "ch10_caterers.json")
CH10_SIC = re.compile(r"^(56210|56290) ")
CH10_NOT = re.compile(r"staff|recruit|personnel|agency|clean|hygiene|equipment|hire\b|vending|machine|consult|"
                      r"training|management|holdings|propert|investment|services ltd$|solutions|facilities|"
                      r"security|logistic|engineer|maintenance|school|care\b|nursing|hospital|nhs|council", re.I)

# Eleventh pass (Dec 19): food-named market traders, mail-order sellers and general wholesalers and agents
# (47990, 47890, 46900, 46190); the name must say food or drink.
CH11_LIST = os.path.join(ub.CACHE, "ch11_food_traders.json")
CH11_SIC = re.compile(r"^(47990|47890|46900|46190) ")
CH11_NOT = re.compile(r"\bgas(es)?\b|water|filter|softener|scales?\b|component|fasten|publish|auction|leas|equipment|"
                      r"systems?\b|supplies|ventures|endeavou?r|\bai\b|cups?\b|cookers?|kitchens? (company|co\b)|"
                      r"cellar service|expedition|whiskers|orchard (crown|fast)|dry ice|chef|farm and country|"
                      r"\bbaker\b|grain &|grain and|plane|fabrics?|textile|interiors?", re.I)

# Twelfth pass (Dec 19): product brands registered under restaurant and takeaway codes (56101-56103), picked by a
# maker name (foods, roasters, chocolate, sauces, drinks, ...); plain restaurants and cafes are left out.
CH12_LIST = os.path.join(ub.CACHE, "ch12_food_brands.json")
CH12_SIC = re.compile(r"^(56101|56102|56103) ")
CH12_NAME = re.compile(r"\bfoods\b|roast(ers|ery)|chocolat|confection|sauces\b|\bdrinks\b|beverage|distill|"
                       r"brew(ing|ery|ers)\b|kombucha|granola|snacks\b|preserves|jerky|charcuter|creamery|condiment|"
                       r"seasoning", re.I)
CH12_NOT = re.compile(r"tea ?room|tea ?shop|salon|street food|restaurant|cafe|caf\u00e9|bistro|grill|takeaway|take away|pizzeria|kebab|chippy|fish (and|&) chips|"
                      r"diner|tavern|\binn\b|\bpub\b|\bbar\b|lounge|tandoori|curry|buffet|brasserie|canteen|"
                      r"holdings|propert|management|investment|services", re.I)


# New incorporations (added 2026-12-29): food and drink makers, wholesalers and specialist retailers incorporated
# in the last 12 months, read from the newest monthly bulk file, so brands founded after the earlier passes appear.
CHNEW_LIST = os.path.join(ub.CACHE, "chnew_%s.json" % time.strftime("%Y-%m"))
CHNEW_SIC = re.compile(r"^(10\d\d\d|11\d\d\d|4631\d|4632\d|4633\d|4634\d|4636\d|4637\d|4638\d|4639\d|"
                       r"4721\d|4722\d|4723\d|4724\d|4725\d|4729\d) ")


def snapshot_date(page):
    """Date of the newest Basic Company Data snapshot named on the download page ('' when none is named)."""
    return max(re.findall(r"BasicCompanyData-(\d{4}-\d\d-\d\d)-part\d+_\d+\.zip", page), default="")


def chnew_path(snapshot):
    """The new-incorporations list is keyed by the snapshot it was read from, not the calendar month.
    2027-01-01: the January list was built at 00:02 EST, an hour before Companies House published the
    2027-01-01 snapshot, so the month key kept the December data for the whole of January."""
    return os.path.join(ub.CACHE, f"chnew_{snapshot}.json") if snapshot else CHNEW_LIST


def _recent(d, days=365):
    try:
        return time.time() - time.mktime(time.strptime(d.strip(), "%d/%m/%Y")) < days * 86400
    except ValueError:
        return False


def ch_companies(sic_re=CH_SIC, path=CH_LIST, name_re=None):
    """Active companies with a food or drink manufacturing SIC code (10xxx, 11xxx) from Companies House Basic
    Company Data (free bulk download, Open Government Licence)."""
    if os.path.exists(path):
        rows = json.load(open(path))
        if path == CH12_LIST:  # restaurant codes: product names only
            rows = [r for r in rows if CH12_NAME.search(r["name"]) and not CH12_NOT.search(r["name"])]
        if path == CH11_LIST:  # general trading codes: the name must say food and not equipment or services
            rows = [r for r in rows if not CH11_NOT.search(r["name"])]
        if path == CH10_LIST:  # event companies share these codes: the name must say food
            rows = [r for r in rows if ub.FOOD_WORDS.search(r["name"]) and not CH10_NOT.search(r["name"])
                    and not re.search(r"events?\b|tickets?|conference|venue|media|entertain|party|wedding|"
                                      r"garden|estate|hall\b|house\b|trading|services?\b|connections", r["name"], re.I)]
        return rows
    import csv, io, zipfile, urllib.request
    _, page = http.get(CH_URL + "en_output.html", timeout=60)
    snap = snapshot_date(page)
    files = sorted(set(re.findall(rf"BasicCompanyData-{re.escape(snap)}-part\d+_\d+\.zip", page)))
    is_new = os.path.basename(path).startswith("chnew_")
    out = []
    for f in files:
        tmp = os.path.join(ub.CACHE, "ch_part.zip")
        urllib.request.urlretrieve(CH_URL + f, tmp)
        with zipfile.ZipFile(tmp) as z:
            for r in csv.DictReader(io.TextIOWrapper(z.open(z.namelist()[0]), encoding="utf-8", errors="replace")):
                r = {k.strip(): (v or "") for k, v in r.items() if k}
                sics = [r.get(f"SICCode.SicText_{i}") or "" for i in range(1, 5)]
                sic = next((x for x in sics if sic_re.match(x)), "")
                if not sic or r.get("CompanyStatus") != "Active" or re.search(r"pet foods|feeds for farm", sic):
                    continue
                nm = r.get("CompanyName", "")
                if is_new and (not _recent(r.get("IncorporationDate", "")) or CH3_INDUSTRIAL.search(nm)
                                           or CH6_NOT.search(nm)):
                    continue
                if path == CH4_LIST and (CH4_NOT.search(nm) or not CH4_FOOD.search(nm)):
                    continue
                if path == CH8_LIST and (CH3_INDUSTRIAL.search(nm) or CH6_NOT.search(nm) or
                                         re.search(r"medical|dental|carpet|flooring|bed centre|discount|pound", nm, re.I)):
                    continue
                if path == CH9_LIST and (CH3_INDUSTRIAL.search(nm) or CH6_NOT.search(nm) or CH9_NOT.search(nm) or
                                         (sic.startswith("74100") and not CH9_DESIGN.search(nm)) or
                                         (sic.startswith("47190") and not (CH9_DESIGN.search(nm) or CH9_SHOP.search(nm)))):
                    continue
                if path == CH7_LIST and (CH3_INDUSTRIAL.search(nm) or CH6_NOT.search(nm) or
                                         re.search(r"pallet|timber|joinery|fencing|medical|dental|surgical", nm, re.I)):
                    continue
                if path == CH10_LIST and (CH3_INDUSTRIAL.search(nm) or CH10_NOT.search(nm)):
                    continue
                if path == CH12_LIST and (CH3_INDUSTRIAL.search(nm) or CH12_NOT.search(nm) or
                                          not CH12_NAME.search(nm)):
                    continue
                if path == CH11_LIST and (CH3_INDUSTRIAL.search(nm) or CH10_NOT.search(nm) or
                                          not ub.FOOD_WORDS.search(nm)):
                    continue
                if path == CH6_LIST and (CH3_INDUSTRIAL.search(nm) or CH6_NOT.search(nm)):
                    continue
                if path == CH5_LIST:
                    if CH3_INDUSTRIAL.search(nm) or (sic.startswith("47789") and not CH3_NAME.search(nm)):
                        continue
                elif name_re and (CH3_INDUSTRIAL.search(nm) or not (CH3_ALWAYS.search(sic) or name_re.search(nm))):
                    continue
                out.append({"name": r["CompanyName"].strip(), "postcode": r.get("RegAddress.PostCode", ""),
                            "phone": "", "area": r.get("RegAddress.PostTown", "").strip(), "type": 7839,
                            "address": ", ".join(x for x in (r.get("RegAddress.AddressLine1", ""),
                                                             r.get("RegAddress.PostTown", "")) if x),
                            "id": "CH" + r.get("CompanyNumber", "").strip(), "sic": sic.split(" - ")[-1]})
        os.remove(tmp)
    json.dump(out, open(path, "w"))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-minutes", type=float, default=100)
    ap.add_argument("--round-size", type=int, default=150)
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--source", choices=["fhrs", "ae", "ch", "ch2", "ch3", "ch4", "ch5", "ch6", "ch7", "ch8", "ch9", "ch10", "ch11", "ch12", "chnew", "fhrs2"], default="fhrs")
    a = ap.parse_args()
    ch = a.source in ("ch", "ch2", "ch3", "ch4", "ch5", "ch6", "ch7", "ch8", "ch9", "ch10", "ch11", "ch12", "chnew")
    global DONE
    if a.source == "chnew":
        import fcntl
        lock = open(os.path.join(ub.CACHE, "chnew.lock"), "w")
        try:  # one chnew run at a time: two would look up the same companies and write the same round twice
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            ub.log("Companies House route (chnew): another run holds the lock; skipping")
            return
        try:
            snap = snapshot_date(http.get(CH_URL + "en_output.html", timeout=60)[1])
        except Exception:  # noqa: BLE001
            snap = ""
        chnew_list = chnew_path(snap)
        if not os.path.exists(chnew_list):  # fall back to the newest list already built
            built = sorted(glob.glob(os.path.join(ub.CACHE, "chnew_*.json")), key=os.path.getmtime)
            chnew_list = chnew_list if snap or not built else built[-1]
    if ch or a.source in ("ae", "fhrs2"):
        DONE = os.path.join(ub.CACHE, f"{a.source}_done.jsonl")
    t0 = time.time()
    discover.configure(city_word="", country_code="44")
    dns = discover.DNS()
    mx = validate.MXChecker(os.path.join(ub.CACHE, "mx.jsonl"))
    em_known, dom_known = ub.known()
    done = {json.loads(l)["id"] for l in open(DONE)} if os.path.exists(DONE) else set()
    allm = [m for m in (approved_establishments() if a.source == "ae" else makers2() if a.source == "fhrs2" else ch_companies(CHNEW_SIC, chnew_list) if a.source == "chnew" else ch_companies(CH12_SIC, CH12_LIST) if a.source == "ch12" else ch_companies(CH11_SIC, CH11_LIST) if a.source == "ch11" else ch_companies(CH10_SIC, CH10_LIST) if a.source == "ch10" else ch_companies(CH9_SIC, CH9_LIST) if a.source == "ch9" else ch_companies(CH8_SIC, CH8_LIST) if a.source == "ch8" else ch_companies(CH7_SIC, CH7_LIST) if a.source == "ch7" else ch_companies(CH6_SIC, CH6_LIST) if a.source == "ch6" else ch_companies(CH5_SIC, CH5_LIST) if a.source == "ch5" else ch_companies(CH4_SIC, CH4_LIST) if a.source == "ch4" else ch_companies(CH3_SIC, CH3_LIST, CH3_NAME) if a.source == "ch3" else ch_companies(CH2_SIC, CH2_LIST) if a.source == "ch2" else ch_companies() if ch else makers()) if not re.search(r"pet foods|feeds for farm", m.get("sic", ""))]
    todo, seen = [], set()
    for m in allm:
        key = re.sub(r"[^a-z0-9]", "", m["name"].lower())
        if m["id"] in done or not m["postcode"] or key in seen or SKIP_NAME.search(m["name"]) \
                or not discover.usable(m["name"]):
            continue
        seen.add(key)
        todo.append(m)
    label = "Companies House" if ch else "FSA approved establishments" if a.source == "ae" else "FSA register"
    via = ("FSA approved food establishment (meat, dairy, fish or egg plant), website verified by postcode"
           if a.source == "ae" else
           "Companies House event caterer or food service company, website verified by postcode"
           if a.source == "ch10" else
           "Companies House food or drink market trader, mail-order seller or wholesaler, website verified by postcode"
           if a.source == "ch11" else
           "Companies House food or drink brand registered under a restaurant or takeaway code, website verified by "
           "postcode" if a.source == "ch12" else
           "Companies House market stall trader, independent gift or sports shop, florist or fashion and product "
           "designer, website verified by postcode" if a.source == "ch9" else
           "Companies House independent boutique (clothing, footwear, homeware, toys), website verified by postcode"
           if a.source == "ch8" else
           "Companies House lifestyle maker (ceramics, glassware, stationery, toys, sports goods, cutlery"
           "), website verified by postcode" if a.source == "ch7" else
           "Companies House brand wholesaler (cosmetics, jewellery, clothing, household goods) or food and drink "
           "sales agent, website verified by postcode" if a.source == "ch6" else
           "Companies House cosmetics, jewellery or gift retailer, website verified by postcode"
           if a.source == "ch5" else
           "Companies House farm or grower (crops, fruit, dairy, livestock, aquaculture), website verified by postcode"
           if a.source == "ch4" else
           "Companies House lifestyle maker or online shop (clothing, textiles, leather, soap, candles, furniture, "
           "internet retail), website verified by postcode" if a.source == "ch3" else
           "Companies House food/drink wholesaler, specialist retailer or lifestyle maker, website verified by postcode"
           if a.source == "ch2" else
           "Companies House food/drink manufacturer (SIC 10/11), website verified by postcode" if ch else
           "FSA food hygiene register, food retailer, distributor or home baker (website verified by postcode)"
           if a.source == "fhrs2" else
           "FSA food hygiene register (website verified by postcode)")
    ub.log(f"{label} route: {len(allm)} food makers listed; {len(todo)} to look up")
    pending = os.path.join(ub.CACHE, f"{a.source}_pending.jsonl")
    batch = [json.loads(l) for l in open(pending)] if os.path.exists(pending) else []

    def work(m):
        site, why, _ = discover.discover({"name": m["name"], "phone": m["phone"], "postcode": m["postcode"],
                                          "area": m["area"]}, dns)
        if not site or ub.domain(site) in dom_known:
            return m, site, None
        return m, site, ub.crawl(site)

    found = 0
    with cf.ThreadPoolExecutor(a.workers) as ex:
        it = iter(todo)
        futs = [ex.submit(work, m) for m in [next(it, None) for _ in range(a.workers * 3)] if m]
        while futs:
            m, site, rec = futs.pop(0).result()
            if time.time() - t0 < a.max_minutes * 60:
                nxt = next(it, None)
                if nxt:
                    futs.append(ex.submit(work, nxt))
            with open(DONE, "a") as fh:
                fh.write(json.dumps({"id": m["id"], "site": site}) + "\n")
            if not rec or rec["status"] != "ok":
                continue
            d = ub.domain(site)
            src = {}
            for e, purl in rec["found"]:
                src.setdefault(emails.clean(e) or "", purl)
            good = [e for e in emails.valid_emails(list(src), [site, rec["final"]])
                    if not emails.NO_OUTREACH.search(e) and e not in em_known]
            good = [e for e in sorted(dict.fromkeys(good), key=ub.rank) if mx.check(e) == "valid"]
            if not good:
                continue
            em_known.update(good)
            dom_known.update({d, ub.domain(rec["final"])})
            url = urllib.parse.urlunparse(urllib.parse.urlparse(rec["final"])._replace(query="", fragment=""))
            batch.append({"brand": re.sub(r"\s+(Limited|Ltd\.?|Plc|Llp)$", "", m["name"].title() if m["name"].isupper() else m["name"], flags=re.I), "website": url, "email": good[0], "other_emails": "; ".join(good[1:4]),
                          "category": m.get("sic") or TYPES.get(m["type"]) or TYPES2[m["type"]], "city": m["area"].title(), "region": "", "country": "UK",
                          "postcode": m["postcode"], "phone": m["phone"], "source_url": src.get(good[0], url),
                          "found_via": via, "mx": "ok",
                          "verified_date": datetime.date.today().isoformat()})
            found += 1
            with open(pending, "a") as fh:
                fh.write(json.dumps(batch[-1]) + "\n")
            if len(batch) >= a.round_size:
                ub.write_round(batch, label)
                batch = []
                open(pending, "w").close()
    if batch:
        ub.write_round(batch, label)
        open(pending, "w").close()
    ub.log(f"{label} route: +{found} brands this run")


if __name__ == "__main__":
    main()
