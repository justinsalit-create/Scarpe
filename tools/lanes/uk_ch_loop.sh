#!/bin/bash
# UK brand lane, route 6 (Companies House food/drink manufacturers, website verified by postcode), nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/uk_fhrs.py --source ch --max-minutes 100 >> /tmp/claude-0/uk_ch.log 2>&1
  echo "[loop] uk_ch exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/uk_ch.log
  sleep 30
done
