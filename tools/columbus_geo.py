"""Columbus ring: open geo sources, tiled with H3, merged into the master with the lane's guards.

    python3 tools/columbus_geo.py --harvest overture osm atp fsq   # fetch each source into the cache (resumable)
    python3 tools/columbus_geo.py --dry-run                        # what a merge would do
    python3 tools/columbus_geo.py --merge                          # match / fill / add, rewrite the lane files
    python3 tools/columbus_geo.py --enrich                         # crawl new venues' own sites (robots-respecting)

Sources (research only, open data, documented public endpoints):
1. Overture Maps places, the latest release named by the STAC catalog (stac.overturemaps.org), read with DuckDB
   over HTTPS with bbox pruning. Food and drink (plus the food shops columbus_overture2 counts), confidence >= 0.5.
   operating_status is kept: a place Overture marks closed is never added, and a master venue it marks closed is
   flagged for review (geo_closed_review.csv) unless OSM or All The Places still shows it (a second source).
2. Foursquare OS Places: gated on Hugging Face (foursquare/fsq-os-places: sign-in and terms, 401 without a
   token) and the public S3 bucket is empty, so it needs a credential and is recorded as such, not worked around.
3. All The Places, latest weekly run (CC0): the per-spider GeoJSON of every brand present in the ring (brands
   from Overture brand.wikidata and OSM brand:wikidata, spiders from the run's insights file), streamed and cut
   to the ring box; food and drink features only.
4. OpenStreetMap via Overpass: one query per ring county (relation area), one query at a time, the server's
   /status checked first, a pause between queries, a generic User-Agent, each result cached and reused.
5. The ring is tiled with H3 (res 7; cells with more than DENSE places refined to res 8). results/columbus/
   h3_cells.csv records per cell which sources were merged and with what data; unsearched cells go first and a
   rerun skips clusters whose cell was already searched with the same data. Records are clustered by H3 cell
   (and its neighbours) + folded name.

A new venue is added only when two sources show it (or a brand's own store locator does), it is inside the ring,
food, and not closed. Matches use the lane's guards (columbus_lists): email, website, phone, then name with curly
quotes folded and a substring guard; ambiguous matches are left alone. Emails are never guessed: a map email is
kept only when it passes columbus_sweep.listing_email_ok (venue's own domain or free-mail naming it, MX checked).
"""

import argparse
import csv
import datetime
import json
import os
import re
import shutil
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from londonfood import emails, names, social  # noqa: E402

OUT = "/home/user/hmm-partner-finder/muse-claude-handoffs/results/columbus"
MASTER = os.path.join(OUT, "columbus_claude_master.csv")
LEDGER = os.path.join(OUT, "h3_cells.csv")
CLOSED_FLAGS = os.path.join(OUT, "geo_closed_review.csv")
GEO = os.path.expanduser("~/.foodcontacts-cache/columbus/geo")
UA = "foodcontacts-research/1.0"
RES, RES_FINE, DENSE = 7, 8, 60
SOURCES = ("overture", "osm", "atp", "fsq")
PRIORITY = {"osm": 0, "atp": 1, "overture": 2, "fsq": 3}  # whose name / fields win inside a cluster
LABEL = {"osm": "OpenStreetMap (Overpass county query)", "atp": "All The Places brand locator",
         "overture": "Overture Maps", "fsq": "Foursquare OS Places"}
FSQ_STATUS = ("needs credential: Foursquare OS Places is gated on Hugging Face (foursquare/fsq-os-places, sign-in "
              "and terms acceptance, 401 without a token) and the public S3 bucket fsq-os-places-us-east-1 is empty")

OSM_AMENITY = {"restaurant", "cafe", "fast_food", "bar", "pub", "ice_cream", "food_court", "biergarten"}
OSM_SHOP = {"bakery", "deli", "butcher", "confectionery", "coffee", "tea", "cheese", "pastry", "chocolate", "wine",
            "beverages", "farm"}
OSM_CRAFT = {"brewery", "winery", "distillery", "cider"}
NOT_VENUE_NAME = re.compile(r"nutrition|herbalife|pharmacy|staff page|\bvending\b|\bcatering hall\b", re.I)
ATP_SHOP = (OSM_SHOP - {"wine", "beverages", "farm"}) | {"seafood", "ice_cream"}  # chain liquor / farm stores: no


# ---------------------------------------------------------------- pure helpers (unit-tested)
QUOTES = str.maketrans({"\u2019": "'", "\u2018": "'", "\u201d": '"', "\u201c": '"', "\u00b4": "'", "`": "'"})


def fold(s):
    """Name key: curly quotes to ASCII first, accents folded, punctuation and a leading "the" out, no spaces."""
    f = names.fold((s or "").translate(QUOTES))
    return re.sub(r"^the ", "", f).replace(" ", "")


def name_relation(a, b):
    """'equal', 'substring' (the shorter folded name, 4+ letters, sits inside the longer), or ''."""
    fa, fb = fold(a), fold(b)
    if not fa or not fb:
        return ""
    if fa == fb:
        return "equal"
    short, long_ = sorted((fa, fb), key=len)
    return "substring" if len(short) >= 4 and short in long_ else ""


def name_match_ok(a, b, same_line):
    """Substring guard: equal names match; a short name inside a longer different one matches only when the
    street address or phone also agree ("Bravo" is not "Bravo Pizza Of Newark" unless the line or street does)."""
    rel = name_relation(a, b)
    return rel == "equal" or (rel == "substring" and bool(same_line))


