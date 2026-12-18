"""Columbus ring: Overture places the main sweep left out.

1. food_and_drink places with confidence 0.25 to 0.5 (the sweep takes 0.5 and up).
2. Food shops and caterers Overture files outside food_and_drink (butchers, delis and specialty food, cheese
   shops, international grocers, caterers), confidence 0.5 and up. Chain grocery stores, liquor stores and
   farms are left out.

Records go through columbus_sweep.official_lists with keep_plain=False: a venue is added only when its own
website loads and names it, or its listed email passes the usual checks. Nothing is added from the map row alone.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from londonfood import overture  # noqa: E402

CACHE = os.path.expanduser("~/.foodcontacts-cache/columbus/overture2.json")
SHOP_LEAVES = {"butcher_shop": "Butcher / meat shop", "specialty_foods_store": "Deli / specialty food",
               "cheese_shop": "Deli / specialty food", "international_grocery_store": "International grocery",
               "herb_and_spice_store": "Deli / specialty food", "meat_wholesaler": "Butcher / meat shop",
               "caterer": "Caterer", "candy_store": "Candy / sweets", "seafood_market": "Seafood"}


def harvest(cs, polys):
    """cs: the columbus_sweep module (box, town assignment); polys: its boundaries()."""
    if os.path.exists(CACHE):
        return json.load(open(CACHE))
    s, w, n, e = 90, 180, -90, -180
    for t in cs.TOWNS:
        if t not in polys and t not in cs.RADIUS_ONLY:
            continue
        a, b, c, d = cs.town_bbox(polys, t)
        s, w, n, e = min(s, a), min(w, b), max(n, c), max(e, d)
    con = overture.connect()
    places = overture.files(polys["_release"], "places", "place")
    box = f"bbox.xmax >= {w} AND bbox.xmin <= {e} AND bbox.ymax >= {s} AND bbox.ymin <= {n}"
    leaves = ", ".join(f"'{x}'" for x in SHOP_LEAVES)
    cur = con.execute(f"""SELECT names.primary, taxonomy.hierarchy, taxonomy.primary, websites, emails, phones,
        addresses[1].freeform, confidence, ST_Y(geometry), ST_X(geometry)
        FROM read_parquet({places!r}) WHERE {box} AND coalesce(operating_status, 'open') = 'open'
        AND (websites IS NOT NULL OR emails IS NOT NULL)
        AND ((taxonomy.hierarchy[1] = 'food_and_drink' AND confidence >= 0.25 AND confidence < 0.5)
             OR (taxonomy.primary IN ({leaves}) AND confidence >= 0.5))""")
    raw = cur.fetchall()
    where = cs.assign([(str(i), r[8], r[9]) for i, r in enumerate(raw)], polys)
    out = []
    for i, (name, hier, leaf, sites, ems, phones, addr, conf, lat, lon) in enumerate(raw):
        town = where.get(str(i))
        if not town or not name:
            continue
        shop = leaf in SHOP_LEAVES and (hier or [""])[0] != "food_and_drink"
        out.append({"name": name, "city": town, "website": (sites or [""])[0] or "",
                    "email": next(iter(ems or []), ""), "phone": (phones or [""])[0] or "", "address": addr or "",
                    "category": SHOP_LEAVES.get(leaf) or leaf.replace("_", " ").capitalize(),
                    "source": "Overture Maps (food shop or caterer)" if shop else "Overture Maps (lower confidence)"})
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    json.dump(out, open(CACHE, "w"), indent=1)
    return out
