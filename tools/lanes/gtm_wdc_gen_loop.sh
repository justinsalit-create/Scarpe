#!/bin/bash
# Auto-GTM route 8d: WDC food-word generic-TLD sites (.org, .net, .co, .shop...), country from the site (newest WDC release first, then older releases' sites not yet checked), nonstop.
cd /home/user/Scarpe
while true; do
  for rel in 2024-12 2023-12 2022-12; do
    python3 tools/gtm_wdc.py --domains --generic --release $rel --max-minutes 100 >> /tmp/claude-0/gtm_wdc_gen.log 2>&1
    echo "[loop] gtm_wdc_gen ($rel) exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/gtm_wdc_gen.log
    sleep 60
  done
done
