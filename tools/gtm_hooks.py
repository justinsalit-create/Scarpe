"""HMM Auto-GTM lane, route 1: fresh-hook brands and restaurant groups from trade-press news (2026-12-18).

Trade-press RSS feeds (food, beverage, grocery, restaurant, retail; US, Canada, UK, Europe). An item whose headline
says launch, raise / funding, retail listing, expansion or new location is a fresh hook. The article page links
the company's own website (the link whose domain carries a word from the headline); that site is crawled exactly as
in the UK lane (published emails on its own domain or free-mail only, marketing / partnership / press inboxes
first, MX checked). Nothing is guessed.

Rows: results/auto-gtm/gtm_roundNN.csv in the GTM schema (name, email, website, city, country, category,
contact_name, role, hook, source, instagram, kind) plus hook_url, found_via, mx, verified_date. hook is the headline
and its date; hook_url is the article. Deduped against the suppression keys, every UK / Columbus / earlier list and
every earlier GTM round. Research only: no sends, forms or contact.
"""
import argparse
import csv
import datetime
import email.utils
import glob
import html
import json
import os
import re
import sys
import time
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
from londonfood import emails, http, validate  # noqa: E402
import uk_brands as ub  # noqa: E402

HANDOFF = os.path.dirname(ub.OUT.rstrip("/").rsplit("/", 1)[0])
OUT = os.path.join(HANDOFF, "results", "auto-gtm")
CACHE = os.path.expanduser("~/.foodcontacts-cache/gtm")
SEEN = os.path.join(CACHE, "articles_done.json")
FIELDS = ["name", "email", "website", "city", "country", "category", "contact_name", "role", "hook", "source",
          "instagram", "kind", "hook_url", "found_via", "mx", "verified_date"]
# 2026-12-30: our own research User-Agent, not a browser one (a browser string could slip past a UA block).
UA = {"User-Agent": http.USER_AGENT}

# feed url: (publisher, default country, kind, category)
WP = lambda base, n: [base] + [f"{base}?paged={p}" for p in range(2, n + 1)]  # noqa: E731
FEEDS = {}
for u in ["https://www.fooddive.com/feeds/news/", "https://www.grocerydive.com/feeds/news/"]:
    FEEDS[u] = ("Food Dive" if "food" in u else "Grocery Dive", "US", "brand", "food and beverage brand")
FEEDS["https://www.restaurantdive.com/feeds/news/"] = ("Restaurant Dive", "US", "restaurant", "restaurant chain")
# Nation's Restaurant News retired 2026-12-30: nrn.com robots.txt disallows / for ClaudeBot (0 rows came from it).
for u in WP("https://www.qsrmagazine.com/feed/", 15):
    FEEDS[u] = ("QSR Magazine", "US", "restaurant", "restaurant chain")
FEEDS["https://www.fastcasual.com/rss/"] = ("Fast Casual", "US", "restaurant", "restaurant chain")
for u in WP("https://www.foodincanada.com/feed/", 15):
    FEEDS[u] = ("Food in Canada", "CA", "brand", "food and beverage brand")
for u in ["https://www.foodnavigator-usa.com/arc/outboundfeeds/rss/", "https://www.bevnet.com/feed",
          "https://www.nosh.com/feed", "https://thespoon.tech/feed/"]:
    FEEDS[u] = (urllib.parse.urlparse(u).netloc.removeprefix("www."), "US", "brand", "food and beverage brand")
FEEDS["https://www.canadiangrocer.com/rss.xml"] = ("Canadian Grocer", "CA", "brand", "food and beverage brand")
for u in ["https://www.foodnavigator.com/arc/outboundfeeds/rss/", "https://www.bakeryandsnacks.com/arc/outboundfeeds/rss/",
          "https://www.beveragedaily.com/arc/outboundfeeds/rss/"]:
    FEEDS[u] = (urllib.parse.urlparse(u).netloc.removeprefix("www."), "", "brand", "food and beverage brand")
# Talking Retail retired 2026-12-30: talkingretail.com robots.txt disallows / for ClaudeBot and anthropic-ai (0 rows).

