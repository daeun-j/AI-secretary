# MCP Server Tools Reference

Server: `namoo-mcp` (entry point) or `python -m ai_secretary.mcp_server`
Transport: stdio | Config: `~/.namoo/mcp.json`

## Vault Queries (read-only)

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

For project analysis, use the CLI: `namoo-ai analyze -p <PROJECT> [--deep] [--mode stress-test]`

| Tool | Args | Description |
|------|------|-------------|
| `generate_reading_list()` | | Weekly curated paper search via Claude CLI |

## Search

| Tool | Args | Description |
|------|------|-------------|
| `search_vault(query, mode?, n?)` | query + hybrid/semantic/keyword + max_results | qmd semantic search |
| `search_interactions(query, since?, until?, project?, category?, source?, limit?)` | query + filters | FTS5 search over Discord/CLI interaction logs. Cross-session recall. Backed by `.env/interactions.db` — rebuild with `namoo-ai interactions rebuild`. |
| `log_recent(days?)` | int (default 2) | Read the last N days of raw activity logs from `<vault>/99. Logs/raw/YYYY-MM-DD.md`. Used by daemon on wake-up to reconstruct recent context after restart or compaction. |

## Paper Management

Paper saving is handled directly by Claude CLI (WebFetch + Write).
No MCP tools needed.

## Reflection (write)

| Tool | Args | Description |
|------|------|-------------|
| `log_reflection(text, type?)` | text + daily/weekly/monthly | Append to report's ## Reflection section |

## Wiki (knowledge synthesis layer)

| Tool | Args | Description |
|------|------|-------------|
| `wiki_list(category?)` | concepts/methods/entities/syntheses | List all wiki pages (optionally filtered) |
| `wiki_read(category, slug)` | category + slug | Read a specific wiki page (frontmatter + body) |
| `wiki_write(category, title, content, tags?, linked_papers?, projects?, summary?)` | see args | Create or update a wiki page; auto-rebuilds index |
| `wiki_search(query)` | search string | Search wiki by title, tags, summary |
| `wiki_connections(project_name?)` | optional project filter | Read persisted cross-paper connections |
| `wiki_lint()` | | Health check: orphans, stale pages, missing pages, broken links |
| `wiki_maintain()` | | Lint + actionable fix instructions (used by health check cron) |
| `wiki_refresh_candidates(days?)` | int (default 2) | List Annotation files modified in the last N days that may need wiki updates. Used by the nightly wiki-refresh cron as the work queue. |
| `wiki_timeline_append(category, slug, entry, date?)` | category + slug + one-line entry + optional YYYY-MM-DD | Append a dated changelog entry to a wiki page's `## Timeline` section. LLM-maintained temporal memory (Karpathy LLM Wiki pattern, no SQL). Entries auto-sorted newest-first, capped at 40. |
| `wiki_timeline_read(category, slug)` | category + slug | Read the Timeline section entries of a wiki page. |

## Behavioral Profile

| Tool | Args | Description |
|------|------|-------------|
| `behavioral_profile(action?)` | "show" / "update" / "regenerate" | View, incrementally update (7d, qwen3), or full rebuild (30d, Claude CLI) the persistent behavioral profile. Profile integrates activity logs, TickTick focus time, Google Calendar, TickTick tasks, and vault reading data into a cross-referenced user model with sections: Work Patterns, Research Style, Strengths, Weaknesses & Coaching Triggers, Expertise Map, Communication Preferences, Timing Awareness, Proactive Behavior Rules, Active Habits |
