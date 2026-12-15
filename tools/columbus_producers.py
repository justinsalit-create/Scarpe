"""Ohio State University "Local Food Producers" directory (u.osu.edu/localfoodproducers), one page per county.

Each entry is an <h2> name followed by <p> lines: contact person, address, email, phone, website, about.
Only the counties of the Columbus 1-hour ring are read. Returns plain dicts; the sweep decides what to add.
"""
import html
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from londonfood import http  # noqa: E402

BASE = "https://u.osu.edu/localfoodproducers/{}-county/"
CACHE = os.path.expanduser("~/.foodcontacts-cache/columbus/sources/osu_producers.json")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"\(?\b\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b")
CITY = re.compile(r"([A-Z][A-Za-z .'-]+?),?\s+(?:OH|Ohio)\b")


def text(s):
    return html.unescape(re.sub(r"<[^>]+>", " ", s)).replace("\xa0", " ").strip()


def parse(page, county):
    body = page.split('class="entry-content"', 1)[-1].split("</article>", 1)[0]
    out = []
    for block in re.split(r"<h2[^>]*>", body)[1:]:
        name, _, rest = block.partition("</h2>")
        name = re.sub(r"\s+", " ", text(name))
        lines = [re.sub(r"\s+", " ", text(p)) for p in re.findall(r"<p[^>]*>(.*?)</p>", rest, re.S)]
        lines = [l for l in lines if l]
        joined = "\n".join(lines)
        site = ""
        for l in lines:
            m = re.match(r"(?i)\s*website[^:]*:\s*(.+)", l)
            if m:
                cand = re.findall(r"(?:https?://)?(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|net|org|farm|us|biz|info|co)\b[^\s,;]*",
                                  m.group(1), re.I)
                cand = [c for c in cand if not re.search(r"facebook|instagram|twitter|localharvest", c, re.I)]
                if cand:
                    site = cand[0] if cand[0].startswith("http") else "https://" + cand[0]
        addr = next((l for l in lines if re.search(r"\b(OH|Ohio)\b", l) and re.search(r"\d", l)), "")
        if not addr:  # street and city on separate lines
            for i, l in enumerate(lines[:-1]):
                if re.match(r"\d+ ", l) and CITY.search(lines[i + 1]):
                    addr = f"{l}, {lines[i + 1]}"
                    break
        m = CITY.search(addr.split(":", 1)[-1]) if addr else None
        city = m.group(1).split(",")[-1].strip() if m else ""
        out.append({"name": name, "county": county, "address": re.sub(r"(?i)^address:\s*", "", addr),
                    "city": city, "emails": list(dict.fromkeys(e.rstrip(".").lower() for e in EMAIL.findall(joined))),
                    "phone": (PHONE.findall(joined) or [""])[0], "website": site,
                    "about": " ".join(l for l in lines if l.lower().startswith("about"))[:300]})
    return out


def harvest(counties):
    cache = json.load(open(CACHE)) if os.path.exists(CACHE) else {}
    for c in counties:
        if c in cache:
            continue
        try:
            _, page = http.get(BASE.format(c.lower().replace(" ", "-")), timeout=30)
            cache[c] = parse(page, c)
        except Exception as e:  # noqa: BLE001 - one bad county page must not stop the rest
            print(f"OSU producers {c}: {e}", file=sys.stderr)
            continue
        os.makedirs(os.path.dirname(CACHE), exist_ok=True)
        json.dump(cache, open(CACHE, "w"))
    return [e for c in counties for e in cache.get(c, [])]


if __name__ == "__main__":
    rows = harvest(sys.argv[1:] or ["Franklin", "Licking"])
    for r in rows:
        print(r["county"], "|", r["name"], "|", r["city"], "|", r["emails"], "|", r["website"])
    print(len(rows), "entries,", sum(bool(r["emails"]) for r in rows), "with email")
