#!/bin/bash
# AI Secretary - Weekly Report + Reading List + Maintenance
# Runs: every Sunday at 8pm via cron

set -e
export PATH="/home/yoo/anaconda3/envs/ai-secretary/bin:/home/yoo/.local/bin:$PATH"
NAMOO="/home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai"
LOG="/home/yoo/.ai-secretary/logs/weekly.log"
WEEK=$(date +%Y)-W$(date +%V)

echo "=== Weekly Report $(date) ===" >> "$LOG"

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

"$NAMOO" report weekly >> "$LOG" 2>&1

# Try backfill if AI insights are missing
MAX_RETRIES=6
RETRY=0
while [ "$RETRY" -lt "$MAX_RETRIES" ]; do
    if "$NAMOO" report backfill --type weekly --date "$WEEK" >> "$LOG" 2>&1; then
        echo "Weekly AI insights confirmed present: $(date)" >> "$LOG"
        break
    fi
    RETRY=$((RETRY + 1))
    if [ "$RETRY" -lt "$MAX_RETRIES" ]; then
        echo "Weekly backfill attempt $RETRY failed, retrying in 5 min: $(date)" >> "$LOG"
        sleep 300
    else
        echo "Weekly backfill failed after $MAX_RETRIES attempts: $(date)" >> "$LOG"
    fi
done

# These also use Claude CLI, so run after backfill confirms CLI works
echo "--- Reading List ---" >> "$LOG"
"$NAMOO" report reading-list >> "$LOG" 2>&1
echo "--- Memory Update ---" >> "$LOG"
"$NAMOO" memory update >> "$LOG" 2>&1
echo "--- Profile Update ---" >> "$LOG"
"$NAMOO" profile update >> "$LOG" 2>&1
echo "Done: $(date)" >> "$LOG"
