# API Reference

Complete function/class inventory by module.

## config.py

| Name | Description |
|------|-------------|
| `Config(BaseModel)` | Master config: vault_path, api_keys, roles, projects, interests, output, chat |
| `RoleConfig(BaseModel)` | Per-role LLM settings: provider, model, persona, temperature |
| `ProjectConfig(BaseModel)` | Per-project: main_keywords, extra_keywords, categories |
| `load_config(path?) -> Config` | Load from `~/.ai-secretary/config.yaml` |
| `save_config(config, path?) -> Path` | Save config back to YAML |

## vault/models.py

| Name | Fields | Description |
|------|--------|-------------|
| `Project` | name, path, phase, deadline, keywords, ideas, todos, raw_content | Research project with all vault data |
| `PaperResult` | arxiv_id, title, authors, abstract, published, relevance_score, summary | Paper from search |
| `Annotation` | title, path, year, authors, tags, fields, content_summary | Paper annotation from vault |
| `ProjectDeadline` | target_conference, deadline, deadline_type, days_remaining | Deadline tracking |
| `ConnectionResult` | source, target, description, confidence | Cross-paper connection |
| `IdeaAnalysis` | project_name, date, problem_formulation, novelty_assessment | Analysis pipeline result |
| `IdeaNote` | name, path, status, core_intuition, approach_sketch | Raw idea from vault |

## vault/reader.py

| Function | Description |
|----------|-------------|
| `VaultReader(vault_path)` | Main vault parser |
| `.discover_projects() -> list[str]` | Find project folders under Project/ |
| `.read_project(name) -> Project` | Read full project (all .md files, frontmatter, wikilinks) |
| `.read_annotations() -> dict[str, list[Annotation]]` | Read annotations by topic folder |
| `parse_frontmatter(text) -> (dict, str)` | Extract YAML frontmatter and body |
| `extract_wikilinks(text) -> list[str]` | Extract [[wikilink]] references |

## vault/writer.py

