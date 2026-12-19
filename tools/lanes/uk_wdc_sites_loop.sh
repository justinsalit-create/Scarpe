#!/bin/bash
# UK lane route: WDC food-word .uk sites crawled live (newest WDC release first, then older releases' sites not yet checked), nonstop.
cd /home/user/Scarpe
while true; do
  for rel in 2024-12 2023-12 2022-12; do
    python3 tools/gtm_wdc.py --domains --uk --release $rel --max-minutes 100 >> /tmp/claude-0/uk_wdc_sites.log 2>&1
    echo "[loop] uk_wdc_sites ($rel) exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/uk_wdc_sites.log
    sleep 60
  done
done
