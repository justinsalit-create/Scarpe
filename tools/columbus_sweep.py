"""Columbus, Ohio suburbs: food-venue emails, Instagram pages and working contact forms, town by town.

    python3 tools/columbus_sweep.py            # every town not done yet, committing after each
    python3 tools/columbus_sweep.py --towns Bexley Whitehall

Sources: Overture Maps places (inside each town's Overture boundary) and OpenStreetMap, then each
venue's own website (homepage, contact-like pages, usual paths) for published emails, its Instagram
link and its contact form. Nothing is guessed. Every email domain is MX-checked. Every contact form
URL is opened and classified working / no_form / dead / bot_blocked / wrong_page; bot-blocked and
JS-only pages get a real-browser recheck (tools/form_check.js) before being dropped, and only
working forms are written to the contact-forms file.

Writes to <out>/ (default: hmm-partner-finder/muse-claude-handoffs/results/columbus):
columbus_claude_master.csv, _emails.csv, _instagram.csv, _contact_forms.csv, STATUS.md.
Cache: ~/.foodcontacts-cache/columbus/.
"""

import argparse
import concurrent.futures as cf
import csv
import datetime
import html
import json
import os
import re
import subprocess
import sys
import time
import threading
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
from londonfood import emails, http, names, osm, overture, social, validate  # noqa: E402
from londonfood.categories import categorize  # noqa: E402

CACHE = os.path.expanduser("~/.foodcontacts-cache/columbus")
OUT = "/home/user/hmm-partner-finder/muse-claude-handoffs/results/columbus"
TODAY = datetime.date.today().isoformat()

# Town centres; Overture locality boundaries whose centroid is within 6 km are the town's area.
TOWNS = {
    "Delaware": (40.2987, -83.0680), "Newark": (40.0581, -82.4013), "Lancaster": (39.7137, -82.5993),
    "Marion": (40.5887, -83.1285), "Mount Vernon": (40.3934, -82.4857), "Circleville": (39.6006, -82.9460),
    "Marysville": (40.2364, -83.3671), "Chillicothe": (39.3331, -82.9824), "Springfield": (39.9242, -83.8088),
    "Zanesville": (39.9403, -82.0132), "Granville": (40.0681, -82.5196), "Heath": (40.0228, -82.4446),
    "Pickerington": (39.8842, -82.7535), "Canal Winchester": (39.8429, -82.8046),
    "Grove City": (39.8815, -83.0930), "Hilliard": (40.0334, -83.1582), "Dublin": (40.0992, -83.1141),
    "Worthington": (40.0931, -83.0180), "Westerville": (40.1262, -82.9291), "Gahanna": (40.0192, -82.8793),
    "Reynoldsburg": (39.9548, -82.8121), "Upper Arlington": (40.0276, -83.0624), "Bexley": (39.9689, -82.9377),
    "Whitehall": (39.9667, -82.8855), "Groveport": (39.8784, -82.8838), "Pataskala": (39.9956, -82.6743),
    "Sunbury": (40.2426, -82.8591), "Lewis Center": (40.1984, -83.0102), "Powell": (40.1578, -83.0752),
    "New Albany": (40.0812, -82.8088), "Johnstown": (40.1537, -82.6852), "Hebron": (39.9615, -82.4913),
    "Buckeye Lake": (39.9337, -82.4724), "Logan": (39.5401, -82.4071),
}
# Second ring (added when the target went to 10,000): other towns about an hour's drive or less from Columbus.
# Mansfield, Xenia and Washington Court House are at the edge (about an hour).
TOWNS_RING2 = {
    "Grandview Heights": (39.9798, -83.0408), "Minerva Park": (40.0760, -82.9440), "Obetz": (39.8787, -82.9507),
    "Lockbourne": (39.8090, -82.9730), "Plain City": (40.1073, -83.2674), "Galena": (40.2156, -82.8796),
    "Ashville": (39.7156, -82.9529), "Lithopolis": (39.8029, -82.8063), "Commercial Point": (39.7687, -83.0574),
    "Harrisburg": (39.8126, -83.1813), "West Jefferson": (39.9445, -83.2688), "London": (39.8865, -83.4483),
    "Mount Sterling": (39.7195, -83.2652), "Washington Court House": (39.5364, -83.4391),
    "Urbana": (40.1084, -83.7524), "Mechanicsburg": (40.0717, -83.5563), "Bellefontaine": (40.3612, -83.7597),
    "Richwood": (40.4270, -83.2969), "Ostrander": (40.2645, -83.2105), "Prospect": (40.4503, -83.1885),
    "Waldo": (40.4592, -83.0813), "Cardington": (40.5006, -82.8935), "Mount Gilead": (40.5492, -82.8274),
    "Centerburg": (40.3045, -82.6963), "Fredericktown": (40.4806, -82.5410), "Gambier": (40.3756, -82.3971),
    "Utica": (40.2334, -82.4513), "Kirkersville": (39.9573, -82.5960), "Millersport": (39.9003, -82.5374),
    "Baltimore": (39.8456, -82.6007), "Thornville": (39.8962, -82.4171), "Somerset": (39.8073, -82.2971),
    "New Lexington": (39.7140, -82.2085), "Crooksville": (39.7690, -82.0921), "Roseville": (39.8073, -82.0718),
    "Laurelville": (39.4709, -82.7385), "New Holland": (39.5545, -83.2602), "Kingston": (39.4734, -82.9104),
    "Frankfort": (39.4048, -83.1810), "Yellow Springs": (39.8064, -83.8869), "Cedarville": (39.7442, -83.8085),
    "South Charleston": (39.8259, -83.6344), "Xenia": (39.6848, -83.9297), "Mansfield": (40.7584, -82.5154),
}
TOWNS.update(TOWNS_RING2)
# Third ring: the rest of each county within about an hour (venues outside every town above and outside the
# City of Columbus, which Muse covers). Overture data only (an OSM query per county is too heavy).
COUNTIES = ["Franklin", "Delaware", "Licking", "Fairfield", "Pickaway", "Madison", "Union", "Knox", "Morrow",
            "Marion", "Ross", "Hocking", "Perry", "Muskingum", "Clark", "Champaign", "Fayette", "Logan", "Greene",
            "Richland"]
for _c in COUNTIES:
    TOWNS[f"Rest of {_c} County"] = None
# City of Columbus itself (added 2026-12-27 at Justin's request; it was Muse's area before). Its boundary is the
# "_columbus" locality polygon, renamed to "Columbus" in boundaries() so venues there are labelled with it.
TOWNS["Columbus"] = (39.9612, -82.9988)
RADIUS_ONLY = {"Lewis Center": 3500}  # census-designated place: no boundary in Overture

US_FREEMAIL = ("comcast.net", "att.net", "sbcglobal.net", "ymail.com", "msn.com", "rocketmail.com",
               "bellsouth.net", "verizon.net", "charter.net", "frontier.com", "earthlink.net", "cox.net",
               "roadrunner.com", "twc.com", "wowway.com", "windstream.net", "columbus.rr.com", "outlook.com")
emails.FREEMAIL = tuple(emails.FREEMAIL) + US_FREEMAIL
OUTREACH_RANK = ["marketing", "social", "partner", "collab", "media", "press", "pr@", "catering", "events",
                 "info", "hello", "contact", "office", "manager", "general", "admin", "team", "sales", "orders",
                 "reservations", "bookings", "booking"]

FORM_PROVIDERS = re.compile(
    r"jotform\.com|wufoo\.com|typeform\.com|docs\.google\.com/forms|forms\.gle|hsforms\.net|hs-scripts|"
    r"hbspt\.forms|formstack\.com|cognitoforms\.com|123formbuilder|formsite\.com|form\.jotform|"
    r"tally\.so|airtable\.com/embed|paperform\.co|zohopublic\.com/.*/form|forms\.office\.com|"
    r"wpforms|gform_wrapper|wpcf7|ninja-forms|elementor-form|fluentform|formidable|"
    r"sqs-block-form|form-block|data-form-id|wixui-form|getform\.io|formspree\.io|basin\.usebasin|"
    r"toasttab\.com/.*(catering|contact)|ezcater", re.I)
CONTACT_PAGE = re.compile(r"contact|get-?in-?touch|reach-?us|inquir|enquir|catering|private|event|feedback|connect", re.I)
JS_SITE = re.compile(r"wix\.com|static\.wixstatic|squarespace|webflow|__NEXT_DATA__|data-reactroot|"
                     r"id=\"root\"|id=\"app\"|godaddy|websites\.godaddy|weebly|duda|popmenu|bentobox|spothopper", re.I)
BLOCKED_RX = re.compile(r"cf-chl|challenge-platform|just a moment|attention required|captcha|access denied|"
                        r"request unsuccessful|incapsula|sucuri|perimeterx|ddos-guard", re.I)
PLATFORM_IG = {"squarespace", "wix", "godaddy", "toasttab", "toast", "streetfoodfinder", "chowbus", "doordash",
               "ubereats", "grubhub", "yelp", "opentable", "popmenu", "bentobox", "spothopper", "shopify", "mailchimp",
               "wordpress", "instagram", "weebly", "menufy", "slicelife", "chownow", "square", "resy", "tock",
               "sevenrooms", "ezcater", "tripadvisor", "facebook", "googlemybusiness", "momentfeed", "olo",
               "owner.com", "ownerdotcom", "bloglovin", "elfsightcom", "elfsight", "smashballoon", "linktree"}
NOT_VENUE_EXTRA = ("streetfoodfinder", "chowbus", "e2ma", "momentfeed", "toasttab", "doordash", "grubhub",
                   "slicelife", "menufy", "order.online", "seamless", "postmates", "ezcater", "allmenus", "menupages",
                   "zmenu", "beyondmenu", "chownow", "clover.com", "yelp", "foursquare", "facebook", "instagram",
                   "linktr", "squareup.com/gift", "giftup", "app.e2ma")
IG_RX = re.compile(r"https?://(?:www\.)?instagram\.com/([A-Za-z0-9._]{1,30})/?", re.I)


def log(msg):
    print(f"[{datetime.datetime.now():%H:%M:%S}] {msg}", file=sys.stderr, flush=True)


# ---------------------------------------------------------------- boundaries + raw venues
def boundaries():
    path = os.path.join(CACHE, "boundaries.json")
    cached = json.load(open(path)) if os.path.exists(path) else {}
    want = [t for t in TOWNS if t not in RADIUS_ONLY and TOWNS[t] and t not in cached and t not in cached.get("_none", [])
            and t != "Columbus"]
    want_c = [c for c in COUNTIES if f"Rest of {c} County" not in cached]
    if cached and not want and not want_c and "_columbus" in cached:
        return cached
    rel = cached.get("_release") or overture.latest_release()
    con = overture.connect()
    divs = overture.files(rel, "divisions", "division_area")
    q = ", ".join("'" + t + "'" for t in want)
    rows = [] if not want else con.execute(f"""SELECT names.primary, ST_AsText(geometry), ST_Y(ST_Centroid(geometry)),
        ST_X(ST_Centroid(geometry)), ST_Area(geometry) FROM read_parquet({divs!r})
        WHERE country='US' AND region='US-OH' AND subtype='locality' AND names.primary IN ({q})
        AND bbox.xmin > -84.3 AND bbox.xmax < -81.6 AND bbox.ymin > 39.2 AND bbox.ymax < 40.9""").fetchall()
    out = cached
    if want_c or "_columbus" not in cached:
        qc = ", ".join(f"'{c} County'" for c in want_c) or "''"
        for name, sub, wkt, area in con.execute(f"""SELECT names.primary, subtype, ST_AsText(geometry), ST_Area(geometry)
            FROM read_parquet({divs!r}) WHERE country='US' AND region='US-OH' AND
            ((subtype='county' AND names.primary IN ({qc})) OR (subtype='locality' AND names.primary='Columbus'))
            AND bbox.xmin > -84.5 AND bbox.xmax < -81.4 AND bbox.ymin > 39.0 AND bbox.ymax < 41.1""").fetchall():
            if sub == "county":
                out.setdefault(f"Rest of {name}", []).append({"wkt": wkt, "area": area})
            elif area > 0.005:  # the city itself, not a small namesake
                out.setdefault("_columbus", []).append({"wkt": wkt, "area": area})
        log(f"county boundaries: {sorted(k for k in out if k.startswith('Rest of'))}; Columbus parts: {len(out.get('_columbus', []))}")
    for name, wkt, clat, clon, area in rows if want else []:
        lat, lon = TOWNS[name]
        if names.near({"lat": lat, "lon": lon}, {"lat": clat, "lon": clon}, 6000):
            out.setdefault(name, []).append({"wkt": wkt, "area": area})
    out["_release"] = rel
    out["_none"] = sorted(set(out.get("_none", [])) | {t for t in want if t not in out} - {"Columbus"})
    if out["_none"]:
        log(f"no Overture boundary (skipped): {out['_none']}")
    os.makedirs(CACHE, exist_ok=True)
    json.dump(out, open(path, "w"))
    return out


