# AI Agent Setup Guide

This guide is written for AI agents (Claude Code, ChatGPT, Codex, etc.) to interactively set up the AI Secretary project for a new user. Follow each step in order, asking the user questions at each decision point.

## Overview

Setup takes 5 steps:

1. Install Python environment and package
2. Configure the Obsidian vault
3. Set up API keys and LLM providers
4. Choose a CLI backend for AI insights
5. Optional integrations (calendar, tasks, daemon)

---

## Step 1: Install

### 1.1 Python Environment

The project requires **Python >= 3.10** (3.11 recommended).

Ask the user how they manage Python environments. Adapt accordingly:

**Option A — conda (recommended):**
```bash
conda create -n ai-secretary python=3.11 -y
conda activate ai-secretary
```

**Option B — venv:**
```bash
python3.11 -m venv .venv
source .venv/bin/activate
```

**Option C — system Python:**
Verify `python3 --version` is >= 3.10. Warn that a virtual environment is strongly recommended.

### 1.2 Clone and Install

```bash
git clone <repo-url> AI-secretary
cd AI-secretary
pip install -e .
```

Verify: `namoo-ai --help` should print the CLI help.

---

## Step 2: Obsidian Vault

Ask the user:

> **Do you have an existing Obsidian vault you want to use, or should I create a demo vault?**

### Option A — Existing Vault

Ask for the vault path. Verify it exists. Then run:

```bash
namoo-ai init
# When prompted, enter the vault path
```

This creates `config/config.yaml` with the vault path.

Then auto-discover existing projects from the vault:

```bash
namoo-ai config sync
```

### Option B — Fresh Demo Vault

Create a demo vault with sample structure so the user can explore features immediately:

```bash
mkdir -p ~/obsidian/Research
```

Run init:

```bash
namoo-ai init
# Enter: ~/obsidian/Research
```

Then create the demo project structure:

```bash
VAULT=~/obsidian/Research

# Core directories
mkdir -p "$VAULT/Project/Demo Project"
mkdir -p "$VAULT/Project/idea/potential"
mkdir -p "$VAULT/1. Report/1.Daily"
mkdir -p "$VAULT/1. Report/2.Weekly"
mkdir -p "$VAULT/1. Report/3.Monthly"
mkdir -p "$VAULT/1. Report/Reading_List"
mkdir -p "$VAULT/Annotations"
```

Create a sample project tracker:

```bash
cat > "$VAULT/Project/Demo Project/2. Project Tracker.md" << 'EOF'
---
status: active
phase: Ideation
target_conference: null
deadline: null
started: 2024-01-01
paper_count: 0
---

# Demo Project

A sample project to explore namoo-ai features.

## Current Status
- Phase: Ideation
- Next step: Add research ideas and papers
EOF
```

Create a sample idea file:

```bash
cat > "$VAULT/Project/Demo Project/0. Idea.md" << 'EOF'
# Demo Project Ideas

- [ ] Explore the demo features of namoo-ai
- [ ] Try generating a daily report
- [ ] Search for papers in your field
EOF
```

Create a sample reference file:

```bash
cat > "$VAULT/Project/Demo Project/3. Reference.md" << 'EOF'
# References

No papers added yet. Use `namoo-ai papers search -p "Demo Project"` to find papers,
or send paper links to Namoo via Discord to ingest them.
EOF
```

Tell the user: *"I've created a demo vault at `~/obsidian/Research` with a sample project. You can open this folder in Obsidian as a vault."*

---

## Step 3: API Keys and LLM Providers

Ask the user:

> **Which LLM providers do you want to use? The project uses LLMs for paper search, summarization, and analysis.**
>
> 1. **Gemini** (recommended default) — free API key from Google AI Studio
> 2. **OpenAI** — requires paid API key
> 3. **Ollama** (local) — free, runs on your machine, requires GPU recommended
> 4. **Mix** — different providers for different roles

Explain the 6 roles briefly:

| Role | Purpose | Recommended |
|------|---------|-------------|
| `searcher` | Scores paper relevance (0-10) | Ollama/Gemma 4 or Gemini Flash (cheap, fast) |
| `summarizer` | Writes paper summaries | Ollama/Gemma 4 or Gemini Flash |
| `connector` | Finds connections between papers | Ollama/Gemma 4 or Gemini Flash |
| `thinker` | Deep analysis, idea development | Gemini Pro or OpenAI (needs quality) |
| `evaluator` | Adversarial critique | Gemini Pro or OpenAI (needs quality) |
| `context_builder` | Summarizes project state | Ollama/Gemma 4 or Gemini Flash |

