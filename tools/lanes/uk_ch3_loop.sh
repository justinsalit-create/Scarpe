#!/bin/bash
# UK brand lane, route 12 (Companies House lifestyle makers and online shops), nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/uk_fhrs.py --source ch3 --max-minutes 100 >> /tmp/claude-0/uk_ch3.log 2>&1
  echo "[loop] uk_ch3 exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/uk_ch3.log
  sleep 30
done
