"""Columbus ring: refill pass over the directory and list pages already in the cache (no download).

    python3 tools/columbus_listrefill.py --dry-run   # what would be filled
    python3 tools/columbus_listrefill.py --merge     # back up the master, fill, rewrite the lane files

The list routes (visitor bureaus, district and chamber pages, YellowPages town pages, health-licence lists) were
merged against the master as it stood when each ran; a venue that came into the master later (from the map
sources) was never compared with them. This pass reads the cached list entries again
(~/.foodcontacts-cache/columbus/lists/*.json, listings/yp_*.json, sources/official*.json) and fills blank
fields on master rows that have no email yet:

* the match needs a related name (equal, or the substring guard) and the same phone line (a line on one master
  row only) or the same street address; two different house numbers are two branches and never match; when the
  two phones are both given and differ, the street must agree;
* a website only on a row with none: the venue's own site (columbus_sweep.site_belongs), no directory,
  placeholder or platform page, and a chain's root site only as a branch page (columbus_georefill.website_ok);
  when the matching entries give two different sites, none is taken;
* a YellowPages "website" that is a Facebook page fills the Facebook field (the directory publishes it as the
  venue's page), never over one the row has;
* an email only when columbus_sweep.listing_email_ok and columbus_georefill.email_ok pass (own domain, or
  free-mail naming the venue; no mailbox already on another master row; on a chain's domain only when it names
  the branch's town or street; MX checked);
* Instagram / Facebook pages published on 3+ entries (a brand's page) or already on another business's row are
  not taken;
* when a website is filled and the venue-website crawl cache (sites.jsonl) already holds that site, its
  published emails (MX-checked, same guards) and Instagram are used; sites not in the cache go to the
  websites-only lane, where tools/columbus_websites_only.py crawls them.

Nothing is added and nothing already on a row is overwritten.
"""

import argparse
import csv
import datetime
import glob
import json
import os
import re
import shutil
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import columbus_geo as g  # noqa: E402
import columbus_georefill as gr  # noqa: E402

SOCIAL_SITE = re.compile(r"facebook\.com|fb\.com|instagram\.com|yellowpages\.com|localsearch\.com|hub\.biz|"
                         r"dinehere\.us|placeweb\.site|business\.site|menu-world\.com|edan\.io|toast\.site|"
                         r"gastro-america|gastrobars|mybistro\.online|cafecityguide|kwickmenu|restaurant888|"
                         r"restaurant-facilities|menupix|allmenus|restaurantji|twupro", re.I)
# Checked by hand (2027-01-02): another business's site under the same words. villagetavern.com is the
# Village Tavern chain in other states, not the Kirkersville tavern; jeromevillage.com is the Jerome Village
# housing development; ohiopizzamenu.com is a generated menu page with another phone number.
# tiltedkilt.com is the national chain's head-office site (its contact form and Instagram are the brand's).
REFUSED_SITES = ("villagetavern.com", "jeromevillage.com", "ohiopizzamenu.com", "tiltedkilt.com")
# Brand-wide accounts, checked by hand: the chain's page, not this branch's.
REFUSED_PAGES = ("instagram.com/bareburger",)
FB_NOT_PAGE = {"pg", "pages", "people", "profile.php", "groups", "events", "watch", "sharer", "sharer.php", "home.php"}


def load_entries(cache):
    """Cached list entries, one shape: name, city, address, phone, website, email, instagram, facebook, src."""
    out = []

    def add(src, e, **over):
        e = dict(e, **over)
        if not (e.get("name") or "").strip():
            return
        out.append({"name": re.sub(r"\s+", " ", e["name"]).strip(), "city": (e.get("city") or "").strip(),
                    "address": (e.get("address") or "").strip(), "phone": e.get("phone") or "",
                    "website": (e.get("website") or "").strip(), "email": (e.get("email") or "").strip().lower(),
                    "instagram": e.get("instagram") or "", "facebook": e.get("facebook") or "", "src": src})

    for f in sorted(glob.glob(os.path.join(cache, "lists", "*.json"))):
        for e in json.load(open(f)):
            add(os.path.basename(f), e)
    for f in sorted(glob.glob(os.path.join(cache, "listings", "yp_*.json"))):
        for e in json.load(open(f)):
            add(os.path.basename(f), e, address=e.get("street", ""), city=(e.get("locality") or "").split(",")[0])
    for f in sorted(glob.glob(os.path.join(cache, "sources", "official*.json"))):
        try:
            d = json.load(open(f))
        except ValueError:
            continue
        for e in d if isinstance(d, list) else []:
            if isinstance(e, dict):
                add(os.path.basename(f), e)
    return out


def _toks(name):
    import columbus_sweep as cs
    return {t for t in re.findall(r"[a-z0-9]{3,}", g.fold(name).lower()) if t not in cs.NAME_STOP} \
        or {g.fold(name)}


