"""Auto-GTM route 3 (2026-12-18): Open Food Facts product brands sold in the US, Canada, Australia, Ireland and
New Zealand.

Same method as the UK Open Food Facts route (tools/uk_off.py): the open product database (ODbL) export gives brand
names; the brand's own site is found from the name (gtm_hooks.find_site: domain built from the name, title shows the
name, whole-word food terms on the page; one-word names need food words in the title or description). Emails only
on the brand's own domain, marketing / partnerships / press first, no HR, security, privacy or investor inboxes, MX
checked, deduped against every list in results/. Store own labels and multinationals are skipped.
Research only: nothing is sent or submitted.
"""
import argparse
import collections
import concurrent.futures as cf
import csv
import datetime
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import gtm_hooks as gh  # noqa: E402
import uk_brands as ub  # noqa: E402
import uk_off  # noqa: E402
from londonfood import emails, validate  # noqa: E402

OFF_TSV = os.path.join(gh.CACHE, "off_intl.tsv")
DONE = os.path.join(gh.CACHE, "off_done.jsonl")
PENDING = os.path.join(gh.CACHE, "off_pending.jsonl")
CC = {"United States": "US", "Canada": "CA", "Australia": "AU", "Ireland": "IE", "New Zealand": "NZ"}
GIANT_US = re.compile(
    r"^(wawa|sprouts|market basket|marketside|harris teeter|walmart|sheetz|weis|farm boy|roundy|ahold|spartan|"
    r"albertsons|vons|ralphs|fred meyer|king soopers|smith'?s|dillons|qfc|food 4 less|winn-?dixie|bi-?lo|"
    r"giant eagle|tops|price chopper|market 32|schnucks|dierbergs|raley|save mart|stater bros|7-?eleven|"
    r"circle k|casey|quiktrip|speedway|cvs|walgreens|rite aid|dollar general|family dollar|target|"
    r"great value|kroger|kirkland|trader joe|365|whole foods|good ?& ?gather|market pantry|publix|h-?e-?b|"
    r"signature select|safeway|meijer|food lion|wegmans|hannaford|giant|stop ?& ?shop|shoprite|winco|hy-?vee|"
    r"simple truth|private selection|o organics|lucerne|member'?s mark|sam'?s choice|equate|up ?& ?up|"
    r"general mills|kraft|pepsico|frito|lay'?s|tyson|conagra|campbell|hershey|smucker|hormel|post|kellogg|"
    r"nabisco|keebler|betty crocker|pillsbury|oscar mayer|jell-?o|starbucks|dunkin|folgers|maxwell|"
    r"woolworths|coles|countdown|pak ?n ?save|dunnes|tesco|loblaw|no name|president'?s choice|compliments|"
    r"great value|iga|metro|sobeys|selection|irresistibles|food basics|"
    r"best choice|clover valley|food club|essential everyday|western family|our family|shurfine|"
    r"nature'?s promise|wholesome pantry|full circle|happy belly|amazon)\b", re.I)


NOT_BRAND = re.compile(r"pharma|hotel|resort|\binn\b|bed ?(and|&) ?breakfast|\bb&b\b|recipes? (site|magazine)|"
                       r"magazine|news\b|clinic|dental|vet(erinary)?\b|law firm|insurance|real estate", re.I)


