#!/bin/bash
# UK brand lane, route 11 (Companies House food/drink wholesalers, specialist retailers, cosmetics and jewellery makers, website verified by postcode), nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/uk_fhrs.py --source ch2 --max-minutes 100 >> /tmp/claude-0/uk_ch2.log 2>&1
  echo "[loop] uk_ch2 exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/uk_ch2.log
  sleep 30
done
