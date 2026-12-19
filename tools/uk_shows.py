"""UK route 25: food show exhibitor lists that publish each exhibitor's own website.

Sources (public HTML, robots.txt allows; no bot checks):
  ludlow      Ludlow Food Festival exhibitors and vendors (one page, website per card)
  lcf         London Coffee Festival exhibitors (detail pages carry "Visit website")
  cakebake    Cake & Bake Show exhibitors (same platform)
  sfff        Speciality & Fine Food Fair / Pub Show shared exhibitor pool (gap filling only)

The listed website is crawled live; a row ships only when the homepage reads as food or drink, a page shows a UK
address or +44 phone, and the email is on that domain (MX-checked, deduped against the UK list and suppression).
Research only: nothing is sent or submitted.
"""
import argparse
import concurrent.futures as cf
import datetime
import html
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import gtm_ttb  # noqa: E402
import gtm_wdc  # noqa: E402
import uk_brands as ub  # noqa: E402
import uk_cc  # noqa: E402
import uk_ipo  # noqa: E402
from uk_namelist import UK_SIGNAL, fetch  # noqa: E402
from londonfood import emails, http, validate  # noqa: E402

DIR = os.path.join(ub.CACHE, "shows")
WEB = re.compile(r'aria-label="Visit website"[^>]*href="([^"]+)"|href="([^"]+)"[^>]*aria-label="Visit website"')
SOCIAL = re.compile(r"facebook|instagram|twitter|x\.com|linkedin|tiktok|youtube|linktr", re.I)


def asp_events(base, pages, per_page_hint=""):
    """asp.events list pages -> detail pages -> 'Visit website' link."""
    slugs = []
    for p in range(1, pages + 1):
        try:
            page = fetch(f"{base}/exhibitors?page={p}")
        except Exception:  # noqa: BLE001
            break
        new = [s for s in re.findall(r"exhibitors/([a-z0-9-]+)", page) if not s.endswith("-logo")]
        new = [s for s in dict.fromkeys(new) if s not in slugs]
        if not new:
            break
        slugs += new
        time.sleep(1)
    out = []
    for s in slugs:
        try:
            page = fetch(f"{base}/exhibitors/{s}")
        except Exception:  # noqa: BLE001
            continue
        m = WEB.search(page)
        t = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S)
        name = html.unescape(re.sub(r"<[^>]+>", "", t.group(1))).strip() if t else s.replace("-", " ").title()
        if m:
            out.append({"name": name, "website": m.group(1) or m.group(2), "src": f"{base}/exhibitors/{s}"})
        time.sleep(1)
    return out


def ludlow():
    url = "https://www.ludlowfoodfestival.co.uk/exhibitors-and-vendors"
    page = fetch(url)
    out = []
    for card in re.findall(r'<article class="card filter-item.*?</article>', page, re.S):
        t = re.search(r'<h1 class="title">(.*?)</h1>', card, re.S)
        w = re.search(r'class="portal-item-link" href="([^"]+)"', card)
        if t and w:
            site = w.group(1)
            site = "https:" + site if site.startswith("//") else site
            out.append({"name": html.unescape(re.sub(r"<[^>]+>", "", t.group(1))).strip(), "website": site,
                        "src": url})
    return out


SOURCES = {
    "ludlow": (ludlow, "Ludlow Food Festival exhibitors"),
    "lcf": (lambda: asp_events("https://www.londoncoffeefestival.com", 1), "London Coffee Festival exhibitors"),
    "cakebake": (lambda: asp_events("https://www.thecakeandbakeshow.co.uk", 5), "Cake & Bake Show exhibitors"),
    "sfff": (lambda: asp_events("https://www.thepubshow.co.uk", 14), "Speciality & Fine Food Fair / Pub Show exhibitors"),
}


def check(entry):
    site = entry["website"]
    if SOCIAL.search(site) or not site.startswith("http"):
        return entry, None
    try:
        final, page = http.get(site, timeout=15)
    except Exception:  # noqa: BLE001
        return entry, None
    summ = gtm_wdc.page_summary(page)
    if emails.is_aggregator(final) or uk_ipo.NOT_BRAND.search(summ) or gtm_wdc.NOT_FOOD_PAGE.search(summ):
        return entry, None
    if not uk_ipo.food_site(summ + " " + emails.visible_text(page), ub.domain(final).split(".")[0]):
        return entry, None
    rec = ub.crawl(final)
    if not rec or rec["status"] != "ok":
        return entry, None
    pages = [page]
    for link in emails.contact_links(page, final, limit=3):
        try:
            pages.append(http.get(link, timeout=12)[1])
        except Exception:  # noqa: BLE001
            continue
    if not (ub.domain(final).endswith(".uk") or any(UK_SIGNAL.search(emails.visible_text(p)) for p in pages)):
        return entry, None
    return entry, rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True, choices=sorted(SOURCES))
    ap.add_argument("--workers", type=int, default=12)
    a = ap.parse_args()
    os.makedirs(DIR, exist_ok=True)
    loader, label = SOURCES[a.source]
    entries = loader()
    ub.log(f"Show route ({a.source}): {len(entries)} exhibitors with a website")
    mx = validate.MXChecker(os.path.join(ub.CACHE, "mx.jsonl"))
    em_known, dom_known = ub.known()
    batch, stats = [], {"listed": len(entries), "ok": 0, "new": 0}
    with cf.ThreadPoolExecutor(a.workers) as ex:
        for e, rec in gtm_ttb.completed(ex, check, entries, a.workers * 2, time.time() + 6000):
            if not rec:
                continue
            stats["ok"] += 1
            d = ub.domain(rec["final"])
            if d in dom_known:
                continue
            src = {}
            for em, purl in rec["found"]:
                src.setdefault(emails.clean(em) or "", purl)
            good = [x for x in src if x and (x.split("@")[1] == d or x.split("@")[1].endswith("." + d))
                    and not emails.NO_OUTREACH.search(x) and x not in em_known]
            good = [x for x in sorted(dict.fromkeys(good), key=ub.rank) if mx.check(x) == "valid"]
            if not good:
                continue
            em_known.update(good)
            dom_known.add(d)
            stats["new"] += 1
            batch.append({"brand": e["name"], "website": rec["final"].split("?")[0].split("#")[0], "email": good[0],
                          "other_emails": "; ".join(good[1:4]), "category": uk_cc.category(d + " " + e["name"]),
                          "city": "", "region": "", "country": "UK", "postcode": "", "phone": "",
                          "source_url": src.get(good[0], rec["final"]),
                          "found_via": f"{label} ({e['src']}); website listed by the show, UK address on site",
                          "mx": "ok", "verified_date": datetime.date.today().isoformat()})
    if batch:
        ub.write_round(batch, label)
    ub.log(f"Show route done ({a.source}): {stats}")


if __name__ == "__main__":
    main()
