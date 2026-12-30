"""Brand check for Columbus master rows (2026-12-30): an Instagram handle, website or email that names a
different business than the venue it sits on is taken off that venue, and the reason is written in `source`.

Map and directory sources sometimes attach the wrong business's contact to a venue: a chain store's site and
Instagram on a pizzeria (Renaldi's Pizzeria with aldi.us and @aldiusa), or one restaurant's free-mail address
on another (Los Mariachis 2 with joeandmimispizzeria@yahoo.com). The checks are deliberately narrow, so a
venue's own differently-named account (@eatatjoyas on Joyas, @lcgoat on The Goat) is never touched:

- Instagram: the handle does not match the venue's name, nor its own website (when that website matches its
  name), while another venue in the master has a name that does match the handle: it is that venue's account.
- Website: the domain does not match the venue's name, while another venue with the same domain does.
  Contacts that came from that site (an email on the domain, a form on it, an Instagram matching it) go too.
- Email: a free-mail address whose user part spells another venue's full name and not this venue's. It moves
  to that venue when it is in the same town and has no email; otherwise it is only cleared. An "email" whose
  user part starts with "www." and names another business is a website pasted into the email field: cleared.

Name abbreviations count as matches: initials (DQ = Dairy Queen), a shared 5-letter prefix (Speedy Cafe =
speedway), or close spelling (Hot Heads Burritos = hotheadburritos).
"""

import collections
import difflib
import os
import re
import sys
import unicodedata
import urllib.parse

# Words too common to identify a business on their own.
GENERIC = {"pizza", "pizzeria", "cafe", "coffee", "grill", "grille", "bar", "pub", "tavern", "kitchen",
           "restaurant", "bakery", "brewing", "brewery", "company", "market", "house", "diner", "food", "foods",
           "catering", "eatery", "bistro", "deli", "tacos", "taco", "mexican", "chinese", "italian", "wings",
           "burger", "burgers", "shop", "shoppe", "winery", "wine", "cream", "sweet", "sweets", "candy", "ohio",
           "columbus", "the", "and", "llc", "inc", "express", "buffet", "garden", "street", "family", "city",
           "station", "lounge", "club", "center", "place", "spot", "corner", "barbecue", "bbq", "sushi", "thai",
           "asian", "china", "noodle", "noodles", "donut", "donuts", "bagel", "bagels", "steak", "seafood",
           "smokehouse", "creamery", "dairy", "farm", "farms", "beer", "spirits", "distillery", "tea", "juice"}
PREFIXES = ("eatat", "dineat", "eat", "dine", "my", "official", "the", "visit", "shop", "drink", "get", "go",
            "love", "we", "i")
SUFFIXES = ("official", "usa", "us", "inc", "hq", "co", "restaurants", "restaurant")
PLATFORMS = re.compile(r"facebook|instagram|google|yelp|toasttab|toast|square|linktr|business\.site|wixsite|wix|"
                       r"godaddysites|squarespace|wordpress|blogspot|order\.online|olo|clover|weebly|"
                       r"localsearch|hub|edan|poi|gastro-america|netwaiter|hungerrush|menufy|glossgenius|"
                       r"regencycenters|yext|chownow|bentobox|popmenu|spoton|grubhub|doordash|ubereats")
# Food halls and shopping centres: their site, email and Instagram are the host's, never a tenant's.
HOSTS = {"northmarket", "buddfoodhall", "eastontowncenter", "bridgeparkdublin", "polarisfashionplace",
         "shopstoneridge", "grandviewyard"}
STORE_PAGE = re.compile(r"^/(?:[a-z]{2}(?:-[a-z]{2})?/)?(?:stores?|store-locator|store-details)(?:/|$)")
FREEMAIL = {"gmail.com", "yahoo.com", "hotmail.com", "aol.com", "outlook.com", "live.com", "icloud.com",
            "me.com", "msn.com", "ymail.com", "comcast.net", "att.net", "sbcglobal.net", "roadrunner.com",
            "verizon.net", "frontier.com", "mail.com", "protonmail.com", "rocketmail.com", "bellsouth.net"}


