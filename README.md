# AI Secretary

AI research assistant for Obsidian — paper search, idea analysis, and interactive research discussion.

## What's New

Recent additions (newest first):

- **Project Tracker** — manually-maintained `Project Tracker.md` per project. The AI reads it (including resolved `[[wikilinks]]`) during analyze, chat, and idea develop. Supports `(Don't Read)` to skip specific links. Phase property in frontmatter (Exploring/Formulating/Implementing/Experimenting/Writing/Paused).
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
ai-secretary init
# Then edit ~/.ai-secretary/config.yaml to add API keys
```

## Quick Start

```bash
# Auto-discover projects from vault
ai-secretary config sync

# Search papers
ai-secretary papers search -p "Project Name"

# Update AI memory
ai-secretary memory update

# Analyze (8-step pipeline)
ai-secretary analyze -p "Project Name"

# Interactive chat
ai-secretary chat -p "Project Name"
```

See [FUNCTIONS.md](FUNCTIONS.md) for the complete command reference and workflow guide.

## Two Workflows

### Idea Track

`papers interests` → `idea new` → `idea develop` → `idea promote` → becomes a project

Raw research ideas start in `Project/idea/potential/`, get developed through adversarial Socratic chat with ArXiv context, then promoted to full projects with structured folders.

### Project Track

`config sync` → `papers search` → `memory update` → `analyze` → `chat` → iterate

Established projects get weekly paper updates, multi-step AI analysis (8 steps with adversarial critique), and interactive research discussion with full project context.

## Vault Structure

```
Study/
  Project/
    <ProjectName>/
      Idea.md, Reference.md, Progression.md, TODO.md
      Project Tracker.md          ← NEW: you maintain, AI reads
      Reference/, ArXiv_Digest/, AI_Analysis/, AI_Discussion/
      AI_Context.md, Questions.md
    idea/
      potential/                  ← raw idea notes
      <InterestName>/             ← interest paper searches
  Template/
    Idea Note.md, Project Tracker.md
  Annotations/
    <Topic>/<Paper>.md
  Zotero.bib
```

## Future Ideas

- **Scheduled automation** — launchd/cron for weekly paper search + analysis (config has `schedule` section already)
- **Zotero auto-add** — automatically import found papers into Zotero library
- **Cross-project analysis** — find connections between ideas across different projects
- **Semantic vault search** — use embeddings for smarter paper/note retrieval (qmd integration started)
- **Dashboard view** — terminal UI showing all projects' status, recent papers, open questions at a glance
- **Paper reading queue** — priority-ranked reading list based on relevance + question overlap
- **Collaboration mode** — share analysis/discussion exports with co-authors
- **Citation graph** — visualize paper connections and influence chains
- **Experiment tracker integration** — sync with W&B/MLflow for automatic experiment log updates
- **Smart annotations** — auto-suggest tags, connections while reading papers in Obsidian
- **Research roadmap generator** — multi-project timeline with milestones and dependencies
- **Arxiv/Scholar alerts** — notify when new papers match tracked questions
- **Literature gap analysis** — identify under-researched areas in your project domains

## Configuration

Configuration at `~/.ai-secretary/config.yaml` — vault path, API keys (Gemini + OpenAI), LLM roles, ArXiv settings, project keywords, interests. See `config.example.yaml` for full reference.

## Tests

```bash
python -m pytest tests/ -v
```
