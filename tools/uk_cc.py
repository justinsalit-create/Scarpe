"""UK brand lane, route 2: Common Crawl (open web archive) contact pages of .uk food & lifestyle sites.

Common Crawl's columnar index (one Parquet file per slice, 300 slices per crawl) lists every archived page with
the WARC file, offset and length. For each slice: .uk pages fetched with status 200 whose path is a contact /
about / wholesale / trade / press page and whose host name has a food, drink or lifestyle word. One page per
site (contact first). The archived page is read with an HTTP range request from data.commoncrawl.org; the brand
site itself is not touched at this step. Emails must be on the site's own domain (or a free-mail box shown on
it) and pass an MX check, then the live homepage is fetched once to confirm the site is still up.

Same dedupe and output as tools/uk_brands.py (round files in results/uk/, shared numbering and git lock).
Progress per slice is kept in ~/.foodcontacts-cache/uk/cc_done.json, so the loop resumes where it stopped.
"""
import argparse
import concurrent.futures as cf
import datetime
import gzip
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
from londonfood import emails, http, overture, validate  # noqa: E402
import uk_brands as ub  # noqa: E402

CRAWLS = ["CC-MAIN-2026-47", "CC-MAIN-2026-43", "CC-MAIN-2026-39", "CC-MAIN-2026-34", "CC-MAIN-2026-30",
          "CC-MAIN-2026-25", "CC-MAIN-2026-21", "CC-MAIN-2026-17", "CC-MAIN-2026-12", "CC-MAIN-2026-08",
          "CC-MAIN-2026-04", "CC-MAIN-2025-51", "CC-MAIN-2025-47", "CC-MAIN-2025-43", "CC-MAIN-2025-38", "CC-MAIN-2025-33",
          "CC-MAIN-2025-30", "CC-MAIN-2025-26", "CC-MAIN-2025-21", "CC-MAIN-2025-18", "CC-MAIN-2025-13",
          "CC-MAIN-2025-08", "CC-MAIN-2025-05", "CC-MAIN-2024-51", "CC-MAIN-2024-46", "CC-MAIN-2024-42",
          "CC-MAIN-2024-38", "CC-MAIN-2024-33", "CC-MAIN-2024-30", "CC-MAIN-2024-26", "CC-MAIN-2024-22",
          "CC-MAIN-2024-18", "CC-MAIN-2024-10", "CC-MAIN-2023-50", "CC-MAIN-2023-40", "CC-MAIN-2023-23",
          "CC-MAIN-2023-14", "CC-MAIN-2023-06"]
DATA = "https://data.commoncrawl.org/"
DONE = os.path.join(ub.CACHE, "cc_done.json")
LONG_WORDS = (r"foods?|bakery|bakehouse|baker|brew|distill|spirits|whisky|whiskey|vodka|chocolat|cocoa|coffee|"
              r"roaster|deli|farmshop|cheese|dairy|spice|sauce|chilli|honey|cakes?|drinks?|wines?|vineyard|cider|"
              r"juice|snack|organic|vegan|nutrition|protein|granola|preserve|pickle|kombucha|fudge|sweets|"
              r"confection|biscuit|cookie|pasta|bread|butcher|smokehouse|crisps|popcorn|larder|pantry|grocer|"
              r"skincare|soap|candle|botanic|apothecary|gelato|icecream|creamery|patisserie|ferment|tonic|syrup|"
              r"mead|beer|brewery|mustard|olive|flour|catering|treats|kitchen|cookery|chef|bistro|cafe|tearoom")
SHORT_WORDS = r"gin|tea|ale|rum|pie|oil|oat|nut|nuts|jam|ice"
HOST_WORDS = (f"({LONG_WORDS})|(^|[.-])({SHORT_WORDS})|({SHORT_WORDS})([.-]|$)")
FOOD_PAGE = re.compile(r"\b(food|foods|drink|drinks|taste|flavou?r|recipe|ingredient|delicious|chocolate|coffee|"
                       r"beer|ale|gin|whisky|wine|cider|bake|baked|bakery|cake|cheese|honey|sauce|spice|snack|"
                       r"organic|vegan|gluten|tea|brew|distill|roast|menu|deli|farm|butcher|skincare|soap|candle|"
                       r"handmade|artisan|stockist|wholesale|shop now|add to basket|our range|products?)\b", re.I)
