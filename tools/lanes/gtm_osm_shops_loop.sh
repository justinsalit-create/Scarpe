#!/bin/bash
# gtm lane: OpenStreetMap speciality food shops (chocolate, coffee, tea, cheese, spices, ...), nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/gtm_overture.py --osm-shops --max-minutes 100 --round-size 100 >> /tmp/claude-0/gtm_osm_shops.log 2>&1
  echo "[loop] gtm_osm_shops exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/gtm_osm_shops.log
  sleep 600
done
