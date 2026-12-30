"""UK brand route: Open Food Facts (found 2026-12-18).

Open Food Facts is an open product database (ODbL). Its full CSV export lists every product with its brand and the
countries it is sold in. Products sold in the UK give brand names; each brand's own site is found from the name
(gtm_hooks.find_site: a domain built from the name that resolves and whose home page title shows the name, with food
words on the page), then crawled like every other route: published email on the brand's own site, UK signal on the
site (postcode, +44, UK company details), MX checked, deduped against everything known.

Input: OFF_TSV, the UK rows of the export (code, brands, ...), made by streaming the export once (see STATUS.md).
Supermarket own labels and multinationals are skipped. Research only: nothing is sent or submitted.
"""
import argparse
import collections
import concurrent.futures as cf
import csv
import datetime
import html
import json
import os
import re
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import uk_brands as ub  # noqa: E402
import gtm_hooks  # noqa: E402
from londonfood import emails, http, validate  # noqa: E402

OFF_TSV = os.path.join(ub.CACHE, "off_uk.tsv")
DONE = os.path.join(ub.CACHE, "off_done.jsonl")
PENDING = os.path.join(ub.CACHE, "off_pending.jsonl")
GIANT = re.compile(
    r"^(nestl\w*|sainsbury\w*|co[ -]?op\w*|farmfoods|holland ?& ?barrett|myprotein|hotel chocolat|marks ?(&|and) ?spencer|m&s|cook|bulk|jack's|"
    r"booths|poundland|home bargains|b&m|wilko|tesco|sainsbury|asda|morrisons|waitrose|m ?& ?s|marks|co-?op|aldi|lidl|iceland|ocado|boots|spar|"
    r"budgens|nisa|costco|amazon|heinz|nestl|kellogg|cadbury|mondelez|unilever|pepsi|coca|walkers|mars|"
    r"kraft|danone|mcvitie|warburtons|hovis|kingsmill|mccain|birds eye|young's|muller|arla|cathedral city|"
    r"quaker|weetabix|nescaf|kenco|twinings|pg tips|yorkshire tea|tetley|lipton|knorr|colman|hellmann|"
    r"bisto|oxo|schwartz|old el paso|uncle ben|ben's original|dolmio|loyd grossman|patak|sharwood|"
    r"kettle|pringles|doritos|haribo|ferrero|lindt|kinder|nutella|innocent|tropicana|robinsons|ribena|"
    r"lucozade|red bull|monster|oreo|ritz|jacob|carr's|tunnock|mr kipling|cadbury|galaxy|maltesers|"
    r"essential|by sainsbury|the best|finest|taste the difference|everyday|value|smart price|basics|"
    r"specially selected|deluxe|extra special|just essentials|stockwell|hearty food|growers harvest|"
    r"nature's pick|cowbelle|harvest morn|po?rt|cucina|oaklands|bramwells|baker street|everyday essentials|"
    r"generic|unknown|n/?a|none)\b", re.I)


NOT_UK_BRAND = re.compile(r"\bpets?\b|vet\b|viovet|veterinary|pharmacy|prescription|hotel|vending", re.I)


def brands():
    """Brand name -> product count, first listed brand of each UK product."""
    c, show = collections.Counter(), {}
    with open(OFF_TSV) as fh:
        for row in csv.DictReader(fh, delimiter="\t"):
            b = (row.get("brands") or "").split(",")[0].strip()
            if len(b) < 3 or GIANT.search(b):
                continue
            k = re.sub(r"[^a-z0-9]", "", b.lower())
            if len(k) < 4:
                continue
            c[k] += 1
            show.setdefault(k, b)
    return [(show[k], n) for k, n in c.most_common()]