PATH = r"(?i)/(contact|about|wholesale|trade|stockist|press|get-in-touch|enquir)"
CATS = [("Spirits", r"gin|distill|spirit|whisk|vodka|rum"), ("Beer & cider", r"brew|ale|beer|cider|hops|mead"),
        ("Wine", r"wine|vineyard"), ("Coffee & tea", r"coffee|roast|tea\b|kombucha"),
        ("Chocolate & confectionery", r"chocolat|choc|cocoa|fudge|sweet|confection"),
        ("Bakery", r"bake|bread|cake|biscuit|cookie|patisserie|pie"),
        ("Beauty & personal care", r"beauty|skin|soap|cosmetic|apothecary|botanic"),
        ("Home & lifestyle", r"candle"), ("Cheese & dairy", r"cheese|dairy|creamery|gelato|icecream"),
        ("Drinks", r"drink|juice|tonic|syrup|water"), ("Speciality food", r".")]
NOT_HOST = re.compile(r"vape|ecig|cbd|lawyer|solicitor|legal|boiler|plumb|heating|recruit|talent|dental|clinic|"
                      r"estate|property|lettings|insurance|garage|motor|tyre|roof|builder|cleaning|school|"
                      r"academy|museum|council|church|hotel|holiday|cottage|events|fair|festival|dogfood|pet|office|stationer|workwear|casino|newsservice|nutrition|photograph|foodwrite|balms|vitatech|wraps\b|partywholesale|magpie")
NAME_RX = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)


def slices(crawl):
    """Index files holding .uk hosts (found from Parquet footer stats; cached)."""
    known = os.path.join(ub.CACHE, "cc_uk_slices.json")
    if os.path.exists(known):
        got = json.load(open(known)).get(crawl)
        if got is not None:
            return got
    got = uk_slices(crawl)
    data = json.load(open(known)) if os.path.exists(known) else {}
    data[crawl] = got
    json.dump(data, open(known, "w"))
    return got


def uk_slices(crawl):
    """Index files whose url_host_tld row-group statistics include 'uk' (reads only Parquet footers)."""
    import duckdb
    con = duckdb.connect()
    con.execute("INSTALL httpfs; LOAD httpfs;")
    out = []
    for p in all_slices(crawl):
        for i in range(3):
            try:
                rows = con.execute(f"""SELECT min(stats_min_value), max(stats_max_value) FROM parquet_metadata('{DATA + p}')
                                       WHERE path_in_schema = 'url_host_tld'""").fetchall()
                lo, hi = rows[0]
                if lo is not None and lo <= "uk" <= hi:
                    # only keep files where some row group actually spans 'uk'
                    n = con.execute(f"""SELECT count(*) FROM parquet_metadata('{DATA + p}') WHERE path_in_schema = 'url_host_tld'
                                        AND stats_min_value <= 'uk' AND stats_max_value >= 'uk'""").fetchone()[0]
                    if n:
                        out.append(p)
                break
            except Exception:  # noqa: BLE001
                time.sleep(5)
    ub.log(f"CC {crawl}: {len(out)} index slices hold .uk hosts")
    return out


def all_slices(crawl):
    with urllib.request.urlopen(DATA + f"crawl-data/{crawl}/cc-index-table.paths.gz", timeout=60) as r:
        paths = gzip.decompress(r.read()).decode().split()
    return [p for p in paths if "subset=warc" in p]


