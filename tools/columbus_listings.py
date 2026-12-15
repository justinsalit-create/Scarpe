"""Public business listings (YellowPages search pages) for the Columbus sweep towns.

Research only: search result pages are read politely (few at a time, cached); nothing is submitted. Each listing
gives name, website, phone, street address and locality, which the sweep matches to its venues.
"""
import html
import json
import os
import re
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from londonfood import http  # noqa: E402

CACHE = os.path.expanduser("~/.foodcontacts-cache/columbus/listings")
YP_CATEGORIES = ["restaurants", "caterers", "bakeries", "coffee-espresso-restaurants", "bars", "food-trucks",
                 "ice-cream-frozen-desserts", "pizza"]
MAX_PAGES = 8
DELAY = 3.0  # seconds between requests: one connection, polite pace


class Throttled(Exception):
    pass


def fetch(url):
    """GET with backoff on 429/503. Raises Throttled after repeated refusals so the caller stops."""
    for wait in (30, 120, 300):
        try:
            return http.get(url, timeout=25)[1]
        except Exception as e:
            code = getattr(e, "code", None)
            if code in (429, 503):
                time.sleep(wait)
                continue
            if code == 404:
                return ""
            raise
    raise Throttled(url)


def yp_slug(town):
    return re.sub(r"[^a-z0-9]+", "-", town.lower()).strip("-") + "-oh"


def parse_yp(t):
    out = []
    for c in re.findall(r'(?s)<div class="result".*?(?=<div class="result"|<div class="pagination"|$)', t):
        name = re.search(r'class="business-name"[^>]*><span>([^<]+)', c)
        if not name:
            continue
        web = re.search(r'class="track-visit-website"[^>]*href="([^"]+)"', c)
        ph = re.search(r'class="phones phone primary">([^<]+)', c)
        adr = re.search(r'class="street-address">([^<]+)', c)
        loc = re.search(r'class="locality">([^<]+)', c)
        cm = re.search(r'(?s)class="categories">(.*?)</div>', c)
        cats = re.findall(r">([^<>]+)</a>", cm.group(1)) if cm else []
        out.append({"name": html.unescape(name.group(1)).strip(),
                    "website": html.unescape(web.group(1)) if web else "",
                    "phone": ph.group(1).strip() if ph else "",
                    "street": html.unescape(adr.group(1)).strip() if adr else "",
                    "locality": html.unescape(loc.group(1)).strip() if loc else "",
                    "categories": [html.unescape(x) for x in cats][:4]})
    return out


def harvest_town(town):
    """All category pages for one town; stops a category when a page has no listing in that town."""
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, f"yp_{yp_slug(town)}.json")
    if os.path.exists(path):
        return json.load(open(path))
    found = {}
    for cat in YP_CATEGORIES:
        for page in range(1, MAX_PAGES + 1):
            url = f"https://www.yellowpages.com/{yp_slug(town)}/{cat}" + (f"?page={page}" if page > 1 else "")
            try:
                t = fetch(url)
            except Throttled:
                print(f"YP {town}: throttled, stopping for now (cached towns resume later)", flush=True)
                return None
            except Exception:
                break
            if not t:
                break
            rows = parse_yp(t)
            local = [r for r in rows if r["locality"].lower().startswith(town.lower() + ",")]
            for r in rows:
                found.setdefault((r["name"].lower(), re.sub(r"\D", "", r["phone"])), r)
            time.sleep(DELAY)
            if not local or "next" not in t[t.find('class="pagination"'):][:3000]:
                break
    out = list(found.values())
    json.dump(out, open(path, "w"))
    return out


def harvest(towns, deadline=None):
    """One town at a time on one connection. Returns (listings, towns still to do)."""
    allrows, left = [], []
    for i, town in enumerate(towns):
        if deadline and time.time() > deadline:
            left = towns[i:]
            break
        rows = harvest_town(town)
        if rows is None:
            left = towns[i:]
            break
        print(f"YP {town}: {len(rows)} listings", flush=True)
        allrows += rows
    return allrows, left


if __name__ == "__main__":
    rows, left = harvest(sys.argv[1:])
    print(len(rows), "listings;", len(left), "towns left")
