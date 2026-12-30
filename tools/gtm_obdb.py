"""Auto-GTM route 10: Open Brewery DB (public, documented API, CC0 data).

About 12,800 breweries with their own website listed. US, Canada, Australia, New Zealand and Ireland rows go to
the GTM lane; England, Scotland and Isle of Man rows go to the UK lane (beer is food and drink). Closed and
planning breweries are skipped. Each listed website is crawled live; only emails published on the brewery's own
domain are kept, MX-checked and deduped against both lanes. Ohio ring breweries are logged for Columbus.
Research only: nothing is sent or submitted.
"""
import argparse
import concurrent.futures as cf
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
from gtm_ttb import COLUMBUS_ZIP, completed  # noqa: E402
from londonfood import emails, validate  # noqa: E402

API = "https://api.openbrewerydb.org/v1/breweries?per_page=200&page={}"
DIR = os.path.join(gh.CACHE, "obdb")
GTM_COUNTRIES = {"United States": "US", "Canada": "CA", "Australia": "AU", "New Zealand": "NZ", "Ireland": "IE"}
UK_COUNTRIES = {"England", "Scotland", "Isle of Man", "Wales", "Northern Ireland"}
SKIP_TYPES = {"closed", "planning", "bar"}
SKIP_HOST = re.compile(r"facebook|instagram|untappd|yelp|google|twitter|x\.com|linktr|tripadvisor", re.I)


def load():
    os.makedirs(DIR, exist_ok=True)
    path = os.path.join(DIR, "breweries.jsonl")
    if os.path.exists(path) and time.time() - os.path.getmtime(path) < 30 * 86400:
        return [json.loads(line) for line in open(path)]
    out = []
    for page in range(1, 200):
        req = urllib.request.Request(API.format(page), headers={"User-Agent": "foodcontacts-research/1.0"})
        with urllib.request.urlopen(req, timeout=60) as r:
            rows = json.load(r)
        if not rows:
            break
        out += rows
        time.sleep(1)
    with open(path, "w") as fh:
        fh.writelines(json.dumps(r) + "\n" for r in out)
    return out


GENERIC = {"brewing", "brewery", "breweries", "company", "beer", "beers", "brewpub", "brewhouse", "brew", "works",
           "the", "and", "taproom", "tap", "house", "kitchen", "grill", "pub", "ales", "ale", "craft", "co", "llc",
           "inc", "ltd", "project", "cellars", "cider", "cidery", "garden", "room", "tasting", "restaurant", "bar"}


def name_ok(name, site):
    """The listed site must still be the brewery's: a distinctive name word in the domain, or the domain
    label inside the name (listings go stale and some now point at unrelated businesses)."""
    label = re.sub(r"[^a-z0-9]", "", ub.domain(site).split(".")[0].lower())
    flat = re.sub(r"[^a-z0-9]", "", name.lower())
    words = [w for w in re.findall(r"[a-z0-9]+", name.lower()) if w not in GENERIC and len(w) >= 3]
    initials = "".join(w[0] for w in re.findall(r"[a-z0-9]+", name.lower()))
    return bool(label) and not site.split("/")[2].endswith(".edu") and (
        label in flat or any(w in label for w in words) or (len(label) >= 5 and label[:5] in flat)
        or (len(initials) >= 3 and label.startswith(initials)))


NOT_NAME = re.compile(r"hotel|golf|course|resort|casino|\bcafe\b|café|college|university|airport", re.I)


