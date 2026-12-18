#!/bin/bash
# Auto-GTM route 4: Overture Maps food and drink makers (US, CA, AU, IE, NZ), nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/gtm_overture.py --max-minutes 100 --round-size 100 >> /tmp/claude-0/gtm_overture.log 2>&1
  echo "[loop] gtm_overture exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/gtm_overture.log
  sleep 120
done
