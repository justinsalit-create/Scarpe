"""Auto-GTM route 9: US wine and spirits producers from the TTB's public permittee lists.

The Alcohol and Tobacco Tax and Trade Bureau publishes, under FOIA and updated weekly, the lists of permitted
wine producers and blenders and of distilled spirits producers and bottlers, with operating name and premises
address (https://www.ttb.gov/public-information/foia/list-of-permittees). No websites or emails are in the
lists. For each producer the brand site is found by name (domain candidates such as name.com,
namewinery.com, namedistillery.com) and only kept when the site itself shows the producer's ZIP code and a
word of its name. The verified site is then crawled for an email on its own domain, which must pass MX.
Nothing is guessed: an email is only ever one the site publishes.

Producers inside the Columbus 1-hour ring (Ohio ZIP 430xx-433xx, 437xx, 456xx) are also logged to
~/.foodcontacts-cache/columbus/ttb_ohio.jsonl for the Columbus lane.
"""
import argparse
import concurrent.futures as cf
import csv
import datetime
import json
import os
import re
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import gtm_hooks as gh  # noqa: E402
import uk_brands as ub  # noqa: E402
from londonfood import discover, emails, validate  # noqa: E402

BASE = "https://www.ttb.gov/system/files/2025-04/"
LISTS = {"winery": "FRL_Wine_Producer_and_Blender_Permit_List.csv",
         "distillery": "FRL_Spirits_Producers_and_Bottlers_List.csv"}
DIR = os.path.join(gh.CACHE, "ttb")
UA = "foodcontacts-research/1.0"
CORP = re.compile(r",?\s*\b(l\.?l\.?c|inc|incorporated|corp|corporation|co|company|ltd|l\.?p|lllp|pllc|dba|"
                  r"limited|the)\b\.?", re.I)
INDUSTRY = re.compile(r"\b(winery|wineries|wines?|vineyards?|cellars?|estates?|distillery|distilling|"
                      r"distillers?|spirits|meadery|cidery|brewing)\b", re.I)
EXTRA = {"winery": ("winery", "wines", "vineyards", "vineyard", "cellars", "wine"),
         "distillery": ("distillery", "distilling", "spirits", "distillers")}
COLUMBUS_ZIP = re.compile(r"^(43[0-3]\d\d|437\d\d|456\d\d)$")
NOT_PRODUCER = re.compile(r"\b(liquor|wine (shop|store|bar)|bottle shop|grocery|market|supermarket|kroger|"
                          r"walmart|costco|total wine|trader joe|bevmo|airport|hotel|casino|services|bottling|tank space|"
                          r"custom crush|connection|logistics|storage|warehouse|nutrition|supplements?|mansion|bottles|"
                          r"distributors?|distributing|imports?|importers?|brokers?|consulting|laborator(y|ies)|analytical|"
                          r"group|enterprises?|general store|pizza|packing|kitchen|warehousing|restaurant|grill|tavern|"
                          r"pub)\b", re.I)


def completed(ex, fn, items, width, deadline):
    """Results as they finish (not in submit order, so one slow site never holds up the rest), keeping
    `width` jobs in flight until the deadline."""
    it = iter(items)
    futs = {ex.submit(fn, x) for x, _ in zip(it, range(width))}
    while futs:
        done, futs = cf.wait(futs, return_when=cf.FIRST_COMPLETED)
        for f in done:
            if time.time() < deadline:
                nxt = next(it, None)
                if nxt is not None:
                    futs.add(ex.submit(fn, nxt))
            yield f.result()