def is_open_overture(status):
    return (status or "open") == "open"


def fsq_keep(rec, today=None, days=365):
    """Foursquare filter: no date_closed and refreshed within `days` (ISO dates)."""
    if rec.get("date_closed"):
        return False
    d = rec.get("date_refreshed")
    if not d:
        return False
    today = today or datetime.date.today()
    try:
        return (today - datetime.date.fromisoformat(str(d)[:10])).days <= days
    except ValueError:
        return False


def osm_food(tags):
    return (tags.get("amenity") in OSM_AMENITY or tags.get("shop") in OSM_SHOP or tags.get("craft") in OSM_CRAFT) \
        and not any(k.startswith(("disused:", "was:", "abandoned:")) for k in tags) and not tags.get("end_date")


def atp_food(p):
    return p.get("amenity") in OSM_AMENITY or p.get("shop") in ATP_SHOP or p.get("craft") in OSM_CRAFT


def in_box(lat, lon, box):
    s, w, n, e = box
    return lat is not None and lon is not None and s <= lat <= n and w <= lon <= e


def ledger_order(cells, source):
    """Cells to work for one source: never searched first, then the oldest searched (by tag, then id)."""
    return sorted(cells, key=lambda c: (bool(c.get(source)), c.get(source) or "", c["cell"]))


def log(msg):
    print(f"[{datetime.datetime.now():%H:%M:%S}] {msg}", file=sys.stderr, flush=True)


def fetch_json(url, timeout=60):
    return json.loads(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}),
                                             timeout=timeout).read())


# ---------------------------------------------------------------- ring + H3 ledger
_ring = {}


def ring():
    """polys and box from columbus_sweep: every town polygon, each ring county and the City of Columbus."""
    if not _ring:
        import columbus_sweep as cs
        polys = dict(cs.boundaries())
        if "_columbus" in polys:  # as columbus_sweep.main: the city's polygon is labelled Columbus
            polys["Columbus"] = polys.pop("_columbus")
        s, w, n, e = 90, 180, -90, -180
        for t in polys:
            if t.startswith("_"):
                continue
            for p in polys[t]:
                pts = re.findall(r"(-?\d+\.\d+) (-?\d+\.\d+)", p["wkt"])
                xs, ys = [float(x) for x, _ in pts], [float(y) for _, y in pts]
                s, w, n, e = min(s, min(ys)), min(w, min(xs)), max(n, max(ys)), max(e, max(xs))
        _ring.update(polys=polys, box=(round(s, 4), round(w, 4), round(n, 4), round(e, 4)), cs=cs)
    return _ring


def buckets(points):
    """[(key, lat, lon)] -> {key: ring town or county bucket}; points outside the ring are absent."""
    r = ring()
    return r["cs"].assign(points, r["polys"])


def ring_cells():
    """Res-7 H3 cells touching the ring: the centre or a vertex inside one of the ring's polygons."""
    import h3
    s, w, n, e = ring()["box"]
    cand = set(h3.geo_to_cells(h3.LatLngPoly([(s, w), (s, e), (n, e), (n, w)]), RES))
    cand |= {c for c0 in list(cand) for c in h3.grid_disk(c0, 1)}
    pts = []
    for c in cand:
        pts.append((c + "|c", *h3.cell_to_latlng(c)))
        pts += [(f"{c}|{i}", la, lo) for i, (la, lo) in enumerate(h3.cell_to_boundary(c))]
    out = {}
    for k, b in buckets(pts).items():
        c, part = k.split("|")
        if part == "c" or c not in out:
            out[c] = b
    return out


LEDGER_FIELDS = ["cell", "res", "parent", "bucket", "places"] + list(SOURCES)


def load_ledger():
    if not os.path.exists(LEDGER):
        return {}
    return {r["cell"]: r for r in csv.DictReader(open(LEDGER, newline=""))}


def save_ledger(led):
    tmp = LEDGER + ".tmp"
    with open(tmp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=LEDGER_FIELDS)
        w.writeheader()
        for c in sorted(led, key=lambda c: (led[c]["res"], c)):
            w.writerow({k: led[c].get(k, "") for k in LEDGER_FIELDS})
    os.replace(tmp, LEDGER)


def init_ledger():
    led = load_ledger()
    if not any(r["res"] == str(RES) for r in led.values()):
        for c, b in ring_cells().items():
            led[c] = {"cell": c, "res": str(RES), "parent": "", "bucket": b, "places": "0"}
    for r in led.values():
        r["fsq"] = r.get("fsq") or "needs credential"
    save_ledger(led)
    return led


def refine(led, counts):
    """counts: {res-7 cell: places}. A cell with more than DENSE places gets res-8 child rows (worked instead)."""
    import h3
    for c, n in counts.items():
        if c not in led:
            continue
        led[c]["places"] = str(n)
        if n > DENSE:
            for ch in h3.cell_to_children(c, RES_FINE):
                led.setdefault(ch, {"cell": ch, "res": str(RES_FINE), "parent": c, "bucket": led[c]["bucket"],
                                    "places": "0", "fsq": "needs credential"})


def work_cell(led, lat, lon):
    """The ledger cell a point is worked in: its res-7 cell, or (when that cell was refined) the res-8 child
    nearest the point's own res-8 cell (H3 children do not nest exactly)."""
    import h3
    c7 = h3.latlng_to_cell(lat, lon, RES)
    kids = [ch for ch in h3.cell_to_children(c7, RES_FINE) if ch in led] if c7 in led else []
    if not kids:
        return c7
    c8 = h3.latlng_to_cell(lat, lon, RES_FINE)
    return c8 if c8 in kids else min(kids, key=lambda ch: h3.grid_distance(ch, c8))


