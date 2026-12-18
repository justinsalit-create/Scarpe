"""Columbus lane enrichment: Common Crawl archived pages of venue websites that still have no email.

The live site may hide its email (script-built page, form only, page since rebuilt), but the open Common Crawl
archive of the last crawls often holds the venue's contact, about, catering, events or private-party page with
the address printed on it. For each venue domain: ask the public CDX index for archived pages, read up to four
of the best pages by HTTP range request, and keep emails the usual way (own domain or a free-mail box the site
lists, not a no-outreach address, MX-valid; checked by the sweep). Results are cached per domain.
"""
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import uk_cc  # noqa: E402  (warc_html)
from londonfood import emails  # noqa: E402

CRAWLS = ["CC-MAIN-2026-47", "CC-MAIN-2026-43", "CC-MAIN-2026-39"]
INDEX = "https://index.commoncrawl.org/{c}-index?url={d}/*&output=json&limit=400&filter=status:200&fl=url,filename,offset,length,mime"
PAGE = re.compile(r"contact|about|cater|event|private|part(y|ies)|book|reserv|info|location|visit|story|team|press|"
                  r"wholesale|career|job|hire|gift", re.I)
IG = re.compile(r"instagram\.com/([A-Za-z0-9_.]{2,30})/?[\"'?]", re.I)


def _cdx(crawl, dom):
    url = INDEX.format(c=crawl, d=urllib.parse.quote(dom))
    for i in range(3):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return [json.loads(l) for l in r.read().decode().splitlines() if l.strip()]
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return []
            time.sleep(5 * (i + 1))
        except Exception:  # noqa: BLE001
            time.sleep(5 * (i + 1))
    return None


def archive(dom):
    """{"emails": [...], "instagram": [...], "pages": [...]} or None when the index could not be reached."""
    hits = None
    for c in CRAWLS:
        got = _cdx(c, dom)
        if got is None:
            continue
        hits = (hits or []) + [h for h in got if "html" in h.get("mime", "html")]
        if any(PAGE.search(urllib.parse.urlparse(h["url"]).path) for h in got):
            break
    if hits is None:
        return None
    seen, pick = set(), []
    for h in sorted(hits, key=lambda h: (0 if re.search(r"contact", h["url"], re.I) else
                                         1 if PAGE.search(urllib.parse.urlparse(h["url"]).path) else
                                         2 if urllib.parse.urlparse(h["url"]).path in ("", "/") else 3, len(h["url"]))):
        key = urllib.parse.urlparse(h["url"]).path.rstrip("/").lower()
        if key in seen:
            continue
        seen.add(key)
        pick.append(h)
        if len(pick) >= 4:
            break
    out = {"emails": [], "instagram": [], "pages": []}
    for h in pick:
        try:
            html = uk_cc.warc_html(h["filename"], int(h["offset"]), int(h["length"]))
        except Exception:  # noqa: BLE001
            continue
        found = emails.extract_emails(html)
        if found:
            out["pages"].append(h["url"])
        out["emails"] += found
        out["instagram"] += [m for m in IG.findall(html) if m.lower() not in ("p", "explore", "accounts", "reel")]
    out["emails"] = list(dict.fromkeys(out["emails"]))
    out["instagram"] = list(dict.fromkeys(out["instagram"]))
    return out


def columnar(domains, crawls=CRAWLS[:2], log=print):
    """{domain: [(url, warc_filename, offset, length), ...]} from the Parquet URL index (no CDX server needed).
    Up to 4 pages per domain, contact first, then other useful pages, then the homepage."""
    import duckdb
    con = duckdb.connect()
    con.execute("INSTALL httpfs; LOAD httpfs; SET threads=2; SET memory_limit='1500MB'; "
                "SET preserve_insertion_order=false;")
    con.execute("CREATE TABLE d(dom VARCHAR)")
    con.executemany("INSERT INTO d VALUES (?)", [(x,) for x in domains])
    hits = {}
    cdir = os.path.expanduser("~/.foodcontacts-cache/columbus/sources/ccarchive")
    os.makedirs(cdir, exist_ok=True)
    for crawl in crawls:
        cpath = os.path.join(cdir, f"{crawl}.json")
        if os.path.exists(cpath):  # finished crawl from an earlier (interrupted) run
            for dom, hs in json.load(open(cpath)).items():
                lst = hits.setdefault(dom, [])
                lst += [tuple(h) for h in hs][:max(0, 12 - len(lst))]
            log(f"  CC archive {crawl}: from cache")
            continue
        chits = {}
        paths = uk_cc.all_slices(crawl)
        for n, p in enumerate(paths):
            q = f"""SELECT url, url_host_registered_domain, warc_filename, warc_record_offset, warc_record_length
                    FROM read_parquet('{uk_cc.DATA + p}') WHERE url_host_registered_domain IN (SELECT dom FROM d)
                    AND fetch_status = 200 AND content_mime_detected = 'text/html'
                    AND (url_path IN ('/', '') OR regexp_matches(url_path, '(?i){PAGE.pattern}'))"""
            for k in range(4):
                try:
                    for url, dom, fn, off, ln in con.execute(q).fetchall():
                        lst = hits.setdefault(dom, [])
                        if len(lst) < 12:  # a few pages per venue are enough; keeps memory flat
                            lst.append((url, fn, off, ln))
                        cl = chits.setdefault(dom, [])
                        if len(cl) < 12:
                            cl.append((url, fn, off, ln))
                    break
                except Exception:  # noqa: BLE001
                    time.sleep(10 * (k + 1))
            if n % 50 == 0:
                log(f"  CC archive {crawl}: {n}/{len(paths)} index files, {len(hits)} venue domains seen")
        json.dump(chits, open(cpath, "w"))
    out = {}
    for dom, hs in hits.items():
        seen, pick = set(), []
        for h in sorted(hs, key=lambda h: (0 if re.search(r"contact", h[0], re.I) else
                                           1 if PAGE.search(urllib.parse.urlparse(h[0]).path) else
                                           2 if urllib.parse.urlparse(h[0]).path in ("", "/") else 3, len(h[0]))):
            key = urllib.parse.urlparse(h[0]).path.rstrip("/").lower()
            if key in seen or (pick and not PAGE.search(key) and key not in ("",)):
                continue
            seen.add(key)
            pick.append(h)
            if len(pick) >= 4:
                break
        out[dom] = pick
    return out


def read_pages(pages):
    out = {"emails": [], "instagram": [], "pages": []}
    for url, fn, off, ln in pages:
        try:
            html = uk_cc.warc_html(fn, int(off), int(ln))
        except Exception:  # noqa: BLE001
            continue
        found = emails.extract_emails(html)
        if found:
            out["pages"].append(url)
        out["emails"] += found
        out["instagram"] += [m for m in IG.findall(html) if m.lower() not in ("p", "explore", "accounts", "reel")]
    out["emails"] = list(dict.fromkeys(out["emails"]))
    out["instagram"] = list(dict.fromkeys(out["instagram"]))
    return out


class Cache:
    def __init__(self, path):
        self.path, self.d = path, {}
        if os.path.exists(path):
            for l in open(path):
                try:
                    r = json.loads(l)
                    self.d[r["domain"]] = r
                except Exception:  # noqa: BLE001
                    pass

    def get(self, dom):
        return self.d.get(dom)

    def put(self, dom, rec):
        rec = {"domain": dom, **rec}
        self.d[dom] = rec
        with open(self.path, "a") as fh:
            fh.write(json.dumps(rec) + "\n")


if __name__ == "__main__":
    for d in sys.argv[1:]:
        print(d, archive(d))
