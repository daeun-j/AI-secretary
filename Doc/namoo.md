# Namoo — AI Research Secretary

Namoo is an always-on AI research secretary that runs as a Claude Code daemon,
connected to Discord. It manages the Obsidian research vault, generates reports,
ingests papers, tracks tasks, and provides research assistance.

## Architecture

Namoo is implemented as a single Claude Code skill (`.claude/skills/namoo/`)
with an MCP server for vault operations. No custom daemon code — Claude Code
IS the daemon.

```
User (Discord) --> Claude Code (tmux) --> namoo skill + MCP server --> Obsidian vault
```

### Components

| Component | Location | Role |
|-----------|----------|------|
| Namoo skill | `.claude/skills/namoo/SKILL.md` | Identity, capabilities, decision framework |
| Supporting docs | `.claude/skills/namoo/*.md` | Vault structure, MCP tools, workflows, scheduling |
| MCP server | `src/ai_secretary/mcp_server.py` | Exposes CLI functions as structured tools |
| MCP config | `.claude/skills/namoo/mcp.json` | Server connection config |
| Launch script | `.claude/skills/namoo/start.sh` | Starts daemon in tmux session |
| Project config | `config/config.yaml` | Roles, projects, interests, arxiv settings |
| Personas | `config/personas/*.md` | LLM role persona prompts |
| Behavioral profile | `config/behavioral_profile.md` | Cross-source user model for personalization |
| Secrets | `.env/secrets.yaml` | API keys (gitignored) |

## Skill Structure

```
.claude/skills/namoo/
  SKILL.md              Main skill: identity, tool strategy, decision framework, proactive behavior
  vault-structure.md    Vault layout and project discovery
  mcp-tools.md          All 18 MCP tools with arguments
  workflows.md          Common interaction patterns
  scheduling.md         6 cron task definitions
  mcp.json              MCP server connection config
  start.sh              Daemon launch script
```

## Starting the Daemon

```bash
# Manual start
.claude/skills/namoo/start.sh

# Attach to the session
tmux attach -t namoo
```

The script starts Claude Code in a tmux session named "namoo", launched from
the project root so skills are auto-discovered. It connects the Discord channel
plugin and the namoo MCP server.

## How Namoo Decides What To Do

Namoo uses a 5-level decision framework:

| Level | Action | Example |
|-------|--------|---------|
| 0 | Direct answer (no tools) | "What is diffusion?" |
| 1 | Read vault files | "What's the status of DirectReassembly?" |
| 2 | Single MCP tool call | "Generate today's report" |
| 3 | Multi-step (tools + reads) | "Give me a full status update" |
| 4 | Autonomous workflow | "Find papers about X and summarize" |

### Tool Strategy

- **Read queries**: Use Read tool directly on vault files (fast)
- **Write operations**: Use MCP tools (reports, analysis, sync)
- **External APIs**: MCP tools for TickTick, paper search

## Discord Workflows

### Daily Use
- Ask "What should I work on today?" — reads reports + trackers
- Send arxiv links — auto-ingested, summarized, saved to vault
- Log reflections — "today I worked on X" -> saved to daily report
- Ask research questions — answers from vault context or general knowledge

### Paper Ingestion
1. User sends arxiv link (or any paper URL) in Discord
2. Namoo fetches the paper via WebFetch, reads and summarizes it directly
3. Writes the markdown file to the vault using the Write tool
4. Asks if user wants to save elsewhere too

### Reflection Logging
User sends "today I worked on X, read Y paper":
-> Namoo calls `log_reflection()` to append to daily report

## Behavioral Profile & Proactive Behavior

Namoo uses a persistent behavioral profile (`config/behavioral_profile.md`) to
personalize responses and proactively intervene when cross-source signals indicate
the user needs help.

### Data Sources

The behavioral profile synthesizes data from ALL available sources:

| Source | What It Provides | Function |
|--------|-----------------|----------|
| Activity logs | Interaction patterns, topics, channels | `read_activity()` |
| TickTick focus time | Deep work hours, consistency, per-project allocation | `get_focus_data()` |
| Google Calendar | Meeting load, fragmentation, scheduling patterns | `get_upcoming_events()` |
| TickTick tasks | Task velocity, overdue patterns, planning accuracy | `get_all_tasks()`, `get_overdue_tasks()`, `get_completed_tasks()` |
| Vault annotations | Reading velocity, topic focus, reading-to-writing ratio | `scan_recent_annotations()` |

### Profile Sections

| Section | Purpose |
|---------|---------|
| Work Patterns | When/how user works, cross-referenced with calendar |
| Research Style | Depth-first vs breadth-first, project switching patterns |
| Strengths | Consistently positive behaviors to reinforce |
| Weaknesses & Coaching Triggers | Honest weaknesses paired with intervention rules |
| Expertise Map | Expert/intermediate/learning topics — calibrates explanation depth |
| Communication Preferences | Preferred response style, detail level, explanation format |
| Timing Awareness | How behavior varies by time of day and day of week |
| Proactive Behavior Rules | When to intervene vs. stay passive, with thresholds |
| Active Habits | Recurring positive behaviors |

