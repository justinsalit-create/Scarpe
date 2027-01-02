"""UK route 24: brand-name lists from public certification registers, site found from the name.

Source lists (public pages, robots.txt respected):
  vegsoc   Vegetarian Society Approved brands (vegsoc.org brands sitemap, about 740 brands).
  fdf      Food and Drink Federation manufacturing members (fdf.org.uk members list, one public page; robots.txt
           disallows only /EPiServer/, /modulesbin/, /Views/Admin/, /dynamic/). Trade associations are left out.
  bfff     British Frozen Food Federation members (bfff.co.uk/members/, one public page plus each member's public
           detail page, which links the member's own website; robots.txt disallows only /wp-admin/ and
           /wp-content/themes/, checked 2026-12-30). Producers, importers/exporters, wholesalers and foodservice
           only; associates (logistics, packaging, gases, consultants), brokers and supermarkets are left out.
  wba      World Bread Awards winners and runners-up 2015-2022 (worldbreadawards.com winners pages, producer names
           only; robots.txt allows all, checked 2026-12-31).
  planet_organic  Retail range reviews: Planet Organic "new in" food and drink, vegan and keto collections and its
           London brands collection (brand names from the product cards; robots.txt allows /collections/,
           checked 2026-12-31). planet_organic_all: page 1 of every other public collection (non-food ones skipped).
  cotswold_fayre  Retail range reviews: Cotswold Fayre (UK speciality food wholesaler to farm shops and delis) brand
           range, its public Brands and New Brands pages (brand names from the A-Z links and the new-brand cards;
           Shopify storefront, robots.txt allows /pages/ and /collections/, checked 2027-01-01). Non-food brands
           (tissue, plastic-free household, dog treats) and the wholesaler itself are left out.
  epicurium  Retail range reviews: Epicurium (UK wholesaler of snack, drink and better-for-you brands to
           independent retailers) brand range, the /our-brands/ pages in its public page sitemap (brand names from
           the page slugs; WordPress, robots.txt disallows only /wp-admin/ and /imunify-bot-check, checked
           2027-01-01). CBD brands and the client's excluded brands are left out.
  greencity  Retail range reviews: Greencity Wholefoods (Glasgow workers' co-op wholesaler of wholefoods to
           independent shops) brand range, its public /brands/ page (brand names from the link titles; Magento,
           robots.txt disallows only checkout, account, catalog search and query-string pages, checked 2027-01-01).
           Household, cleaning and body-care brands and the client's excluded brands are left out.
  infinity  Retail range reviews: Infinity Foods (Brighton workers' co-op wholesaler of organic and natural food)
           brand range, the brand column of its public MS Excel (CSV) price list download; brands whose products sit
           mostly in its household, body-care, supplement or pet sections (product sitemap) are left out (robots.txt
           allows all with Crawl-delay: 10, checked 2027-01-01).
  souschef  Retail range reviews: Sous Chef (independent London specialist food and cooking retailer) range, the
           vendors of the Ingredients products on its public new-arrivals and ingredients collection pages (Shopify;
           robots.txt allows collections and paging, names no AI crawler, checked 2027-01-02). Cookware, tableware
           and gift vendors, the store's own brand and the client's excluded brands are left out.
  abelandcole  Retail range reviews: Abel & Cole (UK organic online grocer and box scheme, London) range, the
           product brands on its public food category pages (new in, bakery, drinks, fresh and chilled, pantry and
           their sub-categories; brand from the product data each page embeds) and the names on its public
           /producers page (robots.txt names no AI crawler and disallows only search, account, a few product and
           /groceries/drinks paths; no Content-Signal; checked 2027-01-02). Household, flowers, supplements and
           offers pages are not read; the store's own brand and the client's excluded brands are left out.
  norfolkdeli  Retail range reviews: The Norfolk Deli (independent delicatessen and online farmers market,
           Hunstanton, over 80 Norfolk producers) range, the vendors on its public /collections/all pages (Shopify
           product data each page embeds; robots.txt allows /collections/ and disallows only sort and filter query
           strings, names no AI crawler; llms.txt describes the shop and sets no AI restriction; checked
           2027-01-02). Hamper, gift card, candle, homeware and merch products, the deli's own brand and the
           client's excluded brands are left out.
  cheeseshops  Retail range reviews: the makers two independent English cheesemongers stock, The Cambridge Cheese
           Company (cambridgecheese.com) and The Cheese Society, Lincoln (thecheesesociety.co.uk): the vendors on
           their public /collections/all pages (Shopify product data each page embeds; both robots.txt files allow
           /collections/, disallow only sort and filter query strings and name no AI crawler; their llms.txt files
           are shopping-agent guides and set no AI restriction; no Content-Signal; checked 2027-01-02). Gift boxes,
           gift cards, subscriptions, the shops' own labels and the client's excluded brands are left out.
  delis    Retail range reviews: the makers two independent UK delicatessens stock, The Fine Cheese Co. (Bath,
           finecheese.co.uk) and Partridges (Chelsea, London, partridges.co.uk): the vendors on their public
           /collections/all pages (Shopify product data each page embeds). Both robots.txt files are the standard
           Shopify file (User-agent: * Allow: /, disallow only cart, checkout, account, search and sort/filter query
           strings), name no AI crawler and carry no Content-Signal; no X-Robots-Tag; their llms.txt files are
           shopping-agent guides and set no AI restriction; checked 2027-01-02. Gift boxes, hampers, gift cards,
           kitchenware, the shops' own labels and the client's excluded brands are left out.
  revisit  Second pass (2027-01-02) over the lists above that were checked before the shorter-name lookup
           existed: names with no site found are tried again under their shorter trade names only (BFFF members,
           whose site came from the member page, also under the full name). Names come from the done ledgers, so no
           list page is fetched again; Grocery Gazette headlines are left out.
  (Hop Burns & Black, hopburnsblack.co.uk, was tried 2027-01-02: it answers 429 Too Many Requests after 4 collection
           pages even at 6 s spacing, so it is not used.)

A brand's site is taken from the list when it gives one (bfff), else found from its name (also tried without trailing trade words such as Dairy, Creamery, Co) and
kept only when the domain carries the name, the homepage reads as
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


GG = "https://www.grocerygazette.co.uk"
RETAILER = (r"tesco|sainsbury|waitrose|asda|morrisons|aldi|lidl|co-?op|ocado|m-?s|marks-(?:and-)?spencer|booths|iceland|"
            r"boots|whsmith|holland-(?:and-)?barrett|spar|nisa|costco|selfridges|harrods|fortnum|planet-organic|"
            r"whole-foods|amazon|deliveroo|gopuff|getir|b-?m|home-bargains|poundland|farmfoods|budgens|londis|"
            r"one-stop|bookers|booker|costcutter|premier|centra|dunnes|musgrave|wilko|tk-?maxx|john-lewis")
GG_LISTING = re.compile(rf"listing|stockist|(?:lands|secures|debuts|launches|rolls-out|arrives|stocked|expands)\b.*"
                        rf"\b(?:{RETAILER})\b")
GG_BRAND_NEWS = re.compile(r"-(?:secures|lands|launches|debuts|expands|rolls-out|enters|unveils|moves-into|introduces|"
                           r"adds|extends|brings)-")  # brand-led product news: a new line on UK shelves
GG_VERB = re.compile(r"-(?:secures|lands|launches|debuts|expands|rolls|arrives|enters|hits|gains|wins|bags|scores|"
                     r"moves|unveils|makes|takes|grows|extends|brings|adds|is|to|set|now|goes|heads|celebrates|marks|"
                     r"partners|teams|announces|introduces|reveals|returns|joins|boosts|doubles)-")
GG_RETAILER_LEAD = re.compile(rf"^(?:{RETAILER})s?(?:-|$)|^(?:the-)?(?:uk|british|supermarket|retailer|grocer|"
                              r"discounter|convenience|online|new|brand|start|founder|family|indie|independent|"
                              r"government|just-eat|uber|kantar|circana|nielsen|fsa|defra|cma|report|study)")
GG_SHORT_PRODUCT = re.compile(r"(?:^|-)(?:range|ranges|new|launch|launches|launched|listing|listings|stock|stocks|"
                              r"stocked|stockist|brand|brands|lines?|debut|debuts|product|products|flavour|flavours|"
                              r"drinks?|snacks?|beer|beers|cider|gin|wine|coffee|tea|chocolate|vegan|plant|free-from|"
                              r"hero|exclusive|rollout|roll-out|shelves|nationwide)(?:-|$)")
GG_SHORT_CORPORATE = re.compile(r"(?:^|-)(?:ceo|boss|chair|director|chief|pay|strike|union|jobs|job|staff|workers?|"
                                r"profits?|sales|revenue|ebitda|results|inflation|prices?|cuts?|fined|fine|court|"
                                r"injunction|crime|theft|stores?|closures?|closing|shut|lease|leaseback|payout|"
                                r"acquires|acquisition|takeover|stake|investment|investor|funding|government|tax|"
                                r"tory|labour|conservatives|election|recall|survey|report|study|loyalty|delivery|"
                                r"warehouse|ecommerce|apps?|ad|advert|campaign)(?:-|$)")
GG_SKIP_LINK = re.compile(r"grocerygazette|linkedin|twitter|x\.com|facebook|instagram|tiktok|youtube|wikipedia|gov\.uk|"
                          r"bbc\.|kantar|nielsen|circana|tesco|sainsbury|waitrose|asda|morrisons|aldi|lidl|coop\.|"
                          r"co-operative|ocado|marksandspencer|booths|iceland\.co|boots\.com|whsmith|hollandandbarrett|"
                          r"spar\.co|nisa|costco|selfridges|harrods|fortnumandmason|planetorganic|wholefoods|amazon|"
                          r"deliveroo|gopuff|getir|bmstores|homebargains|poundland|farmfoods|budgens|londis|onestop|"
                          r"booker|costcutter|johnlewis|theretailbulletin|standard\.co\.uk|mintel|productoftheyear|"
                          r"thegrocer|talkingretail|betterretailing|conveniencestore|foodnavigator|just-food|"
                          r"theguardian|telegraph|independent\.co|dailymail|thetimes|ft\.com|reuters|"
                          r"winegb|proveg|fdf\.org|\.org(?:\.uk)?$|\.gov|\.ac\.uk$|\.nhs\.uk$", re.I)
GG_NOT_BRAND_PAGE = re.compile(r"\b(?:news|magazine|journal|press release|insights?|market research|charity|"
                               r"trade (?:body|association)|membership organisation|product of the year|awards (?:scheme|programme))\b", re.I)


def grocery_gazette(min_year=2025, max_year=9999):
    """Retail range reviews: Grocery Gazette news posts where a brand secures or lands a listing at a UK
    retailer (post sitemaps, robots.txt disallows only /wp-admin/, checked 2026-12-30). The brand name is
    the headline slug before its verb; the article itself is fetched later for the brand's own link."""
    xml = fetch(GG + "/sitemap_index.xml")
    urls = set()
    for sm in re.findall(r"<loc>([^<]*(?:post-sitemap\d*|news-sitemap)\.xml)</loc>", xml):
        try:
            for loc in re.findall(r"<loc>([^<]+)</loc>", fetch(sm)):
                m = re.match(re.escape(GG) + r"/(\d{4})/\d\d/\d\d/([a-z0-9-]+)/?$", loc)
                if m and min_year <= int(m.group(1)) <= max_year:
                    urls.add((loc, m.group(2)))
        except Exception:  # noqa: BLE001
            continue
    out = {}
    for loc, slug in sorted(urls):
        m = GG_VERB.search(slug)
        brand = slug[:m.start()] if m else ""
        if GG_RETAILER_LEAD.search(brand) or len(brand) > 40:
            brand = ""  # a retailer story: only a brand link in the article can name the brand
        if not (GG_LISTING.search(slug) or (brand and GG_BRAND_NEWS.search(slug))):
            # 2023-2024 posts carry short editorial slugs ("hot-honey-waitrose-2024-hero"), not headlines: keep
            # product, range and brand stories and leave corporate news; the article's brand link names the brand
            if min_year >= 2025 or not GG_SHORT_PRODUCT.search(slug) or GG_SHORT_CORPORATE.search(slug):
                continue
            brand = ""
        name = brand.replace("-", " ").title() if brand else ""
        out[slug] = {"name": name, "slug": slug, "src": loc, "article": True}
    return list(out.values())


