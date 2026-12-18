"""Fifth wave of Columbus-ring venue lists (found 2026-12-18): farmers market vendors.

ManageMyMarket public vendor maps for the Dublin Market at Bridge Park, Worthington Makers Markets, Hilliard Farm
Market, Pataskala Farmers Market and Mount Vernon Farmers Market (static JSON behind the public map; a vendor's email
is used only when the map shows it publicly, i.e. the vendor's "permission" flag is set), and the Granville Farmers
Market vendor list page.

Same record shape as columbus_official.py, plus "fallback_city" (the market's town) for vendors whose own town is
outside the ring list. The Worthington Farmers Market MarketWurks API was left out: it also returns contact names and
insurance documents, so it is not a public listing.
"""
import concurrent.futures as cf
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from columbus_official2 import get, rec  # noqa: E402
from columbus_official3 import link_only  # noqa: E402

CACHE = os.path.expanduser("~/.foodcontacts-cache/columbus/sources/official5.json")
MM = "https://maps.managemymarket.com/home/"
MAPS = {8235: ("Dublin Market at Bridge Park", "Dublin"), 7370: ("Dublin Market at Bridge Park", "Dublin"),
        7768: ("Dublin Market at Bridge Park", "Dublin"), 8618: ("Dublin Market at Bridge Park", "Dublin"),
        8651: ("Dublin Market at Bridge Park", "Dublin"), 8165: ("Worthington Makers Markets", "Worthington"),
        8060: ("Hilliard Farm Market", "Hilliard"), 8271: ("Pataskala Farmers Market", "Pataskala"),
        7369: ("Pataskala Farmers Market", "Pataskala"), 8212: ("Mount Vernon Farmers Market", "Mount Vernon")}
# Earlier seasons and more markets (map IDs from a scan of the public map pages, 5500-7300). These vendors may
# have stopped trading since, so a listing email is kept only together with a live website (crawled by the sweep).
MAPS_OLD = {5507: ("Worthington Farmers Market", "Worthington"), 5692: ("Worthington Farmers Market", "Worthington"),
            6154: ("Worthington Farmers Market", "Worthington"), 6325: ("Worthington Farmers Market", "Worthington"),
            6857: ("Worthington Farmers Market", "Worthington"), 5670: ("Westerville Saturday Farmers Market", "Westerville"),
            5919: ("Westerville Fourth Friday", "Westerville"), 6293: ("Westerville Saturday Farmers Market", "Westerville"),
            5754: ("Hilliard Farm Market", "Hilliard"), 6441: ("Hilliard Farm Market", "Hilliard"),
            7149: ("Hilliard Farm Market", "Hilliard"), 5774: ("Bexley Farmers Market", "Bexley"),
            5775: ("Upper Arlington Farmers Market", "Upper Arlington"), 5795: ("Pickerington Farmers Market", "Pickerington"),
            6557: ("Pickerington Farmers Market", "Pickerington"), 7265: ("Pickerington Farmers Market", "Pickerington"),
            5825: ("Mount Vernon Farmers Market", "Mount Vernon"), 5904: ("Mount Vernon Farmers Market", "Mount Vernon"),
            6503: ("Mount Vernon Farmers Market", "Mount Vernon"), 7187: ("Mount Vernon Farmers Market", "Mount Vernon"),
            5857: ("Dublin Market at Bridge Park", "Dublin"), 6597: ("Dublin Market at Bridge Park", "Dublin"),
            5941: ("Pataskala Farmers Market", "Pataskala"), 6504: ("Pataskala Farmers Market", "Pataskala"),
            6960: ("Newark Farmers Market", "Newark"), 7064: ("Newark Farmers Market", "Newark")}
CACHE_OLD = os.path.expanduser("~/.foodcontacts-cache/columbus/sources/official6.json")
FOOD = re.compile(r"food|bak|bread|cake|cookie|pie\b|pastr|farm|produce|vegetable|fruit|berr|apple|orchard|meat|"
                  r"beef|pork|chicken|egg|dairy|cheese|milk|honey|maple|jam|jelly|preserve|pickle|salsa|sauce|"
                  r"spice|tea\b|coffee|roast|brew|wine|cider|kombucha|juice|candy|chocolate|fudge|caramel|popcorn|"
                  r"granola|pasta|tamale|empanada|taco|bbq|catering|kitchen|mushroom|microgreen|sweet|treat|donut|"
                  r"bagel|crois|pretzel|salad|soup|dumpling|nut\b|nuts\b|seed|grain|flour|ferment|kimchi", re.I)


