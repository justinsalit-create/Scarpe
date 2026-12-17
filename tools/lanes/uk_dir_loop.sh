#!/bin/bash
# UK brand lane, route 3 (food & drink directories, award and trader lists), nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/uk_directories.py --max-minutes 100 >> /tmp/claude-0/uk_dir.log 2>&1
  echo "[loop] uk_directories exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/uk_dir.log
  sleep 60
done
