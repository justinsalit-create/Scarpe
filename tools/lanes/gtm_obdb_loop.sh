#!/bin/bash
# Auto-GTM route 10: Open Brewery DB breweries (UK rows to the UK lane), live site crawl, nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/gtm_obdb.py --max-minutes 100 --workers 30 >> /tmp/claude-0/gtm_obdb.log 2>&1
  echo "[loop] gtm_obdb exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/gtm_obdb.log
  sleep 60
done