def cell_summary(led):
    base = [r for r in led.values() if r["res"] == str(RES)]
    out = {"res7_cells": len(base), "res8_cells": sum(r["res"] == str(RES_FINE) for r in led.values())}
    for s in SOURCES[:3]:
        out[s + "_searched"] = sum(bool(r.get(s)) for r in base)
    out["fsq"] = "needs credential"
    return out


# ---------------------------------------------------------------- source harvests (cached)
def _cache(name):
    os.makedirs(GEO, exist_ok=True)
    return os.path.join(GEO, name)


def overture_release():
    """Latest release named by the Overture STAC catalog (falls back to the bucket listing)."""
    from londonfood import overture
    try:
        return fetch_json("https://stac.overturemaps.org/catalog.json")["latest"]
    except Exception:  # noqa: BLE001
        return overture.latest_release()


def harvest_overture():
    from londonfood import overture
    import columbus_overture2
    rel = overture_release()
    path = _cache(f"overture_{rel}.json")
    if os.path.exists(path):
        return json.load(open(path))
    s, w, n, e = ring()["box"]
    con = overture.connect()
    places = overture.files(rel, "places", "place")
    leaves = ", ".join(f"'{x}'" for x in columbus_overture2.SHOP_LEAVES)
    cur = con.execute(f"""SELECT id, names.primary, taxonomy.primary, websites, emails, socials, phones,
        addresses[1].freeform, addresses[1].locality, confidence, operating_status, brand.wikidata,
        list_transform(sources, lambda x: x.dataset), ST_Y(geometry), ST_X(geometry)
        FROM read_parquet({places!r})
        WHERE bbox.xmax >= {w} AND bbox.xmin <= {e} AND bbox.ymax >= {s} AND bbox.ymin <= {n}
        AND confidence >= 0.5 AND (taxonomy.hierarchy[1] = 'food_and_drink' OR taxonomy.primary IN ({leaves}))""")
    out = []
    for (pid, name, leaf, sites, ems, socs, phones, addr, loc, conf, status, qid, dsets, lat, lon) in cur.fetchall():
        if not name:
            continue
        socs = socs or []
        out.append({"src": "overture", "id": pid, "name": name, "lat": lat, "lon": lon,
                    "category": columbus_overture2.SHOP_LEAVES.get(leaf) or (leaf or "").replace("_", " ").capitalize(),
                    "website": (sites or [""])[0] or "", "email": next(iter(ems or []), ""),
                    "phone": (phones or [""])[0] or "", "address": ", ".join(x for x in (addr, loc) if x),
                    "facebook": next((x for x in socs if "facebook" in x.lower()), ""),
                    "instagram": next((x for x in socs if "instagram" in x.lower()), ""),
                    "status": status or "open", "confidence": conf, "brand": qid or "",
                    "datasets": sorted(set(dsets or []))})
    json.dump({"release": rel, "places": out}, open(path, "w"))
    return {"release": rel, "places": out}


def fsq_check():
    """Is Foursquare OS Places openly downloadable? Returns a status string; never uses or asks for a token."""
    try:
        tree = fetch_json("https://huggingface.co/api/datasets/foursquare/fsq-os-places")
    except Exception as ex:  # noqa: BLE001
        return f"unreachable: {ex}"
    if tree.get("gated"):
        return FSQ_STATUS
    return "open (not gated): not wired yet"


OVERPASS = ["https://maps.mail.ru/osm/tools/overpass/api", "https://overpass.private.coffee/api"]


def overpass_query(county):
    am, sh, cr = ("|".join(sorted(x)) for x in (OSM_AMENITY, OSM_SHOP, OSM_CRAFT))
    return f"""[out:json][timeout:180];
area["boundary"="administrative"]["admin_level"="4"]["name"="Ohio"]->.oh;
rel(area.oh)["boundary"="administrative"]["admin_level"="6"]["name"="{county} County"];
map_to_area->.b;
(nwr["amenity"~"^({am})$"]["name"](area.b);
 nwr["shop"~"^({sh})$"]["name"](area.b);
 nwr["craft"~"^({cr})$"]["name"](area.b););
out center tags;"""


def _slots_free(base):
    try:
        txt = urllib.request.urlopen(urllib.request.Request(base + "/status", headers={"User-Agent": UA}),
                                     timeout=30).read().decode()
    except Exception:  # noqa: BLE001
        return False
    if "slots available now" in txt or "Rate limit: 0" in txt:
        return True
    m = re.search(r"in (\d+) seconds", txt)
    if m and int(m.group(1)) < 120:
        time.sleep(int(m.group(1)) + 2)
        return True
    return False


def osm_records(els):
    out = []
    for el in els:
        t = el.get("tags") or {}
        c = el.get("center") or {}
        lat, lon = el.get("lat", c.get("lat")), el.get("lon", c.get("lon"))
        if not t.get("name") or lat is None:
            continue
        addr = " ".join(x for x in (t.get("addr:housenumber"), t.get("addr:street")) if x)
        out.append({"src": "osm", "id": f"{el['type']}/{el['id']}", "name": t["name"], "lat": lat, "lon": lon,
                    "tags": t, "food": osm_food(t), "website": t.get("website") or t.get("contact:website") or "",
                    "email": t.get("email") or t.get("contact:email") or "",
                    "phone": t.get("phone") or t.get("contact:phone") or "",
                    "address": ", ".join(x for x in (addr, t.get("addr:city")) if x),
                    "facebook": t.get("contact:facebook") or t.get("facebook") or "",
                    "instagram": t.get("contact:instagram") or t.get("instagram") or "",
                    "brand": t.get("brand:wikidata") or "", "status": "open"})
    return out


