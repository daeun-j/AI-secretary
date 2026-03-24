# AI Secretary

AI research assistant for Obsidian — paper search, idea analysis, and interactive research discussion.

## What's New

Recent additions (newest first):

- **Automated Scheduling** — Reports now run automatically via cron. Daily at 8am, weekly Sunday 11pm (Mon-Sun coverage), monthly last day 8am (1st-last day). Manage with `schedule` command (`schedule on/off/status/run/logs`). Shell aliases: `day`, `week`, `month`.
- **Focus Time Analytics** — Weekly and monthly reports include detailed Focus Distribution tables with daily activity bars (`███░░░`), time by project/tag/task breakdowns with hours, percentages, and visual distribution charts. Data from TickTick pomo timer via V2 API, cached locally.
- **Revamped Weekly Report** — Focus distribution tables, restructured TickTick summary (deadline/open/completed), AI-powered Productivity Analysis, Project Insights (based on actual file changes, not paper counts), Notable Events (filtered calendar), and Advisor's Feedback.
- **Revamped Monthly Report** — Weekly heatmap table, task summary, AI-powered Research Progress, Productivity Trends, Strategic Assessment, Advisor's Feedback, and Goals for Next Month.
- **Calendar Available Hours** — Daily report computes free working hours (9am-10pm) by subtracting calendar events, showing free time slots.
- **Proper Calendar Boundaries** — Weekly reports cover Monday-Sunday, monthly reports cover 1st to last day of month (not relative "last N days").
- **Reflection System** — Daily and weekly reports now include a `## Reflection` section. Yesterday's reflection feeds into today's AI insights. Weekly reports aggregate all daily reflections for next-week planning.
- **TickTick → Vault Sync** — `ticktick sync --from-ticktick` checks off reading list items when completed in TickTick. Default `--all` now includes reverse sync.
- **Enhanced AI Task Suggestions** — Daily reports generate 3-5 concrete checkbox tasks. Weekly reports generate 5-7 next-week action items tied to specific projects.
- **Weekly & Monthly Reports** — `report weekly` generates end-of-week retrospective with completed tasks, vault activity, project status, reading progress, TickTick summary, and AI insights. `report monthly` generates research velocity metrics, per-project progress, monthly reading digest, strategic recommendations, and auto-generated goals. Both support `--no-ai` to skip Claude CLI insights.
- **Enhanced Daily Report** — `report daily` now includes TickTick task integration (overdue, due today, high priority) and Claude CLI-powered AI insights (prioritized action plan, warnings, suggested schedule). `--no-ai` flag to skip AI section.
- **TickTick Bidirectional Sync** — `ticktick sync` pushes unchecked reading list items to TickTick (`--reading-list`) and marks completed vault papers as done in TickTick (`--completions`). Title-based deduplication prevents duplicates. Default `--all` runs both syncs.
- **Reports Module** — Report generation extracted into dedicated `reports.py` with shared helpers for project data, TickTick context, vault activity, and Claude CLI integration.
- **Interest Profile** — `profile update` scans your reading history (Annotations + Reference/Complete) and generates an evolving interest profile via Claude CLI. Incremental updates (ADD/BOOST/KEEP/DEMOTE) based on what you read, not keyword matching. Profile stored at `config/interest_profile.md` and synced into the vault at `Agent/interest_profile.md`.
- **Smart Reading List** — `report reading-list` generates weekly per-project paper recommendations via Claude CLI web search. Includes TickTick reading tasks (subtask items), smart carry-over (1w keep / 2w deprioritize / 3w drop), and ArXiv ID + normalized title deduplication against 500+ vault papers. Organized by: TickTick → Projects → Interests → General/Cross-Project → Exploratory.
- **TickTick Integration** — `ticktick setup` configures OAuth2 and `ticktick reading` shows tasks tagged "Reading" (including subtask items). Papers auto-included in weekly reading list.
- **Papers Reference via Claude CLI** — `papers reference` now uses Claude CLI web search by default for single-pass literature surveys. Old API pipeline available via `--backend api`.
- **Dashboard** — `ai-secretary dashboard` shows a Rich terminal overview of all projects: phase, target conference, deadline countdown, context staleness, last search date, and action items. Summary footer shows open questions, potential ideas, and papers this week.
- **Conference Deadline Tracker** — Project Tracker frontmatter now supports `target_conference`, `deadline`, `deadline_type`, and `notification_date` fields. Dashboard shows countdown with color-coded urgency.
- **CLI Chat Backends** — `chat` and `idea develop` now support Gemini CLI and Claude CLI as backends via `--backend gemini|claude|api`. Default: Gemini CLI (subscription-based, no per-token cost). Built-in web search, file reading, and code execution replace `<<LOOKUP>>`/`<<SEARCH>>`/`<<ARXIV>>` tags. Configure default in `chat:` section of config.
- **Evaluate Mode** — `chat --evaluate` enables dual-AI mode where one AI answers and another critiques. Default: Gemini answers, Claude evaluates. Shows answer + evaluation side by side. Supports `/save` for conversation export.
- **Automated Idea Promotion** — `idea promote` now auto-extracts keywords (via LLM) to `config.yaml`, runs literature search (3-year ArXiv + Scholar), and generates `1. AI_Context.md`. Skip with `--no-auto`. Also works via `/promote` in `idea develop` (includes discussion context).
- **Live ArXiv Search in Chat** — AI can now use `<<ARXIV: query>>` tags during chat, deep chat, and idea develop sessions to search ArXiv for papers not in the vault. Returns top 5 relevance-sorted results (3-year window, no LLM scoring overhead). Works alongside existing `<<LOOKUP>>` and `<<SEARCH>>` tags.
- **Deep Iterative Analysis** — `--deep` mode now runs a 2-round generate-verify-revise pipeline with active evidence gathering. Smart triage decides if ArXiv search is needed or vault evidence suffices. Rubric-based verification scores on 5 criteria (math rigor, novelty, feasibility, evidence support, gap coverage). Round 2 re-formulation only triggered on REVISE verdict. Up to 12 steps total.
- **Vault Reorganization + Smart Context** — Files now have numbered prefixes (`0. Idea.md`, `1. AI_Context.md`, etc.). Progression is a folder for daily notes. `Reference.md` loaded in full. AI can use `<<LOOKUP: Paper>>` and `<<SEARCH: query>>` tags for on-demand vault access via qmd semantic search.
- **Project Tracker** — manually-maintained `2. Project Tracker.md` per project. The AI reads it (including resolved `[[wikilinks]]`) during analyze, chat, and idea develop. Supports `(Don't Read)` to skip specific links. Phase property in frontmatter (Exploring/Formulating/Implementing/Experimenting/Writing/Under Review/Revising/Paused/Done).
- **Analysis Evolution** — `analyze` now reads 2-3 full previous analyses (no truncation) with structured evolution diffs. Novelty trajectory tracking across analyses.
- **Iterative Analysis Pipeline** — 8-step pipeline with adversarial critique, refined formulation, conditional novelty pivot. `--tough` flag for NeurIPS reviewer mode.
- **Deep Chat** — `--deep` flag for adversarial Socratic discussion. Commands: `/challenge`, `/decompose`, `/evidence`, `/idea`.
- **Idea Management** — `idea new/list/develop/promote` commands. Develop uses adversarial chat with ArXiv context.
- **Research Question Tracker** — `questions show/extract/add/check`. Auto-extract from project files, check against new papers.
- **Deep Literature Search** — `papers reference` scans vault Annotations + ArXiv/Scholar, generates organized Reference.md.
- **Config Auto-Update** — `config update` uses LLM to refine project keywords based on project evolution.