WBA = "https://www.worldbreadawards.com/competition/winners/?y={}"
WBA_FOOD = re.compile(r"bak|bread|brot|kitchen|pantry|cafe|caf\u00e9|food|farm|mill|loaf|pain|oven|dough|patisser|boulang|"
                      r"deli|cake|coffee|bun|crust|grain|flour", re.I)
PERSON = re.compile(r"^[A-Z][a-z]+(?:-[A-Z][a-z]+)? [A-Z][a-z'\u2019]+(?:-[A-Z][a-z]+)?$")


def world_bread_awards(years=range(2015, 2023)):
    """World Bread Awards (UK bread competition; robots.txt allows all, checked 2026-12-31): yearly winners pages
    name each category winner and runner-up and the bakery that produced it (2020-2021 had no awards; later
    years repeat 2022). Bakers entered as a person's name ("Jane Smith") are left out: no brand to look up."""
    out = {}
    for y in years:
        try:
            page = fetch(WBA.format(y))
        except Exception:  # noqa: BLE001
            continue
        names = re.findall(r'<tr class="[a-z-]+-row"><td[^>]*>[^<]*</td><td>[^<]*</td><td>([^<]+)</td>', page) + \
            re.findall(r'the-producer.*?winner-row">([^<]+)<', page, re.S)
        for raw in names:
            name = re.sub(r"\s*\([^)]*\)", "", html.unescape(raw)).strip(" .,")
            if not name or (PERSON.match(name) and not WBA_FOOD.search(name)):
                continue
            short = re.sub(r"\s+", " ", COMPANY_SUFFIX.sub(" ", name)).strip(" .,&-")
            slug = re.sub(r"[^a-z0-9]+", "-", short.lower()).strip("-")
            if len(slug) >= 3:
                out.setdefault(slug, {"name": short, "slug": slug, "src": WBA.format(y)})
    return list(out.values())


