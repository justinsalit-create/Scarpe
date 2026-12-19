"""Auto-GTM route 8: Web Data Commons schema.org extractions (open research data built from Common Crawl) for
food and drink brands in Australia, New Zealand, Ireland and Canada.

Same method as the UK lane's route (uk_wdc.py): stream the WDC part files that hold food-word .au / .nz / .ie /
.ca domains, keep schema.org "email" values published in a site's own markup, then require the live homepage to
read as a food or drink brand (strict food-site check, no restaurants, cafes or bars) and the email to pass MX.
Organization, LocalBusiness and Product classes are read; restaurants, cafes, bars and hotels are dropped.
"""
import argparse
import datetime
import json
import os
import re
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import gtm_hooks as gh  # noqa: E402
import uk_brands as ub  # noqa: E402
import uk_cc  # noqa: E402
import uk_wdc  # noqa: E402
from londonfood import emails, http, validate  # noqa: E402

TLD_COUNTRY = {"au": "AU", "nz": "NZ", "ie": "IE", "ca": "CA"}
CLASSES = ["Organization", "LocalBusiness", "Product"]
DIR = os.path.join(gh.CACHE, "wdc")
DONE = os.path.join(DIR, "done.json")
PENDING = os.path.join(gh.CACHE, "wdc_pending.jsonl")
VENUE = re.compile(r"\b(restaurant|cafe|café|bistro|bar & grill|pub\b|hotel|motel|book a table|reservations?|"
                   r"takeaway|pizzeria|wedding venue|accommodation)\b", re.I)
CAT = [("coffee roaster", r"coffee|roast"), ("chocolate maker", r"choc|cocoa|confection|candy|lolly|fudge"),
       ("brewery", r"brew|beer|ale\b"), ("distillery", r"distill|gin\b|whisk|vodka|rum\b|spirit"),
       ("winery", r"wine|vineyard|winery|estate"), ("cidery", r"cider"), ("tea brand", r"\btea"),
       ("food maker", r".")]


def parts(cls):
    path = os.path.join(uk_wdc.DIR, f"{cls}_lookup.csv")  # same lookup files as the UK route
    if not os.path.exists(path):
        os.makedirs(uk_wdc.DIR, exist_ok=True)
        import urllib.request
        urllib.request.urlretrieve(uk_wdc.BASE + f"{cls}/{cls}_lookup.csv", path)
    import csv
    want = {}
    for r in csv.DictReader(open(path)):
        if r["tld"] in TLD_COUNTRY and uk_wdc.HOST_RX.search(r["pld"]) and not uk_cc.NOT_HOST.search(r["pld"]):
            want.setdefault(r["file_lookup"], set()).add(r["pld"])
    return want


