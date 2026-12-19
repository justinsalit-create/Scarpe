"""UK brand lane route: food and drink trade mark owners from the UK Intellectual Property Office open data.

The IPO's trade mark data release (Open Government Licence; https://www.gov.uk/government/publications/
ipo-trade-mark-data-release) lists every UK application with mark text, owner name, owner postcode area and the
Nice classes. Kept: registered marks filed since 2013 by UK owners in classes 29 (meat, fish, dairy, preserves),
30 (bakery, confectionery, coffee, tea, sauces, spices), 32 (beer, soft drinks) and 33 (wine, spirits, cider).
Owners spread over many classes (retail chains, garden centres) are skipped.

For each owner the brand site is found from the mark and the company name (domain candidates such as
mark.co.uk, companyname.com). A site is kept only when its domain carries the mark or company name and its own
pages show the owner's company name (for a company) or a full postcode in the owner's postcode area (for an
individual). Emails only from that site, MX-checked; same dedupe, food-only check and round files as the
other UK routes. Nothing is guessed.
"""
import argparse
import concurrent.futures as cf
import csv
import datetime
import io
import json
import os
import re
import sys
import time
import urllib.request
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import gtm_ttb  # noqa: E402  (as-completed helper)
import gtm_wdc  # noqa: E402  (page summary, non-food page words)
import uk_brands as ub  # noqa: E402
import uk_cc  # noqa: E402
from londonfood import discover, emails, http, validate  # noqa: E402

ZIP_URL = "https://assets.publishing.service.gov.uk/media/5a82e5f4e5274a2e87dc387d/opendatadomestic.zip"
MARKS = os.path.join(ub.CACHE, "ipo_food_marks.csv")
MARKS_OLD = os.path.join(ub.CACHE, "ipo_food_marks_1995_2012.csv")  # older registered marks, second pass
DONE = os.path.join(ub.CACHE, "ipo_done.jsonl")
PENDING = os.path.join(ub.CACHE, "ipo_pending.jsonl")
FOOD_CLASSES = ("29", "30", "32", "33")
COMPANY = re.compile(r"\b(limited|ltd|llp|plc|company|co\.?|cic)\b\.?", re.I)
NOT_BRAND = re.compile(r"films?\b|\btv\b|television|sourcing|trading|ventures|enterprises|consult|media|"
                       r"restaurant|ramen|bar\b|reservations|wine merchants?|merchants|wholesale|cash (and|&) carry|"
                       r"supermarket|pharma|cosmetic|clothing|property|estates?\b|investments?|software|marketing|logistics|"
                       r"same ?day|courier|freight|garden cent|equipment|pest|creative|refrigerat|candles?|"
                       r"bazaar|junkies|interiors?|furniture|tableware|party|gifts?\b|fashion|london club|vape|e-?liquid|dispensary|supplements?|nutrition\b|\bmarket\b|vitamins?|analytical|laborator|pizza|takeaway", re.I)
STRIP = re.compile(r"\b(limited|ltd|llp|plc|the|uk|group|holdings|trading|international|\(.*?\))\b\.?", re.I)


def build_marks(path=MARKS, lo=2013, hi=9999):
    """Food-class marks from the IPO release (UTF-16, pipe-separated, 0/1 class flags)."""
    with urllib.request.urlopen(urllib.request.Request(ZIP_URL, headers={"User-Agent": "foodcontacts-research/1.0"}),
                                timeout=600) as r:
        z = zipfile.ZipFile(io.BytesIO(r.read()))
    f = io.TextIOWrapper(z.open(z.namelist()[0]), encoding="utf-16", errors="replace", newline="")
    hdr = [h.strip() for h in f.readline().split("|")]
    ix = {h: i for i, h in enumerate(hdr)}
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["mark", "owner", "postcode", "region", "filed", "classes", "nclasses"])
        for line in f:
            p = line.rstrip("\r\n").split("|")
            if len(p) < len(hdr):
                continue
            g = lambda k: p[ix[k]].strip()  # noqa: E731
            allc = [k[5:] for k in hdr if k.startswith("Class") and g(k) == "1"]
            cls = [c for c in allc if c in FOOD_CLASSES]
            m = re.search(r"(\d{4})", g("Filed"))
            if cls and g("Country") == "United Kingdom" and g("Status") == "Registered" and m and lo <= int(m.group(1)) <= hi:
                w.writerow([g("Mark Text"), g("Name"), g("Postcode"), g("Region"), g("Filed"), " ".join(cls), len(allc)])