def town_bbox(polys, town):
    if town in RADIUS_ONLY:
        lat, lon = TOWNS[town]
        d = RADIUS_ONLY[town] / 111_000
        return lat - d, lon - d * 1.3, lat + d, lon + d * 1.3
    xs, ys = [], []
    for p in polys[town]:
        for x, y in re.findall(r"(-?\d+\.\d+) (-?\d+\.\d+)", p["wkt"]):
            xs.append(float(x)); ys.append(float(y))
    return min(ys), min(xs), max(ys), max(xs)


def assign(points, polys):
    """[(key, lat, lon)] -> {key: town}, choosing the smallest boundary containing the point."""
    import duckdb
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    con.execute("CREATE TABLE b(town VARCHAR, area DOUBLE, g GEOMETRY)")
    for t, ps in polys.items():
        if t.startswith("_") and t != "_columbus":
            continue
        for p in ps:
            con.execute("INSERT INTO b VALUES (?, ?, ST_GeomFromText(?))", [t, p["area"], p["wkt"]])
    con.execute("CREATE TABLE p(k VARCHAR, lat DOUBLE, lon DOUBLE)")
    pts = [(k, la, lo) for k, la, lo in points if la and lo]
    if pts:
        con.executemany("INSERT INTO p VALUES (?, ?, ?)", pts)
    res = {}
    for k, t in con.execute("""SELECT k, arg_min(town, area) FROM p JOIN b ON ST_Contains(b.g, ST_Point(p.lon, p.lat))
                               GROUP BY k""").fetchall():
        res[k] = t
    for k, la, lo in points:  # Lewis Center: radius, only where no other town's boundary applies
        if k not in res and la:
            for t, r in RADIUS_ONLY.items():
                if names.near({"lat": la, "lon": lo}, dict(zip(("lat", "lon"), TOWNS[t])), r):
                    res[k] = t
    return res


def overture_places(polys):
    path = os.path.join(CACHE, f"overture_places_{len(TOWNS)}.json")
    if len(TOWNS) == 34:
        path = os.path.join(CACHE, "overture_places.json")
    if os.path.exists(path):
        return json.load(open(path))
    s, w, n, e = 90, 180, -90, -180
    for t in TOWNS:
        if t not in polys and t not in RADIUS_ONLY:
            continue
        a, b, c, d = town_bbox(polys, t)
        s, w, n, e = min(s, a), min(w, b), max(n, c), max(e, d)
    con = overture.connect()
    places = overture.files(polys["_release"], "places", "place")
    box = f"bbox.xmax >= {w} AND bbox.xmin <= {e} AND bbox.ymax >= {s} AND bbox.ymin <= {n}"
    cur = con.execute(f"""SELECT id, names.primary AS name, NULL AS name_en, taxonomy.hierarchy AS hierarchy,
        websites, emails, socials, phones, addresses[1].freeform AS address, addresses[1].locality AS locality,
        addresses[1].postcode AS postcode, confidence, operating_status, sources[1].dataset AS dataset,
        ST_Y(geometry) AS lat, ST_X(geometry) AS lon
        FROM read_parquet({places!r}) WHERE {box} AND taxonomy.hierarchy[1] = 'food_and_drink'
        AND confidence >= 0.5 AND coalesce(operating_status, 'open') = 'open'""")
    cols = [c[0] for c in cur.description]
    rows = [{c: (list(v) if isinstance(v, tuple) else v) for c, v in zip(cols, r)} for r in cur.fetchall()]
    json.dump(rows, open(path, "w"))
    return rows


def osm_elements(polys, town):
    """OSM venues in the town's box (cached). Two quick tries; on failure the town goes ahead on Overture
    alone and the next run retries (towns without OSM yet are listed in osm_missing.json)."""
    path = os.path.join(CACHE, "osm", f"columbus_{town.replace(' ', '_')}.json")
    if os.path.exists(path):
        return json.load(open(path))
    s, w, n, e = town_bbox(polys, town)
    q = osm.QUERY.replace('area["boundary"="administrative"]["name"="{borough}"]->.b;\n', "").replace(
        "(area.b)", f"({s},{w},{n},{e})").replace("[timeout:300]", "[timeout:90]")
    body = urllib.parse.urlencode({"data": q}).encode()
    for url in osm.OVERPASS_URLS[:3]:
        try:
            els = json.loads(http.get(url, timeout=120, data=body, max_bytes=100_000_000)[1])["elements"]
        except Exception as ex:
            log(f"  OSM {town} via {url.split('/')[2]}: {str(ex)[:80]}")
            continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        json.dump(els, open(path, "w"))
        return els
    return None


def raw_venues(polys):
    """Overture venues, labelled with their town (cached)."""
    path = os.path.join(CACHE, "venues_overture.json" if len(TOWNS) == 34 else f"venues_overture_{len(TOWNS)}.json")
    if os.path.exists(path):
        return json.load(open(path))
    venues = []
    for p in overture_places(polys):
        v = overture.to_venue(p)
        v["locality"] = p.get("locality") or ""
        v["source"] = "Overture Maps" + (f" ({p['dataset']})" if p.get("dataset") else "")
        venues.append(v)
    where = assign([(str(i), v["lat"], v["lon"]) for i, v in enumerate(venues)], polys)
    out = []
    for i, v in enumerate(venues):
        if str(i) in where:
            v["city"] = where[str(i)]
            out.append(v)
    json.dump(out, open(path, "w"))
    log(f"{len(out)} Overture venues in the {len(TOWNS)} towns")
    return out


def osm_venues(polys, town):
    """OSM venues inside this town (OSM first in the list: its data wins in the dedupe). None if not downloaded."""
    if town.startswith("Rest of"):
        return []
    els = osm_elements(polys, town)
    if els is None:
        return None
    vs = []
    for el in els:
        v = osm.to_venue(el, "")
        if v["name"]:
            v["source"] = "OpenStreetMap"
            v["locality"] = v["tags"].get("addr:city", "")
            vs.append(v)
    where = assign([(str(i), v["lat"], v["lon"]) for i, v in enumerate(vs)], polys)
    return [dict(v, city=town) for i, v in enumerate(vs) if where.get(str(i)) == town]


# ---------------------------------------------------------------- website crawl
class SiteCache:
    def __init__(self, path):
        self.path, self.lock, self.data = path, threading.Lock(), {}
        if os.path.exists(path):
            for line in open(path):
                try:
                    r = json.loads(line)
                    self.data[r["key"]] = r
                except ValueError:
                    pass

    @staticmethod
    def key(url):
        return names.site_key(emails.normalize_url(url))

    def get(self, url):
        return self.data.get(self.key(url))

    def put(self, url, rec):
        rec["key"] = self.key(url)
        with self.lock:
            self.data[rec["key"]] = rec
            with open(self.path, "a") as f:
                f.write(json.dumps(rec) + "\n")


def has_contact_form(page):
    """A real message form on the page (not a newsletter box or a search field)."""
    if FORM_PROVIDERS.search(page):
        return True
    for form in re.findall(r"(?is)<form\b.*?</form>", page):
        if re.search(r"(?i)<textarea", form) or (
                len(re.findall(r"(?i)<input\b(?![^>]*type=[\"']?(hidden|submit|button|checkbox|radio))", form)) >= 3
                and re.search(r"(?i)message|comment|inquir|enquir|question|subject", form)):
            if not re.search(r"(?i)role=[\"']?search|name=[\"']?(q|s|search)[\"' ]", form):
                return True
    return False


def crawl_site(url):
    """Homepage + contact-ish pages: emails, Instagram handles, contact-form candidates, status."""
    url = emails.normalize_url(url)
    rec = {"emails": [], "instagram": [], "forms": [], "contact_pages": [], "status": "ok", "final_url": url}
    try:
        final, page = http.get(url)
    except Exception as e:
        st = emails.fetch_status(e, url)
        p = urllib.parse.urlparse(url)
        if st == "dead" and p.path.strip("/"):
            return crawl_site(f"{p.scheme}://{p.netloc}/")
        rec["status"] = st
        return rec
    tgt = emails.soft_redirect(page)
    if tgt:
        try:
            final, page = http.get(urllib.parse.urljoin(final, tgt))
        except Exception:
            pass
    rec["final_url"] = final
    st = emails.site_status(page)
    if st != "ok":
        rec["status"] = st
        return rec
    rec["js_site"] = bool(JS_SITE.search(page[:400_000]))
    pages = [(final, page)]
    links = emails.contact_links(page, final, limit=6)
    root = "{0.scheme}://{0.netloc}".format(urllib.parse.urlparse(final))
    for link in links:
        try:
            f2, p2 = http.get(link, timeout=12)
            pages.append((f2, p2))
        except Exception:
            continue
    if not any(CONTACT_PAGE.search(u) for u, _ in pages[1:]):
        for path in ("/contact", "/contact-us", "/catering", "/about"):
            try:
                f2, p2 = http.get(root + path, timeout=10)
                if names.site_key(f2) != names.site_key(final):  # not bounced back to the homepage
                    pages.append((f2, p2))
            except Exception:
                continue
    for u, p in pages:
        for e in emails.extract_emails(p):
            if e not in rec["emails"]:
                rec["emails"].append(e)
        for h in IG_RX.findall(p):
            c = social.canonical_instagram(h)
            if c and c.rstrip("/").split("/")[-1] not in PLATFORM_IG and c not in rec["instagram"]:
                rec["instagram"].append(c)
        if has_contact_form(p):
            rec["forms"].append(u)
        elif CONTACT_PAGE.search(urllib.parse.urlparse(u).path):
            rec["contact_pages"].append(u)
    # the contact page first, the homepage last
    rec["forms"].sort(key=lambda u: (not CONTACT_PAGE.search(urllib.parse.urlparse(u).path), len(u)))
    return rec


def outreach_rank(e):
    local = e.split("@")[0]
    for i, r in enumerate(OUTREACH_RANK):
        if local.startswith(r.rstrip("@")):
            return (0, i)
    return (1, 0)


# ---------------------------------------------------------------- contact form classification
def classify_form(url, site_root_key):
    """Open the URL: working / no_form / dead / bot_blocked / wrong_page / needs_browser."""
    try:
        final, page = http.get(url, timeout=15)
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            return "dead", url
        body = ""
        try:
            body = e.read(20000).decode("utf-8", "replace")
        except Exception:
            pass
        if e.code in (403, 429, 503) or BLOCKED_RX.search(body):
            return "bot_blocked", url
        return "dead", url
    except Exception as e:
        return ("dead" if emails.fetch_status(e, url) == "dead" else "bot_blocked"), url
    same_site = emails.site_root(final) == emails.site_root(url) or FORM_PROVIDERS.search(final)
    if same_site and has_contact_form(page):
        return "working", final
    if BLOCKED_RX.search(page[:20000]) and len(emails.visible_text(page).split()) < 150:
        return "bot_blocked", final
    if not same_site:
        return "wrong_page", final
    req_path = urllib.parse.urlparse(url).path.strip("/")
    if req_path and not urllib.parse.urlparse(final).path.strip("/"):
        return "wrong_page", final  # bounced to the homepage
    if JS_SITE.search(page[:400_000]) or len(emails.visible_text(page).split()) < 80:
        return "needs_browser", final
    return "no_form", final


