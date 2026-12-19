#!/bin/bash
# Auto-GTM route 4 pass 3: Overture Maps food and drink makers (US, CA, AU, IE, NZ), nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/gtm_overture.py --pass3 --max-minutes 100 --round-size 100 >> /tmp/claude-0/gtm_overture3.log 2>&1
  echo "[loop] gtm_overture exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/gtm_overture3.log
  sleep 120
done
