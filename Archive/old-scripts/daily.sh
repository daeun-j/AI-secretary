#!/bin/bash
# AI Secretary - Daily Report
# Runs: every morning at 8am via cron
# Waits for network connectivity, then generates full AI-powered report.

export PATH="/home/yoo/anaconda3/envs/ai-secretary/bin:/home/yoo/.local/bin:$PATH"
NAMOO="/home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai"
LOG="/home/yoo/.ai-secretary/logs/daily.log"
TODAY=$(date +%Y-%m-%d)

echo "=== Daily Report $(date) ===" >> "$LOG"

# Wait for network connectivity (up to 5 minutes)
MAX_WAIT=300
WAITED=0
while ! curl -s --max-time 5 https://www.google.com > /dev/null 2>&1; do
    if [ "$WAITED" -ge "$MAX_WAIT" ]; then
        echo "Network not available after ${MAX_WAIT}s, aborting: $(date)" >> "$LOG"
        exit 1
    fi
    sleep 5
    WAITED=$((WAITED + 5))
done
echo "Network ready after ${WAITED}s: $(date)" >> "$LOG"

# Generate full AI-powered report
"$NAMOO" report daily >> "$LOG" 2>&1
echo "Report generated: $(date)" >> "$LOG"

echo "Done: $(date)" >> "$LOG"
