#!/bin/bash
# UK lane route: UK IPO food and drink trade mark owners, brand site verified by the owner's name, nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/uk_ipo.py --max-minutes 100 >> /tmp/claude-0/uk_ipo.log 2>&1
  python3 tools/uk_ipo.py --old --max-minutes 100 >> /tmp/claude-0/uk_ipo.log 2>&1
  echo "[loop] uk_ipo exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/uk_ipo.log
  sleep 60
done
