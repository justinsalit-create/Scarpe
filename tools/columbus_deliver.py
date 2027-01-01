"""Columbus deliverables as exclusive lanes (Justin's rule, 2026-12-28): one venue in one file only, so no
business is contacted twice. Priority: email, then working contact form, then Instagram. A venue (or another
venue of the same business: same website, Instagram or Facebook) that is in a higher lane is in no lower one.
Then websites-only (a website but none of the three), Facebook-only (no website), and needs_social (nothing known).
The master keeps every field for every venue.
"""

import csv
import os
import re
import urllib.parse

OUT = "/home/user/hmm-partner-finder/muse-claude-handoffs/results/columbus"
FIELDS = ["name", "email", "instagram", "facebook", "website", "contact_form_url", "phone", "address", "city",
          "category", "source", "verified_date"]
FILES = {"email": "columbus_claude_emails.csv", "form": "columbus_claude_contact_forms.csv",
         "instagram": "columbus_claude_instagram.csv", "websites": "columbus_claude_websites_only.csv",
         "facebook": "columbus_claude_facebook_only.csv", "none": "columbus_claude_needs_social.csv"}
ORDER = ["email", "form", "instagram", "websites", "facebook", "none"]


def _dom(u):
    if not u:
        return ""
    d = urllib.parse.urlparse(u if "://" in u else "http://" + u).netloc.lower().removeprefix("www.")
    return d


def _keys(r):
    ks = set()
    d = _dom(r.get("website", ""))
    if d and not re.search(r"facebook|instagram|google|yelp|toasttab|square|linktr|business\.site|wixsite|"
                           r"godaddysites|squarespace|wordpress|blogspot|order\.online", d):
        ks.add("d:" + d)
    for k in ("instagram", "facebook"):
        if r.get(k):
            ks.add(k[0] + ":" + r[k].lower().rstrip("/"))
    if r.get("email"):
        ks.add("e:" + r["email"].lower())
    # "Vicarios Pizza And Pasta Llc" / "Vicario's Pizza & Pasta": a legal suffix does not make another business
    nm = re.sub(r"[^a-z0-9]", "", re.sub(r"\band\b|&|\b(llc|inc|ltd|corp)\b\.?", "", (r.get("name") or "").lower()))
    if nm:  # same name in the same town: one business (chain branches included)
        ks.add("n:" + nm + "|" + (r.get("city") or "").lower())
        # same name at the same street address under two town labels (Dublin / Columbus, Zanesville / Rest of
        # Muskingum County): one business. House number + first street word, as columbus_lists.street_key.
        m = re.match(r"\s*(\d+)\s+(?:(?:[NSEW]|North|South|East|West)\.?\s+)?([A-Za-z0-9]+)", r.get("address") or "")
        if m:
            ks.add("a:" + nm + "|" + m.group(1) + m.group(2).lower())
    return ks


def lane(r):
    if r.get("email"):
        return "email"
    if r.get("form_status") == "working" and r.get("contact_form_url"):
        return "form"
    if r.get("instagram"):
        return "instagram"
    if r.get("website"):
        return "websites"
    if r.get("facebook"):
        return "facebook"
    return "none"


def split(rows):
    """Returns {lane: rows}, each venue in at most one lane, highest-priority lane first."""
    order = ORDER
    out = {k: [] for k in order}
    claimed = set()
    for ln in order:
        for r in rows:
            if lane(r) != ln:
                continue
            ks = _keys(r)
            if ks & claimed:
                continue  # this business is already in this or a higher lane
            claimed |= ks
            out[ln].append(r)
    return out


def write(rows):
    """Writes the lane files. The brand check (columbus_brandcheck) runs first on the full master: a contact
    that names another business comes off the venue; when it changes anything the master is rewritten too."""
    import columbus_brandcheck
    mp = os.path.join(OUT, "columbus_claude_master.csv")
    if rows and os.path.exists(mp):
        with open(mp, newline="") as f:
            n_master = sum(1 for _ in csv.DictReader(f))
        if columbus_brandcheck.check(rows) and len(rows) == n_master:
            with open(mp, "w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
                w.writeheader()
                w.writerows(rows)
    for f in ("columbus_claude_no_email.csv", "columbus_claude_website_facebook_only.csv"):  # superseded: it overlapped the form and Instagram files
        p = os.path.join(OUT, f)
        if os.path.exists(p):
            os.remove(p)
    parts = split(rows)
    for ln, rs in parts.items():
        with open(os.path.join(OUT, FILES[ln]), "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS + (["lat", "lon"] if ln == "none" else []), extrasaction="ignore")
            w.writeheader()
            w.writerows(rs)
    return {ln: len(rs) for ln, rs in parts.items()}


def overlap():
    """Re-reads the written files: number of businesses (by the same keys) found in more than one file. Must be 0."""
    where = {}
    n = 0
    for ln in ORDER:
        with open(os.path.join(OUT, FILES[ln]), newline="") as f:
            for r in csv.DictReader(f):
                ks = _keys(r)
                if any(where.get(k, ln) != ln for k in ks):
                    n += 1
                for k in ks:
                    where.setdefault(k, ln)
    return n


def master_lock():
    """Exclusive lock held by every script while it reads, changes and rewrites the master (fcntl, blocks)."""
    import fcntl
    f = open("/tmp/columbus_master.lock", "w")
    fcntl.flock(f, fcntl.LOCK_EX)
    return f