def same_venue(e, r, phone_rows):
    """A list entry and a master row are one venue (see the module notes)."""
    import columbus_lists as cl
    rel = g.name_relation(e["name"], r["name"])
    if not rel or g.house_conflict(e, r) or cl.prefix_only_conflict(e, r):
        return False
    if rel == "substring" and not g.name_match_ok(e["name"], r["name"], cl.same_line(e, r)):
        return False
    pe, pr = cl.phone10(e["phone"]), cl.phone10(r["phone"])
    se, sr = cl.street_key(e["address"]), cl.street_key(r.get("address"))
    if se and se == sr:
        return True
    if pe and pe == pr and phone_rows.get(pe, 0) == 1:
        return not (se and sr and se != sr)
    return False


def entry_site(e, r, towns, by_dom=None):
    """('website', url) | ('facebook', page) | ('', '') for an entry's website field, for this row. A root site
    already on another branch's row (another street: bareburger.com on High St, rooseveltcoffee.org at Gravity)
    is the chain's shared site and is never copied to this branch; a branch page (a path) is."""
    import columbus_sweep as cs
    from londonfood import social
    w = e["website"]
    if not w:
        return "", ""
    if re.search(r"facebook\.com/", w, re.I):
        fb = social.canonical_facebook(w)
        return ("facebook", fb) if fb else ("", "")
    if SOCIAL_SITE.search(w):
        return "", ""
    w = g._clean_site(w)
    if w and any(x in w.lower() for x in REFUSED_SITES):
        return "", ""
    if not w or not cs.site_belongs(r["name"], w) or not gr.website_ok(r, w, towns):
        return "", ""
    if by_dom is not None and not urllib.parse.urlparse(w).path.strip("/"):
        import columbus_lists as cl
        sr = cl.street_key(r.get("address"))
        if any(x is not r and not (sr and sr == cl.street_key(x.get("address"))) for x in by_dom.get(cl.dom(w), [])):
            return "", ""
    return "website", w


def social_ok(v, r, chain):
    """A page handle for this venue: not a Facebook path stub (facebook.com/pg), a named handle must name the
    venue (facebook.com/alleydogs is not Lotus Grill), and on a chain (the same name in 2+ towns) the handle
    must name the branch's town or street (cfalancasteroh), never the brand's page (instagram.com/subway)."""
    import columbus_sweep as cs
    if any(x in v.lower() for x in REFUSED_PAGES):
        return False
    slug = v.rstrip("/").split("/")[-1]
    if not slug or slug.lower() in FB_NOT_PAGE:
        return False
    named = re.sub(r"-?\d{6,}$", "", slug)
    if named and not cs.label_matches(r["name"], named):
        return False
    if chain:
        return bool(named) and any(t in named.lower().replace("-", "") for t in gr._tokens(r))
    return True


def towns_other(r, url, towns):
    """True when the site's domain is published for another town too (a chain's or a group's site)."""
    import columbus_deliver as cd
    return bool(towns.get(cd._dom(url), set()) - {r["city"]})


def _page_key(u):
    return (u or "").lower().rstrip("/").replace("http://", "https://").replace("://www.", "://")