PO = "https://www.planetorganic.com"
PO_COLLECTIONS = ("new-in-food-drink", "new-in-vegan", "new-in-keto", "london-brands")
PO_SKIP = re.compile(r"^planet organic$|gozney|love ?cocoa|booja", re.I)


def planet_organic(collections=PO_COLLECTIONS, max_pages=20):
    """Retail range reviews: Planet Organic's public "new in" food and drink collections and its London brands
    collection (Shopify storefront; robots.txt allows /collections/, checked 2026-12-31). Each product card in the
    page's product JSON names its brand ("vendor"); the brand's own site is found from the name. The retailer's
    own label and excluded brands are left out."""
    out = {}
    for c in collections:
        seen = set()
        for n in range(1, max_pages + 1):
            url = f"{PO}/collections/{c}" + (f"?page={n}" if n > 1 else "")
            try:
                page = fetch(url)
            except Exception:  # noqa: BLE001
                break
            names = {html.unescape(json.loads(f'"{v}"')).strip() for v in re.findall(r'"vendor":"((?:[^"\\]|\\.)+)"', page)}
            names = {v for v in names if v and not PO_SKIP.search(v)}
            if not names - seen:
                break
            seen |= names
            for name in names:
                short = re.sub(r"\s+", " ", COMPANY_SUFFIX.sub(" ", name)).strip(" .,&-")
                slug = re.sub(r"[^a-z0-9]+", "-", short.lower()).strip("-")
                if len(slug) >= 3:
                    out.setdefault(slug, {"name": short, "slug": slug, "src": f"{PO}/collections/{c}"})
            time.sleep(1)
    return list(out.values())


PO_NONFOOD_COLL = re.compile(r"skin|beauty|hair|body|bath|make-?up|deodor|fragrance|oral|dental|household|cleaning|"
                             r"laundry|baby-care|sanitary|period|supplement|vitamin|mineral|probiotic|protein-powder|"
                             r"fitness|sports-nutrition|pet|candle|gift-card", re.I)


def planet_organic_all():
    """The rest of Planet Organic's range: page 1 of every public collection in its collections sitemap (brand,
    category and seasonal collections), skipping clearly non-food ones (skincare, household, supplements). Brands
    already looked up from the "new in" collections are not looked up again."""
    xml = fetch(f"{PO}/sitemap.xml")
    sm = re.search(r"<loc>([^<]*sitemap_collections_1\.xml[^<]*)</loc>", xml)
    colls = re.findall(r"<loc>https://www\.planetorganic\.com/collections/([a-z0-9-]+)</loc>",
                       fetch(html.unescape(sm.group(1)))) if sm else []
    colls = [c for c in dict.fromkeys(colls) if c not in PO_COLLECTIONS and not PO_NONFOOD_COLL.search(c)]
    done_path = os.path.join(DIR, "planet_organic_done.jsonl")
    done = {json.loads(line)["slug"] for line in open(done_path)} if os.path.exists(done_path) else set()
    return [e for e in planet_organic(colls, max_pages=1) if e["slug"] not in done]


CF = "https://www.cotswold-fayre.co.uk"
# non-food brands in the range (tissue and household, dog treats) and the wholesaler's own name
CF_SKIP = re.compile(r"cotswold fayre|adios plastic|who gives a crap|cheeky panda|for dogs|\bdog\b|gozney|love ?cocoa|"
                     r"booja", re.I)


def cotswold_fayre_names(pages):
    """[(page url, html)] -> brand entries: the A-Z list links (<a href="/collections/x">Name</a>) and the new-brand
    collection cards (card link, then the logo's alt text naming the brand)."""
    out = {}
    for url, page in pages:
        pairs = re.findall(r'<a href="/collections/([a-z0-9-]+)">([^<]{2,60})</a>', page)
        pairs += re.findall(r'href="/collections/([a-z0-9-]+)"\s*class="collection-card__wrapper[^>]*>.*?alt="([^"]{2,60})"',
                            page, re.S)
        for handle, name in pairs:
            name = re.sub(r"\s+", " ", html.unescape(name)).strip()
            if not name or CF_SKIP.search(name) or CF_SKIP.search(handle.replace("-", " ")):
                continue
            slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
            if len(slug) >= 3:
                out.setdefault(slug, {"name": name, "slug": "cf-" + slug, "src": url})
    return list(out.values())


def cotswold_fayre():
    """Retail range reviews: the brands Cotswold Fayre stocks (Brands A-Z) and has newly taken on (New Brands)."""
    pages = []
    for p in ("new-brands", "brands"):
        url = f"{CF}/pages/{p}"
        try:
            pages.append((url, fetch(url)))
        except Exception:  # noqa: BLE001
            continue
        time.sleep(1)
    return cotswold_fayre_names(pages)


EP = "https://www.epicurium.co.uk"
EP_SKIP = re.compile(r"\bcbd\b|booja|gozney|love ?cocoa", re.I)


def epicurium_names(sitemap):
    """page sitemap XML -> brand entries from the /our-brands/<slug>/ pages (a trailing -2 is a WordPress duplicate
    slug, not part of the name)."""
    out = {}
    for slug in re.findall(r"<loc>" + re.escape(EP) + r"/our-brands/([a-z0-9-]+)/?</loc>", sitemap):
        base = re.sub(r"-\d+$", "", slug)
        name = base.replace("-", " ").title()
        if len(base) >= 3 and not EP_SKIP.search(name):
            out.setdefault(base, {"name": name, "slug": "ep-" + base, "src": f"{EP}/our-brands/{slug}/"})
    return list(out.values())


