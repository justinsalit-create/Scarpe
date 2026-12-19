#!/bin/bash
# UK brand lane, route 26 (FSA register: food retailers, distributors, mobile caterers and home bakers with maker names), nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/uk_fhrs.py --source fhrs2 --max-minutes 100 >> /tmp/claude-0/uk_fhrs2.log 2>&1
  echo "[loop] uk_fhrs2 exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/uk_fhrs2.log
  sleep 30
done