def harvest_osm(order, pause=60):
    """One Overpass query per ring county, in `order` (counties with the most unsearched cells first)."""
    os.makedirs(_cache("osm"), exist_ok=True)
    n = fails = 0
    for county in order:
        path = _cache(f"osm/{county.replace(' ', '_')}.json")
        if os.path.exists(path):
            continue
        els = None
        for base in OVERPASS:
            if not _slots_free(base):
                log(f"OSM {county}: no free slot at {base.split('/')[2]}")
                continue
            body = urllib.parse.urlencode({"data": overpass_query(county)}).encode()
            req = urllib.request.Request(base + "/interpreter", data=body, headers={"User-Agent": UA})
            try:
                els = json.loads(urllib.request.urlopen(req, timeout=240).read())["elements"]
                break
            except Exception as ex:  # noqa: BLE001  (429 / 504 / reset: try the other server once, then move on)
                log(f"OSM {county} via {base.split('/')[2]}: {str(ex)[:90]}")
                time.sleep(pause)
        if els is None:
            fails += 1
            log(f"OSM {county}: not fetched this run")
            if fails >= 3:
                log("OSM: servers busy three times in a row; stopping here (a rerun resumes from the cache)")
                break
            time.sleep(300)  # back off well before asking again
            continue
        fails = 0
        json.dump(els, open(path, "w"))
        n += 1
        log(f"OSM {county}: {len(els)} elements")
        time.sleep(pause)
    return n


def osm_cached():
    d = _cache("osm")
    if not os.path.isdir(d):
        return [], ""
    fs = sorted(os.listdir(d))
    recs = [r for f in fs for r in osm_records(json.load(open(os.path.join(d, f))))]
    tag = ("overpass@" + max(datetime.date.fromtimestamp(os.path.getmtime(os.path.join(d, f))).isoformat()
                             for f in fs)) if fs else ""
    return recs, tag


def atp_spiders(run, qids, brand_names=frozenset()):
    path = _cache(f"atp_insights_{run['run_id']}.json")
    if not os.path.exists(path):
        json.dump(fetch_json(run["insights_url"], 180), open(path, "w"))
    spiders = set()
    for b in json.load(open(path))["data"]:
        if b.get("code") in qids or (brand_names and fold(b.get("nsi_brand") or b.get("atp_brand")) in brand_names):
            spiders |= set((b.get("atp_splits") or {}).get("US", {}))
    return sorted(spiders)


def harvest_atp(qids, brand_names=frozenset(), pause=2.0):
    run = fetch_json("https://data.alltheplaces.xyz/runs/latest.json")
    base = run["output_url"].rsplit("/", 1)[0] + "/output/"
    d = _cache(f"atp/{run['run_id']}")
    os.makedirs(d, exist_ok=True)
    box = ring()["box"]
    spiders = atp_spiders(run, qids, brand_names)
    log(f"ATP run {run['run_id']}: {len(spiders)} US spiders for {len(qids)} brands seen in the ring")
    for n, sp in enumerate(spiders, 1):
        path = os.path.join(d, sp + ".json")
        if os.path.exists(path):
            continue
        keep = []
        try:
            r = urllib.request.urlopen(urllib.request.Request(base + sp + ".geojson", headers={"User-Agent": UA}),
                                       timeout=120)
            for line in r:  # one feature per line: streamed, only features inside the ring box are kept
                m = re.search(rb'"coordinates":\s*\[\s*(-?[\d.]+)\s*,\s*(-?[\d.]+)', line)
                if m and in_box(float(m.group(2)), float(m.group(1)), box):
                    keep.append(json.loads(line.decode().rstrip().rstrip(",")))
        except Exception as ex:  # noqa: BLE001  (404: spider had no output this week)
            log(f"ATP {sp}: {str(ex)[:80]}")
            keep = None
        json.dump(keep or [], open(path, "w"))
        if n % 25 == 0:
            log(f"ATP: {n}/{len(spiders)} spiders")
        time.sleep(pause)
    return run["run_id"]


def atp_cached():
    d = _cache("atp")
    runs = sorted(os.listdir(d)) if os.path.isdir(d) else []
    if not runs:
        return [], ""
    out = []
    for f in sorted(os.listdir(os.path.join(d, runs[-1]))):
        sp = f[:-5]
        for x in json.load(open(os.path.join(d, runs[-1], f))):
            p, (lon, lat) = x["properties"], x["geometry"]["coordinates"][:2]
            if not (p.get("name") or p.get("brand")):
                continue
            addr = p.get("addr:street_address") or " ".join(
                y for y in (p.get("addr:housenumber"), p.get("addr:street")) if y)
            out.append({"src": "atp", "id": f"{sp}/{x.get('id')}", "name": p.get("name") or p.get("brand"),
                        "lat": lat, "lon": lon, "tags": {k: v for k, v in p.items() if not k.startswith("@")},
                        "food": atp_food(p), "website": p.get("website") or "", "email": p.get("email") or "",
                        "phone": p.get("phone") or "",
                        "address": ", ".join(y for y in (addr, p.get("addr:city")) if y), "facebook": "",
                        "instagram": "", "brand": p.get("brand:wikidata") or "", "status": "open"})
    return out, runs[-1]


