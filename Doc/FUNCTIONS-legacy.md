# AI Secretary — Function Reference

Complete guide to all commands, workflows, and features for the AI Secretary research assistant.

## Command Tree

```
ai-secretary
├── init
├── dashboard
├── config
│   ├── show
│   ├── sync
│   └── update [-p PROJECT] [--yes]
├── profile
│   ├── update [--full]
│   └── show
├── report
│   ├── daily [--no-ai]
│   ├── weekly [--no-ai]
│   ├── monthly [--no-ai]
│   └── reading-list
├── ticktick
│   ├── setup
│   ├── reading
│   └── sync [--reading-list] [--completions] [--from-ticktick] [--all]
├── papers
│   ├── search [-p PROJECT] [--max-results N]          (deprecated)
│   ├── interests [-n NAME] [--max-results N]           (deprecated)
│   └── reference -p PROJECT [--backend claude|api] [--max-results N] [--years N] [--vault-only]
├── analyze [-p PROJECT] [--deep] [--tough]
├── chat -p PROJECT [--role ROLE] [--deep] [--backend BACKEND] [--evaluate]
├── memory
│   ├── show [-p PROJECT]
│   └── update [-p PROJECT]
├── idea
│   ├── list
│   ├── new NAME
│   ├── develop NAME [--role ROLE] [--backend BACKEND]
│   └── promote NAME -n PROJECT [--no-search] [--no-auto]
├── questions
│   ├── show [-p PROJECT]
│   ├── extract [-p PROJECT]
│   ├── add -p PROJECT "QUESTION"
│   └── check [-p PROJECT]
└── vault
    ├── setup
    ├── move SRC DEST
    ├── batch-move PATTERN DEST
    ├── backlinks NOTE
    ├── orphans [-p PROJECT]
    ├── stats
    ├── open NOTE [-s SECTION]
    ├── index [--force]
    └── search QUERY [--mode]
```

---

## Workflows

### Automated Report Cycle

Reports run automatically via macOS launchd, or manually via shell aliases:

| Report | Auto Schedule | Manual Alias | Coverage |
|--------|--------------|--------------|----------|
| Daily | Every day 8:00 AM | `day` | Today |
| Weekly | Every Sunday 11:00 PM | `week` | Monday - Sunday |
| Monthly | Last day of month 8:00 AM | `month` | 1st - last day |

**Daily cycle**: Report generates -> work during day -> write Reflection at end of day -> feeds into tomorrow

**Weekly cycle** (`week` alias runs all):
1. `report weekly` -- Focus distribution + AI analysis (Mon-Sun)
2. `report reading-list` -- Curated papers for next week
3. `memory update` -- Refresh project AI context
4. `profile update` -- Incrementally evolve interest profile
5. Write Reflection -> feeds into next week

**Monthly cycle** (`month` alias runs all):
1. `report monthly` -- Focus distribution + AI strategic assessment (1st-last day)
2. `profile update --full` -- Full interest profile rebuild from 90 days of reading

**Managing schedules**:
```bash
schedule status              # Show all schedule statuses
schedule on / off            # Enable/disable all
schedule on daily            # Enable specific schedule
schedule run weekly          # Run manually right now
schedule logs daily          # Show recent logs
```

### Idea Track (Early-Stage Exploration)

Flow for exploring new research directions before committing to a full project:

```
interests config → papers interests → idea new → idea develop → idea promote (auto: keywords + papers + context)
```

**Step-by-step**:

1. **Configure interests** — Add personal interest topics to `~/.ai-secretary/config.yaml`
2. **Search interest papers** — `papers interests` searches ArXiv/Scholar for each interest
3. **Create idea** — `idea new "name"` creates note in `Project/idea/potential/` from template
4. **Develop idea** — `idea develop "name"` opens adversarial chat session to stress-test the idea
5. **Promote to project** — `idea promote "name" -n "ProjectName"` creates project structure, auto-extracts keywords to config, searches papers (3-year window), and generates AI context

### Project Track (Active Research)

Recommended workflow for ongoing research projects:

```
config sync → papers search → memory update → analyze → chat → iterate
```

**Step-by-step**:

1. **Register project** — `config sync` auto-discovers from vault, or manually add to config
2. **Fill Project Tracker** — Manually edit `Project Tracker.md` with current phase, focus, blockers
3. **Search papers** — `papers search -p "Name"` generates digests and reference pages
4. **Deep literature search** — `papers reference -p "Name"` creates organized Reference.md
5. **Update memory** — `memory update` regenerates AI_Context.md from project files
6. **Analyze** — `analyze -p "Name"` runs 8-step analysis pipeline with evolution tracking
7. **Chat** — `chat -p "Name"` for interactive discussion with full project context
8. **Track questions** — `questions extract` auto-extracts, `questions check` matches against papers
9. **Iterate** — Repeat steps 2-8 as research progresses

### Recommended Weekly Routine

```bash
ai-secretary report reading-list    # Generate weekly curated reading list (replaces papers search/interests)
ai-secretary ticktick sync          # Sync reading list → TickTick + mark completed papers
ai-secretary report daily           # Morning briefing with TickTick tasks + AI insights
ai-secretary memory update          # Refresh AI context for all projects
ai-secretary analyze -p "Main Project"  # Run full analysis on active project
# Update Project Tracker.md in Obsidian with progress
ai-secretary questions check        # Check if new papers answer open questions
ai-secretary profile update         # Update interest profile from this week's reading
ai-secretary report weekly          # End-of-week retrospective with AI insights
```

### Recommended Monthly Routine

```bash
ai-secretary report monthly         # Monthly velocity metrics + strategic recommendations
# Review auto-generated goals for next month
# Adjust project priorities based on AI insights
```

---

## Command Reference

### Dashboard

#### `dashboard`

Shows a terminal overview of all projects.

**Columns**:
- **Project**: Name
- **Phase**: Current research phase (color-coded)
- **Target**: Target conference (e.g., CVPR 2026)
- **Deadline**: Days remaining with urgency colors (red ≤7d, yellow ≤14d)
- **Context**: Age of AI_Context file (red if >7 days stale)
- **Last Search**: When papers were last searched
- **Needs Action**: Flags for stale context, approaching deadlines, missing context

**Footer**: Open questions count, potential ideas count, papers found this week.

### Interest Profile

#### `profile update [--full]`

Generates or incrementally updates your research interest profile from reading history.

**Sources scanned**:
- `Annotations/` — all annotated papers
- `Reference/Complete/` — papers marked as fully read

**Update modes**:
- Default (incremental) — reads only recently modified files; applies gradient-style adjustments to existing profile entries (ADD new topics, BOOST rising ones, KEEP stable ones, DEMOTE fading ones)
- `--full` — re-scans entire reading history; use for initial generation or periodic recalibration

