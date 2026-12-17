#!/bin/bash
# UK brand lane, route 7 (SALSA approved supplier directory), nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/uk_salsa.py --max-minutes 100 >> /tmp/claude-0/uk_salsa.log 2>&1
  echo "[loop] uk_salsa exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/uk_salsa.log
  sleep 30
done
