#!/bin/bash
# UK brand lane, route 16 (Companies House farms and growers), nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/uk_fhrs.py --source ch4 --max-minutes 100 >> /tmp/claude-0/uk_ch4.log 2>&1
  echo "[loop] uk_ch4 exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/uk_ch4.log
  sleep 30
done