# ---------------------------------------------------------------- clustering + master matching
def cluster(recs):
    """Records -> clusters: same folded name in the same res-8 cell or a neighbouring one (within-run dedupe)."""
    import h3
    from londonfood.categories import categorize
    by, out = {}, []
    for r in sorted(recs, key=lambda r: PRIORITY[r["src"]]):
        c8 = h3.latlng_to_cell(r["lat"], r["lon"], RES_FINE)
        k = fold(r["name"])
        hit = next((cl for c in h3.grid_disk(c8, 1) for cl in by.get((c, k), [])), None)
        if hit is None:
            hit = {"recs": [], "cell8": c8, "key": k}
            out.append(hit)
            by.setdefault((c8, k), []).append(hit)
        hit["recs"].append(r)
    for cl in out:
        rs = cl["recs"]
        cl["srcs"] = sorted({r["src"] for r in rs}, key=PRIORITY.get)
        cl["name"], cl["lat"], cl["lon"], cl["city"] = rs[0]["name"], rs[0]["lat"], rs[0]["lon"], rs[0].get("city", "")
        for k in ("website", "phone", "address", "facebook", "instagram", "brand"):
            cl[k] = next((r[k] for r in rs if r.get(k)), "")
        cl["emails"] = list(dict.fromkeys(r["email"].strip().lower() for r in rs if r.get("email")))
        cl["closed_overture"] = any(r["src"] == "overture" and not is_open_overture(r["status"]) for r in rs)
        cl["open_other"] = any(r["src"] != "overture" for r in rs)
        cl["category"] = next((r.get("category") for r in rs if r.get("category")), "")
        tags = next((r["tags"] for r in rs if r.get("tags")), None)
        if tags:
            cl["category"] = "; ".join(categorize(tags)) or cl["category"]
    return out


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


class Master:
    """Indexes over the master rows, and the match rules (columbus_lists guards + the substring guard)."""

    def __init__(self, rows):
        import columbus_lists as cl
        self.cl, self.rows = cl, rows
        self.by_email, self.by_page, self.by_dom, self.by_phone, self.by_key, self.by_cell = {}, {}, {}, {}, {}, {}
        self.by_street = {}
        for r in rows:
            self.index(r)

    def index(self, r):
        import h3
        cl = self.cl
        for e in [r["email"]] + (r.get("other_emails") or "").split(";"):
            if e.strip():
                self.by_email.setdefault(e.strip().lower(), []).append(r)
        if r["website"]:
            self.by_page.setdefault(names.site_key(r["website"]), []).append(r)
            self.by_dom.setdefault(cl.dom(r["website"]), []).append(r)
        if cl.phone10(r["phone"]):
            self.by_phone.setdefault(cl.phone10(r["phone"]), []).append(r)
        self.by_key.setdefault(fold(r["name"]), []).append(r)
        if cl.street_key(r.get("address")):  # same street address in the same town (a row with no map point)
            self.by_street.setdefault((cl.street_key(r["address"]), r["city"]), []).append(r)
        la, lo = _f(r.get("lat")), _f(r.get("lon"))
        if la is not None and lo is not None:
            self.by_cell.setdefault(h3.latlng_to_cell(la, lo, RES_FINE), []).append(r)

    @staticmethod
    def near(e, r, m):
        la, lo = _f(r.get("lat")), _f(r.get("lon"))
        return la is not None and lo is not None and names.near({"lat": e["lat"], "lon": e["lon"]},
                                                                  {"lat": la, "lon": lo}, m)

    def far(self, e, r, m):
        return _f(r.get("lat")) is not None and not self.near(e, r, m)

    def local(self, e, r, m):
        """Within m metres; for a master row with no map point, the same town or the same street address."""
        if _f(r.get("lat")) is not None:
            return self.near(e, r, m)
        se = self.cl.street_key(e.get("address"))
        return e["city"] == r["city"] or bool(se and se == self.cl.street_key(r.get("address")))

    def match(self, e):
        """('match', row) | ('ambiguous', row) | (None, None) for a cluster e (name, city, lat, lon, phone,
        address, website, emails)."""
        import h3
        cl = self.cl

        def ok_name(r):  # a similar name, and not plainly another branch (two different house numbers)
            return (cl.names_overlap(e["name"], r["name"]) or bool(name_relation(e["name"], r["name"]))) \
                and not house_conflict(e, r)

        for em in e["emails"]:
            rs = self.by_email.get(em, [])
            for r in rs:
                if ok_name(r) and self.local(e, r, 3000):
                    return "match", r
            if rs and not any(ok_name(r) for r in rs):
                return "ambiguous", rs[0]  # one mailbox, another business name: a group address, leave it
        if e["website"]:
            for r in self.by_page.get(names.site_key(e["website"]), []):
                if ok_name(r) and (self.near(e, r, 400) or cl.same_line(e, r)
                                   or (_f(r.get("lat")) is None and cl.same_place(e, r))):
                    return "match", r
            for r in self.by_dom.get(cl.dom(e["website"]), []):
                if ok_name(r) and (self.near(e, r, 250) or cl.same_line(e, r)):
                    return "match", r
        p = cl.phone10(e["phone"])
        rs = self.by_phone.get(p, []) if p else []
        for r in rs:
            if ok_name(r) and ((len(rs) == 1 and self.local(e, r, 3000)) or self.near(e, r, 300)):
                return "match", r
        if rs and not any(ok_name(r) for r in rs):
            return "ambiguous", rs[0]  # a shared line (food-hall stalls): nothing put on the other business
        cands = list(self.by_key.get(fold(e["name"]), []))
        cands += [r for r in self.by_street.get((cl.street_key(e.get("address")), e["city"]), [])
                  if not any(r is x for x in cands)]  # "City Barbeque" / "City Barbeque (Gahanna)", 108 S Stygler
        c8 = h3.latlng_to_cell(e["lat"], e["lon"], RES_FINE)
        cands += [r for c in h3.grid_disk(c8, 2) for r in self.by_cell.get(c, []) if not any(r is x for x in cands)]
        ambiguous = None
        for r in cands:
            rel = name_relation(e["name"], r["name"])
            if not rel or cl.prefix_only_conflict(e, r):
                continue
            line = cl.same_line(e, r)
            if rel == "equal" and (self.near(e, r, 300) or line or (
                    _f(r.get("lat")) is None and e["city"] == r["city"] and not cl.far_in_bucket(e, r))):
                return "match", r
            if rel == "substring" and name_match_ok(e["name"], r["name"], line):
                return "match", r  # substring guard: only with the same street address or phone
            if self.near(e, r, 150) or (rel == "equal" and e["city"] == r["city"] and not self.far(e, r, 1500)):
                ambiguous = ambiguous or r  # similar name next door, no address or phone to confirm: leave it
        if ambiguous is not None:
            return "ambiguous", ambiguous
        return None, None