def epicurium():
    """Retail range reviews: the brands Epicurium wholesales (its /our-brands/ pages)."""
    return epicurium_names(fetch(f"{EP}/page-sitemap1.xml") + fetch(f"{EP}/page-sitemap2.xml"))


GC = "https://www.greencity.coop"
# household, cleaning, body-care and pet brands in the wholefoods range, and the client's excluded brands
GC_SKIP = re.compile(r"\bcbd\b|booja|gozney|love ?cocoa|adios plastic|ecover|faith in nature|bio-?d\b|method|"
                     r"who gives a crap|cheeky panda|ecozone|dr\.? ?bronner|weleda|jason|green people|pukka herbs? body|"
                     r"natracare|mooncup|tom'?s of maine|georganics|aloe|soap|shampoo|toothpaste|skin|\bdog\b|\bcat\b|"
                     r"bolsius|naked paper|vegware|loofco|oceansaver|urban good maps|waxyz|eco ?(?:green )?living|"
                     # the wholesaler itself, and wholesalers whose sites block this crawler (STATUS do-not-retry)
                     r"greencity|^suma$|infinity foods|marigold|revolver coop", re.I)


def greencity_names(page):
    """brands page HTML -> brand entries from the /brand/<slug> links and their titles."""
    out = {}
    for slug, title in re.findall(r'href="' + re.escape(GC) + r'/brand/([^"/]+)"\s+title="([^"]{2,60})"', page):
        name = re.sub(r"\s+", " ", html.unescape(title)).strip()
        key = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        if len(key) >= 3 and not GC_SKIP.search(name):
            out.setdefault(key, {"name": name, "slug": "gc-" + key, "src": f"{GC}/brand/{slug}"})
    return list(out.values())


def greencity():
    """Retail range reviews: the brands Greencity Wholefoods stocks (its Brands page)."""
    return greencity_names(fetch(f"{GC}/brands/"))


IF = "https://www.infinityfoodswholesale.coop"
# sitemap sections that are not food: household and non-food, supplements, pet food
IF_NOT_FOOD = re.compile(r"^household-and-non-food/|/supplements$|/pet-foods", re.I)


def infinity_names(price_csv, sitemap, src=IF + "/price-lists-and-subscribe/ms-excel-csv"):
    """Public price list CSV (one row per product, with a brand column) and the product sitemap (URLs are
    /<section>/<subsection>/<description>-<brand>-<size>) -> brand entries. A brand is kept when more of its products
    sit in food sections than in household, body-care, supplement or pet sections; a brand with no product found in
    the sitemap is kept for the food check in find()."""
    import collections
    import csv as _csv
    import io
    prods = [p.split("/") for p in re.findall(r"<loc>" + re.escape(IF) + r"/([^<]+)</loc>", sitemap)]
    prods = [p for p in prods if len(p) == 3]
    out = {}
    for row in _csv.DictReader(io.StringIO(price_csv.lstrip("\ufeff"))):
        name = re.sub(r"\s+", " ", html.unescape(row.get("brand") or "")).strip()
        key = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        if len(key) < 3 or key in out or GC_SKIP.search(name) or key.startswith("infinity"):
            continue  # the wholesaler's own brands (Infinity Foods, Infinity Bulk) and GC_SKIP's non-food names
        cats = collections.Counter("no" if IF_NOT_FOOD.search(p[0] + "/" + p[1]) else "food"
                                   for p in prods if f"-{key}-" in f"-{p[2]}-")
        if cats["no"] >= cats["food"] and cats["no"]:
            continue
        out[key] = {"name": name, "slug": "if-" + key, "src": src}
    return list(out.values())


def infinity():
    """Retail range reviews: the brands Infinity Foods (Brighton workers' co-op wholesaler of organic and natural food)
    stocks, from its public MS Excel (CSV) price list download and product sitemap. robots.txt allows all with
    Crawl-delay: 10, so the two fetches are 10 s apart."""
    price_csv = fetch(IF + "/price-lists-and-subscribe/ms-excel-csv")
    time.sleep(10)
    return infinity_names(price_csv, fetch(IF + "/php/seo/sitemap/index.php?action=display"))


NG = "https://www.naturalgrocery.co.uk"
# the store's food top-level categories (WooCommerce product_cat-* classes on a brand page's product cards);
# a brand with none of these stocks only household, personal care, supplements, cards or clothing
NG_FOOD_CATS = {"grocery", "drink", "fresh", "frozen", "raw-food", "bulk", "chilled", "bakery", "snacks-treats",
                "chocolate", "sweets", "soft-drinks", "tea", "coffee", "breakfast-cereals"}
NG_SKIP = re.compile(r"\bcbd\b|booja|gozney|love ?cocoa|natural grocery|^suma$|infinity foods|marigold|"
                     r"revolver coop|greencity", re.I)


def naturalgrocery_brand(url, page):
    """A brand archive page -> entry, or None when the brand stocks no food or is excluded."""
    m = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S)
    name = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", m.group(1)))).strip() if m else ""
    name = re.sub(r"\.$", "", name)
    cats = set(re.findall(r"product_cat-([a-z0-9-]+)", page))
    slug = url.rstrip("/").rsplit("/", 1)[-1]
    if len(name) < 2 or NG_SKIP.search(name) or not cats & NG_FOOD_CATS:
        return None
    return {"name": name, "slug": "ng-" + slug, "src": url, "new": "whats-new" in cats}


def naturalgrocery(max_brands=1000):
    """Retail range reviews: the brands The Natural Grocery Store (independent natural food retailer, Cheltenham,
    est. 1998) stocks, from its public product_brand sitemap; each brand page is read once to keep food brands
    only, and brands in its What's New range go first. robots.txt allows all; llms.txt describes the shop and
    sets no AI restriction. 1.5 s between page fetches."""
    urls = re.findall(r"<loc>\s*(" + re.escape(NG) + r"/brand/[^<\s]+)", fetch(NG + "/product_brand-sitemap.xml"))
    out = []
    for u in list(dict.fromkeys(urls))[:max_brands]:
        time.sleep(1.5)
        try:
            e = naturalgrocery_brand(u, fetch(u))
        except Exception:  # noqa: BLE001
            continue
        if e:
            out.append(e)
    return sorted(out, key=lambda e: not e["new"])


SC = "https://www.souschef.co.uk"
# the store's own brand, the client's excluded brands and other retailers/wholesalers carried as vendors
SC_SKIP = re.compile(r"^sous chef\b|\bcbd\b|booja|gozney|love ?cocoa|^suma\b|infinity foods|greencity|"
                     r"^(?:various|provider|unknown|default)$", re.I)


