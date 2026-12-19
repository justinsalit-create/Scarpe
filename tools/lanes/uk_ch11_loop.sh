#!/bin/bash
# UK brand lane, route 23 (Companies House food-named market traders, mail order and wholesalers), nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/uk_fhrs.py --source ch11 --max-minutes 100 >> /tmp/claude-0/uk_ch11.log 2>&1
  echo "[loop] uk_ch11 exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/uk_ch11.log
  sleep 30
done
