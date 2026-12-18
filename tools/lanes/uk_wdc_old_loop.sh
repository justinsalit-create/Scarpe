#!/bin/bash
# UK brand lane, route 15 (Web Data Commons 2023-12 and 2022-12 releases), nonstop: alternates releases.
cd /home/user/Scarpe
while true; do
  for r in 2023-12 2022-12; do
    python3 tools/uk_wdc.py --release $r --max-minutes 100 >> /tmp/claude-0/uk_wdc_old.log 2>&1
    echo "[loop] uk_wdc $r exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/uk_wdc_old.log
    sleep 30
  done
done