def souschef_vendors(page):
    """A Sous Chef collection page -> [(vendor, type)] from the product JSON the page embeds (Shopify analytics
    block: "vendor":"...","type":"..."); JSON string escapes are decoded."""
    out = []
    for v, t in re.findall(r'"vendor":("(?:[^"\\]|\\.)*"),"type":("(?:[^"\\]|\\.)*")', page):
        try:
            out.append((html.unescape(json.loads(v)).strip(), json.loads(t).strip()))
        except ValueError:
            continue
    return out


def souschef_names(pages, src=SC + "/collections/ingredients"):
    """Collection pages (new arrivals first) -> brand entries for vendors with Ingredients products (food and
    drink; Cookware, Tableware, Gifts and Bundle products are not food). Order of first appearance is kept, so
    new arrivals go first."""
    out = {}
    for page, url in pages:
        for vendor, typ in souschef_vendors(page):
            name = re.sub(r"\s+", " ", vendor)
            key = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
            if typ != "Ingredients" or len(key) < 3 or key in out or SC_SKIP.search(name):
                continue
            out[key] = {"name": name, "slug": "sc-" + key, "src": url or src, "new": "new-arrivals" in (url or "")}
    return list(out.values())


def souschef(max_pages=120):
    """Retail range reviews: the brands Sous Chef (independent UK specialist food and cooking retailer, London)
    stocks, from its public new-arrivals and ingredients collection pages (vendor and product type from the
    product data each page embeds). Shopify storefront; robots.txt allows /collections/ and paging (it disallows
    only sort_by and filter query strings) and names no AI crawler; llms.txt sets no AI restriction (checked
    2027-01-02). 1.5 s between page fetches."""
    pages = []
    for coll in ("new-arrivals", "ingredients"):
        for n in range(1, max_pages + 1):
            url = f"{SC}/collections/{coll}" + (f"?page={n}" if n > 1 else "")
            try:
                page = fetch(url)
            except Exception:  # noqa: BLE001
                break
            time.sleep(1.5)
            if not souschef_vendors(page):
                break
            pages.append((page, url))
            last = max([int(x) for x in re.findall(r"[?&]page=(\d+)", page)] or [1])
            if n >= last:
                break
    return souschef_names(pages)


AC = "https://www.abelandcole.co.uk"
# food category pages only (household, flowers-plants, supplements, offers, recipes are not read)
AC_PAGES = ("/new/new", "/bakery", "/bakery/bread", "/bakery/cakes-patisserie", "/bakery/gluten-free",
            "/bakery/rolls-baps-baguettes", "/drinks", "/drinks/beers-wines-spirits", "/drinks/soft-drinks",
            "/drinks/tea-coffee-hotchocolate", "/fresh-chilled", "/fresh-chilled/dairy", "/fresh-chilled/free-from",
            "/fresh-chilled/fridge", "/fresh-chilled/fruit-veg", "/fresh-chilled/meat-fish", "/pantry",
            "/pantry/breakfast", "/pantry/food-cupboard", "/pantry/free-from", "/pantry/home-baking", "/pantry/snacks")
AC_SKIP = re.compile(r"^abel\b|abel (?:&|and) cole|\bcbd\b|booja|gozney|love ?cocoa|^(?:various|unknown|default)$|"
                     r"\?|recipes?\b|organic blooms|natracare|bio-d|loofco|kiss me mistletoe|natural vitality|miniml|pinks boutique|"
                     # recipe-box dishes and box labels, non-food (paper, period care, garden, wildlife) and the
                     # wholesaler Suma (do-not-retry source)
                     r"^this week\b|[,:]|^(?:fixed|customisable) contents$|^fairtrade$|^ripen at home$|who gives a crap|"
                     r"^totm$|eco green living|compost|vital seeds|coco & coir|wildlife world|natural grower|"
                     r"if you care|^suma$|^fushi$|^bodymatter$", re.I)


def ac_brands(page):
    """A category page -> product brand names from the product data it embeds (\"productBrand\":\"...\" inside
    an escaped JSON string); \\u escapes are decoded."""
    out = []
    for v in re.findall(r'productBrand\\":\\"((?:[^"\\]|\\u[0-9a-fA-F]{4})*)\\"', page):
        try:
            out.append(html.unescape(json.loads('"' + v + '"')).strip())
        except ValueError:
            continue
    return out


def ac_producers(page):
    """The /producers page -> producer names (brand tiles and feature cards)."""
    names = re.findall(r'class="brand-name">(.*?)</div>', page, re.S) + re.findall(r"<h2>(.*?)</h2>", page, re.S)
    return [html.unescape(re.sub(r"<[^>]+>", "", n)).strip() for n in names]


def abelandcole_names(pages, producers_page=""):
    """(page, url) category pages plus the producers page -> brand entries; order of first appearance (new in
    first), producers not seen in a category page last."""
    out = {}
    items = [(b, url) for page, url in pages for b in ac_brands(page)]
    items += [(n, AC + "/producers") for n in ac_producers(producers_page)]
    for name, url in items:
        name = re.sub(r"\s+", " ", name.replace("\u2019", "'").replace("\u2018", "'")).rstrip(".")
        key = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        if len(key) < 3 or key in out or AC_SKIP.search(name):
            continue
        out[key] = {"name": name, "slug": "ac-" + key, "src": url, "new": url.endswith("/new/new")}
    return list(out.values())


def abelandcole():
    """Retail range reviews: the brands Abel & Cole (UK organic online grocer) stocks, from its public food
    category pages and its producers page. robots.txt names no AI crawler (checked 2027-01-02). 3 s between
    page fetches."""
    pages = []
    for path in AC_PAGES:
        try:
            pages.append((fetch(AC + path), AC + path))
        except Exception:  # noqa: BLE001
            pass
        time.sleep(3)
    try:
        prod = fetch(AC + "/producers")
    except Exception:  # noqa: BLE001
        prod = ""
    return abelandcole_names(pages, prod)


ND = "https://www.norfolk-deli.co.uk"
ND_SKIP = re.compile(r"norfolk deli|\bcbd\b|booja|gozney|love ?cocoa|^(?:various|unknown|default|vendor-unknown)$", re.I)
# product types that are not food or drink (hampers are the deli's own boxes of other makers' products)
ND_NOT_FOOD = re.compile(r"hamper|gift ?card|voucher|candle|soap|diffuser|homeware|\bmerch|clothing|tote|\bbook|"
                         r"card\b|wrap|ceramic|board\b|knife|kitchenware|toiletr|beauty|\bpet\b|dog|ticket|event", re.I)