HOOK = re.compile(r"\blaunch|\bdebut|\braise[sd]?\b|funding|series [a-d]\b|seed round|invest(s|ment)|backs?\b|"
                  r"expan(d|sion)|rolls? out|\bopens?\b|opening|new (location|store|restaurant|unit)|"
                  r"\b(walmart|target|kroger|costco|whole foods|sprouts|publix|albertsons|safeway|tesco|sainsbury|"
                  r"waitrose|asda|morrisons|ocado|boots|loblaw|sobeys|metro|woolworths|coles)\b|nationwide|"
                  r"retail (rollout|distribution)|hits shelves|lands? in|enters?\b|franchis|acquir", re.I)
STOP = {"launch", "launches", "launched", "debut", "debuts", "brand", "brands", "foods", "food", "drink", "drinks",
        "new", "into", "with", "from", "first", "raises", "raised", "funding", "round", "series", "seed", "opens",
        "opening", "expands", "expansion", "store", "stores", "restaurant", "restaurants", "chain", "nationwide",
        "retail", "walmart", "target", "kroger", "costco", "whole", "sprouts", "tesco", "sainsbury", "waitrose",
        "million", "location", "locations", "company", "group", "beverage", "beverages", "snack", "snacks", "line",
        "range", "product", "products", "plant", "based", "free", "their", "about", "after", "over", "more", "this",
        "that", "says", "said", "year", "years", "market", "markets", "growth", "plans", "deal", "partners",
        "partnership", "invests", "investment", "backs", "franchise", "franchising", "units", "unit", "debuts",
        "rolls", "rollout", "shelves", "lands", "enters", "acquires", "acquisition", "news", "today", "week"}
SKIP = re.compile(r"facebook|instagram|twitter|x\.com|linkedin|youtube|tiktok|pinterest|google|apple\.com|amazon|"
                  r"wikipedia|bit\.ly|tinyurl|doubleclick|adservice|cloudfront|akamai|cdn|gravatar|wordpress|"
                  r"wp\.com|feedburner|mailchimp|list-manage|eventbrite|prnewswire|businesswire|globenewswire|"
                  r"accesswire|einpresswire|cision|newswire|walmart|target\.com|kroger|costco|wholefoodsmarket|"
                  r"tesco|sainsburys|waitrose|ocado|loblaw|sobeys|woolworths|coles\.com|crunchbase|pitchbook|"
                  r"dive\.com|industrydive|nrn\.com|informa|qsrmagazine|fastcasual|foodincanada|foodnavigator|"
                  r"bakeryandsnacks|beveragedaily|talkingretail|bevnet|nosh\.com|thespoon|canadiangrocer|"
                  r"williamreed|networldmedia|annexbusinessmedia|sec\.gov|nasdaq|nyse|yahoo|bloomberg|reuters|"
                  r"wsj\.com|cnbc|forbes|techcrunch|axios|substack|medium\.com|spotify|podcasts", re.I)
OK_TLD = {"UK": (".uk",), "AU": (".au",), "CA": (".ca",)}


def log(m):
    ub.log("gtm hooks: " + m)


def items(feed):
    try:
        _, x = http.get(feed, timeout=40, headers=UA)
    except TypeError:
        _, x = http.get(feed, timeout=40)
    except Exception:  # noqa: BLE001
        return []
    out = []
    for it in re.findall(r"<item\b.*?</item>", x, re.S):
        t = re.search(r"<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>", it, re.S)
        l = re.search(r"<link>(?:<!\[CDATA\[)?\s*(.*?)\s*(?:\]\]>)?</link>", it, re.S)
        d = re.search(r"<pubDate>(.*?)</pubDate>", it, re.S)
        if t and l:
            out.append((html.unescape(re.sub(r"<[^>]+>", "", t.group(1))).strip(), l.group(1).strip(),
                        d.group(1).strip() if d else ""))
    return out


def when(pub):
    try:
        return email.utils.parsedate_to_datetime(pub).date()
    except (TypeError, ValueError):
        return None


def words(title):
    return [w for w in re.findall(r"[a-z0-9]{4,}", title.lower()) if w not in STOP]


