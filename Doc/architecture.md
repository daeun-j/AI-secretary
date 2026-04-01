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
    ollama_client.py   # Ollama via OpenAI-compatible API (qwen3)

  arxiv/
    search.py          # ArXiv API search, query building, relevance scoring

  scholar/
    search.py          # Google Scholar search via scholarly

  analysis/
    prompts.py         # All LLM prompt templates (40+ templates)
    summarizer.py      # Paper summarization + PDF extraction
    connections.py     # Cross-paper connection finder
    idea_analyzer.py   # Multi-step analysis pipeline (8-12 steps)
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

### Role-Based LLM Routing
6 roles, each with provider/model/persona/temperature:
- `searcher` (Ollama/qwen3) — paper relevance scoring
- `summarizer` (Ollama/qwen3) — paper summarization
- `connector` (Ollama/qwen3) — cross-paper connections
- `thinker` (Gemini Pro) — deep mathematical analysis
- `evaluator` (Gemini Pro) — novelty/feasibility assessment
- `context_builder` (Ollama/qwen3) — project context summaries

### Multi-Step Analysis Pipeline
Standard mode (8 steps): context → formulation → critique → refined →
novelty → pivot? → experiments → suggestions.
Deep mode adds iterative evidence-backed verification (up to 12 steps).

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
into a cross-referenced user model. Updated incrementally (ADD/BOOST/KEEP/DEMOTE)
on weekly reports, fully rebuilt on monthly reports. Used by the Namoo daemon for
response personalization and proactive intervention.