def _clean_site(w):
    import columbus_sweep as cs
    w = (w or "").strip()
    if not w or emails.not_venue_site(w) or emails.is_aggregator(w) or cs.OFFICIAL_SKIP.search(w) \
            or any(x in w.lower() for x in cs.NOT_VENUE_EXTRA) or any(d in w.lower() for d in cs.NOT_VENUE_SITES):
        return ""
    w = w if "://" in w else "https://" + w
    u = urllib.parse.urlparse(w)
    if cs.PLACEHOLDER_SITE.search(u.netloc.lower().split(":")[0]):
        return ""  # generated placeholder pages (hub.biz ...), not the venue's own site
    if re.search(r"(^|&)utm_", u.query):
        w = u._replace(query="").geturl()
    return emails.normalize_url(w)


def _social(c, kind):
    import columbus_sweep as cs
    if c.get("brand"):
        return ""  # a chain branch: the map's page is usually the brand's, not this location's
    v = c.get(kind) or ""
    s = social.canonical_instagram(v) if kind == "instagram" else social.canonical_facebook(v)
    if not s or s.rstrip("/").split("/")[-1].lower() in cs.PLATFORM_IG or re.search(r"instagram\.com/(p|reel)/", s):
        return ""
    return s


def _house(a):
    m = re.match(r"\s*(\d+)\b", a or "")
    return m.group(1) if m else ""


def house_conflict(e, r):
    """True when both addresses start with a house number and the numbers differ: two branches that share a
    website, mailbox or phone line (Qamaria Coffee at 6181 Sawmill Rd and at 8911 S Old State Rd)."""
    a, b = _house(e.get("address")), _house(r.get("address"))
    return bool(a and b and a != b)


def same_street(e, r):
    import columbus_lists as cl
    k = cl.street_key(e.get("address"))
    return bool(k and k == cl.street_key(r.get("address")))


def fill(r, c, mx, st):
    """Blank fields of a matched master row from the cluster; never overwrites what the row has."""
    import columbus_sweep as cs
    add = []
    if not r["website"]:
        w = _clean_site(c["website"])
        if w and cs.site_belongs(r["name"], w):
            r["website"], r["form_status"], r["contact_form_url"] = w, "", ""
            add.append("website")
    if not r["email"]:
        for em in c["emails"]:
            if em.split("@")[-1] in emails.FREEMAIL and not cs.email_belongs(r["name"], em):
                continue  # a free-mail address that does not name the venue: maybe the owner's or another's
            if cs.listing_email_ok(em, r["name"], r["website"], mx):
                r["email"] = em
                add.append("email")
                break
    if not r["phone"] and c["phone"]:
        r["phone"] = cs.fmt_phone(c["phone"])
        if r["phone"]:
            add.append("phone")
    for k in ("instagram", "facebook"):
        if not r.get(k):
            v = _social(c, k)
            if v:
                r[k] = v
                add.append(k)
    if not r.get("lat") and c.get("lat") and (c.get("city") == r["city"] or same_street(c, r)):
        r["lat"], r["lon"] = c["lat"], c["lon"]  # never a map point in another town (a vendor's market stall)
    for k in add:
        st[k] += 1
    if add:
        r["source"] += " + " + "/".join(add) + " from " + "/".join(LABEL[s] for s in c["srcs"])
    return add


def load_records():
    ovs = sorted(f for f in os.listdir(GEO) if f.startswith("overture_") and f.endswith(".json"))
    ov = json.load(open(os.path.join(GEO, ovs[-1])))
    tags, recs = {"overture": ov["release"]}, list(ov["places"])
    o, t = osm_cached()
    if o:
        recs += o
        tags["osm"] = t
    a, t = atp_cached()
    if a:
        recs += a
        tags["atp"] = t
    return recs, tags