## Installation

```bash
# Prerequisites: Python 3.11, Conda/Miniforge3
# API Keys: Gemini (free tier) + OpenAI

conda create -n ai-secretary python=3.11 -y
conda activate ai-secretary
cd /path/to/AI_Secretary
pip install -e ".[dev]"

# Setup
namoo-ai init
# Then edit config/config.yaml and .env/secrets.yaml for API keys
```

## Quick Start

```bash
# Auto-discover projects from vault
ai-secretary config sync

# Generate/update interest profile (first time: --full)
ai-secretary profile update --full

# Generate weekly reading list
ai-secretary report reading-list

# Sync reading list → TickTick tasks
ai-secretary ticktick sync

# Morning daily report (TickTick tasks + AI insights)
ai-secretary report daily

# Update AI memory
ai-secretary memory update

# Analyze (8-step pipeline, up to 12 with --deep)
ai-secretary analyze -p "Project Name"

# Interactive chat
ai-secretary chat -p "Project Name"
```

```bash
# Enable automated scheduling
schedule on

# Or run manually with aliases
day                          # Daily report
week                         # Weekly: report + reading list + memory + profile
month                        # Monthly: report + full profile rebuild
```

See [FUNCTIONS.md](FUNCTIONS.md) for the complete command reference and workflow guide.

## Two Workflows

