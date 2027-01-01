"""Tiny stdlib HTTP helpers."""

import gzip
import json
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser

USER_AGENT = "LondonFoodContacts/1.0 (+contact-research; respects robots.txt)"
# 2026-12-30: robots.txt is checked here, for every get(), against the standing rule: a site whose robots.txt
# disallows *, ClaudeBot, anthropic-ai or our own agent for the path is skipped. Before this date get() did not
# check robots.txt (only emails.find_email did) and retried any 403/406/429 once with a browser User-Agent; that
# retry worked around blocks and was removed: a 403 or bot check is now recorded as a failure and left.
ROBOT_AGENTS = ("*", "ClaudeBot", "anthropic-ai", USER_AGENT)
_robots = {}
_robots_lock = threading.Lock()


# 2027-01-01: a robots.txt that publishes an AI-use restriction (Content-Signal ai-train=no or ai-input=no, or a
# Disallow-Training line) is treated as a block for the whole site, as the Columbus lane already did by hand.
_AI_SIGNAL = re.compile(r"^\s*(content-signal\s*:.*\bai-(train|input)\s*=\s*no\b|disallow-training\s*:)", re.I | re.M)


def ai_restricted(robots_text):
    """True when robots.txt text carries an AI-use restriction (Content-Signal ai-train/ai-input=no, Disallow-Training)."""
    return bool(_AI_SIGNAL.search(robots_text or ""))


class RobotsDisallowed(urllib.error.URLError):
    """robots.txt disallows the URL for one of ROBOT_AGENTS (or answers 401/403/429/5xx)."""


def _robots_for(base):
    with _robots_lock:
        if base in _robots:
            return _robots[base]
    rp = urllib.robotparser.RobotFileParser()
    try:
        _, text = _get(base + "/robots.txt", 10, None, None, 500_000)
        rp.parse(text.splitlines())
        if ai_restricted(text):
            rp.disallow_all = True
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 429) or e.code >= 500:
            rp.disallow_all = True  # blocked or unavailable: treat the whole site as off limits
        else:
            rp.parse([])  # 404 and other 4xx: no robots.txt, nothing disallowed
    # connection errors and timeouts propagate: the site is unreachable, so the page fetch would fail the same way
    with _robots_lock:
        _robots[base] = rp
    return rp


def allowed(url):
    """True when robots.txt lets every agent in ROBOT_AGENTS fetch the URL."""
    p = urllib.parse.urlparse(url)
    if p.scheme not in ("http", "https") or p.path == "/robots.txt":
        return True
    rp = _robots_for(f"{p.scheme}://{p.netloc}")
    return all(rp.can_fetch(a, url) for a in ROBOT_AGENTS)


def get(url, timeout=15, data=None, headers=None, max_bytes=3_000_000, robots=True):
    """Return (final_url, text) or raise urllib.error.URLError / OSError (RobotsDisallowed when robots.txt says no)."""
    if robots and not allowed(url):
        raise RobotsDisallowed(f"robots.txt disallows {url}")
    return _get(url, timeout, data, headers, max_bytes, robots)


class _RobotsRedirect(urllib.request.HTTPRedirectHandler):
    """2026-12-30: robots.txt is checked on every redirect hop too, not only the first URL."""

    def redirect_request(self, req, fp, code, msg, hdrs, newurl):
        if not allowed(newurl):
            raise RobotsDisallowed(f"robots.txt disallows redirect target {newurl}")
        return super().redirect_request(req, fp, code, msg, hdrs, newurl)


_robots_opener = urllib.request.build_opener(_RobotsRedirect)


def domain_exists(host):
    """Check DNS via DNS-over-HTTPS (the egress proxy hides resolver errors). None when unsure."""
    try:
        _, text = _get(f"https://dns.google/resolve?name={host}&type=A", 10, None,
                       {"Accept": "application/dns-json"}, 100_000)
        status = json.loads(text).get("Status")
    except Exception:
        return None
    return {0: True, 3: False}.get(status)


def _get(url, timeout, data, headers, max_bytes, robots=False):
    hdrs = {"User-Agent": USER_AGENT, "Accept-Encoding": "gzip", "Accept-Language": "en-GB,en;q=0.8"}
    hdrs.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=hdrs)
    opener = _robots_opener.open if robots else urllib.request.urlopen
    with opener(req, timeout=timeout) as resp:
        raw = resp.read(max_bytes)
        if resp.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
        charset = resp.headers.get_content_charset() or "utf-8"
        return resp.geturl(), raw.decode(charset, errors="replace")
