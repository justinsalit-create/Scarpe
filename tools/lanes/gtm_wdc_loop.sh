#!/bin/bash
# Auto-GTM route 8: Web Data Commons schema.org emails for AU, NZ, IE and CA food and drink brands, nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/gtm_wdc.py --max-minutes 100 >> /tmp/claude-0/gtm_wdc.log 2>&1
  echo "[loop] gtm_wdc exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/gtm_wdc.log
  sleep 60
done
