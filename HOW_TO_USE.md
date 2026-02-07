# AI Secretary - How to Use

AI Secretary is a Python CLI research assistant that integrates with Obsidian vaults to automatically discover, summarize, and analyze academic papers from ArXiv and Google Scholar. It combines keyword extraction from your research ideas with AI-powered analysis to keep your research vault up-to-date with relevant papers.

## Prerequisites

Before starting, ensure you have:

- **Python 3.10 or higher** (3.11 recommended)
- **Conda/Miniforge3** - [Install from here](https://github.com/conda-forge/miniforge)
- **Obsidian vault** with a specific directory structure (see [Expected Vault Structure](#expected-vault-structure))
- **API Keys:**
  - Gemini (free tier available, 1500 requests/day) - [Get API key](https://ai.google.dev/)
  - OpenAI (paid) - [Get API key](https://platform.openai.com/account/api-keys)

## Installation

### 1. Set up Conda environment

```bash
conda create -n ai-secretary python=3.11 -y
conda activate ai-secretary
```

### 2. Install AI Secretary

Navigate to the project directory and install in development mode:

```bash
cd /path/to/AI_Secretary
pip install -e ".[dev]"
```

The `[dev]` flag includes testing dependencies (pytest). For production use, omit it:

```bash
pip install -e .
```

### 3. Verify installation

```bash
ai-secretary --help
```

You should see the CLI help menu with available commands.

## Configuration

### Initial Setup

Run the interactive setup to create your configuration file:

```bash
ai-secretary init
```

This creates `~/.ai-secretary/config.yaml` and prompts you for your Obsidian vault path. If the config already exists, you'll be asked if you want to overwrite it.

### Configuration File

Edit `~/.ai-secretary/config.yaml` to add your API keys and customize settings:

```yaml
vault_path: "/path/to/your/obsidian/vault"

api_keys:
  gemini: "your-gemini-key-here"      # or use GEMINI_API_KEY env var
  openai: "your-openai-key-here"      # or use OPENAI_API_KEY env var

roles:
  searcher:
    provider: gemini
    model: gemini-2.0-flash
    persona: searcher.md
    temperature: 0.1
  summarizer:
    provider: gemini
    model: gemini-2.0-flash
    persona: summarizer.md
    temperature: 0.3
  connector:
    provider: openai
    model: gpt-4o-mini
    persona: connector.md
    temperature: 0.4
  thinker:
    provider: openai
    model: gpt-4o
    persona: thinker.md
    temperature: 0.5
  evaluator:
    provider: openai
    model: gpt-4o-mini
    persona: evaluator.md
    temperature: 0.3
  context_builder:
    provider: gemini
    model: gemini-2.0-flash
    persona: context_builder.md
    temperature: 0.3

arxiv:
  default_categories:
    - cs.CV                           # Computer Vision
    - cs.AI                           # Artificial Intelligence
    - cs.LG                           # Machine Learning
    - cs.SD                           # Sound Synthesis
    - cs.RO                           # Robotics
  search_window_days: 7               # Search papers from last 7 days
  max_results_per_project: 20         # Results per project
  relevance_threshold: 5              # Minimum relevance score (0-10)
  search_sources:
    - arxiv                           # Enable ArXiv search
    - scholar                         # Enable Google Scholar search

projects:
  "Your Project Name":
    main_keywords:                    # Core keywords (each generates independent query)
      - "core search term 1"
      - "core search term 2"
    extra_keywords:                   # Broadening keywords (all ORed together)
      - "related term 1"
      - "related term 2"
    categories:                       # Project-specific ArXiv categories
      - cs.CV
      - cs.AI

interests:
  "Your Interest Name":               # Personal research interests
    main_keywords:
      - "core term"
    extra_keywords:
      - "related term"
    categories:
      - cs.AI
      - cs.LG

output:
  arxiv_digest_folder: "ArXiv_Digest" # Folder for paper digests
  analysis_folder: "AI_Analysis"      # Folder for analysis results
  context_file: "AI_Context.md"       # AI memory file per project
```

### API Key Configuration

You can specify API keys in three ways (in order of priority):

1. **Config file** - Hardcoded in `~/.ai-secretary/config.yaml`
2. **Environment variables** - Set `GEMINI_API_KEY` and `OPENAI_API_KEY`
3. **Omitted** - Leave blank in config and use env vars exclusively (recommended for security)

Example using environment variables:

```bash
export GEMINI_API_KEY="sk-..."
export OPENAI_API_KEY="sk-..."
ai-secretary papers search
```

### Per-Project Configuration

For each project in your vault, you can configure:

- **main_keywords** - Core search terms, each generates an independent ArXiv query
- **extra_keywords** - Broadening terms, all ORed together into one additional query
- **categories** - ArXiv categories specific to this project (overrides default_categories)

Example:

```yaml
projects:
  "Motion Generation":
    main_keywords:
      - "dance motion generation"
      - "human motion generation"
    extra_keywords:
      - "text-to-motion"
      - "diffusion editing"
    categories:
      - cs.CV
      - cs.AI
      - cs.SD
```

This generates three queries:
1. "dance motion generation"
2. "human motion generation"
3. "text-to-motion" OR "diffusion editing"

### Personal Research Interests

The `interests` section allows you to track papers for research areas that are not yet active projects. Papers are saved under `Project/idea/<interest_name>/` for future reference.

```yaml
interests:
  "Reinforcement Learning":
    main_keywords:
      - "model-based RL"
      - "offline reinforcement learning"
    extra_keywords:
      - "world models"
      - "MBPO"
    categories:
      - cs.LG
      - cs.AI
```

Search interests with:

```bash
ai-secretary papers interests                    # Search all interests
ai-secretary papers interests -n "Interest Name" # Search specific interest
```

### Role-Based LLM Configuration

Each role in the system can be independently configured with its own provider, model, and persona:

| Role | Default Provider | Default Model | Purpose |
|------|-----------------|---------------|---------|
| `searcher` | gemini | gemini-2.0-flash | Score paper relevance (0-10) |
| `summarizer` | gemini | gemini-2.0-flash | Summarize papers concisely |
| `connector` | openai | gpt-4o-mini | Find cross-paper connections |
| `thinker` | openai | gpt-4o | Deep mathematical analysis |
| `evaluator` | openai | gpt-4o-mini | Novelty and feasibility assessment |
| `context_builder` | gemini | gemini-2.0-flash | Summarize project state for memory |

You can change any role to use any provider/model. For example, to use Gemini for everything:

```yaml
roles:
  connector:
    provider: gemini
    model: gemini-2.0-flash
    persona: connector.md
    temperature: 0.4
```

#### Personas

Each role has a persona file stored at `~/.ai-secretary/personas/`. These are markdown files containing the system prompt that defines the role's behavior and personality.

Default personas:
- `searcher.md` - Strict numerical paper rater
- `summarizer.md` - Technical, concise paper summarizer
- `connector.md` - Cross-paper pattern finder
- `thinker.md` - Rigorous research advisor (like a senior professor)
- `evaluator.md` - Top-tier conference reviewer perspective
- `context_builder.md` - Factual project state summarizer

To customize a persona, edit the corresponding file:

```bash
nano ~/.ai-secretary/personas/thinker.md
```

To add a new role, add it to your config and create a matching persona file.

### ArXiv and Search Settings

- **search_window_days** - How many days back to search ArXiv (default: 7)
- **max_results_per_project** - Maximum papers returned per search (default: 20)
- **relevance_threshold** - Minimum relevance score (0-10) for papers to be saved (default: 5)
- **default_categories** - ArXiv categories to search by default
- **search_sources** - List of sources to search: `["arxiv", "scholar"]`

Lower relevance_threshold includes more papers; higher threshold is more selective. Papers scoring below 5 are filtered out entirely. Papers scoring 7 or higher are marked as "Highly Relevant" in the digest.

Google Scholar searches use a wider time window than ArXiv and can find papers outside the ArXiv ecosystem.

## Expected Vault Structure

AI Secretary expects your Obsidian vault to follow this structure:

```
VaultRoot/
├── Project/
│   ├── ProjectName1/
│   │   ├── Idea.md              # Research ideas (parsed for keywords)
│   │   ├── Reference/           # Individual paper summaries (auto-generated)
│   │   │   └── 2026_Paper_Title_Author.md
│   │   ├── ArXiv_Digest/        # Consolidated paper lists (auto-generated)
│   │   │   └── 2026-02-05.md
│   │   ├── AI_Analysis/         # Auto-generated analysis results
│   │   │   └── 2026-02-05.md
│   │   └── AI_Context.md        # Auto-generated, persistent AI memory
│   ├── ProjectName2/
│   │   └── ...
│   └── idea/                    # Personal research interests
│       ├── InterestName1/
│       │   ├── Reference/
│       │   └── ArXiv_Digest/
│       └── InterestName2/
│           └── ...
├── Annotations/
│   ├── TopicFolder1/
│   │   └── PaperName.md         # Paper notes with YAML frontmatter
│   ├── TopicFolder2/
│   │   └── PaperName.md
│   └── ...
└── Zotero.bib                   # Optional: For deduplication
```

### Project Files

The tool scans project folders for:

- **Idea.md** - Contains research ideas and keywords to extract
- **Reference/** - Directory containing individual paper summary markdown files
- Other markdown files in the project folder contribute to keyword extraction

Keywords are automatically extracted from these files to drive paper searches.

### Reference Pages

Each paper discovered during search is saved as an individual markdown file under `Reference/` with the filename format: `YYYY_Sanitized_Paper_Title_FirstAuthor.md`

Reference pages contain structured information with Obsidian frontmatter:

```markdown
---
year: 2026
authors:
  - Author Name 1
  - Author Name 2
link: https://arxiv.org/abs/2026.12345
code URL: ''
supplemental: ''
data Set: []
field:
  - cs.CV
  - cs.AI
status: AI-Summarized
relevance: 8
tags:
  - motion_generation
  - diffusion
  - human_motion
---

# Abstract
...

# Key Contributions
- ...

# Method
...

# Connection to Your Project
...

# Connections
...

# Insight
...
```

The `tags` field contains paper-specific keywords extracted from the paper's title and content, not ArXiv categories. This matches the format of your manually annotated papers in the `Annotations/` folder.

### ArXiv Digest Format

The ArXiv Digest files use Obsidian wikilinks to reference individual paper files:

```markdown
---
date: 2026-02-05
papers_found: 15
papers_relevant: 11
status: completed
---

# ArXiv Digest for Motion Generation

## Search Keywords
- Main: "dance motion generation", "human motion generation"
- Extra: "text-to-motion" OR "diffusion editing"

## Highly Relevant Papers

### [[2026_Diffusion_Motion_Control_Smith|Diffusion-based Motion Synthesis with Control]]
**Authors:** Smith et al. | **Year:** 2026 | **Relevance:** 9/10

Motion control through diffusion models enables fine-grained guidance...

## Related Papers

### [[2026_Text_To_Motion_Jones|Text-Conditioned Motion Generation]]
**Authors:** Jones et al. | **Year:** 2026 | **Relevance:** 6/10

...

## Connections
- [[2026_Diffusion_Motion_Control_Smith]] and [[2026_Text_To_Motion_Jones]] both use transformer-based encoders
```

Papers scoring 7 or higher appear under "Highly Relevant Papers". Papers scoring 5-6 appear under "Related Papers". Papers scoring below 5 are filtered out entirely.

### Annotations Structure

Store paper notes in `Annotations/` with YAML frontmatter:

```markdown
---
title: "Paper Title"
year: 2024
authors: ["Author 1", "Author 2"]
tags: ["tag1", "tag2"]
fields: ["Computer Vision", "Deep Learning"]
arxiv_id: "2401.12345"
---

# Notes on the paper...
```

The tags are matched against project names to automatically associate papers with projects.

### Zotero Integration

If you have a `Zotero.bib` file in your vault root, it's used to identify papers you've already collected, preventing duplicate summaries.

## Core Commands

### Configuration

**Show current configuration:**

```bash
ai-secretary config show
```

Displays all settings including vault path, API keys (masked), roles with their models, ArXiv settings, and configured projects.

**Sync configuration with vault:**

```bash
ai-secretary config sync
```

Automatically discovers new projects in your vault and adds them to the config file with auto-extracted keywords from `Idea.md` files. Existing projects are not modified.

### Paper Search

**Search papers for all projects:**

```bash
ai-secretary papers search
```

Discovers all projects in your vault and searches for relevant papers using keywords extracted from each project. Creates both individual Reference pages and consolidated ArXiv Digest files.

**Search a specific project:**

```bash
ai-secretary papers search -p "Project Name"
```

Search only papers relevant to "Project Name".

**Override result limit:**

```bash
ai-secretary papers search -p "Project Name" --max-results 10
```

Return maximum 10 results for this search (overrides config setting).

**Search personal research interests:**

```bash
ai-secretary papers interests                    # Search all interests
ai-secretary papers interests -n "Interest Name" # Search specific interest
```

Papers are saved under `Project/idea/<interest_name>/Reference/` and `Project/idea/<interest_name>/ArXiv_Digest/`.

**Combining options:**

```bash
ai-secretary papers search -p "Motion Generation" --max-results 15
```

### Idea Analysis

**Analyze all projects:**

```bash
ai-secretary analyze
```

Analyzes research ideas in all projects, extracting novelty, potential experiments, and connections to existing knowledge.

**Analyze specific project:**

```bash
ai-secretary analyze -p "Project Name"
```

**Deep mathematical analysis:**

```bash
ai-secretary analyze -p "Project Name" --deep
```

Enables deep analysis with mathematical rigor, complexity proofs, and theoretical foundations. Uses more powerful (and expensive) OpenAI models.

### Memory Management

**Show AI context for all projects:**

```bash
ai-secretary memory show
```

Displays the persistent AI memory (context) for each project, which includes:
- Project description
- Key concepts and keywords
- Recently found papers
- Analysis history
- Timestamps of last operations

**Show context for specific project:**

```bash
ai-secretary memory show -p "Project Name"
```

**Update AI context:**

```bash
ai-secretary memory update
```

Re-scans your vault and refreshes the AI memory for all projects. This updates `AI_Context.md` files with current project state.

**Update context for specific project:**

```bash
ai-secretary memory update -p "Project Name"
```

## Output Files

The tool generates files in your vault automatically:

### Reference Pages

**Location:** `Project/ProjectName/Reference/YYYY_Paper_Title_Author.md`

Individual markdown files for each paper with:

- **YAML frontmatter** with metadata (year, authors, link, code URL, data sets, fields, status, relevance, tags)
- **Abstract** - Paper abstract
- **Key Contributions** - Main contributions
- **Method** - Technical approach
- **Connection to Your Project** - How it relates to your research
- **Connections** - Related papers
- **Insight** - Key takeaways

These files use the same format as your manually annotated papers in `Annotations/` for consistency.

### ArXiv Digest

**Location:** `Project/ProjectName/ArXiv_Digest/YYYY-MM-DD.md`

A consolidated list of papers found during a search session with:

- **YAML frontmatter** with metadata (date, count, status)
- **Search Keywords** section showing main and extra keywords used
- **Highly Relevant Papers** (relevance 7+) - Papers strongly matching your project
- **Related Papers** (relevance 5-6) - Papers with some relevance
- **Wikilinks** to individual Reference page files using format `[[filename|title]]`
- **Connection analysis** - Papers that relate to each other

Papers scoring below 5 are filtered out and not saved.

Example:

```markdown
---
date: 2026-02-05
papers_found: 15
papers_relevant: 11
status: completed
---

# ArXiv Digest for Motion Generation

## Search Keywords
- Main: "dance motion generation", "human motion generation"
- Extra: "text-to-motion" OR "diffusion editing"

## Highly Relevant Papers

### [[2026_Diffusion_Motion_Control_Smith|Diffusion-based Motion Synthesis with Control]]
**Authors:** Smith et al. | **Year:** 2026 | **Relevance:** 9/10

Motion control through diffusion models enables fine-grained guidance...

## Related Papers

### [[2026_Text_To_Motion_Jones|Text-Conditioned Motion Generation]]
**Authors:** Jones et al. | **Year:** 2026 | **Relevance:** 6/10

...

## Connections
- [[2026_Diffusion_Motion_Control_Smith]] and [[2026_Text_To_Motion_Jones]] both use transformer-based motion encoders
```

### Idea Analysis

**Location:** `Project/ProjectName/AI_Analysis/YYYY-MM-DD.md`

Detailed analysis of your research ideas with:

- **YAML frontmatter** with analysis metadata
- **Idea summaries** - Rephrased and clarified
- **Novelty assessment** - What's new about these ideas
- **Mathematical rigor** - Theoretical foundations (if deep mode)
- **Experimental suggestions** - Proposed experiments
- **Literature connections** - Related work and papers
- **Challenges** - Potential obstacles

Example:

```markdown
---
date: 2026-02-05
project: "Motion Generation"
analysis_type: "deep"
ideas_analyzed: 3
---

# AI Analysis for Motion Generation

## Idea 1: Conditional Motion Diffusion

**Clarified**: Generate human motion sequences where the output can be
conditioned on music, text descriptions, or sketch constraints.

**Novelty Assessment**:
- Conditional diffusion for motion is partially explored (8/10)
- Music conditioning specifically is less common (6/10)
- Integration with sketch constraints is novel (9/10)

**Mathematical Foundations**:
The diffusion process can be formalized as...

**Suggested Experiments**:
1. Baseline: Unconditional motion diffusion
2. Add music feature extraction
3. Evaluate motion-music synchronization

**Related Literature**:
- Text-to-motion diffusion models (2023)
- Music-conditioned generation (2024)
- Sketch-based animation (2023-2024)

**Challenges**:
- Music-motion temporal alignment
- High-dimensional motion spaces
- Evaluation metrics
```

### AI Context File

**Location:** `Project/ProjectName/AI_Context.md`

Persistent memory of your project for the AI system, updated with each operation. Contains:

- Project description and keywords
- List of found papers (searchable by title)
- Analysis history
- Key concepts and focus areas
- Last operation timestamps
- Known paper IDs (to avoid duplicates)

This file is used by the AI system to maintain context across searches and analyses.

## Search Query Strategy

The system uses a two-tier keyword strategy:

- **main_keywords**: Each keyword generates its own independent query
- **extra_keywords**: All keywords are ORed together into one additional query

Example configuration:
```yaml
main_keywords:
  - "dance motion generation"
  - "human motion generation"
extra_keywords:
  - "text-to-motion"
  - "diffusion editing"
```

Generates three queries:
1. "dance motion generation"
2. "human motion generation"
3. "text-to-motion" OR "diffusion editing"

All queries are:
- Filtered by configured ArXiv categories
- Sanitized (LaTeX math, markdown formatting, special chars removed)
- Handled independently (one bad query doesn't crash the search)

Google Scholar uses the same keywords but with a wider time window.

## Workflow Examples

### Weekly Research Update

```bash
# Activate environment
conda activate ai-secretary

# Search for new papers across all projects
ai-secretary papers search

# Search personal research interests
ai-secretary papers interests

# Update AI memory with vault state changes
ai-secretary memory update

# Analyze ideas in your main project
ai-secretary analyze -p "Your Main Project"

# Review new paper context
ai-secretary memory show -p "Your Main Project"
```

### Deep Dive on Specific Project

```bash
conda activate ai-secretary

# Search papers for your project
ai-secretary papers search -p "Motion Generation" --max-results 25

# Do deep mathematical analysis
ai-secretary analyze -p "Motion Generation" --deep

# Check generated insights
ai-secretary memory show -p "Motion Generation"
```

### Adding a New Project

```bash
# 1. Create project folder in vault: Project/NewProject/
# 2. Add Idea.md with your research ideas
# 3. Sync config to auto-discover and extract keywords
ai-secretary config sync

# 4. Search with auto-extracted keywords
ai-secretary papers search -p "NewProject"
```

### Exploring a New Interest

```bash
# 1. Edit ~/.ai-secretary/config.yaml and add to interests:
#    interests:
#      "Reinforcement Learning":
#        main_keywords: ["model-based RL"]
#        extra_keywords: ["world models"]
#        categories: [cs.LG]

# 2. Search for papers
ai-secretary papers interests -n "Reinforcement Learning"
```

## Cost Management

### Gemini (Free Tier)

- 1500 requests per day
- Used for bulk paper summarization and relevance scoring
- Recommended for initial searches and filtering

Check your usage after each command:

```
Gemini requests: 42 (remaining today: 1458)
```

### OpenAI (Paid)

- Used for complex idea analysis and deep mathematical reasoning
- More expensive than Gemini
- Primary cost driver for `--deep` analysis mode

Minimize OpenAI usage by:

- Setting a high `relevance_threshold` (filters papers before OpenAI summarization)
- Using regular analysis instead of `--deep` for initial exploration
- Batching analyses (run multiple projects in one session)

### Optimization Tips

1. **Set relevance_threshold to 6-7** in config to filter papers before expensive analysis
2. **Use Gemini for bulk searches** - it's cheaper and faster
3. **Reserve OpenAI for `--deep` analysis** when needed
4. **Schedule searches during off-peak hours** to minimize API costs
5. **Pre-filter with keywords** in config - more precise searches use fewer requests
6. **Disable Google Scholar** if not needed - set `search_sources: [arxiv]` to reduce API calls

## Running Tests

Install development dependencies:

```bash
pip install -e ".[dev]"
```

Run the test suite:

```bash
conda activate ai-secretary
python -m pytest tests/ -v
```

Run specific test file:

```bash
python -m pytest tests/test_config.py -v
```

Run with coverage:

```bash
python -m pytest tests/ -v --cov=ai_secretary
```

## Troubleshooting

### Config not found

**Error:** `FileNotFoundError: Config not found at ~/.ai-secretary/config.yaml`

**Solution:** Run initialization:

```bash
ai-secretary init
```

Enter your vault path when prompted.

### API keys not set

**Error:** `Error: Gemini API Key not set` or similar

**Solution:** Set keys in config file:

```bash
nano ~/.ai-secretary/config.yaml
```

Add your keys under `api_keys:`, or set environment variables:

```bash
export GEMINI_API_KEY="sk-..."
export OPENAI_API_KEY="sk-..."
```

### Vault path doesn't exist

**Error:** `FileNotFoundError: Vault path not found`

**Solution:** Verify the path in config is correct:

```bash
ai-secretary config show
```

Update it if needed by editing `~/.ai-secretary/config.yaml`.

### No projects discovered

**Error:** `No projects found in vault.`

**Solution:** Ensure your vault structure matches the expected format. The tool looks for:

1. A `Project/` directory
2. Subdirectories inside `Project/` are treated as projects
3. At least one markdown file (Idea.md or other .md files) in the project folder

Check:

```bash
# List vault contents
ls -la /path/to/your/vault/Project/
```

Project folders must contain at least one markdown file to be discovered.

Use `ai-secretary config sync` to auto-discover projects and add them to config.

### Papers search returns no results

**Possible causes:**

1. Keywords not being extracted - Check that Idea.md or other .md files exist and contain keywords
2. ArXiv categories too specific - Check `default_categories` in config
3. Relevance threshold too high - Lower it in config to see more results (minimum is 5)
4. Search window too narrow - Increase `search_window_days` in config
5. Query sanitization removed important terms - Check search keywords in digest

**Debug steps:**

```bash
# Check what keywords are being extracted
ai-secretary memory show -p "Your Project"

# Show current config
ai-secretary config show

# Try with explicit max results
ai-secretary papers search -p "Your Project" --max-results 50

# Check if main_keywords and extra_keywords are set in config
nano ~/.ai-secretary/config.yaml
```

### Google Scholar search fails

**Possible causes:**

1. Rate limiting from Google Scholar
2. Network issues
3. Invalid search query

**Solution:**

Google Scholar failures don't stop the entire search. ArXiv results will still be saved. If you don't need Scholar results, disable it in config:

```yaml
arxiv:
  search_sources:
    - arxiv
```

### Memory show outputs truncated output

The memory display is limited to 2000 characters for readability. This is normal. The full context is stored in `AI_Context.md` in your vault.

### API rate limiting

**Error:** `RateLimitError` from OpenAI or Gemini

**Solution:**

- Reduce `max_results_per_project` in config
- Wait a few minutes before retrying
- For Gemini free tier, you're limited to 1500 requests/day - check usage with `ai-secretary config show`
- Consider upgrading to paid tier for consistent access

### Query sanitization removes important terms

The system strips LaTeX math, markdown formatting, and special characters from search queries. If important terms are being removed:

**Solution:**

Use simpler keyword phrasing without special characters in your `main_keywords` and `extra_keywords` configuration.

## Advanced Configuration

### Custom Models

Edit the `roles:` section to use different models for each role:

```yaml
roles:
  thinker:
    provider: openai
    model: gpt-4o          # Or any OpenAI model
    persona: thinker.md
    temperature: 0.5
  searcher:
    provider: gemini
    model: gemini-2.0-flash  # Or gemini-1.5-pro
    persona: searcher.md
    temperature: 0.1
```

Available Gemini models: `gemini-2.0-flash`, `gemini-1.5-pro`, `gemini-1.5-flash`
Available OpenAI models: `gpt-4o`, `gpt-4o-mini`, `gpt-4-turbo`

### Configuring Search Sources

Control which sources to search:

```yaml
arxiv:
  search_sources:
    - arxiv      # Include ArXiv
    - scholar    # Include Google Scholar
```

To use only ArXiv:

```yaml
arxiv:
  search_sources:
    - arxiv
```

### Using Custom Config File

Pass a different config file path:

```bash
ai-secretary --config /path/to/custom/config.yaml papers search
```

Works with all commands.

### Batch Vault Paths

For multiple vaults, create separate configs:

```bash
ai-secretary --config ~/.ai-secretary/vault1.yaml papers search
ai-secretary --config ~/.ai-secretary/vault2.yaml papers search
```

## Getting Help

View all available commands:

```bash
ai-secretary --help
```

View help for specific command group:

```bash
ai-secretary papers --help
ai-secretary analyze --help
ai-secretary memory --help
ai-secretary config --help
```

View help for specific command:

```bash
ai-secretary papers search --help
ai-secretary papers interests --help
ai-secretary analyze --help
ai-secretary config sync --help
```

## Project Structure

The codebase is organized as:

```
src/ai_secretary/
├── cli.py                  # Command-line interface
├── config.py               # Configuration models
├── arxiv/
│   └── search.py           # ArXiv API integration
├── scholar/
│   └── search.py           # Google Scholar integration
├── analysis/
│   ├── prompts.py          # LLM prompts
│   ├── summarizer.py       # Paper summarization
│   ├── idea_analyzer.py    # Idea analysis
│   └── connections.py      # Paper connections
├── memory/
│   └── context.py          # Project context management
├── vault/
│   ├── models.py           # Data models
│   ├── reader.py           # Vault file reading
│   └── writer.py           # Output file generation
└── llm/
    ├── base.py             # Base LLM interface
    ├── gemini.py           # Gemini API client
    ├── openai_client.py    # OpenAI API client
    └── router.py           # LLM API routing
```

## Support and Issues

For bugs or feature requests, check the project repository. Include:

- Your Python version: `python --version`
- Vault structure (anonymized)
- Config settings (without API keys)
- Full error message and traceback
- Steps to reproduce

## License

See LICENSE file in the repository.
