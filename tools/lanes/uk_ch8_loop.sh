#!/bin/bash
# UK brand lane, route 20 (Companies House clothing, homeware and toy boutiques), nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/uk_fhrs.py --source ch8 --max-minutes 100 >> /tmp/claude-0/uk_ch8.log 2>&1
  echo "[loop] uk_ch8 exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/uk_ch8.log
  sleep 30
done
