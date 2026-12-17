#!/bin/bash
# UK brand lane, route 5 (FSA food hygiene register makers, website verified by postcode), nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/uk_fhrs.py --max-minutes 100 >> /tmp/claude-0/uk_fhrs.log 2>&1
  echo "[loop] uk_fhrs exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/uk_fhrs.log
  sleep 30
done