def owners(path=MARKS):
    if not os.path.exists(path):
        build_marks(path, *((1995, 2012) if path == MARKS_OLD else (2013, 9999)))
    by = {}
    for r in csv.DictReader(open(path)):
        if int(r["nclasses"] or 0) > 8 or not r["owner"]:
            continue
        o = by.setdefault(r["owner"].strip(), {"owner": r["owner"].strip(), "postcode": r["postcode"].strip(),
                                               "marks": [], "classes": set()})
        if r["mark"] and len(o["marks"]) < 4:
            o["marks"].append(r["mark"].strip())
        o["classes"].update(r["classes"].split())
    return list(by.values())


def core(name):
    name = re.sub(r"\(.*?\)", " ", name)
    return re.sub(r"\s+", " ", STRIP.sub(" ", name)).strip(" ,.-&")


def candidates(o):
    out = []
    names = [core(o["owner"])] if COMPANY.search(o["owner"]) else []
    names += [m for m in o["marks"] if 3 <= len(discover.slug(m)) <= 30]
    if NOT_BRAND.search(o["owner"]):
        return []
    for n in names:
        for d in discover.candidates(n, ""):
            if d not in out:
                out.append(d)
    return out[:24]


def owner_on_page(text, o):
    """Company owner: its name (without Ltd etc.) on the page. Individual: a full postcode in their area."""
    flat = discover.slug(text)
    if not re.search(r"\b[A-Z]{1,2}\d[A-Z\d]?\s?\d[A-Z]{2}\b|\+44|United Kingdom|\bEngland\b|\bScotland\b|\bWales\b",
                     text):
        return False  # no UK address or phone on the page
    if COMPANY.search(o["owner"]):
        c = discover.slug(core(o["owner"]))  # "Mud Foods Ltd" / "Mud Foods Limited" as printed in a footer
        return len(c) >= 5 and bool(re.search(c + r"(uk)?(ltd|limited|plc|llp)", flat))
    area = re.escape(o["postcode"].upper())
    return bool(area) and bool(re.search(rf"\b{area}\s?\d[A-Z]{{2}}\b", text.upper()))


def domain_ok(site, o):
    label = re.sub(r"[^a-z0-9]", "", ub.domain(site).split(".")[0].lower())
    keys = [discover.slug(core(o["owner"]))] + [discover.slug(m) for m in o["marks"]]
    words = [w for n in [core(o["owner"])] + o["marks"] for w in re.findall(r"[a-z0-9]+", n.lower())
             if len(w) >= 4 and w not in discover.GENERIC]
    return any(k and (k in label or label in k) for k in keys if len(k) >= 4) or any(w in label for w in words)


FOOD_WORD = re.compile(r"\b(food|foods|drinks?|recipes?|ingredients?|chocolates?|coffee|beers?|ales?|gin|whisky|"
                       r"wines?|ciders?|bakery|cakes?|cheeses?|honey|sauces?|spices?|snacks?|tea|teas|brewery|"
                       r"distillery|roasters?|deli|butcher|flavou?rs?|tasty|delicious|vegan|gluten|organic|"
                       r"juices?|meat|bread|biscuits?|fudge|jams?|chutney|preserves?|oils?|nuts|crisps|vineyard)\b",
                       re.I)


FOOD_DOMAIN = re.compile(r"whisk|rum|coffee|kaffe|vanilla|ingredient|vine|brew|gin|tea|food|bak|choc|spice|cider|"
                         r"wine|distil|cheese|honey|sauce|snack|juice|drink|kitchen|pantry|deli|butcher|bread|cake",
                         re.I)


def food_site(text, label=""):
    """The homepage has to read as food or drink: three distinct food words, or a food word in the
    domain plus one on the page (script-heavy shops show little text)."""
    n = len({m.lower() for m in FOOD_WORD.findall(text[:60_000])})
    return n >= 3 or (n >= 1 and bool(FOOD_DOMAIN.search(label)))


