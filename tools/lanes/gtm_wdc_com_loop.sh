#!/bin/bash
# Auto-GTM route 8c: Web Data Commons food-word .com sites (US, CA, AU, NZ, IE by the site's own address), nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/gtm_wdc.py --domains --com --max-minutes 100 >> /tmp/claude-0/gtm_wdc_com.log 2>&1
  echo "[loop] gtm_wdc_com exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/gtm_wdc_com.log
  sleep 60
done