CRAFT = re.compile(r"leather|twine|soap|candle|jewel|pottery|ceramic|knit|crochet|woodwork|wood work|\bart\b|"
                   r"print|apparel|clothing|t-shirt|sticker|plant nursery|succulent|flower|floral|dog treat|pet\b", re.I)


def jget(url):
    try:
        return json.loads(get(url) or "null")
    except ValueError:
        return None


def market(map_id, source, town):
    vendors = {}
    for d in jget(f"{MM}GetDates/{map_id}") or []:
        for v in jget(f"{MM}GetVendors?marketID={map_id}&mdID={d['mdid']}") or []:
            vendors[v["vendorID"]] = v
    with cf.ThreadPoolExecutor(6) as ex:
        details = list(ex.map(lambda i: jget(f"{MM}GetVendor/{i}"), vendors))
    out = []
    for x in details:
        if not x or not x.get("company"):
            continue
        if not FOOD.search(f"{x.get('company', '')} {x.get('description', '')}") or CRAFT.search(x.get("company", "")):
            continue  # makers' markets also have crafts and jewellery
        shown = str(x.get("permission")).lower() == "true"
        city = (x.get("city") or "").strip()
        state = (x.get("state") or "").strip().upper()
        r = rec(source, x["company"], f"{city}, {state}".strip(", "), city if state in ("OH", "", "0") else "",
                x.get("phone") if shown else "", (x.get("website") or "").strip(), "Farmers market vendor",
                (x.get("email") or "").strip() if shown else "")
        r["fallback_city"] = town
        out.append(r)
    return out


def harvest_old(refresh=False):
    if os.path.exists(CACHE_OLD) and not refresh:
        return json.load(open(CACHE_OLD))
    recs = []
    for map_id, (source, town) in MAPS_OLD.items():
        try:
            got = market(map_id, source, town)
        except Exception as e:  # noqa: BLE001
            print(f"official6 {source} ({map_id}) failed: {e}", file=sys.stderr)
            continue
        for r in got:
            if not r["website"]:
                r["email"] = ""  # older season: no live site, so no proof the vendor still trades
            if r["city"] == "" and r["address"] and not re.search(r", (OH|0)$", r["address"]):
                r["fallback_city"] = ""  # vendor from another state (e.g. a Newark outside Ohio)
        print(f"official6 {source} ({map_id}): {len(got)} food vendors", file=sys.stderr)
        recs += got
    seen, uniq = set(), []
    for r in recs:
        k = (r["name"].lower(), r["city"].lower())
        if k not in seen:
            seen.add(k)
            r["mixed"] = False
            uniq.append(r)
    os.makedirs(os.path.dirname(CACHE_OLD), exist_ok=True)
    json.dump(uniq, open(CACHE_OLD, "w"))
    return uniq


def harvest(refresh=False):
    if os.path.exists(CACHE) and not refresh:
        return json.load(open(CACHE))
    recs = []
    for map_id, (source, town) in MAPS.items():
        try:
            got = market(map_id, source, town)
            print(f"official5 {source} ({map_id}): {len(got)} food vendors", file=sys.stderr)
            recs += got
        except Exception as e:  # noqa: BLE001 - one source failing must not stop the rest
            print(f"official5 {source} failed: {e}", file=sys.stderr)
    try:
        got = link_only("Granville Farmers Market", ["https://www.granvillefarmersmarket.com/vendor-list"],
                        "Farmers market vendor")
        for r in got:
            r["fallback_city"] = "Granville"
        recs += got
        print(f"official5 Granville Farmers Market: {len(got)}", file=sys.stderr)
    except Exception as e:  # noqa: BLE001
        print(f"official5 Granville failed: {e}", file=sys.stderr)
    seen, uniq = set(), []
    for r in recs:  # the same vendor appears on several seasons' maps
        k = (r["name"].lower(), r["city"].lower())
        if k not in seen:
            seen.add(k)
            uniq.append(r)
    for x in uniq:
        x["mixed"] = False
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    json.dump(uniq, open(CACHE, "w"))
    return uniq


if __name__ == "__main__":
    import collections
    r = harvest(refresh=True)
    print(len(r), collections.Counter(x["source"] for x in r))
    print("with email", sum(bool(x["email"]) for x in r), "with site", sum(bool(x["website"]) for x in r))
    for x in r[:12]:
        print(x["name"], "|", x["city"], "|", x["fallback_city"], "|", x["website"], "|", x["email"])