### Update Cycle

- **Weekly reports**: Incremental update (7-day window, Gemma 4/Ollama)
- **Monthly reports**: Claude-directed Gemma pre-digest → Claude CLI synthesis
  (Claude tells Gemma what to extract from each week, then rebuilds from focused digests)
- **Manual**: `namoo-ai behavior update` or MCP `behavioral_profile("update")`

The update strategy is incremental (ADD/BOOST/KEEP/DEMOTE) — like a gradient
update, not a full rewrite. New weaknesses require strong multi-source evidence.
Existing patterns are only demoted after 4+ weeks of zero evidence.

### Proactive Interventions

Namoo cross-references data sources to detect situations that warrant intervention:

| Signal | Cross-Reference | Intervention |
|--------|----------------|--------------|
| Meeting overload | Calendar (>3/day) + Focus (declining) | Suggest rescheduling |
| Writing drought | Vault (papers read) + Focus (project active) | Nudge to draft notes |
| Project neglect | Activity (0 interactions 5+ days) + Tasks (overdue) | Mention in status check |
| Advisor prep gap | Calendar (meeting in 48h) + Vault (no recent updates) | Offer progress summary |
| Task pile-up | Tasks (>5 overdue) + Focus (low) | Suggest triage |
| Deep work fragmentation | Calendar (back-to-back) + Focus (short sessions) | Identify best focus window |
| Reading-to-action gap | Vault (papers saved) + Tasks (none created) | Suggest task creation |

Intervention rules: be brief (1 sentence + 1 suggestion), be specific (cite numbers),
always offer a concrete action, respect "no" (don't repeat for 7 days).

## Scheduled Tasks

All managed via Claude Code CronCreate (re-registered every 2 days):

| Schedule | Task | Action |
|----------|------|--------|
| 8:03 AM daily | Daily report | Generate + Discord summary |
| 11:03 PM Sunday | Weekly maintenance | Report + reading list + memory update |
| 8:03 AM 1st | Monthly report | Generate + Discord summary |
| 9 PM daily | Evening alerts | Deadline warnings, overdue tasks |
| Noon / 2 days | Cron refresh | Re-register all tasks |
| Every 6 hours | Health check | Verify vault mount |

See `.claude/skills/namoo/scheduling.md` for full cron definitions.

## Configuration

### Project config (tracked in git)

```
config/
  config.yaml           Roles, projects, interests, arxiv, output settings
  personas/             LLM role persona prompts (6 files)
  interest_profile.md   Auto-generated research interest profile
  behavioral_profile.md  Auto-generated behavioral profile (cross-source user model)
  reading_tracker.json  Paper reading history
```

### Secrets (gitignored)

```
.env/
  secrets.yaml          API keys (gemini, openai)
  ticktick.json         TickTick OAuth config
  ticktick_v2_session.json  TickTick session tokens
  focus_cache/          TickTick focus time cache
  logs/                 Runtime logs
```

API keys are loaded from `.env/secrets.yaml` and merged with `config/config.yaml`
at runtime. Environment variables (`GEMINI_API_KEY`, `OPENAI_API_KEY`) also work
as fallback.

## MCP Tools

See `.claude/skills/namoo/mcp-tools.md` for the full reference of all 18 tools.

Categories:
- **Vault Queries** (read-only): project_list, project_status, dashboard, ticktick_status, reading_list_status, open_questions
- **Reports** (write): generate_report, backfill_report_ai, period_report
- **Maintenance** (write): memory_update, config_sync
- **TickTick** (external): ticktick_sync
- **Analysis**: use CLI `namoo-ai analyze -p <PROJECT>`, MCP has `generate_reading_list`
- **Search**: search_vault
- **Papers**: handled directly by Claude (WebFetch + Write), not via MCP
- **Reflection** (write): log_reflection

## Relationship to namoo-ai CLI

Namoo uses the `namoo-ai` CLI tool under the hood — the MCP server wraps CLI
functions. You can still use the CLI directly:

```bash
namoo-ai dashboard
namoo-ai report daily
namoo-ai analyze -p "Project Name"
```

The daemon adds Discord access, scheduling, and natural language routing on top.

## History

Namoo evolved through these stages:
1. **coordinator.md** (v1) — reactive CLI coordinator with `--system-prompt-file`
2. **~/.namoo/system.md** (v2) — always-on daemon with Discord + MCP
3. **`.claude/skills/namoo/`** (v3, current) — Claude Code skill with supporting files

Archived artifacts from v1/v2 are in `Archive/`.