def query(con, path):
    sql = f"""SELECT url, url_host_registered_domain AS dom, warc_filename, warc_record_offset, warc_record_length
              FROM read_parquet('{DATA + path}')
              WHERE url_host_tld = 'uk' AND fetch_status = 200 AND content_mime_detected = 'text/html'
                AND regexp_matches(url_path, '{PATH}')
                AND regexp_matches(url_host_registered_domain, '{HOST_WORDS}')"""
    best = {}
    for url, dom, fn, off, ln in con.execute(sql).fetchall():
        score = 0 if re.search(r"(?i)contact|get-in-touch|enquir", url) else 1
        if dom not in best or score < best[dom][0]:
            best[dom] = (score, url, fn, off, ln)
    return {d: v[1:] for d, v in best.items()}


def warc_html(fn, off, ln):
    req = urllib.request.Request(DATA + fn, headers={"Range": f"bytes={off}-{off + ln - 1}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = gzip.decompress(r.read())
    parts = raw.split(b"\r\n\r\n", 2)
    return (parts[2] if len(parts) > 2 else raw).decode("utf-8", "replace")


def category(text, lane="food"):
    if lane == "lifestyle":
        for c, rx in (("Jewellery", r"jewel"), ("Fashion", r"cloth|apparel|fashion|knit|wool|tweed|cashmere|leather|wear"),
                      ("Beauty & personal care", r"beauty|skin|soap|cosmetic|perfume|fragrance|parfum|hair|body|aroma")):
            if re.search(rx, text, re.I):
                return c
        return "Home & lifestyle"
    for c, rx in CATS:
        if re.search(rx, text, re.I):
            return c
    return "Speciality food"


LIFE_HOST = (r"jewel|ceramic|pottery|potter|knit|wool|yarn|leather|homeware|interiors|linen|textile|stationery|"
             r"perfume|fragrance|parfum|beauty|cosmetic|haircare|bodycare|aromatherapy|gifts|handmade|lifestyle|"
             r"clothing|apparel|fashion|accessories|candles|soaps|skincare|tableware|glassware|weaving|tweed|cashmere")
LIFE_PAGE = re.compile(r"\b(handmade|hand made|made in|collection|collections|shop|basket|cart|jewellery|jewelry|ceramic|"
                       r"ceramics|candle|candles|gift|gifts|stockist|stockists|wholesale|products?|designed|craft|"
                       r"crafted|natural|organic|sustainable|ethical|leather|wool|knit|knitwear|linen|cotton|fragrance|"
                       r"skin|skincare|beauty|homeware|interiors|delivery|returns|size guide|new in|bestsellers?)\b", re.I)


def main():
    global HOST_WORDS, FOOD_PAGE, DONE
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-minutes", type=float, default=100)
    ap.add_argument("--round-size", type=int, default=200)
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--lane", choices=["food", "lifestyle"], default="food")
    a = ap.parse_args()
    # Retired 2026-12-30 (robots audit): data.commoncrawl.org robots.txt has "User-Agent: * / Disallow: /". Its
    # comment says the disallow is for crawlers and data downloads over https are welcome, but the standing rule
    # skips any host whose robots.txt disallows *, so no more archive reads. Every slice was already done; rows kept.
    ub.log("CC route: retired 2026-12-30 (data.commoncrawl.org robots.txt disallows *)")
    return
    t0 = time.time()
    tag = ""
    if a.lane == "lifestyle":  # lifestyle product makers: own host and page words, own progress files
        HOST_WORDS, FOOD_PAGE, tag = LIFE_HOST, LIFE_PAGE, "_lifestyle"
        DONE = os.path.join(ub.CACHE, "cc_done_lifestyle.json")
    mx = validate.MXChecker(os.path.join(ub.CACHE, "mx.jsonl"))
    em_known, dom_known = ub.known()
    ov = os.path.join(ub.CACHE, "overture_gb_brands.json")
    if os.path.exists(ov):  # the Overture route owns these sites
        dom_known |= {ub.domain(p["website"]) for p in json.load(open(ov)) if p.get("website")}
    done = json.load(open(DONE)) if os.path.exists(DONE) else {"slices": [], "domains": []}
    dom_done = set(done["domains"])
    con = overture.connect()
    con.execute("SET memory_limit='1500MB'; SET preserve_insertion_order=false;")  # several routes share 16 GB
    pending = os.path.join(ub.CACHE, f"cc_pending{tag}.jsonl")
    batch = [json.loads(l) for l in open(pending)] if os.path.exists(pending) else []
    ub.log(f"CC route: dedupe base {len(em_known)} emails, {len(dom_known)} domains; {len(done['slices'])} slices done")

    def work(item):
        dom, (url, fn, off, ln) = item
        try:
            page = warc_html(fn, off, ln)
        except Exception:  # noqa: BLE001
            return dom, url, None, ""
        return dom, url, page, ""

    for crawl in CRAWLS:
        for path in slices(crawl):
            if path in done["slices"]:
                continue
            if time.time() - t0 > a.max_minutes * 60:
                ub.log("CC route: time limit")
                return
            try:
                cands = query(con, path)
            except Exception as e:  # noqa: BLE001
                ub.log(f"CC slice failed ({e}); skipping for now")
                continue
            items = [(d, v) for d, v in cands.items() if d not in dom_known and d not in dom_done
                     and not NOT_HOST.search(d)]
            found = 0
            with cf.ThreadPoolExecutor(a.workers) as ex:
                for dom, url, page, _ in ex.map(work, items):
                    dom_done.add(dom)
                    if not page:
                        continue
                    text = emails.visible_text(page)
                    if len({m.lower() for m in FOOD_PAGE.findall(text[:100_000])}) < 5:
                        continue  # not a food, drink or lifestyle business
                    found_e = emails.extract_emails(page)
                    good = [e for e in emails.valid_emails(found_e, [f"https://{dom}"])
                            if not emails.NO_OUTREACH.search(e) and e not in em_known]
                    good = sorted(dict.fromkeys(good), key=ub.rank)
                    good = [e for e in good if mx.check(e) == "valid"]
                    if not good:
                        continue
                    live = ub.crawl(f"https://{dom}/")  # still up today?
                    if live["status"] != "ok":
                        continue
                    pc = re.search(r"\b[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}\b", text)
                    t = NAME_RX.search(live.get("title") and f"<title>{live['title']}</title>" or page)
                    name = re.split(r"\s+[|\-–:]\s+", re.sub(r"\s+", " ", t.group(1)).strip())[0][:80] if t else dom
                    if name.lower() in ("home", "homepage", "welcome", "contact", "contact us", ""):
                        name = dom
                    em_known.update(good)
                    dom_known.add(dom)
                    site = urllib.parse.urlunparse(urllib.parse.urlparse(live["final"])._replace(query="", fragment=""))
                    batch.append({"brand": name, "website": site, "email": good[0], "other_emails": "; ".join(good[1:4]),
                                  "category": category(dom + " " + name, a.lane), "city": "", "region": "", "country": "UK",
                                  "postcode": pc.group(0) if pc else "", "phone": "", "source_url": url,
                                  "found_via": f"Common Crawl {crawl} contact page" + (" (lifestyle)" if a.lane == "lifestyle" else ""), "mx": "ok",
                                  "verified_date": datetime.date.today().isoformat()})
                    found += 1
                    with open(pending, "a") as fh:
                        fh.write(json.dumps(batch[-1]) + "\n")
                    if len(batch) >= a.round_size:
                        ub.write_round(batch, "Common Crawl")
                        batch = []
                        open(pending, "w").close()
            done["slices"].append(path)
            done["domains"] = sorted(dom_done)
            json.dump(done, open(DONE, "w"))
            ub.log(f"CC {crawl} slice {len(done['slices'])}: {len(cands)} food-word UK sites, {len(items)} new, +{found} brands")
    if batch:
        ub.write_round(batch, "Common Crawl")
        open(pending, "w").close()


if __name__ == "__main__":
    main()
