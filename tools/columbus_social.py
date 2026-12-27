"""Columbus lane: Facebook / Instagram pages for venues with no published email.

Sources, in order (Facebook and Instagram themselves are never fetched):
  1. the map listings already cached for the sweep (OSM contact:facebook / contact:instagram tags,
     Overture Maps socials), matched to master rows by name and location;
  2. the venue's own website: facebook.com / instagram.com links published on its homepage.

Writes a `facebook` column into columbus_claude_master.csv, adds Facebook to columbus_claude_needs_social.csv,
and writes columbus_claude_no_email.csv: every venue with no email, with whatever it has (website,
contact form, Facebook, Instagram, phone).
"""

import concurrent.futures as cf
import csv
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from londonfood import http, social  # noqa: E402

OUT = "/home/user/hmm-partner-finder/muse-claude-handoffs/results/columbus"
CACHE = os.path.expanduser("~/.foodcontacts-cache/columbus")
SITE_SOCIAL = os.path.join(CACHE, "site_social.json")
FB_LINK = re.compile(r'href=["\'](https?://(?:www\.|m\.|web\.)?(?:facebook\.com|fb\.com|fb\.me)/[^"\'\s<>]+)', re.I)
IG_LINK = re.compile(r'href=["\'](https?://(?:www\.)?instagram\.com/[^"\'\s<>]+)', re.I)
# Site builders, themes and platforms whose own pages appear in footers, not the venue's.
NOT_VENUE_FB = re.compile(r"facebook\.com/(wix|squarespace|godaddy|toasttab|weebly|wordpress|shopify|"
                          r"bentobox|popmenu|spothopper|chownow|doordash|ubereats|grubhub|menufy|"
                          r"slicelife|square|yelp|tripadvisor|opentable|facebook|meta)\b", re.I)


def norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower().replace("&", "and"))


def listing_socials():
    """(name key, lat 2dp, lon 2dp) -> {facebook, instagram} from cached map listings."""
    idx = {}

    def put(name, lat, lon, fb, ig):
        if not name or lat is None or lon is None:
            return
        fb, ig = social.canonical_facebook(fb or ""), social.canonical_instagram(ig or "")
        if not fb and not ig:
            return
        k = (norm(name), round(float(lat), 2), round(float(lon), 2))
        cur = idx.setdefault(k, {"facebook": "", "instagram": ""})
        cur["facebook"] = cur["facebook"] or fb
        cur["instagram"] = cur["instagram"] or ig

    for f in glob.glob(os.path.join(CACHE, "osm", "*.json")):
        for e in json.load(open(f)):
            t = e.get("tags", {})
            c = e.get("center", e)
            w = t.get("website", "")
            fb = t.get("contact:facebook") or t.get("facebook") or (w if "facebook.com" in w else "")
            ig = t.get("contact:instagram") or t.get("instagram") or (w if "instagram.com" in w else "")
            if fb and not re.search(r"facebook\.com|fb\.com|fb\.me", fb) and "/" in fb:
                fb = "https://www.facebook.com/" + fb.lstrip("/")
            put(t.get("name"), c.get("lat"), c.get("lon"), fb, ig)
    for f in glob.glob(os.path.join(CACHE, "venues_overture*.json")):
        for v in json.load(open(f)):
            put(v.get("name"), v.get("lat"), v.get("lon"), v.get("facebook"), v.get("instagram"))
    return idx


def site_links(url):
    try:
        final, page = http.get(url, timeout=15)
    except Exception:  # noqa: BLE001
        return {"facebook": "", "instagram": "", "status": "error"}
    fbs = [social.canonical_facebook(u) for u in FB_LINK.findall(page) if not NOT_VENUE_FB.search(u)]
    igs = [social.canonical_instagram(u) for u in IG_LINK.findall(page)]
    fbs, igs = [x for x in fbs if x], [x for x in igs if x]
    pick = lambda xs: max(dict.fromkeys(xs), key=xs.count) if xs else ""  # noqa: E731
    return {"facebook": pick(fbs), "instagram": pick(igs), "status": "ok"}


def main():
    mp = os.path.join(OUT, "columbus_claude_master.csv")
    rows = list(csv.DictReader(open(mp, newline="")))
    fields = list(rows[0].keys())
    if "facebook" not in fields:
        fields.insert(fields.index("instagram") + 1, "facebook")
    idx = listing_socials()
    print(f"listing socials indexed: {len(idx)}", flush=True)
    for r in rows:
        r.setdefault("facebook", "")
        try:
            k = (norm(r["name"]), round(float(r["lat"]), 2), round(float(r["lon"]), 2))
        except (TypeError, ValueError):
            continue
        hit = idx.get(k)
        if hit:
            r["facebook"] = r["facebook"] or hit["facebook"]
            r["instagram"] = r["instagram"] or hit["instagram"]

    done = json.load(open(SITE_SOCIAL)) if os.path.exists(SITE_SOCIAL) else {}
    todo = sorted({r["website"] for r in rows if not r["email"] and r["website"] and r["website"] not in done})
    print(f"websites to scan for social links: {len(todo)}", flush=True)
    with cf.ThreadPoolExecutor(12) as ex:
        for n, (u, rec) in enumerate(zip(todo, ex.map(site_links, todo)), 1):
            done[u] = rec
            if n % 200 == 0:
                json.dump(done, open(SITE_SOCIAL, "w"))
                print(f"  scanned {n}/{len(todo)}", flush=True)
    json.dump(done, open(SITE_SOCIAL, "w"))
    for r in rows:
        s = done.get(r["website"])
        if s and not r["email"]:
            r["facebook"] = r["facebook"] or s["facebook"]
            r["instagram"] = r["instagram"] or s["instagram"]

    # A page shared by several venues with different names is a footer or platform link, not theirs
    # (chains sharing one brand page keep it).
    names_by = {}
    for r in rows:
        if r["facebook"]:
            names_by.setdefault(r["facebook"], set()).add(norm(r["name"])[:8])
    for r in rows:
        if r["facebook"] and len(names_by[r["facebook"]]) >= 3:
            r["facebook"] = ""
    with open(mp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    ne = [r for r in rows if not r["email"]]
    nf = ["name", "website", "contact_form_url", "facebook", "instagram", "phone", "address", "city", "category"]
    with open(os.path.join(OUT, "columbus_claude_no_email.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=nf, extrasaction="ignore")
        w.writeheader()
        w.writerows(sorted(ne, key=lambda r: (r["city"], r["name"])))
    ns = [r for r in ne if not r["website"] and not r["facebook"] and not r["instagram"]]
    sf = ["name", "phone", "address", "city", "category", "lat", "lon"]
    with open(os.path.join(OUT, "columbus_claude_needs_social.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=sf, extrasaction="ignore")
        w.writeheader()
        w.writerows(ns)
    has = lambda k: sum(1 for r in ne if r[k])  # noqa: E731
    print(json.dumps({"venues": len(rows), "with_email": len(rows) - len(ne), "no_email": len(ne),
                      "no_email_website": has("website"), "no_email_form": has("contact_form_url"),
                      "no_email_facebook": has("facebook"), "no_email_instagram": has("instagram"),
                      "nothing_found": len(ns)}))


if __name__ == "__main__":
    main()