def load():
    os.makedirs(DIR, exist_ok=True)
    out = []
    for cat, f in LISTS.items():
        path = os.path.join(DIR, f)
        if not os.path.exists(path) or time.time() - os.path.getmtime(path) > 7 * 86400:
            req = urllib.request.Request(BASE + f, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=120) as r, open(path, "wb") as fh:
                fh.write(r.read())
        for r in csv.DictReader(open(path, encoding="utf-8-sig", errors="replace")):
            name = (r.get("Operating_Name") or "").strip() or (r.get("Owner_Name") or "").strip()
            zp = re.sub(r"\D", "", str(r.get("Prem_Zip") or ""))[:5].zfill(5)
            if not name or NOT_PRODUCER.search(name) or len(zp) != 5:
                continue
            out.append({"permit": r["Permit_Number"], "name": nice(name), "city": (r.get("City") or "").title(),
                        "state": r.get("State") or "", "zip": zp, "street": r.get("Street") or "", "cat": cat})
    seen, uniq = set(), []
    for p in out:  # one producer can hold several permits
        k = (re.sub(r"[^a-z0-9]", "", p["name"].lower()), p["zip"])
        if k not in seen:
            seen.add(k)
            uniq.append(p)
    return uniq


def nice(name):
    name = CORP.sub(" ", name)
    name = re.sub(r"\s+", " ", name).strip(" ,.-&")
    if name.isupper() or name.islower():
        name = " ".join(w if re.fullmatch(r"[IVX]+", w) else w.capitalize() for w in name.split())
        name = re.sub(r"'S\b", "'s", name)
    return name


def candidates(p):
    out = list(discover.candidates(p["name"], ""))
    core = INDUSTRY.sub(" ", p["name"])
    base = discover.slug(core)
    if len(base) >= 4:
        for tld in (".com", ".wine", ".net"):
            d = base + tld
            if d not in out:
                out.append(d)
        for w in EXTRA[p["cat"]]:
            d = base + w + ".com"
            if d not in out:
                out.append(d)
    return out[:28]


STATES = {"AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
          "CT": "Connecticut", "DE": "Delaware", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho",
          "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
          "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
          "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
          "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York", "NC": "North Carolina",
          "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania",
          "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas",
          "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
          "WI": "Wisconsin", "WY": "Wyoming", "DC": "District of Columbia"}


def name_in_domain(site, name):
    """The site's own domain carries a word of the producer's name (not a parent company, shop or
    redirect to some other business)."""
    label = re.sub(r"[^a-z0-9]", "", ub.domain(site).split(".")[0].lower())
    words = [w for w in re.findall(r"[a-z0-9]+", discover.slug_words(INDUSTRY.sub(" ", name)))
             if len(w) >= 4 and w not in discover.GENERIC]
    return any(w in label for w in words)


def strict_ok(site, p):
    """Second check on a verified site: name word in the domain, and the homepage or a contact page shows the
    ZIP as its own number next to the producer's town or state."""
    if not name_in_domain(site, p["name"]):
        return False
    from londonfood import http
    try:
        final, page = http.get(site, timeout=12)
    except Exception:  # noqa: BLE001
        return False
    pages = [page]
    for link in emails.contact_links(page, final, limit=3):
        try:
            pages.append(http.get(link, timeout=12)[1])
        except Exception:  # noqa: BLE001
            continue
    town = re.escape(p["city"].lower())
    st = re.escape(p["state"])
    full = re.escape(STATES.get(p["state"], p["state"]))
    for pg in pages:
        t = emails.visible_text(pg) + " " + pg
        if re.search(rf"(?<!\d){p['zip']}(?!\d)", t) and (
                re.search(town, t, re.I) or re.search(rf"\b{st}\b\.?,?\s*{p['zip']}", t) or re.search(full, t, re.I)):
            return True
    return False


