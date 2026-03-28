# AI Secretary (namoo-ai)

An AI research secretary that lives inside your Obsidian vault. It reads your projects, tracks your papers, monitors your focus time, and writes daily/weekly/monthly reports with AI-powered insights.

**Two ways to use it:**

- **CLI** (`namoo-ai`) — run commands yourself from the terminal
- **Daemon** (Namoo) — an always-on Claude Code session in tmux that runs on a schedule and talks to you over Discord

Both are optional and independent. Start with the CLI; add the daemon later if you want automation.

## What It Does

```
You write research in Obsidian
        |
        v
namoo-ai reads your vault (projects, papers, reflections, reading lists)
        |
        +---> Daily report    — calendar, deadlines, tasks, AI priorities
        +---> Weekly report   — focus time, productivity analysis, advisor feedback
        +---> Monthly report  — strategic assessment, goals, research growth
        +---> Paper search    — ArXiv + Scholar, relevance scoring, summaries
        +---> Idea pipeline   — create, develop (adversarial chat), promote to project
        +---> Research chat   — Socratic dialogue about your project
```

## Minimal Setup (get your first report in 5 minutes)

```bash
# 1. Install
conda create -n ai-secretary python=3.11 -y
conda activate ai-secretary
git clone <repo-url> AI-secretary && cd AI-secretary
pip install -e .

# 2. Configure
namoo-ai init                    # asks for your Obsidian vault path, creates config/config.yaml

# 3. Add at least one API key
mkdir -p .env
cat > .env/secrets.yaml << 'EOF'
api_keys:
  gemini: "your-gemini-key"      # free at https://aistudio.google.com/apikey
EOF

# 4. Generate a report
namoo-ai report daily --no-ai    # works without Claude Code installed
```

That's it. You now have a daily report in `<vault>/1. Report/1.Daily/`. Open it in Obsidian.

### What `--no-ai` means

Reports have two layers: **data** (deadlines, tasks, papers) and **AI insights** (priorities, risk analysis, advisor feedback). The `--no-ai` flag skips the AI layer, which requires Claude Code CLI. Remove it once you have `claude` installed.

## Progressive Setup

Each integration adds more data to your reports. Set them up in any order.

### 1. Claude Code (AI insights in reports)

```bash
# Install: https://docs.anthropic.com/en/docs/claude-code
claude --version

# Now reports include AI-generated insights:
namoo-ai report daily            # without --no-ai
```

### 2. Google Calendar (daily schedule in reports)

```bash
npm install -g @nicholasgasior/gws
gws auth setup                   # one-time OAuth flow
```

Daily reports will now include today's events and free time slots.

### 3. TickTick — Tasks (deadlines + reading list in reports)