def browser_check(urls):
    """Real Chromium render for bot-blocked / JS-only pages. {url: (status, final_url)}."""
    if not urls:
        return {}
    inp = os.path.join(CACHE, f"browser_in_{abs(hash(urls[0]))}.json")
    json.dump(urls, open(inp, "w"))
    env = dict(os.environ, NODE_PATH=subprocess.run(["npm", "root", "-g"], capture_output=True, text=True).stdout.strip())
    r = subprocess.run(["node", os.path.join(ROOT, "tools", "form_check.js"), inp], capture_output=True, text=True,
                       timeout=60 + 40 * len(urls), env=env)
    os.remove(inp)
    try:
        return {k: tuple(v) for k, v in json.loads(r.stdout).items()}
    except ValueError:
        log("browser check failed: " + r.stderr[-500:])
        return {}


# ---------------------------------------------------------------- per town
FIELDS = ["name", "email", "instagram", "website", "contact_form_url", "phone", "address", "city", "category",
          "source", "verified_date"]
EXTRA = ["facebook", "other_emails", "form_status", "lat", "lon"]


def fmt_phone(p):
    d = re.sub(r"\D", "", p or "")
    if len(d) == 11 and d.startswith("1"):
        d = d[1:]
    return f"({d[:3]}) {d[3:6]}-{d[6:]}" if len(d) == 10 else (p or "")


class State:
    """Rows already written (all towns), for cross-town dedupe."""

    def __init__(self):
        self.rows, self.keys = [], {}
        mp = os.path.join(OUT, "columbus_claude_master.csv")
        if os.path.exists(mp):
            for r in csv.DictReader(open(mp)):
                r["lat"] = float(r["lat"]) if r.get("lat") else None
                r["lon"] = float(r["lon"]) if r.get("lon") else None
                self.add(r)

    @staticmethod
    def keys_of(r):
        k = []
        if r.get("email"):
            k.append("e:" + r["email"].lower())
        if r.get("website"):
            k.append("w:" + names.site_key(r["website"]))
        p = names.phone_key(r.get("phone"), "1")
        if p:
            k.append("p:" + p)
        if r.get("instagram"):
            k.append("i:" + r["instagram"].lower())
        if r.get("lat"):
            k.append(f"g:{round(r['lat'], 3)}:{round(r['lon'], 3)}")
        return k

    def find(self, r):
        for k in self.keys_of(r):
            for c in self.keys.get(k, []):
                if k.startswith(("e:", "w:", "p:", "i:")) or (
                        names.names_match(r["name"], c["name"]) and names.near(r, c, 150)):
                    return c
        return None

    def find_other(self, r, site):
        k = "w:" + names.site_key(site)
        return next((c for c in self.keys.get(k, []) if c is not r), None)

    def add(self, r):
        self.rows.append(r)
        for k in self.keys_of(r):
            self.keys.setdefault(k, []).append(r)


def town_rows(town, venues, osm_vs, sites, mx, workers):
    vs = (osm_vs or []) + [v for v in venues if v["city"] == town]
    for v in vs:  # official site only: social / delivery links aren't the venue's website
        w = v.get("website", "")
        if w and (emails.not_venue_site(w) or any(x in w.lower() for x in NOT_VENUE_EXTRA)):
            if "instagram.com" in w.lower() and not v.get("instagram"):
                v["instagram"] = w
            v["website"] = ""
        v["website"] = emails.normalize_url(v["website"]) if v["website"] else ""
    vs = names.dedupe_venues(vs, "1")
    todo = {SiteCache.key(v["website"]): v["website"] for v in vs if v["website"] and sites.get(v["website"]) is None}
    log(f"{town}: {len(vs)} venues, crawling {len(todo)} websites")
    with cf.ThreadPoolExecutor(workers) as ex:
        futs = {ex.submit(crawl_site, u): u for u in todo.values()}
        for n, f in enumerate(cf.as_completed(futs), 1):
            try:
                sites.put(futs[f], f.result())
            except Exception as e:
                sites.put(futs[f], {"emails": [], "instagram": [], "forms": [], "contact_pages": [], "status": f"error {e}"})
            if n % 100 == 0:
                log(f"  {town}: crawled {n}/{len(todo)}")
    rows, form_jobs = [], []
    for v in vs:
        rec = sites.get(v["website"]) if v["website"] else None
        if rec and rec["status"] in ("closed",):
            continue
        site_ok = rec is not None and rec["status"] == "ok"
        site_urls = [v["website"], (rec or {}).get("final_url", "")]
        published = [e for e in re.split(r"[;,\s]+", v.get("email") or "") if e]
        found = emails.valid_emails(published + ((rec or {}).get("emails", []) if site_ok else []), site_urls) \
            if v["website"] else [emails.clean(e) for e in published if emails.clean(e)]
        found = [e for e in dict.fromkeys(found) if e and not emails.NO_OUTREACH.search(e)]
        good = [e for e in found if mx.check(e) == "valid"]
        good.sort(key=outreach_rank)
        ig = social.canonical_instagram(v.get("instagram") or "") or next(iter((rec or {}).get("instagram", [])), "")
        if ig and (re.search(r"instagram\.com/(?:p|reel|explore)/", ig) or ig.rstrip("/").split("/")[-1] in PLATFORM_IG):
            ig = ""
        cats = categorize(v.get("tags") or {}) if v.get("tags") else []
        addr = v.get("address") or ""
        if v["source"] == "OpenStreetMap" and addr:
            addr = ", ".join(filter(None, [addr, v.get("locality") or town, "OH " + (v.get("postcode") or "")])).strip()
        row = {
            "name": html.unescape(v["name"]).strip(), "email": good[0] if good else "", "instagram": ig,
            "website": "" if (rec and rec["status"] in ("dead", "parked")) else v["website"],
            "contact_form_url": "", "phone": fmt_phone(v.get("phone")), "address": addr, "city": town,
            "category": "; ".join(cats) or v.get("category", ""),
            "source": v["source"] + (" + venue website" if site_ok and good and good[0] not in [p.lower() for p in published] else ""),
            "verified_date": TODAY, "other_emails": "; ".join(good[1:4]), "form_status": "",
            "lat": v.get("lat"), "lon": v.get("lon"),
        }
        if site_ok:
            cands = list(dict.fromkeys(rec.get("forms", []) + rec.get("contact_pages", [])))[:3]
            if cands:
                form_jobs.append((row, cands, rec.get("final_url") or v["website"]))
        rows.append(row)
    check_forms(form_jobs, workers)
    return rows


def check_forms(jobs, workers):
    """Every candidate URL is opened; the first working one per venue is kept."""
    results = {}
    urls = {u for _, cands, _ in jobs for u in cands}
    with cf.ThreadPoolExecutor(workers) as ex:
        for u, r in zip(urls, ex.map(lambda u: classify_form(u, None), list(urls))):
            results[u] = r
    recheck = [u for u, (st, _) in results.items() if st in ("bot_blocked", "needs_browser")]
    log(f"  forms: {len(urls)} URLs opened, {len(recheck)} need a real-browser recheck")
    # Browser results are cached by URL, and 4 Chromium batches run at once, so a large recheck fits in one run.
    cp = os.path.join(CACHE, "browser_cache.json")
    cache = json.load(open(cp)) if os.path.exists(cp) else {}
    todo = [u for u in recheck if u not in cache]
    batches = [todo[i:i + 30] for i in range(0, len(todo), 30)]
    with cf.ThreadPoolExecutor(4) as ex:
        for got in ex.map(browser_check, batches):
            cache.update({u: list(r) for u, r in got.items()})
            json.dump(cache, open(cp, "w"))
    for u in recheck:
        if u in cache:
            results[u] = tuple(cache[u])
    for row, cands, home in jobs:
        statuses = []
        for u in cands:
            st, final = results.get(u, ("dead", u))
            if st == "needs_browser":
                st = "no_form"
            statuses.append(st)
            if st == "working":
                row["contact_form_url"], row["form_status"] = final, "working"
                break
        else:
            row["form_status"] = statuses[0] if statuses else ""



# ---------------------------------------------------------------- enrichment passes (after the towns run out)
DEEP_PATHS = ("/contact-us/", "/contact/", "/about-us/", "/about/", "/catering/", "/events/", "/private-events/",
              "/private-dining/", "/locations/", "/location/", "/our-story/", "/team/", "/faq/", "/visit/",
              "/hours-location/", "/hours-and-location/", "/info/", "/press/", "/media/", "/partnerships/")
SITEMAP_HINT = re.compile(r"contact|about|catering|event|private|location|story|team|faq|press|media|partner|visit|hours", re.I)


def deep_crawl(url):
    """Second look at a site with no email found: sitemap pages and more paths. Same rules as crawl_site."""
    url = emails.normalize_url(url)
    rec = {"emails": [], "instagram": [], "forms": [], "contact_pages": []}
    try:
        final, page = http.get(url, timeout=12)
    except Exception:
        return rec
    root = "{0.scheme}://{0.netloc}".format(urllib.parse.urlparse(final))
    urls = []
    for sm in ("/sitemap.xml", "/sitemap_index.xml", "/page-sitemap.xml"):
        try:
            _, xml = http.get(root + sm, timeout=10)
        except Exception:
            continue
        locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", xml)
        subs = [l for l in locs if l.endswith(".xml")][:3]
        for sub in subs:
            try:
                locs += re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", http.get(sub, timeout=10)[1])
            except Exception:
                pass
        urls += [l for l in locs if not l.endswith(".xml") and SITEMAP_HINT.search(urllib.parse.urlparse(l).path)
                 and emails.site_root(l) == emails.site_root(final)]
        if urls:
            break
    urls = list(dict.fromkeys(urls))[:8] + [root + p for p in DEEP_PATHS]
    seen_final = {names.site_key(final)}
    pages = [(final, page)]
    for u in urls:
        try:
            f2, p2 = http.get(u, timeout=10)
        except Exception:
            continue
        if names.site_key(f2) in seen_final:
            continue
        seen_final.add(names.site_key(f2))
        pages.append((f2, p2))
        if len(pages) > 12:
            break
    for u, p in pages:
        rec["emails"] += [e for e in emails.extract_emails(p) if e not in rec["emails"]]
        for h in IG_RX.findall(p):
            c = social.canonical_instagram(h)
            if c and c.rstrip("/").split("/")[-1] not in PLATFORM_IG and c not in rec["instagram"]:
                rec["instagram"].append(c)
        if has_contact_form(p):
            rec["forms"].append(u)
        elif CONTACT_PAGE.search(urllib.parse.urlparse(u).path):
            rec["contact_pages"].append(u)
    return rec


PDF_LINK = re.compile(r'href=["\']([^"\']+?\.pdf(?:\?[^"\']*)?)["\']', re.I)
PDF_HOSTS = re.compile(r"wixstatic\.com|squarespace-cdn\.com|sqspcdn\.com|weebly\.com|godaddysites|img1\.wsimg\.com|"
                       r"amazonaws\.com|cloudfront\.net|wp-content", re.I)