def tokens(name):
    s = unicodedata.normalize("NFKD", (name or "").replace("\u2019", "'")).encode("ascii", "ignore").decode()
    s = s.lower().replace("'", "").replace("&", " and ")
    return re.findall(r"[a-z0-9]+", s)


def compact(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def handle(ig):
    return (ig or "").lower().rstrip("/").split("/")[-1]


def host(url):
    if not url:
        return ""
    return urllib.parse.urlparse(url if "://" in url else "http://" + url).netloc.lower().removeprefix("www.")


def host_labels(url):
    """The registrable label and, on a subdomain, the subdomain's own label (countrymeats.example.com)."""
    parts = host(url).split(".")
    return {p for p in (parts[-2] if len(parts) >= 2 else parts[0], parts[0]) if p}


def domain_stem(url):
    if not url:
        return ""
    d = urllib.parse.urlparse(url if "://" in url else "http://" + url).netloc.lower().removeprefix("www.")
    parts = d.split(".")
    return parts[-2] if len(parts) >= 2 else d


def stems(x):
    x = compact(x)
    out = {x}
    for s in SUFFIXES:
        if x.endswith(s) and len(x) - len(s) >= 3:
            out.add(x[:-len(s)])
    for p in PREFIXES:
        for y in list(out):
            if y.startswith(p) and len(y) - len(p) >= 3:
                out.add(y[len(p):])
    return {y for y in out if len(y) >= 3}


def _concats(toks):
    out = set()
    for i in range(len(toks)):
        c = ""
        for t in toks[i:]:
            c += t
            out.add(c)
    return out


def initials(name):
    t = [x for x in tokens(name) if x not in ("the", "and")]
    return "".join(x[0] for x in t) if len(t) >= 2 else ""


def matches(x, name):
    """True when the handle / domain / user part x plausibly names the business called `name`."""
    toks = tokens(name)
    if not toks or not compact(x):
        return False
    cs = _concats(toks)
    for s in stems(x):
        if any(c.startswith(s) or (len(c) >= 4 and s.startswith(c)) for c in cs):
            return True
        if any(len(t) >= 4 and t not in GENERIC and t in s for t in toks):
            return True
        if difflib.SequenceMatcher(None, compact("".join(toks)), s).ratio() >= 0.8:
            return True
        ini = initials(name)
        if len(ini) >= 3 and s.startswith(ini):
            return True  # bwwings = Buffalo Wild Wings
        first = next((t for t in toks if t != "the"), "")
        if len(first) >= 5 and len(s) >= 5 and first[:5] == s[:5]:
            return True
    return False


FILLER = re.compile(r"(?:oh|ohio|llc|inc|co|usa|info|orders?|catering|restaurant|" + "|".join(sorted(GENERIC, key=len, reverse=True)) + r")*")


def strict_matches(local, name, city=""):
    """The user part spells the venue's whole name, plus at most filler (digits, town, ohio, llc, a generic
    food word): used for emails, so supersportbarbershop does not match Super Sport."""
    loc = re.sub(r"\d+", "", compact(local))
    full = compact("".join(t for t in tokens(name) if t not in ("llc", "inc")))
    core = compact("".join(t for t in tokens(name) if t not in ("the", "llc", "inc")))
    if len(core) < 8:
        return False
    for n in (full, core):
        if loc.startswith(n):
            rest = loc[len(n):].replace(compact(city), "", 1) if city else loc[len(n):]
            if FILLER.fullmatch(rest):
                return True
    return False


def _alias(name, owners):
    """`name` is an abbreviation of a matching owner's name (DQ Grill & Chill for Dairy Queen)."""
    t = set(tokens(name))
    return any(initials(o["name"]) and initials(o["name"]) in t for o in owners)


def _phone10(p):
    d = re.sub(r"\D", "", p or "")
    d = d[1:] if len(d) == 11 and d.startswith("1") else d
    return d if len(d) == 10 else ""


def _same_business(r, owners):
    """Shares an email or phone number with an owner: a rebrand, sister venue or second listing of
    the same business (Grizzlybird Brewing = Galena Brewing, one email), so its contacts stay."""
    for o in owners:
        if o is r:
            continue
        if r.get("email") and r["email"].lower() == (o.get("email") or "").lower():
            return True
        if _phone10(r.get("phone")) and _phone10(r.get("phone")) == _phone10(o.get("phone")):
            return True
    return False


def _note(r, msg):
    if msg not in (r.get("source") or ""):
        r["source"] = (r.get("source") or "") + f" ({msg})"


PAGE_TITLE = [re.compile(p, re.I) for p in (
    r"^what to expect at our (.+?) restaurant in .+$",
    r"^quick (?:&|and) easy take ?out at (.+?) in .+$",
    r"^(.{3,}?)\s+\|\s+.+$",  # "Kiyomi | Sushi - Steakhouse", "Grand Buffet | Chinese"
)]


def clean_name(name):
    """Venue name from a web page title: "What to Expect at Our Applebee's Restaurant in Hilliard" ->
    "Applebee's"; text after " | " (a category or town) dropped; stray whitespace collapsed."""
    n = re.sub(r"\s+", " ", name or "").strip()
    for rx in PAGE_TITLE:
        m = rx.match(n)
        if m:
            n = m.group(1).strip()
    return n


def check(rows, today="2026-12-30"):
    """Fixes rows in place. Returns a list of (kind, venue, value, action) for the report."""
    log = []
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    from londonfood import social
    for r in rows:
        n = clean_name(r["name"])
        if n and n != r["name"]:
            log.append(("name", r["name"], n, "page title trimmed"))
            r["name"] = n
        if r.get("instagram"):
            c = social.canonical_instagram(r["instagram"])
            if c != r["instagram"]:
                log.append(("instagram", r["name"], r["instagram"], ("canonical " + c) if c else "cleared: not a venue account"))
                if not c:
                    _note(r, f"Instagram {handle(r['instagram'])} removed {today}: a platform or brand account, not this venue's")
                r["instagram"] = c
    by_ig = collections.defaultdict(list)
    by_dom = collections.defaultdict(list)
    for r in rows:
        if r.get("instagram"):
            by_ig[handle(r["instagram"])].append(r)
        d = domain_stem(r.get("website"))
        if d and not PLATFORMS.fullmatch(d):
            by_dom[host(r["website"])].append(r)

    for r in rows:  # a tenant carrying its food hall's site: the hall's contacts come off with it
        d = domain_stem(r.get("website"))
        if d in HOSTS and not matches(d, r["name"]):
            site = r["website"]
            log.append(("website", r["name"], site, "cleared: food hall / centre site"))
            r["website"] = ""
            if r.get("email") and domain_stem("http://" + r["email"].split("@")[-1]) == d:
                r["email"], r["other_emails"] = "", ""
            if r.get("contact_form_url") and domain_stem(r["contact_form_url"]) == d:
                r["contact_form_url"], r["form_status"] = "", ""
            if r.get("instagram") and matches(handle(r["instagram"]), d):
                r["instagram"] = ""
            _note(r, f"website {site} removed {today}: the host food hall's site, not this venue's")
            by_dom[host(site)] = [x for x in by_dom.get(host(site), []) if x is not r]

    for r in rows:  # a chain's store-locator page (wholefoodsmarket.com/stores/columbus on "The Trattoria", the
        # in-store restaurant): the chain's page, email and Instagram are not this venue's own
        site = r.get("website") or ""
        d = domain_stem(site)
        path = urllib.parse.urlparse(site if "://" in site else "http://" + site).path.lower()
        if not d or PLATFORMS.fullmatch(d) or not STORE_PAGE.search(path) or matches(d, r["name"]) \
                or d == "".join(t[0] for t in tokens(r["name"]) if t not in ("the", "and")):  # bk.com = Burger King
            continue
        log.append(("website", r["name"], site, "cleared: a chain's store page"))
        r["website"] = ""
        if r.get("email") and domain_stem("http://" + r["email"].split("@")[-1]) == d:
            log.append(("email", r["name"], r["email"], "cleared with the store page"))
            r["email"], r["other_emails"] = "", ""
        if r.get("contact_form_url") and domain_stem(r["contact_form_url"]) == d:
            r["contact_form_url"], r["form_status"] = "", ""
        if r.get("instagram") and matches(handle(r["instagram"]), d) and not matches(handle(r["instagram"]), r["name"]):
            log.append(("instagram", r["name"], r["instagram"], "cleared: the chain's account"))
            _note(r, f"Instagram @{handle(r['instagram'])} removed {today}: the {d} chain's account")
            r["instagram"] = ""
        _note(r, f"website {site} removed {today}: a {d} store page, not this venue's own site")
        by_dom[host(site)] = [x for x in by_dom.get(host(site), []) if x is not r]

    for hst, rs in by_dom.items():
        labels = host_labels("http://" + hst)
        d = domain_stem("http://" + hst)
        owners = [o for o in rs if any(matches(x, o["name"]) for x in labels)]
        if not owners:
            continue
        for r in rs:
            if r in owners or _alias(r["name"], owners) or _same_business(r, owners):
                continue
            site = r["website"]
            log.append(("website", r["name"], site, "cleared: site of " + owners[0]["name"]))
            r["website"] = ""
            if r.get("email") and domain_stem("http://" + r["email"].split("@")[-1]) == d:
                log.append(("email", r["name"], r["email"], "cleared with the site"))
                r["email"], r["other_emails"] = "", ""
            if r.get("contact_form_url") and domain_stem(r["contact_form_url"]) == d:
                r["contact_form_url"], r["form_status"] = "", ""
            if r.get("instagram") and matches(handle(r["instagram"]), owners[0]["name"]) \
                    and not matches(handle(r["instagram"]), r["name"]):
                log.append(("instagram", r["name"], r["instagram"], "cleared with the site"))
                r["instagram"] = ""
            _note(r, f"website {site} removed {today}: it is {owners[0]['name']}'s site, not this venue's")

    for h, rs in by_ig.items():
        owners = [o for o in rs if matches(h, o["name"])]
        if not owners:
            continue
        for r in rs:
            if r in owners or not r.get("instagram") or _alias(r["name"], owners) or _same_business(r, owners):
                continue
            d = domain_stem(r.get("website"))
            if d and matches(d, r["name"]) and (matches(h, d) or any(s in d or d in s for s in stems(h))):
                continue  # the venue's own site links this account
            log.append(("instagram", r["name"], r["instagram"], "cleared: account of " + owners[0]["name"]))
            _note(r, f"Instagram @{h} removed {today}: it is {owners[0]['name']}'s account")
            r["instagram"] = ""

    by_name = collections.defaultdict(list)
    for r in rows:
        by_name[(compact(r["name"]))[:6]].append(r)
    for r in rows:
        e = (r.get("email") or "").strip().lower()
        if not e or "@" not in e:
            continue
        local, dom = e.split("@", 1)
        if local.startswith("www.") and not matches(local[4:], r["name"]):
            log.append(("email", r["name"], e, "cleared: a website of another name in the email field"))
            _note(r, f"email {e} removed {today}: a web address of another business typed into the email field")
            r["email"] = ""
            continue
        if dom not in FREEMAIL or matches(re.sub(r"\d+", "", local), r["name"]):
            continue
        loc = re.sub(r"\d+", "", compact(local))
        cands = [o for k in {loc[:6], loc.removeprefix("the")[:6]} for o in by_name.get(k, [])]
        owners = [o for o in cands if o is not r and strict_matches(local, o["name"], o.get("city", ""))]
        if not owners or _same_business(r, owners):
            continue
        o = owners[0]
        same_town = any(x["city"].lower() == r["city"].lower() and not x.get("email") for x in owners)
        if same_town:
            o = next(x for x in owners if x["city"].lower() == r["city"].lower() and not x.get("email"))
            o["email"] = e
            _note(o, f"email {e} moved here {today} from the {r['name']} row: the address names this venue")
            log.append(("email", r["name"], e, "moved to " + o["name"]))
        else:
            log.append(("email", r["name"], e, f"cleared: names {o['name']} ({o['city']})"))
        _note(r, f"email {e} removed {today}: it names {o['name']}, a different business")
        r["email"], r["other_emails"] = "", ""
    return log
