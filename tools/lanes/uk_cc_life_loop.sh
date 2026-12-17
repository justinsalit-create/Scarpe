#!/bin/bash
# UK brand lane, route 2b (Common Crawl, lifestyle product makers), nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/uk_cc.py --lane lifestyle --max-minutes 100 >> /tmp/claude-0/uk_cc_life.log 2>&1
  echo "[loop] uk_cc lifestyle exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/uk_cc_life.log
  sleep 30
done
