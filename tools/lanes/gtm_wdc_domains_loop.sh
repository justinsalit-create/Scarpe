#!/bin/bash
# Auto-GTM route 8b: Web Data Commons food-word AU, NZ, IE and CA sites, crawled for emails, nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/gtm_wdc.py --domains --max-minutes 100 >> /tmp/claude-0/gtm_wdc_domains.log 2>&1
  echo "[loop] gtm_wdc_domains exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/gtm_wdc_domains.log
  sleep 60
done