def food_head(site):
    try:
        _, page = http.get(site, timeout=12)
    except Exception:  # noqa: BLE001
        return False
    t = re.search(r"<title[^>]*>(.*?)</title>", page, re.S | re.I)
    d = re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']*)', page, re.I)
    head = html.unescape((t.group(1) if t else "") + " " + (d.group(1) if d else "")).lower()
    return bool(re.search(gtm_hooks.FOODY, head))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-minutes", type=float, default=100)
    ap.add_argument("--round-size", type=int, default=150)
    ap.add_argument("--workers", type=int, default=16)
    a = ap.parse_args()
    # Retired 2026-12-30 (robots audit): openfoodfacts.org and static.openfoodfacts.org robots.txt disallow / for
    # ClaudeBot and anthropic-ai (the CSV export path included), so the export is not to be used. All 20,576 brands
    # were already looked up; rows kept.
    ub.log("Open Food Facts route: retired 2026-12-30 (robots.txt disallows ClaudeBot and anthropic-ai)")
    return
    t0 = time.time()
    if not os.path.exists(OFF_TSV):
        ub.log("Open Food Facts route: export not ready yet")
        return
    mx = validate.MXChecker(os.path.join(ub.CACHE, "mx.jsonl"))
    em_known, dom_known = ub.known()
    done = {json.loads(l)["key"] for l in open(DONE)} if os.path.exists(DONE) else set()
    allb = brands()
    todo = [(b, n) for b, n in allb if re.sub(r"[^a-z0-9]", "", b.lower()) not in done]
    ub.log(f"Open Food Facts route: {len(allb)} UK brands listed; {len(todo)} to look up")
    batch = [json.loads(l) for l in open(PENDING)] if os.path.exists(PENDING) else []

    def work(item):
        b, _ = item
        name = b.title() if b.isupper() or b.islower() else b
        site = gtm_hooks.find_site(name, "UK")
        if site and gtm_hooks.lookalike(name, site):
            site = None
        if site and not gtm_hooks.food_site(site, name):
            site = None  # the title or description must say food (name matches also hit sunscreen, tobacco, B&Bs)
        if not site or ub.domain(site) in dom_known:
            return name, site, None
        return name, site, ub.crawl(site)

    found = 0
    with cf.ThreadPoolExecutor(a.workers) as ex:
        it = iter(todo)
        futs = [ex.submit(work, m) for m in [next(it, None) for _ in range(a.workers * 3)] if m]
        while futs:
            name, site, rec = futs.pop(0).result()
            if time.time() - t0 < a.max_minutes * 60:
                nxt = next(it, None)
                if nxt:
                    futs.append(ex.submit(work, nxt))
            with open(DONE, "a") as fh:
                fh.write(json.dumps({"key": re.sub(r"[^a-z0-9]", "", name.lower()), "site": site}) + "\n")
            if not rec or rec["status"] != "ok" or not rec.get("uk"):
                continue
            d = ub.domain(site)
            tld = d.rsplit(".", 1)[-1]
            if (len(tld) == 2 and tld != "uk") or NOT_UK_BRAND.search(name + " " + d + " " + (rec.get("title") or "")):
                continue  # another country's domain, or not a food brand (pet, vet, pharmacy)
            if d in dom_known or ub.domain(rec["final"]) in dom_known:
                continue
            src = {}
            for e, purl in rec["found"]:
                src.setdefault(emails.clean(e) or "", purl)
            good = [e for e in emails.valid_emails(list(src), [site, rec["final"]])
                    if not emails.NO_OUTREACH.search(e) and e not in em_known]
            good = [e for e in good if e.split("@")[1] == d or e.split("@")[1].endswith("." + d)]
            good = [e for e in sorted(dict.fromkeys(good), key=ub.rank) if mx.check(e) == "valid"]
            if not good:
                continue
            em_known.update(good)
            dom_known.update({d, ub.domain(rec["final"])})
            url = urllib.parse.urlunparse(urllib.parse.urlparse(rec["final"])._replace(query="", fragment=""))
            batch.append({"brand": name, "website": url, "email": good[0], "other_emails": "; ".join(good[1:4]),
                          "category": "Food & drink brand (sold in UK shops)", "city": "", "region": "",
                          "country": "UK", "postcode": "", "phone": "", "source_url": src.get(good[0], url),
                          "found_via": "Open Food Facts UK product brands, website found from the brand name "
                                       "(title match, UK signal on site)", "mx": "ok",
                          "verified_date": datetime.date.today().isoformat()})
            found += 1
            with open(PENDING, "a") as fh:
                fh.write(json.dumps(batch[-1]) + "\n")
            if len(batch) >= a.round_size:
                ub.write_round(batch, "Open Food Facts")
                batch = []
                open(PENDING, "w").close()
    if batch:
        ub.write_round(batch, "Open Food Facts")
        open(PENDING, "w").close()
    ub.log(f"Open Food Facts route: +{found} brands this run")


if __name__ == "__main__":
    main()