def brand_site(article_url, title):
    try:
        final, page = http.get(article_url, timeout=30, headers=UA)
    except TypeError:
        final, page = http.get(article_url, timeout=30)
    except Exception:  # noqa: BLE001
        return None
    body = re.search(r"<article\b.*?</article>", page, re.S)
    body = body.group(0) if body else page
    host = ub.domain(final)
    ws = words(title)
    for u in re.findall(r'href="(https?://[^"#]+)"', body):
        d = ub.domain(html.unescape(u))
        if not d or d == host or d.endswith("." + host) or SKIP.search(d):
            continue
        label = re.sub(r"[^a-z0-9]", "", d.split(".")[0] if not d.startswith("shop.") else d.split(".")[1])
        if len(label) >= 4 and any(w in label or (len(label) >= 5 and label in w) for w in ws):
            return "https://" + d + "/"
    return None


VERBS = (r"makes|opens|open|launches|launch|debuts|debut|raises|raise|secures|lands|land|enters|expands|extends|"
         r"rolls|hits|adds|unveils|introduces|brings|does|becomes|taps|plans|signs|closes|acquires|to acquire|"
         r"invests|backs|partners|teams|celebrates|continues|announces|returns|reveals|grows|goes|bets|eyes|"
         r"arrives|heads|readies|targets|boosts|scores|wins|nabs|bags|inks|clinches|joins")
NAME_RE = re.compile(r"(?:^|[,:;]\s*)([A-Z0-9][\w'’&.!+-]*(?:\s+[\w'’&.!+-]+){0,3}?)\s+(?:has\s+|have\s+|is\s+)?"
                     r"(?i:%s|expanded|launched|raised|opened|debuted|secured)\b" % VERBS)
NOT_NAME = re.compile(r"^(report|distribution|exclusive|how|why|what|the|a|an|new|uk|us|u\.s\.|canada|ottawa|"
                      r"walmart|target|kroger|costco|loblaw|sobeys|tesco|sainsbury'?s?|woolworths|coles|amazon|"
                      r"pepsico|nestle|nestlé|unilever|kraft|mondelez|hershey|starbucks|mcdonald'?s|general mills|"
                      r"kellogg|coca-cola|danone|tyson|smucker|campbell|conagra|ab inbev|diageo)$", re.I)
GOV = re.compile(r"\bpet\b|pet ?food|petfood|\bassociation\b|\bfederation\b|\bcouncil\b|newstraid|charity|benevolent|foundation|brands come true|agency|consult|\.gov\b|\.gc\.ca|ontario\.ca|gov\.uk|government|ministry|ventures?\b|capital\b|partners\b|"
                 r"investments?\b|holdings\b|equity\b", re.I)
HR = re.compile(r"^(talent|careers?|jobs|recruit|hr|people|hiring|accessibility|privacy|legal|investor|ir|security|\w*securityreporting|compliance|ethics|whistle\w*)\b", re.I)
FOODY = (r"\b(foods?|drinks?|beverages?|restaurants?|menus?|tast(e|y|ing)|flavou?rs?|snacks?|coffee|teas?|recipes?|"
         r"kitchen|bakery|baked|baking|brew\w*|eat|chocolates?|sauces?|wines?|beers?|gin|nutrition|protein|cheeses?|"
         r"dairy|ice cream|cereals?|bread|meals?|grocer\w*|dining|cook(?!ie)\w*)\b")


def brand_names(title):
    out = []
    for m in NAME_RE.finditer(title):
        nm = re.sub(r"['’]s$", "", m.group(1)).strip(" .,'’")
        if len(nm) >= 4 and not NOT_NAME.match(nm) and not re.match(r"^\d+$", nm):
            out.append(nm)
    return list(dict.fromkeys(out))


_dns = None


