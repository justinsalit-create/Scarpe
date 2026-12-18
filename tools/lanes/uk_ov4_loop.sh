#!/bin/bash
# UK lane, Overture third pass (food-named places in general categories): runs until the list is checked, then idles and rechecks.
cd /home/user/Scarpe
while true; do
  python3 tools/uk_brands.py --extra3 --max-minutes 100 --round-size 150 >> /tmp/claude-0/uk_ov4.log 2>&1
  echo "[loop] uk_brands --extra3 exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/uk_ov4.log
  sleep 300
done
