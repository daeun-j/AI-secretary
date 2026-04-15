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
        +---> Behavioral profile — cross-source user model (focus, calendar, tasks, reading)
```

## LLM Compatibility

This project uses a three-tier LLM architecture. Each tier is independent — you can mix and match.

### Tier 1 — CLI layer (daemon, orchestration, analysis)

Used for the Namoo daemon, report AI sections, and `namoo-ai chat`. Always Claude Code (daemon relies on Claude Code skills, MCP, and Discord plugin). Configurable via `report_backend` in `config/config.yaml` for CLI-only report use.

### Tier 2 — Local LLM (paper search, summarization, formatting roles)

Runs locally via Ollama. Default model: **Gemma 4 26B MoE** (`gemma4:26b`). Used for: `searcher`, `summarizer`, `connector`, `context_builder` roles.

| GPU memory | Recommended model | Notes |
|------------|-------------------|-------|
| 20GB+ (e.g. RTX 4090) | `gemma4:26b` | Default, best quality |
| 8GB+ | `gemma4:e4b` | 4.5B effective parameters, ~5GB |
| 4–6GB | `gemma4:e2b` | 2.3B effective parameters, ~3GB |
| No GPU | Use Gemini Flash for Ollama roles | Set `provider: gemini`, `model: gemini-2.0-flash` in config |

**No GPU at all?** You can use Gemini Flash (free tier) for all Tier 2 roles by setting `provider: gemini` for `searcher`, `summarizer`, `connector`, `context_builder` in `config/config.yaml`. Or use Claude Sonnet for everything (simplest, costs more tokens).

### Tier 3 — API LLM (analysis, critique roles)

Cloud API for `thinker` and `evaluator` roles (steps 1 & 3 of the 4-step analysis pipeline). Three providers supported:

| Provider | Models | API key required |
|----------|--------|-----------------|
| **Gemini** | gemini-2.5-pro, gemini-2.0-flash, etc. | Yes (`secrets.yaml` or `GEMINI_API_KEY`) |
| **OpenAI** | gpt-4o, gpt-4o-mini, etc. | Yes (`secrets.yaml` or `OPENAI_API_KEY`) |
| **Ollama** | Any local model | No (runs locally) |

### Summary

| Feature | Gemini API | OpenAI API | Ollama (local) | Claude CLI |
|---------|:----------:|:----------:|:--------------:|:----------:|
| Paper search & scoring (Tier 2) | ✓ (fallback) | ✓ (fallback) | ✓ (default) | |
| Paper summarization (Tier 2) | ✓ (fallback) | ✓ (fallback) | ✓ (default) | |
| Analysis pipeline — thinker/evaluator (Tier 3) | ✓ | ✓ | ✓ | |
| Report AI insights | | | | ✓ |
| Interactive chat | | | | ✓ |
| Namoo daemon | | | | ✓ (only) |

Reports still work without any CLI tool — you just won't get the AI insight sections (use `--no-ai`).

## Setup

**Using an AI agent?** Follow the [AI Agent Setup Guide](ai_autosetup_guide.md) — it walks any AI assistant (Claude, ChatGPT, Codex) through interactive setup with decision points for your preferences.

**Setting up manually?** Continue below.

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

# 4. Set up your research profile (optional)
namoo-ai profile setup            # interactive questionnaire for personalized advice

# 5. Generate a report
namoo-ai report daily --no-ai    # works without Claude Code installed
```

That's it. You now have a daily report in `<vault>/1. Report/1.Daily/`. Open it in Obsidian.

### What `--no-ai` means

Reports have two layers: **data** (deadlines, tasks, papers) and **AI insights** (priorities, risk analysis, advisor feedback). The `--no-ai` flag skips the AI layer, which requires a CLI tool (Claude Code, Codex CLI, or Gemini CLI). Remove it once you have one installed.

## Progressive Setup

Each integration adds more data to your reports. Set them up in any order.

### 1. CLI tool for AI insights in reports

Install **one** of these CLI tools:

