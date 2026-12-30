#!/bin/bash
# UK brand lane: brands hiring marketing staff (schema.org JobPosting, Web Data Commons), nonstop.
# Retired 2026-12-30 after one full pass: all 14 parts scanned, 1,301 UK employers checked, 0 new (all food employers already listed).
cd /home/user/Scarpe
while true; do
  python3 tools/uk_jobs.py --max-minutes 100 >> /tmp/claude-0/uk_jobs.log 2>&1
  echo "[loop] uk_jobs exited $? at $(date -u +%FT%TZ)" >> /tmp/claude-0/uk_jobs.log
  sleep 300
done