**Profile format**: Markdown document organized by topic area, listing interest level (High/Medium/Low), key papers read, and research themes.

**Storage**:
- Primary: `~/.ai-secretary/interest_profile.md`
- Vault symlink: `Agent/interest_profile.md`

**Used by**: `report reading-list` (personalization), `papers reference --backend claude` (deduplication context)

**Flags**:
- `--full` — Full re-scan instead of incremental update

#### `profile show`

Displays the current interest profile in the terminal.

---

### Reports

#### `report reading-list`

Generates a weekly curated reading list via Claude CLI web search.

**Process**:
1. Loads interest profile (`~/.ai-secretary/interest_profile.md`)
2. Loads all vault paper IDs (ArXiv IDs + normalized titles) for deduplication — ~500+ papers
3. Reads TickTick tasks tagged "Reading" (including subtask items) via TickTick integration
4. Runs Claude CLI web search with interest profile + project context + existing list carry-over
5. Deduplicates results against vault (ArXiv ID matching + normalized title matching)
6. Applies carry-over logic to previous week's list

**Carry-over logic**:
- 1 week old → keep as-is
- 2 weeks old → deprioritize (moved to lower section)
- 3+ weeks old → drop

**Output structure** (`1. Report/Reading_List/YYYY-WNN.md`):
1. TickTick — tasks from TickTick tagged "Reading"
2. Projects — recommended papers per active project
3. Interests — papers for personal interest topics
4. General / Cross-Project — cross-cutting papers
5. Exploratory — serendipitous finds outside main areas

**Output**: `1. Report/Reading_List/YYYY-WNN.md` in the vault

#### `report daily [--no-ai]`

Generates a morning briefing report. **Scheduled: every day at 8:00 AM.**

**Contents**:
- Google Calendar schedule with computed **available hours** (9am-10pm working hours, events subtracted, free slots listed)
- Upcoming deadlines (from Project Tracker frontmatter)
- TickTick tasks — **deadline tasks only** (tasks without due dates are excluded), sorted by priority
- Project priorities sorted by deadline urgency then phase
- Papers overview table
- Today's reading (top 5 unchecked from current reading list)
- AI Insights (via Claude CLI): "Today's Priority", "Suggested Tasks" (3-5 checkbox tasks), "Warnings"
- Reflection section — feeds into tomorrow's AI insights

**Output**: `1. Report/1.Daily/YYYY-MM-DD.md`

**Flags**:
- `--no-ai` — Skip AI insights section (faster, no Claude CLI call)

#### `report weekly [--no-ai]`

Generates a weekly retrospective. **Scheduled: every Sunday at 11:00 PM.** Covers Monday-Sunday.

**Contents**:
- **Focus Distribution** — Detailed tables with visual bars:
  - Day-by-day hours with bar chart (e.g., `███████░░░░░░░░`)
  - Time by Project table (hours, %, distribution bar)
  - Time by Tag table
  - Time by Task table
- **TickTick Summary** — Separated into: Deadline Tasks (sorted by due date), Open Tasks (no deadline, sorted by priority), Completed This Week
- **AI Sections** (one Claude CLI call):
  - Productivity Analysis — focus hours, daily patterns, category distribution
  - Project Insights — per-project what changed (file activity, progression notes), trajectory, struggles
  - Notable Events Next Week — filtered calendar (skip routine, highlight deadlines/talks/visitors)
  - Advisor's Feedback — PhD advisor perspective with praise, concerns, and one actionable recommendation
- Action Items
- Reflection section — feeds into next week's AI analysis

**Also runs** (via `week` alias): `reading-list`, `memory update`, `profile update`

**Output**: `1. Report/2.Weekly/YYYY-WNN.md`

**Flags**:
- `--no-ai` — Skip AI sections (focus tables still generated)

#### `report monthly [--no-ai]`

Generates a monthly strategic assessment. **Scheduled: last day of month at 8:00 AM.** Covers 1st to last day of the calendar month.

**Contents**:
- **Focus Distribution** — Weekly heatmap table:
  - Weekly aggregated grid (Mon-Sun columns, hours per cell)
  - Time by Project/Tag/Task tables with hours, percentages, and visual bars
- **Task Summary** — Completed count, open tasks (with/without deadlines), overdue count
- **AI Sections** (one Claude CLI call):
  - Research Progress — per-project what happened based on vault file changes and progression notes
  - Productivity Trends — focus time patterns, active vs inactive days, allocation alignment
  - Strategic Assessment — what's working, what's at risk, bottlenecks
  - Advisor's Feedback — monthly PhD advisor check-in with strategic advice
  - Goals for Next Month — 5-8 concrete checkbox items tied to projects
- Reflection section

**Also runs** (via `month` alias): `profile update --full`

**Output**: `1. Report/3.Monthly/YYYY-MM.md`

**Flags**:
- `--no-ai` — Skip AI sections (focus tables and task summary still generated)

---

### TickTick Integration

#### `ticktick setup`

Interactive OAuth2 setup for TickTick integration.

**Process**:
1. Prompts for TickTick client ID and secret
2. Opens browser for OAuth2 authorization
3. Saves credentials to `~/.ai-secretary/ticktick.json`

**Run once** after installation. Re-run if credentials expire.

#### `ticktick reading`

Displays TickTick tasks and subtask items tagged "Reading".

**Output**: Table of tasks with title, project, subtask items, and due date.

**Integration**: Reading tasks are automatically included in `report reading-list` generation.

#### `ticktick sync [--reading-list] [--completions] [--from-ticktick] [--all]`

Bidirectional sync between the vault reading list and TickTick tasks.

**Sync directions**:

| Flag | Direction | What it does |
|------|-----------|-------------|
| `--reading-list` | Vault → TickTick | Scans unchecked reading list items from the latest `Reading_List/YYYY-WNN.md` and creates corresponding TickTick tasks (tagged "Reading") |
| `--completions` | Vault → TickTick | Detects papers completed in the vault (moved to `Reference/Complete/` or with `status: Complete` frontmatter) and marks the corresponding TickTick tasks as done |
| `--from-ticktick` | TickTick → Vault | Finds completed TickTick tasks tagged "Reading" and checks off matching items in the latest vault reading list |
| `--all` | Both directions | Runs `--reading-list`, `--completions`, and `--from-ticktick` syncs (default if no flag specified) |

**Deduplication**: Will not create TickTick tasks for papers that already exist in TickTick (matched by normalized title).