def brands():
    c, show, ctry = collections.Counter(), {}, collections.defaultdict(collections.Counter)
    with open(OFF_TSV) as fh:
        for row in csv.DictReader(fh, delimiter="\t"):
            b = (row.get("brands") or "").split(",")[0].strip()
            if len(b) < 3 or uk_off.GIANT.search(b) or GIANT_US.search(b):
                continue
            k = re.sub(r"[^a-z0-9]", "", b.lower())
            if len(k) < 4:
                continue
            c[k] += 1
            show.setdefault(k, b)
            for name, code in CC.items():
                if name in (row.get("countries_en") or ""):
                    ctry[k][code] += 1
    out = [(show[k], n, ctry[k].most_common(1)[0][0]) for k, n in c.most_common() if ctry[k]]
    # independent brands first: a few to a few hundred products; one-product names (often typos) last
    return sorted(out, key=lambda x: (x[1] > 300, x[1] == 1, -x[1]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-minutes", type=float, default=100)
    ap.add_argument("--round-size", type=int, default=100)
    ap.add_argument("--workers", type=int, default=16)
    a = ap.parse_args()
    # Retired 2026-12-30 (robots audit): openfoodfacts.org and static.openfoodfacts.org robots.txt disallow / for
    # ClaudeBot and anthropic-ai (the export path included), so the export is not used. Rows kept (4570).
    gh.log("OFF brands route: retired 2026-12-30 (robots.txt disallows ClaudeBot and anthropic-ai)")
    return
    t0 = time.time()
    if not os.path.exists(OFF_TSV):
        gh.log("OFF brands route: export not ready yet")
        return
    mx = validate.MXChecker(os.path.join(ub.CACHE, "mx.jsonl"))
    em_known, dom_known = gh.known()
    done = {json.loads(l)["key"] for l in open(DONE)} if os.path.exists(DONE) else set()
    allb = brands()
    todo = [x for x in allb if re.sub(r"[^a-z0-9]", "", x[0].lower()) not in done]
    gh.log(f"OFF brands route: {len(allb)} brands listed; {len(todo)} to look up")
    batch = [json.loads(l) for l in open(PENDING)] if os.path.exists(PENDING) else []

    def work(item):
        b, _, cc = item
        name = b.title() if b.isupper() or b.islower() else b
        site = gh.find_site(name, cc)
        if site and gh.lookalike(name, site):
            site = None
        if site and not gh.food_site(site, name):
            site = None
        if not site or ub.domain(site) in dom_known or gh.GOV.search(name + " " + site):
            return name, cc, site, None
        return name, cc, site, ub.crawl(site)

    found = 0
    with cf.ThreadPoolExecutor(a.workers) as ex:
        it = iter(todo)
        futs = [ex.submit(work, m) for m in [next(it, None) for _ in range(a.workers * 3)] if m]
        while futs:
            name, cc, site, rec = futs.pop(0).result()
            if time.time() - t0 < a.max_minutes * 60:
                nxt = next(it, None)
                if nxt:
                    futs.append(ex.submit(work, nxt))
            with open(DONE, "a") as fh:
                fh.write(json.dumps({"key": re.sub(r"[^a-z0-9]", "", name.lower()), "site": site}) + "\n")
            if not rec or rec["status"] != "ok" or ub.domain(rec["final"]) != ub.domain(site):
                continue
            root = ub.domain(site)
            tld = root.rsplit(".", 1)[-1]
            if len(tld) == 2 and tld not in ("uk", "ca", "au", "ie", "nz", "us", "co", "io", "me"):
                continue  # another country's domain (.gr, .nl, ...)
            if NOT_BRAND.search(rec.get("title") or "") or NOT_BRAND.search(name):
                continue
            src = {}
            for e, purl in rec["found"]:
                src.setdefault(emails.clean(e) or "", purl)
            good = [e for e in src if e and (e.split("@")[1] == root or e.split("@")[1].endswith("." + root))
                    and not emails.NO_OUTREACH.search(e) and not gh.HR.search(e) and e not in em_known]
            good = [e for e in good if not re.match(r"(stay|bookings?|reservations?|rooms)@", e)]
            good = [e for e in sorted(dict.fromkeys(good), key=ub.rank) if mx.check(e) == "valid"]
            if not good:
                continue
            em_known.update(good)
            dom_known.add(root)
            batch.append({"name": name, "email": good[0], "website": re.sub(r":(443|80)(?=/|$)", "", rec["final"]), "city": "", "country": cc,
                          "category": "food and beverage brand", "contact_name": "", "role": "", "hook": "",
                          "source": src.get(good[0], rec["final"]), "instagram": "", "kind": "brand",
                          "hook_url": "", "found_via": "Open Food Facts product brand; site found from the brand name "
                                                     "(title match, food words); email on the brand's own site",
                          "mx": "ok", "verified_date": datetime.date.today().isoformat()})
            found += 1
            with open(PENDING, "a") as fh:
                fh.write(json.dumps(batch[-1]) + "\n")
            if len(batch) >= a.round_size:
                gh.write_round(batch, "food and drink brands (Open Food Facts)")
                batch = []
                open(PENDING, "w").close()
    if batch:
        gh.write_round(batch, "food and drink brands (Open Food Facts)")
        open(PENDING, "w").close()
    gh.log(f"OFF brands route: +{found} contacts this run")


if __name__ == "__main__":
    main()
