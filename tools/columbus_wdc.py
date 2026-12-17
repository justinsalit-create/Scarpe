"""Columbus lane source: Web Data Commons schema.org extractions (open research data built from Common Crawl).

Restaurant and LocalBusiness markup that venues publish on their own sites, with a postal address. Kept: an
address with a Columbus-area ZIP (430xx-433xx) or in Ohio, and (for LocalBusiness) a food type or food word in
the name. Each record gives name, website (the page's site), phone, address, town and any published email; the
sweep then matches it to the master like the official lists (phone, site, name in the same town).

Part files are streamed one by one and each part's result is cached, so the harvest resumes across runs.
"""
import gzip
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

BASE = "https://data.dws.informatik.uni-mannheim.de/structureddata/2024-12/quads/classspecific/"
PARTS = {"Restaurant": 11, "LocalBusiness": 176}
DIR = os.path.expanduser("~/.foodcontacts-cache/columbus/sources/wdc")
LINE = re.compile(r'^(\S+) <http://(?:schema\.org/|www\.w3\.org/1999/02/22-rdf-syntax-ns#)(\w+)> (?:"((?:[^"\\]|\\.)*)"\S*|<([^>]*)>|(_:\S+)) <([^>]*)>')
FOOD_TYPE = re.compile(r"Restaurant|Food|Bakery|BarOrPub|Brewery|Cafe|Coffee|Winery|Distillery|IceCream|"
                       r"Caterer|Catering|Diner|Pizzeria|Deli|Butcher|Grocery|Farm|Market|Tavern|Bistro", re.I)
KEEP_PROPS = {"type", "name", "telephone", "email", "address", "url", "postalCode", "addressLocality",
              "addressRegion", "streetAddress"}


def _flush(page, nodes, cls, food_words, out):
    for sid, n in nodes.items():
        types = " ".join(n.get("type", []))
        if not n.get("name") or not n.get("address"):
            continue
        a = nodes.get(n["address"][0], {})
        pc = (a.get("postalCode") or [""])[0]
        region = (a.get("addressRegion") or [""])[0].strip().lower()
        if not (re.match(r"43[0-3]\d\d", pc) or region in ("oh", "ohio")):
            continue
        name = n["name"][0]
        if cls != "Restaurant" and not (FOOD_TYPE.search(types) or food_words.search(name.lower())):
            continue
        site = (n.get("url") or [page])[0]
        if not site.startswith("http"):
            site = page
        p = urllib.parse.urlparse(site)
        out.append({"name": name, "website": f"{p.scheme}://{p.netloc}/", "phone": (n.get("telephone") or [""])[0],
                    "email": (n.get("email") or [""])[0].replace("mailto:", "").strip().lower(),
                    "address": ", ".join(x for x in ((a.get("streetAddress") or [""])[0],
                                                     (a.get("addressLocality") or [""])[0], pc) if x),
                    "city": (a.get("addressLocality") or [""])[0].strip(), "category": "Restaurant",
                    "source": f"Web Data Commons schema.org {cls}", "page": page})


def stream(cls, part, food_words):
    out, page, nodes = [], None, {}
    with urllib.request.urlopen(urllib.request.Request(BASE + f"{cls}/part_{part}.gz"), timeout=600) as r:
        with gzip.GzipFile(fileobj=r) as g:
            for raw in g:
                m = LINE.match(raw.decode("utf-8", "replace"))
                if not m:
                    continue
                subj, prop, lit, iri, blank, graph = m.groups()
                if graph != page:
                    if page:
                        _flush(page, nodes, cls, food_words, out)
                    page, nodes = graph, {}
                if prop not in KEEP_PROPS:
                    continue
                val = lit if lit is not None else (iri or blank)
                if prop == "type":
                    val = val.rsplit("/", 1)[-1]
                nodes.setdefault(subj, {}).setdefault(prop, []).append(val.encode().decode("unicode_escape", "ignore")
                                                                       if lit and "\\u" in lit else val)
            if page:
                _flush(page, nodes, cls, food_words, out)
    return out


def harvest(food_words, max_minutes=60, log=print):
    """(records, complete). Streams parts not yet cached until the time budget runs out."""
    os.makedirs(DIR, exist_ok=True)
    t0, recs, complete = time.time(), [], True
    for cls, n in PARTS.items():
        for part in range(n):
            path = os.path.join(DIR, f"{cls}_{part}.json")
            if not os.path.exists(path):
                if time.time() - t0 > max_minutes * 60:
                    complete = False
                    continue
                try:
                    got = stream(cls, part, food_words)
                except Exception as e:  # noqa: BLE001
                    log(f"  WDC {cls} part {part} failed ({e}); retry next run")
                    complete = False
                    continue
                json.dump(got, open(path, "w"))
                log(f"  WDC {cls} part {part}: {len(got)} Ohio food records")
            recs += json.load(open(path))
    seen, uniq = set(), []
    for r in recs:
        k = (r["name"].lower(), r["website"])
        if k not in seen:
            seen.add(k)
            uniq.append(r)
    return uniq, complete


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    rx = re.compile(r"restaurant|food|bakery|coffee|cafe|bar\b|pub|grill|pizza|brew|winery|distill|tavern|deli")
    t = time.time()
    got = stream("Restaurant", 0, rx)
    print(len(got), "records in", round(time.time() - t), "s")
    for r in got[:15]:
        print(r)
