"""UK brand lane route: brands hiring marketing staff, from schema.org JobPosting markup.

Source: Web Data Commons 2024-12 schema.org extraction, class JobPosting (open research data built from Common
Crawl, published by the University of Mannheim; robots.txt allows all). Each job page's own markup carries the
job title, the hiring organisation (name, often its url or sameAs) and the job location. Kept: postings whose
title is a marketing, brand, social, partnerships, PR or content role, located in the UK (addressCountry GB/UK
or a .uk page). The hiring organisation's website is its own published url/sameAs, else the careers page's own
domain when that domain carries the organisation's name, else a name-built domain kept only when its pages print
the company name with Ltd/Limited/plc and a UK address (same test as the IPO route). Recruiters and job boards
are not taken as the employer's site.

The site then goes through the show route's check (homepage reads as food or drink, UK address or +44 on the
site, email on the site's own domain, MX-checked, deduped against the UK list, suppression and send-ready list).
Research only: no applications, no sends, no form submissions.
"""
import argparse
import concurrent.futures as cf
import datetime
import gzip
import html
import json
import os
import re
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import gtm_ttb  # noqa: E402
import uk_brands as ub  # noqa: E402
import uk_cc  # noqa: E402
import uk_ipo  # noqa: E402
import uk_shows  # noqa: E402
from londonfood import discover, emails, validate  # noqa: E402

BASE = "https://data.dws.informatik.uni-mannheim.de/structureddata/2024-12/quads/classspecific/JobPosting/"
NPARTS = 14
DIR = os.path.join(ub.CACHE, "wdc_jobs")
DONE = os.path.join(DIR, "done.json")
CANDS = os.path.join(DIR, "candidates.jsonl")
CHECKED = os.path.join(DIR, "checked.jsonl")
LABEL = "Brands hiring marketing staff (schema.org JobPosting, Web Data Commons)"

QUAD = re.compile(r'^(\S+) <https?://schema\.org/([A-Za-z]+)> ("(?:[^"\\]|\\.)*"\S*|<[^>]*>|_:\S+) <([^>]*)>')
MARKETING = re.compile(r"\bmarketing\b|\bbrand (?:manager|executive|director|lead|assistant|ambassador|activation)|"
                       r"\bsocial media\b|\bpartnerships?\b|\bcommunications?\b|\bpr (?:manager|executive|officer)|"
                       r"\bpublic relations\b|\bcontent (?:creator|manager|executive)|\binfluencer|\bcommunity manager|"
                       r"\becommerce\b|\be-commerce\b|\bgrowth (?:manager|lead)|\bcategory manager|\btrade marketing",
                       re.I)
UK_COUNTRY = re.compile(r"^(?:gb|gbr|uk|united kingdom|great britain|england|scotland|wales|northern ireland)$", re.I)
# Recruiters, job boards and ATS hosts publish other firms' jobs: never the employer's own site.
NOT_EMPLOYER = re.compile(r"recruit|appointment|hiring|vacanc|remote|jobs?\b|jobs?[.-]|careers?[.-]|talent|staffing|resourcing|personnel|"
                          r"workday|greenhouse|lever\.co|smartrecruiters|teamtailor|workable|bamboohr|icims|"
                          r"jobvite|applytojob|hirehive|pinpoint|indeed|reed\.co|totaljobs|linkedin|glassdoor|"
                          r"caterer\.com|cv-library|guardian|thegrocer|foodmanufacture|adzuna|monster|ziprecruiter|"
                          r"\.gov\.uk|nhs\.uk|\.ac\.uk|\.sch\.uk|police|council", re.I)


# Job boards often hide the employer ("Fashion brand", "Luxury retailer", "Our client"): no name to look up.
ANON = re.compile(r"\b(?:brand|retailer|retail|client|company|confidential|business|employer|group|manufacturer|"
                  r"organisation|organization|start-?up|agency|fmcg|leading|global|national|independent)s?$|^(?:our|a|an)\b",
                  re.I)


def lit(o):
    if o.startswith('"'):
        s = o[1:o.rfind('"')]
        try:
            return json.loads('"' + s + '"').strip()
        except ValueError:
            return s.replace('\\"', '"').strip()
    return o.strip("<>")


def postings(lines, page):
    """JobPosting records on one page: title, organisation name/url/sameAs, country."""
    props = {}
    for s, p, o in lines:
        props.setdefault(s, {}).setdefault(p, []).append(o)
    out = []
    for s, pr in props.items():
        if "hiringOrganization" not in pr or "title" not in pr:
            continue
        title = html.unescape(html.unescape(lit(pr["title"][0])))
        if not MARKETING.search(title):
            continue
        org = props.get(pr["hiringOrganization"][0], {})
        name = lit(org["name"][0]) if org.get("name") else (lit(pr["hiringOrganization"][0])
                                                            if pr["hiringOrganization"][0].startswith('"') else "")
        urls = [lit(u) for k in ("url", "sameAs") for u in org.get(k, [])]
        country = ""
        for loc in pr.get("jobLocation", []):
            for addr in props.get(loc, {}).get("address", []):
                for c in props.get(addr, {}).get("addressCountry", []):
                    country = lit(props.get(c, {}).get("name", [c])[0]) if c.startswith("_:") else lit(c)
        out.append({"title": title, "org": html.unescape(html.unescape(name)), "urls": urls, "country": country, "page": page})
    return out