**Usage**:
```bash
ai-secretary ticktick sync                  # Run all syncs (default)
ai-secretary ticktick sync --reading-list   # Only push new reading items to TickTick
ai-secretary ticktick sync --completions    # Only mark completed papers in TickTick
ai-secretary ticktick sync --from-ticktick  # Only sync TickTick completions to vault
```

---

### Setup & Config

#### `init`

Interactive setup wizard. Creates `~/.ai-secretary/config.yaml` with:
- Vault path
- API keys (Gemini, OpenAI)
- Default LLM roles and models
- ArXiv search parameters

**Usage**: Run once after installation.

#### `config show`

Displays current configuration:
- Vault path
- API keys (masked)
- LLM roles with provider/model assignments
- Registered projects with keywords
- Configured interests

#### `config sync`

Auto-discovers projects from vault `Project/` folder. For each project:
- Extracts keywords from Idea.md using LLM
- Suggests main_keywords and extra_keywords
- Updates config.yaml

**Usage**: Run after creating new projects in Obsidian or when project focus shifts.

#### `config update [-p PROJECT] [--yes]`

Uses LLM to suggest refined keywords based on:
- Current Idea.md content
- Recent AI_Analysis findings
- ArXiv digest topics

Shows diff of proposed changes and asks for confirmation (skip with `--yes`).

**Flags**:
- `-p PROJECT` — Update specific project (default: all projects)
- `--yes` — Auto-accept suggestions without confirmation

### Paper Search

#### `papers search [-p PROJECT] [--max-results N]` *(deprecated)*

> **Deprecated**: Use `report reading-list` instead. This command still works but displays a deprecation notice. The reading list provides smarter curation, carry-over logic, TickTick integration, and vault-wide deduplication.

Searches ArXiv and Google Scholar for relevant papers.

**How it works**:
- Each `main_keyword` generates an independent ArXiv query (core scope)
- All `extra_keywords` are ORed together into one additional query (broadens search)
- Papers scored 0-10 by LLM for relevance against project context
- Papers with score >= threshold (default 5) are summarized and saved
- Auto-checks open research questions against new papers

**Output**:
- `Reference/<paper>.md` — Individual paper summaries (3 bullet points)
- `ArXiv_Digest/YYYY-MM-DD.md` — Daily digest with Highly Relevant (>=7) and Related (5-6) sections

**Flags**:
- `-p PROJECT` — Search for specific project (default: all projects)
- `--max-results N` — Max papers per query (default: from config)

#### `papers interests [-n NAME] [--max-results N]` *(deprecated)*

> **Deprecated**: Use `report reading-list` instead. Personal interests are now included automatically in the weekly reading list alongside project papers.

Same as `papers search` but for personal interest topics defined in config.

**Output**: `Project/idea/<interest>/ArXiv_Digest/YYYY-MM-DD.md`

**Flags**:
- `-n NAME` — Search specific interest (default: all interests)
- `--max-results N` — Max papers per query

#### `papers reference -p PROJECT [--backend claude|api] [--max-results N] [--years N] [--vault-only]`

Deep literature search combining vault annotations with web/ArXiv/Scholar search.

**Backends**:
- `claude` (default) — Single-pass literature survey via Claude CLI web search. Reads interest profile + vault paper list for deduplication, then generates organized Reference.md in one shot.
- `api` — Legacy multi-step pipeline: reads existing annotations, searches ArXiv/Scholar, groups papers by topic using LLM, generates organized `Reference.md`.

**Output**: `Reference.md` with sections like "Motion Synthesis Methods", "Diffusion Models", etc.

**Flags**:
- `-p PROJECT` — Required: project to analyze
- `--backend [claude|api]` — Backend to use (default: `claude`)
- `--max-results N` — Max papers per category (default: 20; `api` backend only)
- `--years N` — Limit search to last N years (default: 5; `api` backend only)
- `--vault-only` — Skip external search, only organize vault annotations (`api` backend only)

### Analysis

#### `analyze [-p PROJECT] [--deep] [--tough]`

8-step AI analysis pipeline for comprehensive research evaluation. `--deep` extends to up to 12 steps with iterative evidence-backed verification.

**Pipeline Steps (Standard — 8 steps)**:

| Step | Role | What it does |
|------|------|-------------|
| 1. Context Synthesis | context_builder | Combines project files, digests, tracker, previous analyses |
| 2. Problem Formulation | thinker | Mathematical framework, objectives, algorithm outline |
| 3. Adversarial Critique | evaluator | Finds logical gaps, missing baselines, weak novelty claims |
| 4. Refined Formulation | thinker | Rewrites formulation addressing all critique points |
| 5. Novelty Assessment | evaluator | Rates Low/Moderate/High/Very High, compares against literature |
| 6. Novelty Pivot | thinker | **Conditional**: triggered only if novelty is Low/Moderate |
| 7. Experiment Design | evaluator | Feasibility, baselines, metrics, expected results |
| 8. Suggestions | thinker | Concrete next steps, guidance on open questions |

**Additional Deep Mode Steps (up to 4 extra)**:

After step 4, `--deep` activates an iterative generate-verify-revise loop:

| Step | Role | What it does |
|------|------|-------------|
| 4b. Evidence Gathering | evaluator | Vault search via qmd, smart triage (vault-only vs ArXiv), conditional ArXiv search + full PDF download |
| 4c. Verification | evaluator | Scores formulation on 5-criterion rubric (math rigor, novelty, feasibility, evidence support, gap coverage). Verdict: PASS or REVISE |
| 4d. Round 2 Formulation | thinker | **Conditional (REVISE only)**: Re-formulates incorporating evidence + verification feedback |
| 4e. Round 2 Verification | evaluator | **Conditional (REVISE only)**: Light re-check of revised formulation |

Steps 5-8 then use the improved formulation + evidence dossier as additional context.

**Evidence Triage Logic**: The evaluator decides whether existing vault evidence is sufficient or if new ArXiv papers are needed. If ArXiv is searched, the top 3 papers are downloaded as full PDFs and included in the evidence dossier. All vault references use `[[wikilink]]` format for Obsidian clickability.

**Context Sources** (auto-loaded):
- 1. AI_Context.md (comprehensive project summary)
- 2. Project Tracker.md (with resolved wikilinks)
- ArXiv digests (last 5)
- Previous analyses (last 2-3, full text + evolution summary)
- 3. Reference.md (full content, no wikilink resolution)
- Open questions from 4. Questions.md
- Related vault annotations (via qmd semantic search with fallback to keyword matching)

**Output**: `AI_Analysis/YYYY-MM-DD.md` — standard mode has 8 sections; deep mode adds Evidence Dossier, Verification (Round 1), and conditionally Round 2 formulation + verification sections