def find(o, dns):
    for d in candidates(o):
        if not dns.exists(d):
            continue
        for url in (f"https://{d}/", f"https://www.{d}/"):
            try:
                final, page = http.get(url, timeout=12)
                break
            except Exception:  # noqa: BLE001
                continue
        else:
            continue
        if emails.is_aggregator(final) or not domain_ok(final, o) or NOT_BRAND.search(
                (re.search(r"<title[^>]*>(.*?)</title>", page, re.S | re.I) or re.match("()", "")).group(1)):
            continue
        summ = gtm_wdc.page_summary(page)
        if gtm_wdc.NOT_FOOD_PAGE.search(summ) or not food_site(
                summ + " " + emails.visible_text(page), ub.domain(final).split(".")[0]):
            continue
        pages = [page]
        for link in emails.contact_links(page, final, limit=3):
            try:
                pages.append(http.get(link, timeout=12)[1])
            except Exception:  # noqa: BLE001
                continue
        if any(owner_on_page(emails.visible_text(p) + " " + p, o) for p in pages):
            return final
    return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-minutes", type=float, default=100)
    ap.add_argument("--round-size", type=int, default=150)
    ap.add_argument("--workers", type=int, default=32)
    ap.add_argument("--old", action="store_true", help="marks filed 1995-2012 instead of 2013 on")
    a = ap.parse_args()
    discover.configure(tlds=[".co.uk", ".com", ".uk"], country_code="44", city_word="", postcode_needs_name=False)
    t0 = time.time()
    allo = owners(MARKS_OLD if a.old else MARKS)
    done = {json.loads(line)["o"] for line in open(DONE)} if os.path.exists(DONE) else set()
    todo = [o for o in allo if o["owner"] not in done]
    ub.log(f"IPO trade mark route: {len(allo)} food and drink mark owners, {len(todo)} still to check")
    dns = discover.DNS()
    mx = validate.MXChecker(os.path.join(ub.CACHE, "mx.jsonl"))
    em_known, dom_known = ub.known()
    batch = [json.loads(line) for line in open(PENDING)] if os.path.exists(PENDING) else []
    for r in batch:
        em_known.add(r["email"])
        dom_known.add(ub.domain(r["website"]))
    stats = {"checked": 0, "site": 0, "new": 0}

    def work(o):
        site = find(o, dns)
        return o, site, (ub.crawl(site) if site else None)

    with cf.ThreadPoolExecutor(a.workers) as ex:
        for o, site, rec in gtm_ttb.completed(ex, work, todo, a.workers * 3, t0 + a.max_minutes * 60):
            with open(DONE, "a") as fh:
                fh.write(json.dumps({"o": o["owner"], "site": site}) + "\n")
            stats["checked"] += 1
            if stats["checked"] % 500 == 0:
                ub.log(f"IPO: {stats}")
            if not site or not rec or rec["status"] != "ok":
                continue
            stats["site"] += 1
            d = ub.domain(rec["final"])
            if d in dom_known:
                continue
            src = {}
            for e, purl in rec["found"]:
                src.setdefault(emails.clean(e) or "", purl)
            good = [e for e in src if e and (e.split("@")[1] == d or e.split("@")[1].endswith("." + d))
                    and not emails.NO_OUTREACH.search(e) and e not in em_known]
            good = [e for e in sorted(dict.fromkeys(good), key=ub.rank) if mx.check(e) == "valid"]
            if not good:
                continue
            em_known.update(good)
            dom_known.add(d)
            stats["new"] += 1
            name = o["marks"][0] if not COMPANY.search(o["owner"]) and o["marks"] else core(o["owner"])
            if name.isupper() or name.islower():
                name = name.title()
            batch.append({"brand": name, "website": rec["final"].split("?")[0].split("#")[0], "email": good[0],
                          "other_emails": "; ".join(good[1:4]),
                          "category": uk_cc.category(d + " " + " ".join(o["marks"]) + " " + o["owner"]),
                          "city": "", "region": "", "country": "UK", "postcode": o["postcode"], "phone": "",
                          "source_url": src.get(good[0], rec["final"]),
                          "found_via": f"UK IPO trade mark register (owner {o['owner']}, classes "
                                       f"{' '.join(sorted(o['classes']))}); site shows the owner",
                          "mx": "ok", "verified_date": datetime.date.today().isoformat()})
            with open(PENDING, "a") as fh:
                fh.write(json.dumps(batch[-1]) + "\n")
            if len(batch) >= a.round_size:
                ub.write_round(batch, "UK IPO trade marks")
                batch = []
                open(PENDING, "w").close()
    if batch:
        ub.write_round(batch, "UK IPO trade marks")
        open(PENDING, "w").close()
    ub.log(f"IPO run done: {stats}")


if __name__ == "__main__":
    main()
