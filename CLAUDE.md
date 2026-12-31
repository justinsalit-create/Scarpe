# Instructions for Claude sessions in this repo

This repo collects food-venue contact emails and websites, city by city, for one client.
**Read `PLAYBOOK.md` before doing anything.** It has the client's standing rules (emails and websites
files, a Facebook/Instagram file only for venues with neither, nothing guessed, no duplicates,
no closed venues, validated emails, clickable iPhone PDFs, work continuously), the
sources and method, and the new-city checklist.

- Each city is separate: `cities/<slug>.json`, `output/<slug>/`, `cache/<slug>/`.
- New city: add `cities/<slug>.json`, test one district, then start the full run fully detached as `PLAYBOOK.md` step 4 describes.
- Tests: `python3 -m unittest`. Run them before every commit.
- Never put `python3 -m londonfood` in a `pkill -f` pattern: it matches and kills your own shell.
- Give the client times in US Eastern time (EST/EDT), never UTC.

## Standing orders from Justin (2026-12-29). Every run follows these. Only an explicit stop from Justin ends the work.

Every run, first: `cd /home/user/hmm-partner-finder && git pull`, then read `muse-claude-handoffs/tasks/` (newest
first), each lane's `STATUS.md` and the newest `*-claude-to-muse.md` notes. Muse writes `tasks/`; Claude writes
`results/` plus dated `YYYY-MM-DD-claude-to-muse.md` notes. Neither edits the other's files.

Restart the lanes if they are not running: `pgrep -fc tools/lanes/` is 0 → start
`tools/lanes/all_lanes.sh > /tmp/claude-0/all_lanes.out 2>&1` with the Bash tool's `run_in_background: true` and
the longest timeout. A tracked background job keeps the container alive; `setsid nohup` alone does not, and the
container (and every loop) is shut down soon after the turn ends. When that job stops at its time limit, start
it again straight away.
The scripts cost no credits; model turns and subagents do. Keep a steady pace: one subagent per lane per run,
no buying credits, no bursts.

Three lanes, worked in parallel (one subagent each), results and `STATUS.md` committed every run:

1. **Columbus OH** (`results/columbus/`, `tools/columbus_*.py`). The 1-hour ring only: do not extend it. City of
   Columbus is included. **Deliverables are exclusive lanes (Justin, 2026-12-28): one venue in one file only,
   so no business is contacted twice.** Priority: email (`columbus_claude_emails.csv`), then working contact
   form (`columbus_claude_contact_forms.csv`, venues with no email), then Instagram
   (`columbus_claude_instagram.csv`, venues with neither), then websites-only
   (`columbus_claude_websites_only.csv`: a website but no email, no working form, no Instagram). After that
   `columbus_claude_facebook_only.csv` (no website) and `columbus_claude_needs_social.csv` (nothing known).
   The same business (same website, Instagram, Facebook, email, or same name in the same town) is in one file
   only. `columbus_claude_master.csv` keeps every field for every venue. Always write the files through
   `tools/columbus_deliver.py`.
   **Every websites-only site is crawled again** (`tools/columbus_websites_only.py`, run every scheduled run;
   it only does sites not yet rechecked): homepage, sitemap pages and contact / catering / private events /
   about pages, for published emails, Instagram links and working contact forms. Sites that fail, block or
   are JS-built get a real-browser render (`tools/browser_pages.js`), never dropped; a bot challenge is
   recorded and left, never worked around. Found contacts move the venue up a lane and out of websites-only.
   **Geo sources (Justin, 2026-12-31; Muse brief `tasks/2026-12-31-geo-sources-columbus.md`)** in
   `tools/columbus_geo.py`: Overture Places (latest STAC release, food categories, confidence filter, a closed
   place needs a second source before anything changes; unconfirmed closures go to `geo_closed_review.csv`,
   never deleted), Foursquare OS Places (gated on Hugging Face: needs Justin's token, never worked around),
   All The Places CC0 store locators, OSM Overpass by county area (public-server policy, one query at a time,
   cached). H3 ledger `results/columbus/h3_cells.csv` (res 7, res 8 in dense cells): advance unsearched cells
   and counties every run and put cells searched/total in STATUS. Dedupe on name/email/site/phone with curly
   quotes folded and the substring guard.
   **Report counts per lane, and the cross-file overlap (must be 0, from `columbus_deliver.overlap()`), every
   run.** Work is enrichment and new routes: maps, directories, licensing (liquor permits,
   health inspections), chambers, venue websites. Record Instagram/Facebook handles published on venue
   websites or in map data. Save working contact forms separately. Website + social pages for venues
   without an email.
2. **UK** (`results/uk/`, `tools/uk_*.py`). Food, beverage and kitchen only; non-food rows are parked in
   `results/uk/nonfood_separate/`, never mixed in and never deleted. Published emails only.
   Marketing/partnerships/social/collab addresses first. Dedupe against the Muse suppression keys and the
   5,262 send-ready list. Exclude Gozney, Love Cocoa, Booja Booja. MX-check every email.
3. **Auto-GTM** (`results/uk/gtm/`, `tools/gtm_*.py`). Discovery rounds continue (brand programs,
   certifications, awards, trade lists), same email rules.

Source types to keep adding: Companies House new incorporations by food SIC codes (`uk_fhrs.py --source
chnew`), trade show exhibitor lists, retail range reviews (new listings at supermarkets/retailers), marketing
job postings (brands hiring marketing staff, from public careers pages or documented public job-board APIs).

All research only: no sends, no DMs, no follows, no form submissions, no invented or guessed emails. Skip
sites that block bots (403, bot check, Cloudflare challenge) or whose robots.txt disallows `*`, ClaudeBot or
anthropic-ai; never work around a block; no private or undocumented APIs; do not fetch Facebook or Instagram.
No em dashes in reports to Justin; times in EST; no model names in commits.
