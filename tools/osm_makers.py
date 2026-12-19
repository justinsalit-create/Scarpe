"""Food and drink makers tagged in OpenStreetMap (craft=brewery, distillery, winery, confectionery,
coffee_roaster, beekeeper, ...) that list a website, one country at a time, from the public Overpass API
(ODbL data). Used by the UK brand lane (GB) and the Auto-GTM lane (US, CA, AU, IE, NZ)."""
import json
import os
import time
import urllib.parse
import urllib.request

CACHE = os.path.expanduser("~/.foodcontacts-cache/osm_makers")
URLS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter",
        "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]
CRAFTS = ("brewery|distillery|winery|confectionery|coffee_roaster|cider|cider_maker|cheese|cheese_maker|chocolate|"
          "chocolatier|food|food_producer|beverages|mead|meadery|bakery|honey|beekeeper|jam|preserves|smokehouse|tea|"
          "sauce|spices|pasta|ice_cream|chocolate_maker|bee_keeper|beekeeping|winemaker|vineyard|kombucha")
UA = "foodcontacts-research/1.0"


def makers(country):
    """[{name, craft, website, email, city, region, postcode, phone}] for one ISO country code, cached."""
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, f"{country}.json")
    if os.path.exists(path):
        return json.load(open(path))
    q = (f'[out:json][timeout:600];area["ISO3166-1"="{country}"][admin_level=2]->.a;'
         f'(nwr(area.a)["craft"~"^({CRAFTS})$"]["website"];nwr(area.a)["craft"~"^({CRAFTS})$"]["contact:website"];);'
         f'out tags;')
    last = None
    for url in URLS * 2:
        try:
            req = urllib.request.Request(url, data=urllib.parse.urlencode({"data": q}).encode(),
                                         headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=660) as r:
                els = json.load(r)["elements"]
            break
        except Exception as e:  # busy server or 429: wait, then the next mirror
            last = e
            time.sleep(60)
    else:
        raise RuntimeError(f"Overpass failed for {country}: {last}")
    out, seen = [], set()
    for e in els:
        t = e.get("tags", {})
        w = t.get("website") or t.get("contact:website") or ""
        n = t.get("name") or t.get("brand") or ""
        if not n or not w or (n, w) in seen:
            continue
        seen.add((n, w))
        if not w.startswith("http"):
            w = "https://" + w
        out.append({"name": n, "craft": t.get("craft", ""), "website": w.split(";")[0].strip(),
                    "email": t.get("email") or t.get("contact:email") or "",
                    "city": t.get("addr:city") or t.get("addr:town") or t.get("addr:village") or "",
                    "region": t.get("addr:county") or t.get("addr:state") or t.get("addr:province") or "",
                    "postcode": t.get("addr:postcode") or "",
                    "phone": t.get("phone") or t.get("contact:phone") or ""})
    json.dump(out, open(path, "w"))
    return out
