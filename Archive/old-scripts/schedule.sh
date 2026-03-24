#!/bin/bash
# AI Secretary - Schedule Manager (Linux/cron)
# Usage:
#   schedule.sh status           - Show status of all schedules
#   schedule.sh on               - Enable all schedules
#   schedule.sh off              - Disable all schedules
#   schedule.sh on daily         - Enable daily only
#   schedule.sh off weekly       - Disable weekly only
#   schedule.sh run daily        - Run a report right now
#   schedule.sh logs [daily|weekly|monthly]  - Show recent logs

SCRIPT_DIR="$HOME/.ai-secretary/scripts"
LOG_DIR="$HOME/.ai-secretary/logs"
MARKER="# ai-secretary"

# Schedule definitions: name -> cron expression
declare -A SCHEDULES=(
    [daily]="3 8 * * *"
    [weekly]="3 20 * * 0"
    [monthly]="3 8 * * *"
    [backfill]="17 * * * *"
)

declare -A DESCRIPTIONS=(
    [daily]="Every day at 8:03 AM"
    [weekly]="Every Sunday at 8:03 PM"
    [monthly]="Every day at 8:03 AM (runs only on last day)"
    [backfill]="Every hour at :17 (checks for missing AI insights)"
)

_is_enabled() {
    crontab -l 2>/dev/null | grep -q "${MARKER}:$1"
}

cmd_status() {
    echo "AI Secretary Schedules:"
    echo ""
    printf "  %-10s %-10s %s\n" "REPORT" "STATUS" "SCHEDULE"
    printf "  %-10s %-10s %s\n" "------" "------" "--------"
    for name in daily weekly monthly backfill; do
        if _is_enabled "$name"; then
            status="ON"
        else
            status="off"
        fi
        printf "  %-10s %-10s %s\n" "$name" "$status" "${DESCRIPTIONS[$name]}"
    done
    echo ""
    echo "Commands: schedule.sh [on|off|status|run|logs] [daily|weekly|monthly|backfill]"
}

cmd_on() {
    target="$1"
    # Get current crontab (without our entries if replacing)
    CURRENT=$(crontab -l 2>/dev/null || true)

    for name in daily weekly monthly backfill; do
        if [ -n "$target" ] && [ "$name" != "$target" ]; then
            continue
        fi
        script="$SCRIPT_DIR/${name}.sh"
        if [ "$name" = "backfill" ]; then
            script="$SCRIPT_DIR/backfill-on-wake.sh"
        fi
        if [ ! -f "$script" ]; then
            echo "  $name: script not found at $script"
            continue
        fi
        cron_expr="${SCHEDULES[$name]}"
        entry="${cron_expr} ${script} ${MARKER}:${name}"

        # Remove old entry for this job if exists
        CURRENT=$(echo "$CURRENT" | grep -v "${MARKER}:${name}")
        # Add new entry
        CURRENT="${CURRENT}
${entry}"
        echo "  $name: ON (${DESCRIPTIONS[$name]})"
    done

    # Write back
    echo "$CURRENT" | sed '/^$/d' | crontab -
}

cmd_off() {
    target="$1"
    CURRENT=$(crontab -l 2>/dev/null || true)

    for name in daily weekly monthly backfill; do
        if [ -n "$target" ] && [ "$name" != "$target" ]; then
            continue
        fi
        CURRENT=$(echo "$CURRENT" | grep -v "${MARKER}:${name}")
        echo "  $name: OFF"
    done

    echo "$CURRENT" | sed '/^$/d' | crontab -
}

cmd_run() {
    target="$1"
    if [ -z "$target" ]; then
        echo "Usage: schedule.sh run [daily|weekly|monthly|backfill]"
        exit 1
    fi
    if [ "$target" = "backfill" ]; then
        script="$SCRIPT_DIR/backfill-on-wake.sh"
    else
        script="$SCRIPT_DIR/${target}.sh"
    fi
    if [ ! -f "$script" ]; then
        echo "Script not found: $script"
        exit 1
    fi
    echo "Running $target now..."
    bash "$script"
    echo "Done."
}

cmd_logs() {
    target="${1:-daily}"
    if [ "$target" = "backfill" ]; then
        log="$LOG_DIR/backfill.log"
    else
        log="$LOG_DIR/${target}.log"
    fi
    if [ ! -f "$log" ]; then
        echo "No logs yet for $target"
        exit 0
    fi
    echo "=== Last 30 lines of $target log ==="
    tail -30 "$log"
}

case "${1:-status}" in
    status) cmd_status ;;
    on)     cmd_on "$2" ;;
    off)    cmd_off "$2" ;;
    run)    cmd_run "$2" ;;
    logs)   cmd_logs "$2" ;;
    *)      echo "Usage: schedule.sh [status|on|off|run|logs] [daily|weekly|monthly|backfill]" ;;
esac
