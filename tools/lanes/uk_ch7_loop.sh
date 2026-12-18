#!/bin/bash
# UK brand lane, route 19 (Companies House ceramics, glass, stationery, toys, sports goods), nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/uk_fhrs.py --source ch7 --max-minutes 100 >> /tmp/claude-0/uk_ch7.log 2>&1
  echo "[loop] uk_ch7 exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/uk_ch7.log
  sleep 30
done
