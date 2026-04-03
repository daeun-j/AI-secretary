# Architecture

## System Overview

AI Secretary (namoo-ai) is a Python CLI + MCP server for managing an Obsidian
research vault. It runs both as a CLI tool and as an always-on daemon via
Claude Code + Discord.

```
                     ┌──────────────────────────────────────────┐
  Discord ──────────>│  Namoo Daemon (Claude Code + channels)   │
  SSH terminal ─────>│  systemd user service / tmux session     │
                     └─────────┬────────────┬───────────────────┘
                               │            │
                     ┌─────────▼──┐   ┌─────▼──────────┐
                     │ MCP Server │   │ Claude Code     │
                     │ (18 tools) │   │ (Read/Write/    │
                     │ via stdio  │   │  Bash/Grep)     │
                     └─────┬──────┘   └────────────────┘
                           │
              ┌────────────┼────────────────┐
              ▼            ▼                ▼
     ┌────────────┐ ┌───────────┐  ┌──────────────┐
     │ Vault I/O  │ │ LLM Layer │  │ External APIs│
     │ reader.py  │ │ router.py │  │ ticktick.py  │
     │ writer.py  │ │ gemini.py │  │ arxiv/       │
     │ obsidian/  │ │ openai.py │  │ scholar/     │
     └─────┬──────┘ │ ollama.py │  │ calendar.py  │
           │        └───────────┘  └──────────────┘
           ▼
     Obsidian Vault (rclone mount)
```

## Module Map

```
src/ai_secretary/
  cli.py              # Click CLI entry point (namoo-ai)
  config.py           # Pydantic config (loads ~/.ai-secretary/config.yaml)
  mcp_server.py       # FastMCP server (18 tools, stdio transport)
  reports.py           # Report generation: daily, weekly, monthly, period
  ticktick.py          # TickTick API: OAuth2, task CRUD, bidirectional sync
  interests.py         # Interest profiling, weekly reading list generation
  calendar.py          # Google Calendar via gws CLI

  vault/
    models.py          # Dataclasses: Project, PaperResult, Annotation, etc.
    reader.py          # Parse vault: projects, annotations, bibliography
    writer.py          # Write Obsidian markdown: Reference, Digest, Analysis
    obsidian_cli.py    # Wrapper for obsidian-cli + qmd semantic search

  llm/
    base.py            # Abstract LLM interface (BaseLLM, LLMResponse)
    router.py          # Role-based routing (6 roles) + usage tracking
    gemini.py          # google-genai SDK client
    openai_client.py   # OpenAI SDK client
    ollama_client.py   # Ollama via OpenAI-compatible API (Gemma 4 26B MoE)

  arxiv/
    search.py          # ArXiv API search, query building, relevance scoring

  scholar/
    search.py          # Google Scholar search via scholarly

  analysis/
    prompts.py         # All LLM prompt templates (40+ templates)
    summarizer.py      # Paper summarization + PDF extraction
    connections.py     # Cross-paper connection finder
    idea_analyzer.py   # 4-step multi-model analysis (Gemini + Claude CLI), plus legacy pipeline
    questions.py       # Research question extraction and tracking
    activity_insights.py # Behavioral profiling from cross-source data (logs, calendar, tasks, focus, vault)

  memory/
    context.py         # Per-project persistent AI context (AI_Context.md)

  chat/
    backend.py         # Chat backends: API, Gemini CLI, Claude CLI
    context.py         # System prompt assembly for chat sessions
    passthrough.py     # Interactive CLI passthrough mode
    evaluate.py        # Dual-backend evaluate mode
```

## Key Design Patterns

### Three-Tier LLM Architecture

The system uses a three-tier model strategy:

**Tier 1 — Claude CLI (daemon/orchestrator)**: Runs as the Namoo daemon.
Handles deep reasoning, multi-step planning, cross-source synthesis,
proactive interventions, and all user-facing conversation. Also serves as
the critique and synthesis engine in the 4-step analysis pipeline (steps 2 & 4).

**Tier 2 — Gemma 4 26B MoE (local, RTX 4090)**: Handles structured,
lighter-weight LLM tasks routed via the role system. Fast, free, and
private — runs entirely on-device with Q4_K_M quantization, flash
attention, and q8_0 KV cache. Stored on HDD (`/mnt/hdd/Ollama/`).

**Tier 3 — Gemini Pro API**: Deep mathematical analysis and formulation
via the `thinker` and `evaluator` roles. Used in analysis pipelines
(steps 1 & 3 of the 4-step pipeline).

### Role-Based LLM Routing
6 roles, each with provider/model/persona/temperature:
- `searcher` (Ollama/Gemma 4 26B) — paper relevance scoring
- `summarizer` (Ollama/Gemma 4 26B) — paper summarization
- `connector` (Ollama/Gemma 4 26B) — cross-paper connections
- `thinker` (Gemini Pro) — deep mathematical analysis
- `evaluator` (Gemini Pro) — novelty/feasibility assessment
- `context_builder` (Ollama/Gemma 4 26B) — project context summaries

### Multi-Model Analysis Pipeline (`analyze_idea_multimodel`)
4-step iterative pipeline alternating between Gemini Pro and Claude CLI:

1. **Gemini Pro (API)** — Formulation / exploration / review analysis
2. **Claude CLI** — Critique / evaluation / adversarial review
3. **Gemini Pro (API)** — Refinement / development / response drafting
4. **Claude CLI (--resume)** — Synthesis / recommendation / rebuttal

5 feedback modes: `explore`, `formulate`, `stress_test` (default),
`pre_submit`, `post_review`. Supports `on_critique` callback for
researcher review between steps 2 and 3.

A legacy single-router pipeline (`analyze_idea`, 8 steps) also exists
in `idea_analyzer.py` but is not the primary analysis path.

### Chat Backends
Three swappable backends: `gemini` (CLI), `claude` (CLI), `api` (Python).
Passthrough mode injects project context as system prompt.
Evaluate mode: primary answers, secondary critiques.

### MCP Server
FastMCP server with 18 tools exposed via stdio transport.
Used by Namoo daemon (Claude Code) for structured vault operations.
Read-only queries use Claude's native file tools for speed.

### Behavioral Profiling
Persistent profile at `config/behavioral_profile.md` synthesizes 5 data sources
(activity logs, TickTick focus, Google Calendar, TickTick tasks, vault annotations)
into a cross-referenced user model. Used by the Namoo daemon for response
personalization and proactive intervention.

Update cycle:
- **Weekly** (incremental): Gemma 4 applies ADD/BOOST/KEEP/DEMOTE updates from
  7-day activity window
- **Monthly** (full rebuild): Claude-directed Gemma pre-digest pipeline:
  1. Claude reads current profile + most recent week's raw logs
  2. Claude generates a focus prompt (what to extract from older weeks)
  3. Gemma digests each older week guided by the focus prompt
  4. Claude rebuilds the profile from focused digests + current week raw +
     structured data (focus time, calendar, tasks, vault)

This approach preserves raw thinking/reaction patterns (quotes from logs)
while keeping token usage efficient for the monthly rebuild.
