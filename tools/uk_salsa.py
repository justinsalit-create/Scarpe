"""UK brand lane, route 7: SALSA approved supplier directory (Safe and Local Supplier Approval, small UK food and
drink producers).

Every approved supplier has a public profile, reachable from its numeric id (detail_NewDir.php?sID=N redirects to
/directory/<uuid>-N; a missing id does not redirect). The profile prints the supplier's website and email as
text. For each profile: the brand's own website (or the email's domain) is crawled like every other UK route, so
the row's email is one the brand publishes, or the profile email when it is on the brand's own domain. MX-checked,
deduped, written to round files. Ids are walked politely (4 at a time) and progress is cached.
"""
import argparse
import concurrent.futures as cf
import datetime
import html as htmlmod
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

OLD = "https://www.salsafood.co.uk/pages/directory/detail_NewDir.php?sID={}"
DONE = os.path.join(ub.CACHE, "salsa_done.json")
PROFILES = os.path.join(ub.CACHE, "salsa_profiles.jsonl")
MAX_ID = 12000
# 2026-12-30: honest tool User-Agent (was a browser one, which can slip past bot blocks; never work around a block)
UA = {"User-Agent": "foodcontacts-research/1.0"}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def profile(i):
    """None (no supplier), or {"id", "url", "name", "emails", "sites"}."""
    # 2026-12-30: robots.txt checked for the lookup URL and the profile it redirects to
    if not http.allowed(OLD.format(i)):
        return None
    op = urllib.request.build_opener(NoRedirect)
    try:
        op.open(urllib.request.Request(OLD.format(i), headers=UA), timeout=30)
        return None  # 200 = directory page, no such supplier
    except urllib.error.HTTPError as e:
        if e.code not in (301, 302):
            return None
        loc = e.headers.get("Location", "")
    if "/directory/" not in loc or not http.allowed(loc):
        return None
    with urllib.request.urlopen(urllib.request.Request(loc, headers=UA), timeout=30) as r:
        page = r.read().decode("utf-8", "replace")
    body = re.sub(r"<script.*?</script>|<style.*?</style>", " ", page, flags=re.S)
    text = re.sub(r"\s+", " ", htmlmod.unescape(re.sub(r"<[^>]+>", " ", body)))
    h3 = [re.sub(r"<[^>]+>|\s+", " ", x).strip() for x in re.findall(r"<h3[^>]*>(.*?)</h3>", body, re.S)]
    name = next((htmlmod.unescape(x) for x in h3 if x and "salsa" not in x.lower()), "")
    name = re.sub(r"\s+(Ltd\.?|Limited|LLP|PLC)$", "", name, flags=re.I)
    sites = [w for w in re.findall(r"(?:https?://)?(?:www\.)?[a-z0-9][a-z0-9-]*(?:\.[a-z0-9-]+)*\.(?:co\.uk|uk|com|org|net|scot|wales|london|shop|co)\b",
                                   text, re.I) if "salsafood" not in w.lower() and "@" not in w]
    found = [e for e in emails.extract_emails(body) if "salsafood" not in e]
    return {"id": i, "url": loc, "name": name, "emails": found, "sites": list(dict.fromkeys(sites))[:3]}


def safe_profile(i):
    for k in range(3):
        try:
            return profile(i)
        except Exception:  # noqa: BLE001
            time.sleep(3 * (k + 1))
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-minutes", type=float, default=100)
    ap.add_argument("--round-size", type=int, default=150)
    a = ap.parse_args()
    t0 = time.time()
    done = json.load(open(DONE)) if os.path.exists(DONE) else {"next": 1}
    # 1. walk ids
    with cf.ThreadPoolExecutor(4) as ex:
        while done["next"] <= MAX_ID and time.time() - t0 < a.max_minutes * 30:
            ids = list(range(done["next"], min(done["next"] + 40, MAX_ID + 1)))
            got = list(ex.map(safe_profile, ids))
            with open(PROFILES, "a") as fh:
                for g in got:
                    if g:
                        fh.write(json.dumps(g) + "\n")
            done["next"] = ids[-1] + 1
            json.dump(done, open(DONE, "w"))
    profs = [json.loads(l) for l in open(PROFILES)] if os.path.exists(PROFILES) else []
    ub.log(f"SALSA route: ids walked to {done['next'] - 1}, {len(profs)} supplier profiles")
    # 2. brand sites
    mx = validate.MXChecker(os.path.join(ub.CACHE, "mx.jsonl"))
    em_known, dom_known = ub.known()
    checked = set(done.get("checked", []))
    pending = os.path.join(ub.CACHE, "salsa_pending.jsonl")
    batch = [json.loads(l) for l in open(pending)] if os.path.exists(pending) else []
    todo = []
    for p in profs:
        if p["id"] in checked:
            continue
        site = p["sites"][0] if p["sites"] else ""
        if not site:
            own = [e for e in p["emails"] if e.split("@")[-1] not in emails.FREEMAIL]
            site = own[0].split("@")[-1] if own else ""
        if not site:
            checked.add(p["id"])
            continue
        site = site if site.startswith("http") else "https://" + site
        if ub.domain(site) in dom_known:
            checked.add(p["id"])
            continue
        todo.append((p, site))
    found = 0

    def work(j):
        return j, ub.crawl(j[1])

    with cf.ThreadPoolExecutor(12) as ex:
        for (p, site), rec in ex.map(work, todo):
            checked.add(p["id"])
            if time.time() - t0 > a.max_minutes * 60 or rec["status"] != "ok":
                continue
            src = {}
            for e, purl in rec["found"]:
                src.setdefault(emails.clean(e) or "", purl)
            for e in p["emails"]:
                src.setdefault(emails.clean(e) or "", p["url"])
            good = [e for e in emails.valid_emails(list(src), [site, rec["final"]])
                    if not emails.NO_OUTREACH.search(e) and e not in em_known]
            good = [e for e in sorted(dict.fromkeys(good), key=ub.rank) if mx.check(e) == "valid"]
            d = ub.domain(rec["final"])
            if not good or d in dom_known:
                continue
            em_known.update(good)
            dom_known.update({d, ub.domain(site)})
            url = urllib.parse.urlunparse(urllib.parse.urlparse(rec["final"])._replace(query="", fragment=""))
            batch.append({"brand": p["name"] or rec.get("title") or d, "website": url, "email": good[0],
                          "other_emails": "; ".join(good[1:4]), "category": "Food producer", "city": "", "region": "",
                          "country": "UK", "postcode": "", "phone": "", "source_url": src.get(good[0], url),
                          "found_via": "SALSA approved supplier directory", "mx": "ok",
                          "verified_date": datetime.date.today().isoformat()})
            found += 1
            with open(pending, "a") as fh:
                fh.write(json.dumps(batch[-1]) + "\n")
            if len(batch) >= a.round_size:
                ub.write_round(batch, "SALSA directory")
                batch = []
                open(pending, "w").close()
    done["checked"] = sorted(checked)
    json.dump(done, open(DONE, "w"))
    if batch:
        ub.write_round(batch, "SALSA directory")
        open(pending, "w").close()
    ub.log(f"SALSA route: +{found} brands this run")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--test":
        for i in (7815, 2000, 5000, 7816):
            print(profile(i))
    else:
        main()
