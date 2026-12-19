#!/bin/bash
# Auto-GTM route 5: OpenStreetMap craft makers (US, CA, AU, IE, NZ), nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/gtm_overture.py --osm --max-minutes 100 --round-size 100 >> /tmp/claude-0/gtm_osm.log 2>&1
  echo "[loop] gtm_osm exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/gtm_osm.log
  sleep 600
done
