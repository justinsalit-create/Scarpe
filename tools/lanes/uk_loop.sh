#!/bin/bash
# UK brand lane, nonstop: each run checks up to ~100 minutes of sites, commits rounds, then the next run starts.
cd /home/user/Scarpe
while true; do
  python3 tools/uk_brands.py --max-minutes 100 --round-size 200 >> /tmp/claude-0/uk_brands.log 2>&1
  echo "[loop] uk_brands exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/uk_brands.log
  sleep 20
done
