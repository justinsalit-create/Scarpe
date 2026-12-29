"""Columbus lane: licensing data as a contact route for venues already in the master (the ring is not extended).

Source: the federal TTB permittee lists (public CSV downloads, ttb.gov/public-information/foia/list-of-permittees):
wine producers, distilled spirits plants, wholesalers and importers. Ohio rows are matched to master venues by
name (operating or owner name) plus the same town or ZIP. A match fills only blank fields (address, and website
or phone if a source ever publishes them; never overwrites) and adds a source note. A new website clears
form_status so the websites-only crawl picks it up. Emails only if published, valid and MX-checked.
Ohio Liquor Control (com.ohio.gov, apps2.com.ohio.gov), Columbus Public Health PDFs (Akamai 403) and Franklin
County Public Health (403) refuse automated requests, so they are skipped, not worked around.

  python3 tools/columbus_licensing.py            # fetch + match, writes lists/licensing.json
  python3 tools/columbus_licensing.py --merge    # fold licensing.json into the master (only when no other
                                                 # process is rewriting it), then rewrite the deliverables
"""

import argparse
import csv
import io
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from londonfood import emails, validate  # noqa: E402

OUT = "/home/user/hmm-partner-finder/muse-claude-handoffs/results/columbus"
CACHE = os.path.expanduser("~/.foodcontacts-cache/columbus")
JSON = os.path.join(CACHE, "lists", "licensing.json")
TTB = "https://www.ttb.gov"
PAGE = TTB + "/public-information/foia/list-of-permittees"
UA = {"User-Agent": "foodcontacts-research/1.0"}
STOP = {"llc", "inc", "ltd", "co", "company", "corp", "corporation", "the", "and", "of"}


def norm(s):
    s = (s or "").lower().replace("&", " and ")
    return " ".join(w for w in re.sub(r"[^a-z0-9 ]", " ", s).split() if w not in STOP)


def key(s):
    return norm(s).replace(" ", "")


def zip5(s):
    m = re.findall(r"\b(4[3-5]\d{3})\b", s or "")
    return m[-1] if m else ""


def fetch_ttb():
    import urllib.request
    req = urllib.request.Request(PAGE, headers=UA)
    page = urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "replace")
    out = []
    for path in sorted(set(re.findall(r'href="?(/system/files/[^" >]+\.csv)', page))):
        if "Puerto_Rico" in path:
            continue
        time.sleep(2)
        raw = urllib.request.urlopen(urllib.request.Request(TTB + path, headers=UA), timeout=180).read()
        for r in csv.DictReader(io.StringIO(raw.decode("utf-8-sig", "replace"))):
            if r.get("State") == "OH":
                r["source_url"] = TTB + path
                out.append(r)
    return out


def match(permits, rows):
    """Pairs each Ohio permit with a master venue: same name key (or one name contains the other, both at least
    6 chars) and the same town or ZIP. Returns list of dicts for licensing.json."""
    by_town = {}
    for r in rows:
        by_town.setdefault(r["city"].lower(), []).append(r)
        z = zip5(r["address"])
        if z:
            by_town.setdefault(z, []).append(r)
    found, seen = [], set()
    for p in permits:
        town, z = (p.get("City") or "").lower(), str(p.get("Prem_Zip") or "")[:5]
        cands = by_town.get(town, []) + by_town.get(z, [])
        for nm in (p.get("Operating_Name"), p.get("Owner_Name")):
            k = key(nm)
            if len(k) < 5:
                continue
            for r in cands:
                rk = key(r["name"])
                if rk == k or (min(len(rk), len(k)) >= 6 and (rk in k or k in rk)):
                    if (r["name"], p["Permit_Number"]) in seen:
                        continue
                    seen.add((r["name"], p["Permit_Number"]))
                    addr = f"{p['Street'].title()}, {p['City'].title()}, OH {z}"
                    found.append({"name": r["name"], "city": r["city"], "website": r["website"],
                                  "permit": p["Permit_Number"], "permit_type": p["Industry_Type"],
                                  "permit_name": nm, "address": addr, "phone": "", "email": "",
                                  "source": f"TTB permit {p['Permit_Number']} ({p['Industry_Type']})"})
                    break
            else:
                continue
            break
    return found


def merge_into(rows, found, mx=None):
    """Fills blanks only. Returns stats."""
    idx = {(r["name"], r["city"], r["website"]): r for r in rows}
    st = {"matched": 0, "address": 0, "website": 0, "phone": 0, "email": 0}
    for e in found:
        r = idx.get((e["name"], e["city"], e["website"]))
        if not r:
            continue
        st["matched"] += 1
        note = []
        if e.get("address") and not r["address"]:
            r["address"] = e["address"]
            st["address"] += 1
            note.append("address")
        if e.get("website") and not r["website"]:
            r["website"], r["form_status"] = e["website"], ""
            st["website"] += 1
            note.append("website")
        if e.get("phone") and not r["phone"]:
            r["phone"] = e["phone"]
            st["phone"] += 1
            note.append("phone")
        em = e.get("email", "")
        if em and not r["email"] and mx and emails.extract_emails(em) and mx.check(em) == "valid":
            r["email"] = em
            st["email"] += 1
            note.append("email")
        if e["source"] not in r["source"]:
            r["source"] = r["source"] + f" + {e['source']}" + (f" ({', '.join(note)})" if note else "")
    return st


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--merge", action="store_true")
    a = ap.parse_args()
    mp = os.path.join(OUT, "columbus_claude_master.csv")
    rows = list(csv.DictReader(open(mp, newline="")))
    if not a.merge:
        permits = fetch_ttb()
        found = match(permits, rows)
        os.makedirs(os.path.dirname(JSON), exist_ok=True)
        json.dump(found, open(JSON, "w"), indent=1)
        print(json.dumps({"ohio_permits": len(permits), "matched": len(found),
                          "would_fill_address": sum(1 for e in found
                                                    if not next((r["address"] for r in rows if r["name"] == e["name"]
                                                                 and r["city"] == e["city"]), "x"))}))
        return
    fields = list(rows[0].keys())
    st = merge_into(rows, json.load(open(JSON)), validate.MXChecker(os.path.join(CACHE, "mx.jsonl")))
    with open(mp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    sys.path.insert(0, os.path.dirname(__file__))
    import columbus_deliver
    print(json.dumps(st), columbus_deliver.write(rows), "overlap", columbus_deliver.overlap())


if __name__ == "__main__":
    main()