### Automated Report Cycle (Scheduled)

**Daily** (8am): `report daily` -> work -> write Reflection -> feeds into tomorrow
**Weekly** (Sun 11pm): `report weekly` + `reading-list` + `memory update` + `profile update` -> write Reflection
**Monthly** (last day 8am): `report monthly` + `profile update --full`

Manage with: `schedule status`, `schedule on/off [daily|weekly|monthly]`
Manual: `day`, `week`, `month` shell aliases

### Idea Track

`idea new` → `idea develop` → `idea promote` → auto: keywords + papers + context

Raw research ideas start in `Project/idea/potential/`, get developed through adversarial Socratic chat with ArXiv context, then promoted to full projects with automated keyword extraction, literature search, and AI context generation.

### Project Track

`config sync` → `report reading-list` → `ticktick sync` → `memory update` → `analyze` → `chat` → `report weekly` → `report monthly` → iterate

Established projects get weekly paper recommendations via the reading list (replaces `papers search`/`papers interests`), TickTick sync for task tracking, multi-step AI analysis (8-12 steps with adversarial critique and iterative evidence-backed verification in deep mode), and interactive research discussion with full project context. Weekly and monthly reports provide retrospectives and strategic recommendations.

## Vault Structure

```
Study/
  Project/
    <ProjectName>/
      0. Idea.md, 1. AI_Context.md, 2. Project Tracker.md
      3. Reference.md, 4. Questions.md, 5. TODO.md
      Progression/                ← daily progression notes
      Info/                       ← miscellaneous files
      Reference/, ArXiv_Digest/, AI_Analysis/, AI_Discussion/
    idea/
      potential/                  ← raw idea notes
      <InterestName>/             ← interest paper searches
  1. Report/
    1.Daily/                  ← daily morning briefings
    2.Weekly/                 ← weekly retrospectives
    3.Monthly/                ← monthly progress reports
    Reading_List/             ← weekly curated reading lists
  Template/
    Idea Note.md, Project Tracker.md
  Annotations/
    <Topic>/<Paper>.md
  Zotero.bib
```

## Future Ideas

- **Zotero auto-add** — automatically import found papers into Zotero library
- **Cross-project analysis** — find connections between ideas across different projects
- **Enhanced semantic search** — expand qmd integration for more context types (currently used in analyze and chat)
- **Web dashboard** — local FastAPI web UI for discoverability and overview. Project cards showing phase/last-search/last-analysis/staleness. One-click buttons for all commands (no need to remember CLI flags). History timeline of papers found, analyses run, questions added. At-a-glance indicators for which projects need attention. Complements CLI and Obsidian rather than replacing them
- **Menu bar daemon** — lightweight macOS menu bar app (via `rumps`) that runs scheduled tasks in the background and sends native macOS notifications for new papers, stale context, and deadlines
- **Paper reading queue** — priority-ranked reading list based on relevance + question overlap
- **Collaboration mode** — share analysis/discussion exports with co-authors
- **Citation graph** — visualize paper connections and influence chains
- **Experiment tracker integration** — sync with W&B/MLflow for automatic experiment log updates
- **Smart annotations** — auto-suggest tags, connections while reading papers in Obsidian
- **Research roadmap generator** — multi-project timeline with milestones and dependencies
- **Auto-fetch conference deadlines** — pull submission/camera-ready/notification dates from [aideadlin.es](http://aideadlines.org/?sub=ML,CV,NLP,RO,SP,DM,AP,KR,HCI,IRSM,MISC) when user sets `target_conference` in Project Tracker. Auto-populate deadline fields instead of manual entry
- **Arxiv/Scholar alerts** — notify when new papers match tracked questions
- **Literature gap analysis** — identify under-researched areas in your project domains
- **URL/video knowledge ingestion** — standalone `learn <url>` command that fetches web pages, blog posts, or YouTube lecture transcripts (via subtitle extraction), summarizes them, and files the result into the vault (Reference/ or Annotations/)
- **Result caching** — cache paper relevance scores and summaries so re-runs skip already-scored papers. Reduces redundant LLM calls and speeds up incremental searches
- **Batch API support** — use OpenAI/Gemini batch endpoints (50% cheaper) for non-urgent bulk work like overnight paper scoring and weekly digest generation

## Configuration

Configuration at `config/config.yaml` — vault path, LLM roles, ArXiv settings, project keywords, interests. API keys stored separately in `.env/secrets.yaml` (gitignored). See `config.example.yaml` for full reference.

## Tests

```bash
python -m pytest tests/ -v
```
