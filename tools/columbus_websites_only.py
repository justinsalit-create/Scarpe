"""Columbus: second pass over every websites-only venue (website, but no email, no working form, no Instagram).

Each site is crawled again: homepage, sitemap pages and the contact / catering / private events / about pages
(columbus_sweep.deep_crawl). A site that fails, blocks or is JS-built gets a real-browser render of the same
pages (tools/browser_pages.js); a bot challenge is recorded and left, never worked around. Published emails
(MX-checked), Instagram links and working contact forms found move the venue up a lane. Results are cached per
site in ~/.foodcontacts-cache/columbus/websites_only_recrawl.json, so each run only does new sites.
Then the exclusive deliverable files are rewritten and the per-lane counts (with the overlap check) printed.
"""

import concurrent.futures as cf
import csv
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import columbus_deliver as cd  # noqa: E402
import columbus_sweep as cs  # noqa: E402
from londonfood import emails, http, social, validate  # noqa: E402

MASTER = os.path.join(cd.OUT, "columbus_claude_master.csv")
CACHE = os.path.join(cs.CACHE, "websites_only_recrawl.json")


def from_pages(pages):
    rec = {"emails": [], "instagram": [], "forms": [], "contact_pages": []}
    for u, p in pages:
        rec["emails"] += [e for e in emails.extract_emails(p) if e not in rec["emails"]]
        for h in cs.IG_RX.findall(p):
            c = social.canonical_instagram(h)
            if c and c.rstrip("/").split("/")[-1] not in cs.PLATFORM_IG and c not in rec["instagram"]:
                rec["instagram"].append(c)
        if cs.has_contact_form(p):
            rec["forms"].append(u)
    return rec


def browser(urls):
    if not urls:
        return {}
    inp = os.path.join(cs.CACHE, f"bp_in_{os.getpid()}_{threading.get_ident()}.json")
    json.dump(urls, open(inp, "w"))
    env = dict(os.environ, NODE_PATH=subprocess.run(["npm", "root", "-g"], capture_output=True, text=True).stdout.strip())
    try:
        r = subprocess.run(["node", os.path.join(cs.ROOT, "tools", "browser_pages.js"), inp], capture_output=True,
                           text=True, timeout=120 + 120 * len(urls), env=env)
        return json.loads(r.stdout)
    except (ValueError, subprocess.TimeoutExpired):
        return {}
    finally:
        os.remove(inp)


def main(workers=16, limit=None):
    lock = cd.master_lock()  # noqa: F841  held for the whole batch
    rows = list(csv.DictReader(open(MASTER, newline="")))
    fields = list(rows[0].keys())
    done = json.load(open(CACHE)) if os.path.exists(CACHE) else {}
    todo = [r for r in cd.split(rows)["websites"] if cs.SiteCache.key(r["website"]) not in done][:limit]
    print(f"[{time.strftime('%H:%M:%S')}] websites-only venues to recrawl: {len(todo)}", flush=True)
    recs = {}
    with cf.ThreadPoolExecutor(workers) as ex:
        for n, (r, rec) in enumerate(zip(todo, ex.map(lambda r: cs.deep_crawl(r["website"]), todo)), 1):
            recs[cs.SiteCache.key(r["website"])] = (r, rec, "http")
            if n % 200 == 0:
                print(f"  crawled {n}/{len(todo)}", flush=True)
    # nothing readable over plain HTTP (failed, blocked or JS-only): real-browser render
    retry = [k for k, (r, rec, _) in recs.items() if not (rec["emails"] or rec["instagram"] or rec["forms"])]
    # 2026-12-30: the browser only rechecks sites that failed or are JS-built. Sites whose robots.txt says no,
    # or that answer 401/403/429 to the honest agent, are recorded as blocked and left, never rendered around.
    def refused(k):
        url = emails.normalize_url(recs[k][0]["website"])
        try:
            if not http.allowed(url):
                return "robots"
            http.get(url, timeout=12)
        except urllib.error.HTTPError as e:
            return "http %d" % e.code if e.code in (401, 403, 429) else ""
        except Exception:  # noqa: BLE001  timeouts and DNS failures still get the browser recheck
            return ""
        return ""
    with cf.ThreadPoolExecutor(8) as ex:
        why = dict(zip(retry, ex.map(refused, retry)))
    for k, w in why.items():
        if w:
            recs[k] = (recs[k][0], recs[k][1], "blocked " + w)
    retry = [k for k in retry if not why[k]]
    print(f"  browser recheck: {len(retry)} sites", flush=True)
    batches = [retry[i:i + 15] for i in range(0, len(retry), 15)]
    with cf.ThreadPoolExecutor(4) as ex:
        for got in ex.map(lambda b: (b, browser([recs[k][0]["website"] for k in b])), batches):
            b, res = got
            for k in b:
                r = recs[k][0]
                g = res.get(r["website"]) or {"status": "failed", "pages": []}
                br = from_pages(g["pages"])
                recs[k] = (r, br, "browser " + g["status"])
    mx = validate.MXChecker(os.path.join(cs.CACHE, "mx.jsonl"))
    form_jobs, stat = [], {"email": 0, "instagram": 0, "form_candidates": 0, "blocked": 0}
    for k, (r, rec, how) in recs.items():
        found = emails.valid_emails(rec["emails"], [r["website"]])
        good = sorted([e for e in dict.fromkeys(found) if e and not emails.NO_OUTREACH.search(e)
                       and mx.check(e) == "valid"], key=cs.outreach_rank)
        done[k] = {"how": how, "emails": good, "instagram": rec["instagram"][:1], "forms": rec["forms"][:3]}
        if "blocked" in how:
            stat["blocked"] += 1
        for m in rows:
            if m["website"] and cs.SiteCache.key(m["website"]) == k:
                if good and not m["email"]:
                    m["email"], m["other_emails"] = good[0], "; ".join(good[1:4])
                    m["source"] += " + venue website (recrawl)"
                    stat["email"] += 1
                if rec["instagram"] and not m["instagram"]:
                    m["instagram"] = rec["instagram"][0]
                    stat["instagram"] += 1
                if rec["forms"] and not m["email"] and m.get("form_status") != "working":
                    form_jobs.append((m, rec["forms"][:3], r["website"]))
                    stat["form_candidates"] += 1
    cs.check_forms(form_jobs, workers)
    stat["forms_working"] = sum(1 for m, _, _ in form_jobs if m.get("form_status") == "working")
    json.dump(done, open(CACHE, "w"))
    with open(MASTER, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    counts = cd.write(rows)
    print(json.dumps({"recrawled": len(recs), "found": stat, "lanes": counts, "overlap": cd.overlap()}), flush=True)


def remaining():
    rows = list(csv.DictReader(open(MASTER, newline="")))
    done = json.load(open(CACHE)) if os.path.exists(CACHE) else {}
    return sum(1 for r in cd.split(rows)["websites"] if cs.SiteCache.key(r["website"]) not in done)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        main(limit=int(sys.argv[1]))
    else:  # batches of 45 sites, saved after each, so a container restart loses at most one batch
        while remaining():
            main(limit=45)
