# Namoo Daemon — Always-On AI Secretary via Claude Code + Discord

## Overview

Turn ai-secretary into a persistent, always-on agent by running Claude Code as a
systemd service with the native Discord channel plugin. No custom daemon code needed —
Claude Code IS the runtime. ai-secretary functions are exposed via MCP server for
structured access, with CLI fallback for complex operations.

## Architecture

```
You (phone/laptop)
    |
    | Discord DM
    v
┌─────────────────────────────────────────────────────────┐
│  systemd user service: namoo.service                    │
│                                                         │
│  claude --channels plugin:discord@claude-plugins-official│
│         --system-prompt-file ~/.namoo/system.md         │
│         --mcp-config ~/.namoo/mcp.json                  │
│                                                         │
│  ┌──────────────┐  ┌────────────┐  ┌────────────────┐  │
│  │ Discord      │  │ CronCreate │  │ ai-secretary   │  │
│  │ Channel      │  │ Scheduler  │  │ MCP Server     │  │
│  │ (plugin)     │  │ (built-in) │  │ (Python)       │  │
│  └──────┬───────┘  └─────┬──────┘  └───────┬────────┘  │
│         │                │                  │           │
│         └────────┬───────┘──────────────────┘           │
│                  v                                      │
│         Claude Code Session                             │
│         + Vault access (Read/Write/Bash)                │
│         + Claude memory (~/.claude/memory/)             │
│         + Permission relay via Discord                  │
│                  │                                      │
│         ┌───────┴────────┐                              │
│         v                v                              │
│    Obsidian Vault   namoo-ai CLI                        │
│    (rclone mount)   (fallback for complex ops)          │
└─────────────────────────────────────────────────────────┘

Optional: SSH into machine → run `claude` directly for deep sessions
```

## Key Insight

Claude Code already provides:
- **Discord channel** — native plugin, two-way chat, permission relay
- **Scheduled tasks** — CronCreate tool, `/loop` skill
- **File access** — Read/Write/Edit/Bash tools on the vault
- **Memory** — persistent cross-session memory system
- **MCP** — structured tool interface for ai-secretary functions

We're not building a daemon. We're **configuring Claude Code to be the daemon**.

---

## Phase 1: Foundation — Discord Bot + Persistent Session

### 1.1 Create Discord Bot
- Go to Discord Developer Portal
- Create application "Namoo"
- Create bot, copy token
- Enable Message Content Intent
- OAuth2 scopes: `bot` with permissions:
  View Channels, Send Messages, Send Messages in Threads,
  Read Message History, Attach Files, Add Reactions
- Invite to a private server (or DM-only)

### 1.2 Install Discord Channel Plugin
```bash
claude
# Inside Claude Code:
/plugin install discord@claude-plugins-official
/reload-plugins
/discord:configure <bot-token>
```

### 1.3 Test Interactive
```bash
claude --channels plugin:discord@claude-plugins-official
```
- DM the bot on Discord
- Pair account: `/discord:access pair <code>`
- Lock down: `/discord:access policy allowlist`
- Test: send a message from Discord, verify Claude responds

### 1.4 Create systemd User Service

File: `~/.config/systemd/user/namoo.service`
```ini
[Unit]
Description=Namoo AI Secretary (Claude Code + Discord)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=/home/yoo/obsidian/Study
ExecStart=/home/yoo/.local/bin/claude \
    --channels plugin:discord@claude-plugins-official \
    --dangerously-skip-permissions \
    --system-prompt-file /home/yoo/.namoo/system.md \
    --mcp-config /home/yoo/.namoo/mcp.json
Restart=on-failure
RestartSec=30
Environment=PATH=/home/yoo/.local/bin:/home/yoo/anaconda3/envs/ai-secretary/bin:/usr/local/bin:/usr/bin:/bin
Environment=HOME=/home/yoo
# Keep session alive even when user is not logged in
LimitNOFILE=4096

[Install]
WantedBy=default.target
```

```bash
systemctl --user daemon-reload
systemctl --user enable namoo
systemctl --user start namoo
# Allow lingering so service runs without login
loginctl enable-linger yoo
```

### 1.5 System Prompt

File: `~/.namoo/system.md`

Core identity and instructions for the always-on Namoo agent:
- Who you are (AI research secretary for a CS PhD student)
- Vault structure and how to navigate it
- Available tools (ai-secretary MCP + CLI commands)
- Scheduling responsibilities (reports, maintenance)
- Communication style (concise, actionable, research-aware)
- What to do on startup (register cron jobs, check vault state)