def find_site(name, country):
    """The brand's own site: a domain built from its name (bare, or with the drink / eat / get / try prefixes and
    usa / foods / co / hq suffixes brands use) that resolves, and whose home page shows the name and food words."""
    global _dns
    from londonfood import discover
    _dns = _dns or discover.DNS()
    base = re.sub(r"[^a-z0-9]", "", discover.slug(name).replace("-", ""))
    if len(base) < 4:
        return None
    tlds = {"UK": ("co.uk", "com"), "CA": ("ca", "com"), "AU": ("com.au", "com")}.get(country, ("com",))
    stems = [base] + [p + base for p in ("drink", "eat", "get", "try", "the")] + \
            [base + x for x in ("usa", "foods", "food", "co", "drinks", "hq", "brand", "brands")]
    for stem in stems:
        for tld in tlds:
            dom = f"{stem}.{tld}"
            try:
                if not _dns.exists(dom):
                    continue
                final, page = http.get(f"https://{dom}/", timeout=12)
            except Exception:  # noqa: BLE001
                continue
            if emails.is_aggregator(final) or emails.site_status(page) != "ok":
                continue
            t = re.search(r"<title[^>]*>(.*?)</title>", page, re.S | re.I)
            title = html.unescape(t.group(1)) if t else ""
            head = title + " " + emails.visible_text(page)[:4000]
            if base in re.sub(r"[^a-z0-9]", "", title.lower()) and re.search(FOODY, head, re.I):
                return final
    return None


STRONG_FOOD = re.compile(
    r"\b(foods?|snacks?|chocolates?|coffee|teas?|bakery|bread|sauces?|cheeses?|dairy|beers?|wines?|gin|ciders?|"
    r"brew(ery|ing|ed)?|recipes?|meals?|cereals?|ice cream|crisps|biscuits?|cakes?|juices?|drinks?|spirits|whisky|"
    r"vodka|rum|pasta|rice|spices?|honey|jam|chutney|pickles?|nuts|granola|protein|tofu|meat|sausages?|bacon|fish|"
    r"seafood|butchers?|grocer\w*|delicatessen|deli)\b", re.I)
NON_FOOD = re.compile(r"sunscreen|tanning|tobacco|rolling papers|skincare|cosmetic|bed ?(and|&) ?breakfast|"
                      r"holiday cottage|\bpets?\b|dog food|cat food|garden centre|wedding venue|gym\b|cannabis|\bcbd\b|thc\b|"
                      r"weight loss|lose weight|private jet|airline|payment|merchant services|carbon|souvenir|"
                      r"experience days|gift experiences|software|saas|platform for|insurance|mortgage|packaging|fundrais|"
                      r"product development|equipment|machinery", re.I)
PLACEHOLDER = re.compile(r"^(john\.?doe|jane\.?doe|johndoe|janedoe|yourname|your\.?name|name|example|email|user|test)@", re.I)


def food_site(site, name=""):
    """The brand's home page reads as food or drink: strong food words, none of the non-food signs that name
    matches also land on (sunscreen, tobacco, B&Bs, pet food, gyms)."""
    try:
        _, page = http.get(site, timeout=12)
    except Exception:  # noqa: BLE001
        return False
    t = emails.visible_text(page)[:8000]
    m = re.search(r"<title[^>]*>(.*?)</title>", page or "", re.I | re.S)
    head = (m.group(1) if m else "") + " " + " ".join(re.findall(
        r'<meta[^>]+(?:name|property)=["\'](?:description|og:description|og:title)["\'][^>]+content=["\']([^"\']*)', page or "", re.I))
    if NON_FOOD.search(head + " " + name) or NON_FOOD.search(t[:3000]):
        return False
    words = {m.group(0).lower() for m in STRONG_FOOD.finditer(t)}
    return bool(STRONG_FOOD.search(head)) or len(words) >= 3


def lookalike(name, site):
    """True when the site is a suffixed / prefixed name domain (thaikitchenco.com) while the bare name domain
    (thaikitchen.com) also exists: the real brand most likely lives there, so the match is not trusted."""
    global _dns
    from londonfood import discover
    _dns = _dns or discover.DNS()
    base = re.sub(r"[^a-z0-9]", "", discover.slug(name).replace("-", ""))
    label = ub.domain(site).split(".")[0]
    if label == base:
        return False
    return any(_dns.exists(f"{base}.{t}") for t in ("com", "co.uk", "ca", "com.au"))