def pdf_crawl(url, max_pdfs=4):
    """Menus, catering and event sheets published as PDFs on the venue's own site (or its site builder's file
    host): pdftotext, then the same email rules as crawl_site. Home page plus the usual contact / catering paths."""
    url = emails.normalize_url(url)
    rec = {"emails": [], "instagram": [], "forms": [], "contact_pages": []}
    try:
        final, page = http.get(url, timeout=12)
    except Exception:
        return rec
    root = "{0.scheme}://{0.netloc}".format(urllib.parse.urlparse(final))
    pages = [(final, page)]
    for path in ("/menu/", "/menus/", "/catering/", "/events/", "/private-events/", "/contact/"):
        try:
            f2, p2 = http.get(root + path, timeout=8)
            if f2.rstrip("/") != final.rstrip("/"):
                pages.append((f2, p2))
        except Exception:
            pass
    pdfs = []
    for base, p in pages:
        for href in PDF_LINK.findall(p):
            u = urllib.parse.urljoin(base, html.unescape(href))
            same = emails.site_root(u) == emails.site_root(final) or PDF_HOSTS.search(u)
            if same and u not in pdfs:
                pdfs.append(u)
    rec["final_url"] = final
    for u in pdfs[:max_pdfs]:
        try:
            req = urllib.request.Request(u, headers={"User-Agent": http.USER_AGENT})
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = resp.read(8_000_000)
            if not data.startswith(b"%PDF"):
                continue
            text = subprocess.run(["pdftotext", "-l", "6", "-", "-"], input=data, capture_output=True,
                                  timeout=30).stdout.decode("utf-8", "replace")
        except Exception:
            continue
        rec["emails"] += [e for e in emails.extract_emails(text) if e not in rec["emails"]]
    return rec


def apply_site(row, rec, website, mx, form_jobs):
    """Fill a row's blanks from a crawl record. True if it gained an email."""
    gained = False
    if not row["email"]:
        found = [e for e in emails.valid_emails(rec.get("emails", []), [website, rec.get("final_url", "")])
                 if not emails.NO_OUTREACH.search(e)]
        good = sorted([e for e in dict.fromkeys(found) if mx.check(e) == "valid"], key=outreach_rank)
        if good:
            row["email"], row["other_emails"], gained = good[0], "; ".join(good[1:4]), True
            row["source"] = (row["source"] + " + venue website").replace(" + venue website + venue website", " + venue website")
    if not row["instagram"] and rec.get("instagram"):
        row["instagram"] = rec["instagram"][0]
    if row["form_status"] != "working":
        cands = list(dict.fromkeys(rec.get("forms", []) + rec.get("contact_pages", [])))[:3]
        if cands:
            form_jobs.append((row, cands, website))
    row["verified_date"] = TODAY
    return gained


def enrich(state, mx, workers, all_towns, form_stats, commit):
    """Pass 1: verified website discovery for venues with no website and no email.
    Pass 2: deep crawl (sitemap + more paths) of venue sites where no email was found.
    Pass 3: a deep crawl of the rest where the first crawl hit a timeout / error."""
    from londonfood import discover
    discover.configure(tlds=[".com", ".net", ".org", ".biz", ".us"], country_code="1", min_phone_digits=10,
                       postcode_needs_name=True)
    done_path = os.path.join(CACHE, "enrich_done.json")
    passes = json.load(open(done_path)) if os.path.exists(done_path) else []

    def finish(name, form_jobs, gained):
        check_forms(form_jobs, workers)
        for row, _, _ in form_jobs:
            if row["form_status"]:
                form_stats[row["form_status"]] = form_stats.get(row["form_status"], 0) + 1
        passes.append(name)
        json.dump(passes, open(done_path, "w"))
        counts = write(state, all_towns, all_towns)
        status_md(state, all_towns, all_towns, counts, form_stats, final=False, note=f"Enrichment pass done: {name}.")
        log(f"ENRICH {name}: +{gained} emails. Totals {counts[0]} venues, {counts[1]} emails, {counts[2]} IG, {counts[3]} forms")
        if commit:
            git_commit(f"Columbus sweep enrichment: {name} ({counts[1]} emails total)")

    if "website discovery" not in passes:
        cache = discover.Cache(os.path.join(CACHE, "discover.jsonl"))
        dns = discover.DNS()
        todo = [r for r in state.rows if not r["website"] and not r["email"] and discover.usable(r["name"])]
        for r in todo:
            m = re.search(r"\b(4[3-5]\d{3})\b", r["address"] or "")
            r["postcode"] = m.group(1) if m else ""
        log(f"ENRICH website discovery: {len(todo)} venues with no website and no email")

        def work(r):
            v = {"name": r["name"], "phone": r["phone"], "postcode": r["postcode"], "area": r["city"]}
            rec = cache.get(v)
            if rec is None:
                site, why, tried = discover.discover(v, dns)
                cache.put(v, site, why, len(tried))
                rec = cache.get(v)
            if rec and rec["website"]:
                return r, rec["website"], crawl_site(rec["website"])
            return r, "", None

        form_jobs, gained, found = [], 0, 0
        with cf.ThreadPoolExecutor(workers) as ex:
            for n, (r, site, crec) in enumerate(ex.map(work, todo), 1):
                if site and crec and crec.get("status") == "ok" and not state.find_other(r, site):
                    r["website"] = site
                    r["source"] += " + website found by name (verified)"
                    found += 1
                    gained += apply_site(r, crec, site, mx, form_jobs)
                if n % 250 == 0:
                    log(f"  discovery {n}/{len(todo)}: {found} websites, +{gained} emails")
        finish("website discovery", form_jobs, gained)

    if "deep crawl" not in passes:
        todo = [r for r in state.rows if r["website"] and not r["email"]]
        log(f"ENRICH deep crawl: {len(todo)} venue sites with no email yet")
        form_jobs, gained = [], 0
        with cf.ThreadPoolExecutor(workers) as ex:
            for n, (r, rec) in enumerate(zip(todo, ex.map(lambda r: deep_crawl(r["website"]), todo)), 1):
                gained += apply_site(r, rec, r["website"], mx, form_jobs)
                if n % 250 == 0:
                    log(f"  deep crawl {n}/{len(todo)}: +{gained} emails")
        finish("deep crawl", form_jobs, gained)

    if "rendered crawl" not in passes:
        rendered_crawl(state, mx, finish)

    if "listings: yellowpages" not in passes:
        yellowpages_pass(state, mx, workers, all_towns, finish, passes, done_path)

    import columbus_sources
    name = f"local directories ({len(columbus_sources.SOURCES)} sources)"  # adding sources reruns this pass
    if name not in passes:
        local_directories(state, mx, workers, discover, finish, name, all_towns)

    if "website discovery 2" not in passes:
        website_discovery(state, mx, workers, finish, "website discovery 2")

    if "official lists" not in passes:
        official_lists(state, mx, workers, all_towns, finish)

    if "ohio breweries" not in passes:
        import columbus_official
        official_lists(state, mx, workers, all_towns, finish, columbus_official.ohio_breweries(), "ohio breweries")

    if "producers: osu directory" not in passes:
        osu_producers(state, mx, workers, all_towns, finish)

    # Second round for venues added by the listings and directory passes (sites already done are skipped).
    if "deep crawl 2" not in passes:
        todo = [r for r in state.rows if r["website"] and not r["email"]]
        log(f"ENRICH deep crawl 2: {len(todo)} venue sites with no email yet")
        form_jobs, gained = [], 0
        with cf.ThreadPoolExecutor(workers) as ex:
            for n, (r, rec) in enumerate(zip(todo, ex.map(lambda r: deep_crawl(r["website"]), todo)), 1):
                gained += apply_site(r, rec, r["website"], mx, form_jobs)
                if n % 250 == 0:
                    log(f"  deep crawl 2 {n}/{len(todo)}: +{gained} emails")
        finish("deep crawl 2", form_jobs, gained)
    if "rendered crawl 2" not in passes:
        rendered_crawl(state, mx, finish, name="rendered crawl 2")

    # Web Data Commons schema.org Restaurant / LocalBusiness markup with an Ohio address (tools/columbus_wdc.py).
    # The harvest streams about 190 part files and resumes across runs; the pass runs once it is complete.
    if "wdc schema.org" not in passes:
        import columbus_wdc
        recs, complete = columbus_wdc.harvest(FOOD_WORDS, max_minutes=80, log=log)
        if not complete:
            log(f"ENRICH wdc schema.org: harvest continues next run ({len(recs)} Ohio records so far)")
            return
        official_lists(state, mx, workers, all_towns, finish, recs, "wdc schema.org")
    if "deep crawl 3" not in passes:
        todo = [r for r in state.rows if r["website"] and not r["email"]]
        log(f"ENRICH deep crawl 3: {len(todo)} venue sites with no email yet")
        form_jobs, gained = [], 0
        with cf.ThreadPoolExecutor(workers) as ex:
            for r, rec in zip(todo, ex.map(lambda r: deep_crawl(r["website"]), todo)):
                gained += apply_site(r, rec, r["website"], mx, form_jobs)
        finish("deep crawl 3", form_jobs, gained)
    if "rendered crawl 3" not in passes:
        rendered_crawl(state, mx, finish, name="rendered crawl 3")

    # Common Crawl archive: archived contact / about / catering / events pages of venue sites with no email yet
    # (read from the open Parquet URL index and WARC files; tools/columbus_ccarchive.py). Newest two crawls first,
    # then older crawls (pages since removed from the live site, or crawled under a different path).
    import columbus_ccarchive as cca
    import uk_cc
    if "official lists 2" not in passes:
        import columbus_official2
        official_lists(state, mx, workers, all_towns, finish, columbus_official2.harvest(), "official lists 2")
    if "official lists 3" not in passes:
        import columbus_official3
        official_lists(state, mx, workers, all_towns, finish, columbus_official3.harvest(), "official lists 3")
    if "vendor towns fix" not in passes:
        # official lists 5 read the marketplace's Ohio state code "0" as unknown and filed those vendors under the
        # market's town: put each in its own town, or drop it when that town is Columbus or outside the ring.
        import json as _json
        import columbus_official5
        own = {}
        for x in _json.load(open(columbus_official5.CACHE)):
            m = re.match(r"^(.+?), (\w+)$", x["address"] or "")
            if m and not x["city"]:
                own[x["name"].strip().lower()] = (m.group(1).strip(), m.group(2))
        moved, dropped = 0, 0
        for r in list(state.rows):
            o = own.get(r["name"].strip().lower())
            if not o or "Market" not in r["source"] and "Farmers" not in r["source"]:
                continue
            town, st = o
            t = next((x for x in all_towns if x.lower() == town.lower()), None)
            if st in ("0", "OH") and t:
                if r["city"] != t:
                    r["city"] = t
                    moved += 1
            else:
                state.rows.remove(r)
                dropped += 1
        log(f"ENRICH vendor towns fix: {moved} vendors moved to their own town, {dropped} dropped (Columbus or outside ring)")
        finish("vendor towns fix", [], 0)
    if "pdf menus" not in passes:
        # Menus and catering / event sheets published as PDFs: the HTML crawls never read them.
        per_site = {}
        for r in state.rows:
            if r["website"]:
                k = emails.site_root(r["website"])
                per_site[k] = per_site.get(k, 0) + 1
        todo = [r for r in state.rows if r["website"] and not r["email"] and not emails.not_venue_site(r["website"])
                and per_site[emails.site_root(r["website"])] <= 2]  # chains' location pages carry no menus PDFs
        log(f"ENRICH pdf menus: {len(todo)} venue sites with no email yet")
        form_jobs, gained = [], 0
        with cf.ThreadPoolExecutor(workers) as ex:
            for n, (r, rec) in enumerate(zip(todo, ex.map(lambda r: pdf_crawl(r["website"]), todo)), 1):
                gained += apply_site(r, rec, r["website"], mx, form_jobs)
                if n % 250 == 0:
                    log(f"  pdf menus {n}/{len(todo)}: +{gained} emails")
        finish("pdf menus", form_jobs, gained)
    if "overture extra" not in passes:
        # Overture places the town sweep left out: lower-confidence food places, food shops and caterers.
        import columbus_overture2
        official_lists(state, mx, workers, all_towns, finish,
                       columbus_overture2.harvest(sys.modules[__name__], boundaries()), "overture extra", keep_plain=False)
    if "website discovery 4" not in passes:
        # venues added by the official-list and Overture passes since discovery 3 (the cache skips the rest)
        website_discovery(state, mx, workers, finish, "website discovery 4")
    if "wdc domain match" not in passes:
        wdc_domain_match(state, mx, workers, finish, "wdc domain match")
    if "official lists 7" not in passes:
        import columbus_official7
        official_lists(state, mx, workers, all_towns, finish, columbus_official7.harvest(), "official lists 7")
    if "official lists 6" not in passes:
        import columbus_official5
        official_lists(state, mx, workers, all_towns, finish, columbus_official5.harvest_old(), "official lists 6")
    if "official lists 5" not in passes:
        import columbus_official5
        official_lists(state, mx, workers, all_towns, finish, columbus_official5.harvest(), "official lists 5")
    if "official lists 4" not in passes:
        import columbus_official4
        official_lists(state, mx, workers, all_towns, finish, columbus_official4.harvest(), "official lists 4")
    if "website discovery 3" not in passes:
        # Listing-site placeholders (xyz.localsearch.com and the like) are directory pages, not venue websites:
        # clear them so those venues get a real website search, together with venues added since discovery 2.
        cleared = 0
        for r in state.rows:
            if r["website"] and not r["email"] and PLACEHOLDER_SITE.search(
                    urllib.parse.urlparse(r["website"]).netloc.lower()):
                r["website"], r["contact_form_url"], r["form_status"] = "", "", ""
                cleared += 1
        log(f"ENRICH website discovery 3: cleared {cleared} listing-site placeholders")
        website_discovery(state, mx, workers, finish, "website discovery 3")
    for name, crawls in (("cc archive", cca.CRAWLS[:2]), ("cc archive 2", uk_cc.CRAWLS[2:6]),
                         ("cc archive 3", uk_cc.CRAWLS[6:10]), ("cc archive 4", uk_cc.CRAWLS[10:16]),
                         ("cc archive 5", uk_cc.CRAWLS[16:24]), ("cc archive 6", uk_cc.CRAWLS[24:33]),
                         ("cc archive 7", uk_cc.CRAWLS[33:38])):
        if name not in passes:
            cc_archive(state, mx, finish, name, crawls)