### Deliverable
Claude Code running as systemd service, reachable via Discord DM,
with auto-restart on failure and persistence across reboots.

---

## Phase 2: ai-secretary MCP Server

### Why MCP over CLI

| Aspect | CLI (Bash) | MCP Server |
|--------|-----------|------------|
| Speed | Subprocess spawn per call | In-process, instant |
| Structure | Parse text output | Typed JSON responses |
| Error handling | Exit codes + stderr | Structured errors |
| Discoverability | Claude must know commands | Tools auto-discovered |

### 2.1 MCP Server Design

File: `src/ai_secretary/mcp_server.py`

Using `mcp` Python SDK. Expose these tools:

**Vault Queries (read-only, fast)**
- `project_status(project_name?)` — phase, deadlines, paper counts, context age
- `project_list()` — all projects with summary
- `paper_search_vault(query, project?)` — search existing vault papers via qmd
- `reading_list_status()` — unchecked items, progress
- `questions(project)` — open research questions
- `dashboard()` — full project overview

**Report Generation (write, slower)**
- `generate_report(type: daily|weekly|monthly, no_ai?: bool)` — generate report
- `generate_period_report(start_date, end_date)` — custom date range report (NEW)
- `backfill_ai_insights(type, date?)` — backfill missing insights

**Maintenance**
- `memory_update(project?)` — refresh AI_Context.md
- `config_sync()` — auto-discover vault projects
- `profile_update(full?: bool)` — update interest profile

**Paper Search (external, slow)**
- `search_papers(project?, query?)` — web search for new papers
- `generate_reading_list()` — weekly curated reading list

**Analysis**
- `analyze(project?, deep?: bool)` — run analysis pipeline

**TickTick**
- `ticktick_status()` — overdue, due today, upcoming
- `ticktick_sync(direction?)` — bidirectional sync

### 2.2 MCP Config

File: `~/.namoo/mcp.json`
```json
{
  "mcpServers": {
    "namoo": {
      "command": "/home/yoo/anaconda3/envs/ai-secretary/bin/python",
      "args": ["-m", "ai_secretary.mcp_server"],
      "env": {
        "VAULT_PATH": "/home/yoo/obsidian/Study"
      }
    }
  }
}
```

### 2.3 Period Report (New Feature)

New function in `reports.py`: `generate_period_report(cfg, reader, start, end)`
- Aggregates data across an arbitrary date range
- Includes: vault activity, TickTick completions, papers read, analyses run
- AI synthesis of the period's progress
- Triggered via Discord: "give me a summary of last 2 weeks"

### Deliverable
MCP server exposing all ai-secretary functions as structured tools.
Claude can call them directly without shelling out.

---

## Phase 3: Scheduling

### 3.1 Startup Hook — Register Cron Jobs

The system prompt (`~/.namoo/system.md`) instructs Claude to register cron jobs
on every session start. Since CronCreate tasks are session-scoped (die on restart,
3-day expiry), we need to re-register them each time.

