# AI Secretary (namoo-ai)

AI research secretary for Obsidian — automated reports, paper search, idea analysis, interactive research chat, and an always-on Discord-connected daemon.

## Prerequisites

- **Python 3.11+** (via Conda/Miniforge)
- **Obsidian vault** with the expected folder structure (see [Vault Structure](#vault-structure))
- **API keys** for at least one LLM provider:
  - [Gemini API key](https://aistudio.google.com/apikey) (free tier available)
  - [OpenAI API key](https://platform.openai.com/api-keys) (optional)
- **Claude Code** (`claude` CLI) — required for AI insights in reports and the Namoo daemon

### Optional Dependencies

| Tool | Purpose | Install |
|------|---------|---------|
| [Ollama](https://ollama.com) | Local LLM for searcher/summarizer/connector roles | `curl -fsSL https://ollama.com/install.sh \| sh` |
| [qmd](https://github.com/qmdnls/qmd) | Semantic vault search (used in analyze, chat, MCP) | `npm install -g qmd` |
| [gws](https://github.com/nicholasgasior/gws) | Google Calendar integration in daily reports | `npm install -g @nicholasgasior/gws` then `gws auth setup` |
| [TickTick](https://ticktick.com) | Task management + reading list sync | Built-in OAuth setup via `namoo-ai ticktick setup` |

## Installation

```bash
# 1. Create conda environment
conda create -n ai-secretary python=3.11 -y
conda activate ai-secretary

# 2. Clone and install
git clone <repo-url> AI-secretary
cd AI-secretary
pip install -e ".[dev]"

# 3. Interactive setup (creates config/config.yaml)
namoo-ai init

# 4. Add API keys
#    Edit .env/secrets.yaml (gitignored):
mkdir -p .env
cat > .env/secrets.yaml << 'EOF'
api_keys:
  gemini: "your-gemini-key"
  openai: "your-openai-key"   # optional
EOF
```

Verify installation:

```bash
namoo-ai --help
namoo-ai config show
```

## Configuration

Two config files, merged at runtime:

| File | Tracked | Contents |
|------|---------|----------|
| `config/config.yaml` | Yes | Vault path, LLM roles/models, ArXiv settings, projects, interests |
| `.env/secrets.yaml` | No (gitignored) | API keys only |

Environment variables `GEMINI_API_KEY` and `OPENAI_API_KEY` work as fallback for API keys.

See `config.example.yaml` for a full annotated reference.

### LLM Role Configuration

Six roles route tasks to different models. Each role specifies a provider (`gemini`, `openai`, `ollama`), model, persona file (in `config/personas/`), and temperature:

| Role | Used for |
|------|----------|
| `searcher` | Paper relevance scoring |
| `summarizer` | Paper summarization |
| `connector` | Finding connections between papers |
| `thinker` | Deep analysis, idea development |
| `evaluator` | Adversarial critique, verification |
| `context_builder` | AI context file generation |

### Project & Interest Keywords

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

Auto-discover projects from vault folders: `namoo-ai config sync`

## Quick Start (CLI)

```bash
# Generate reports
namoo-ai report daily          # Morning briefing with AI insights
namoo-ai report weekly         # End-of-week retrospective
namoo-ai report monthly        # Monthly progress + strategy

# Research workflows
namoo-ai analyze -p "Project"  # 8-step analysis pipeline
namoo-ai analyze -p "Project" --deep --mode stress-test  # 12-step deep analysis
namoo-ai chat -p "Project"     # Interactive research chat
namoo-ai chat -p "Project" --deep        # Adversarial Socratic mode
namoo-ai chat -p "Project" --evaluate    # Dual-AI mode (answer + critique)

# Paper management
namoo-ai papers search -p "Project"      # Search ArXiv + Scholar
namoo-ai papers reference -p "Project"   # Claude-powered literature survey
namoo-ai report reading-list             # Generate weekly reading list

# Idea pipeline
namoo-ai idea new              # Create a new research idea
namoo-ai idea develop "Idea"   # Adversarial development chat
namoo-ai idea promote "Idea"   # Promote to full project (auto keywords + papers + context)

# Task integration
namoo-ai ticktick setup        # One-time OAuth setup
namoo-ai ticktick sync         # Bidirectional sync with reading list

# Maintenance
namoo-ai memory update         # Update AI memory context
namoo-ai profile update        # Update interest profile from reading history
namoo-ai dashboard             # Rich terminal overview of all projects
```

## Namoo Daemon (Always-On Secretary)

Namoo runs as a persistent Claude Code session in tmux, connected to Discord. It generates scheduled reports with AI insights, sends notifications, and responds to research queries over Discord.

### Daemon Setup

**1. Install Claude Code**

```bash
# Follow https://docs.anthropic.com/en/docs/claude-code
# Verify:
claude --version
```

**2. Configure Discord bot**

Set up a Discord bot and configure the channel access. The daemon uses the `plugin:discord` Claude Code channel.

**3. Configure the MCP server**

The daemon's MCP config is at `.claude/skills/namoo/mcp.json`. Update the Python path to match your conda env:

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

**4. Update start.sh paths**

Edit `.claude/skills/namoo/start.sh` — update `CLAUDE` and `PROJECT` paths, and the `PATH` export to include your conda env, nvm (for `gws`/`qmd`), and local bin.

**5. Set up Google Calendar (optional)**

```bash
npm install -g @nicholasgasior/gws
gws auth setup    # Follow OAuth flow for Google Calendar access
```

This adds "Today's Schedule" with events and free time slots to daily reports.

**6. Start the daemon**

```bash
bash .claude/skills/namoo/start.sh
```

This will:
- Launch Claude Code in a tmux session named `namoo`
- Connect to Discord
- Auto-register all scheduled tasks via CronCreate

### Scheduled Tasks

The daemon registers these tasks automatically on startup (defined in `.claude/skills/namoo/scheduling.md`):

| Task | Schedule | What it does |
|------|----------|-------------|
| Daily Report | 8:03 AM daily | Generate report with calendar + AI insights, send Discord summary |
| Weekly Report | 11:03 PM Sundays | Weekly retrospective + reading list + memory update, Discord summary |
| Monthly Report | 9:00 PM last day of month | Monthly progress + strategy, Discord summary |
| Health Check | Every 6 hours | Verify vault is mounted, check cron registrations |
| Cron Refresh | Noon every 2 days | Re-register tasks before 7-day auto-expiry |

Each report task also runs proactive alerts: deadline warnings, overdue TickTick tasks, missing reflections.

### Daemon Management

```bash
# Check if running
tmux list-sessions | grep namoo

# Attach to see daemon output
tmux attach -t namoo
# (Ctrl+B, D to detach)

# Restart
bash .claude/skills/namoo/start.sh

# Stop
tmux kill-session -t namoo
```

## Two Workflows

### Automated Report Cycle (via Namoo daemon)

```
Daily (8am):   report daily -> work -> write Reflection -> feeds into tomorrow
Weekly (Sun):  report weekly + reading-list + memory update -> write Reflection
Monthly:       report monthly (strategic assessment + goals)
```

The daemon handles everything: report generation, AI insights, calendar integration, Discord notifications, and proactive alerts.

### Idea Track

```
idea new -> idea develop -> idea promote -> auto: keywords + papers + context
```

Raw ideas start in `Project/idea/potential/`, get developed through adversarial chat, then promoted to full projects with automated literature search and context generation.

### Project Track

```
config sync -> report reading-list -> ticktick sync -> memory update
  -> analyze -> chat -> report weekly -> report monthly -> iterate
```

## Vault Structure

```
Study/
  Project/
    <ProjectName>/
      0. Idea.md                    # Core idea description
      1. AI_Context.md              # AI-maintained project context
      2. Project Tracker.md         # Phase, deadlines, target conference
      3. Reference.md               # Literature survey
      4. Questions.md               # Open research questions
      5. TODO.md                    # Task list
      Progression/                  # Daily progress notes
      Info/                         # Miscellaneous files
      Reference/                    # Paper PDFs
      ArXiv_Digest/                 # Search results
      AI_Analysis/                  # Analysis reports
      AI_Discussion/                # Chat transcripts
    idea/
      potential/                    # Raw idea notes
      <InterestName>/               # Interest-based paper collections
  1. Report/
    1.Daily/                        # Daily morning briefings
    2.Weekly/                       # Weekly retrospectives
    3.Monthly/                      # Monthly progress reports
    Reading_List/                   # Weekly curated reading lists
  Template/
    Idea Note.md, Project Tracker.md
  Annotations/
    <Topic>/<Paper>.md              # Paper summaries
  Agent/
    interest_profile.md             # Auto-generated interest profile
```

## MCP Server

The MCP server exposes vault operations as tools for Claude Code (or any MCP client):

```bash
# Run standalone
namoo-mcp

# Or via Claude Code with MCP config
claude --mcp-config .claude/skills/namoo/mcp.json
```

18 tools available: `generate_report`, `search_vault`, `ingest_paper`, `log_reflection`, `dashboard`, `ticktick_status`, and more. See `Doc/mcp-tools.md` for the full reference.

## Project Structure

```
src/ai_secretary/
  cli.py              # Click CLI entry point
  config.py            # Config loading (config.yaml + secrets.yaml)
  mcp_server.py        # MCP server (18 tools)
  reports.py           # Report generation (daily/weekly/monthly)
  ticktick.py          # TickTick OAuth + API
  interests.py         # Interest profile management
  calendar.py          # Google Calendar via gws CLI
  vault/               # Vault I/O: models, reader, writer, obsidian CLI
  llm/                 # LLM backends: router, gemini, openai, ollama
  arxiv/               # ArXiv search
  scholar/             # Google Scholar search
  analysis/            # Analysis pipeline: summarizer, connections, idea analyzer
  memory/              # AI context management
  chat/                # Interactive chat: backends, context, passthrough, evaluate

.claude/skills/namoo/  # Namoo daemon skill (SKILL.md, scheduling, workflows, MCP config)
config/                # Project config, personas, interest profile
.env/                  # Secrets, TickTick tokens, cache, logs (gitignored)
Doc/                   # Architecture, API reference, CLI reference, MCP tools docs
```

## Tests

```bash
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
