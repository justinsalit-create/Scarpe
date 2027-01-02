"""UK brand lane route: brands hiring marketing staff, from a public job board's own job pages.

Source (2027-01-02): Escape the City (escapethecity.org), a UK job board for purpose-led employers. robots.txt
is "User-agent: * / Disallow:" with no AI-use signal (checked 2027-01-02); every job page is listed in its public
/sitemap.xml as /opportunity/<id>-<title>-at-<employer>. Each job page prints the job title, the hiring
organisation, the job location and a "Visit Website" link to the organisation's own site. Kept: job titles that
read as marketing, brand, social, partnerships, PR, content, community or ecommerce roles (uk_jobs.MARKETING),
located in the UK or with no country given. The employer's website then goes through the show route's check
(homepage reads as food or drink, UK address or +44 on the site, email on the site's own domain, MX-checked,
deduped against the UK list, suppression and send-ready list).

Tried the same day and skipped: jobs.thegrocer.co.uk, jobs.foodmanufacture.co.uk, workinstartups.com and
naturalproducts.co.uk answer 403 to robots.txt; siba.co.uk/jobs and jobs.campaignlive.co.uk publish AI-use
restrictions; findajob.dwp.gov.uk search redirects to a robots-disallowed path; jobs.thespiritsbusiness.com has
no live postings (empty jobs.rss); jobs.marketingweek.com and jobs.thedrum.com did not answer.
Research only: no applications, no sends, no form submissions.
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
import uk_brands as ub  # noqa: E402
import uk_cc  # noqa: E402
import uk_jobs  # noqa: E402
import uk_shows  # noqa: E402
from uk_namelist import fetch  # noqa: E402  (robots.txt checked on every listing fetch)
from londonfood import emails, validate  # noqa: E402

ETC = "https://www.escapethecity.org"
DIR = os.path.join(ub.CACHE, "jobboards")
PAGES = os.path.join(DIR, "escapethecity_pages.jsonl")
LABEL = "Brands hiring marketing staff (Escape the City job board)"
OPP = re.compile(r"<loc>\s*(" + re.escape(ETC) + r"/opportunity/\d+-([a-z0-9-]+))\s*</loc>")
UK_LOC = re.compile(r"\b(?:united kingdom|uk|gb|gbr|england|scotland|wales|northern ireland|london|manchester|bristol|"
                    r"edinburgh|glasgow|leeds|birmingham|brighton|cardiff|belfast)\b", re.I)
# A location naming only another country is left out; anything else (a UK town, "hybrid", blank) goes to the
# site check, which needs a UK address or +44 on the brand's own site.
FOREIGN = re.compile(r"\b(?:united states|usa|us|[A-Z][a-z]+,? (?:CA|NY|TX|IL|MA|WA|CO|FL)|canada|germany|france|paris|"
                     r"netherlands|amsterdam|spain|madrid|barcelona|berlin|hamburg|munich|italy|milan|new york|"
                     r"san francisco|california|australia|sydney|melbourne|singapore|india|kenya|uganda|rwanda|"
                     r"nigeria|south africa|ireland|dublin|sweden|stockholm|denmark|copenhagen|switzerland|"
                     r"hong kong|china|japan|dubai|uae|portugal|lisbon|belgium|brussels|poland|mexico|brazil)\b")


def opportunities(xml):
    """(url, title, employer slug) for every job page in the sitemap whose title is a marketing-type role."""
    out = []
    for url, slug in dict.fromkeys(OPP.findall(xml)):
        title, sep, org = slug.rpartition("-at-")
        if not sep:
            continue
        title = title.replace("-", " ")
        if uk_jobs.MARKETING.search(title):
            out.append((url, title, org))
    return out


def _text(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def parse_job(page):
    """Title, employer name, employer website and location as the job page prints them."""
    t = re.search(r'<h1 class="hero__title">(.*?)</h1>', page, re.S)
    o = re.search(r'<h2 class="hero__org">(.*?)</h2>', page, re.S)
    w = re.search(r'<div class="company__info">\s*<a href="(https?://[^"]+)"', page)
    loc = re.search(r'Location&quot;.{0,400}?short-text&quot;:&quot;(.*?)&quot;', page, re.S) or \
        re.search(r'"row-label":"Location".{0,400}?"short-text":"(.*?)"', page, re.S)
    return {"title": _text(t.group(1)) if t else "", "name": _text(o.group(1)) if o else "",
            "website": html.unescape(w.group(1)) if w else "",
            "location": _text(loc.group(1)).replace("\\u00a0", " ") if loc else ""}


# Purpose-led boards list many charities, campaigns and institutes whose sites mention food (2027-01-02: Climate
# Action passed the site check on its food-systems pages and was moved to removed_rows.csv).
NOT_BRAND_EMPLOYER = re.compile(r"climate|foundation|\btrust\b|charit|society|council|institut|universit|college|"
                                r"academy|school|rescue|mission|wildlife|\bcic\b|community interest|rebellion|"
                                r"\bfund\b|\bngo\b|campaign|alliance|network|\bforum\b|agency|consult", re.I)


def keep(job):
    """A named employer with its own (non-social, non-job-board) website, in the UK or with no country given."""
    site = job["website"]
    if not job["name"] or not site or uk_shows.SOCIAL.search(site) or uk_jobs.NOT_EMPLOYER.search(ub.domain(site)):
        return False
    if uk_jobs.ANON.search(job["name"].strip()) or NOT_BRAND_EMPLOYER.search(job["name"]):
        return False
    loc = job["location"]
    return bool(UK_LOC.search(loc)) or not (FOREIGN.search(loc) or FOREIGN.search(loc.lower()))


def entries(delay=1.0):
    os.makedirs(DIR, exist_ok=True)
    cache = {}
    if os.path.exists(PAGES):
        for line in open(PAGES):
            r = json.loads(line)
            cache[r["src"]] = r
    opps = opportunities(fetch(ETC + "/sitemap.xml"))
    ub.log(f"Job board route: {len(opps)} marketing-type postings in the Escape the City sitemap")
    with open(PAGES, "a") as f:
        for url, title, _org in opps:
            if url in cache:
                continue
            try:
                job = parse_job(fetch(url))
            except Exception:  # noqa: BLE001
                continue
            job["src"] = url
            job["title"] = job["title"] or title
            cache[url] = job
            f.write(json.dumps(job) + "\n")
            f.flush()
            time.sleep(delay)
    seen, out = set(), []
    for url, _t, _o in opps:
        job = cache.get(url)
        if not job or not keep(job):
            continue
        d = ub.domain(job["website"])
        if d in seen:
            continue
        seen.add(d)
        out.append(dict(job, website="https://" + d + "/"))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--max-minutes", type=float, default=90)
    a = ap.parse_args()
    t0 = time.time()
    todo = entries()
    ub.log(f"Job board route: {len(todo)} UK employers with a website to check")
    mx = validate.MXChecker(os.path.join(ub.CACHE, "mx.jsonl"))
    em_known, dom_known = ub.known()
    todo = [e for e in todo if ub.domain(e["website"]) not in dom_known]
    batch, stats = [], {"employers": len(todo), "ok": 0, "new": 0}
    with cf.ThreadPoolExecutor(a.workers) as ex:
        for e, rec in gtm_ttb.completed(ex, uk_shows.check, todo, a.workers * 2, t0 + a.max_minutes * 60):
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
    ub.log(f"Job board route done: {stats}")


if __name__ == "__main__":
    main()