def scan(part):
    """Stream one part file; return marketing postings in the UK."""
    found = []
    cur, lines = None, []
    req = urllib.request.Request(BASE + part, headers={"User-Agent": "foodcontacts-research/1.0"})
    with urllib.request.urlopen(req, timeout=900) as r, gzip.GzipFile(fileobj=r) as g:
        for raw in g:
            m = QUAD.match(raw.decode("utf-8", "replace"))
            if not m:
                continue
            s, p, o, page = m.groups()
            if page != cur:
                if lines:
                    found += postings(lines, cur)
                cur, lines = page, []
            lines.append((s, p, o))
        if lines:
            found += postings(lines, cur)
    return [f for f in found if UK_COUNTRY.match(f["country"] or "")
            or (not f["country"] and ub.domain(f["page"]).endswith(".uk"))]


def employer_site(c):
    """The organisation's own published url, else the careers page's own domain when it carries the org name."""
    for u in c["urls"]:
        if u.startswith("http") and not uk_shows.SOCIAL.search(u) and not NOT_EMPLOYER.search(ub.domain(u)) \
                and not emails.is_aggregator(u):
            return "https://" + ub.domain(u) + "/"
    d = ub.domain(c["page"])
    key = discover.slug(uk_ipo.core(c["org"]))
    if c["org"] and len(key) >= 5 and not ANON.search(c["org"].strip()) and not NOT_EMPLOYER.search(d) and key[:12] in d.replace("-", "").replace(".", ""):
        return f"https://{d}/"
    return ""


def gather(max_minutes):
    t0 = time.time()
    os.makedirs(DIR, exist_ok=True)
    done = json.load(open(DONE)) if os.path.exists(DONE) else []
    for i in range(NPARTS):
        part = f"part_{i}.gz"
        if part in done:
            continue
        if time.time() - t0 > max_minutes * 60:
            break
        try:
            rows = scan(part)
        except Exception as e:  # noqa: BLE001
            ub.log(f"Jobs route: {part} failed ({str(e)[:120]})")
            continue
        with open(CANDS, "a") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")
        done.append(part)
        json.dump(done, open(DONE, "w"))
        ub.log(f"Jobs route: {part} scanned, {len(rows)} UK marketing postings")
    return len(done) == NPARTS


def entries():
    """One entry per employer (deduped by org name / site)."""
    seen, out = set(), []
    if not os.path.exists(CANDS):
        return out
    for line in open(CANDS):
        c = json.loads(line)
        org = c["org"]
        if not org or NOT_EMPLOYER.search(org) or uk_ipo.NOT_BRAND.search(org) or ANON.search(org.strip()) or \
                re.search(r"school|academy|college|universit|trust\b|nursery|charity|hospice|council|nhs", org, re.I):
            continue
        key = discover.slug(uk_ipo.core(org))
        if len(key) < 3 or key in seen:
            continue
        seen.add(key)
        out.append({"name": org, "website": employer_site(c), "src": c["page"], "title": c["title"]})
    return out


def resolve(e, dns):
    """No published site: try name-built domains, kept only when the site prints the company name with Ltd."""
    if e["website"]:
        return e
    o = {"owner": uk_ipo.core(e["name"]) + " Ltd", "postcode": "", "marks": [uk_ipo.core(e["name"])]}
    try:
        e["website"] = uk_ipo.find(o, dns)
    except Exception:  # noqa: BLE001
        e["website"] = ""
    return e


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-minutes", type=float, default=100)
    ap.add_argument("--workers", type=int, default=10)
    a = ap.parse_args()
    t0 = time.time()
    complete = gather(a.max_minutes * 0.7)
    checked = {json.loads(l)["name"] for l in open(CHECKED)} if os.path.exists(CHECKED) else set()
    todo = [e for e in entries() if e["name"] not in checked]
    ub.log(f"Jobs route: {len(todo)} UK employers hiring marketing staff to check "
           f"({'all parts scanned' if complete else 'scan continuing'})")
    if not todo:
        return
    discover.configure(tlds=[".co.uk", ".com", ".uk"], country_code="44", city_word="", postcode_needs_name=False)
    dns = discover.DNS()
    mx = validate.MXChecker(os.path.join(ub.CACHE, "mx.jsonl"))
    em_known, dom_known = ub.known()
    batch, stats = [], {"employers": len(todo), "site": 0, "ok": 0, "new": 0}

    def work(e):
        if not e["website"]:
            resolve(e, dns)
        if not e["website"]:
            return e, None
        return uk_shows.check(e)

    deadline = t0 + a.max_minutes * 60
    with cf.ThreadPoolExecutor(a.workers) as ex, open(CHECKED, "a") as ck:
        for e, rec in gtm_ttb.completed(ex, work, todo, a.workers * 2, deadline):
            ck.write(json.dumps({"name": e["name"], "website": e["website"], "ok": bool(rec)}) + "\n")
            ck.flush()
            stats["site"] += bool(e["website"])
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
                          "found_via": f"{LABEL}: hiring a '{e['title'][:60]}' ({e['src'][:120]}); "
                                       "email published on the brand's own site, UK address on site",
                          "mx": "ok", "verified_date": datetime.date.today().isoformat()})
    if batch:
        ub.write_round(batch, LABEL)
    ub.log(f"Jobs route done: {stats}")


if __name__ == "__main__":
    main()
