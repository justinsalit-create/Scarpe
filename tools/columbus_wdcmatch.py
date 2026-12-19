"""Columbus lane source: venue domains from the Web Data Commons domain lists (open research data built from
Common Crawl).

The WDC class lookups (2024-12, 2023-12, 2022-12; Restaurant, LocalBusiness, Organization, Product) list about
7.6 million real .com / .net / .org / .us / .biz / .co / .info domains. For a venue with no website, every
listed domain whose label contains the venue's whole name ("victorstacoshopohio.com", "crenospizzaco.com") is
a candidate; names that match more than six domains are too generic or a chain and are skipped. The sweep
then keeps a candidate only when the site shows the venue's phone or ZIP and names the venue, exactly like the
website discovery passes. Nothing is guessed: no domain is invented, only domains that exist in the lists.
"""
import collections
import csv
import json
import os
import re

UK_CACHE = os.path.expanduser("~/.foodcontacts-cache/uk")
RELEASE_DIRS = ("wdc", "wdc_2023-12", "wdc_2022-12")
CLASSES = ("Restaurant", "LocalBusiness", "Organization", "Product")
TLDS = {"com", "net", "org", "us", "biz", "co", "info"}
MAX_CANDIDATES = 6


def candidates(slugs, cache_path, log=print):
    """{slug: [domain, ...]} for the given venue name slugs (each at least 7 characters)."""
    if os.path.exists(cache_path):
        cached = json.load(open(cache_path))
        if set(slugs) <= set(cached):
            return {s: cached[s] for s in slugs}
    want = {s for s in slugs if len(s) >= 7}
    by_gram = collections.defaultdict(set)
    for s in want:
        by_gram[s[:7]].add(s)
    found = collections.defaultdict(set)
    for d in RELEASE_DIRS:
        for cls in CLASSES:
            path = os.path.join(UK_CACHE, d, f"{cls}_lookup.csv")
            if not os.path.exists(path):
                continue
            for r in csv.DictReader(open(path)):
                if r["tld"] not in TLDS:
                    continue
                label = re.sub(r"[^a-z0-9]", "", r["pld"].rsplit(".", 1)[0].lower())
                for i in range(len(label) - 6):
                    for s in by_gram.get(label[i:i + 7], ()):
                        if label.startswith(s, i) and len(label) <= len(s) + 12:
                            found[s].add(r["pld"].lower())
            log(f"  wdc domain match: read {d}/{cls}")
    out = {s: (sorted(found[s], key=len) if len(found[s]) <= MAX_CANDIDATES else []) for s in slugs}
    json.dump(out, open(cache_path, "w"))
    return out
