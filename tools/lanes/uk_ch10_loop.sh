#!/bin/bash
# UK brand lane, route 21 (Companies House stalls, gift and sports shops, florists, designers), nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/uk_fhrs.py --source ch10 --max-minutes 100 >> /tmp/claude-0/uk_ch10.log 2>&1
  echo "[loop] uk_ch9 exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/uk_ch10.log
  sleep 30
done