PLACEHOLDER_SITE = re.compile(r"(^|\.)(localsearch\.com|hub\.biz|dinehere\.us|placeweb\.site)$")


def website_discovery(state, mx, workers, finish, name):
    """Venues with no site and no email: name + "oh"/"ohio" and name + town domains. The site must show the
    venue's phone or ZIP (discover.discover) and name the venue (site_belongs)."""
    from londonfood import discover
    discover.configure(city_aliases=["oh", "ohio"])
    cache = discover.Cache(os.path.join(CACHE, "discover2.jsonl"))
    dns = discover.DNS()
    todo = [r for r in state.rows if not r["website"] and not r["email"] and discover.usable(r["name"])]
    log(f"ENRICH {name}: {len(todo)} venues with no website and no email")

    def work2(r):
        m = re.search(r"\b(4[3-5]\d{3})\b", r["address"] or "")
        v = {"name": r["name"], "phone": r["phone"], "postcode": m.group(1) if m else "",
             "area": "" if r["city"].startswith("Rest of") else r["city"]}
        rec = cache.get(v)
        if rec is None:
            site, why, tried = discover.discover(v, dns)
            cache.put(v, site, why, len(tried))
            rec = cache.get(v)
        if rec and rec["website"]:
            return r, rec["website"], crawl_site(rec["website"])
        return r, "", None

    form_jobs, gained, found = [], 0, 0
    with cf.ThreadPoolExecutor(workers) as ex:
        for n, (r, site, crec) in enumerate(ex.map(work2, todo), 1):
            if site and crec and crec.get("status") == "ok" and not state.find_other(r, site) \
                    and site_belongs(r["name"], site):
                r["website"] = site
                r["source"] += " + website found by name (verified)"
                found += 1
                gained += apply_site(r, crec, site, mx, form_jobs)
            if n % 250 == 0:
                log(f"  {name} {n}/{len(todo)}: {found} websites, +{gained} emails")
    log(f"  {name}: {found} websites found")
    finish(name, form_jobs, gained)


def wdc_domain_match(state, mx, workers, finish, name):
    """Venues with no site and no email: real domains from the Web Data Commons lists whose label contains the
    venue's whole name (columbus_wdcmatch). Kept only when the site shows the venue's phone or ZIP and names the
    venue (discover.verify + site_belongs), as in website discovery."""
    from londonfood import discover
    import columbus_wdcmatch
    todo = [r for r in state.rows if not r["website"] and not r["email"] and discover.usable(r["name"])]
    slug_of = {id(r): discover.slug(discover.DROP_WORDS.sub(" ", r["name"].split("(")[0].split(" - ")[0]))
               for r in todo}
    todo = [r for r in todo if len(slug_of[id(r)]) >= 7]
    cands = columbus_wdcmatch.candidates(sorted({slug_of[id(r)] for r in todo}),
                                         os.path.join(CACHE, "wdc_domain_match.json"), log)
    todo = [r for r in todo if cands.get(slug_of[id(r)])]
    log(f"ENRICH {name}: {len(todo)} venues with no website and a candidate domain in the WDC lists")
    dns = discover.DNS()

    def work(r):
        m = re.search(r"\b(4[3-5]\d{3})\b", r["address"] or "")
        v = {"name": r["name"], "phone": r["phone"], "postcode": m.group(1) if m else ""}
        for d in cands[slug_of[id(r)]]:
            if not dns.exists(d):
                continue
            got = discover.verify(d, v)
            if got and site_belongs(r["name"], got[0]):
                return r, got[0], crawl_site(got[0])
        return r, "", None

    form_jobs, gained, found = [], 0, 0
    with cf.ThreadPoolExecutor(workers) as ex:
        for r, site, crec in ex.map(work, todo):
            if site and crec and crec.get("status") == "ok" and not state.find_other(r, site):
                r["website"] = site
                r["source"] += " + website from WDC domain list (verified)"
                found += 1
                gained += apply_site(r, crec, site, mx, form_jobs)
    log(f"  {name}: {found} websites found")
    finish(name, form_jobs, gained)


def cc_archive(state, mx, finish, name, crawls):
    """Pass: archived pages (Common Crawl) of venue sites that still have no email."""
    import columbus_ccarchive as cca
    todo = [r for r in state.rows if r["website"] and not r["email"]]
    dom_count = {}
    for r in state.rows:
        if r["website"]:
            d = names.site_key(r["website"]).split("/")[0]
            dom_count[d] = dom_count.get(d, 0) + 1
    def dom_of(r):
        return urllib.parse.urlparse(r["website"]).netloc.lower().removeprefix("www.")
    def reg(d):
        return ".".join(d.split(".")[-2:])
    todo = [r for r in todo if dom_count.get(names.site_key(r["website"]).split("/")[0], 0) <= 2
            and not emails.is_aggregator(r["website"]) and len(dom_of(r).split(".")) == 2]  # no hosted subdomains
    doms = sorted({reg(dom_of(r)) for r in todo})
    log(f"ENRICH {name}: {len(todo)} venue sites with no email ({len(doms)} domains), crawls {', '.join(crawls)}")
    pages = cca.columnar(doms, crawls=crawls, log=log)
    gained = 0
    with cf.ThreadPoolExecutor(8) as ex:
        recs = dict(zip(pages, ex.map(lambda d: cca.read_pages(pages[d]), pages)))
    for r in todo:
        rec = recs.get(reg(dom_of(r)))
        if not rec or r["email"]:
            continue
        found = [e for e in emails.valid_emails(rec["emails"], [r["website"]]) if not emails.NO_OUTREACH.search(e)]
        good = sorted([e for e in dict.fromkeys(found) if mx.check(e) == "valid"], key=outreach_rank)
        if good:
            r["email"], r["other_emails"] = good[0], "; ".join(good[1:4])
            r["source"] += " + venue website (Common Crawl archive)"
            gained += 1
        if not r["instagram"] and rec["instagram"]:
            r["instagram"] = rec["instagram"][0]
    finish(name, [], gained)


def rendered_crawl(state, mx, finish, chunk=25, parallel=4, name="rendered crawl"):
    """Pass: render venue websites that still have no email in Chromium (emails that builders like Wix or
    Squarespace only put on the page with JavaScript). Same email rules as the plain crawl: on the venue's own
    domain or a free-mail box listed by the site, not a no-outreach address, MX-valid."""
    todo = [r for r in state.rows if r["website"] and not r["email"]]
    log(f"ENRICH {name}: {len(todo)} venue sites with no email yet")
    env = dict(os.environ, NODE_PATH=subprocess.run(["npm", "root", "-g"], capture_output=True, text=True).stdout.strip())
    out_dir = os.path.join(CACHE, "rendered")
    os.makedirs(out_dir, exist_ok=True)

    # Results are kept per website across runs: a site rendered once is not rendered again.
    done = {}
    for fn in os.listdir(out_dir):
        if fn.endswith(".json") and not fn.endswith(".in.json"):
            try:
                done.update(json.load(open(os.path.join(out_dir, fn))))
            except ValueError:
                pass

    def run(i):
        part = todo[i:i + chunk]
        if all(r["website"] in done for r in part):
            return part, done
        res_path = os.path.join(out_dir, f"s{abs(hash(tuple(r['website'] for r in part)))}.json")
        inp = res_path[:-5] + ".in.json"
        json.dump([r["website"] for r in part], open(inp, "w"))
        try:
            p = subprocess.run(["node", os.path.join(ROOT, "tools", "render_emails.js"), inp], capture_output=True,
                               text=True, timeout=60 + 45 * len(part), env=env)
            res = json.loads(p.stdout)
        except (subprocess.TimeoutExpired, ValueError):
            res = {}
        json.dump(res, open(res_path, "w"))
        return part, res

    gained, ig, blocked, form_jobs = 0, 0, 0, []
    with cf.ThreadPoolExecutor(parallel) as ex:
        for n, (part, res) in enumerate(ex.map(run, range(0, len(todo), chunk)), 1):
            for r in part:
                got = res.get(r["website"]) or {}
                blocked += bool(got.get("blocked"))
                igs = [u for u in got.get("instagram", [])
                       if re.sub(r"[._]", "", u.rstrip("/").rsplit("/", 1)[-1]) not in PLATFORM_IG]
                had_ig = bool(r["instagram"])
                if apply_site(r, {"emails": got.get("emails", []), "instagram": igs, "final_url": r["website"]},
                              r["website"], mx, form_jobs):
                    gained += 1
                    r["source"] = r["source"].replace("+ venue website", "+ venue website (rendered)", 1) \
                        if "(rendered)" not in r["source"] else r["source"]
                ig += (not had_ig) and bool(r["instagram"])
            if n % 8 == 0:
                log(f"  rendered {min(n * chunk, len(todo))}/{len(todo)}: +{gained} emails, +{ig} Instagram")
    log(f"  {name}: {blocked} sites showed a bot check and were left alone")
    finish(name, [], gained)


FOOD_WORDS = re.compile(r"restaurant|food|caterer|catering|bakery|bakeries|coffee|espresso|cafe|bar\b|bars\b|pub|"
                        r"tavern|grill|pizza|ice cream|frozen|dessert|donut|doughnut|deli|bbq|barbecue|brew|"
                        r"winery|distill|taco|burrito|sushi|diner|kitchen|bistro|eatery|cupcake|cake|smoothie|"
                        r"juice|tea\b|creamery|sandwich|wings|burger|steak|noodle|pho\b|ramen|chicken", re.I)


