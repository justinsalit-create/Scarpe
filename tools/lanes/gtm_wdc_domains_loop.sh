#!/bin/bash
# Auto-GTM route 8b: WDC food-word AU, NZ, IE and CA sites (newest WDC release first, then older releases' sites not yet checked), nonstop.
cd /home/user/Scarpe
while true; do
  for rel in 2024-12 2023-12 2022-12; do
    python3 tools/gtm_wdc.py --domains  --release $rel --max-minutes 100 >> /tmp/claude-0/gtm_wdc_domains.log 2>&1
    echo "[loop] gtm_wdc_domains ($rel) exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/gtm_wdc_domains.log
    sleep 60
  done
done
