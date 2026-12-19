#!/bin/bash
# Auto-GTM route 7: award winner lists (Good Food Awards), nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/gtm_overture.py --awards --max-minutes 100 --round-size 100 >> /tmp/claude-0/gtm_awards.log 2>&1
  echo "[loop] gtm_awards exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/gtm_awards.log
  sleep 600
done