def yellowpages_pass(state, mx, workers, all_towns, finish, passes, done_path):
    """Listings pass: YellowPages search pages per town (single connection, slow, cached per town). A listing
    matched to a venue (phone, website, or same name in the same town) fills its missing website; a new food
    venue is added when its website loads, then the usual crawl, MX check and form check run."""
    import columbus_listings
    towns = [t for t in all_towns if not t.startswith("Rest of")]
    deadline = time.time() + 45 * 60
    listings, left = columbus_listings.harvest(towns, deadline)
    zip_city = {}
    for r in state.rows:
        m = re.search(r"\b(4[3-5]\d{3})\b", r["address"] or "")
        if m:
            zip_city.setdefault(m.group(1), {}).setdefault(r["city"], 0)
            zip_city[m.group(1)][r["city"]] += 1
    town_by_lower = {t.lower(): t for t in all_towns}
    by_phone, by_site, by_city = {}, {}, {}
    for r in state.rows:
        p = names.phone_key(r["phone"], "1")
        if p:
            by_phone.setdefault(p, r)
        if r["website"]:
            by_site.setdefault(names.site_key(r["website"]), r)
        by_city.setdefault(r["city"], []).append(r)
    jobs, seen, skipped = [], set(), 0
    for l in listings:
        loc = l["locality"].split(",")[0].strip().lower()
        z = re.search(r"\b(4[3-5]\d{3})\b", l["locality"])
        city = town_by_lower.get(loc) or (max(zip_city[z.group(1)].items(), key=lambda kv: kv[1])[0]
                                          if z and z.group(1) in zip_city and loc != "columbus" else "")
        if not city or city == "_columbus":
            continue
        if not FOOD_WORDS.search(" ".join(l["categories"]) + " " + l["name"]) or NOT_FOOD_NAME.search(l["name"]):
            skipped += 1
            continue
        w = l["website"]
        if w and (emails.not_venue_site(w) or emails.is_aggregator(w) or "yellowpages.com" in w
                  or any(x in w.lower() for x in NOT_VENUE_EXTRA)):
            w = ""
        key = (names.fold(l["name"]), city)
        if key in seen:
            continue
        seen.add(key)
        p = names.phone_key(l["phone"], "1")
        match = (by_phone.get(p) if p else None) or (by_site.get(names.site_key(w)) if w else None) or next(
            (r for r in by_city.get(city, []) if names.names_match(l["name"], r["name"])), None)
        if match:
            if not match["website"] and not match["email"] and w and site_belongs(match["name"], w):
                jobs.append((match, w, False))
        elif w and site_belongs(l["name"], w):
            row = {"name": l["name"], "email": "", "instagram": "", "website": w, "contact_form_url": "",
                   "phone": fmt_phone(l["phone"]), "address": f"{l['street']}, {l['locality']}".strip(", "),
                   "city": city, "category": "; ".join(l["categories"][:2]) or "Restaurant",
                   "source": "YellowPages listing", "verified_date": TODAY, "other_emails": "", "form_status": "",
                   "lat": None, "lon": None}
            jobs.append((row, w, True))
    log(f"ENRICH listings: {len(listings)} YellowPages listings, {skipped} non-food skipped, "
        f"{sum(not j[2] for j in jobs)} websites for existing venues, {sum(j[2] for j in jobs)} new venues to check")
    form_jobs, gained, added = [], direct, 0
    with cf.ThreadPoolExecutor(workers) as ex:
        for (row, w, new), rec in zip(jobs, ex.map(lambda j: crawl_site(j[1]), jobs)):
            if not rec or rec.get("status") != "ok" or state.find_other(row, w):
                continue
            row["website"] = w
            if new:
                if state.find(row):
                    continue
                state.add(row)
                added += 1
            else:
                row["source"] += " + website from YellowPages listing"
            gained += apply_site(row, rec, w, mx, form_jobs)
    log(f"  listings: +{added} new venues, +{gained} emails; towns left to harvest: {len(left)}")
    # A partial run records a different name, so the next run continues the harvest from the cached towns.
    finish("listings: yellowpages" if not left else f"listings: yellowpages (partial, {len(left)} towns left)",
           form_jobs, gained)


OFFICIAL_COUNTY = {"Columbus Public Health inspections": "Franklin", "Explore Licking County directory": "Licking",
                   "Visit Knox County": "Knox"}
OFFICIAL_SKIP = re.compile(r"restaurantji|menupix|toasttab|toast\.app|clover\.com|cloveronline|ohiowines|"
                           r"business\.site|doubletree|knox\.net|matterport", re.I)


def listing_email_ok(e, name, website, mx):
    """An email a public listing shows for this venue: on the venue's own domain, free-mail, or a domain that
    carries the venue's name; never a no-reply or privacy inbox; MX checked."""
    if emails.NO_OUTREACH.search(e) or not emails.clean(e):
        return False
    dom = e.split("@")[1]
    words = [w for w in re.findall(r"[a-z]{4,}", name.lower()) if w not in ("farm", "farms", "company", "market")]
    own = (website and emails.valid_emails([e], [website])) or dom in emails.FREEMAIL or any(w in dom for w in words)
    return bool(own) and mx.check(e) == "valid"


def official_lists(state, mx, workers, all_towns, finish, recs=None, pass_name="official lists", keep_plain=True):
    """Health-licence and visitor-bureau lists (tools/columbus_official.py). A listed venue that is already in
    the file gets the listing's website when it has none (site must name it); a new venue is added with its
    website when the site loads and names it, or without contacts (for the social lane) when the listing is a
    current food licence or a visitor-bureau food listing."""
    import columbus_official
    recs = columbus_official.harvest(FOOD_WORDS) if recs is None else recs
    town_by_lower = {t.lower(): t for t in all_towns}
    by_phone, by_site, by_city = {}, {}, {}
    for r in state.rows:
        p = names.phone_key(r["phone"], "1")
        if p:
            by_phone.setdefault(p, r)
        if r["website"]:
            by_site.setdefault(names.site_key(r["website"]), r)
        by_city.setdefault(r["city"], []).append(r)
    jobs, plain, seen, direct, listed = [], [], set(), 0, {}
    for x in recs:
        w = (re.findall(r"https?://\S+", x["website"] or "") or [""])[-1].strip()
        if w and (OFFICIAL_SKIP.search(w) or emails.is_aggregator(w) or emails.not_venue_site(w)):
            w = ""
        name = re.sub(r"\s+", " ", x["name"]).strip()
        if not name or NOT_FOOD_NAME.search(name):
            continue
        city = x["city"].replace("-", " ").strip()
        knox_town = next((t for t in all_towns if t.lower() in name.lower()), "") if not city else ""
        city = town_by_lower.get(city.lower()) or next(
            (town_by_lower[" ".join(city.lower().split()[-k:])] for k in (2, 1)
             if " ".join(city.lower().split()[-k:]) in town_by_lower), "") or knox_town or (
            f"Rest of {OFFICIAL_COUNTY[x['source']]} County" if x["source"] in OFFICIAL_COUNTY else "")
        if not city and not x["city"].strip() and x.get("fallback_city") in all_towns:
            city = x["fallback_city"]  # market vendor with no town of its own: the market's town
        if city not in all_towns:
            continue
        if x["source"].startswith("Columbus Public Health"):  # licence names: UPPER CASE with store numbers
            name = re.sub(r"\s*(#\s*\d+|store\s*\d+|\(\d+\)).*$", "", name, flags=re.I).strip(" -")
            name = re.sub(r"[A-Za-z]+('[A-Za-z]+)?", lambda m: m.group(0).capitalize(), name.lower())
        name = re.sub(r"\s+[-–]\s+(Pataskala|Johnstown|Granville|Newark|Heath|Buckeye Lake|Mount Vernon|Howard|"
                      r"Fredericktown|Centerburg|Danville|Apple Valley)$", "", name)
        key = (names.fold(name), city)
        if key in seen:
            continue
        seen.add(key)
        p = names.phone_key(x["phone"], "1")
        match = (by_phone.get(p) if p else None) or (by_site.get(names.site_key(w)) if w else None) or next(
            (r for r in by_city.get(city, []) if names.names_match(name, r["name"])), None)
        if match:
            e = (x.get("email") or "").strip().lower()
            msite = match["website"] or w
            if not match["email"] and e and msite and emails.valid_emails([e], [msite]) \
                    and not emails.NO_OUTREACH.search(e) and mx.check(e) == "valid":
                if not match["website"] and site_belongs(match["name"], w):
                    match["website"] = w
                if match["website"]:
                    match["email"] = e
                    match["source"] += f" + email from {x['source']}"
                    direct += 1
                    continue
            if not match["website"] and not match["email"] and w and site_belongs(match["name"], w):
                jobs.append((match, w, False))
            continue
        if x.get("mixed") and not FOOD_WORDS.search(name):  # all-business directory: food names only
            continue
        row = {"name": name, "email": "", "instagram": "", "website": "", "contact_form_url": "",
               "phone": fmt_phone(x["phone"]), "address": x["address"], "city": city,
               "category": x["category"], "source": x["source"], "verified_date": TODAY, "other_emails": "",
               "form_status": "", "lat": None, "lon": None}
        if x.get("email"):
            listed[id(row)] = (x["email"].strip().lower(), x["source"])
        if w and site_belongs(name, w):
            jobs.append((row, w, True))
        else:
            plain.append(row)
    log(f"ENRICH {pass_name}: {len(recs)} listings, {sum(not j[2] for j in jobs)} websites for existing venues, "
        f"{sum(j[2] for j in jobs)} new venues with a site, {len(plain)} new venues without one")
    form_jobs, gained, added = [], direct, 0
    with cf.ThreadPoolExecutor(workers) as ex:
        for (row, w, new), rec in zip(jobs, ex.map(lambda j: crawl_site(j[1]), jobs)):
            if not rec or rec.get("status") != "ok" or state.find_other(row, w):
                if new:
                    plain.append(row)
                continue
            row["website"] = w
            if new:
                if state.find(row):
                    continue
                state.add(row)
                added += 1
            else:
                row["source"] += f" + website from official list"
            gained += apply_site(row, rec, w, mx, form_jobs)
    if not keep_plain:  # map rows alone are not enough: only a listed email that checks out adds the venue
        for row in plain:
            e, src = listed.get(id(row), ("", ""))
            if e and e.split("@")[-1] not in emails.FREEMAIL and not state.find(row) \
                    and listing_email_ok(e, row["name"], row["website"], mx):
                row["email"] = e
                row["source"] += f" + email published on {src}"
                state.add(row)
                added += 1
                gained += 1
        plain = []
    for row in plain:
        if not state.find(row):
            state.add(row)
            added += 1
    for row in [j[0] for j in jobs if j[2]] + plain:  # new venues: the email the listing itself publishes
        e, src = listed.get(id(row), ("", ""))
        if row["email"] or not e or not listing_email_ok(e, row["name"], row["website"], mx):
            continue
        if any(r is row for r in state.rows):
            row["email"] = e
            row["source"] += f" + email published on {src}"
            gained += 1
    log(f"  {pass_name}: +{added} new venues, +{gained} emails")
    finish(pass_name, form_jobs, gained)


def osu_producers(state, mx, workers, all_towns, finish):
    """Farmers-market producers from the Ohio State Local Food Producers directory (ring counties only). The
    directory is a few years old, so an entry is added only when its own website still loads and names it, or,
    with no website, when its published email names it and passes the MX check."""
    import columbus_producers
    counties = [t[len("Rest of "):-len(" County")] for t in all_towns if t.startswith("Rest of ")]
    entries = [e for e in columbus_producers.harvest(counties) if e["name"]]
    town_by_lower = {t.lower(): t for t in all_towns}
    log(f"ENRICH producers: {len(entries)} OSU directory entries in {len(counties)} counties")
    sites = {e["website"] for e in entries if e["website"]}
    with cf.ThreadPoolExecutor(workers) as ex:
        recs = dict(zip(sites, ex.map(crawl_site, sites)))
    form_jobs, gained, added = [], 0, 0
    for e in entries:
        city = town_by_lower.get(e["city"].lower().replace("mt.", "mount")) or f"Rest of {e['county']} County"
        if city == "Rest of Franklin County" and e["city"].lower() == "columbus":
            continue  # Columbus proper is not this lane
        rec = recs.get(e["website"]) or {}
        site_ok = rec.get("status") == "ok" and site_belongs(e["name"], e["website"])
        ems = [m for m in e["emails"] if mx.check(m) == "valid" and not emails.NO_OUTREACH.search(m)
               and (site_ok or email_belongs(e["name"], m))]
        if not site_ok and not ems:
            continue
        row = {"name": e["name"], "email": ems[0] if ems else "", "instagram": "",
               "website": e["website"] if site_ok else "", "contact_form_url": "", "phone": fmt_phone(e["phone"]),
               "address": e["address"], "city": city, "category": "Farm market / local food producer",
               "source": "OSU Local Food Producers directory", "verified_date": TODAY,
               "other_emails": "; ".join(ems[1:4]), "form_status": "", "lat": None, "lon": None}
        if state.find(row):
            continue
        state.add(row)
        added += 1
        gained += bool(ems)
        if site_ok:
            gained += apply_site(row, rec, row["website"], mx, form_jobs)
    log(f"  producers: +{added} venues, +{gained} emails")
    finish("producers: osu directory", form_jobs, gained)