def refill(rows, entries, mx, sites=None):
    """Fills rows in place; returns (stats, samples). sites: columbus_sweep.SiteCache (or a dict-like with
    .get(url)) of venue-website crawls already made."""
    import columbus_deliver as cd
    import columbus_lists as cl
    import columbus_sweep as cs
    from londonfood import emails, names, social
    m = g.Master(rows)
    towns = gr.domain_towns(rows, [])
    phone_rows = {}
    for r in rows:
        p = cl.phone10(r["phone"])
        if p:
            phone_rows[p] = phone_rows.get(p, 0) + 1
    pages = {}  # social page -> master rows that carry it
    for r in rows:
        for k in ("instagram", "facebook"):
            if r.get(k):
                pages.setdefault(_page_key(r[k]), []).append(r)
    shared = {}
    for e in entries:
        for k in ("instagram", "facebook"):
            if e[k]:
                shared[_page_key(e[k])] = shared.get(_page_key(e[k]), 0) + 1
    towns_of = {}
    for r in rows:
        towns_of.setdefault(g.fold(r["name"]), set()).add(r["city"])
    idx = {}
    for i, e in enumerate(entries):
        for t in _toks(e["name"]):
            idx.setdefault(t, set()).add(i)
    st = {k: 0 for k in ("email", "website", "instagram", "facebook", "cache_email", "cache_instagram")}
    st.update(matched=0, site_conflict=0, lane_moves=0)
    samples = []
    for r in rows:
        if not gr.wanted(r):
            continue
        ii = set()
        for t in _toks(r["name"]):
            ii |= idx.get(t, set())
        es = [entries[i] for i in sorted(ii) if same_venue(entries[i], r, phone_rows)]
        if not es:
            continue
        st["matched"] += 1
        before = cd.lane(r)
        prev = {k: r.get(k, "") for k in ("email", "website", "instagram", "facebook")}
        add, srcs = [], sorted({e["src"] for e in es})
        got = {"website": {}, "facebook": {}}
        for e in es:
            kind, v = entry_site(e, r, towns, m.by_dom)
            if kind:
                got[kind].setdefault(names.site_key(v) if kind == "website" else _page_key(v), v)
        if not r["website"] and got["website"]:
            if len(got["website"]) == 1:
                r["website"], r["form_status"], r["contact_form_url"] = next(iter(got["website"].values())), "", ""
                add.append("website")
            else:
                st["site_conflict"] += 1
        for e in es:  # email published by the list
            if r["email"] or not e["email"]:
                continue
            em = e["email"]
            if em.split("@")[-1] in emails.FREEMAIL and not cs.email_belongs(r["name"], em):
                continue
            if cs.listing_email_ok(em, r["name"], r["website"], mx) and gr.email_ok(r, em, towns, m.by_email):
                r["email"] = em
                add.append("email")
        chain = len(towns_of.get(g.fold(r["name"]), set())) > 1 or bool(r["website"] and (
            towns_other(r, r["website"], towns) or urllib.parse.urlparse(r["website"]).path.strip("/")
            or any(x is not r for x in m.by_dom.get(cl.dom(r["website"]), []))))
        for k in ("instagram", "facebook"):
            if r.get(k):
                continue
            cands = [e[k] for e in es if e[k]] + (list(got["facebook"].values()) if k == "facebook" else [])
            for v in cands:
                v = social.canonical_instagram(v) if k == "instagram" else social.canonical_facebook(v)
                if not v or v.rstrip("/").split("/")[-1].lower() in cs.PLATFORM_IG \
                        or re.search(r"instagram\.com/(p|reel)/", v) or shared.get(_page_key(v), 0) >= 3 \
                        or not social_ok(v, r, chain):
                    continue
                if any(x is not r and not g.name_relation(x["name"], r["name"]) for x in pages.get(_page_key(v), [])):
                    continue  # another business's page
                r[k] = v
                add.append(k)
                break
        if "website" in add and sites is not None:  # the site was crawled before for another row
            rec = sites.get(r["website"])
            if rec and rec.get("status") == "ok":
                if not r["email"]:
                    found = emails.valid_emails(rec.get("emails") or [], [r["website"]])
                    for em in sorted(dict.fromkeys(found), key=cs.outreach_rank):
                        if em and not emails.NO_OUTREACH.search(em) and mx.check(em) == "valid" \
                                and gr.email_ok(r, em, towns, m.by_email):
                            r["email"] = em
                            add.append("cache_email")
                            break
                if not r["instagram"]:
                    for v in rec.get("instagram") or []:
                        if social_ok(v, r, chain) and not any(
                                x is not r and not g.name_relation(x["name"], r["name"])
                                for x in pages.get(_page_key(v), [])):
                            r["instagram"] = v
                            add.append("cache_instagram")
                            break
        if not add:
            continue
        for k in add:
            st[k] += 1
        r["source"] += " + " + "/".join(x.replace("cache_", "") for x in add) + " from cached lists (" + \
            ", ".join(s.removesuffix(".json") for s in srcs[:3]) + (", ..." if len(srcs) > 3 else "") + ")"
        m.index(r)
        for k in ("instagram", "facebook"):
            if r.get(k):
                pages.setdefault(_page_key(r[k]), []).append(r)
        after = cd.lane(r)
        st["lane_moves"] += before != after
        samples.append({"row": r["name"], "city": r["city"], "address": r.get("address", ""), "phone": r["phone"],
                        "entry": es[0]["name"] + " | " + es[0]["city"] + " | " + es[0]["address"] + " | " +
                        es[0]["phone"], "srcs": srcs, "filled": {k.replace("cache_", ""): r[k.replace("cache_", "")]
                                                                 for k in add},
                        "was": prev, "lane": f"{before}->{after}"})
    return st, samples


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--merge", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    import columbus_deliver as cd
    import columbus_sweep as cs
    from londonfood import validate
    lock = cd.master_lock()  # noqa: F841
    rows = list(csv.DictReader(open(g.MASTER, newline="")))
    fields = list(rows[0].keys())
    mx = validate.MXChecker(os.path.join(cs.CACHE, "mx.jsonl"))
    entries = load_entries(cs.CACHE)
    sites = cs.SiteCache(os.path.join(cs.CACHE, "sites.jsonl"))
    st, samples = refill(rows, entries, mx, sites)
    rep = {"entries": len(entries), "stats": st, "samples": samples}
    if a.merge and samples:
        os.makedirs(g._cache("backups"), exist_ok=True)
        bak = g._cache(f"backups/master_pre_listrefill_{datetime.datetime.now(datetime.timezone.utc):%Y%m%dT%H%MZ}.csv")
        shutil.copy(g.MASTER, bak)
        with open(g.MASTER, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)
        rep.update(backup=bak, lanes=cd.write(rows), overlap=cd.overlap())
    print(json.dumps(rep, indent=1, default=str))


if __name__ == "__main__":
    main()
