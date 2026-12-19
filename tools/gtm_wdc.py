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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-minutes", type=float, default=100)
    ap.add_argument("--round-size", type=int, default=100)
    a = ap.parse_args()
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
