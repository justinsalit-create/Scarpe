#!/bin/bash
# UK brand lane, route 2 (Common Crawl contact pages), nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/uk_cc.py --max-minutes 100 >> /tmp/claude-0/uk_cc.log 2>&1
  echo "[loop] uk_cc exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/uk_cc.log
  sleep 30
done
