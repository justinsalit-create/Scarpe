#!/bin/bash
# UK brand lane, route 18 (Companies House brand wholesalers and food sales agents), nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/uk_fhrs.py --source ch6 --max-minutes 100 >> /tmp/claude-0/uk_ch6.log 2>&1
  echo "[loop] uk_ch6 exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/uk_ch6.log
  sleep 30
done
