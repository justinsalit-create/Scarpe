#!/bin/bash
# UK lane route: Web Data Commons food-word .uk sites crawled live for emails (not only their markup), nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/gtm_wdc.py --domains --uk --max-minutes 100 >> /tmp/claude-0/uk_wdc_sites.log 2>&1
  echo "[loop] uk_wdc_sites exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/uk_wdc_sites.log
  sleep 60
done