def merge(dry_run=False):
    import h3
    import columbus_deliver as cd
    import columbus_sweep as cs
    from londonfood import validate
    lock = cd.master_lock()  # noqa: F841
    led = init_ledger()
    rows = list(csv.DictReader(open(MASTER, newline="")))
    fields = list(rows[0].keys())
    before = [dict(r) for r in rows]
    mx = validate.MXChecker(os.path.join(cs.CACHE, "mx.jsonl"))
    recs, tags = load_records()
    stats = {s: {"read_in_ring": 0, "food": 0, "matched": 0, "added": 0, "ambiguous": 0, "closed_dropped": 0,
                 "closed_flagged": 0, "closed_but_open_elsewhere": 0, "uncorroborated": 0, "skipped_same_data": 0,
                 "email": 0, "website": 0, "phone": 0, "instagram": 0, "facebook": 0} for s in SOURCES[:3]}
    where = buckets([(str(i), r["lat"], r["lon"]) for i, r in enumerate(recs)])
    kept = []
    for i, r in enumerate(recs):
        b = where.get(str(i))
        if not b:
            continue  # outside the 1-hour ring
        stats[r["src"]]["read_in_ring"] += 1
        if r.get("food") is False or cs.NOT_FOOD_NAME.search(r["name"]) or cs.CLOSED_NAME.search(r["name"]) \
                or NOT_VENUE_NAME.search(r["name"]):
            continue
        r["city"] = b
        stats[r["src"]]["food"] += 1
        kept.append(r)
    counts = {}
    for r in kept:
        c7 = h3.latlng_to_cell(r["lat"], r["lon"], RES)
        counts[c7] = counts.get(c7, 0) + 1
    refine(led, counts)
    clusters = cluster(kept)
    shared = {}
    for c in clusters:
        c["work"] = work_cell(led, c["lat"], c["lon"])
        for k in ("facebook", "instagram"):
            if c.get(k):
                shared[c[k].lower().rstrip("/")] = shared.get(c[k].lower().rstrip("/"), 0) + 1
    for c in clusters:  # a page on 3+ places is a brand's or a group's page, not this venue's own
        for k in ("facebook", "instagram"):
            if c.get(k) and shared[c[k].lower().rstrip("/")] >= 3:
                c[k] = ""
    m = Master(rows)
    order = {c["cell"]: n for n, c in enumerate(ledger_order(list(led.values()), "overture"))}
    clusters.sort(key=lambda c: order.get(c["work"], 1 << 30))  # unsearched cells first
    flags, added, touched = [], [], {}
    samples = {"added": [], "ambiguous": [], "closed_flagged": []}
    for c in clusters:
        lc = led.get(c["work"]) or {}
        if all(lc.get(s) == tags.get(s) for s in c["srcs"]):
            for s in c["srcs"]:
                stats[s]["skipped_same_data"] += 1
            continue
        touched.setdefault(c["work"], set()).update(c["srcs"])
        kind, r = m.match(c)
        main = c["srcs"][0]
        if c["closed_overture"] and not c["open_other"]:
            if kind == "match":
                stats["overture"]["closed_flagged"] += 1
                ov = next(x for x in c["recs"] if x["src"] == "overture")
                flags.append({"name": r["name"], "city": r["city"], "address": r["address"], "website": r["website"],
                              "email": r["email"], "overture_status": ov["status"], "overture_id": ov["id"],
                              "overture_release": tags["overture"], "second_source": "not in OSM or All The Places",
                              "action": "flagged for review, kept in master"})
                samples["closed_flagged"].append((r["name"], r["city"], ov["status"]))
            else:
                stats["overture"]["closed_dropped"] += 1
            continue
        if c["closed_overture"]:
            stats["overture"]["closed_but_open_elsewhere"] += 1
        if kind == "ambiguous":
            for s in c["srcs"]:
                stats[s]["ambiguous"] += 1
            samples["ambiguous"].append((c["name"], c["city"], "~", r["name"], r["city"]))
            continue
        if kind == "match":
            for s in c["srcs"]:
                stats[s]["matched"] += 1
            prev = {k: r.get(k, "") for k in ("email", "website", "phone", "instagram", "facebook")}
            for k in fill(r, c, mx, stats[main]):
                samples.setdefault("fill_" + k, []).append((c["name"], "->", r["name"], r["city"], prev[k], r[k]))
            continue
        if len(c["srcs"]) < 2 and c["srcs"] != ["atp"]:
            stats[main]["uncorroborated"] += 1
            continue
        new = {f: "" for f in fields}
        new.update({"name": re.sub(r"\s+", " ", c["name"]).strip(), "city": c["city"], "address": c["address"],
                    "phone": cs.fmt_phone(c["phone"]), "category": c["category"] or "Restaurant",
                    "source": " + ".join(LABEL[s] + (f" {tags[s]}" if s in ("overture", "atp") else "")
                                         for s in c["srcs"]) + " (geo sources agree)",
                    "verified_date": datetime.date.today().isoformat(), "lat": c["lat"], "lon": c["lon"]})
        w = _clean_site(c["website"])
        if w and cs.site_belongs(new["name"], w):
            new["website"] = w
        new["instagram"], new["facebook"] = _social(c, "instagram"), _social(c, "facebook")
        for em in c["emails"]:
            if em.split("@")[-1] not in emails.FREEMAIL and cs.listing_email_ok(em, new["name"], new["website"], mx):
                new["email"] = em
                break
        rows.append(new)
        m.index(new)
        added.append(new)
        samples["added"].append((new["name"], new["city"], new["source"][:60], new["website"][:50]))
        stats[main]["added"] += 1
        for k in ("email", "website", "phone", "instagram", "facebook"):
            stats[main][k] += bool(new[k])
    report = {"tags": tags, "stats": stats, "clusters": len(clusters), "added": len(added),
              "closed_flags": len(flags), "samples": {k: v[:15] for k, v in samples.items()}}
    if dry_run:
        print(json.dumps(report, indent=1, default=str))
        return report
    os.makedirs(_cache("backups"), exist_ok=True)
    bak = _cache(f"backups/master_{datetime.datetime.now():%Y%m%d_%H%M%S}.csv")
    shutil.copy(MASTER, bak)
    with open(MASTER, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    if flags:
        old = list(csv.DictReader(open(CLOSED_FLAGS, newline=""))) if os.path.exists(CLOSED_FLAGS) else []
        seen = {(x["name"], x["city"]) for x in old}
        with open(CLOSED_FLAGS, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(flags[0].keys()))
            w.writeheader()
            w.writerows(old + [x for x in flags if (x["name"], x["city"]) not in seen])
    # Overture and ATP pulls cover the whole ring box: every cell is searched with them. OSM is per county: only
    # cells in a county whose query is cached.
    osm_done = {f[:-5].replace("_", " ") for f in os.listdir(_cache("osm"))} if os.path.isdir(_cache("osm")) else set()
    county = county_of_buckets({r["bucket"] for r in led.values()})
    for r in led.values():
        for s in tags:
            if s != "osm" or county.get(r["bucket"]) in osm_done:
                r[s] = tags[s]
    save_ledger(led)
    changed = {}
    for b, r in zip(before, rows):
        for k in fields:
            if b.get(k, "") != r.get(k, "") and k != "source":
                changed[k] = changed.get(k, 0) + 1
    report.update(backup=bak, changed_fields=changed, cells_with_records=len(touched))
    report["lanes"] = cd.write(rows)
    report["overlap"] = cd.overlap()
    report["h3"] = cell_summary(led)
    print(json.dumps(report, indent=1, default=str))
    json.dump(report, open(_cache("last_merge.json"), "w"), indent=1, default=str)
    return report


def enrich():
    """New geo venues and rows that got a website here: the lane's own website crawl (columbus_lists.enrich)."""
    import columbus_deliver as cd
    import columbus_lists as cl
    lock = cd.master_lock()  # noqa: F841
    mark = ["(geo sources agree)"] + [" from " + LABEL[s] for s in ("overture", "osm", "atp")]
    cl.enrich(select=lambda r: any(x in r["source"] for x in mark))
    rows = list(csv.DictReader(open(MASTER, newline="")))
    print(json.dumps({"lanes": cd.write(rows), "overlap": cd.overlap()}))


def county_of_buckets(bs):
    """Ring bucket (town or 'Rest of X County') -> county name, by the town centre's county polygon."""
    import columbus_sweep as cs
    polys = ring()["polys"]
    counties = {k: v for k, v in polys.items() if k.startswith("Rest of")}
    out = {b: b[len("Rest of "):-len(" County")] for b in bs if b.startswith("Rest of")}
    pts = [(b, *cs.TOWNS[b]) for b in bs if not b.startswith("Rest of") and cs.TOWNS.get(b)]
    for b, t in cs.assign(pts, counties).items():
        out[b] = t[len("Rest of "):-len(" County")]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--harvest", nargs="*", choices=["overture", "osm", "atp", "fsq"])
    ap.add_argument("--merge", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--enrich", action="store_true")
    ap.add_argument("--ledger", action="store_true", help="build / show the H3 cell ledger")
    a = ap.parse_args()
    if a.ledger:
        print(json.dumps(cell_summary(init_ledger())))
    for s in a.harvest or []:
        if s == "overture":
            ov = harvest_overture()
            log(f"Overture {ov['release']}: {len(ov['places'])} places in the ring box")
        elif s == "osm":
            import columbus_sweep as cs
            led = init_ledger()
            todo = {}
            for r in led.values():
                if r["res"] == str(RES) and not r.get("osm"):
                    todo[r["bucket"]] = todo.get(r["bucket"], 0) + 1
            county = county_of_buckets(set(todo))
            per = {}
            for b, n in todo.items():
                per[county.get(b, "")] = per.get(county.get(b, ""), 0) + n
            order = sorted(cs.COUNTIES, key=lambda c: -per.get(c, 0))
            log(f"OSM: {harvest_osm(order)} counties fetched this run")
        elif s == "atp":
            ov = harvest_overture()
            qids = {p["brand"] for p in ov["places"] if p.get("brand")}
            qids |= {r["brand"] for r in osm_cached()[0] if r.get("brand")}
            # brands seen in the ring: wikidata ids on Overture / OSM places, and names of 2+ master venues
            cnt = {}
            for r in csv.DictReader(open(MASTER, newline="")):
                cnt[fold(r["name"])] = cnt.get(fold(r["name"]), 0) + 1
            log(f"ATP run {harvest_atp(qids, {k for k, n in cnt.items() if n >= 2 and len(k) >= 4})} cached")
        elif s == "fsq":
            log("Foursquare OS Places: " + fsq_check())
    if a.merge or a.dry_run:
        merge(dry_run=a.dry_run)
    if a.enrich:
        enrich()


if __name__ == "__main__":
    main()
