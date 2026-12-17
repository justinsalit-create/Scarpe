#!/bin/bash
# Columbus lane, nonstop: each run does the next pending enrichment passes, commits, then the next run starts.
cd /home/user/Scarpe
while true; do
  python3 tools/columbus_sweep.py --max-minutes 100 >> /tmp/claude-0/columbus_sweep.log 2>&1
  echo "[loop] columbus_sweep exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/columbus_sweep.log
  sleep 60
done
