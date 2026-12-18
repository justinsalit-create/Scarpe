"""UK brand lane, route 4: Web Data Commons schema.org extractions (open research data built from Common Crawl).

Web Data Commons publishes the schema.org markup found on the web, split by class (LocalBusiness, Organization,
Product, Restaurant) into gzipped N-Quads part files, with a lookup of which part holds which domain. A site's
own markup often carries "email". For each part that holds .uk domains: stream it, keep schema.org email values
on pages of .uk sites whose domain has a food, drink or lifestyle word, where the email is on the site's own
domain (or free-mail). Then the live homepage must load and read as a food, drink or lifestyle business, and
the email must pass MX. Same dedupe and round files as the other UK routes.
"""
import argparse
import csv
import datetime
import gzip
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
from londonfood import emails, http, validate  # noqa: E402
import uk_brands as ub  # noqa: E402
import uk_cc  # noqa: E402

ROOT = "https://data.dws.informatik.uni-mannheim.de/structureddata/{}/quads/classspecific/"
BASE = ROOT.format("2024-12")
CLASSES = ["LocalBusiness", "Restaurant", "Organization", "Product"]
DIR = os.path.join(ub.CACHE, "wdc")
DONE = os.path.join(DIR, "done.json")
HOST_RX = re.compile(uk_cc.HOST_WORDS)
QUAD = re.compile(r'^\S+ <http://schema\.org/email> "(?:mailto:)?([^"]+)"\S* <([^>]+)>')


def parts(cls):
    path = os.path.join(DIR, f"{cls}_lookup.csv")
    if not os.path.exists(path):
        os.makedirs(DIR, exist_ok=True)
        urllib.request.urlretrieve(BASE + f"{cls}/{cls}_lookup.csv", path)
    want = {}
    for r in csv.DictReader(open(path)):
        if r["tld"] == "uk" and HOST_RX.search(r["pld"]) and not uk_cc.NOT_HOST.search(r["pld"]):
            want.setdefault(r["file_lookup"], set()).add(r["pld"])
    return want


def stream(cls, part, plds):
    """{domain: (email set, page url)} for food-word .uk domains in one part file."""
    out = {}
    req = urllib.request.Request(BASE + f"{cls}/{part}")
    with urllib.request.urlopen(req, timeout=600) as r:
        with gzip.GzipFile(fileobj=r) as g:
            for raw in g:
                if b"schema.org/email" not in raw:
                    continue
                m = QUAD.match(raw.decode("utf-8", "replace"))
                if not m:
                    continue
                d = ub.domain(m.group(2))
                reg = next((p for p in plds if d == p or d.endswith("." + p)), None)
                if not reg:
                    continue
                e, page = m.group(1).strip().lower(), m.group(2)
                out.setdefault(reg, (set(), page))[0].add(e)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-minutes", type=float, default=100)
    ap.add_argument("--round-size", type=int, default=150)
    ap.add_argument("--release", default="2024-12", help="WDC release, e.g. 2023-12 or 2022-12")
    a = ap.parse_args()
    global BASE, DIR, DONE
    if a.release != "2024-12":  # older releases: own lookup files and done list
        BASE = ROOT.format(a.release)
        DIR = os.path.join(ub.CACHE, f"wdc_{a.release}")
        DONE = os.path.join(DIR, "done.json")
        os.makedirs(DIR, exist_ok=True)
    t0 = time.time()
    mx = validate.MXChecker(os.path.join(ub.CACHE, "mx.jsonl"))
    em_known, dom_known = ub.known()
    done = json.load(open(DONE)) if os.path.exists(DONE) else []
    pending = os.path.join(ub.CACHE, "wdc_pending.jsonl" if a.release == "2024-12" else f"wdc_{a.release}_pending.jsonl")
    batch = [json.loads(l) for l in open(pending)] if os.path.exists(pending) else []
    for cls in CLASSES:
        want = parts(cls)
        ub.log(f"WDC {cls}: {len(want)} parts with food-word .uk domains ({sum(len(v) for v in want.values())} domains)")
        for part, plds in sorted(want.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            key = f"{cls}/{part}"
            if key in done:
                continue
            if time.time() - t0 > a.max_minutes * 60:
                ub.log("WDC: time limit")
                if batch:
                    ub.write_round(batch, "Web Data Commons")
                    open(pending, "w").close()
                return
            plds = {p for p in plds if p not in dom_known}
            try:
                hits = stream(cls, part, plds) if plds else {}
            except Exception as e:  # noqa: BLE001
                ub.log(f"WDC {key} failed ({e}); will retry next run")
                continue
            found = 0
            for dom, (ems, page) in hits.items():
                good = [e for e in emails.valid_emails(list(ems), [f"https://{dom}"])
                        if not emails.NO_OUTREACH.search(e) and e not in em_known]
                good = sorted(dict.fromkeys(good), key=ub.rank)
                good = [e for e in good if mx.check(e) == "valid"]
                if not good:
                    continue
                try:
                    final, home = http.get(f"https://{dom}/", timeout=15)
                except Exception:  # noqa: BLE001
                    continue
                text = emails.visible_text(home)
                if emails.site_status(home) != "ok" or len({m.lower() for m in uk_cc.FOOD_PAGE.findall(text[:100_000])}) < 5:
                    continue
                t = uk_cc.NAME_RX.search(home)
                name = re.split(r"\s+[|\-–:]\s+", re.sub(r"\s+", " ", t.group(1)).strip())[0][:80] if t else dom
                if name.lower() in ("home", "homepage", "welcome", ""):
                    name = dom
                pc = re.search(r"\b[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}\b", text)
                em_known.update(good)
                dom_known.add(dom)
                site = urllib.parse.urlunparse(urllib.parse.urlparse(final)._replace(query="", fragment=""))
                batch.append({"brand": name, "website": site, "email": good[0], "other_emails": "; ".join(good[1:4]),
                              "category": uk_cc.category(dom + " " + name), "city": "", "region": "", "country": "UK",
                              "postcode": pc.group(0) if pc else "", "phone": "", "source_url": page,
                              "found_via": f"Web Data Commons schema.org {cls} email", "mx": "ok",
                              "verified_date": datetime.date.today().isoformat()})
                found += 1
                with open(pending, "a") as fh:
                    fh.write(json.dumps(batch[-1]) + "\n")
                if len(batch) >= a.round_size:
                    ub.write_round(batch, "Web Data Commons")
                    batch = []
                    open(pending, "w").close()
            done.append(key)
            json.dump(done, open(DONE, "w"))
            ub.log(f"WDC {key}: {len(plds)} candidate domains, {len(hits)} with an email, +{found} brands")
    if batch:
        ub.write_round(batch, "Web Data Commons")
        open(pending, "w").close()


if __name__ == "__main__":
    main()
