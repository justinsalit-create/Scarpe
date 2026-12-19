#!/bin/bash
# UK brand lane, route 24 (OpenStreetMap craft makers: breweries, distilleries, roasters, confectioners), nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/uk_brands.py --osm --max-minutes 100 >> /tmp/claude-0/uk_osm.log 2>&1
  echo "[loop] uk_osm exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/uk_osm.log
  sleep 600
done
