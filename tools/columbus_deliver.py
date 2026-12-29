"""Columbus deliverables as exclusive lanes (Justin's rule, 2026-12-28): one venue in one file only, so no
business is contacted twice. Priority: email, then working contact form, then Instagram. A venue (or another
venue of the same business: same website, Instagram or Facebook) that is in a higher lane is in no lower one.
Venues with none of the three go to the website/Facebook file, or to needs_social when nothing is known.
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
         "instagram": "columbus_claude_instagram.csv", "web": "columbus_claude_website_facebook_only.csv",
         "none": "columbus_claude_needs_social.csv"}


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
    nm = re.sub(r"[^a-z0-9]", "", re.sub(r"\band\b|&", "", (r.get("name") or "").lower()))
    if nm:  # same name in the same town: one business (chain branches included)
        ks.add("n:" + nm + "|" + (r.get("city") or "").lower())
    return ks


def lane(r):
    if r.get("email"):
        return "email"
    if r.get("form_status") == "working" and r.get("contact_form_url"):
        return "form"
    if r.get("instagram"):
        return "instagram"
    if r.get("website") or r.get("facebook"):
        return "web"
    return "none"


def split(rows):
    """Returns {lane: rows}, each venue in at most one lane, highest-priority lane first."""
    order = ["email", "form", "instagram", "web", "none"]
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
    for f in ("columbus_claude_no_email.csv",):  # superseded: it overlapped the form and Instagram files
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