**Flags**:
- `-p PROJECT` — Analyze specific project (default: all projects)
- `--deep` — Iterative analysis with evidence gathering, rubric-based verification, and conditional Round 2 re-formulation (up to 12 steps)
- `--tough` — NeurIPS/ICML harsh reviewer persona for critique step (brutal honesty)
- `--deep --tough` — Combines both: iterative evidence-backed analysis with harsh critique

### Chat

#### `chat -p PROJECT [--role ROLE] [--deep] [--backend BACKEND] [--evaluate]`

Interactive research discussion with full project context.

**Context Loaded**:
- 1. AI_Context.md (comprehensive project summary)
- 2. Project Tracker.md (with resolved wikilinks)
- 3. Reference.md (full content, no wikilink resolution)
- ArXiv digests (last 5 files)
- Open questions from 4. Questions.md

**AI Vault Access**:

The AI can request additional context on-demand by placing tags at the end of responses:
- `<<LOOKUP: Paper Name>>` — loads full content from Reference/ or Annotations/
- `<<SEARCH: query>>` — performs qmd semantic search across entire vault
- `<<ARXIV: search query>>` — searches ArXiv for recent papers (top 5, relevance-sorted, 3-year window). Use for topics not covered in the vault or to verify claims against current literature. No LLM scoring overhead.

System fetches content and includes in next conversation turn. Researcher can still manually use `/add [[Paper]]`.

**Chat Commands**:

| Command | Description |
|---------|-------------|
| `/add <url>` | Fetch web page content and add to conversation context |
| `/add [[Paper Name]]` | Load paper from vault `Annotations/` folder |
| `/add filename.md` | Load any vault file by name |
| `/challenge` | **(deep mode)** Critique your last statement adversarially |
| `/decompose [topic]` | **(deep mode)** Break topic into sub-problems |
| `/evidence <claim>` | **(deep mode)** Search context for supporting/contradicting evidence |
| `/idea` | **(deep mode)** Generate novel research ideas from discussion |
| `/save` | Save conversation to `AI_Discussion/YYYY-MM-DD_HHMM.md` |
| `/role <name>` | Switch LLM role mid-chat (e.g., `/role thinker`) |
| `/refresh` | Reload all context files (picks up changes from Obsidian) |
| `/clear` | Clear conversation history |
| `/exit` | End chat session |

**Flags**:
- `-p PROJECT` — Required: project to discuss
- `--role ROLE` — Start with specific LLM role (default: thinker)
- `--deep` — Enable adversarial Socratic discussion mode
- `--backend [api|gemini|claude]` — Chat backend. Default from config (`chat.default_backend`, falls back to `gemini`). `gemini`/`claude` use CLI passthrough with built-in web search, file reading, and code execution. `api` uses the existing role-based LLM API with `<<LOOKUP>>`/`<<SEARCH>>`/`<<ARXIV>>` tags.
- `--evaluate` — Dual-AI evaluate mode. Primary backend answers (using `-p` passthrough), secondary backend critiques the answer. Both responses shown side by side. Configure backends with `chat.evaluate_primary` and `chat.evaluate_secondary` in config. Supports `/save`.

### Memory

#### `memory show [-p PROJECT]`

Displays persistent AI context summary:
- Last update timestamp
- Paper count in digests
- Recent significant changes
- Key project themes
- Open questions

**Flags**:
- `-p PROJECT` — Show specific project (default: all projects)

#### `memory update [-p PROJECT]`

Regenerates `1. AI_Context.md` from project files.

**Process**:
1. Reads **full** `0. Idea.md` and all notes in `Progression/` folder (no truncation, highest priority)
2. Reads other project files (Experiment.md, 5. TODO.md, etc.) with 1500 char limit each
3. Total context budget: 15,000 chars
4. Uses `thinker` role (GPT-4o) for high-quality summarization
5. Generates ~1500 word summary covering:
   - Research goals and motivation
   - Current methodology
   - Project status and progress
   - Open questions and challenges
   - Related work and positioning
   - Evolution over time

**Output**: `1. AI_Context.md` (comprehensive project summary)

**Flags**:
- `-p PROJECT` — Update specific project (default: all projects)

### Idea Management

#### `idea list`

Displays table of all ideas in `Project/idea/potential/`:

```
Name                Status      Tags              Related Interests
dance-style-synth   Exploring   motion, dance     motion-generation
```

Shows: status (frontmatter property), tags, related interest topics.

#### `idea new NAME`

Creates idea note from template in `Project/idea/potential/`.

**Template Sections**:
- **Core Intuition** — One-paragraph vision
- **Problem** — What gap does this address?
- **Approach Sketch** — High-level method outline
- **Related Work** — Relevant papers/projects
- **Open Questions** — Uncertainties to resolve
- **Notes** — Freeform thoughts

**Usage**: `ai-secretary idea new "dance-style-synthesis"`

#### `idea develop NAME [--role ROLE]`

Adversarial chat session for stress-testing an idea.

**Context Loaded**:
- Idea note content
- ALL interest digests (ArXiv papers for all configured interests)
- Matched vault annotations (by idea keywords)
- Extracted questions related to the idea

**AI Vault Access**: Same as `chat` — AI can use `<<LOOKUP: Paper>>`, `<<SEARCH: query>>`, and `<<ARXIV: query>>` tags for on-demand context.

**Chat Commands**:
- `/promote` — Shortcut to promote idea to project
- `/save` — Save conversation to idea folder
- `/refresh` — Reload idea note and context
- `/clear` — Clear conversation
- `/exit` — End session

**Flags**:
- `--role ROLE` — LLM role for discussion (default: evaluator)
- `--backend [api|gemini|claude]` — Same as `chat --backend`. Selects the CLI or API backend for the session. Default from `chat.default_backend` in config.

**Usage**: `ai-secretary idea develop "dance-style-synthesis"`

#### `idea promote NAME -n PROJECT [--no-search] [--no-auto]`

Promotes idea to full project structure with automated setup.

**Creates**:
- `Project/{PROJECT}/` folder
- `0. Idea.md` (seeded from idea note)
- `2. Project Tracker.md` (from template)
- `3. Reference.md` (empty, populated by auto-search)
- `5. TODO.md` (starter tasks)
- Output folders: `Reference/`, `ArXiv_Digest/`, `AI_Analysis/`, `Progression/`, `Info/`

**Automated Post-Promotion Pipeline** (runs by default):

| Step | What it does |
|------|-------------|
| 1. Keyword Extraction | LLM extracts `main_keywords` and `extra_keywords` from idea content, saves to `config.yaml`, displays for review |
| 2. Literature Search | Runs `papers reference` (3-year window, ArXiv + Scholar), scores relevance, summarizes papers, writes `Reference/*.md` pages and organized `3. Reference.md` |
| 3. AI Context | Runs `memory update` to generate `1. AI_Context.md` from project files |

