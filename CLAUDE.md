# AI Secretary (namoo-ai)

Python CLI + MCP server for managing an Obsidian research vault. Searches papers,
summarizes them, analyzes ideas, generates reports, and runs as an always-on
Discord-connected daemon.

## Quick Reference

- **Environment**: Python 3.11, conda env `ai-secretary`
- **Install**: `pip install -e ".[dev]"`
- **Test**: `python -m pytest tests/ -v`
- **CLI**: `namoo-ai` | **MCP**: `namoo-mcp`

## Namoo (AI Secretary Daemon)

Namoo is the always-on AI research secretary. It runs as a Claude Code skill
(`.claude/skills/namoo/`) with a Discord-connected daemon mode.

- **Skill**: `.claude/skills/namoo/SKILL.md` — identity, capabilities, decision framework
- **Supporting files**: `.claude/skills/namoo/*.md` — vault structure, MCP tools, workflows, scheduling
- **MCP server**: `src/ai_secretary/mcp_server.py` — vault operations as tools
- **Config**: `config/config.yaml` (tracked) + `.env/secrets.yaml` (gitignored)
- **Personas**: `config/personas/` — LLM role prompts
- **Start daemon**: `.claude/skills/namoo/start.sh`
- **Full docs**: `Doc/namoo.md`

## Documentation (Doc/)

| File | What's in it |
|------|-------------|
| `Doc/architecture.md` | System architecture, module map, design patterns |
| `Doc/api-reference.md` | All functions/classes by module with signatures |
| `Doc/cli-reference.md` | Every CLI command with options |
| `Doc/mcp-tools.md` | All MCP server tools with args |
| `Doc/vault-structure.md` | Obsidian vault layout, frontmatter formats |
| `Doc/namoo.md` | Namoo secretary: architecture, skill structure, Discord workflows, scheduling, config |

## Project Structure (overview)

```
src/ai_secretary/
  cli.py, config.py, mcp_server.py, reports.py, ticktick.py, interests.py, calendar.py
  vault/   — models.py, reader.py, writer.py, wiki.py, obsidian_cli.py
  llm/     — base.py, router.py, gemini.py, openai_client.py, ollama_client.py
  arxiv/   — search.py
  scholar/ — search.py
  analysis/— prompts.py, summarizer.py, connections.py, idea_analyzer.py, questions.py
  memory/  — context.py
  chat/    — backend.py, context.py, passthrough.py, evaluate.py

.claude/skills/namoo/  — Namoo skill (SKILL.md + supporting docs + mcp.json + start.sh)
config/                — Project config, personas, interest profile, reading tracker
.env/                  — Secrets, TickTick tokens, cache, logs (gitignored)
```

## Key Conventions

- Uses `google-genai` SDK (NOT deprecated `google-generativeai`)
- All files use `from __future__ import annotations`
- Data models: plain `@dataclass` | Config: Pydantic `BaseModel`
- Obsidian output: YAML frontmatter, `[[wikilinks]]`, callouts, LaTeX math
- ArXiv queries sanitized via `_sanitize_query()` — LaTeX breaks the API
- Paper tags extracted from title keywords (not ArXiv categories)
- `PaperResult.source`: `"arxiv"` or `"scholar"`
- Three-tier LLM: Claude CLI (orchestrator/daemon), Gemma 4 26B MoE local (searcher/summarizer/connector/context_builder), Gemini Pro API (thinker/evaluator)
- Analysis pipeline: 4-step multi-model (`analyze_idea_multimodel`) — Gemini formulates, Claude critiques, Gemini refines, Claude synthesizes
- Role-based LLM routing: 6 roles (searcher, summarizer, connector, thinker, evaluator, context_builder)
- Config: `config/config.yaml` (tracked) + `.env/secrets.yaml` (gitignored, merged at load)
- Personas: `config/personas/` (6 role .md files, referenced by filename in config.yaml)

## Wiki Layer

The Wiki (`vault/wiki.py`) is a persistent knowledge synthesis layer in the vault.
LLM-maintained concept/method/entity/synthesis pages that compound over time.

- **Module**: `src/ai_secretary/vault/wiki.py` — page CRUD, index, connections, lint
- **MCP tools**: `wiki_list`, `wiki_read`, `wiki_write`, `wiki_search`, `wiki_connections`, `wiki_lint`
- **Vault location**: `Study/Wiki/` with subdirs: concepts/, methods/, entities/, syntheses/
- **Integration**: Wiki context feeds into AI_Context generation (`memory/context.py`)
- **Lint**: Weekly health check via scheduled task — orphans, stale pages, broken links
- **Connections**: `find_connections()` results can be persisted via `persist_connections()`

## When Modifying

- CLI commands/features → update `Doc/cli-reference.md` and `README.md`
- MCP tools → update `Doc/mcp-tools.md`
- Architecture changes → update `Doc/architecture.md`
- Wiki changes → update `Doc/vault-structure.md` and `Doc/mcp-tools.md`
- Vault format changes → update `Doc/vault-structure.md`
- Namoo skill/daemon → update `Doc/namoo.md` and `.claude/skills/namoo/`
- Config paths → update `config.py` (PROJECT_ROOT-based paths)
