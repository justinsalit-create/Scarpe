"""Auto-GTM route 2 (2026-12-18): Wikidata restaurant chains and food / drink brands.

Wikidata (CC0 open data, query service with an honest User-Agent) lists restaurant chains, fast food chains, food
brands, drink brands and companies in the food or beverage industry, many with their official website (P856) and
country (P17). Kept: US, UK, Canada, Australia, Ireland, New Zealand (by country, else by the site's domain).
Each site is crawled like the other routes (uk_brands.crawl); only emails published on the brand's own domain,
MX checked, marketing / partnerships / press first, never HR, privacy or investor inboxes. Deduped against every
list in results/ and the suppression keys. Research only: nothing is sent or submitted.
"""
import argparse
import concurrent.futures as cf
import datetime
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import gtm_hooks as gh  # noqa: E402
import uk_brands as ub  # noqa: E402
from londonfood import emails, validate  # noqa: E402

DONE = os.path.join(gh.CACHE, "wikidata_done.jsonl")
LIST = os.path.join(gh.CACHE, "wikidata_list.json")
COUNTRY = {"Q30": "US", "Q145": "UK", "Q16": "CA", "Q408": "AU", "Q27": "IE", "Q664": "NZ"}
TLD = {".co.uk": "UK", ".uk": "UK", ".ca": "CA", ".com.au": "AU", ".au": "AU", ".ie": "IE", ".nz": "NZ",
       ".us": "US"}
QUERIES = {
    "restaurant chain": "SELECT DISTINCT ?i ?l ?w ?c WHERE { VALUES ?t {wd:Q18534542 wd:Q18509232} ?i wdt:P31 ?t; "
                        "wdt:P856 ?w. OPTIONAL{?i wdt:P17 ?c} OPTIONAL{?i rdfs:label ?l FILTER(lang(?l)='en')} }",
    "food and beverage brand": "SELECT DISTINCT ?i ?l ?w ?c WHERE { VALUES ?t {wd:Q16323605 wd:Q114392939} "
                               "?i wdt:P31 ?t; wdt:P856 ?w. OPTIONAL{?i wdt:P17 ?c} "
                               "OPTIONAL{?i rdfs:label ?l FILTER(lang(?l)='en')} }",
    "food and beverage company": "SELECT DISTINCT ?i ?l ?w ?c WHERE { VALUES ?t {wd:Q540912 wd:Q4899370 wd:Q1252971} "
                                 "?i wdt:P452 ?t; wdt:P856 ?w. OPTIONAL{?i wdt:P17 ?c} "
                                 "OPTIONAL{?i rdfs:label ?l FILTER(lang(?l)='en')} }",
    "kitchen and cookware brand": "SELECT DISTINCT ?i ?l ?w ?c WHERE { VALUES ?p {wd:Q1521410 wd:Q3773693 wd:Q154038 "
                                  "wd:Q3558289 wd:Q599312 wd:Q81944} {?i wdt:P1056 ?p} UNION {?i wdt:P452 ?p} "
                                  "?i wdt:P856 ?w. OPTIONAL{?i wdt:P17 ?c} "
                                  "OPTIONAL{?i rdfs:label ?l FILTER(lang(?l)='en')} }",
}
DISSOLVED = "SELECT ?i WHERE { VALUES ?t {wd:Q18534542 wd:Q18509232 wd:Q16323605 wd:Q114392939} ?i wdt:P31 ?t. " \
            "{?i wdt:P576 ?d} UNION {?i wdt:P582 ?e} }"


def sparql(q):
    url = "https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"query": q})
    req = urllib.request.Request(url, headers={"Accept": "application/sparql-results+json",
                                               "User-Agent": "foodcontacts-research/1.0"})
    for attempt in range(4):  # the query service rate-limits: wait as long as it asks, then retry
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                time.sleep(15)
                return json.load(r)["results"]["bindings"]
        except urllib.error.HTTPError as e:
            if e.code != 429 or attempt == 3:
                raise
            time.sleep(int(e.headers.get("Retry-After") or 120) + 5)


def country(site, qid):
    tld = ub.domain(site).rsplit(".", 1)[-1]
    if len(tld) == 2 and tld not in ("uk", "ca", "au", "ie", "nz", "us", "co", "io", "me", "tv", "st"):
        return ""  # another country's domain (.sa, .de, ...): not this lane's market
    if qid in COUNTRY:
        return COUNTRY[qid]
    d = ub.domain(site)
    for t, c in TLD.items():
        if d.endswith(t):
            return c
    return ""


