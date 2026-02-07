# AI Secretary - Project Guide

## What This Is

Python CLI research assistant for a 4th-year CS PhD student. It integrates with an Obsidian vault to:
- Search ArXiv + Google Scholar for relevant papers per project
- Summarize papers and write Obsidian-compatible Reference pages
- Find cross-paper connections
- Analyze research ideas with a multi-step LLM pipeline (5 steps)
- Maintain persistent AI context per project

The user researches AI/deep learning topics: motion generation, diffusion models, active inference, 3D reassembly, violin performance, table tennis robotics, etc.

## Environment

- **Python 3.11** via conda (`ai-secretary` environment)
- Activate: `eval "$(/Users/sjyoo/miniforge3/bin/conda shell.bash hook)" && conda activate ai-secretary`
- Install: `pip install -e ".[dev]"`
- Test: `python -m pytest tests/ -v`
- CLI entry: `ai-secretary`

## Project Structure

```
src/ai_secretary/
  cli.py              # Click CLI - all commands wired here
  config.py           # Pydantic config (loads ~/.ai-secretary/config.yaml)
  vault/
    models.py          # Data models: Project, PaperResult, Annotation, IdeaAnalysis, ConnectionResult
    reader.py          # Parse Obsidian vault: projects, annotations, bibliography
    writer.py          # Write Obsidian markdown: Reference pages, ArXiv Digest, Analysis
  llm/
    base.py            # Abstract LLM interface (BaseLLM, LLMResponse)
    gemini.py          # google-genai SDK client
    openai_client.py   # OpenAI SDK client
    router.py          # Role-based routing + usage tracking
  arxiv/
    search.py          # ArXiv API search, query building, relevance scoring
  scholar/
    search.py          # Google Scholar search via scholarly
  analysis/
    prompts.py         # All LLM prompt templates (multi-step analysis prompts)
    summarizer.py      # Paper summarization
    connections.py     # Cross-paper connection finder
    idea_analyzer.py   # Multi-step idea analysis pipeline (5 steps)
  memory/
    context.py         # Per-project persistent AI context
tests/
  conftest.py
  test_vault_reader.py
  test_arxiv.py
```

## Key Architecture Decisions

### Role-Based LLM Routing
6 roles, each with provider/model/persona/temperature in config:
- `searcher` (Gemini Flash) - paper relevance scoring
- `summarizer` (Gemini Flash) - paper summarization
- `connector` (GPT-4o-mini) - cross-paper connections
- `thinker` (Gemini Pro) - deep mathematical analysis
- `evaluator` (GPT-4o-mini) - novelty assessment, experiment design
- `context_builder` (Gemini Flash) - project context summaries

Personas are `.md` files in `~/.ai-secretary/personas/`.

### Search Strategy
- `main_keywords`: each generates an independent ArXiv query (core scope)
- `extra_keywords`: all ORed into one additional query (broadens search)
- Google Scholar as optional second source (`search_sources` in config)
- Papers scored for relevance by LLM; only relevance >= 5 get summarized/saved

### Multi-Step Idea Analysis Pipeline
5 LLM calls in sequence, each using the best-fit role:
1. **Context synthesis** (context_builder) - project state + recent papers + previous analysis
2. **Problem formulation** (thinker) - math framework, objectives, algorithms
3. **Novelty assessment** (evaluator) - critical review against literature
4. **Experiment design** (evaluator) - feasibility, baselines, metrics
5. **Suggestions** (thinker) - improve novelty, method, scope; next steps

The analyzer reads:
- `Reference.md` (user's organized paper list with `[[wikilinks]]` and notes)
- `Reference/*.md` (AI-generated paper summaries)
- Resolved wikilinked papers from `Annotations/` folder
- Previous `AI_Analysis/*.md` for evolution tracking
- `AI_Context.md` for persistent project memory

### Obsidian Output Format
- YAML frontmatter (date, type, project, tags)
- `[[wikilinks]]` for cross-referencing papers
- Callouts: `> [!note]`, `> [!info]`, `> [!idea]`
- LaTeX math: `$inline$` and `$$block$$`

## Config

User config at `~/.ai-secretary/config.yaml`. Key sections:
- `vault_path`: Obsidian vault location
- `api_keys`: gemini, openai (also reads env vars)
- `roles`: per-role provider/model/persona/temperature
- `arxiv`: categories, search_window_days, max_results_per_project, relevance_threshold, search_sources
- `projects`: per-project main_keywords, extra_keywords, categories
- `interests`: personal interest topics (output under `Project/idea/<interest>/`)
- `output`: folder names for digest, analysis, context
- `schedule`: cron-like scheduling (not yet implemented)

## CLI Commands

```bash
ai-secretary init                                    # Interactive setup
ai-secretary config show                             # Show config
ai-secretary config sync                             # Auto-discover vault projects → config

ai-secretary papers search                           # Search all projects
ai-secretary papers search -p "Project Name"         # Search one project
ai-secretary papers interests                        # Search personal interests

ai-secretary analyze                                 # Analyze all projects (5-step pipeline)
ai-secretary analyze -p "Project Name"               # Analyze one project
ai-secretary analyze --deep                          # Deep mode (more math rigor)

ai-secretary chat -p "Project Name"                  # Interactive discussion with context
ai-secretary chat -p "Project Name" --role evaluator  # Use specific LLM role

ai-secretary memory show                             # Show AI context
ai-secretary memory update                           # Refresh context from vault
```

## User's Obsidian Vault Structure

```
Study/
  Project/
    <ProjectName>/
      Idea.md              # Research ideas, bullet points
      Reference.md         # Organized paper list with [[wikilinks]] and notes
      Reference/           # AI-generated paper summary pages
      ArXiv_Digest/        # Weekly digest files (YYYY-MM-DD.md)
      AI_Analysis/         # Analysis output (YYYY-MM-DD.md)
      AI_Context.md        # Persistent AI context
      Experiment.md        # Experiment notes
      TODO.md              # Task tracking
    idea/                  # Personal interests output folder
      <InterestName>/
  Annotations/
    <TopicFolder>/         # e.g., Motion/, Diffusion/, 3D CV/
      <PaperName>.md       # Paper annotations with frontmatter
  Zotero.bib               # Bibliography for deduplication
```

## Important Conventions

- Uses `google-genai` SDK (NOT deprecated `google-generativeai`)
- Build backend: `setuptools.build_meta`
- All files use `from __future__ import annotations`
- Data models are plain `@dataclass`, config models use Pydantic `BaseModel`
- ArXiv queries must be sanitized (`_sanitize_query()`) — LaTeX/markdown breaks the API
- Per-query try/except in search to handle API errors gracefully
- Paper tags are extracted from title keywords (not ArXiv categories like cs.CV)
- `PaperResult.source` field: `"arxiv"` or `"scholar"`

## Known Issues / Future Work

- Google Scholar (`scholarly`) can be rate-limited; fails gracefully
- Scheduling (launchd plist) not yet implemented
- No interactive chat mode yet
- No Zotero auto-add integration yet
- Cross-project analysis in `analyze` is project-by-project (no cross-project connections yet)