def find_site(p, dns, cache):
    v = {"name": p["name"], "postcode": p["zip"], "phone": "", "area": p["city"]}
    rec = cache.get(v)
    if rec is not None:
        return rec["website"]
    site, why, tried = "", "", []
    for d in candidates(p):
        tried.append(d)
        if dns.exists(d):
            got = discover.verify(d, v)
            if got and strict_ok(got[0], p):
                site, why = got
                break
    cache.put(v, site, why, len(tried))
    return site


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-minutes", type=float, default=100)
    ap.add_argument("--round-size", type=int, default=100)
    ap.add_argument("--workers", type=int, default=20)
    a = ap.parse_args()
    discover.configure(tlds=[".com", ".net", ".us", ".wine", ".co"], country_code="1", min_phone_digits=10,
                       postcode_needs_name=True, city_word="")
    t0 = time.time()
    producers = load()
    done_path = os.path.join(DIR, "done.jsonl")
    done = {json.loads(line)["k"] for line in open(done_path)} if os.path.exists(done_path) else set()
    todo = [p for p in producers if f"{p['permit']}|{p['name']}" not in done]
    gh.log(f"TTB route: {len(producers)} wine and spirits producers, {len(todo)} still to check")
    cache = discover.Cache(os.path.join(DIR, "discover.jsonl"))
    dns = discover.DNS()
    mx = validate.MXChecker(os.path.join(ub.CACHE, "mx.jsonl"))
    em_known, dom_known = gh.known()
    pend = os.path.join(gh.CACHE, "ttb_pending.jsonl")
    batch = [json.loads(line) for line in open(pend)] if os.path.exists(pend) else []
    ohio = os.path.expanduser("~/.foodcontacts-cache/columbus/ttb_ohio.jsonl")
    stats = {"checked": 0, "site": 0, "email": 0}

    def work(p):
        site = find_site(p, dns, cache)
        return p, site, (ub.crawl(site) if site else None)

    with cf.ThreadPoolExecutor(a.workers) as ex:
        for p, site, rec in completed(ex, work, todo, a.workers * 3, t0 + a.max_minutes * 60):
            with open(done_path, "a") as fh:
                fh.write(json.dumps({"k": f"{p['permit']}|{p['name']}", "site": site}) + "\n")
            stats["checked"] += 1
            if stats["checked"] % 500 == 0:
                gh.log(f"TTB: {stats['checked']} checked, {stats['site']} verified sites, {stats['email']} new emails")
            if not site or not rec or rec["status"] != "ok":
                continue
            stats["site"] += 1
            d = ub.domain(rec["final"])
            if p["state"] == "OH" and COLUMBUS_ZIP.match(p["zip"]):
                with open(ohio, "a") as fh:
                    fh.write(json.dumps({**p, "website": rec["final"],
                                         "emails": [e for e, _ in rec["found"]]}) + "\n")
            if d in dom_known:
                continue
            src = {}
            for e, purl in rec["found"]:
                src.setdefault(emails.clean(e) or "", purl)
            good = [e for e in src if e and (e.split("@")[1] == d or e.split("@")[1].endswith("." + d))
                    and not emails.NO_OUTREACH.search(e) and not gh.HR.search(e) and e not in em_known
                    and not gh.PLACEHOLDER.search(e)]
            good = [e for e in sorted(dict.fromkeys(good), key=ub.rank) if mx.check(e) == "valid"]
            if not good:
                continue
            em_known.update(good)
            dom_known.add(d)
            stats["email"] += 1
            batch.append({"name": p["name"], "email": good[0], "website": rec["final"].split("?")[0].split("#")[0],
                          "city": f"{p['city']}, {p['state']}", "country": "US", "category": p["cat"],
                          "contact_name": "", "role": "", "hook": "", "source": src.get(good[0], rec["final"]),
                          "instagram": "", "kind": "brand", "hook_url": "",
                          "found_via": f"TTB permittee list ({p['permit']}); site verified by ZIP {p['zip']}; "
                                       "email on the brand's own site",
                          "mx": "ok", "verified_date": datetime.date.today().isoformat()})
            with open(pend, "a") as fh:
                fh.write(json.dumps(batch[-1]) + "\n")
            if len(batch) >= a.round_size:
                gh.write_round(batch, "US wine and spirits producers (TTB permittee lists)")
                batch = []
                open(pend, "w").close()
    if batch:
        gh.write_round(batch, "US wine and spirits producers (TTB permittee lists)")
        open(pend, "w").close()
    gh.log(f"TTB run done: {stats}")


if __name__ == "__main__":
    main()
