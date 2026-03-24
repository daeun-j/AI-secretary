#!/bin/bash
# AI Secretary - Monthly Report + Full Profile Rebuild
# Runs: last day of month at 8am via cron

set -e
export PATH="/home/yoo/anaconda3/envs/ai-secretary/bin:/home/yoo/.local/bin:$PATH"
NAMOO="/home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai"
LOG="/home/yoo/.ai-secretary/logs/monthly.log"
MONTH=$(date +%Y-%m)

# Check if today is the last day of the month
TOMORROW=$(date -d "+1 day" +%d)
if [ "$TOMORROW" != "01" ]; then
    echo "Not last day of month (tomorrow is day $TOMORROW), skipping." >> "$LOG"
    exit 0
fi

echo "=== Monthly Report $(date) ===" >> "$LOG"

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

"$NAMOO" report monthly >> "$LOG" 2>&1

# Try backfill if AI insights are missing
MAX_RETRIES=6
RETRY=0
while [ "$RETRY" -lt "$MAX_RETRIES" ]; do
    if "$NAMOO" report backfill --type monthly --date "$MONTH" >> "$LOG" 2>&1; then
        echo "Monthly AI insights confirmed present: $(date)" >> "$LOG"
        break
    fi
    RETRY=$((RETRY + 1))
    if [ "$RETRY" -lt "$MAX_RETRIES" ]; then
        echo "Monthly backfill attempt $RETRY failed, retrying in 5 min: $(date)" >> "$LOG"
        sleep 300
    else
        echo "Monthly backfill failed after $MAX_RETRIES attempts: $(date)" >> "$LOG"
    fi
done

# Full profile rebuild
echo "--- Full Profile Rebuild ---" >> "$LOG"
"$NAMOO" profile update --full >> "$LOG" 2>&1
echo "Done: $(date)" >> "$LOG"
