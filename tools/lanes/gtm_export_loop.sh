#!/bin/bash
# Refreshes the HMM Auto-GTM schema exports of both lanes every hour and pushes them.
cd /home/user/Scarpe
while true; do
  python3 tools/gtm_export.py >> /tmp/claude-0/gtm_export.log 2>&1
  (cd /home/user/hmm-partner-finder && flock /tmp/hmm-partner-finder.git.lock sh -c \
    'git add muse-claude-handoffs/results/uk/gtm muse-claude-handoffs/results/columbus/gtm && \
     (git diff --cached --quiet || git commit -qm "GTM schema exports refreshed

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01YDdpQgmmn1DfyfSPQzXwa7") && git pull -q --rebase --autostash && git push -q') >> /tmp/claude-0/gtm_export.log 2>&1
  sleep 3600
done