Register an app at the [TickTick Developer Portal](https://developer.ticktick.com/manage) to get a client ID and secret, then:

```bash
namoo-ai ticktick setup          # prompts for client_id + client_secret, opens browser for OAuth
```

Reports will now include overdue tasks, due-today tasks, and high-priority items.

Sync your Obsidian reading list with TickTick tasks:

```bash
namoo-ai ticktick sync
```

### 4. TickTick — Focus Time (pomodoro stats in weekly/monthly reports)

TickTick's official API does not expose focus/pomodoro data. This project uses TickTick's internal web API (the same endpoints their web app calls), which requires your login credentials.

Add `username` and `password` to `.env/ticktick.json` (created by step 3):

```json
{
  "client_id": "...",
  "client_secret": "...",
  "access_token": "...",
  "username": "your-ticktick-email",
  "password": "your-ticktick-password"
}
```

Weekly and monthly reports will now include focus time breakdowns by day, project, tag, and task.

> **Note**: The internal API is undocumented and could break if TickTick changes it. Session tokens are cached in `.env/ticktick_v2_session.json` (24h TTL).

### 5. Ollama (local LLM for behavioral insights)

```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama pull gemma3                # or any model
```

Weekly/monthly reports will include behavioral insights from activity log analysis.

### 6. Optional tools

| Tool | Purpose | Install |
|------|---------|---------|
| [qmd](https://github.com/qmdnls/qmd) | Semantic vault search (used in analyze, chat, MCP) | `npm install -g qmd` |

## Setup Checklist

After setup, your `.env/` directory (gitignored) should contain:

| File | Created by | Required for |
|------|-----------|--------------|
| `secrets.yaml` | You (manual) | All LLM features |
| `ticktick.json` | `namoo-ai ticktick setup` + manual edit | Task integration + focus time |
| `ticktick_v2_session.json` | Auto-generated | Focus time (cached session, 24h TTL) |
| `focus_cache/` | Auto-generated | Cached focus data (6h TTL) |

Verify everything:

```bash
namoo-ai config show             # check API keys, projects, roles
```

## CLI Commands

```bash
# Reports
namoo-ai report daily            # morning briefing
namoo-ai report weekly           # end-of-week retrospective
namoo-ai report monthly          # monthly progress + strategy
namoo-ai report reading-list     # generate weekly reading list

# Research
namoo-ai analyze -p "Project"    # 8-step analysis pipeline
namoo-ai analyze -p "Project" --deep --mode stress-test  # 12-step deep analysis
namoo-ai chat -p "Project"       # interactive research chat
namoo-ai chat -p "Project" --deep        # adversarial Socratic mode
namoo-ai chat -p "Project" --evaluate    # dual-AI mode (answer + critique)

# Papers
namoo-ai papers search -p "Project"      # search ArXiv + Scholar
namoo-ai papers reference -p "Project"   # Claude-powered literature survey

# Ideas
namoo-ai idea new                # create a new research idea
namoo-ai idea develop "Idea"     # adversarial development chat
namoo-ai idea promote "Idea"     # promote to project (auto keywords + papers + context)

# Tasks
namoo-ai ticktick setup          # one-time OAuth setup
namoo-ai ticktick sync           # bidirectional sync with reading list

# Maintenance
namoo-ai memory update           # update AI memory context
namoo-ai profile update          # update interest profile from reading history
namoo-ai dashboard               # rich terminal overview of all projects
namoo-ai config sync             # auto-discover projects from vault folders
```

## What Each Report Uses

Reports pull data from multiple sources. Missing integrations are silently skipped — you always get a report, just with less data.

| Data source | Daily | Weekly | Monthly | Setup needed |
|-------------|:-----:|:------:|:-------:|-------------|
| Vault projects (phase, deadlines, papers) | x | x | x | `namoo-ai init` |
| TickTick tasks (overdue, due today, open) | x | x | x | `namoo-ai ticktick setup` |
| TickTick focus time (heatmap, distribution) | | x | x | username/password in ticktick.json |
| Google Calendar (events, free slots) | x | x | | `gws auth setup` |
| Vault reading list | x | x | x | `namoo-ai report reading-list` |
| Vault reflections (yesterday/this week/month) | x | x | x | Write in the Reflection section of reports |
| Project file changes | | x | x | Just use your vault |
| Claude CLI (AI insights, advisor feedback) | x | x | x | Install Claude Code |
| Activity logs (behavioral/growth insights) | | x | x | Ollama (optional) |

## Namoo Daemon (Always-On Secretary)

The daemon is a persistent Claude Code session that runs in tmux, generates reports on a schedule, and sends summaries to Discord. Skip this section if you only want the CLI.

### Prerequisites

- Everything from [Progressive Setup](#progressive-setup) that you want in automated reports
- [tmux](https://github.com/tmux/tmux) installed
- A Discord bot (for notifications)

### Setup

**1. Create a Discord bot**

- Go to [Discord Developer Portal](https://discord.com/developers/applications)
- Create an application, add a bot, copy the token
- Invite the bot to your server with message permissions
- In Claude Code, run the `/discord:configure` skill to save the token
- Run `/discord:access` to approve your channel

**2. Configure the MCP server**

Edit `.claude/skills/namoo/mcp.json` — update paths to match your conda env:

```json
{
  "mcpServers": {
    "namoo": {
      "command": "/path/to/conda/envs/ai-secretary/bin/python",
      "args": ["-m", "ai_secretary.mcp_server"],
      "env": {
        "PYTHONPATH": "/path/to/AI-secretary/src"
      }
    }
  }
}
```

**3. Update start.sh paths**

Edit `.claude/skills/namoo/start.sh` — update `CLAUDE`, `PROJECT`, and the `PATH` export to include your conda env and nvm (if using `gws`/`qmd`).

**4. Start**

```bash
bash .claude/skills/namoo/start.sh
```

### Scheduled Tasks

Registered automatically on startup (defined in `.claude/skills/namoo/scheduling.md`):

| Task | Schedule | What it does |
|------|----------|-------------|
| Daily Report | 8:03 AM daily | Generate report + send Discord summary |
| Weekly Report | 11:03 PM Sundays | Weekly retrospective + reading list + memory update |
| Monthly Report | 9:00 PM last day of month | Monthly progress + strategy |
| Health Check | Every 6 hours | Verify vault is mounted, check cron registrations |
| Cron Refresh | Noon every 2 days | Re-register tasks before 7-day auto-expiry |

Each report task also runs proactive alerts: deadline warnings, overdue tasks, missing reflections.

### Managing the Daemon

```bash
tmux list-sessions | grep namoo  # check if running
tmux attach -t namoo             # attach (Ctrl+B, D to detach)
bash .claude/skills/namoo/start.sh  # restart
tmux kill-session -t namoo       # stop
```

## Configuration

Two config files, merged at runtime:

| File | Tracked | Contents |
|------|---------|----------|
| `config/config.yaml` | Yes | Vault path, LLM roles/models, ArXiv settings, projects, interests |
| `.env/secrets.yaml` | No (gitignored) | API keys only |

Environment variables `GEMINI_API_KEY` and `OPENAI_API_KEY` work as fallback for API keys.

See `config.example.yaml` for a full annotated reference.

### LLM Roles

Six roles route tasks to different models. Each role specifies a provider (`gemini`, `openai`, `ollama`), model, persona file (in `config/personas/`), and temperature:

| Role | Used for |
|------|----------|
| `searcher` | Paper relevance scoring |
| `summarizer` | Paper summarization |
| `connector` | Finding connections between papers |
| `thinker` | Deep analysis, idea development |
| `evaluator` | Adversarial critique, verification |
| `context_builder` | AI context file generation |

### Projects and Interests

Projects and interests in `config/config.yaml` drive paper search and reading list generation:

```yaml
projects:
  "My Project":
    main_keywords: ["keyword1", "keyword2"]
    extra_keywords: ["related term"]
    categories: [cs.CV, cs.AI]

interests:
  "Topic Name":
    main_keywords: ["topic keyword"]
    extra_keywords: ["related"]
    categories: [cs.LG]
```

Auto-discover from vault: `namoo-ai config sync`

## Vault Structure

The vault structure below is expected inside your Obsidian vault. Create the folders manually or let `namoo-ai` create them as needed (report directories are auto-created on first report).

```
Study/
  Project/
    <ProjectName>/
      0. Idea.md                    # core idea description
      1. AI_Context.md              # AI-maintained project context
      2. Project Tracker.md         # phase, deadlines, target conference
      3. Reference.md               # literature survey
      4. Questions.md               # open research questions
      5. TODO.md                    # task list
      Progression/                  # daily progress notes
      Reference/                    # paper PDFs
      ArXiv_Digest/                 # search results
      AI_Analysis/                  # analysis reports
      AI_Discussion/                # chat transcripts
    idea/
      potential/                    # raw idea notes
      <InterestName>/               # interest-based paper collections
  1. Report/
    1.Daily/                        # daily morning briefings
    2.Weekly/                       # weekly retrospectives
    3.Monthly/                      # monthly progress reports
    Reading_List/                   # weekly curated reading lists
  Annotations/
    <Topic>/<Paper>.md              # paper summaries
  Agent/
    interest_profile.md             # auto-generated interest profile
```

## MCP Server

The MCP server exposes vault operations as tools for Claude Code (or any MCP client):

```bash
namoo-mcp                         # run standalone
claude --mcp-config .claude/skills/namoo/mcp.json  # or via Claude Code
```

18 tools available — see `Doc/mcp-tools.md` for the full reference.

## Project Structure

```
src/ai_secretary/
  cli.py              # Click CLI entry point
  config.py            # config loading (config.yaml + secrets.yaml)
  mcp_server.py        # MCP server (18 tools)
  reports.py           # report generation (daily/weekly/monthly)
  ticktick.py          # TickTick OAuth + internal API
  interests.py         # interest profile management
  calendar.py          # Google Calendar via gws CLI
  vault/               # vault I/O: models, reader, writer, obsidian CLI
  llm/                 # LLM backends: router, gemini, openai, ollama
  arxiv/               # ArXiv search
  scholar/             # Google Scholar search
  analysis/            # analysis pipeline: summarizer, connections, idea analyzer
  memory/              # AI context management
  chat/                # interactive chat: backends, context, passthrough, evaluate

.claude/skills/namoo/  # Namoo daemon skill (SKILL.md, scheduling, workflows, MCP config)
config/                # project config, personas, interest profile
.env/                  # secrets, TickTick tokens, cache, logs (gitignored)
Doc/                   # architecture, API reference, CLI reference, MCP tools docs
```

## Tests

```bash
pip install -e ".[dev]"
python -m pytest tests/ -v
```

## Documentation

| File | Contents |
|------|----------|
| `Doc/architecture.md` | System architecture, module map, design patterns |
| `Doc/api-reference.md` | All functions/classes by module with signatures |
| `Doc/cli-reference.md` | Every CLI command with options |
| `Doc/mcp-tools.md` | All 18 MCP server tools with arguments |
| `Doc/vault-structure.md` | Obsidian vault layout, frontmatter formats |
| `Doc/namoo.md` | Namoo daemon: architecture, skill structure, Discord workflows, scheduling |