def norfolkdeli_names(pages):
    """Collection pages -> brand entries, one per vendor with a food or drink product; order of first appearance."""
    out = {}
    for page, url in pages:
        for vendor, typ in souschef_vendors(page):
            name = re.sub(r"\s+", " ", vendor.replace("\u2019", "'")).strip()
            key = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
            if ND_NOT_FOOD.search(typ) or len(key) < 3 or key in out or ND_SKIP.search(name):
                continue
            out[key] = {"name": name, "slug": "nd-" + key, "src": url, "new": False}
    return list(out.values())


def norfolkdeli(max_pages=80):
    """Retail range reviews: the brands The Norfolk Deli (independent deli, Hunstanton) stocks, from its public
    /collections/all pages (vendor and product type from the product data each page embeds). 3 s between page
    fetches; a refused or rate-limited page ends the listing (never retried harder)."""
    pages = []
    for n in range(1, max_pages + 1):
        url = f"{ND}/collections/all" + (f"?page={n}" if n > 1 else "")
        try:
            page = fetch(url)
        except Exception:  # noqa: BLE001
            break
        time.sleep(3)
        if not souschef_vendors(page):
            break
        pages.append((page, url))
    return norfolkdeli_names(pages)


CHEESE_SHOPS = ("https://www.cambridgecheese.com", "https://thecheesesociety.co.uk")
# the shops' own labels (gift boxes, packs, subscriptions, house chutneys) and the client's excluded brands
CHEESE_SKIP = re.compile(r"cambridge ?cheese|^the cheese society$|\bcbd\b|booja|gozney|love ?cocoa|"
                         r"^(?:various|unknown|default|vendor-unknown)$", re.I)
CHEESE_NOT_FOOD = re.compile(ND_NOT_FOOD.pattern + r"|subscription|gift", re.I)


def cheeseshops_names(pages):
    """Collection pages of both cheese shops -> brand entries, one per vendor with a food or drink product; order
    of first appearance. Slugs are keyed on the vendor only, so a maker both shops stock is checked once."""
    out = {}
    for page, url in pages:
        for vendor, typ in souschef_vendors(page):
            name = re.sub(r"\s+", " ", vendor.replace("\u2019", "'")).strip()
            key = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
            if not typ or CHEESE_NOT_FOOD.search(typ) or len(key) < 3 or key in out or CHEESE_SKIP.search(name):
                continue
            out[key] = {"name": name, "slug": "cs-" + key, "src": url, "new": False}
    return list(out.values())


def cheeseshops(max_pages=60):
    """Retail range reviews: the makers two independent English cheesemongers stock, from the public
    /collections/all pages of The Cambridge Cheese Company (Cambridge) and The Cheese Society (Lincoln) (Shopify
    product data each page embeds: vendor and product type). 3 s between page fetches; a refused or rate-limited
    page ends that shop's listing (never retried harder)."""
    pages = []
    for base in CHEESE_SHOPS:
        for n in range(1, max_pages + 1):
            url = f"{base}/collections/all" + (f"?page={n}" if n > 1 else "")
            try:
                page = fetch(url)
            except Exception:  # noqa: BLE001
                break
            time.sleep(3)
            if not souschef_vendors(page):
                break
            pages.append((page, url))
    return cheeseshops_names(pages)


DELIS = ("https://www.finecheese.co.uk", "https://www.partridges.co.uk")
# the shops' own labels, the client's excluded brands and placeholder vendors
DELIS_SKIP = re.compile(r"fine cheese co|^partridges?\b|\bcbd\b|booja|gozney|love ?cocoa|"
                        r"^(?:various|unknown|default|vendor-unknown|brand|my store)$", re.I)
DELIS_NOT_FOOD = re.compile(CHEESE_NOT_FOOD.pattern + r"|\bbag\b|\bcloth|apron|glassware|\bglass(?:es)?\b|"
                            r"napkin|tea towel|\btoy|stationery|\bgrater|slate", re.I)


def delis_names(pages):
    """Collection pages of both delis -> brand entries, one per vendor with a food or drink product; order of
    first appearance. Slugs are keyed on the vendor only, so a maker both delis stock is checked once."""
    out = {}
    for page, url in pages:
        for vendor, typ in souschef_vendors(page):
            name = re.sub(r"\s+", " ", vendor.replace("\u2019", "'")).strip()
            key = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
            # Partridges gives no product type (every type is blank), so only its vendor names are filtered; each
            # site found is still kept only when its homepage reads as food or drink
            blank_bad = not typ and not url.startswith(DELIS[1])
            if blank_bad or DELIS_NOT_FOOD.search(typ) or len(key) < 3 or key in out or DELIS_SKIP.search(name):
                continue
            out[key] = {"name": name, "slug": "dl-" + key, "src": url, "new": False}
    return list(out.values())


def delis(max_pages=150):
    """Retail range reviews: the makers two independent UK delicatessens stock, from the public /collections/all
    pages of The Fine Cheese Co. (Bath) and Partridges (Chelsea, London) (Shopify product data each page embeds:
    vendor and product type). 3 s between page fetches; a refused or rate-limited page ends that shop's listing
    (never retried harder)."""
    pages = []
    for base in DELIS:
        for n in range(1, max_pages + 1):
            url = f"{base}/collections/all" + (f"?page={n}" if n > 1 else "")
            try:
                page = fetch(url)
            except Exception:  # noqa: BLE001
                break
            time.sleep(3)
            if not souschef_vendors(page):
                break
            pages.append((page, url))
    return delis_names(pages)


def article_site(entry):
    """The brand's own website linked from the article body (the first link that is not the publisher,
    a retailer, a social network or a data firm)."""
    page = fetch(entry["src"])
    i = page.find("post_content")
    body = page[i:] if i >= 0 else ""
    j = body.find("grocery-gazette")  # the publisher's own social links close the article
    body = body[:j] if j > 0 else body[:30000]
    for href in re.findall(r'href="(https?://[^"]+)"', body):
        href = html.unescape(href)
        # 2026-12-30: a deep link to another site is a story (publisher, research firm, trade body), not the brand
        if re.match(r"https?://[^/]+/[^?#]*[a-z0-9-]{25,}", href) or re.search(r"/(?:news|press|insights|blog)/", href):
            continue
        if not GG_SKIP_LINK.search(ub.domain(href)) and not emails.is_aggregator(href):
            return emails.normalize_url(href)
    return ""


def detail_site(entry):
    """The member's own website from its BFFF detail page: the link beside the laptop icon."""
    _, page = http.get(entry["src"], timeout=30, headers=UA, max_bytes=5_000_000)
    m = re.search(r'fa-laptop".*?<a href="(https?://[^"]+)"', page, re.S)
    if not m or m.start(1) - m.start() > 400:
        return ""
    return emails.normalize_url(html.unescape(m.group(1)))


