# AI Secretary — Function Reference

This document describes what the AI Secretary system can do. It is a pure capability reference with no installation, configuration, or setup instructions.

---

## Paper Search

### Search All Projects
`ai-secretary papers search`

Searches ArXiv and Google Scholar for papers matching configured project keywords. Each project's main_keyword generates independent queries; extra_keywords are ORed together for broader results. Papers are scored 0-10 by LLM for relevance and filtered against a threshold. Papers below threshold are discarded; papers at or above threshold are written as individual Reference pages and consolidated into a daily digest.

**Deduplication**: Automatically deduplicates against existing papers in `Zotero.bib` and previously annotated papers.

**Output**:
- `Project/<Name>/Reference/YYYY_Title_Author.md` — Individual paper summary pages with YAML frontmatter (date, type, project, authors, year, relevance)
- `Project/<Name>/ArXiv_Digest/YYYY-MM-DD.md` — Consolidated daily digest with wikilinks and search keywords used

### Search Single Project
`ai-secretary papers search -p "Project Name"`

Searches only the specified project. Useful when refining keywords for a specific research direction.

### Override Result Limit
`ai-secretary papers search --max-results N`

Overrides the configured max results per project. Use when you want more or fewer results than the default.

### Search Personal Interests
`ai-secretary papers interests`

Searches papers for all configured personal interest topics (future project ideas). Creates output under `Project/idea/<Interest>/` with the same Reference and Digest structure as project searches.

### Search Specific Interest
`ai-secretary papers interests -n "Interest Name"`

Searches papers for a single personal interest.

---

## Idea Analysis

### Analyze All Projects
`ai-secretary analyze`

Runs a complete 5-step analysis pipeline for every configured project. Each project receives an independent analysis with full context.

**Output**: `Project/<Name>/AI_Analysis/YYYY-MM-DD.md` — Full analysis report

### Analyze Single Project
`ai-secretary analyze -p "Project Name"`

Runs the analysis pipeline for one project only.

### Deep Mode
`ai-secretary analyze --deep`

Runs the same 5-step pipeline with increased mathematical rigor and larger token budgets. Produces more detailed theoretical analysis, convergence proofs (where applicable), complexity analysis, and deeper connections to established theory.

### Pipeline Steps

**Step 1: Context Synthesis** — Combines project files (Idea.md prioritized), recent papers from Reference folder, persistent AI_Context.md, and previous analysis into a focused research state brief.

**Step 2: Problem Formulation** — Derives a precise mathematical framework with objective functions, key equations, formal constraints, and pseudocode algorithm. Deep mode includes theoretical analysis (convergence, complexity, information-theoretic interpretation).

**Step 3: Novelty Assessment** — Compares proposed approach against recent literature and researcher's existing collection. Rates novelty from Low to Very High. Identifies the precise delta from existing work and gaps filled.

**Step 4: Experiment Design** — Plans feasibility (data, compute, implementation), ablations to isolate each contribution, baselines with justification, evaluation metrics, and expected results with failure modes.

**Step 5: Suggestions** — Proposes concrete next steps to strengthen novelty, improve the method, expand scope, and identifies immediate actions for the next week.

### Context Sources