When promoted via `/promote` inside `idea develop`, discussion history is also included in keyword extraction for richer context.

**Flags**:
- `-n PROJECT` — Required: name for the new project
- `--no-search` — Skip step 2 (paper search), still runs keywords + context
- `--no-auto` — Skip all automation (old behavior: just creates folder structure)

**Usage**:
```bash
# Full automated promote (default)
ai-secretary idea promote "dance-style-synthesis" -n "Dance Motion Generation"

# Skip paper search (faster, just keywords + context)
ai-secretary idea promote "dance-style-synthesis" -n "Dance Motion Generation" --no-search

# Old behavior (no automation)
ai-secretary idea promote "dance-style-synthesis" -n "Dance Motion Generation" --no-auto
```

### Research Questions

#### `questions show [-p PROJECT]`

Displays table with status indicators:

```
[ ] How can we disentangle style from content in motion?
[~] What loss functions work for motion quality?
[x] Can diffusion models generate diverse motions?
```

**Status**:
- `[ ]` — Open (unanswered)
- `[~]` — Partial (some progress)
- `[x]` — Answered (resolved)

**Flags**:
- `-p PROJECT` — Show specific project (default: all projects)

#### `questions extract [-p PROJECT]`

Auto-extracts research questions from:
- 0. Idea.md (questions in bullet points or dedicated sections, with fallback to legacy Idea.md)
- AI_Analysis files (open questions, future work sections)

**Filtering**:
- Removes rhetorical questions ("What if...", "Could we...")
- Removes trivial/implementation questions
- Deduplicates similar questions
- Preserves context (source file, section)

**Output**: Updates `Questions.md` with extracted questions (defaults to "open" status)

**Flags**:
- `-p PROJECT` — Extract for specific project (default: all projects)

#### `questions add -p PROJECT "QUESTION"`

Manually adds a research question.

**Usage**: `ai-secretary questions add -p "Motion" "How to preserve temporal coherence in edited motions?"`

#### `questions check [-p PROJECT]`

LLM checks open questions against recent ArXiv digests.

**Process**:
1. Loads open/partial questions from Questions.md
2. Loads recent ArXiv digests (last 10 files)
3. For each question, LLM searches papers for relevant findings
4. Reports matches with: paper title, relevance, evidence excerpt, confidence

**Output**: Terminal report + optional update to Questions.md with links to relevant papers

**Flags**:
- `-p PROJECT` — Check specific project (default: all projects)

**Integration**: Automatically runs after `papers search` to match new papers against questions.

### Vault Utilities

#### `vault setup`

Interactive vault configuration setup. Sets vault path in config.

#### `vault move SRC DEST`

Move a note and update all wikilinks pointing to it.

**Usage**: `ai-secretary vault move "Old Name" "New Name"`

#### `vault batch-move PATTERN DEST`

Bulk move notes matching glob pattern.

**Usage**: `ai-secretary vault batch-move "Motion/*.md" "3D Motion/"`

#### `vault backlinks NOTE`

Find all notes with wikilinks pointing to specified note.

**Usage**: `ai-secretary vault backlinks "Dance Motion Generation"`

#### `vault orphans [-p PROJECT]`

Find notes with no incoming wikilinks.

**Flags**:
- `-p PROJECT` — Search within specific project folder

#### `vault stats`

Display note counts per folder:

```
Folder              Notes
Project/            42
Annotations/        156
Reference/          89
```

#### `vault open NOTE [-s SECTION]`

Open note in default Obsidian vault.

**Flags**:
- `-s SECTION` — Scroll to specific section heading

#### `vault index [--force]`

Build search index for fast vault-wide search.

**Flags**:
- `--force` — Rebuild index even if exists

#### `vault search QUERY [--mode]`

Search vault with various modes:

**Modes**:
- `full` — Full-text search (default)
- `title` — Search note titles only
- `tag` — Search by tag
- `wikilink` — Search wikilink targets

**Usage**: `ai-secretary vault search "diffusion model" --mode full`

---

## Project Tracker

The `2. Project Tracker.md` file is a manually-maintained note that provides rich context about current research state.

**Created by**: `idea promote` (automatically) or manually from `Template/Project Tracker.md` template.

**Read by**: `analyze`, `chat`, `chat --deep` (and `/refresh` reloads it).

### Structure

**Frontmatter**:
```yaml
---
type: tracker
project: "Project Name"
phase: Formulating  # Exploring/Formulating/Implementing/Experimenting/Writing/Under Review/Revising/Paused/Done
last_updated: 2026-02-11
target_conference: CVPR 2026       # Optional: shown in dashboard Target column
deadline: 2026-03-21               # Optional: ISO date, shown with countdown in dashboard
deadline_type: camera-ready        # Optional: submission/camera-ready/rebuttal/notification
notification_date: 2026-02-15      # Optional: acceptance notification date
---
```

**Sections**:

| Section | Purpose |
|---------|---------|
| **Current Focus** | What you're actively working on right now |
| **Recent Progress** | Bullet points of recent developments and changes |
| **Key Decisions Made** | Important choices with rationale |
| **Blockers & Issues** | Current obstacles preventing progress |
| **Next Steps** | Prioritized action list for immediate future |
| **Experiment Log** | Table: Date \| Experiment \| Result \| Insight |
| **Method Evolution** | How your approach has changed over time |
| **Notes** | Freeform observations and thoughts |

### Wikilink Resolution

Any `[[wikilinks]]` in the tracker are automatically resolved — the AI reads the linked pages too.

**Skip reading**: Add `(Don't Read)` after a link to prevent auto-loading:
```
[[Some Long Paper]] (Don't Read)
```

