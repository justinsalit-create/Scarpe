#!/bin/bash
# UK brand lane, route 17 (Companies House cosmetics, jewellery and gift retailers), nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/uk_fhrs.py --source ch5 --max-minutes 100 >> /tmp/claude-0/uk_ch5.log 2>&1
  echo "[loop] uk_ch5 exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/uk_ch5.log
  sleep 30
done