def listing():
    if os.path.exists(LIST) and time.time() - os.path.getmtime(LIST) < 7 * 86400:
        return json.load(open(LIST))
    try:
        gone = {b["i"]["value"] for b in sparql(DISSOLVED)}
    except Exception:  # noqa: BLE001
        gone = set()
    out, seen = [], set()
    for cat, q in QUERIES.items():
        for b in sparql(q):
            if b["i"]["value"] in gone:
                continue
            site = b["w"]["value"]
            c = country(site, b.get("c", {}).get("value", "").rsplit("/", 1)[-1])
            d = ub.domain(site)
            qid = b["i"]["value"]
            if not c or d in seen or qid in seen:
                continue
            seen.update({d, qid})
            out.append({"name": b.get("l", {}).get("value") or d, "site": site, "country": c, "category": cat,
                        "qid": b["i"]["value"].rsplit("/", 1)[-1]})
    os.makedirs(gh.CACHE, exist_ok=True)
    json.dump(out, open(LIST, "w"))
    return out


def own_email(e, b):
    """On the brand's listed domain (or a subdomain of it), or free-mail whose local part carries the name."""
    dom = e.split("@")[1]
    root = ub.domain(b["site"])
    if dom == root or dom.endswith("." + root):
        return True
    words = [w for w in re.findall(r"[a-z]{4,}", b["name"].lower()) if w not in ("chicken", "pizza", "grill", "cafe",
                                                                              "restaurant", "burger", "foods")]
    return dom in emails.FREEMAIL and any(w in e.split("@")[0] for w in words)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-minutes", type=float, default=100)
    ap.add_argument("--round-size", type=int, default=60)
    ap.add_argument("--workers", type=int, default=12)
    a = ap.parse_args()
    # Retired 2026-12-30 (robots audit): query.wikidata.org robots.txt disallows /sparql for *, so the SPARQL
    # endpoint is not queried any more. Rows already written (253) are kept.
    gh.log("wikidata route: retired 2026-12-30 (query.wikidata.org robots.txt disallows /sparql for *)")
    return
    t0 = time.time()
    mx = validate.MXChecker(os.path.join(ub.CACHE, "mx.jsonl"))
    em_known, dom_known = gh.known()
    done = {json.loads(l)["qid"] for l in open(DONE)} if os.path.exists(DONE) else set()
    allb = listing()
    todo = [b for b in allb if b["qid"] not in done and ub.domain(b["site"]) not in dom_known
            and not gh.GOV.search(b["name"] + " " + b["site"])]
    gh.log(f"wikidata route: {len(allb)} chains and brands listed; {len(todo)} to crawl")
    batch = []

    def work(b):
        return b, ub.crawl(b["site"])

    found = 0
    with cf.ThreadPoolExecutor(a.workers) as ex:
        it = iter(todo)
        futs = [ex.submit(work, m) for m in [next(it, None) for _ in range(a.workers * 3)] if m]
        while futs:
            b, rec = futs.pop(0).result()
            if time.time() - t0 < a.max_minutes * 60:
                nxt = next(it, None)
                if nxt:
                    futs.append(ex.submit(work, nxt))
            with open(DONE, "a") as fh:
                fh.write(json.dumps({"qid": b["qid"], "site": b["site"]}) + "\n")
            if rec["status"] != "ok" or ub.domain(rec["final"]) in dom_known:
                continue
            src = {}
            for e, purl in rec["found"]:
                src.setdefault(emails.clean(e) or "", purl)
            good = [e for e in emails.valid_emails(list(src), [b["site"], rec["final"]])
                    if not emails.NO_OUTREACH.search(e) and not gh.HR.search(e) and e not in em_known
                    and own_email(e, b)]
            good = [e for e in sorted(dict.fromkeys(good), key=ub.rank) if mx.check(e) == "valid"]
            if not good:
                continue
            em_known.update(good)
            dom_known.update({ub.domain(b["site"]), ub.domain(rec["final"])})
            chain = b["category"] == "restaurant chain"
            site = rec["final"] if ub.domain(rec["final"]) == ub.domain(b["site"]) else b["site"]
            batch.append({"name": b["name"], "email": good[0], "website": site, "city": "",
                          "country": b["country"], "category": b["category"].replace(" company", " brand").replace("kitchen and cookware brand", "kitchen and cookware"),
                          "contact_name": "", "role": "", "hook": "",
                          "source": src.get(good[0], rec["final"]), "instagram": "",
                          "kind": "restaurant" if chain else "brand",
                          "hook_url": "",
                          "found_via": f"Wikidata {b['qid']} ({b['category']}) official website; email on the brand's own site",
                          "mx": "ok", "verified_date": datetime.date.today().isoformat()})
            found += 1
            if len(batch) >= a.round_size:
                gh.write_round(batch, "restaurant chains and food / drink brands (Wikidata)")
                batch = []
    if batch:
        gh.write_round(batch, "restaurant chains and food / drink brands (Wikidata)")
    gh.log(f"wikidata route: +{found} contacts this run")


if __name__ == "__main__":
    main()
