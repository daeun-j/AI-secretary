# MCP Tools Reference

Server: `namoo-mcp` (entry point) or `python -m ai_secretary.mcp_server`
Config: `.claude/skills/namoo/mcp.json`

## Vault Queries (read-only, fast)

| Tool | Args | Description |
|------|------|-------------|
| `project_list()` | | All projects with phase, deadline, paper counts (slow — reads all files) |
| `project_status(project_name)` | project_name: str | Detailed status + tracker content for one project |
| `dashboard()` | | Full overview: projects + TickTick + suggested actions |
| `ticktick_status()` | | Overdue/due/upcoming/high-priority tasks from TickTick API |
| `reading_list_status()` | | Current reading list progress (checked/unchecked) |
| `open_questions(project_name)` | project_name: str | Content of project's Questions.md |

## Reports (write)

| Tool | Args | Description |
|------|------|-------------|
| `generate_report(type, no_ai?)` | type: daily/weekly/monthly | Generate and save report to vault |
| `backfill_report_ai(type, date?)` | type + optional date str | Backfill missing AI insights |
| `period_report(start, end)` | YYYY-MM-DD dates | Aggregate vault activity for date range |

## Maintenance (write)

| Tool | Args | Description |
|------|------|-------------|
| `memory_update(project?)` | optional project_name | Refresh AI_Context.md (calls LLM) |
| `config_sync()` | | Auto-discover new vault projects |

## TickTick Sync (external API)

| Tool | Args | Description |
|------|------|-------------|
| `ticktick_sync(direction?)` | all/reading-list/completions/from-ticktick | Bidirectional sync |

## Analysis

For project analysis, use the CLI directly (multi-model Gemini Pro + Claude pipeline):
`/home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai analyze -p <PROJECT> [--deep] [--mode stress-test]`

| Tool | Args | Description |
|------|------|-------------|
| `generate_reading_list()` | | Weekly curated paper search via Claude CLI |

## Search

| Tool | Args | Description |
|------|------|-------------|
| `search_vault(query, mode?, n?)` | query + hybrid/semantic/keyword + max_results | qmd semantic search |

## Paper Management

For paper saving, use WebFetch (read) + Write (save) directly — no MCP tools needed.
For arxiv papers, fetch `https://arxiv.org/html/{id}` for full text.

## Reflection (write)

| Tool | Args | Description |
|------|------|-------------|
| `log_reflection(text, type?)` | text + daily/weekly/monthly | Append to report's ## Reflection section |
