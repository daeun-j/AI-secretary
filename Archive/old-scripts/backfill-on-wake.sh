#!/bin/bash
# AI Secretary - Backfill AI Insights
# Runs hourly via cron. Checks if today's daily report is missing AI insights;
# backfills if Claude CLI is available.

export PATH="/home/yoo/anaconda3/envs/ai-secretary/bin:/home/yoo/.local/bin:$PATH"
NAMOO="/home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai"
LOG="/home/yoo/.ai-secretary/logs/backfill.log"
TODAY=$(date +%Y-%m-%d)
REPORT="/home/yoo/obsidian/Study/1. Report/1.Daily/${TODAY}.md"

# Exit silently if today's report doesn't exist yet
[ -f "$REPORT" ] || exit 0

# Exit silently if AI insights are already present
grep -q "## AI Insights" "$REPORT" && exit 0

echo "[${TODAY} $(date +%H:%M:%S)] AI insights missing, attempting backfill..." >> "$LOG"
"$NAMOO" report backfill --type daily --date "$TODAY" >> "$LOG" 2>&1

if grep -q "## AI Insights" "$REPORT"; then
    echo "[${TODAY} $(date +%H:%M:%S)] Backfill successful" >> "$LOG"
else
    echo "[${TODAY} $(date +%H:%M:%S)] Backfill failed, will retry next interval" >> "$LOG"
fi
