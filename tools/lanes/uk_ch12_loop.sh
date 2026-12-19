#!/bin/bash
# UK brand lane, route 25 (Companies House product brands under restaurant and takeaway codes), nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/uk_fhrs.py --source ch12 --max-minutes 100 >> /tmp/claude-0/uk_ch12.log 2>&1
  echo "[loop] uk_ch12 exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/uk_ch12.log
  sleep 30
done
