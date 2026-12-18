"""Seventh wave of Columbus-ring venue lists (found 2026-12-18): food-hall and district merchant directories.

North Market Bridge Park (Dublin): the market's own merchant directory, filtered to the Bridge Park location. Each
merchant page gives the stall's phone and its own website or ordering link (Toast and other platform links are not
venue websites and are left out). Downtown North Market merchants are in Columbus proper, which is not this lane.

Same record shape as columbus_official.py.
"""
import concurrent.futures as cf
import html
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from columbus_official2 import get, rec  # noqa: E402

CACHE = os.path.expanduser("~/.foodcontacts-cache/columbus/sources/official7.json")
NM = "https://northmarket.org/merchants/"
PLATFORM = re.compile(r"toasttab|facebook|instagram|twitter|x\.com|tiktok|yelp|doordash|ubereats|grubhub|"
                      r"matchboxltd|gmpg|northmarket|google|apple\.com|linkedin|youtube|pinterest|wp\.com|"
                      r"wordpress|gravatar|clover|square\.site|chownow|ezcater|opentable|resy|order\.online|/scoop-shops/", re.I)
PHONE = re.compile(r"\(?\b(\d{3})\)?[-. ](\d{3})[-. ](\d{4})\b")


def north_market():
    page = get(NM)
    urls = set()
    for card in re.split(r'(?=<a href="https://northmarket\.org/merchant/)', page)[1:]:
        m = re.search(r'href="(https://northmarket\.org/merchant/[^"]+)"', card)
        locs = re.findall(r'location-name[^>]*>([^<]+)<', card.split('</a>')[0])
        if m and locs and all("BRIDGE" in x.upper() for x in locs):
            urls.add(m.group(1))
    urls = sorted(urls)

    def one(u):
        p = get(u)
        m = re.search(r"<h1[^>]*>(.*?)</h1>", p, re.S) or re.search(r"<title>(.*?)(?:\s*[-|].*)?</title>", p, re.S)
        name = re.sub(r"<[^>]+>|\s+", " ", m.group(1) if m else "").strip()
        name = re.sub(r"\s*[-(]?\s*Bridge Park\)?$", "", html.unescape(name)).strip()
        body = p.split("<footer")[0]
        sites = [h for h in re.findall(r'href="(https?://[^"]+)"', body) if not PLATFORM.search(h)]
        ph = PHONE.search(re.sub(r"<[^>]+>", " ", body))
        mails = [e for e in re.findall(r"mailto:([^\"?]+)", body) if "northmarket" not in e]
        return rec("North Market Bridge Park merchants", name, address="6750 Longshore St, Dublin, OH 43017",
                   city="Dublin", phone="-".join(ph.groups()) if ph else "", website=sites[0] if sites else "",
                   category="Food hall merchant", email=mails[0] if mails else "")

    with cf.ThreadPoolExecutor(8) as ex:
        got = [r for r in ex.map(one, urls) if r["name"]]
    print(f"official7 North Market Bridge Park: {len(got)}", file=sys.stderr)
    return got


def harvest():
    if os.path.exists(CACHE):
        return json.load(open(CACHE))
    out = north_market()
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    json.dump(out, open(CACHE, "w"), indent=1)
    return out


if __name__ == "__main__":
    for r in harvest():
        print(r["name"], "|", r["phone"], "|", r["website"], "|", r["email"])