def check_site(site, article=False):
    """A listed website, kept when the homepage reads as food or drink and a page shows a UK address or phone."""
    try:
        final, page = http.get(site, timeout=12)
    except Exception:  # noqa: BLE001
        return ""
    if emails.is_aggregator(final):
        return ""
    summ = gtm_wdc.page_summary(page)
    if article and (GG_SKIP_LINK.search(ub.domain(final)) or GG_NOT_BRAND_PAGE.search(summ)):
        return ""  # publishers, trade bodies, charities and awards are not brands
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
           "grocery_gazette": (grocery_gazette, "Retail range reviews: Grocery Gazette new retailer listings"),
           "grocery_gazette_2023": (lambda: grocery_gazette(2023, 2024),
                                    "Retail range reviews: Grocery Gazette new retailer listings (2023-2024)"),
           "clf": (clf, "CLF Wholesale brand list"),
           "fdf": (fdf, "Food and Drink Federation members"),
           "vegsoc": (vegsoc, "Vegetarian Society Approved brand list"),
           "taste_london": (taste_london, "Taste of London artisan producers"),
           "wba": (world_bread_awards, "World Bread Awards winners and runners-up"),
           "planet_organic": (planet_organic, "Retail range reviews: Planet Organic new-in food and drink and London brands"),
           "planet_organic_all": (planet_organic_all, "Retail range reviews: Planet Organic food and drink range"),
           "cotswold_fayre": (cotswold_fayre, "Retail range reviews: Cotswold Fayre wholesale brand range and new brands"),
           "epicurium": (epicurium, "Retail range reviews: Epicurium wholesale brand range"),
           "greencity": (greencity, "Retail range reviews: Greencity Wholefoods wholesale brand range"),
           "infinity": (infinity, "Retail range reviews: Infinity Foods wholesale brand range"),
           "naturalgrocery": (naturalgrocery, "Retail range reviews: The Natural Grocery Store brand range and new listings"),
           "souschef": (souschef, "Retail range reviews: Sous Chef specialist food range and new arrivals"),
           "abelandcole": (abelandcole, "Retail range reviews: Abel & Cole organic grocery range and producers"),
           "norfolkdeli": (norfolkdeli, "Retail range reviews: The Norfolk Deli local producer and deli range"),
           "cheeseshops": (cheeseshops, "Retail range reviews: Cambridge Cheese Company and The Cheese Society makers"),
           "delis": (delis, "Retail range reviews: The Fine Cheese Co. and Partridges deli makers")}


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


# 2026-12-31: a name lookup can land on a pet food or hair-care maker with the same name (Planet Organic "Jasper's"
# crisps matched a dog food site; a hair-loss supplement read as food); their homepage title says so.
# 2027-01-01: Greencity "Hellenic" (Greek foods) matched Hellenic Systems, factory software for meat processors.
NAME_NOT_FOOD = re.compile(ub.PET_FOOD.pattern + r"|hair (?:loss|growth|regrowth)|shampoo|\bsoftware\b|"
                           r"\b(?:MES|ERP) (?:systems?|software|solutions?)\b|systems provider", re.I)


# 2027-01-01: retail and wholesale ranges list product brands, so a name lookup that lands on a cafe, pub kitchen or
# restaurant of the same name is the wrong business (Cotswold Fayre "Miller's" crackers matched The Miller's Kitchen
# cafe; "Proper" crisps matched Proper Kitchen at a brewery).
RANGE_SOURCES = {"clf", "grocery_gazette", "grocery_gazette_2023", "planet_organic", "planet_organic_all", "cotswold_fayre",
                 "epicurium", "greencity", "infinity", "naturalgrocery", "souschef", "abelandcole", "norfolkdeli",
                 "cheeseshops", "delis"}
RANGE_VENUE = re.compile(gtm_wdc.VENUE.pattern + r"|\b(?:menus?|private hire|opening hours|wood-fired)\b", re.I)
# 2027-01-02: a venue homepage whose title and description are bare ("Home | Rizzoli", "Mangal Kitchen") says so
# in the page text instead: Sous Chef "Rizzoli" matched Caffe Rizzoli, a prosecco bar and caffe in Sheffield, and
# "Mangal" matched Mangal Kitchen, a Turkish restaurant. The top of the visible text is checked for these phrases.
RANGE_VENUE_TEXT = re.compile(r"\b(?:book (?:a|your) table|reserve (?:a|your) table|table bookings?|(?:discover|visit) our "
                              r"restaurant|(?:prosecco|wine|cocktail|espresso) bar (?:and|&) caff?[eè]|"
                              r"caff?[eè] (?:and|&) (?:prosecco |wine |cocktail )?bar)\b", re.I)


def range_venue(summ, page):
    """True when a page found for a range brand's name is a restaurant, cafe or bar of the same name."""
    return bool(RANGE_VENUE.search(summ) or RANGE_VENUE_TEXT.search(emails.visible_text(page)[:2500]))


# 2027-01-02: makers often trade on a shorter name than the one a retailer lists ("Colston Bassett Dairy" at
# colstonbassett.com, "The Fine Cheese Co." at finecheese.co.uk). The lookup also tries the name with trailing trade
# words taken off; the stripped name must keep two words or eight letters, so a bare place or surname is not tried.
TRADE_TAIL = re.compile(r"\s+(?:(?:&|and)\s+sons?|farmhouse|cheese(?:s|makers?)?|creamery|dairy|dairies|company|"
                        r"co\.?|foods?|ltd\.?|limited|uk)\s*$", re.I)


def name_variants(name, most=2):
    """The listed name, then the name with trailing trade words taken off one at a time, while what is left keeps
    two words (a leading "The" not counted) or eight letters; at most `most` shorter names."""
    out, short = [name], name.strip(" .,")
    while len(out) <= most:
        cut = TRADE_TAIL.sub("", short).strip(" .,&-")
        cut = re.sub(r"(?i)\s+and$", "", cut)  # 2027-01-02: "Cooks and Co" leaves "Cooks", not "Cooks and"
        if cut == short:
            break
        short = cut
        core = re.sub(r"(?i)^the\s+", "", short)
        if len(re.findall(r"[A-Za-z0-9']+", core)) < 2 and len(discover.slug(core)) < 8:
            break
        out.append(short)
    return out


