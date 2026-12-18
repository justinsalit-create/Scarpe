#!/bin/bash
# Auto-GTM lane, route 1 (trade-press fresh hooks), nonstop: a pass over every feed, then again 30 minutes later.
cd /home/user/Scarpe
while true; do
  python3 tools/gtm_hooks.py --max-minutes 100 >> /tmp/claude-0/gtm_hooks.log 2>&1
  echo "[loop] gtm_hooks exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/gtm_hooks.log
  sleep 1800
done
