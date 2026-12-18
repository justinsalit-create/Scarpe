#!/bin/bash
# Auto-GTM route 2: Wikidata restaurant chains and food / drink brands, nonstop (list refreshed weekly).
cd /home/user/Scarpe
while true; do
  python3 tools/gtm_wikidata.py --max-minutes 100 >> /tmp/claude-0/gtm_wikidata.log 2>&1
  echo "[loop] gtm_wikidata exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/gtm_wikidata.log
  sleep 1800
done
