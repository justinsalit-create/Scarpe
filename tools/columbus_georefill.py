"""Columbus ring: refill pass over the geo data already in the cache (no download).

    python3 tools/columbus_georefill.py --dry-run   # what would be filled
    python3 tools/columbus_georefill.py --merge     # back up the master, fill, rewrite the lane files

columbus_geo --merge skips a cluster whose H3 cell was already searched with the same data, so a venue that came
into the master later (from a directory route) was never compared with the Overture / OpenStreetMap / All The
Places records of its cell. This pass compares every cached cluster again, with the same match rules and guards
(columbus_geo.Master.match: email, website, phone, then name with the substring guard; ambiguous matches left
alone; two branches with different house numbers never matched), and fills blank fields (website, email, phone,
Instagram, Facebook) only on master rows that have no email yet: the form, Instagram, websites-only,
Facebook-only and needs_social lanes. Nothing is added and nothing already on a row is overwritten. Emails only
when columbus_sweep.listing_email_ok passes (venue's own domain, or a free-mail address naming the venue; MX
checked). The ledger is not changed: no new cells are searched here.
"""

import argparse
import csv
import datetime
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import columbus_geo as g  # noqa: E402

TARGET = ("form", "instagram", "websites", "facebook", "none")


def wanted(r):
    """A master row this pass may fill: no email yet."""
    import columbus_deliver as cd
    return cd.lane(r) in TARGET


def clusters_in_ring(recs):
    import columbus_sweep as cs
    where = g.buckets([(str(i), r["lat"], r["lon"]) for i, r in enumerate(recs)])
    kept = []
    for i, r in enumerate(recs):
        b = where.get(str(i))
        if not b or r.get("food") is False or cs.NOT_FOOD_NAME.search(r["name"]) or cs.CLOSED_NAME.search(r["name"]) \
                or g.NOT_VENUE_NAME.search(r["name"]):
            continue
        r["city"] = b
        kept.append(r)
    cls = g.cluster(kept)
    shared = {}
    for c in cls:
        for k in ("facebook", "instagram"):
            if c.get(k):
                shared[c[k].lower().rstrip("/")] = shared.get(c[k].lower().rstrip("/"), 0) + 1
    for c in cls:  # a page on 3+ places is a brand's or a group's page, not this venue's own
        for k in ("facebook", "instagram"):
            if c.get(k) and shared[c[k].lower().rstrip("/")] >= 3:
                c[k] = ""
    return cls


def domain_towns(rows, cls):
    """Website / email domain -> towns it is published for (master rows and map clusters)."""
    import columbus_deliver as cd
    out = {}
    for r in list(rows) + list(cls):
        d = cd._dom(r.get("website", ""))
        if d:
            out.setdefault(d, set()).add(r.get("city", ""))
        for em in [r.get("email", "")] + list(r.get("emails") or []):
            if "@" in (em or ""):
                out.setdefault(em.split("@")[-1].lower().removeprefix("www."), set()).add(r.get("city", ""))
    return out


def _tokens(r):
    import re
    return {t for t in re.findall(r"[a-z]{4,}", (r.get("city", "") + " " + (r.get("address") or "")).lower())
            if t not in ("rest", "county", "street", "road", "avenue", "drive", "suite", "north", "south", "east",
                         "west", "heights", "ohio")}


def website_ok(r, url, towns):
    """A map website is taken only when it is not a chain's or another town's root site: its domain is published
    for no other town (The Clubhouse, Mansfield, carried theclubhousecolumbus.com), or the URL is a branch page
    (a path past the domain: duckdonuts.com/pickerington)."""
    import columbus_deliver as cd
    import urllib.parse
    d = cd._dom(url)
    if not (towns.get(d, set()) - {r["city"]}):
        return True
    return urllib.parse.urlparse(url).path.strip("/") != ""


def email_ok(r, em, towns, by_email):
    """A map email is taken only when no other master row has it (a group or head-office mailbox, marketing@ on
    13 Creno's rows), and on a domain published for other towns only when its local part names this branch's
    town or street (circleville.oh@raxroastbeef.com, grandviewyard@winanscandies.com)."""
    from londonfood import emails
    em = em.lower()
    if any(x is not r for x in by_email.get(em, [])):
        return False
    d = em.split("@")[-1]
    if d in emails.FREEMAIL or not (towns.get(d, set()) - {r["city"]}):
        return True
    local = em.split("@")[0]
    return any(t in local for t in _tokens(r))


def refill(rows, cls, mx):
    """Fills rows in place. Returns (stats, samples). A cluster closed in Overture with no second source is
    never used; one master row takes fields from at most one cluster."""
    import columbus_deliver as cd
    m = g.Master(rows)
    towns = domain_towns(rows, cls)
    st = {k: 0 for k in ("email", "website", "phone", "instagram", "facebook")}
    st.update(matched_target=0, ambiguous=0, lane_moves=0)
    samples, done = [], set()
    for c in cls:
        if c["closed_overture"] and not c["open_other"]:
            continue
        kind, r = m.match(c)
        if kind == "ambiguous":
            st["ambiguous"] += 1
            continue
        if kind != "match" or not wanted(r) or id(r) in done:
            continue
        done.add(id(r))
        st["matched_target"] += 1
        before = cd.lane(r)
        prev = {k: r.get(k, "") for k in st if k in r}
        r2 = dict(r)
        add = g.fill(r2, c, mx, {k: 0 for k in prev})
        if "website" in add and not website_ok(r, r2["website"], towns):
            add.remove("website")
        if "email" in add and not email_ok(r, r2["email"], towns, m.by_email):
            add.remove("email")
        for k in add:
            r[k] = r2[k]
            st[k] += 1
        if "website" in add:
            r["form_status"], r["contact_form_url"] = "", ""
        if add:
            r["source"] += " + " + "/".join(add) + " from " + "/".join(g.LABEL[x] for x in c["srcs"]) + " (refill)"
            m.index(r)
            after = cd.lane(r)
            st["lane_moves"] += before != after
            samples.append({"cluster": c["name"], "srcs": "/".join(c["srcs"]), "row": r["name"], "city": r["city"],
                            "address": r.get("address", ""), "filled": {k: r[k] for k in add},
                            "was": {k: prev.get(k, "") for k in add}, "lane": f"{before}->{after}"})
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
    recs, tags = g.load_records()
    cls = clusters_in_ring(recs)
    st, samples = refill(rows, cls, mx)
    rep = {"tags": tags, "clusters": len(cls), "stats": st, "samples": samples}
    if a.merge and samples:
        os.makedirs(g._cache("backups"), exist_ok=True)
        bak = g._cache(f"backups/master_pre_georefill_{datetime.datetime.now(datetime.timezone.utc):%Y%m%dT%H%MZ}.csv")
        shutil.copy(g.MASTER, bak)
        with open(g.MASTER, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)
        rep.update(backup=bak, lanes=cd.write(rows), overlap=cd.overlap())
    print(json.dumps(rep, indent=1, default=str))


if __name__ == "__main__":
    main()
