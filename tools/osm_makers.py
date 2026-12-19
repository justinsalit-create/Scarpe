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
OFFLINE = bool(os.environ.get("OSM_OFFLINE"))


class Missing(RuntimeError):
    pass


SUBDIV = {
    "CA": "AB BC MB NB NL NS NT NU ON PE QC SK YT",
    "US": "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC "
          "ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY",
}


SHOPS = "chocolate|confectionery|coffee|tea|cheese|spices|pasta|honey|bakery|pastry|deli|butcher|seafood|farm"


def makers(country, kind="craft"):
    """[{name, craft, website, email, city, region, postcode, phone}] for one ISO country code, cached.
    Large countries are fetched one state or province at a time (a whole-country query gets dropped)."""
    os.makedirs(CACHE, exist_ok=True)
    tag, vals = ("craft", CRAFTS) if kind == "craft" else ("shop", SHOPS)
    pre = "" if kind == "craft" else "shop_"
    path = os.path.join(CACHE, f"{pre}{country}.json")
    if os.path.exists(path):
        return json.load(open(path))
    if country == "GB":  # 1.5 degree tiles (a whole-GB query times out); neighbours are dropped later by postcode
        out = []
        lat = 49.8
        while lat < 60.9:
            lon = -8.7
            while lon < 1.9:
                box = f"({lat:.1f},{lon:.1f},{lat + 1.5:.1f},{lon + 1.5:.1f})"
                try:
                    out += _fetch("", f"{pre}GB_{lat:.1f}_{lon:.1f}", tag, vals, box, tries=1)
                except Missing:
                    for i in range(3):
                        for j in range(3):
                            la, lo = lat + 0.5 * i, lon + 0.5 * j
                            try:
                                out += _fetch("", f"{pre}GB_{la:.1f}_{lo:.1f}_s", tag, vals, "")
                            except Missing:
                                pass
                except RuntimeError:  # dense tile (London, Manchester): nine half-degree tiles instead
                    for i in range(3):
                        for j in range(3):
                            la, lo = lat + 0.5 * i, lon + 0.5 * j
                            out += _fetch("", f"{pre}GB_{la:.1f}_{lo:.1f}_s", tag, vals,
                                          f"({la:.1f},{lo:.1f},{la + 0.5:.1f},{lo + 0.5:.1f})")
                lon += 1.5
            lat += 1.5
        if not OFFLINE:
            json.dump(out, open(path, "w"))
        return out
    if country in SUBDIV:
        out = []
        for sub in SUBDIV[country].split():
            try:
                out += _fetch(f'area["ISO3166-2"="{country}-{sub}"]->.a;', f"{pre}{country}-{sub}", tag, vals)
            except Missing:
                pass
        if not OFFLINE:
            json.dump(out, open(path, "w"))
        return out
    out = _fetch(f'area["ISO3166-1"="{country}"][admin_level=2]->.a;', pre + country, tag, vals)
    json.dump(out, open(path, "w"))
    return out


def _fetch(area, label, tag="craft", vals=CRAFTS, sel="(area.a)", tries=2):
    path = os.path.join(CACHE, f"part_{label}.json")
    if os.path.exists(path):
        return json.load(open(path))
    if OFFLINE:  # Overpass paused: use only what is cached
        raise Missing(label)
    q = (f'[out:json][timeout:600];{area}'
         f'(nwr{sel}["{tag}"~"^({vals})$"]["website"];nwr{sel}["{tag}"~"^({vals})$"]["contact:website"];);'
         f'out tags;')
    last = None
    for url in URLS * tries:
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
        raise RuntimeError(f"Overpass failed for {label}: {last}")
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
        out.append({"name": n, "craft": t.get(tag, ""), "website": w.split(";")[0].strip(),
                    "email": t.get("email") or t.get("contact:email") or "",
                    "city": t.get("addr:city") or t.get("addr:town") or t.get("addr:village") or "",
                    "region": t.get("addr:county") or t.get("addr:state") or t.get("addr:province") or "",
                    "postcode": t.get("addr:postcode") or "",
                    "phone": t.get("phone") or t.get("contact:phone") or ""})
    json.dump(out, open(path, "w"))
    return out