def crawl_domains(a):
    """Second mode: the WDC lookups list every food-word AU/NZ/IE/CA domain that publishes schema.org Product or
    Organization markup (online shops and brand sites). Crawl each site for an email on its own domain."""
    import concurrent.futures as cf
    done_path = os.path.join(DIR, "domains_done.jsonl")
    pend = os.path.join(gh.CACHE, "wdc_domains_pending.jsonl")
    t0 = time.time()
    mx = validate.MXChecker(os.path.join(ub.CACHE, "mx.jsonl"))
    em_known, dom_known = gh.known()
    done = {json.loads(line)["d"] for line in open(done_path)} if os.path.exists(done_path) else set()
    todo, seen = [], set()
    for cls in ("Product", "Organization", "LocalBusiness"):
        for plds in parts(cls).values():
            for d in sorted(plds):
                if d in seen or d in done or d in dom_known or ub.SKIP_HOST.search(d):
                    continue
                seen.add(d)
                todo.append((d, cls))
    gh.log(f"WDC domains route: {len(todo)} food-word AU/NZ/IE/CA sites to check ({len(done)} already checked)")
    batch = [json.loads(line) for line in open(pend)] if os.path.exists(pend) else []

    def work(item):
        return item, ub.crawl(f"https://{item[0]}/")

    with cf.ThreadPoolExecutor(16) as ex:
        it = iter(todo)
        futs = [ex.submit(work, x) for x, _ in zip(it, range(64))]
        while futs:
            (d, cls), rec = futs.pop(0).result()
            if time.time() - t0 < a.max_minutes * 60:
                nxt = next(it, None)
                if nxt:
                    futs.append(ex.submit(work, nxt))
            with open(done_path, "a") as fh:
                fh.write(json.dumps({"d": d, "s": rec["status"]}) + "\n")
            if rec["status"] != "ok" or ub.domain(rec["final"]) != d:
                continue
            title = rec.get("title") or ""
            name = re.split(r"\s+[|\-–:]\s+", title)[0][:80].strip() if title else ""
            if name.lower() in ("home", "homepage", "welcome", "shop", "home page", ""):
                name = d.split(".")[0].replace("-", " ").title()
            if VENUE.search(title) or gh.NON_FOOD.search(title + " " + name):
                continue
            src = {}
            for e, purl in rec["found"]:
                src.setdefault(emails.clean(e) or "", purl)
            good = [e for e in src if e and (e.split("@")[1] == d or e.split("@")[1].endswith("." + d))
                    and not emails.NO_OUTREACH.search(e) and not gh.HR.search(e) and e not in em_known
                    and not gh.PLACEHOLDER.search(e)]
            good = [e for e in sorted(dict.fromkeys(good), key=ub.rank) if mx.check(e) == "valid"]
            if not good or not gh.food_site(rec["final"], name):
                continue
            em_known.update(good)
            dom_known.add(d)
            cat = next(c for c, rx in CAT if re.search(rx, (d + " " + title).lower()))
            batch.append({"name": name, "email": good[0], "website": rec["final"].split("?")[0].split("#")[0],
                          "city": "", "country": TLD_COUNTRY[d.rsplit(".", 1)[-1]], "category": cat,
                          "contact_name": "", "role": "", "hook": "", "source": src.get(good[0], rec["final"]),
                          "instagram": "", "kind": "brand", "hook_url": "",
                          "found_via": f"Web Data Commons {cls} site list (schema.org markup); email on the brand's own site",
                          "mx": "ok", "verified_date": datetime.date.today().isoformat()})
            with open(pend, "a") as fh:
                fh.write(json.dumps(batch[-1]) + "\n")
            if len(batch) >= a.round_size:
                gh.write_round(batch, "food and drink brands (Web Data Commons sites)")
                batch = []
                open(pend, "w").close()
    if batch:
        gh.write_round(batch, "food and drink brands (Web Data Commons sites)")
        open(pend, "w").close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-minutes", type=float, default=100)
    ap.add_argument("--round-size", type=int, default=100)
    ap.add_argument("--domains", action="store_true", help="crawl the listed sites instead of streaming markup")
    a = ap.parse_args()
    if a.domains:
        return crawl_domains(a)
    os.makedirs(DIR, exist_ok=True)
    t0 = time.time()
    mx = validate.MXChecker(os.path.join(ub.CACHE, "mx.jsonl"))
    em_known, dom_known = gh.known()
    done = json.load(open(DONE)) if os.path.exists(DONE) else []
    batch = [json.loads(line) for line in open(PENDING)] if os.path.exists(PENDING) else []
    for cls in CLASSES:
        want = parts(cls)
        gh.log(f"WDC {cls}: {len(want)} parts with food-word AU/NZ/IE/CA domains "
               f"({sum(len(v) for v in want.values())} domains)")
        for part, plds in sorted(want.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            key = f"{cls}/{part}"
            if key in done:
                continue
            if time.time() - t0 > a.max_minutes * 60:
                gh.log("WDC: time limit")
                if batch:
                    gh.write_round(batch, "food and drink brands (Web Data Commons)")
                    open(PENDING, "w").close()
                return
            plds = {p for p in plds if p not in dom_known}
            try:
                hits = uk_wdc.stream(cls, part, plds) if plds else {}
            except Exception as e:  # noqa: BLE001
                gh.log(f"WDC {key} failed ({e}); will retry next run")
                continue
            found = 0
            for dom, (ems, page) in hits.items():
                good = [e for e in emails.valid_emails(list(ems), [f"https://{dom}"])
                        if not emails.NO_OUTREACH.search(e) and not gh.HR.search(e) and e not in em_known
                        and not gh.PLACEHOLDER.search(e) and (e.split("@")[1] == dom or e.split("@")[1].endswith("." + dom))]
                good = [e for e in sorted(dict.fromkeys(good), key=ub.rank) if mx.check(e) == "valid"]
                if not good:
                    continue
                try:
                    final, home = http.get(f"https://{dom}/", timeout=15)
                except Exception:  # noqa: BLE001
                    continue
                if emails.site_status(home) != "ok" or ub.domain(final) != dom:
                    continue
                t = uk_cc.NAME_RX.search(home)
                title = re.sub(r"\s+", " ", t.group(1)).strip() if t else ""
                name = re.split(r"\s+[|\-–:]\s+", title)[0][:80] if title else ""
                if name.lower() in ("home", "homepage", "welcome", "shop", ""):
                    name = dom.split(".")[0].replace("-", " ").title()
                if VENUE.search(title) or not gh.food_site(final, name) or gh.NON_FOOD.search(title):
                    continue
                cc = TLD_COUNTRY[dom.rsplit(".", 1)[-1]]
                em_known.update(good)
                dom_known.add(dom)
                site = urllib.parse.urlunparse(urllib.parse.urlparse(final)._replace(query="", fragment=""))
                cat = next(c for c, rx in CAT if re.search(rx, (dom + " " + title).lower()))
                batch.append({"name": name, "email": good[0], "website": site, "city": "", "country": cc,
                              "category": cat, "contact_name": "", "role": "", "hook": "", "source": page,
                              "instagram": "", "kind": "brand", "hook_url": "",
                              "found_via": f"Web Data Commons schema.org {cls} email (site's own markup)",
                              "mx": "ok", "verified_date": datetime.date.today().isoformat()})
                found += 1
                with open(PENDING, "a") as fh:
                    fh.write(json.dumps(batch[-1]) + "\n")
                if len(batch) >= a.round_size:
                    gh.write_round(batch, "food and drink brands (Web Data Commons)")
                    batch = []
                    open(PENDING, "w").close()
            done.append(key)
            json.dump(done, open(DONE, "w"))
            gh.log(f"WDC {key}: {len(plds)} candidate domains, {len(hits)} with an email, +{found} brands")
    if batch:
        gh.write_round(batch, "food and drink brands (Web Data Commons)")
        open(PENDING, "w").close()


if __name__ == "__main__":
    main()
