"""Export both research lanes in the HMM Auto-GTM lead schema (CLAUDE_TASK.md, 2026-12-18).

Columns: name, email, website, city, country, category, contact_name, role, hook, source, instagram, kind.
UK brand rounds -> results/uk/gtm/uk_gtm_leads.csv (kind=brand, country=UK).
Columbus venues with an email -> results/columbus/gtm/columbus_gtm_leads.csv (kind=restaurant, or brand for
producers, breweries, wineries and distilleries; country=US).

Nothing is added that the lanes did not already verify: same emails, same sources. contact_name, role and hook stay
blank unless a later enrichment pass finds them published. Excluded brands (Gozney, Love Cocoa, Booja Booja) are left
out. Rows are deduped on email across the whole file.
"""
import csv
import glob
import os
import re

RESULTS = "/home/user/hmm-partner-finder/muse-claude-handoffs/results"
FIELDS = ["name", "email", "website", "city", "country", "category", "contact_name", "role", "hook", "source",
          "instagram", "kind"]
EXCLUDED = re.compile(r"gozney|love ?cocoa|booja", re.I)
EMAIL = re.compile(r"^[a-z0-9][a-z0-9._%+'-]*@[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}$")
KITCHEN = re.compile(r"cookware|kitchenware|bakeware|knife|knives|\bpans?\b|\bovens?\b|appliance|cutlery|"
                     r"cast.?iron|\bgrills?\b|\bbbq\b|barbecue|pizza oven|tableware|utensil", re.I)
PRODUCER = re.compile(r"producer|brewer|winery|distill|cidery|meadery|roaster|creamery|farm market", re.I)


def write(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    seen, out = set(), []
    for r in rows:
        e = (r["email"] or "").strip().lstrip("'\"-_.").lower()
        if not EMAIL.match(e) or e in seen or EXCLUDED.search(f"{r['name']} {e} {r['website']}"):
            continue
        seen.add(e)
        r["email"] = e
        if r["kind"] == "brand" and KITCHEN.search(f"{r['name']} {r['website']}"):
            r["category"] = f"kitchen and cookware ({r['category']})" if r["category"] else "kitchen and cookware"
        out.append(r)
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, FIELDS)
        w.writeheader()
        w.writerows(out)
    return len(out)


def uk():
    rows = []
    for f in sorted(glob.glob(os.path.join(RESULTS, "uk", "uk_brands_round*.csv"))):
        for x in csv.DictReader(open(f, newline="", encoding="utf-8")):
            rows.append({"name": x.get("brand", ""), "email": x.get("email", ""), "website": x.get("website", ""),
                         "city": x.get("city", ""), "country": "UK", "category": x.get("category", ""),
                         "contact_name": "", "role": "", "hook": "", "source": x.get("source_url", ""),
                         "instagram": x.get("instagram", ""), "kind": "brand"})
    return write(os.path.join(RESULTS, "uk", "gtm", "uk_gtm_leads.csv"), rows)


def columbus():
    rows = []
    for x in csv.DictReader(open(os.path.join(RESULTS, "columbus", "columbus_claude_emails.csv"), newline="",
                                 encoding="utf-8")):
        cat = x.get("category", "")
        rows.append({"name": x.get("name", ""), "email": x.get("email", ""), "website": x.get("website", ""),
                     "city": x.get("city", ""), "country": "US", "category": cat, "contact_name": "", "role": "",
                     "hook": "", "source": x.get("source", ""), "instagram": x.get("instagram", ""),
                     "kind": "brand" if PRODUCER.search(cat) else "restaurant"})
    return write(os.path.join(RESULTS, "columbus", "gtm", "columbus_gtm_leads.csv"), rows)


if __name__ == "__main__":
    print("uk", uk())
    print("columbus", columbus())