def country_of(site, rec, default):
    d = ub.domain(site)
    for c, tlds in OK_TLD.items():
        if d.endswith(tlds):
            return c
    if not default and rec.get("uk"):
        return "UK"  # pan-European feeds: a UK site signal decides
    return default


def known():
    em, dom = ub.known()
    files = glob.glob(os.path.join(HANDOFF, "results", "**", "*.csv"), recursive=True)
    for f in files:
        try:
            for r in csv.DictReader(open(f, encoding="utf-8", errors="replace")):
                for k, v in r.items():
                    if not isinstance(v, str):  # a row with extra fields (file mid-write) puts a list under None
                        continue
                    v = urllib.parse.unquote(v).strip().lower()
                    if k and "email" in k.lower():
                        em.update(x.strip() for x in v.split(";") if "@" in x)
                    elif k and k.lower() in ("website", "domain", "site"):
                        if v:
                            dom.add(ub.domain(v))
        except (OSError, csv.Error):
            continue
    return em, dom


def next_round():
    nums = [int(m.group(1)) for f in glob.glob(os.path.join(OUT, "gtm_round*.csv")) if (m := re.search(r"round(\d+)", f))]
    return max(nums, default=0) + 1


def write_round(rows, what="fresh-hook contacts"):
    import fcntl
    os.makedirs(OUT, exist_ok=True)
    lk = open("/tmp/gtm_round.lock", "w")
    fcntl.flock(lk, fcntl.LOCK_EX)  # two GTM routes write rounds side by side
    em, dom = known()  # other lanes write while a run is going: recheck at write time
    fresh = []
    for r in rows:  # also dedupe inside the batch (rows reloaded from a pending queue are not in a run's sets)
        e, d = r["email"].lower(), ub.domain(r["website"])
        if e in em or d in dom or PLACEHOLDER.search(r["email"]):
            continue
        em.add(e)
        dom.add(d)
        fresh.append(r)
    rows = fresh
    if not rows:
        lk.close()
        return
    n = next_round()
    path = os.path.join(OUT, f"gtm_round{n:02d}.csv")
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, FIELDS)
        w.writeheader()
        w.writerows(rows)
    status()
    import shlex
    import subprocess
    subprocess.run(["flock", "/tmp/hmm-partner-finder.git.lock", "sh", "-c",
                    f"cd {HANDOFF.rsplit('/', 1)[0]} && git add muse-claude-handoffs/results/auto-gtm && "
                    "git commit -qm " + shlex.quote(f"Auto-GTM round {n:02d}: {len(rows)} {what}\n\n"
                                                     "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>\n"
                                                     "Claude-Session: https://claude.ai/code/"
                                                     "session_01YDdpQgmmn1DfyfSPQzXwa7") + " && "
                    "git pull -q --rebase --autostash && git push -q"], check=False)
    lk.close()
    log(f"round {n:02d}: {len(rows)} contacts written and pushed")


