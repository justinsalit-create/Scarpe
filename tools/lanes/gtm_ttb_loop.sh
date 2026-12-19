#!/bin/bash
# Auto-GTM route 9: TTB wine and spirits producers, sites verified by ZIP, crawled for emails, nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/gtm_ttb.py --max-minutes 100 --workers 40 >> /tmp/claude-0/gtm_ttb.log 2>&1
  echo "[loop] gtm_ttb exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/gtm_ttb.log
  sleep 60
done
