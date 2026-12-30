"""UK route 24: brand-name lists from public certification registers, site found from the name.

Source lists (public pages, robots.txt respected):
  vegsoc   Vegetarian Society Approved brands (vegsoc.org brands sitemap, about 740 brands).
  fdf      Food and Drink Federation manufacturing members (fdf.org.uk members list, one public page; robots.txt
           disallows only /EPiServer/, /modulesbin/, /Views/Admin/, /dynamic/). Trade associations are left out.
  bfff     British Frozen Food Federation members (bfff.co.uk/members/, one public page plus each member's public
           detail page, which links the member's own website; robots.txt disallows only /wp-admin/ and
           /wp-content/themes/, checked 2026-12-30). Producers, importers/exporters, wholesalers and foodservice
           only; associates (logistics, packaging, gases, consultants), brokers and supermarkets are left out.

A brand's site is taken from the list when it gives one (bfff), else found from its name and kept only when the domain carries the name, the homepage reads as
food or drink, and a page shows a UK address or +44 phone. Emails only on that domain, MX-checked, deduped
against the UK list and suppression. Research only: nothing is sent or submitted.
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
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import gtm_ttb  # noqa: E402  (as-completed helper)
import gtm_wdc  # noqa: E402  (page summary, non-food page words)
import uk_brands as ub  # noqa: E402
import uk_cc  # noqa: E402
import uk_ipo  # noqa: E402  (food homepage check)
from londonfood import discover, emails, http, validate  # noqa: E402

DIR = os.path.join(ub.CACHE, "namelist")
UA = {"User-Agent": "foodcontacts-research/1.0"}
UK_SIGNAL = re.compile(r"\b[A-Z]{1,2}\d[A-Z\d]?\s?\d[A-Z]{2}\b|\+44|United Kingdom")  # postcode, phone or country


def fetch(url):
    # 2026-12-30: listing fetches are checked against robots.txt (*, ClaudeBot, anthropic-ai, our agent) like
    # gtm_programs.fetch; uk_shows imports this fetcher, so its show pages are covered too.
    if not http.allowed(url):
        raise http.RobotsDisallowed(f"robots.txt disallows {url}")
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return r.read().decode("utf-8", "replace")


def vegsoc():
    xml = fetch("https://vegsoc.org/brands-sitemap.xml")
    out = []
    for loc in re.findall(r"<loc>(https://vegsoc\.org/brands/[^<]+)</loc>", xml):
        slug = loc.rstrip("/").rsplit("/", 1)[1]
        out.append({"name": slug.replace("-", " ").title(), "slug": slug, "src": loc})
    # the page title carries the brand as printed ("Brushd - Vegetarian Society"); fetch lazily in work()
    return out


def taste_london():
    url = "https://london.tastefestivals.com/artisan-producers/"
    page = fetch(url)
    out = []
    for slug in dict.fromkeys(re.findall(r'artisan-producers/([a-z0-9-]+)', page)):
        out.append({"name": slug.replace("-", " ").title(), "slug": slug,
                    "src": f"https://london.tastefestivals.com/artisan-producers/{slug}/"})
    return out


def clf():
    url = "https://www.clfwholesale.com/brands"
    page = fetch(url)
    out = {}
    for name in re.findall(r'genericsearch\?brand=[^"]*">([^<]+)</a>', page):
        name = html.unescape(name).strip()
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        if slug:
            out[slug] = {"name": name, "slug": slug, "src": url}
    return list(out.values())


COMPANY_SUFFIX = re.compile(r"\s*\((?:formerly|t/a)[^)]*\)|\b(?:ltd|limited|plc|llp|sas|gmbh|b\.?v\.?|inc|"
                            r"co\.?|& co|uk|europe|group|holdings)\b\.?", re.I)


def fdf():
    """FDF manufacturing members: each <p> under the A-Z headings is one member name (no links on the page)."""
    url = "https://www.fdf.org.uk/fdf/about-fdf/members-list/"
    page = fetch(url)
    body = page.split('<h3><a id="a"></a>', 1)[-1]
    out = {}
    for p in re.findall(r"<p>(.*?)</p>", body, re.S):
        name = html.unescape(re.sub(r"<[^>]+>", "", p)).strip()
        if not name or len(name) > 80 or re.search(r"your company|register|becoming|enquire|association|federation|"
                                                   r"council|institute|society|\(\w+\)$", name, re.I):
            continue
        short = re.sub(r"\s+", " ", COMPANY_SUFFIX.sub(" ", name)).strip(" .,&-")
        slug = re.sub(r"[^a-z0-9]+", "-", short.lower()).strip("-")
        if len(slug) >= 3:
            out[slug] = {"name": short, "slug": slug, "src": url}
    return list(out.values())


BFFF_SECTORS = re.compile(r"Producer|Import/Exports|Wholesaler|Foodservice")


def bfff():
    """BFFF members: the members page lists every member with its sector; the detail page links its website."""
    url = "https://bfff.co.uk/members/"
    _, page = http.get(url, timeout=60, headers=UA, max_bytes=5_000_000)
    out = {}
    for name, sector, mb in re.findall(r'data-filter-name="([^"]*)" data-filter-sector="([^"]*)".*?'
                                       r'href="(https://bfff\.co\.uk/members/\?mb=\d+)"', page, re.S):
        name = html.unescape(name).strip()
        if not BFFF_SECTORS.search(sector) or re.search(r"association|federation|institute|council", name, re.I):
            continue
        short = re.sub(r"\s+", " ", COMPANY_SUFFIX.sub(" ", re.split(r"\s+t/a\s+|\s+/\s+", name)[-1])).strip(" .,&-")
        slug = re.sub(r"[^a-z0-9]+", "-", short.lower()).strip("-")
        if len(slug) >= 3:
            out[slug] = {"name": short or name, "slug": slug, "src": mb, "detail": True}
    return list(out.values())


def detail_site(entry):
    """The member's own website from its BFFF detail page: the link beside the laptop icon."""
    _, page = http.get(entry["src"], timeout=30, headers=UA, max_bytes=5_000_000)
    m = re.search(r'fa-laptop".*?<a href="(https?://[^"]+)"', page, re.S)
    if not m or m.start(1) - m.start() > 400:
        return ""
    return emails.normalize_url(html.unescape(m.group(1)))


