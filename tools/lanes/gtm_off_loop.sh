#!/bin/bash
# Auto-GTM route 3: Open Food Facts brands (US, CA, AU, IE, NZ), nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/gtm_off.py --max-minutes 100 >> /tmp/claude-0/gtm_off.log 2>&1
  echo "[loop] gtm_off exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/gtm_off.log
  sleep 120
done