def other_town_in(handle, city, all_towns):
    """True when a handle names a different town (a sister location), e.g. 3brothersdinerpowell for Grove City."""
    own = re.sub(r"[^a-z]", "", city.lower())
    return any(t != own and len(t) >= 5 and t in handle for t in
               {re.sub(r"[^a-z]", "", x.lower()) for x in list(all_towns) + ["Columbus"] if not x.startswith("Rest of")})


def local_directories(state, mx, workers, discover, finish, pass_name, all_towns):
    """Pass 3: chamber of commerce, visitor bureau and food blog pages. A listing whose phone is a venue's phone
    gives that venue its website (when the site names the venue); an outbound link whose domain spells a venue's
    name gives it a website once the site itself shows the venue's phone or ZIP. Then crawl, MX-check, forms."""
    import columbus_sources
    columbus_sources.main()
    recs = []
    for n in columbus_sources.SOURCES:
        p = os.path.join(columbus_sources.CACHE, f"{n}.jsonl")
        if os.path.exists(p):
            recs += [json.loads(l) for l in open(p)]
    by_phone = {}
    for rec in recs:
        if 0 < len(rec["phones"]) <= 3:  # a single-business page
            for ph in rec["phones"]:
                by_phone.setdefault(ph, []).append(rec)
    hosts = {}
    for rec in recs:
        for l in rec["ext"]:
            h = urllib.parse.urlparse(l).netloc.lower().removeprefix("www.")
            if h and not emails.is_aggregator(l):
                hosts.setdefault(h, l)
    log(f"ENRICH local directories: {len(recs)} directory pages, {len(by_phone)} listing phones, {len(hosts)} sites")
    # Blogger graph: Instagram accounts that bloggers and guides link in their posts. A handle goes to a venue
    # only when it spells the venue's name, the same page names the venue's town, and exactly one venue fits.
    taken = {r["instagram"].rstrip("/").rsplit("/", 1)[-1].lower() for r in state.rows if r["instagram"]}
    ig_pages = {}
    for rec in recs:
        for h in rec.get("ig", []):
            ig_pages.setdefault(h, set()).update(rec.get("towns", []))
    slugs = {}
    for r in state.rows:
        if not r["instagram"] and discover.usable(r["name"]):
            b = discover.slug(discover.DROP_WORDS.sub(" ", r["name"].split("(")[0].split(" - ")[0]))
            if len(b) >= 6:
                slugs.setdefault(b, []).append(r)
    ig_added = 0
    for h, towns in ig_pages.items():
        hk = re.sub(r"[._]", "", h)
        if h in taken or hk in PLATFORM_IG:
            continue
        fits = [r for b, rs in slugs.items() if b in hk for r in rs if r["city"] in towns and not r["instagram"]
                and not other_town_in(hk, r["city"], all_towns)]
        if len(fits) == 1:
            fits[0]["instagram"] = f"https://www.instagram.com/{h}/"
            fits[0]["source"] += " + Instagram linked by local food blog/guide"
            taken.add(h)
            ig_added += 1
    log(f"  blogger graph: {len(ig_pages)} Instagram handles linked, {ig_added} matched to venues")
    cands = []  # (row, website, evidence)
    for r in state.rows:
        if r["email"]:
            continue
        ph = re.sub(r"\D", "", r["phone"] or "")[-10:]
        found = ""
        for rec in by_phone.get(ph, []) if len(ph) == 10 else []:
            for l in rec["ext"]:
                if site_belongs(r["name"], l) and not emails.is_aggregator(l):
                    found = l
                    break
            for m in rec["mails"]:
                if email_belongs(r["name"], m) and mx.check(m) == "valid" and not emails.NO_OUTREACH.search(m):
                    r["email"] = m
                    r["source"] += " + local directory listing"
            if found:
                break
        if r["email"]:
            continue
        if found and not r["website"]:
            cands.append((r, found, "listing phone"))
        elif not r["website"] and discover.usable(r["name"]):
            base = discover.slug(discover.DROP_WORDS.sub(" ", r["name"].split("(")[0].split(" - ")[0]))
            if len(base) >= 6:
                for h, l in hosts.items():
                    if base in h.replace("-", "").split(".")[0]:
                        cands.append((r, l, "verify"))
                        break
    log(f"  {len(cands)} candidate websites ({sum(c[2] == 'listing phone' for c in cands)} by listing phone)")

    def work(c):
        r, url, why = c
        if why == "verify":
            m = re.search(r"\b(4[3-5]\d{3})\b", r["address"] or "")
            v = {"name": r["name"], "phone": r["phone"], "postcode": m.group(1) if m else ""}
            host = urllib.parse.urlparse(url).netloc.lower().removeprefix("www.")
            ok = discover.verify(host, v)
            if not ok:
                return r, "", None
            url = ok[0]
        root = emails.site_root(url) if hasattr(emails, "site_root") else url
        return r, root, crawl_site(root)

    form_jobs, gained, sites = [], 0, 0
    with cf.ThreadPoolExecutor(workers) as ex:
        for r, site, crec in ex.map(work, cands):
            if site and crec and crec.get("status") == "ok" and not state.find_other(r, site):
                r["website"] = site
                r["source"] += " + website from local directory (verified)"
                sites += 1
                gained += apply_site(r, crec, site, mx, form_jobs)
    log(f"  local directories: {sites} websites added")
    gained += sum(1 for r in state.rows if "local directory listing" in r["source"] and r["email"])
    finish(pass_name, form_jobs, gained)

# ---------------------------------------------------------------- output
NAME_STOP = {"the", "and", "restaurant", "bar", "grill", "cafe", "pizza", "llc", "inc", "company", "kitchen", "ohio",
             "house", "pub", "of", "co", "shop", "market", "store", "food", "foods", "eatery", "tavern"}
# Chains whose website domain does not contain the name the map data uses.
CHAIN_DOMAINS = {"dairyqueen": ["dq", "dairy queen"], "checkers": ["rally"], "bk": ["burger king"],
                 "pizzahut": ["pizza hut"], "dunkindonuts": ["dunkin"], "tacobell": ["taco bell"],
                 "kfc": ["kentucky", "kfc"], "mcdonalds": ["mcdonald"], "wendys": ["wendy"], "sonicdrivein": ["sonic"],
                 "littlecaesars": ["little caesar"], "marcos": ["marco"], "dominos": ["domino"],
                 "papajohns": ["papa john"], "starbucks": ["starbucks"],
                 "tumbleweedrestaurants": ["tumbleweed", "tunbleweed"]}
HOST_NOISE = {"www", "m", "order", "orders", "online", "locations", "menu", "local", "forms", "restaurants"}
NOT_FOOD_NAME = re.compile(r"chiropractic|\bsalon\b|marshal|aviation|dental|auto mods|\bmarine\b|manufacturing|"
                           r"service systems|beverage systems|high school|school closet|box office|kratom|herbal science|"
                           r"paint bar|throw nation|axe throw|raw ?pet ?food|blue ridge beef|\bcbd\b|vape|smoke shop",
                           re.I)


# National organisation or other-business sites the map data attaches to local venues.
NOT_VENUE_SITES = ("mooseintl.org", "elks.org", "legion.org", "vfw.org", "foe.com", "unclejohns.com", "hardrock.com/cafes/london")


def _name_tokens(name):
    return re.findall(r"[a-z0-9]+", names.fold(name).lower().replace("'", ""))


def label_matches(name, label):
    """True when a host label, email local part or handle plausibly names this venue."""
    label = re.sub(r"[^a-z0-9]", "", label.lower())
    t = _name_tokens(name)
    big = [x for x in t if len(x) >= 3 and x not in NAME_STOP]
    joined = "".join(t)
    if not label:
        return False
    if any(x in label for x in big):
        return True
    ini = "".join(x[0] for x in t)
    if len(ini) >= 2 and label.startswith(ini):
        return True
    if len(label) >= 4 and (label in joined or any(label[:5] in x for x in big if len(x) >= 5)):
        return True
    return not big and bool(joined) and joined[:6] in label


def site_belongs(name, url):
    host = urllib.parse.urlparse(url if "//" in url else "//" + url).netloc.lower().split(":")[0].split(".")
    labels = [x for x in host[:-1] if x not in HOST_NOISE]
    if any(label_matches(name, x) for x in labels):
        return True
    path = urllib.parse.urlparse(url if "//" in url else "//" + url).path.strip("/").split("/")
    builder = ".".join(host[-3:]) in ("sites.google.com",) or host[-2:] in (["github", "io"], ["wixsite", "com"])
    if builder and path and (label_matches(name, path[-1] if host[0] == "sites" else path[0])):
        return True
    n = name.lower()
    return any(x in CHAIN_DOMAINS and any(k in n for k in CHAIN_DOMAINS[x]) for x in labels)


def email_belongs(name, email):
    local, _, dom = email.lower().partition("@")
    return label_matches(name, local) or any(label_matches(name, x) for x in dom.split(".")[:-1])


def clean_rows(state):
    """Drop non-food venues, and clear contact data taken from a website that belongs to another business or a
    directory (map data sometimes links the wrong site). Emails and Instagram that name the venue itself stay."""
    state.rows = [r for r in state.rows if not NOT_FOOD_NAME.search(r["name"])]
    for r in state.rows:  # national organisation / wrong-business sites: not the venue's own contacts
        if r["website"] and any(d in r["website"].lower() for d in NOT_VENUE_SITES):
            dom = names.site_key(r["website"]).split("/")[0]
            r["website"], r["contact_form_url"], r["form_status"] = "", "", ""
            if r["email"] and r["email"].lower().endswith("@" + dom):
                r["email"], r["other_emails"] = "", ""
            if r["instagram"] and "officialhardrock" in r["instagram"]:
                r["instagram"] = ""
    for r in state.rows:
        if not r["website"] or site_belongs(r["name"], r["website"]):
            continue
        ems = [e for e in [r["email"]] + [x.strip() for x in (r.get("other_emails") or "").split(";")] if e]
        ems = [e for e in ems if email_belongs(r["name"], e)]
        r["email"], r["other_emails"] = (ems[0] if ems else ""), "; ".join(ems[1:4])
        if r["instagram"] and not label_matches(r["name"], r["instagram"].rstrip("/").rsplit("/", 1)[-1]):
            r["instagram"] = ""
        r["website"], r["contact_form_url"], r["form_status"] = "", "", ""
    # Listings mark shut venues in the name ("Pizza Hut - Closed"): the client wants no closed venues.
    state.rows = [r for r in state.rows if not CLOSED_NAME.search(r["name"])]
    # A personal mailbox found on many branches of a chain is a stray page address, not each branch's
    # contact; bulk-mail sender domains (emails.brand.com) are not inboxes.
    def all_emails(r):
        return [x.strip().lower() for x in [r["email"]] + (r.get("other_emails") or "").split(";") if x.strip()]
    count = {}
    for r in state.rows:
        for e in set(all_emails(r)):
            count[e] = count.get(e, 0) + 1

    def stray(e):
        dom = e.split("@")[-1]
        return bool(re.search(r"^(emailclub|e?club|newsletters?|rewards|loyalty|giftcards?|\w*creditcard\w*|"
                              r"unsubscribe|noreply|no-reply|donotreply)@", e)
                    or (re.match(r"^(e|emails?|news)\.", dom) and dom.count(".") >= 2)
                    or (dom in emails.FREEMAIL and count[e] >= 5))
    for r in state.rows:
        ems = all_emails(r)
        if any(stray(e) for e in ems):
            keep = [e for e in ems if not stray(e)]
            r["email"], r["other_emails"] = (keep[0] if keep else ""), "; ".join(keep[1:])