def check_site(site):
    """A listed website, kept when the homepage reads as food or drink and a page shows a UK address or phone."""
    try:
        final, page = http.get(site, timeout=12)
    except Exception:  # noqa: BLE001
        return ""
    if emails.is_aggregator(final):
        return ""
    summ = gtm_wdc.page_summary(page)
    if gtm_wdc.NOT_FOOD_PAGE.search(summ) or not uk_ipo.food_site(summ + " " + emails.visible_text(page),
                                                                  ub.domain(final).split(".")[0]):
        return ""
    pages = [page]
    for link in emails.contact_links(page, final, limit=3):
        try:
            pages.append(http.get(link, timeout=12)[1])
        except Exception:  # noqa: BLE001
            continue
    return final if any(UK_SIGNAL.search(emails.visible_text(p)) for p in pages) else ""


SOURCES = {"bfff": (bfff, "British Frozen Food Federation members"),
           "clf": (clf, "CLF Wholesale brand list"),
           "fdf": (fdf, "Food and Drink Federation members"),
           "vegsoc": (vegsoc, "Vegetarian Society Approved brand list"),
           "taste_london": (taste_london, "Taste of London artisan producers")}


def page_name(entry):
    try:
        t = re.search(r"<title>(.*?)</title>", fetch(entry["src"]), re.S)
        return html.unescape(t.group(1)).split(" - ")[0].strip() if t else entry["name"]
    except Exception:  # noqa: BLE001
        return entry["name"]


def domain_ok(site, name):
    label = re.sub(r"[^a-z0-9]", "", ub.domain(site).split(".")[0].lower())
    flat = discover.slug(name)
    return len(flat) >= 3 and (flat in label or (len(label) >= 5 and label in flat))