### Set up API keys

Create the secrets file:

```bash
mkdir -p .env
```

Based on the user's choice, write `.env/secrets.yaml`:

**Gemini only:**
```yaml
api_keys:
  gemini: "USER_KEY_HERE"
```
Tell the user to get a free key at https://aistudio.google.com/apikey

**OpenAI only:**
```yaml
api_keys:
  openai: "USER_KEY_HERE"
```

**Both:**
```yaml
api_keys:
  gemini: "USER_KEY_HERE"
  openai: "USER_KEY_HERE"
```

Alternatively, the user can set environment variables (`GEMINI_API_KEY`, `OPENAI_API_KEY`) instead.

### Set up Ollama (if chosen)

```bash
# Install Ollama
curl -fsSL https://ollama.com/install.sh | sh

# Pull a model — ask the user about their GPU first:
ollama pull gemma4:26b     # 20GB+ GPU (RTX 4090, recommended default)
# ollama pull gemma4:e4b   # 8GB+ GPU (~5GB)
# ollama pull gemma4:e2b   # 4-6GB GPU (~3GB)
```

Enable GGUF optimizations (add to `~/.bashrc` or shell profile):

```bash
export OLLAMA_FLASH_ATTENTION=1
export OLLAMA_KV_CACHE_TYPE=q8_0
```

No GPU? Tell the user to use Gemini Flash for all Ollama roles instead (set `provider: gemini`, `model: gemini-2.0-flash` for `searcher`, `summarizer`, `connector`, `context_builder` in `config/config.yaml`).

Verify: `ollama list` should show the pulled model.

### Configure roles in config.yaml

Read the current `config/config.yaml` (created by `namoo-ai init`). Update the `roles` section based on user choices. The default config uses Ollama for cheap roles and Gemini for deep roles:

```yaml
roles:
  searcher:
    provider: ollama          # or gemini/openai
    model: gemma4:26b         # or gemma4:e4b (8GB GPU), gemma4:e2b (4GB GPU), gemini-2.0-flash (no GPU)
    persona: searcher.md
    temperature: 0.1
  summarizer:
    provider: ollama
    model: gemma4:26b
    persona: summarizer.md
    temperature: 0.3
  connector:
    provider: ollama
    model: gemma4:26b
    persona: connector.md
    temperature: 0.4
  thinker:
    provider: gemini          # best with a strong model
    model: gemini-2.5-pro
    persona: thinker.md
    temperature: 0.5
  evaluator:
    provider: gemini
    model: gemini-2.5-pro
    persona: evaluator.md
    temperature: 0.3
  context_builder:
    provider: ollama
    model: gemma4:26b
    persona: context_builder.md
    temperature: 0.3
```

If the user only wants Gemini (no Ollama), set all roles to `provider: gemini`.
If the user only wants OpenAI, set all roles to `provider: openai`.
If the user has no GPU, set `provider: gemini` and `model: gemini-2.0-flash` for `searcher`, `summarizer`, `connector`, `context_builder`.

### User description (optional)

Ask the user:

> **Would you like to add a short description of yourself? This is used in LLM prompts to personalize analysis (e.g., "a 3rd-year ML PhD student", "a postdoc in robotics"). Leave blank to default to "a researcher".**

If provided, add to `config/config.yaml`:

```yaml
user_description: "their description here"
```

### Research projects (optional)

Ask the user:

> **Do you have specific research projects or topics? I can configure keyword-based paper search for them.**

If yes, ask for each project:
- Project name
- 2-3 main keywords
- ArXiv categories (default: cs.CV, cs.AI, cs.LG)

Add to `config/config.yaml`:

```yaml
projects:
  "Project Name":
    main_keywords:
      - keyword one
      - keyword two
    extra_keywords:
      - related term
    categories:
      - cs.CV
      - cs.AI
```

Or skip and let the user run `namoo-ai config sync` later to auto-discover from vault.

### Verify

```bash
namoo-ai config show
```

This should display the configured vault path, roles, API key status, and projects.

---

## Step 4: CLI Backend for AI Insights

Reports and interactive chat use a CLI tool for AI-powered analysis sections.

Ask the user:

> **Which CLI tool do you want for AI insights in reports and interactive chat?**
>
> 1. **Claude Code** (`claude`) — default, best quality
> 2. **Codex CLI** (`codex`) — OpenAI's CLI
> 3. **Gemini CLI** (`gemini`) — Google's CLI
> 4. **None** — skip AI insights for now (reports still work with `--no-ai`)

Based on choice, verify the tool is installed:

```bash
which claude    # or codex, or gemini
```

If not installed, provide install instructions:

