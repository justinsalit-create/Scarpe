#!/bin/bash
# UK brand lane, Open Food Facts product brands (food only), nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/uk_off.py --max-minutes 100 >> /tmp/claude-0/uk_off.log 2>&1
  echo "[loop] uk_off exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/uk_off.log
  sleep 120
done