All context is automatically resolved:
- Project files with priority sorting (Idea.md > experiments/results > references)
- Reference.md with [[wikilinks]] resolved from Annotations/ folder
- Recent papers from Reference/*.md (up to 20 most recent)
- AI_Context.md for persistent memory across sessions
- Previous AI_Analysis/*.md for evolution tracking

---

## Interactive Chat

### Start Chat Session
`ai-secretary chat -p "Project Name"`

Begins an interactive discussion with full project context pre-loaded. The AI takes on a research advisor role with deep knowledge of the project.

### Use Specific Role
`ai-secretary chat -p "Project Name" --role evaluator`

Starts chat using a specific LLM role. Available roles include thinker, evaluator, connector, and others defined in configuration.

### Chat Commands

| Command | Description |
|---------|-------------|
| `/add <url>` | Fetch web page, extract text, add to conversation context |
| `/add [[Paper Name]]` | Load paper from vault Annotations/ folder |
| `/add <filename>` | Load markdown file from current vault |
| `/save` | Save entire conversation to `Project/<Name>/AI_Discussion/YYYY-MM-DD_HHMM.md` |
| `/role <name>` | Switch to a different LLM role mid-conversation |
| `/refresh` | Reload all project context from vault (picks up new files, papers) |
| `/clear` | Clear conversation history (keeps context) |
| `/help` | Display command reference |
| `/exit` or `/quit` | End chat session |

### Automatic Context

The system automatically loads and makes available:
- Reference.md and its resolved [[wikilinks]]
- Recent papers from Reference/ folder (up to 10 papers)
- AI_Context.md persistent memory
- All previous analysis from AI_Analysis/ folder
- Priority-sorted project files (up to 6000 token budget)

---

## Memory Management

### Display AI Context
`ai-secretary memory show`

Displays the persistent AI context for all projects. Shows last scan date, last ArXiv search, known paper count, and whether changes exist since last scan.

### Display Single Project Context
`ai-secretary memory show -p "Project Name"`

Shows AI context for one project only.

### Refresh AI Context
`ai-secretary memory update`

Re-scans the vault, extracts project state, and regenerates AI_Context.md for all projects. Updates memory with new findings from vault.

### Refresh Single Project Context
`ai-secretary memory update -p "Project Name"`

Updates AI context for one project.

### Context File Structure

Each project has `Project/<Name>/AI_Context.md` containing:
- Current research direction and technical approach
- Recent landscape and trend analysis
- Evolution since previous session
- Open questions
- Related work summary

---

## Configuration Management

### Initialize Configuration
`ai-secretary init`

Creates `~/.ai-secretary/config.yaml` interactively. Prompts for vault path and API keys. Configuration includes ArXiv categories, search window, relevance threshold, and LLM role definitions.

### Display Configuration
`ai-secretary config show`

Shows all settings in table format: vault path, API keys (masked), ArXiv categories, search window, relevance threshold, configured projects, and LLM roles with their providers and models.

### Auto-Discover Projects
`ai-secretary config sync`

Scans the vault to discover new projects under Project/ folder. Automatically adds them to configuration and extracts keywords from their Idea.md files. Updates `~/.ai-secretary/config.yaml`.

---

## LLM Roles

Each role serves a specific function in the AI Secretary pipeline. Roles are customizable via persona files at `~/.ai-secretary/personas/<role>.md`.

| Role | Purpose | Default Model |
|------|---------|---------------|
| **searcher** | Paper relevance scoring (0-10 scale) | Gemini Flash |
| **summarizer** | Paper abstraction into structured summaries | Gemini Flash |
| **connector** | Cross-paper connection and citation pattern finding | GPT-4o-mini |
| **thinker** | Deep analysis, mathematical formulation, suggestions | Gemini Pro |
| **evaluator** | Novelty assessment, experiment feasibility, rigor | Gemini Flash |
| **context_builder** | Project state summarization, evolution tracking | Gemini Flash |

Each role has configurable temperature (randomness) and token budget.

---

## Output Formats

All output uses Obsidian-compatible markdown with these conventions:

**YAML Frontmatter**:
```yaml
---
date: YYYY-MM-DD HH:MM
type: [ai-analysis | ai-discussion | arxiv-digest]
project: Project Name
tags: [ai-generated, arxiv-digest, idea-analysis]
---
```

**Cross-References**: `[[Paper Name]]` for wikilinks to other papers in vault

**Callouts**:
- `> [!note]` for informational callouts
- `> [!info]` for context
- `> [!idea]` for suggestions

**Mathematics**:
- `$inline$` for inline LaTeX
- `$$block$$` for display equations

**Tags**: All AI-generated content tagged with `#ai-generated`, `#arxiv-digest`, and/or `#idea-analysis`

---

## Reference Output Structure

**Individual Paper Reference**:
- Title, authors, year, publication link in frontmatter
- Abstract rewrite (2-3 sentences core problem/solution)
- Key contributions (bullet list)
- Technical method summary (3-5 sentences with specific architectures, loss functions)
- Connection to researcher's current work
- Cross-paper connections
- Actionable insight for researcher

**ArXiv Digest**:
- Daily snapshot of all papers found for project
- Grouped by relevance score
- Includes search keywords used
- Links to individual Reference pages via wikilinks
- Connection highlights between papers

**AI Analysis Report**:
- Evolution note comparing to previous analysis
- Recent landscape summary (most relevant papers by score)
- Problem formulation with formal notation
- Mathematical framework and algorithm pseudocode
- Novelty assessment rated Low to Very High
- Significance for top-tier venues
- Feasibility analysis
- Experiment design with ablations and baselines
- Concrete next steps (prioritized for this week)

---

## Search Behavior

**Query Generation**: Each project's main_keyword spawns independent ArXiv/Scholar query. Extra_keywords are combined with OR logic.

**Relevance Scoring**: Papers rated 0-10 by LLM based on project context. Configured threshold (default 5) determines what gets saved.

**Sources**: Searches both ArXiv (primary) and Google Scholar (fallback). Scholar results deduplicated against ArXiv and existing collection.

**Filtering**: Papers automatically removed if already in Zotero.bib or previously created Reference pages.

---

## Memory Persistence

**AI_Context.md**: Persistent, project-scoped memory that survives between sessions. Updated by `memory update` command. Contains researcher's stated direction, methods explored, and related work synthesis.

**AI_Analysis folder**: Historical archive of all analysis reports. Each report timestamped. Newer analyses automatically reference previous versions and track evolution.

**AI_Discussion folder**: Transcript history of all chat sessions with timestamps. Searchable archive of research advisor conversations.