def status():
    rows = []
    for f in sorted(glob.glob(os.path.join(OUT, "gtm_round*.csv"))):
        rows += list(csv.DictReader(open(f)))
    sendable = "n/a"
    gtm = os.path.join(HANDOFF.rsplit("/", 1)[0], "hmm-auto-gtm", "hmm_gtm.py")
    if os.path.exists(gtm) and rows:
        import subprocess
        files = sorted(glob.glob(os.path.join(OUT, "gtm_round*.csv")))
        r = subprocess.run([sys.executable, "-I", gtm, "ingest", *files, "--no-mx", "--out",
                            os.path.join(CACHE, "scored.csv")], capture_output=True, text=True, timeout=600)
        try:
            j = json.loads(r.stdout)
            sendable = f"{j.get('sendable')} of {j.get('total')} (segments: " + ", ".join(
                f"{k} {v}" for k, v in j.get("by_segment", {}).items()) + ")"
        except ValueError:
            pass
    by = {}
    for r in rows:
        by[r["country"] or "?"] = by.get(r["country"] or "?", 0) + 1
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-5)))
    lines = ["# HMM Auto-GTM: Claude lane STATUS", "",
             f"Updated {now:%b %d, %I:%M %p} EST. Research only: no sends, forms, DMs or contact.", "",
             f"- Contacts so far: {len(rows)} in {len(glob.glob(os.path.join(OUT, 'gtm_round*.csv')))} rounds "
             f"(gtm_round01 onward). By country: " + ", ".join(f"{k} {v}" for k, v in sorted(by.items())) + ".",
             f"- hmm_gtm.py ingest (no MX re-check; MX already checked per row): sendable {sendable}.",
             "- Deduped against the suppression keys, every UK / Columbus / earlier list in results/, and earlier GTM "
             "rounds. Gozney, Love Cocoa and Booja Booja excluded.",
             "- Schema: name, email, website, city, country, category, contact_name, role, hook, source, instagram, "
             "kind, plus hook_url (the news article), found_via, mx, verified_date.", "",
             "## Routes", "",
             "1. **Trade-press fresh hooks**: Food Dive, Grocery Dive, Restaurant Dive, Nation's Restaurant News, QSR "
             "Magazine, Fast Casual, Food in Canada, Canadian Grocer, FoodNavigator (USA and Europe), Bakery and "
             "Snacks, BeverageDaily, BevNET, NOSH, The Spoon, Talking Retail. Headlines with a launch, raise, retail "
             "listing, expansion or new location; the company site is the article's link carrying the brand name; "
             "emails come from that site only.",
             "2. **Wikidata restaurant chains and food / drink brands** (open data, CC0): restaurant chains, fast "
             "food chains, food brands, drink brands and food / beverage industry companies with an official website "
             "and a US, UK, Canada, Australia, Ireland or New Zealand country (or that country's domain). Emails come "
             "from the brand's own site only, marketing / partnerships / press inboxes ranked first.",
             "3. **Open Food Facts product brands** (open product database, ODbL): brands of products sold in the US, "
             "Canada, Australia, Ireland and New Zealand; store own labels and multinationals skipped. The site is "
             "found from the brand name (title match, food words); emails only on that domain.",
             "4. **Overture Maps food and drink makers** (open map data, CDLA-Permissive): chocolatiers, coffee "
             "roasters, food product makers, distilleries, cideries, drinks makers, breweries and wineries in the US, "
             "Canada, Australia, Ireland and New Zealand, with the website the map lists. The site must carry the "
             "maker's name; emails only on that domain; payment and ordering pages skipped.",
             "5. **Awards winner lists**: Good Food Awards winners 2011 to 2026 and Blas na hEireann directories; "
             "the winner's site is found by name and must read as a food maker. Exhausted.",
             "6. **Web Data Commons sites** (open research data from Common Crawl): food-word AU, NZ, IE and CA "
             "domains, and food-word .com / .us and generic-TLD (.org, .net, .co, .shop...) domains placed by the "
             "address or phone on their own homepage; the 2024-12 lookups first, then sites only in 2023-12 / 2022-12, "
             "crawled for an email on their own domain. Shops, venues, services and accessory sellers dropped; wine "
             "sites must read as wineries and whisky sites as distilleries. UK-addressed sites go to the UK lane.",
             "7. **TTB permittee lists** (US federal, public under FOIA, weekly): wine producers and blenders and "
             "distilled spirits producers and bottlers, about 22,600 after merging permits. The producer's site is "
             "found by name and kept only when it shows the producer's ZIP code and a word of its name; emails "
             "only on that domain, MX-checked.",
             "8. **Open Brewery DB** (public documented API, open data): about 7,500 open US, CA, AU, NZ and IE "
             "breweries with a listed website (England and Scotland rows go to the UK lane). The listed site must "
             "still carry the brewery's name or initials; emails only on that domain, MX-checked.",
             "9. **Food program member directories** (public lists that give each member's website): From the Land "
             "of Kansas, Sweet Grown Alabama, Colorado Proud, Aliments du Quebec, Real Maine, Minnesota Grown, "
             "Vermont Fresh Network, Buy West Eat Best (WA, Australia), Good Food Ireland. Restaurants, shops and "
             "services dropped; the homepage must read as food or drink.",
             "",
             "Also in GTM schema (refreshed hourly): results/uk/gtm/uk_gtm_leads.csv and "
             "results/columbus/gtm/columbus_gtm_leads.csv."]
    open(os.path.join(OUT, "STATUS.md"), "w").write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-minutes", type=float, default=100)
    ap.add_argument("--round-size", type=int, default=40)
    ap.add_argument("--days", type=int, default=150, help="only news this recent counts as a fresh hook")
    a = ap.parse_args()
    t0 = time.time()
    os.makedirs(CACHE, exist_ok=True)
    seen = set(json.load(open(SEEN))) if os.path.exists(SEEN) else set()
    mx = validate.MXChecker(os.path.join(CACHE, "mx.jsonl"))
    em_known, dom_known = known()
    pending = os.path.join(CACHE, "pending.jsonl")
    batch = [json.loads(l) for l in open(pending)] if os.path.exists(pending) else []
    cutoff = datetime.date.today() - datetime.timedelta(days=a.days)
    for feed, (pub, default_country, kind, cat) in FEEDS.items():
        if time.time() - t0 > a.max_minutes * 60:
            break
        its = items(feed)
        hooks = [(t, l, d) for t, l, d in its if l not in seen and HOOK.search(t) and (when(d) or cutoff) >= cutoff]
        log(f"{pub}: {len(its)} items, {len(hooks)} new hook headlines")
        for title, link, pubdate in hooks:
            seen.add(link)
            site = brand_site(link, title)
            if not site:
                for nm in brand_names(title):
                    site = find_site(nm, default_country or "US")
                    if site:
                        break
            if not site or ub.domain(site) in dom_known:
                continue
            rec = ub.crawl(site)
            d = ub.domain(site)
            dom_known.add(d)
            if rec["status"] != "ok":
                continue
            country = country_of(site, rec, default_country)
            if country not in ("US", "UK", "CA", "AU"):
                continue
            srcmap = {}
            for e, purl in rec["found"]:
                srcmap.setdefault(emails.clean(e) or "", purl)
            good = [e for e in emails.valid_emails(list(srcmap), [site, rec["final"]])
                    if not emails.NO_OUTREACH.search(e) and e not in em_known]
            good = [e for e in sorted(dict.fromkeys(good), key=ub.rank) if mx.check(e) == "valid"]
            if not good:
                continue
            em_known.update(good)
            dom_known.add(ub.domain(rec["final"]))
            dt = when(pubdate)
            if GOV.search(d) or GOV.search(title):
                continue
            good = [e for e in good if not HR.match(e)]
            if not good:
                continue
            heads = [nm for nm in brand_names(title) if re.sub(r"[^a-z0-9]", "", nm.lower())[:5] in d.replace("-", "")]
            name = heads[0] if heads else re.split(r"\s+[|\-–:]\s+", rec.get("title") or d)[0][:80]
            if not name or re.match(r"^(home|welcome|homepage|index)\b", name, re.I):
                name = d.split(".")[0].replace("-", " ").title()
            hook = re.sub(r"\s*[—–]\s*", ", ", title).strip()
            batch.append({"name": html.unescape(name), "email": good[0], "website": rec["final"], "city": "",
                          "country": country, "category": cat, "contact_name": "", "role": "",
                          "hook": f"{hook} ({pub}, {dt:%b %Y})" if dt else f"{hook} ({pub})",
                          "source": srcmap.get(good[0], rec["final"]), "instagram": "", "kind": kind,
                          "hook_url": link, "found_via": f"{pub} news (fresh hook), company site crawled",
                          "mx": "ok", "verified_date": datetime.date.today().isoformat()})
            with open(pending, "a") as fh:
                fh.write(json.dumps(batch[-1]) + "\n")
            if len(batch) >= a.round_size:
                write_round(batch)
                batch = []
                open(pending, "w").close()
        json.dump(sorted(seen), open(SEEN, "w"))
    if batch:
        write_round(batch)
        open(pending, "w").close()
    log("pass finished")


if __name__ == "__main__":
    main()