CLOSED_NAME = re.compile(r"[-(\s]\s*(permanently\s+)?closed\)?\s*$", re.I)


def write(state, towns_done, all_towns):
    os.makedirs(OUT, exist_ok=True)
    clean_rows(state)
    rows = sorted(state.rows, key=lambda r: (all_towns.index(r["city"]) if r["city"] in all_towns else 99, r["name"].lower()))

    def w(name, rs, fields):
        with open(os.path.join(OUT, name), "w", newline="") as f:
            wr = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
            wr.writeheader()
            wr.writerows(rs)

    w("columbus_claude_master.csv", rows, FIELDS + EXTRA)
    em, seen = [], set()
    for r in rows:
        if r["email"] and r["email"] not in seen:
            seen.add(r["email"]); em.append(r)
    w("columbus_claude_emails.csv", em, FIELDS + ["facebook", "other_emails"])
    ig, seen = [], set()
    for r in rows:
        if r["instagram"] and r["instagram"] not in seen:
            seen.add(r["instagram"]); ig.append(r)
    w("columbus_claude_instagram.csv", ig, FIELDS + ["facebook"])
    fm, seen = [], set()
    for r in rows:
        if r["form_status"] == "working" and r["contact_form_url"] and names.site_key(r["contact_form_url"]) not in seen:
            seen.add(names.site_key(r["contact_form_url"])); fm.append(r)
    w("columbus_claude_contact_forms.csv", fm, FIELDS + ["facebook"])
    return len(rows), len(em), len(ig), len(fm)


def status_md(state, towns_done, all_towns, counts, form_stats, final=False, note=""):
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-5)))
    per = {t: [0, 0, 0, 0] for t in all_towns}
    for r in state.rows:
        if r["city"] in per:
            p = per[r["city"]]
            p[0] += 1; p[1] += bool(r["email"]); p[2] += bool(r["instagram"]); p[3] += r["form_status"] == "working"
    lines = [
        "# Columbus OH surrounding towns: Claude sweep STATUS", "",
        f"Updated {now:%Y-%m-%d %H:%M} EST. {'All towns done.' if final else 'In progress.'} {note}".rstrip(), "",
        "Target: 10,000 verified emails combined (raised from 3,000). Order: the 34 briefed towns, then a second",
        "ring of towns about an hour or less from Columbus, then enrichment passes (verified website discovery for",
        "venues with no site, deep crawl of sites with no email yet).", "",
        "Research only: no outreach, no form submissions. Every email was published by the venue (map listing or",
        "its own website) and its domain passed an MX check. Contact forms were each opened; only `working` ship.", "",
        f"**Totals:** {counts[0]} venues, {counts[1]} unique emails, {counts[2]} Instagram pages, {counts[3]} working contact forms.", "",
        f"**Towns done:** {len(towns_done)} of {len(all_towns)}", "",
        "| Town | Done | Venues | Emails | Instagram | Working forms |", "|---|---|---|---|---|---|",
    ]
    for t in all_towns:
        p = per[t]
        lines.append(f"| {t} | {'yes' if t in towns_done else ''} | {p[0]} | {p[1]} | {p[2]} | {p[3]} |")
    lines += ["", "## Contact form checks (all towns so far)", "",
              "| Result | URLs |", "|---|---|"] + [f"| {k} | {v} |" for k, v in sorted(form_stats.items())]
    lines += ["", "## Method", "",
              "- Venues: Overture Maps places (inside each town's boundary) + OpenStreetMap. Lewis Center has no",
              "  boundary, so it is a 3.5 km radius around its centre, minus other towns' areas.",
              "- Each venue's own website: homepage, contact/about/catering pages and the usual paths, for published",
              "  emails, Instagram links and contact forms. Marketing / social / partnership / catering inboxes rank first.",
              "- Emails: venue domain or free-mail only, privacy/jobs/no-reply dropped, MX-checked via DNS-over-HTTPS.",
              "- Contact forms: every candidate URL fetched and classified working / no_form / dead / bot_blocked /",
              "  wrong_page. Bot-blocked and JS-only pages re-checked in a real Chromium browser. A dead form is",
              "  replaced by another form found from the venue homepage, else cleared.",
              "- Dedupe: email, website, phone, Instagram, and name (curly apostrophes folded, substring guard) within 150 m.",
              "- Closed venues (site says permanently closed) and parked/dead websites are dropped or cleared.", ""]
    notes = sorted(x for x in os.listdir(OUT) if x.endswith("-claude-to-muse.md"))
    if notes:
        lines += ["", f"Latest note for Muse: `{notes[-1]}` (handoffs, blockers, questions). Venues needing social "
                  "lookup (Muse's lane): `columbus_claude_needs_social.csv`."]
    open(os.path.join(OUT, "STATUS.md"), "w").write("\n".join(lines))


def git_commit(msg):
    """Commit and push results/columbus only. A lock file keeps this from colliding with the UK lane's commits."""
    import fcntl
    repo, path = "/home/user/hmm-partner-finder", "muse-claude-handoffs/results/columbus"
    with open("/tmp/hmm-partner-finder.git.lock", "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        subprocess.run(["git", "-C", repo, "add", path], check=True)
        if subprocess.run(["git", "-C", repo, "diff", "--cached", "--quiet", "--", path]).returncode == 0:
            return
        subprocess.run(["git", "-C", repo, "commit", "-qm", msg + "\n\nCo-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>\n"
                        "Claude-Session: https://claude.ai/code/session_01YDdpQgmmn1DfyfSPQzXwa7", "--", path], check=True)
        for _ in range(4):
            subprocess.run(["git", "-C", repo, "pull", "-q", "--rebase", "--autostash", "origin", "main"])
            if subprocess.run(["git", "-C", repo, "push", "-q", "origin", "HEAD:main"]).returncode == 0:
                return
            time.sleep(5)
        log("push failed")

BRIEF = os.path.join(os.path.dirname(os.path.dirname(OUT)), "tasks", "2026-12-14-columbus-venues.md")


def check_muse_brief():
    """Pull the shared handoffs repo and log when Muse's brief (or any new task file) changed since last run."""
    repo = os.path.dirname(os.path.dirname(os.path.dirname(OUT)))
    subprocess.run(["git", "-C", repo, "pull", "-q", "--rebase", "--autostash"], capture_output=True)
    tasks = os.path.dirname(BRIEF)
    seen_path = os.path.join(CACHE, "muse_tasks_seen.json")
    seen = json.load(open(seen_path)) if os.path.exists(seen_path) else {}
    now = {f: os.path.getsize(os.path.join(tasks, f)) for f in os.listdir(tasks) if f.endswith(".md")}
    for f, size in sorted(now.items()):
        if seen.get(f) != size:
            log(f"MUSE BRIEF CHANGED: tasks/{f} (read it before continuing)")
    json.dump(now, open(seen_path, "w"))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--towns", nargs="*")
    ap.add_argument("--workers", type=int, default=24)
    ap.add_argument("--no-commit", action="store_true")
    ap.add_argument("--max-minutes", type=float, default=100, help="stop cleanly between towns after this long")
    a = ap.parse_args(argv)
    os.makedirs(CACHE, exist_ok=True)
    if argv is None:
        check_muse_brief()
    polys = dict(boundaries())
    if "_columbus" in polys:
        polys["Columbus"] = polys.pop("_columbus")
    missing = [t for t in TOWNS if t not in polys and t not in RADIUS_ONLY]
    if missing:
        log(f"no boundary for {missing}")
    venues = raw_venues(polys)
    sites = SiteCache(os.path.join(CACHE, "sites.jsonl"))
    mx = validate.MXChecker(os.path.join(CACHE, "mx.jsonl"))
    done_path = os.path.join(CACHE, "towns_done.json")
    done = json.load(open(done_path)) if os.path.exists(done_path) else []
    stats_path = os.path.join(CACHE, "form_stats.json")
    form_stats = json.load(open(stats_path)) if os.path.exists(stats_path) else {}
    all_towns = list(TOWNS)
    state = State()
    t0 = datetime.datetime.now()
    over = lambda: (datetime.datetime.now() - t0).total_seconds() > a.max_minutes * 60
    for town in (a.towns or all_towns):
        if town in done and not a.towns:
            continue
        if over():
            log("time budget used: stopping between towns (rerun to continue)")
            return
        if town not in polys and town not in RADIUS_ONLY:
            continue
        osm_vs = osm_venues(polys, town)
        miss_path = os.path.join(CACHE, "osm_missing.json")
        miss = set(json.load(open(miss_path))) if os.path.exists(miss_path) else set()
        (miss.add if osm_vs is None else miss.discard)(town)
        json.dump(sorted(miss), open(miss_path, "w"))
        rows = town_rows(town, venues, osm_vs, sites, mx, a.workers)
        state.rows = [r for r in state.rows if r["city"] != town]
        state.keys = {}
        for r in list(state.rows):
            for k in State.keys_of(r):
                state.keys.setdefault(k, []).append(r)
        added = 0
        for r in rows:
            if r["form_status"]:
                form_stats[r["form_status"]] = form_stats.get(r["form_status"], 0) + 1
            m = state.find(r)
            if m:  # same venue already listed (other town or chain): fill its blanks
                for f in ("email", "instagram", "website", "contact_form_url", "phone"):
                    if not m.get(f) and r.get(f):
                        m[f] = r[f]
                        if f == "contact_form_url":
                            m["form_status"] = "working"
                continue
            state.add(r)
            added += 1
        if town not in done:
            done.append(town)
        json.dump(done, open(done_path, "w"))
        json.dump(form_stats, open(stats_path, "w"))
        counts = write(state, done, all_towns)
        status_md(state, done, all_towns, counts, form_stats, final=len(done) == len(all_towns))
        log(f"{town} DONE: +{added} venues. Totals {counts[0]} venues, {counts[1]} emails, {counts[2]} IG, {counts[3]} forms")
        if not a.no_commit:
            git_commit(f"Columbus sweep: {town} ({counts[1]} emails, {counts[2]} IG, {counts[3]} forms total)")
    enrich_path = os.path.join(CACHE, "enrich_done.json")
    enriched = os.path.exists(enrich_path) and "deep crawl" in json.load(open(enrich_path))
    if not a.towns and not over() and enriched:  # OSM retries only after enrichment (they redo whole towns)
        miss_path = os.path.join(CACHE, "osm_missing.json")
        for attempt in range(3):
            miss = json.load(open(miss_path)) if os.path.exists(miss_path) else []
            if not miss:
                break
            log(f"retrying OpenStreetMap for {len(miss)} towns (pass {attempt + 1})")
            main(["--towns"] + [t for t in miss if osm_elements(polys, t) is not None] + ["--workers", str(a.workers),
                  "--max-minutes", str(max(1, a.max_minutes - (datetime.datetime.now() - t0).total_seconds() / 60))]) \
                if any(osm_elements(polys, t) is not None for t in miss) else None
    fresh = (datetime.datetime.now() - t0).total_seconds() < 20 * 60  # enrichment needs a fresh run's budget
    if not a.towns and fresh and all(t in done or (t not in polys and t not in RADIUS_ONLY) for t in all_towns):
        state = State()
        enrich(state, mx, a.workers, all_towns, form_stats, not a.no_commit)
        json.dump(form_stats, open(stats_path, "w"))
        log("ALL TOWNS DONE")
    else:
        log("run finished")


if __name__ == "__main__":
    main()
