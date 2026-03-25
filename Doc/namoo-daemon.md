# Namoo Daemon — Always-On AI Secretary

## Overview

Namoo runs as a persistent Claude Code session via systemd + tmux, connected
to Discord. It uses the ai-secretary MCP server for structured vault operations
and Claude Code's native tools for fast file reads.

## Architecture

```
Discord DM ──> Claude Code (Sonnet 4.6) ──> MCP Server (reports, analysis, search)
                    │                              │
                    ├── Read/Write vault files      ├── generate_report()
                    ├── WebFetch (paper reading)    ├── generate_report()
                    ├── Bash (namoo-ai CLI)         ├── search_vault()
                    ├── CronCreate (scheduling)     └── log_reflection()
                    └── Discord reply
```

## Files

| File | Purpose |
|------|---------|
| `~/.namoo/system.md` | System prompt: identity, tools, scheduling |
| `~/.namoo/mcp.json` | MCP config pointing to Python server |
| `~/.namoo/start.sh` | Startup script (tmux + claude) |
| `~/.config/systemd/user/namoo.service` | systemd user service |
| `src/ai_secretary/mcp_server.py` | MCP server (18 tools) |

## Service Management

```bash
systemctl --user start namoo       # Start
systemctl --user stop namoo        # Stop
systemctl --user restart namoo     # Restart (picks up new config)
systemctl --user status namoo      # Check status
journalctl --user -u namoo -f      # Live logs
tmux attach -t namoo               # Peek at Claude's terminal
loginctl enable-linger yoo         # Keep running after logout
```

## Scheduled Tasks (CronCreate, session-scoped)

| Schedule | Task |
|----------|------|
| 8:03 AM daily | Generate daily report, send summary to Discord |
| 11:03 PM Sundays | Weekly report + reading list + memory update |
| 8:03 AM 1st of month | Monthly report |
| 9:00 PM daily | Proactive alerts (deadlines, overdue tasks, missing reflections) |
| Noon every 2 days | Re-register all crons (3-day expiry workaround) |
| Every 6 hours | Health check (vault mount, active crons) |

Note: Old cron scripts in `~/.ai-secretary/scripts/` still run as fallback.

## Discord Workflows

| What you say | What Namoo does |
|-------------|-----------------|
| "What's DirectReassembly status?" | Reads `Project/DirectReassembly/2. Project Tracker.md` directly |
| "Generate today's report" | Calls `generate_report("daily")` MCP tool |
| "I read 2 papers today, worked on loss function" | Calls `log_reflection(text, "daily")` |
| `https://arxiv.org/abs/2401.12345` | Fetches paper via WebFetch, summarizes it, writes to vault directly |
| "Find active inference papers in vault" | Calls `search_vault("active inference")` |
| "Summarize last 2 weeks" | Calls `period_report(start, end)` |

## Key Design Decisions

- **Sonnet model** for daemon (fast, cheap) — Opus for deep analysis
- **`--dangerously-skip-permissions`** for unattended operation
- **MCP tools for writes, Read tool for reads** — keeps queries fast
- **tmux** wraps Claude (needs TTY, systemd doesn't provide one)
- **Auto-Enter on startup** handles workspace trust prompt