def wanted(b):
    return (b.get("website_url") and b.get("brewery_type") not in SKIP_TYPES and not NOT_NAME.search(b["name"])
            and not SKIP_HOST.search(b["website_url"])
            and (b.get("country") in GTM_COUNTRIES or b.get("country") in UK_COUNTRIES))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-minutes", type=float, default=100)
    ap.add_argument("--round-size", type=int, default=100)
    ap.add_argument("--workers", type=int, default=30)
    a = ap.parse_args()
    # Retired 2026-12-30 (robots audit): api.openbrewerydb.org robots.txt disallows / for ClaudeBot and
    # anthropic-ai, so the API is not called any more. Rows already written (392) are kept.
    gh.log("Open Brewery DB route: retired 2026-12-30 (robots.txt disallows ClaudeBot and anthropic-ai)")
    return
    t0 = time.time()
    todo_all = [b for b in load() if wanted(b)]
    done_path = os.path.join(DIR, "done.jsonl")
    done = {json.loads(line)["id"] for line in open(done_path)} if os.path.exists(done_path) else set()
    todo = [b for b in todo_all if b["id"] not in done]
    gh.log(f"Open Brewery DB route: {len(todo_all)} breweries with a website, {len(todo)} still to check")
    mx = validate.MXChecker(os.path.join(ub.CACHE, "mx.jsonl"))
    g_em, g_dom = gh.known()
    u_em, u_dom = ub.known()
    em_known, dom_known = g_em | u_em, g_dom | u_dom
    pend = {k: os.path.join(DIR, f"{k}_pending.jsonl") for k in ("gtm", "uk")}
    batch = {k: [json.loads(line) for line in open(p)] if os.path.exists(p) else [] for k, p in pend.items()}
    for rows in batch.values():
        for r in rows:
            em_known.add(r["email"])
            dom_known.add(ub.domain(r["website"]))
    ohio = os.path.expanduser("~/.foodcontacts-cache/columbus/obdb_ohio.jsonl")
    stats = {"checked": 0, "site": 0, "gtm": 0, "uk": 0}

    def work(b):
        return b, ub.crawl(b["website_url"])

    def flush(k):
        if k == "gtm":
            gh.write_round(batch[k], "Breweries (Open Brewery DB)")
        else:
            ub.write_round(batch[k], "Breweries (Open Brewery DB)")
        batch[k] = []
        open(pend[k], "w").close()

    with cf.ThreadPoolExecutor(a.workers) as ex:
        for b, rec in completed(ex, work, todo, a.workers * 3, t0 + a.max_minutes * 60):
            with open(done_path, "a") as fh:
                fh.write(json.dumps({"id": b["id"]}) + "\n")
            stats["checked"] += 1
            if stats["checked"] % 500 == 0:
                gh.log(f"Open Brewery DB: {stats}")
            if not rec or rec["status"] != "ok":
                continue
            if not name_ok(b["name"], rec["final"]):
                continue
            stats["site"] += 1
            d = ub.domain(rec["final"])
            if b.get("state_province") == "Ohio" and COLUMBUS_ZIP.match(b.get("postal_code") or ""):
                with open(ohio, "a") as fh:
                    fh.write(json.dumps({"name": b["name"], "city": b["city"], "zip": b["postal_code"],
                                         "website": rec["final"], "emails": [e for e, _ in rec["found"]]}) + "\n")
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
            site = rec["final"].split("?")[0].split("#")[0]
            src_url = src.get(good[0], rec["final"])
            via = f"Open Brewery DB ({b['brewery_type']}, id {b['id']}); email on the brewery's own site"
            if b["country"] in UK_COUNTRIES:
                k = "uk"
                batch[k].append({"brand": b["name"], "website": site, "email": good[0],
                                 "other_emails": "; ".join(good[1:4]), "category": "Beer & cider",
                                 "city": b.get("city") or "", "region": b.get("state_province") or "",
                                 "country": "UK", "postcode": b.get("postal_code") or "", "phone": b.get("phone") or "",
                                 "source_url": src_url, "found_via": via, "mx": "ok",
                                 "verified_date": datetime.date.today().isoformat()})
            else:
                k = "gtm"
                batch[k].append({"name": b["name"], "email": good[0], "website": site,
                                 "city": f"{b.get('city') or ''}, {b.get('state_province') or ''}".strip(", "),
                                 "country": GTM_COUNTRIES[b["country"]], "category": "brewery",
                                 "contact_name": "", "role": "", "hook": "", "source": src_url,
                                 "instagram": "", "kind": "brand", "hook_url": "", "found_via": via,
                                 "mx": "ok", "verified_date": datetime.date.today().isoformat()})
            stats[k] += 1
            with open(pend[k], "a") as fh:
                fh.write(json.dumps(batch[k][-1]) + "\n")
            if len(batch[k]) >= a.round_size:
                flush(k)
    for k in batch:
        if batch[k]:
            flush(k)
    gh.log(f"Open Brewery DB run done: {stats}")


if __name__ == "__main__":
    main()
