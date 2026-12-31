"""Facebook / Instagram profile links for venues with no email and no website (client rule).

Only the venue's own Facebook page or Instagram account, as tagged on the map (or given as its
"website"), normalised to a canonical https profile URL. TikTok and other platforms are never used.
Whether the account is still active can't be checked from here (no access to Meta's sites).
"""

import re
import urllib.parse

IG_RESERVED = {"p", "reel", "reels", "explore", "stories", "tv", "accounts", "direct", "about", "developer"}
# Accounts that parked, for-sale or hijacked domains and site-builder platforms link to: never a venue's own.
# Found 2026-12-30 on Columbus venue domains that had lapsed (domain sale pages, gambling spam, ordering
# platforms that build pages for restaurants).
IG_NOT_VENUE = {"expireddomainscom", "domainmarketcom", "teepublic", "slot", "lazada_id", "foodeist_com",
                "squarespace", "wix", "godaddy", "hugedomains", "sedo", "afternic", "dan.com",
                # 2026-12-30: site-builder, unrelated-brand, gambling-spam and city accounts found on Columbus venues
                "shopify", "adidas", "menangjudi88", "express", "cityofwesterville"}
FB_RESERVED = {"sharer", "sharer.php", "share", "dialog", "login", "events", "groups", "photo", "photo.php",
               "watch", "marketplace", "hashtag", "search", "help", "policies", "l.php", "plugins", "category"}


def canonical_instagram(value):
    v = (value or "").strip()
    if not v:
        return ""
    if "instagram.com" not in v.lower() and "/" not in v:
        user = v.lstrip("@")
    else:
        path = urllib.parse.urlparse(v if "://" in v else "https://" + v).path
        user = (path.strip("/").split("/") or [""])[0]
    user = user.strip().lower()
    if not re.fullmatch(r"[a-z0-9._]{1,30}", user) or user in IG_RESERVED or user in IG_NOT_VENUE:
        return ""
    return f"https://www.instagram.com/{user}/"


def canonical_facebook(value):
    v = (value or "").strip()
    if not v:
        return ""
    if not re.search(r"facebook\.com|fb\.com|fb\.me", v, re.I) and "/" not in v:
        return f"https://www.facebook.com/{v.lstrip('@')}" if re.fullmatch(r"[A-Za-z0-9.\-]{2,80}", v.lstrip("@")) else ""
    u = urllib.parse.urlparse(v if "://" in v else "https://" + v)
    parts = [p for p in u.path.split("/") if p]
    if parts and parts[0].lower() == "profile.php":
        pid = urllib.parse.parse_qs(u.query).get("id", [""])[0]
        return f"https://www.facebook.com/profile.php?id={pid}" if pid.isdigit() else ""
    if parts and parts[0].lower() == "pages" and len(parts) >= 2:
        parts = parts[1:]
        if parts[0].lower() == "category":  # /pages/category/<type>/<Name-123456>/: only the trailing id names it
            m = re.search(r"(?:^|-)(\d{6,})$", parts[-1]) if len(parts) >= 3 else None
            return f"https://www.facebook.com/{m.group(1)}" if m else ""
        # /pages/Name/123456 -> the numeric id is the stable handle
        if len(parts) >= 2 and parts[1].isdigit():
            return f"https://www.facebook.com/{parts[1]}"
    if parts and parts[0].lower() == "people":  # /people/<Name>/<id>/: only the numeric id names the page
        pid = next((x for x in reversed(parts[1:]) if x.isdigit()), "")
        return f"https://www.facebook.com/{pid}" if pid else ""
    if parts and parts[0].lower() == "p" and len(parts) >= 2:
        parts = parts[1:]
    if not parts or parts[0].lower() in FB_RESERVED:
        return ""
    return f"https://www.facebook.com/{parts[0]}"


def collect(venue):
    """Fill venue['facebook'] / venue['instagram'] with canonical URLs from the map tags."""
    t = venue.get("tags", {})
    fb = [t.get(k) for k in ("contact:facebook", "facebook")] + [venue.get("facebook")]
    ig = [t.get(k) for k in ("contact:instagram", "instagram")] + [venue.get("instagram")]
    site = venue.get("social_website", "")
    if re.search(r"facebook\.com|fb\.com|fb\.me", site, re.I):
        fb.append(site)
    if "instagram.com" in site.lower():
        ig.append(site)
    venue["facebook"] = next((c for c in map(canonical_facebook, fb) if c), "")
    venue["instagram"] = next((c for c in map(canonical_instagram, ig) if c), "")
    venue["social_url"] = venue["instagram"] or venue["facebook"]