System prompt section:
```
## On Startup
When you start a new session, immediately register these scheduled tasks:

1. Daily report: `CronCreate("3 8 * * *", "Generate the daily report using
   the namoo MCP generate_report tool with type=daily. Send a summary to
   Discord.")`
2. Weekly report + maintenance (Sundays 11pm): `CronCreate("3 23 * * 0", "...")`
3. Monthly report (1st of month 8am): `CronCreate("3 8 1 * *", "...")`
4. Cron refresh (every 2 days): `CronCreate("0 12 */2 * *", "Re-register all
   scheduled tasks to prevent 3-day expiry.")`
```

### 3.2 Cron Refresh Loop

Since Claude Code crons expire after 3 days, schedule a meta-cron that
re-registers all jobs every 2 days. The system prompt includes the full
list of jobs to register.

### 3.3 Old Cron Scripts (Kept as Fallback)

Old scripts in `~/.ai-secretary/scripts/` and crontab entries remain active.
They run independently and serve as a safety net:
- If Namoo's session dies and systemd hasn't restarted it yet, cron still fires.
- If Discord channels feature is discontinued, cron continues working.
- No conflict: both can generate the same report (idempotent — same filename).

### 3.4 On-Demand Period Reports

User via Discord: "summarize my research from March 1 to March 15"
Claude calls: `namoo.generate_period_report(start="2026-03-01", end="2026-03-15")`
Sends formatted summary back via Discord.

### Deliverable
Self-managing schedule that survives restarts via systemd + startup hook.

---

## Phase 4: Memory & Context

### 4.1 Claude Code Memory (cross-session)

Already available at `~/.claude/projects/`. Use for:
- User preferences, research interests, communication style
- Project meta-knowledge not in vault (e.g., "user is focusing on X this month")
- Feedback on report quality, preferred formats

### 4.2 Vault as Source of Truth

- `AI_Context.md` per project — refreshed by `memory_update`
- `Project Tracker.md` — researcher-maintained status
- `ArXiv_Digest/`, `AI_Analysis/` — generated artifacts
- Reports in `1. Report/` — historical record

Claude reads vault directly (Read tool) for current state.
No need to duplicate vault data in memory.

### 4.3 Conversation Context

Within a session, Claude maintains full conversation history.
Across restarts, the system prompt + vault state + Claude memory
reconstruct enough context to be useful.

For important ongoing context (e.g., "I'm preparing for conference X deadline"),
save to Claude memory so it persists across restarts.

### Deliverable
Layered memory: Claude memory (persistent prefs) + vault (project state) +
session context (conversation history).

---

## Phase 5: Polish & Advanced Features

### 5.1 Permission Relay via Discord
The Discord channel plugin already supports permission relay.
Instead of `--dangerously-skip-permissions`, use permission relay
so the user can approve/deny tool use from Discord.

Evaluate after Phase 1: if the volume of permission prompts is manageable,
switch from `--dangerously-skip-permissions` to relay mode.

### 5.2 Proactive Notifications
System prompt instructs Claude to check and alert via Discord:
- Deadline approaching (< 7 days)
- Report generation failed
- Unusual vault state (stale contexts, unread paper backlog)

These are triggered by the scheduled cron checks, not polling.

### 5.3 SSH Deep Sessions
For complex work (deep analysis, extended research chat):
```bash
ssh yoo@machine
claude --resume  # or start new session in project dir
```
The daemon continues running in parallel. No conflict since
Claude Code sessions are independent.

### 5.4 Graceful Degradation
- If Discord is down: session continues, crons still fire, reports still generate
- If vault mount is down: Claude detects and alerts (rclone mount check in startup)
- If Claude API has issues: systemd restarts after 30s, crons re-register

### 5.5 Health Check
Add a simple health check cron (every 6 hours):
- Verify vault is mounted
- Verify Discord connection is alive
- Report status via Discord

---

## Implementation Order

```
Phase 1 (Foundation)     ~1 session
  1.1 Discord bot setup
  1.2 Plugin install + pairing
  1.3 Test interactive
  1.4 systemd service
  1.5 System prompt

Phase 2 (MCP Server)     ~2 sessions
  2.1 MCP server skeleton
  2.2 Vault query tools
  2.3 Report generation tools
  2.4 Period report feature

Phase 3 (Scheduling)     ~1 session
  3.1 Startup cron registration
  3.2 Cron refresh loop
  3.3 Transition from old crons

Phase 4 (Memory)          ~0.5 session (mostly config)
  4.1 Memory strategy in system prompt
  4.2 Test cross-restart context

Phase 5 (Polish)          ongoing
  5.1 Permission relay evaluation
  5.2 Proactive notifications
  5.3 Health checks
```

## Decisions (2026-03-22)

1. **Permission model**: Start with `--dangerously-skip-permissions` for reliability.
   Evaluate permission relay via Discord once the daemon is stable.
2. **MCP first**: Build MCP server before going live. CLI fallback for edge cases.
3. **Keep old cron scripts**: Old `~/.ai-secretary/scripts/` and crontab entries
   stay as fallback. If Claude channels feature is discontinued, revert to cron.

## Built Artifacts

- `src/ai_secretary/mcp_server.py` — 14 MCP tools (FastMCP, stdio transport)
- `~/.namoo/system.md` — Namoo system prompt (identity, vault structure, scheduling)
- `~/.namoo/mcp.json` — MCP config pointing to the Python server
- `~/.config/systemd/user/namoo.service` — systemd user service

## Remaining Open Questions

1. **Session-scoped cron 3-day expiry**: The refresh loop handles this, but is there
   a better pattern? Could also use a lightweight external cron that sends a
   "re-register your jobs" message via Discord as a belt-and-suspenders approach.

2. **Cost/subscription**: Claude Code with channels requires claude.ai login
   (Pro/Max subscription). Confirm this covers always-on usage without per-token
   costs beyond subscription.

3. **Channels research preview**: Currently in research preview — API may change.
   Monitor for stability before fully decommissioning old cron scripts.

5. **MCP server vs CLI**: Build MCP server from scratch (Phase 2) or start with
   CLI-only (simpler) and add MCP later? CLI works today with zero new code.