def find(name, dns):
    for d in discover.candidates(name, "")[:16]:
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
        if emails.is_aggregator(final) or not domain_ok(final, name):
            continue
        summ = gtm_wdc.page_summary(page)
        if uk_ipo.NOT_BRAND.search(summ) or gtm_wdc.NOT_FOOD_PAGE.search(summ) or not uk_ipo.food_site(
                summ + " " + emails.visible_text(page), ub.domain(final).split(".")[0]):
            continue
        pages = [page]
        for link in emails.contact_links(page, final, limit=3):
            try:
                pages.append(http.get(link, timeout=12)[1])
            except Exception:  # noqa: BLE001
                continue
        if any(UK_SIGNAL.search(emails.visible_text(p)) for p in pages):
            return final
    return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="vegsoc", choices=sorted(SOURCES))
    ap.add_argument("--max-minutes", type=float, default=100)
    ap.add_argument("--round-size", type=int, default=100)
    ap.add_argument("--workers", type=int, default=16)
    a = ap.parse_args()
    os.makedirs(DIR, exist_ok=True)
    discover.configure(tlds=[".co.uk", ".com", ".uk"], country_code="44", city_word="", postcode_needs_name=False)
    t0 = time.time()
    loader, label = SOURCES[a.source]
    entries = loader()
    done_path = os.path.join(DIR, f"{a.source}_done.jsonl")
    done = {json.loads(line)["slug"] for line in open(done_path)} if os.path.exists(done_path) else set()
    todo = [e for e in entries if e["slug"] not in done]
    ub.log(f"Name-list route ({a.source}): {len(entries)} brands, {len(todo)} still to check")
    dns = discover.DNS()
    mx = validate.MXChecker(os.path.join(ub.CACHE, "mx.jsonl"))
    em_known, dom_known = ub.known()
    pend = os.path.join(DIR, f"{a.source}_pending.jsonl")
    batch = [json.loads(line) for line in open(pend)] if os.path.exists(pend) else []
    for r in batch:
        em_known.add(r["email"])
        dom_known.add(ub.domain(r["website"]))
    stats = {"checked": 0, "site": 0, "new": 0}

    def work(e):
        name = page_name(e) if a.source not in ("clf", "fdf", "bfff") else e["name"]
        time.sleep(0.5)  # gentle on the register
        if e.get("detail"):  # the list links the member's own site
            try:
                listed = detail_site(e)
            except Exception:  # noqa: BLE001
                listed = ""
            site = check_site(listed) if listed else ""
        else:
            site = find(name, dns)
        return e, name, site, (ub.crawl(site) if site else None)

    with cf.ThreadPoolExecutor(a.workers) as ex:
        for e, name, site, rec in gtm_ttb.completed(ex, work, todo, a.workers * 2, t0 + a.max_minutes * 60):
            with open(done_path, "a") as fh:
                fh.write(json.dumps({"slug": e["slug"], "site": site}) + "\n")
            stats["checked"] += 1
            if stats["checked"] % 100 == 0:
                ub.log(f"Name-list ({a.source}): {stats}")
            if not site or not rec or rec["status"] != "ok":
                continue
            stats["site"] += 1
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
            batch.append({"brand": name, "website": rec["final"].split("?")[0].split("#")[0], "email": good[0],
                          "other_emails": "; ".join(good[1:4]), "category": uk_cc.category(d + " " + name),
                          "city": "", "region": "", "country": "UK", "postcode": "", "phone": "",
                          "source_url": src.get(good[0], rec["final"]),
                          "found_via": f"{label} ({e['src']}); " + ("site linked from the member page" if e.get("detail") else
                                                                     "site found from the name") + ", shows a UK address",
                          "mx": "ok", "verified_date": datetime.date.today().isoformat()})
            with open(pend, "a") as fh:
                fh.write(json.dumps(batch[-1]) + "\n")
            if len(batch) >= a.round_size:
                ub.write_round(batch, label)
                batch = []
                open(pend, "w").close()
    if batch:
        ub.write_round(batch, label)
        open(pend, "w").close()
    ub.log(f"Name-list run done ({a.source}): {stats}")


if __name__ == "__main__":
    main()
