# AI Secretary

**AI Research Assistant for Obsidian — automated paper search, summarization, idea analysis, and interactive research discussion**

---

## Features

- **ArXiv + Google Scholar search** — automated, project-scoped paper discovery
- **AI-powered paper summarization** — structured, Obsidian-compatible output with wikilinks
- **Multi-step idea analysis pipeline** — 5-step workflow: context synthesis → problem formulation → novelty assessment → experiment design → suggestions
- **Interactive research discussion** — context-aware chat with full project knowledge
- **Cross-paper connection finding** — discover thematic and methodological links
- **Persistent AI memory** — per-project context tracking across sessions
- **Role-based LLM routing** — 6 specialized roles with customizable personas (searcher, summarizer, connector, thinker, evaluator, context_builder)
- **Wikilink resolution** — auto-load linked papers from Reference.md and Annotations/

---

## Quick Start

### Prerequisites

- **Python 3.10+** (3.11 recommended)
- **Conda/Miniforge3** — [Install from here](https://github.com/conda-forge/miniforge)
- **Obsidian vault** with expected structure (see [Expected Vault Structure](#expected-vault-structure))
- **API Keys:**
  - Gemini (free tier: 1500 requests/day) — [Get API key](https://ai.google.dev/)
  - OpenAI (paid) — [Get API key](https://platform.openai.com/account/api-keys)

### Installation

```bash
# Create conda environment
conda create -n ai-secretary python=3.11 -y
conda activate ai-secretary

# Install AI Secretary
cd /path/to/AI_Secretary
pip install -e ".[dev]"

# Verify installation
ai-secretary --help
```

### Initial Setup

```bash
# Interactive setup wizard
ai-secretary init

# Add API keys to ~/.ai-secretary/config.yaml
nano ~/.ai-secretary/config.yaml
```

### First Search

```bash
# Search papers for all projects
ai-secretary papers search

# Search specific project
ai-secretary papers search -p "Project Name"

# Update AI memory
ai-secretary memory update
```

---

## CLI Commands

All available commands:

```bash
# Configuration
ai-secretary init                                    # Interactive setup wizard
ai-secretary config show                             # Display current config
ai-secretary config sync                             # Auto-discover vault projects

# Paper Search
ai-secretary papers search                           # Search all projects
ai-secretary papers search -p "Name"                 # Search single project
ai-secretary papers search -p "Name" --max-results N # Limit results
ai-secretary papers interests                        # Search personal interests
ai-secretary papers interests -n "Name"              # Search specific interest

# Idea Analysis
ai-secretary analyze                                 # Analyze all projects
ai-secretary analyze -p "Name"                       # Analyze single project
ai-secretary analyze --deep                          # Deep mode (more math rigor)

# Interactive Chat
ai-secretary chat -p "Name"                          # Start interactive discussion
ai-secretary chat -p "Name" --role evaluator         # Chat with specific LLM role

# Memory Management
ai-secretary memory show                             # Show AI context (all projects)
ai-secretary memory show -p "Name"                   # Show single project context
ai-secretary memory update                           # Refresh context (all projects)
ai-secretary memory update -p "Name"                 # Refresh single project context
```

---

## Interactive Chat

The `chat` command starts an interactive research discussion with full project context.

### Features

- **Rich project context loading:**
  - `Reference.md` + resolved `[[wikilinks]]`
  - Recent papers from `ArXiv_Digest/`
  - `AI_Context.md` (persistent AI memory)
  - Previous analysis from `AI_Analysis/`
  - Project markdown files (Idea.md, experiment notes, etc.)

- **Context-aware conversation** — LLM has full project knowledge for informed discussion

### Chat Commands

Use these commands during chat:

| Command | Description |
|---------|-------------|
| `/add <url>` | Fetch web page and add to conversation context |
| `/add [[Paper Name]]` | Load paper from vault `Annotations/` |
| `/add filename.md` | Load markdown file from vault |
| `/save` | Save conversation to `AI_Discussion/` |
| `/role <name>` | Switch LLM role (thinker, evaluator, etc.) |
| `/refresh` | Reload project context |
| `/clear` | Clear conversation history |
| `/exit` | Quit chat |

### Example Session

```bash
ai-secretary chat -p "Motion Generation"

# Chat loads full context automatically
You: How does my approach compare to diffusion-based motion synthesis?
AI: [responds with context from recent papers and your Idea.md]

You: /add [[DiffMotion Paper]]
# Loads paper from Annotations/DiffMotion_Paper.md

You: What are the key differences?
AI: [compares your approach with loaded paper]

You: /save
# Saves conversation to AI_Discussion/2026-02-07_motion_generation_chat.md

You: /exit
```

---

## Idea Analysis Pipeline

The `analyze` command runs a 5-step AI analysis pipeline:

### Pipeline Steps

1. **Context Synthesis** (`context_builder` role)
   - Synthesizes current project state
   - Summarizes recent papers
   - Reviews previous analysis evolution

2. **Problem Formulation** (`thinker` role)
   - Mathematical framework and objectives
   - Algorithm/method formalization
   - Hypothesis definition

3. **Novelty Assessment** (`evaluator` role)
   - Critical review vs existing literature
   - Identifies unique contributions
   - Highlights overlaps with prior work

4. **Experiment Design** (`evaluator` role)
   - Feasibility assessment
   - Baseline comparisons
   - Evaluation metrics

5. **Suggestions** (`thinker` role)
   - Improve novelty and scope
   - Refine methods
   - Next steps

### Features

- **Smart content selection** — prioritizes `Idea.md`, experiment notes; de-prioritizes references
- **Reference.md [[wikilink]] resolution** — auto-loads linked papers from `Annotations/`
- **Previous analysis evolution tracking** — shows how ideas develop over time
- **Deep mode (`--deep`)** — more mathematical rigor, complexity proofs, theoretical foundations

### Usage

```bash
# Standard analysis
ai-secretary analyze -p "Motion Generation"

# Deep mathematical analysis (uses more powerful models)
ai-secretary analyze -p "Motion Generation" --deep
```

---

## Configuration

Configuration file: `~/.ai-secretary/config.yaml`

### Key Sections

```yaml
vault_path: "/path/to/your/obsidian/vault"

api_keys:
  gemini: "your-gemini-key"      # or use GEMINI_API_KEY env var
  openai: "your-openai-key"      # or use OPENAI_API_KEY env var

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
    main_keywords:                    # Core keywords (independent queries)
      - "core search term 1"
      - "core search term 2"
    extra_keywords:                   # Broadening keywords (ORed together)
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
  discussion_folder: "AI_Discussion"  # Folder for saved chat conversations
  context_file: "AI_Context.md"       # AI memory file per project
```

### Role-Based LLM Configuration

Each role uses specialized LLM with custom persona:

| Role | Default Provider | Default Model | Purpose |
|------|-----------------|---------------|---------|
| `searcher` | gemini | gemini-2.0-flash | Score paper relevance (0-10) |
| `summarizer` | gemini | gemini-2.0-flash | Summarize papers concisely |
| `connector` | openai | gpt-4o-mini | Find cross-paper connections |
| `thinker` | openai | gpt-4o | Deep mathematical analysis |
| `evaluator` | openai | gpt-4o-mini | Novelty and feasibility assessment |
| `context_builder` | gemini | gemini-2.0-flash | Summarize project state for memory |

**Personas** — located at `~/.ai-secretary/personas/` (editable .md files)

You can change any role to use any provider/model. To customize personas:

```bash
nano ~/.ai-secretary/personas/thinker.md
```

### Search Strategy

- **main_keywords** — each generates independent query
- **extra_keywords** — all ORed together into one additional query

Example:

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

---

## Expected Vault Structure

```
VaultRoot/
├── Project/
│   ├── ProjectName1/
│   │   ├── Idea.md              # Research ideas (parsed for keywords)
│   │   ├── Reference.md         # User's organized paper list with [[wikilinks]]
│   │   ├── Reference/           # Individual paper summaries (auto-generated)
│   │   │   └── 2026_Paper_Title_Author.md
│   │   ├── ArXiv_Digest/        # Consolidated paper lists (auto-generated)
│   │   │   └── 2026-02-05.md
│   │   ├── AI_Analysis/         # Auto-generated analysis results
│   │   │   └── 2026-02-05.md
│   │   ├── AI_Discussion/       # Saved chat conversations
│   │   │   └── 2026-02-07_chat.md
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

### Key Files

- **Idea.md** — contains research ideas, parsed for keywords
- **Reference.md** — user's organized paper list with `[[wikilinks]]` to `Annotations/`
- **Reference/** — auto-generated individual paper summaries
- **AI_Context.md** — persistent AI memory per project
- **AI_Discussion/** — saved chat conversations

---

## Output Files

### Reference Pages

**Location:** `Project/ProjectName/Reference/YYYY_Paper_Title_Author.md`

Individual markdown files for each paper:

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

### ArXiv Digest

**Location:** `Project/ProjectName/ArXiv_Digest/YYYY-MM-DD.md`

Consolidated list of papers from search session:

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

### [[2026_Diffusion_Motion_Control_Smith|Diffusion-based Motion Synthesis]]
**Authors:** Smith et al. | **Year:** 2026 | **Relevance:** 9/10

Motion control through diffusion models enables fine-grained guidance...

## Related Papers

### [[2026_Text_To_Motion_Jones|Text-Conditioned Motion Generation]]
**Authors:** Jones et al. | **Year:** 2026 | **Relevance:** 6/10

...

## Connections
- [[2026_Diffusion_Motion_Control_Smith]] and [[2026_Text_To_Motion_Jones]] both use transformer-based motion encoders
```

Papers scoring 7+ → "Highly Relevant Papers"
Papers scoring 5-6 → "Related Papers"
Papers scoring <5 → filtered out

### Idea Analysis

**Location:** `Project/ProjectName/AI_Analysis/YYYY-MM-DD.md`

5-step analysis results:

```markdown
---
date: 2026-02-05
project: "Motion Generation"
analysis_type: "deep"
ideas_analyzed: 3
---

# AI Analysis for Motion Generation

## Context Synthesis
[Summary of project state, recent papers, previous analysis evolution]

## Problem Formulation

**Mathematical Framework:**
The diffusion process can be formalized as...

**Objectives:**
1. Generate realistic human motion sequences
2. Condition on music and text descriptions

**Algorithms:**
- Diffusion model with transformer backbone
- Cross-attention for multimodal conditioning

## Novelty Assessment

**Unique Contributions:**
- Music-motion temporal alignment (novelty: 9/10)
- Sketch-based constraint integration (novelty: 8/10)

**Overlaps with Prior Work:**
- Text-to-motion diffusion models (2023-2024)

## Experiment Design

**Suggested Experiments:**
1. Baseline: Unconditional motion diffusion
2. Add music feature extraction
3. Evaluate motion-music synchronization

**Evaluation Metrics:**
- FID score for motion quality
- Beat alignment accuracy

## Suggestions

**Improve Novelty:**
- Add sketch-based interaction for fine-grained control

**Refine Method:**
- Use hierarchical diffusion for long sequences

**Next Steps:**
1. Implement baseline model
2. Collect motion-music dataset
3. Develop evaluation pipeline
```

### AI Context File

**Location:** `Project/ProjectName/AI_Context.md`

Persistent AI memory across sessions:

```markdown
---
project: "Motion Generation"
last_updated: 2026-02-05
---

# AI Context

## Project Description
Research on conditional motion generation using diffusion models...

## Key Concepts
- Diffusion models
- Music-conditioned generation
- Sketch-based control

## Recently Found Papers
- Diffusion-based Motion Synthesis (Smith et al., 2026)
- Text-Conditioned Motion Generation (Jones et al., 2026)

## Analysis History
- 2026-02-01: Initial formulation
- 2026-02-05: Added music conditioning

## Known Paper IDs
- arxiv:2026.12345
- arxiv:2026.67890
```

### AI Discussion

**Location:** `Project/ProjectName/AI_Discussion/YYYY-MM-DD_topic.md`

Saved chat conversations:

```markdown
---
date: 2026-02-07
project: "Motion Generation"
role: thinker
---

# Research Discussion: Motion Generation

**User:** How does my approach compare to diffusion-based methods?

**AI:** Based on your Idea.md and recent papers, your approach...

**User:** /add [[DiffMotion Paper]]

**AI:** Comparing with DiffMotion (Smith et al., 2026)...

[Full conversation saved]
```

---

## Workflow Examples

### Weekly Research Update

```bash
conda activate ai-secretary

# Search new papers across all projects
ai-secretary papers search

# Search personal research interests
ai-secretary papers interests

# Update AI memory
ai-secretary memory update

# Analyze main project
ai-secretary analyze -p "Your Main Project"

# Review context
ai-secretary memory show -p "Your Main Project"
```

### Deep Dive on Specific Project

```bash
conda activate ai-secretary

# Search papers with higher result limit
ai-secretary papers search -p "Motion Generation" --max-results 25

# Deep mathematical analysis
ai-secretary analyze -p "Motion Generation" --deep

# Check insights
ai-secretary memory show -p "Motion Generation"
```

### Interactive Research Session

```bash
conda activate ai-secretary

# Start chat with full project context
ai-secretary chat -p "Motion Generation"

# During chat:
# - Ask questions about your research
# - /add [[Paper Name]] to load specific papers
# - /add <url> to load web content
# - /save to save conversation
# - /exit when done

# Review saved conversation
cat Project/Motion\ Generation/AI_Discussion/2026-02-07_chat.md
```

### Adding a New Project

```bash
# 1. Create project folder in vault: Project/NewProject/
# 2. Add Idea.md with research ideas
# 3. Auto-discover and extract keywords
ai-secretary config sync

# 4. Search with auto-extracted keywords
ai-secretary papers search -p "NewProject"

# 5. Start research discussion
ai-secretary chat -p "NewProject"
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

---

## Troubleshooting

### Config not found

**Error:** `FileNotFoundError: Config not found at ~/.ai-secretary/config.yaml`

**Solution:**

```bash
ai-secretary init
```

### API keys not set

**Error:** `Error: Gemini API Key not set`

**Solution:**

```bash
nano ~/.ai-secretary/config.yaml
# Add keys under api_keys:

# Or use environment variables:
export GEMINI_API_KEY="sk-..."
export OPENAI_API_KEY="sk-..."
```

### Vault path doesn't exist

**Error:** `FileNotFoundError: Vault path not found`

**Solution:**

```bash
ai-secretary config show
# Verify path, then edit:
nano ~/.ai-secretary/config.yaml
```

### No projects discovered

**Error:** `No projects found in vault.`

**Solution:**

Ensure vault structure matches expected format:
1. `Project/` directory exists
2. Subdirectories inside `Project/` are treated as projects
3. At least one `.md` file in project folder

```bash
ls -la /path/to/vault/Project/
ai-secretary config sync
```

### Papers search returns no results

**Possible causes:**
- Keywords not extracted (check `Idea.md` exists)
- ArXiv categories too specific (check `default_categories`)
- Relevance threshold too high (lower in config, minimum is 5)
- Search window too narrow (increase `search_window_days`)

**Debug:**

```bash
ai-secretary memory show -p "Your Project"
ai-secretary config show
ai-secretary papers search -p "Your Project" --max-results 50
nano ~/.ai-secretary/config.yaml
```

### Google Scholar search fails

Google Scholar failures don't stop ArXiv results. To disable Scholar:

```yaml
arxiv:
  search_sources:
    - arxiv
```

### API rate limiting

**Error:** `RateLimitError`

**Solution:**
- Reduce `max_results_per_project` in config
- Wait before retrying
- For Gemini free tier: 1500 requests/day limit
- Consider upgrading to paid tier

---

## Project Structure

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

---

## Cost Management

### Gemini (Free Tier)

- 1500 requests/day
- Used for bulk paper summarization and relevance scoring
- Recommended for initial searches

Check usage after commands:

```
Gemini requests: 42 (remaining today: 1458)
```

### OpenAI (Paid)

- Used for complex idea analysis and deep reasoning
- More expensive than Gemini
- Primary cost driver for `--deep` analysis

### Optimization Tips

1. **Set `relevance_threshold` to 6-7** — filters papers before expensive analysis
2. **Use Gemini for bulk searches** — cheaper and faster
3. **Reserve OpenAI for `--deep` analysis** — only when needed
4. **Pre-filter with precise keywords** — more targeted searches = fewer requests
5. **Disable Google Scholar if not needed** — set `search_sources: [arxiv]`

---

## Running Tests

```bash
# Install dev dependencies
pip install -e ".[dev]"

# Run full test suite
conda activate ai-secretary
python -m pytest tests/ -v

# Run specific test file
python -m pytest tests/test_config.py -v

# Run with coverage
python -m pytest tests/ -v --cov=ai_secretary
```

---

## License

See LICENSE file in the repository.
