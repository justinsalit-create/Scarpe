#!/bin/bash
# UK brand lane, route chnew (Companies House new incorporations, food SIC codes, last 12 months), nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/uk_fhrs.py --source chnew --max-minutes 100 >> /tmp/claude-0/uk_chnew.log 2>&1
  echo "[loop] uk_chnew exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/uk_chnew.log
  sleep 30
done