def find(name, dns, brands_only=False, variants=None):
    """The brand's site from its name (`variants`: the names to try, default name_variants(name)); the domain is
    always checked against the full name."""
    seen = []
    for v in (variants if variants is not None else name_variants(name)):
        seen += [d for d in discover.candidates(v, "")[:16] if d not in seen]
    for d in seen:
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
        if brands_only and range_venue(summ, page):
            continue
        if uk_ipo.NOT_BRAND.search(summ) or gtm_wdc.NOT_FOOD_PAGE.search(summ) or NAME_NOT_FOOD.search(summ) or \
                not uk_ipo.food_site(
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


# 2027-01-02: the revisit pass found Pacific West Foods at pacificwestfoods.com, the group's country selector, while
# its UK arm at pacificwestfoods.co.uk was already listed (round 08). A name-found site whose name label (the domain
# without its TLD) is already listed under another TLD is the same business and is skipped.
def site_label(d):
    """The domain without www. and its TLD ("pacificwestfoods" for pacificwestfoods.co.uk); "" when too short to tell."""
    d = re.sub(r"^www\.", "", (d or "").lower())
    label = re.sub(r"\.(?:co|org|ltd|plc|me|net)\.uk$|\.[a-z]{2,}$", "", d)
    return "" if "." in label or len(label) < 6 else label


# 2027-01-02: second pass over the older name lists. name_variants() came in with the cheeseshops source, so every
# list checked before it was looked up under its full listed name only. The revisit pass takes the names those runs
# found no site for (from the *_done.jsonl ledgers, name rebuilt from the slug, so no list page is fetched again)
# and tries only the shorter names. BFFF names were never looked up by name (the member page gave the site), so
# they get the full name too. Grocery Gazette entries are headlines, not names, and are left out.
REVISIT_SKIP = {"cheeseshops", "delis", "grocery_gazette", "grocery_gazette_2023"}
SLUG_PREFIX = {"cotswold_fayre": "cf", "epicurium": "ep", "greencity": "gc", "infinity": "if", "naturalgrocery": "ng",
               "souschef": "sc", "abelandcole": "ac", "norfolkdeli": "nd"}
SRC_PAGE = {"vegsoc": "https://vegsoc.org/brands/{}/", "taste_london": "https://london.tastefestivals.com/artisan-producers/{}/",
            "clf": "https://www.clfwholesale.com/brands", "fdf": "https://www.fdf.org.uk/fdf/about-fdf/members-list/",
            "bfff": "https://bfff.co.uk/members/", "wba": "https://www.worldbreadawards.com/competition/winners/",
            "planet_organic": PO + "/collections/new-in-food-drink", "planet_organic_all": PO + "/collections",
            "cotswold_fayre": CF + "/pages/brands", "epicurium": EP + "/our-brands/", "greencity": GC + "/brands/",
            "infinity": IF + "/price-lists-and-subscribe/ms-excel-csv", "naturalgrocery": NG,
            "souschef": SC + "/collections/ingredients", "abelandcole": AC, "norfolkdeli": ND + "/collections/all"}


def revisit_entries(done_dir=DIR):
    """Entries from the older lists that found no site and have a shorter name to try, one per set of names
    (the same brand on several lists is looked up once). Each carries the names still to try."""
    out, seen = [], set()
    for f in sorted(os.listdir(done_dir)):
        src = f[:-len("_done.jsonl")] if f.endswith("_done.jsonl") else ""
        if src not in SOURCES or src in REVISIT_SKIP:
            continue
        for line in open(os.path.join(done_dir, f)):
            r = json.loads(line)
            if r.get("site"):
                continue
            slug = r["slug"]
            key = slug.split("-", 1)[1] if src in SLUG_PREFIX and slug.startswith(SLUG_PREFIX[src] + "-") else slug
            name = re.sub(r"(\w) S\b", r"\1's", key.replace("-", " ").title())  # "flynn-s" was "Flynn's"
            names = name_variants(name)
            todo = names if src == "bfff" else names[1:]
            if not todo or tuple(todo) in seen:
                continue
            seen.add(tuple(todo))
            out.append({"name": name, "slug": f"{src}:{slug}", "source": src, "variants": todo,
                        "src": SRC_PAGE[src].format(key) if "{}" in SRC_PAGE[src] else SRC_PAGE[src]})
    return out


SOURCES["revisit"] = (revisit_entries, "Second pass over earlier retail range, member and award name lists "
                                      "(shorter trade names)")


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
    labels_known = {site_label(x) for x in dom_known} - {""}
    stats = {"checked": 0, "site": 0, "new": 0}

    def work(e):
        name = e["name"] if a.source in ("revisit", "clf", "fdf", "bfff", "grocery_gazette", "grocery_gazette_2023", "wba",
                                       "planet_organic", "planet_organic_all", "cotswold_fayre", "epicurium", "greencity", "infinity",
                                       "naturalgrocery", "souschef", "abelandcole", "norfolkdeli", "cheeseshops", "delis") else page_name(e)
        time.sleep(0.5)  # gentle on the register
        if e.get("article"):  # a news post: the brand's own link in the article, else the brand named in the headline
            try:
                listed = article_site(e)
            except Exception:  # noqa: BLE001
                listed = ""
            site = check_site(listed, article=True) if listed else ""
            e["linked"] = bool(site)
            if not site and name:
                site = find(name, dns, a.source in RANGE_SOURCES)
            if site and not name:
                name = ub.domain(site).split(".")[0].replace("-", " ").title()
        elif e.get("detail"):  # the list links the member's own site
            try:
                listed = detail_site(e)
            except Exception:  # noqa: BLE001
                listed = ""
            site = check_site(listed) if listed else ""
        elif e.get("variants"):  # revisit pass: only the names the first pass did not try
            site = find(name, dns, e["source"] in RANGE_SOURCES, variants=e["variants"])
        else:
            site = find(name, dns, a.source in RANGE_SOURCES)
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
            if d in dom_known or site_label(d) in labels_known:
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
            labels_known.add(site_label(d))
            stats["new"] += 1
            if e.get("variants") and rec.get("title"):  # the name was rebuilt from a slug: the site's title reads better
                name = ub.clean_brand(f"{rec['title']} | {name}", rec["final"])
            batch.append({"brand": name, "website": rec["final"].split("?")[0].split("#")[0], "email": good[0],
                          "other_emails": "; ".join(good[1:4]), "category": uk_cc.category(d + " " + name),
                          "city": "", "region": "", "country": "UK", "postcode": "", "phone": "",
                          "source_url": src.get(good[0], rec["final"]),
                          "found_via": (f"{SOURCES[e['source']][1]} ({e['src']}); site found from the shorter trade "
                                        f"name ({' / '.join(e['variants'])}) on a second pass, shows a UK address")
                          if e.get("variants") else
                          f"{label} ({e['src']}); " + ("site linked from the article" if e.get("linked") else
                                                                     "site linked from the member page" if e.get("detail") else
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