| Tool | Install |
|------|---------|
| Claude Code | See [docs.anthropic.com](https://docs.anthropic.com/en/docs/claude-code) |
| Codex CLI | `npm install -g @openai/codex` |
| Gemini CLI | `npm install -g @google/gemini-cli` |

Set the backend in `config/config.yaml`:

```yaml
chat:
  default_backend: claude     # or codex, gemini
  report_backend: claude      # or codex, gemini
```

### Test it

```bash
namoo-ai report daily         # generates a daily report with AI insights
```

If using `--no-ai` (no CLI tool), the report still generates but without the AI sections:

```bash
namoo-ai report daily --no-ai
```

---

## Step 5: Optional Integrations

Present these as optional add-ons. Ask the user which they want:

### 5.1 Google Calendar

Adds today's events and free time slots to daily reports.

```bash
npm install -g @nicholasgasior/gws
gws auth setup    # one-time OAuth — opens browser
```

If the user has multiple Google Calendars, add their IDs to `config/config.yaml`:

```yaml
calendar_ids:
  - primary
  - "other-calendar@gmail.com"
```

### 5.2 TickTick (Task Management)

Adds overdue tasks, deadlines, and priorities to reports.

Register an app at [TickTick Developer Portal](https://developer.ticktick.com/manage), then:

```bash
namoo-ai ticktick setup    # prompts for client_id + client_secret
```

For focus/pomodoro stats in weekly/monthly reports, the user must also add login credentials to `.env/ticktick.json`:

```json
{
  "username": "ticktick-email",
  "password": "ticktick-password"
}
```

### 5.3 Semantic Search (qmd)

Enables embedding-based vault search (used in analysis and MCP `search_vault` tool).

```bash
npm install -g qmd
```

Without `qmd`, search falls back to keyword grep.

### 5.4 Namoo Daemon (Always-On Secretary)

**Requires**: Claude Code, tmux, Discord bot.

This is an advanced setup. Only offer if the user explicitly wants an always-on daemon.

1. **Create a Discord bot** at [Discord Developer Portal](https://discord.com/developers/applications). Copy the bot token.

2. **Configure MCP server** — copy the example and update paths:
   ```bash
   cp .claude/skills/namoo/mcp.json.example .claude/skills/namoo/mcp.json
   ```
   Edit `mcp.json`: set `command` to the full path of the conda env Python, and `PYTHONPATH` to the project's `src/` directory.

3. **Configure start script** — copy and update paths:
   ```bash
   cp .claude/skills/namoo/start.sh.example .claude/skills/namoo/start.sh
   chmod +x .claude/skills/namoo/start.sh
   ```
   Edit `start.sh`: update `CLAUDE`, `PROJECT`, and `PATH` for the user's system.

4. **Start the daemon**:
   ```bash
   bash .claude/skills/namoo/start.sh
   ```

5. In the Claude Code session (attach with `tmux attach -t namoo`), run `/discord:configure` to save the bot token.

---

## Final Verification

Run through this checklist with the user:

```bash
# 1. Config is valid
namoo-ai config show

# 2. Generate a test report
namoo-ai report daily --no-ai   # always works
namoo-ai report daily            # works if CLI backend is configured

# 3. Test paper search (if projects configured)
namoo-ai papers search -p "PROJECT_NAME" --max 3

# 4. Test dashboard
namoo-ai dashboard
```

Tell the user what each output means and confirm things look correct.

---

## Quick Reference

| What | Command |
|------|---------|
| Generate daily report | `namoo-ai report daily` |
| Search papers | `namoo-ai papers search -p "Project"` |
| Analyze a project | `namoo-ai analyze -p "Project"` |
| Chat about research | `namoo-ai chat -p "Project"` |
| Update AI memory | `namoo-ai memory update` |
| Full dashboard | `namoo-ai dashboard` |
| Sync new projects from vault | `namoo-ai config sync` |

## Troubleshooting

| Problem | Fix |
|---------|-----|
| `ModuleNotFoundError: ai_secretary` | Run `pip install -e .` in the project root |
| `Config not found` | Run `namoo-ai init` to create `config/config.yaml` |
| `GEMINI_API_KEY not set` | Add key to `.env/secrets.yaml` or set env var |
| `ollama` connection refused | Start Ollama: `ollama serve` |
| Report has no AI insights | Install a CLI backend (Step 4) or remove `--no-ai` |
| `gws` not found | Install: `npm install -g @nicholasgasior/gws` then `gws auth setup` |
| Vault path doesn't exist | Check the path in `config/config.yaml`, ensure vault/mount is accessible |
