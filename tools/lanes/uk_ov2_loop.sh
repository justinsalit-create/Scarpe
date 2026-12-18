#!/bin/bash
# UK lane, Overture lower-confidence and email-only places: runs until the list is checked, then idles and rechecks.
cd /home/user/Scarpe
while true; do
  python3 tools/uk_brands.py --extra --max-minutes 100 --round-size 150 >> /tmp/claude-0/uk_ov2.log 2>&1
  echo "[loop] uk_brands --extra exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/uk_ov2.log
  sleep 300
done