| CLI tool | Install |
|----------|---------|
| Claude Code (`claude`) | [docs.anthropic.com](https://docs.anthropic.com/en/docs/claude-code) |
| Codex CLI (`codex`) | `npm install -g @openai/codex` |
| Gemini CLI (`gemini`) | `npm install -g @google/gemini-cli` |

Then set it in `config/config.yaml` (defaults to `claude`):

```yaml
chat:
  report_backend: claude   # or "codex" or "gemini"
```

Now reports include AI-generated insights:

```bash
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
ollama pull gemma4:26b            # default (RTX 4090 / 20GB+ GPU)
# ollama pull gemma4:e4b          # 8GB+ GPU (~5GB)
# ollama pull gemma4:e2b          # 4-6GB GPU (~3GB)
```

Enable GGUF optimizations for better performance:

```bash
# Add to ~/.bashrc or your shell profile
export OLLAMA_FLASH_ATTENTION=1
export OLLAMA_KV_CACHE_TYPE=q8_0
```

No GPU? Set `provider: gemini` and `model: gemini-2.0-flash` for the four Ollama roles (`searcher`, `summarizer`, `connector`, `context_builder`) in `config/config.yaml`.

Weekly/monthly reports will include behavioral insights from activity log analysis.

### 6. Research profile (personalized advice)

Set up your research profile so Namoo can give PhD-aware, personalized advice:

```bash
namoo-ai profile setup
```

The questionnaire asks about:
- PhD status (year, university, advisor, quals, expected graduation)
- Career goal (academia / industry)
- Research areas
- Publications (auto-fetched from Google Scholar if you provide your profile URL)
- Papers under review

This creates `Agent/research_status.md` in your vault, which Namoo uses alongside the behavioral and interest profiles to provide contextual research consulting — e.g., prioritizing projects with upcoming deadlines, suggesting next steps based on your publication pipeline.

### 7. Wiki (knowledge synthesis)

The Wiki is a persistent, compounding knowledge layer in your vault. It automatically extracts key concepts, methods, and entities from all your notes and creates interlinked wiki pages — so accumulated knowledge is pre-compiled, not re-derived on every query.

```bash
namoo-ai wiki generate         # first run (~20 min, uses Claude CLI)
```

This scans all `.md` files in your vault, extracts topics in parallel (5 Claude CLI workers), deduplicates them, and synthesizes a wiki page for each. Pages go into `<vault>/Wiki/` with subdirectories: `concepts/`, `methods/`, `entities/`, `syntheses/`.

After the initial generation, subsequent runs only process changed files:

```bash
namoo-ai wiki generate         # incremental (only new/modified files)
namoo-ai wiki generate --model gemma  # faster using local Gemma 4
namoo-ai wiki status           # check pages, pending changes
namoo-ai wiki lint             # health check: orphans, stale pages, broken links
namoo-ai wiki list             # list all wiki pages
```

The wiki integrates with the rest of the system:
- **AI_Context generation** reads wiki pages for cross-project synthesis
- **Weekly lint** runs automatically via the Namoo daemon scheduled tasks
- **Namoo (Discord)** can create/update wiki pages via MCP tools: `wiki_write`, `wiki_search`, `wiki_lint`

> Inspired by [Karpathy's LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) pattern — the LLM builds and maintains the wiki; you curate sources and ask questions.

### 8. Profile Lifecycle

Four profile files live in your vault at `Agent/`. They power personalized advice, chat context, and proactive behavior.

| Profile | What it contains | How it's created | How it's updated |
|---------|-----------------|------------------|------------------|
| `research_status.md` | PhD status, publications, career goal | `namoo-ai profile setup` (interactive) | Re-run `profile setup` when things change |
| `research_direction.md` | Research lens, philosophical framing, strategy | You write it manually | You edit it when your direction evolves |
| `interest_profile.md` | Reading patterns, topic preferences, literature gaps | `namoo-ai profile update` (needs papers in vault) | Auto-updated weekly (daemon) or `namoo-ai profile update` |
| `behavioral_profile.md` | Work patterns, strengths, weaknesses, coaching triggers | Auto-generated after enough activity | Auto-updated weekly, rebuilt monthly |

**Recommended order for new users:**

```
Day 1:  namoo-ai init → creates config
        namoo-ai profile setup → creates research_status.md
        (optionally write research_direction.md yourself)

Week 1: Use the system — search papers, chat, generate reports
        namoo-ai profile update → creates interest_profile.md
        (needs ~5 papers in vault to be meaningful)

Week 2+: behavioral_profile.md auto-generates from activity logs
         (needs ~5 days of logged interactions)
```

**Automatic management (with daemon):**

If you run the Namoo daemon, profiles are managed automatically:

| Schedule | What happens |
|----------|-------------|
| Every weekly report (Sunday) | `interest_profile.md` incremental update (Claude CLI), `behavioral_profile.md` incremental update (Gemma) |
| Every monthly report (last day) | `behavioral_profile.md` full rebuild (Claude-directed Gemma pre-digest) |
| Health check (every 6 hours) | Alerts if profiles are missing or stale (>14 days), auto-triggers update |

**Manual management (CLI only, no daemon):**

If you don't use the daemon, update profiles yourself:

```bash
namoo-ai profile update          # update interest profile from reading history
namoo-ai profile update --full   # full rebuild (instead of incremental)
namoo-ai behavior update         # incremental behavioral profile update (7-day window)
namoo-ai behavior update --full  # full rebuild (30-day window, uses Claude CLI)
namoo-ai profile setup           # re-run research status questionnaire
```

All profiles are loaded into chat context (`namoo-ai chat -p Project`) at session start. The daemon also uses them for proactive interventions and response personalization.

### 8. Optional tools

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

Your research profile is stored in your vault at `Agent/research_status.md`. Create it with `namoo-ai profile setup`.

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
namoo-ai analyze -p "Project"    # 4-step multi-model analysis pipeline
namoo-ai analyze -p "Project" --mode stress-test  # stress-test mode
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
namoo-ai profile setup           # interactive research profile questionnaire
namoo-ai dashboard               # rich terminal overview of all projects
namoo-ai config sync             # auto-discover projects from vault folders
```

## What Each Report Uses

Reports pull data from multiple sources. Missing integrations are silently skipped — you always get a report, just with less data.

| Data source | Daily | Weekly | Monthly | Setup needed |
|-------------|:-----:|:------:|:-------:|-------------|
| Vault projects (phase, deadlines, papers) | ✓ | ✓ | ✓ | `namoo-ai init` |
| TickTick tasks (overdue, due today, open) | ✓ | ✓ | ✓ | `namoo-ai ticktick setup` |
| TickTick focus time (heatmap, distribution) | | ✓ | ✓ | username/password in ticktick.json |
| Google Calendar (events, free slots) | ✓ | ✓ | | `gws auth setup` |
| Vault reading list | ✓ | ✓ | ✓ | `namoo-ai report reading-list` |
| Vault reflections (yesterday/this week/month) | ✓ | ✓ | ✓ | Write in the Reflection section of reports |
| Project file changes | | ✓ | ✓ | Just use your vault |
| CLI backend (AI insights, advisor feedback) | ✓ | ✓ | ✓ | Claude Code, Codex CLI, or Gemini CLI |
| Activity logs (behavioral insights) | | ✓ | ✓ | Ollama (optional) |
| Behavioral profile (cross-source user model) | ✓ | ✓ | ✓ | Auto-generated from all sources |

The **behavioral profile** (`Agent/behavioral_profile.md` in your vault) is a persistent, cross-referenced model of the user's work patterns, strengths, weaknesses, and preferences. It synthesizes data from activity logs, TickTick focus time, Google Calendar, TickTick tasks, and vault reading history. Reports and the Namoo daemon both use it. Updated incrementally on weekly reports, fully rebuilt on monthly reports using a Claude-directed Gemma pre-digest: Claude generates a focus prompt → Gemma digests each older week → Claude synthesizes with current week raw + structured data.

## Namoo Daemon (Always-On Secretary)

The daemon is a persistent Claude Code session that runs in tmux, generates reports on a schedule, and sends you summaries via your chosen messaging platform. Skip this section if you only want the CLI.

### Prerequisites

- Everything from [Progressive Setup](#progressive-setup) that you want in automated reports
- [tmux](https://github.com/tmux/tmux) installed
- A messaging channel (see below)

### Choose a Communication Channel

The daemon uses Claude Code's `--channels` feature. Three platforms are officially supported:

| Channel | Platform | Best for | Requirements |
|---------|----------|----------|-------------|
| **Discord** | Cross-platform (web, mobile, desktop) | Linux servers, shared workspaces | Bot token + server |
| **iMessage** | Apple only (Mac/iPhone/iPad) | macOS users who want zero-config messaging | macOS with Messages.app |
| **Telegram** | Cross-platform (mobile, desktop) | Mobile-first users | Bot token via BotFather |

### Setup

**1. Set up your chosen channel**

<details>
<summary><b>Option A: Discord</b> (recommended for Linux)</summary>

1. Go to [Discord Developer Portal](https://discord.com/developers/applications)
2. Create an application, add a bot, copy the token
3. Invite the bot to your server with message permissions
4. In Claude Code, run the `/discord:configure` skill to save the token
5. Run `/discord:access` to approve your channel

</details>

<details>
<summary><b>Option B: iMessage</b> (macOS only)</summary>

1. Ensure Messages.app is signed in with your Apple ID on the Mac running the daemon
2. In Claude Code, the iMessage plugin auto-discovers your account — no token needed
3. Send a message to the daemon's Apple ID to start communicating

**Note:** Requires macOS. Won't work on Linux servers.

</details>

<details>
<summary><b>Option C: Telegram</b></summary>

1. Message [@BotFather](https://t.me/botfather) on Telegram to create a bot
2. Copy the bot token
3. In Claude Code, configure the Telegram plugin with your token
4. Start a chat with your bot on Telegram

</details>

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
bash .claude/skills/namoo/start.sh              # default: Discord
bash .claude/skills/namoo/start.sh imessage      # use iMessage (macOS only)
bash .claude/skills/namoo/start.sh telegram      # use Telegram
```

### Scheduled Tasks

Registered automatically on startup (defined in `.claude/skills/namoo/scheduling.md`):

| Task | Schedule | What it does |
|------|----------|-------------|
| Daily Report | 8:03 AM daily | Generate report + send Discord summary |
| Weekly Report | 11:03 PM Sundays | Weekly retrospective + reading list + memory update |
| Monthly Report | 9:00 PM last day of month | Monthly progress + strategy + behavioral profile rebuild |
| Health Check | Every 6 hours | 9-point self-healing check: vault mount, reports, logs, Ollama/Gemma, profiles; alerts Discord on degraded/unhealthy |
| Cron Refresh | Noon every 2 days | Re-register tasks before 7-day auto-expiry |

Each report task also runs proactive alerts: deadline warnings, overdue tasks, missing reflections.

### Proactive Behavior

Beyond scheduled tasks, Namoo acts as a proactive secretary — cross-referencing multiple data sources to detect situations that warrant intervention:

| Signal | Sources | Example |
|--------|---------|---------|
| Meeting overload | Calendar + Focus time | "You have 14 meetings this week. Deep work dropped to 2h/day." |
| Writing drought | Vault + Focus time | "4 papers read, 0 notes written this session." |
| Advisor prep gap | Calendar + Vault | "Advisor meeting in 24h but no recent updates to that project." |
| Task pile-up | TickTick tasks + Focus time | "5 overdue tasks. Want to triage?" |

Proactive behavior rules are stored in `Agent/behavioral_profile.md` in your vault and refined automatically as Namoo learns what interventions are useful.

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
| `config/config.yaml` | No (gitignored) | Vault path, LLM roles/models, ArXiv settings, projects, interests |
| `config/config.example.yaml` | Yes | Annotated template — copy to `config.yaml` and customize |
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
    behavioral_profile.md           # auto-generated behavioral profile (source of truth)
    interest_profile.md             # auto-generated interest profile (source of truth)
    research_status.md              # research profile — created by `namoo-ai profile setup`
    research_direction.md           # long-term research direction notes
  99. Logs/
    raw/
      YYYY-MM-DD.md                 # daily activity logs (Obsidian markdown, wikilinks, tags)
    summary/
      <week>.md                     # weekly digests (generated during monthly profile rebuild)
  Template/
    Paper Reference.md              # template for paper annotation notes
    Activity Log.md                 # template for daily activity log entries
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
  health.py            # health check system (9 checks, self-healing, Discord alerts)
  vault/               # vault I/O: models, reader, writer, obsidian CLI
  llm/                 # LLM backends: router, gemini, openai, ollama
  arxiv/               # ArXiv search
  scholar/             # Google Scholar search
  analysis/            # analysis pipeline: summarizer, connections, idea analyzer
  memory/              # AI context management
  chat/                # interactive chat: backends, context, passthrough, evaluate

.claude/skills/namoo/  # Namoo daemon skill (SKILL.md, scheduling, workflows, MCP config)
config/                # project config (config.yaml), personas; profiles live in vault Agent/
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
# AI-secretary
