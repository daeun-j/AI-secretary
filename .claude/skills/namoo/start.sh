#!/bin/bash
# Namoo — start Claude Code daemon in tmux with Discord
# Launches from project root so .claude/skills/ are auto-discovered.
SESSION="namoo"
CLAUDE="/home/yoo/.local/bin/claude"
PROJECT="/home/yoo/project/AI-secretary"

export PATH="/home/yoo/.local/bin:/home/yoo/anaconda3/envs/ai-secretary/bin:/home/yoo/.nvm/versions/node/v24.13.0/bin:/usr/local/bin:/usr/bin:/bin"
export HOME="/home/yoo"

# Kill any existing session
tmux kill-session -t "$SESSION" 2>/dev/null

# Launch from project root so skills + CLAUDE.md auto-load
cd "$PROJECT"

# Copy profiles from vault (source of truth) into skill directory for context at startup
VAULT="/home/yoo/obsidian/Study"
cp -f "$VAULT/Agent/behavioral_profile.md" .claude/skills/namoo/behavioral_profile.md 2>/dev/null || true
cp -f "$VAULT/Agent/interest_profile.md" .claude/skills/namoo/interest_profile.md 2>/dev/null || true
cp -f "$VAULT/Agent/research_status.md" .claude/skills/namoo/research_status.md 2>/dev/null || true

tmux new-session -d -s "$SESSION" -x 200 -y 50 \
    "$CLAUDE \
        --model claude-opus-4-6 \
        --channels plugin:discord@claude-plugins-official \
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
