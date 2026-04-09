#!/bin/bash
# Namoo — start Claude Code daemon in tmux
# Launches from project root so .claude/skills/ are auto-discovered.
#
# Communication channel (choose one):
#   discord  — cross-platform, works on Linux servers (default)
#   imessage — Apple ecosystem, zero config, requires macOS
#   telegram — cross-platform, needs bot token
#
# Usage:
#   ./start.sh              # uses default (discord)
#   ./start.sh imessage     # use iMessage
#   ./start.sh telegram     # use Telegram

SESSION="namoo"
CHANNEL="${1:-discord}"

# Auto-detect paths (override with environment variables if needed)
CLAUDE="${NAMOO_CLAUDE:-$(command -v claude)}"
PROJECT="${NAMOO_PROJECT:-$(cd "$(dirname "$0")/../../.." && pwd)}"

if [ -z "$CLAUDE" ]; then
    echo "Error: 'claude' not found in PATH. Set NAMOO_CLAUDE=/path/to/claude"
    exit 1
fi

# Validate channel choice
case "$CHANNEL" in
    discord)  CHANNEL_FLAG="plugin:discord@claude-plugins-official" ;;
    imessage) CHANNEL_FLAG="plugin:imessage@claude-plugins-official" ;;
    telegram) CHANNEL_FLAG="plugin:telegram@claude-plugins-official" ;;
    *)
        echo "Unknown channel: $CHANNEL"
        echo "Supported: discord, imessage, telegram"
        exit 1
        ;;
esac

# Kill any existing session
tmux kill-session -t "$SESSION" 2>/dev/null

# Launch from project root so skills + CLAUDE.md auto-load
cd "$PROJECT"

# Read vault path from config
VAULT=$(python3 -c "import yaml; print(yaml.safe_load(open('config/config.yaml'))['vault_path'])" 2>/dev/null)
if [ -z "$VAULT" ]; then
    echo "Warning: Could not read vault_path from config/config.yaml"
fi
# Copy profiles from vault (source of truth) into skill directory for context at startup
if [ -n "$VAULT" ] && [ -d "$VAULT/Agent" ]; then
    cp -f "$VAULT/Agent/behavioral_profile.md" .claude/skills/namoo/behavioral_profile.md 2>/dev/null || true
    cp -f "$VAULT/Agent/interest_profile.md" .claude/skills/namoo/interest_profile.md 2>/dev/null || true
    cp -f "$VAULT/Agent/research_status.md" .claude/skills/namoo/research_status.md 2>/dev/null || true
fi

echo "Starting Namoo daemon with $CHANNEL channel..."

tmux new-session -d -s "$SESSION" -x 200 -y 50 \
    "$CLAUDE \
        --model claude-opus-4-6 \
        --channels $CHANNEL_FLAG \
        --dangerously-skip-permissions \
        --mcp-config $PROJECT/.claude/skills/namoo/mcp.json"

# Auto-approve workspace trust prompt
sleep 8
tmux send-keys -t "$SESSION" Enter

# Wait for Claude to fully initialize (MCP servers, skill loading)
sleep 30

# Register all scheduled tasks on startup
tmux send-keys -t "$SESSION" -l "Read .claude/skills/namoo/scheduling.md and register all 6 scheduled tasks using CronCreate with durable=true. Use the exact cron expressions and prompts from that file."
tmux send-keys -t "$SESSION" Enter

# Load the most recent session snapshot for continuity across restarts.
# Snapshots are written by PreCompact/SessionEnd hooks (scripts/session_snapshot.py)
# into <vault>/99. Logs/sessions/ — see .claude/settings.local.json hooks block.
sleep 5
tmux send-keys -t "$SESSION" -l "Call the session_recent MCP tool with limit=2 and silently absorb the last session's context. Do not summarize it back to the user unless they ask. Use it only to understand what we were working on before the restart."
tmux send-keys -t "$SESSION" Enter
