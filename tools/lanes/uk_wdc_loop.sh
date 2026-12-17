#!/bin/bash
# UK brand lane, route 4 (Web Data Commons schema.org emails), nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/uk_wdc.py --max-minutes 100 >> /tmp/claude-0/uk_wdc.log 2>&1
  echo "[loop] uk_wdc exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/uk_wdc.log
  sleep 30
done