**Use cases**:
- Link to specific experiments: `[[Experiment Log/2026-02-10]]`
- Reference key papers: `[[Reference/Smith2024_DiffusionMotion]]`
- Link to external resources: `[[Setup Instructions]]` (Don't Read)

---

## LLM Roles

Each role has a specialized persona and default model assignment. Configurable in `~/.ai-secretary/config.yaml`.

| Role | Purpose | Default Model | Temperature |
|------|---------|---------------|-------------|
| `searcher` | Paper relevance scoring (0-10 scale) | Gemini Flash | 0.3 |
| `summarizer` | Paper summarization (3 bullet points) | Gemini Flash | 0.5 |
| `connector` | Cross-paper connection finding | GPT-4o-mini | 0.6 |
| `thinker` | Deep analysis, math framework, suggestions | GPT-4o | 0.7 |
| `evaluator` | Novelty assessment, critique, experiments | GPT-4o-mini | 0.4 |
| `context_builder` | Project state summarization | Gemini Flash | 0.5 |

**Persona files**: `~/.ai-secretary/personas/<role>.md` (editable plain markdown)

**Role switching**: Use `--role` flag or `/role` command in chat to override default.

---

## Output Files

All output uses Obsidian-compatible markdown with YAML frontmatter, `[[wikilinks]]`, callouts, and LaTeX.

| File | Location | Generated by | Format |
|------|----------|-------------|--------|
| Paper reference | `Reference/<paper>.md` | `papers search`, `papers reference` | 3 bullet points (What/How/Relevance) |
| ArXiv digest | `ArXiv_Digest/YYYY-MM-DD.md` | `papers search`, `papers interests` | Highly Relevant (>=7) + Related (5-6) sections |
| Analysis report | `AI_Analysis/YYYY-MM-DD.md` | `analyze` | 8-12 step pipeline + evolution tracking |
| AI context | `1. AI_Context.md` | `memory update` | ~1500 word project summary |
| Chat transcript | `AI_Discussion/YYYY-MM-DD_HHMM.md` | `chat` → `/save` | Conversation with context metadata |
| Research questions | `4. Questions.md` | `questions extract` | Table with status + source |
| Project tracker | `2. Project Tracker.md` | `idea promote` (or manual) | Structured status note |
| Organized references | `3. Reference.md` | `papers reference` | Categorized paper list with `[[wikilinks]]` |
| Idea file | `0. Idea.md` | Manual or `idea promote` | Research ideas and motivation |
| TODO list | `5. TODO.md` | Manual | Task tracking |
| Progression notes | `Progression/*.md` | Manual | Daily progress logs |
| Weekly reading list | `1. Report/Reading_List/YYYY-WNN.md` | `report reading-list` | Per-section curated papers with carry-over |
| Daily report | `1. Report/1.Daily/YYYY-MM-DD.md` | `report daily` | Deadlines, priorities, TickTick tasks, AI insights |
| Weekly report | `1. Report/2.Weekly/YYYY-WNN.md` | `report weekly` | Retrospective, project status, reading progress, AI insights |
| Monthly report | `1. Report/3.Monthly/YYYY-MM.md` | `report monthly` | Velocity metrics, project progress, strategic recommendations |
| Interest profile | `~/.ai-secretary/interest_profile.md` | `profile update` | Topic-organized interest levels + key papers |

### Obsidian Markdown Features

**Wikilinks**: `[[Paper Name]]`, `[[Note#Section]]`

**Callouts**:
```markdown
> [!note] Key Finding
> This is important context.

> [!idea] Research Direction
> Potential avenue for exploration.

> [!warning] Known Issue
> Be aware of this limitation.
```

**LaTeX Math**:
- Inline: `$\mathbf{x}_t = \sqrt{\alpha_t} \mathbf{x}_0 + \sqrt{1-\alpha_t} \epsilon$`
- Block:
```
$$
\mathcal{L} = \mathbb{E}_{t,\mathbf{x}_0,\epsilon} \left[ \| \epsilon - \epsilon_\theta(\mathbf{x}_t, t) \|^2 \right]
$$
```

---

## Search Strategy

### Query Construction

**main_keywords**: Each generates an **independent** ArXiv query (core scope)
**extra_keywords**: All ORed together into **one additional** query (broadens search)

**Example**:
```yaml
projects:
  - name: "Dance Motion Generation"
    main_keywords:
      - "dance motion generation"
      - "human motion synthesis"
    extra_keywords:
      - "text-to-motion"
      - "diffusion editing"
```

**Queries generated**:
1. `"dance motion generation" AND ("motion" OR "generation" OR "deep learning")`
2. `"human motion synthesis" AND ("motion" OR "generation" OR "deep learning")`
3. `("text-to-motion" OR "diffusion editing") AND ("motion" OR "generation")`

Total: **3 queries**

### Relevance Scoring

Papers are scored 0-10 by LLM (`searcher` role) against project context:
- Project name
- Main keywords
- Idea.md summary
- Recent analysis themes

**Scoring Scale**:
- **0-4**: Not relevant (filtered out)
- **5-6**: Related (included in "Related Papers" section)
- **7-10**: Highly relevant (included in "Highly Relevant" section)

**Threshold**: Configurable in config.yaml (default: 5)

### Digest Organization

**ArXiv_Digest/YYYY-MM-DD.md** structure:

1. **Highly Relevant** (score >= 7)
   - Paper title as `[[wikilink]]`
   - Relevance score
   - 3 bullet points: What/How/Relevance

2. **Connections** (if found)
   - Papers linked via `[[wikilinks]]`
   - Connection description
   - Confidence level (as indented bullets)

3. **Related Papers** (score 5-6)
   - Paper title as `[[wikilink]]`
   - Relevance score
   - 3 bullet points: What/How/Relevance

### Search Sources

Configured per project in config.yaml:

```yaml
search_sources:
  - arxiv
  - scholar  # Google Scholar (can be rate-limited)
```

**ArXiv**: Fast, reliable, CS/AI focused
**Scholar**: Broader coverage, can be slow/rate-limited

---

## Configuration

### Config File Location

`~/.ai-secretary/config.yaml`

### Key Sections

#### Vault
```yaml
vault_path: "/Users/username/Obsidian/Research Vault"
```

#### API Keys
```yaml
api_keys:
  gemini: "YOUR_KEY_HERE"  # Also reads GEMINI_API_KEY env var
  openai: "YOUR_KEY_HERE"  # Also reads OPENAI_API_KEY env var
```

#### Roles
```yaml
roles:
  thinker:
    provider: "openai"
    model: "gpt-4o"
    temperature: 0.7
    persona_file: "thinker.md"
```

#### ArXiv Settings
```yaml
arxiv:
  categories:
    - "cs.CV"
    - "cs.LG"
    - "cs.AI"
  search_window_days: 30
  max_results_per_project: 50
  relevance_threshold: 5
  search_sources:
    - "arxiv"
    - "scholar"
```

#### Projects
```yaml
projects:
  - name: "Dance Motion Generation"
    main_keywords:
      - "dance motion generation"
      - "human motion synthesis"
    extra_keywords:
      - "text-to-motion"
      - "diffusion editing"
    categories:
      - "cs.CV"
      - "cs.GR"
```

#### Interests
```yaml
interests:
  - name: "motion-generation"
    keywords:
      - "human motion generation"
      - "motion synthesis"
  - name: "active-inference"
    keywords:
      - "active inference"
      - "free energy principle"
```

#### Output Folders
```yaml
output:
  arxiv_digest_folder: "ArXiv_Digest"
  analysis_folder: "AI_Analysis"
  context_file: "1. AI_Context.md"
  questions_file: "4. Questions.md"
  idea_potential_folder: "idea/potential"
  discussion_folder: "AI_Discussion"
  template_folder: "Template"
  tracker_file: "2. Project Tracker.md"
  idea_file: "0. Idea.md"
  reference_file: "3. Reference.md"
  todo_file: "5. TODO.md"
  progression_folder: "Progression"
  info_folder: "Info"
```

### Auto-Discovery

`config sync` scans `Project/` folder and suggests keywords:

1. Finds all project folders with `Idea.md`
2. Uses LLM to extract main themes
3. Suggests 2-3 main_keywords + 3-5 extra_keywords
4. Shows diff and asks for confirmation
5. Updates config.yaml

---

## Integration Points

### Question Tracking Integration

Research questions are automatically integrated into:

1. **analyze** (step 8: Suggestions)
   - Open questions loaded as context
   - Suggestions explicitly address relevant questions
   - Marks questions as "partial" or "answered" if progress made

2. **papers search** (post-digest check)
   - Automatically runs `questions check` after generating digest
   - Matches new papers against open questions
   - Reports findings in terminal

3. **chat** (system prompt)
   - Open questions loaded into context
   - AI can reference questions in discussion
   - Use `/refresh` to reload updated questions

4. **idea develop** (system prompt)
   - Questions related to idea topic loaded
   - Helps identify gaps in idea formulation
   - Guides adversarial questioning

### Project Tracker Integration

Project Tracker is loaded (with wikilink resolution) in:

- `analyze` — All steps use tracker context
- `chat` — Available via `/refresh`
- `chat --deep` — Used to guide adversarial questioning

### TickTick Sync Integration

TickTick is bidirectionally integrated with the vault:

1. **report reading-list** (read-only)
   - TickTick tasks tagged "Reading" are included in the reading list generation context
   - Ensures TickTick-assigned papers appear in weekly list

2. **report daily** (read-only)
   - Loads overdue tasks, tasks due today, and high-priority items from TickTick
   - Included in AI insights context for prioritized action planning

3. **report weekly** (read-only)
   - Loads completed tasks for the week from TickTick
   - Compares completed vs. open tasks for weekly summary

4. **report monthly** (read-only)
   - Loads 30-day completed tasks from TickTick
   - Used for monthly productivity metrics

5. **ticktick sync** (write to TickTick)
   - `--reading-list`: Pushes unchecked reading items to TickTick as tasks
   - `--completions`: Detects vault completions and marks TickTick tasks as done

6. **ticktick sync --from-ticktick** (write to vault)
   - Completed TickTick Reading tasks → checks off items in latest Reading_List markdown
   - Uses case-insensitive title matching

### Evolution Tracking

Analysis reports track project evolution:

- **Short-term**: Compares current vs. previous analysis (1-2 reports back)
- **Long-term**: Summarizes major shifts across all analyses
- **Sections**: Changes in problem formulation, method, novelty assessment, experiments
- **Output**: Dedicated "Evolution Summary" section in analysis report

---

## Paper Summary Format

All paper summaries follow 3-bullet-point structure:

**Template**:
```markdown
## [[Author2024_ShortTitle]]

**Relevance**: 8/10

- **What**: [One sentence describing core contribution]
- **How**: [One sentence describing key method/architecture]
- **Relevance**: [One sentence connecting to researcher's project]
```

**Example**:
```markdown
## [[Tevet2023_MotionDiffuse]]

**Relevance**: 9/10

- **What**: Introduces a transformer-based diffusion model for text-to-motion generation with high sample quality and diversity.
- **How**: Uses classifier-free guidance and geometric losses to preserve motion naturalness while conditioning on text descriptions.
- **Relevance**: Directly applicable to dance generation project; geometric losses could help preserve dance style constraints.
```

---

## Tips & Best Practices

### For Idea Track

1. Start broad with interests configuration
2. Review interest digests weekly to spot emerging trends
3. Create idea notes early — don't wait for full clarity
4. Use `idea develop` to stress-test assumptions before committing
5. Promote to project only when core intuition is solid
6. After promote, review the extracted keywords in config.yaml — adjust if needed before next search

### For Project Track

1. Keep Project Tracker.md updated — it's the AI's primary status source
2. Run `memory update` after major changes to Idea.md or Progression.md
3. Use `analyze --tough` periodically to get honest assessment
4. Run `papers reference` when starting new project phase (updates organized view)
5. Extract questions regularly (`questions extract`) to track knowledge gaps

### For Paper Management

1. Set relevance_threshold higher (6-7) for focused projects, lower (4-5) for exploratory
2. Use extra_keywords liberally — they cast a wide net without polluting main searches
3. Review digests in Obsidian, add notes directly to Reference pages
4. Use `[[wikilinks]]` in your notes — AI reads them automatically
5. Mark unread papers with `(Don't Read)` in tracker to avoid context bloat

### For Chat Sessions

1. Use `/add [[Paper]]` to bring specific papers into discussion
2. In `--deep` mode, let the AI challenge you — best ideas come from defense
3. Save important conversations with `/save` for future reference
4. Use `/refresh` after editing files in Obsidian to reload context
5. Switch roles (`/role thinker`) when you need different perspective

### For Analysis

1. Run `analyze` regularly (weekly for active projects)
2. Use `--deep` for iterative evidence-backed verification — best for solidifying formulations
3. Use `--tough` when preparing for paper submission (harsh reviewer)
4. Use `--deep --tough` for maximum rigor: evidence gathering + NeurIPS-level critique
5. Review evolution tracking section to see long-term progress
6. Check Evidence Dossier section (deep mode) for newly discovered relevant papers
7. Address suggestions in next iteration — track in Project Tracker

---

## Troubleshooting

### Common Issues

**API Rate Limits**:
- Google Scholar can rate-limit aggressively
- Solution: Use `search_sources: ["arxiv"]` in config, or reduce frequency

**Empty Digests**:
- Check relevance_threshold (might be too high)
- Verify keywords match actual paper terminology
- Run `config update` to refine keywords based on recent papers

**Context Too Large**:
- Add `(Don't Read)` after non-essential `[[wikilinks]]` in Project Tracker
- Reduce number of digests loaded (edit context.py)
- Split large Idea.md into sections

**Slow Analysis**:
- Use faster models for non-critical roles (Gemini Flash for summarizer)
- Skip `--deep` flag for routine analyses
- Reduce context by trimming old digests

**Missing Questions**:
- Questions must be in specific format (see `questions extract` filtering rules)
- Manually add with `questions add` if auto-extraction misses
- Check Questions.md source column to see what was found

### Getting Help

- Check config: `ai-secretary config show`
- Review recent digests for paper coverage
- Examine AI_Analysis reports for quality
- Check `~/.ai-secretary/config.yaml` syntax (must be valid YAML)

---

## Version History

**v2.8** (2026-03-15):
- Reflection System: Daily and weekly reports now include a `## Reflection` section for manual journaling. Yesterday's reflection feeds into today's AI insights. Weekly report aggregates daily reflections for next-week planning.
- TickTick → Vault reverse sync: `ticktick sync --from-ticktick` checks off reading list items when completed in TickTick. Default `--all` now includes this direction.
- Enhanced AI insights: Daily AI now generates "Today's Priority" + "Suggested Tasks" (3-5 checkbox items) + "Warnings". Weekly AI generates "Next Week's Plan" with 5-7 project-specific checkbox tasks.
- TickTick OAuth scopes updated to include write permissions. Users should re-run `ticktick setup`.

**v2.7** (2026-03-15):
- Enhanced Daily Report: `report daily` now includes TickTick task integration (overdue, due today, high priority) and Claude CLI-powered AI insights (prioritized action plan, warnings, suggested schedule). New `--no-ai` flag to skip AI insights.
- Weekly Report: new `report weekly` generates a retrospective with completed tasks, vault activity, project status, reading progress, TickTick summary, calendar lookahead, and Claude CLI AI insights. `--no-ai` flag available. Output: `1. Report/2.Weekly/YYYY-WNN.md`.
- Monthly Report: new `report monthly` generates research velocity metrics, per-project progress, 30-day TickTick summary, monthly reading digest, Claude CLI AI insights with strategic recommendations, and auto-generated goals for next month. `--no-ai` flag available. Output: `1. Report/3.Monthly/YYYY-MM.md`.
- TickTick Sync: new `ticktick sync` command with bidirectional sync. `--reading-list` pushes unchecked reading list items to TickTick. `--completions` marks completed vault papers as done in TickTick. `--all` (default) runs both. Title-based deduplication prevents duplicates.
- TickTick module extended: write operations (create_task, complete_task, delete_task), new query helpers (get_all_tasks, get_tasks_due_today, get_overdue_tasks, get_completed_tasks), reading list sync (sync_reading_list_to_ticktick), task search (find_task_by_title, search_tasks_local).
- New `reports.py` module: extracted report generation logic from cli.py into dedicated module with shared helpers for project data gathering, TickTick context, vault activity, and Claude CLI integration.

**v2.6** (2026-03-15):
- Interest Profile system: `profile update [--full]` scans reading history (Annotations + Reference/Complete) and generates/updates `~/.ai-secretary/interest_profile.md` with gradient-style incremental updates (ADD/BOOST/KEEP/DEMOTE). Symlinked to vault `Agent/interest_profile.md`.
- Weekly Reading List: `report reading-list` generates curated weekly list via Claude CLI web search. Organized by TickTick → Projects → Interests → General → Exploratory. Smart carry-over (1w keep, 2w deprioritize, 3w drop). Deduplicates against ~500+ vault papers via ArXiv ID + normalized title matching. Output: `1. Report/Reading_List/YYYY-WNN.md`.
- Daily Report: `report daily` generates morning briefing with deadlines, priorities, paper status, and today's reading from the weekly list. Output: `1. Report/1.Daily/YYYY-MM-DD.md`.
- TickTick Integration: `ticktick setup` (OAuth2) and `ticktick reading` (show tagged tasks). Reading tasks auto-included in weekly reading list generation.
- `papers reference` new `--backend` flag: `--backend claude` (default, single-pass Claude CLI web search) or `--backend api` (legacy multi-step pipeline). Claude backend uses interest profile + vault dedup.
- `papers search` and `papers interests` deprecated with notice; replaced by `report reading-list`.

**v2.5** (2026-03-14):
- Automated `idea promote` pipeline: keyword extraction (LLM), literature search (3-year window), and AI context generation run automatically after project creation
- New flags: `--no-search` (skip paper search), `--no-auto` (skip all automation)
- `/promote` in `idea develop` also runs full automation with discussion context included

**v2.4** (2026-02-12):
- Live ArXiv search in chat: `<<ARXIV: query>>` tag for on-demand ArXiv search during chat, deep chat, and idea develop sessions
- New `search_arxiv_chat()` function: standalone ArXiv search (no LLM scoring, relevance-sorted, 3-year window, 5 results)
- Updated system prompts for chat, deep chat, and idea develop to document the new tag

**v2.3** (2026-02-12):
- Deep iterative analysis: `--deep` now runs 2-round generate-verify-revise pipeline (up to 12 steps)
- Smart evidence triage: LLM decides vault-only vs ArXiv search, avoids redundant searches
- Rubric-based verification: 5 criteria (math rigor, novelty, feasibility, evidence support, gap coverage)
- Conditional Round 2: re-formulation + re-verification only on REVISE verdict
- Full PDF download for top 3 ArXiv evidence papers (no truncation)
- Evidence dossier with `[[wikilink]]` vault references in output
- New IdeaAnalysis fields: verification_text, evidence_dossier, evidence_papers
- New prompts: EVIDENCE_TRIAGE, VERIFICATION_RUBRIC, EVIDENCE_REFORMULATION, LIGHT_VERIFICATION

**v2.2** (2026-02-12):
- Vault reorganization: numbered file prefixes (`0. Idea.md`, `1. AI_Context.md`, etc.)
- Progression.md → Progression/ folder for daily notes
- New Info/ folder for miscellaneous files
- Smart context loading: `3. Reference.md` loaded in full (no truncation)
- AI vault access: `<<LOOKUP: Paper>>` and `<<SEARCH: query>>` tags for on-demand context via qmd semantic search
- Analyze context: no longer reads all project files (AI_Context already has summary), annotations via qmd semantic search

**v2.1** (2026-02-11):
- Added Project Tracker with wikilink resolution
- Expanded analysis pipeline to 8 steps (added adversarial critique, refined formulation, novelty pivot)
- Added `--tough` flag for harsh reviewer mode
- Added research question tracking commands
- Added `idea` commands for early-stage exploration
- Added `chat --deep` with adversarial Socratic discussion
- Added `papers reference` for deep literature organization

**v2.0** (2026-02-08):
- Multi-step analysis pipeline (5 steps)
- Role-based LLM routing with personas
- AI_Context.md generation with `thinker` role
- Chat context expansion (3 sources)
- Paper summary format standardization (3 bullets)
- LLM-based relevance scoring

**v1.0** (Initial release):
- ArXiv + Google Scholar search
- Basic paper summarization
- Obsidian integration
- Project configuration
