#!/bin/bash
# UK brand lane: FSA approved food establishments (meat, dairy, fish, egg plants), nonstop.
cd /home/user/Scarpe
while true; do
  python3 tools/uk_fhrs.py --source ae --max-minutes 100 >> /tmp/claude-0/uk_ae.log 2>&1
  echo "[loop] uk_ae exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/uk_ae.log
  sleep 300
done