| Function | Description |
|----------|-------------|
| `write_paper_reference(project_path, paper, project_name) -> Path` | Write Reference/*.md with frontmatter |
| `write_arxiv_digest(project_path, project_name, papers, connections) -> Path` | Write ArXiv_Digest/YYYY-MM-DD.md |
| `write_context_file(project_path, project_name, summary) -> Path` | Write 1. AI_Context.md |
| `write_idea_analysis(project_path, ...) -> Path` | Write AI_Analysis/YYYY-MM-DD.md |

## vault/obsidian_cli.py

| Function | Description |
|----------|-------------|
| `ObsidianCLI(vault_path, vault_name?)` | Wrapper for obsidian-cli + qmd |
| `.search(query, mode?, n?) -> list[dict]` | Semantic/hybrid/keyword search via qmd |
| `.qmd_index(force?) -> bool` | Index vault for semantic search |
| `.safe_move(src, dest) -> Path` | Move file and update wikilinks |

## llm/router.py

| Function | Description |
|----------|-------------|
| `LLMRouter(config)` | Route tasks to LLM by role |
| `.generate(prompt, role, temperature?, max_tokens?) -> LLMResponse` | Generate using role config |
| `.generate_chat(messages, role, ...) -> LLMResponse` | Multi-turn using role config |
| `.usage -> UsageTracker` | Token usage tracking |

## llm/ clients

| Class | Provider |
|-------|----------|
| `GeminiClient(api_key, model)` | google-genai SDK |
| `OpenAIClient(api_key, model)` | OpenAI SDK |
| `OllamaClient(model, base_url?)` | Ollama via OpenAI-compatible API |

All implement `BaseLLM`: `.generate()`, `.generate_chat()`, `.name()`

## analysis/summarizer.py

| Function | Description |
|----------|-------------|
| `download_and_extract_pdf(pdf_url) -> str?` | Download PDF, extract text (30k char limit) |
| `summarize_paper(paper, project, router, full_text?) -> str` | Brief 3-bullet summary (What/How/Relevance) |
| `summarize_paper_detailed(paper, project, router, full_text?) -> str` | Detailed structured summary for Reference pages |
| `summarize_papers(papers, project, router) -> list[PaperResult]` | Batch summarize with PDF download |

## analysis/idea_analyzer.py

| Function | Description |
|----------|-------------|
| `IdeaAnalyzer(config, router, reader)` | Multi-step analysis pipeline |
| `.analyze(project, deep?, mode?) -> dict` | Run 8-12 step pipeline, save output |

Steps: context synthesis → formulation → critique → refined → novelty →
pivot? → experiments → suggestions. Deep mode adds evidence + verification.

## analysis/activity_insights.py

| Function | Description |
|----------|-------------|
| `generate_weekly_insights(cfg, end_date?) -> str` | Weekly behavioral analysis via Gemma 4/Ollama |
| `generate_monthly_insights(cfg, end_date?) -> str` | Monthly behavioral analysis via Claude CLI |
| `load_behavioral_profile() -> str` | Load persistent behavioral profile (or empty string) |
| `generate_behavioral_profile(cfg, days?) -> str` | Full rebuild from all data sources (default 30 days, Claude CLI). Integrates activity logs, focus time, calendar, tasks, and vault reading data |
| `update_behavioral_profile(cfg, days?) -> str` | Incremental ADD/BOOST/KEEP/DEMOTE update (default 7 days, Gemma 4 for weekly / Claude CLI for longer) |
| `_build_calendar_context(days) -> str` | Build Google Calendar summary: meeting count, hours/day, heavy days, free days |
| `_build_task_context(days) -> str` | Build TickTick task summary: active/overdue/completed counts, overdue details, completion velocity |
| `_build_vault_context(days) -> str` | Build vault reading summary: papers read, topic folders, recent titles |
| `BEHAVIORAL_PROFILE_PATH` | `config/behavioral_profile.md` (gitignored) |

## analysis/connections.py

| Function | Description |
|----------|-------------|
| `find_connections(papers, project, router) -> list[ConnectionResult]` | Find connections between papers |

## memory/context.py

| Function | Description |
|----------|-------------|
| `ProjectContext(project, context_filename?)` | Manages AI_Context.md |
| `.update_context_file(router, ...) -> Path` | Regenerate context from vault |
| `.get_context_for_prompt() -> str` | Get existing context for injection |
| `update_global_context(vault_path, projects, router) -> Path` | Cross-project context |

## reports.py

| Function | Description |
|----------|-------------|
| `gather_project_data(reader, cfg) -> list[dict]` | All project status data, sorted by deadline |
| `gather_ticktick_context(deadline_only?, horizon_days?) -> dict` | TickTick task buckets |
| `gather_vault_activity(vault_path, project_names, days?, cutoff?) -> dict` | Count papers/analyses/digests in window |
| `generate_daily_report(cfg, reader, no_ai?) -> (str, dict, Path)` | Generate daily report |
| `generate_weekly_report(cfg, reader, no_ai?) -> (str, dict, Path)` | Generate weekly report |
| `generate_monthly_report(cfg, reader, no_ai?) -> (str, dict, Path)` | Generate monthly report |
| `backfill_ai_insights(cfg, reader, type, date?) -> (bool, str, Path?)` | Backfill missing AI insights |
| `sync_reading_to_ticktick(vault_path) -> dict` | Vault reading list → TickTick tasks |
| `sync_vault_completions(vault_path) -> dict` | Completed papers → TickTick completions |
| `sync_ticktick_to_vault(vault_path) -> dict` | TickTick completions → vault checkboxes |

## ticktick.py

| Function | Description |
|----------|-------------|
| `is_configured() -> bool` | Check TickTick OAuth |
| `get_all_tasks() -> list[dict]` | All open tasks |
| `get_tasks_due_today() -> list[dict]` | Due today |
| `get_overdue_tasks() -> list[dict]` | Overdue |
| `get_completed_tasks(days?) -> list[dict]` | Recently completed |
| `create_task(title, project_id?, due_date?, tags?) -> dict?` | Create task |
| `complete_task(task_id) -> bool` | Mark complete |
| `find_task_by_title(title) -> dict?` | Find by name |

## interests.py

| Function | Description |
|----------|-------------|
| `generate_weekly_reading_list(config, reader) -> dict` | Curated reading list via Claude CLI |
| `update_interest_profile(vault_path, router) -> str` | Update interest profile from annotations |

## calendar.py

| Function | Description |
|----------|-------------|
| `get_todays_events() -> list[dict]` | Today's calendar via gws CLI |
| `compute_available_hours(events) -> (float, list)` | Free time slots |

## chat/backend.py

| Class | Description |
|-------|-------------|
| `GeminiCLIBackend` | Gemini CLI passthrough |
| `ClaudeCLIBackend` | Claude CLI passthrough |
| `APIBackend` | Python API mode with LLMRouter |
| `create_backend(type, cfg) -> ChatBackend` | Factory function |
