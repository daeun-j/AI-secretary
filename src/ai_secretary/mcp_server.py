"""MCP server exposing ai-secretary functions as structured tools.

Run standalone:
    python -m ai_secretary.mcp_server

Or via the entry-point:
    namoo-mcp
"""

from __future__ import annotations

import json
import logging
import traceback
from datetime import datetime, timedelta
from pathlib import Path

from mcp.server.fastmcp import FastMCP

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Activity logging for MCP tool calls
# ---------------------------------------------------------------------------

# Map tool names to (category, summary_template) for activity logging.
# Tools not in this map are not logged (status checks, low-signal ops).
_TOOL_ACTIVITY_MAP: dict[str, tuple[str, str]] = {
    "generate_report": ("report", "Generated {report_type} report"),
    "generate_reading_list": ("paper_work", "Generated weekly reading list"),
    "search_vault": ("research_discussion", "Vault search: {query}"),
    "log_reflection": ("reflection", "Logged {report_type} reflection"),
    "memory_update": ("admin", "Updated project memory"),
    "config_sync": ("admin", "Synced config"),
    "ticktick_sync": ("admin", "Synced TickTick"),
    "backfill_report_ai": ("report", "Backfilled AI insights for {report_type} report"),
    "behavioral_profile": ("admin", "Behavioral profile: {action}"),
    "period_report": ("report", "Generated period report {start_date} to {end_date}"),
    "open_questions": ("research_discussion", "Checked open questions for {project_name}"),
    "wiki_write": ("admin", "Wiki page updated: {title} ({category})"),
    "wiki_generate": ("admin", "Wiki generation (force={force})"),
    "wiki_lint": ("admin", "Wiki lint check"),
}


def _log_tool_activity(tool_name: str, kwargs: dict) -> None:
    """Log an MCP tool call as user activity (best-effort, never raises)."""
    try:
        if tool_name not in _TOOL_ACTIVITY_MAP:
            return
        category, summary_tpl = _TOOL_ACTIVITY_MAP[tool_name]
        summary = summary_tpl.format_map({k: v for k, v in kwargs.items() if v})

        project = kwargs.get("project_name")
        topics: list[str] = []
        if "query" in kwargs:
            topics.append(str(kwargs["query"])[:50])

        from ai_secretary.activity import log_activity
        log_activity(
            source=f"mcp:{tool_name}",
            category=category,
            summary=summary,
            project=project,
            topics=topics or None,
        )
    except Exception:
        pass  # Never let logging break tool execution


mcp = FastMCP(
    "namoo",
    instructions=(
        "Namoo AI Secretary — tools for managing an Obsidian research vault, "
        "generating reports, searching papers, tracking tasks, and analyzing "
        "research ideas. All tools operate on a local Obsidian vault."
    ),
)


# ---------------------------------------------------------------------------
# Helpers — lazy-loaded singletons
# ---------------------------------------------------------------------------

_cfg = None
_reader = None


def _get_cfg():
    global _cfg
    if _cfg is None:
        from ai_secretary.config import load_config

        _cfg = load_config()
    return _cfg


def _get_reader():
    global _reader
    if _reader is None:
        from ai_secretary.vault.reader import VaultReader

        cfg = _get_cfg()
        _reader = VaultReader(cfg.vault_path)
    return _reader


# ---------------------------------------------------------------------------
# Vault Query Tools (read-only, fast)
# ---------------------------------------------------------------------------


@mcp.tool()
def project_list() -> str:
    """List all active research projects with phase, deadline, and paper counts.

    Returns a JSON array of project summaries, sorted by deadline urgency.
    """
    from ai_secretary.reports import gather_project_data

    cfg = _get_cfg()
    reader = _get_reader()
    data = gather_project_data(reader, cfg, include_archived=True)
    # Slim down for readability
    result = []
    for d in data:
        entry = {
            "name": d["name"],
            "phase": d["phase"],
            "papers_summarized": d["paper_counts"]["AI-Summarized"],
            "papers_to_read": d["paper_counts"]["to read"],
            "papers_complete": d["paper_counts"]["Complete"],
            "has_context": d["has_context"],
            "context_stale": d["context_stale"],
        }
        if d.get("archived"):
            entry["archived"] = True
            entry["tag"] = "archived"
        if d["deadline_days"] is not None:
            entry["deadline_days"] = d["deadline_days"]
            entry["target"] = d["target"]
        if d["last_reading_list_days"] is not None:
            entry["last_reading_list_days"] = d["last_reading_list_days"]
        if d["last_analysis_days"] is not None:
            entry["last_analysis_days"] = d["last_analysis_days"]
        if d["open_questions"] > 0:
            entry["open_questions"] = d["open_questions"]
        result.append(entry)
    return json.dumps(result, indent=2)


@mcp.tool()
def project_status(project_name: str) -> str:
    """Get detailed status for a specific project.

    Args:
        project_name: Exact project folder name (e.g. "DirectReassembly").

    Returns phase, deadline, paper counts, context status, open questions,
    recent activity, and the project tracker content.
    """
    from ai_secretary.reports import gather_project_data

    cfg = _get_cfg()
    reader = _get_reader()
    data = gather_project_data(reader, cfg)

    match = [d for d in data if d["name"] == project_name]
    if not match:
        available = [d["name"] for d in data]
        return json.dumps({"error": f"Project '{project_name}' not found", "available": available})

    d = match[0]

    # Also read the tracker file for extra context
    tracker_content = ""
    tracker_path = Path(cfg.vault_path) / "Project" / project_name / cfg.output.tracker_file
    if tracker_path.exists():
        try:
            tracker_content = tracker_path.read_text(encoding="utf-8")[:3000]
        except OSError:
            pass

    result = {**d, "tracker_content": tracker_content}
    return json.dumps(result, indent=2, default=str)


@mcp.tool()
def dashboard() -> str:
    """Full project overview dashboard.

    Returns all projects with status, deadlines, paper counts, TickTick tasks,
    and suggested actions. Similar to `namoo-ai dashboard`.
    """
    from ai_secretary.reports import (
        gather_project_data,
        gather_ticktick_context,
        _build_suggested_actions,
    )

    cfg = _get_cfg()
    reader = _get_reader()
    projects = gather_project_data(reader, cfg)
    tt = gather_ticktick_context(deadline_only=False, horizon_days=None)
    actions = _build_suggested_actions(projects)

    result = {
        "projects": projects,
        "ticktick": {
            "available": tt["available"],
            "overdue_count": len(tt["overdue"]),
            "overdue": [t["title"] for t in tt["overdue"][:5]],
            "due_today_count": len(tt["due_today"]),
            "due_today": [t["title"] for t in tt["due_today"][:5]],
            "high_priority_count": len(tt["high_priority"]),
        },
        "suggested_actions": actions,
    }
    return json.dumps(result, indent=2, default=str)


@mcp.tool()
def ticktick_status() -> str:
    """Get TickTick task overview: overdue, due today, upcoming, high priority.

    Returns structured task data from TickTick.
    """
    from ai_secretary.reports import gather_ticktick_context

    tt = gather_ticktick_context(deadline_only=False, horizon_days=7)
    if not tt["available"]:
        return json.dumps({"error": "TickTick not configured"})

    result = {
        "overdue": tt["overdue"][:10],
        "due_today": tt["due_today"][:10],
        "upcoming": tt["upcoming"][:10],
        "high_priority": tt["high_priority"][:10],
        "total_open": len(tt["all_tasks"]),
    }
    return json.dumps(result, indent=2, default=str)


@mcp.tool()
def reading_list_status() -> str:
    """Get current reading list progress: checked and unchecked items.

    Reads the latest weekly reading list file from the vault.
    """
    from ai_secretary.reports import _build_reading_section

    cfg = _get_cfg()
    vault_path = Path(cfg.vault_path)
    _, items = _build_reading_section(vault_path)

    checked = [r for r in items if r.get("checked")]
    unchecked = [r for r in items if not r.get("checked")]

    return json.dumps({
        "total": len(items),
        "read": len(checked),
        "remaining": len(unchecked),
        "unchecked_items": [r.get("title", r.get("line", "")) for r in unchecked[:15]],
    }, indent=2)


@mcp.tool()
def open_questions(project_name: str) -> str:
    """Get open research questions for a project.

    Args:
        project_name: Exact project folder name.

    Returns the content of the project's Questions.md file.
    """
    cfg = _get_cfg()
    q_path = Path(cfg.vault_path) / "Project" / project_name / cfg.output.questions_file
    if not q_path.exists():
        return json.dumps({"error": f"No questions file found for '{project_name}'"})
    try:
        content = q_path.read_text(encoding="utf-8")
    except OSError as e:
        return json.dumps({"error": str(e)})
    return content


# ---------------------------------------------------------------------------
# Report Generation Tools (write, slower)
# ---------------------------------------------------------------------------


@mcp.tool()
def generate_report(report_type: str, no_ai: bool = False) -> str:
    """Generate a daily, weekly, or monthly report.

    Args:
        report_type: One of "daily", "weekly", "monthly".
        no_ai: If true, skip Claude CLI AI insight generation.

    Returns the report file path and a summary of what was generated.
    The report is saved to the vault automatically.
    """
    from ai_secretary.reports import (
        generate_daily_report,
        generate_weekly_report,
        generate_monthly_report,
    )

    cfg = _get_cfg()
    reader = _get_reader()

    generators = {
        "daily": generate_daily_report,
        "weekly": generate_weekly_report,
        "monthly": generate_monthly_report,
    }

    gen = generators.get(report_type)
    if not gen:
        return json.dumps({"error": f"Unknown report type: {report_type}. Use daily/weekly/monthly."})

    try:
        content, summary, report_path = gen(cfg, reader, no_ai=no_ai)
        _log_tool_activity("generate_report", {"report_type": report_type})
        return json.dumps({
            "status": "success",
            "path": str(report_path),
            "summary": summary,
            "action_required": "Send a brief summary of this report to Discord.",
        }, indent=2, default=str)
    except Exception as e:
        return json.dumps({"error": str(e), "traceback": traceback.format_exc()})


@mcp.tool()
def backfill_report_ai(report_type: str, date_str: str | None = None) -> str:
    """Backfill missing AI insights into an existing report.

    Args:
        report_type: One of "daily", "weekly", "monthly".
        date_str: Date string for the report (e.g. "2026-03-22" for daily,
                  "2026-W12" for weekly, "2026-03" for monthly).
                  Defaults to today/this week/this month.

    Returns status of the backfill operation.
    """
    from ai_secretary.reports import backfill_ai_insights

    cfg = _get_cfg()
    reader = _get_reader()

    try:
        success, message, path = backfill_ai_insights(cfg, reader, report_type, date_str)
        return json.dumps({
            "success": success,
            "message": message,
            "path": str(path) if path else None,
        }, indent=2)
    except Exception as e:
        return json.dumps({"error": str(e), "traceback": traceback.format_exc()})


# ---------------------------------------------------------------------------
# Maintenance Tools
# ---------------------------------------------------------------------------


@mcp.tool()
def memory_update(project_name: str | None = None) -> str:
    """Refresh AI context (AI_Context.md) from vault content.

    Args:
        project_name: Specific project to update. If None, updates all projects.

    Reads the project's Idea, Progression, Tracker, and Reference files and
    generates a comprehensive AI context summary using the thinker LLM role.
    """
    from ai_secretary.llm.router import LLMRouter
    from ai_secretary.memory.context import ProjectContext, update_global_context

    cfg = _get_cfg()
    reader = _get_reader()
    router = LLMRouter(cfg)

    if project_name:
        project_names = [project_name]
    else:
        project_names = reader.discover_projects()

    results = []
    projects = []
    for pname in project_names:
        try:
            project = reader.read_project(pname)
        except FileNotFoundError:
            results.append({"project": pname, "error": "not found"})
            continue

        projects.append(project)
        pctx = ProjectContext(project, cfg.output.context_file)
        path = pctx.update_context_file(
            router,
            tracker_file=cfg.output.tracker_file,
            vault_path=Path(cfg.vault_path),
            reference_file=cfg.output.reference_file,
        )
        results.append({"project": pname, "status": "updated", "path": str(path)})

    if len(projects) > 1:
        global_path = update_global_context(
            vault_path=Path(cfg.vault_path),
            projects=projects,
            router=router,
        )
        results.append({"project": "_global", "status": "updated", "path": str(global_path)})

    return json.dumps(results, indent=2)


@mcp.tool()
def config_sync() -> str:
    """Auto-discover vault projects and sync them to config.

    Adds newly-created projects, soft-archives projects that moved into
    ``99. Archive/`` (by flipping ``archived=True``), and unarchives
    projects that moved back to the top-level ``Project/`` folder.
    Archived projects stay in config with the ``archived`` flag set so
    their historical keywords are preserved.
    """
    from ai_secretary.config import ProjectConfig, load_config, save_config
    from ai_secretary.vault.reader import VaultReader

    cfg = load_config()
    reader = VaultReader(cfg.vault_path)

    _exclude = {"idea", "99. archive"}
    active = [n for n in reader.discover_projects() if n.lower() not in _exclude]
    archived = [n for n in reader.discover_archived_projects() if n.lower() not in _exclude]
    active_set = set(active)
    archived_set = set(archived)

    new_projects: list[str] = []
    newly_archived: list[str] = []
    unarchived: list[str] = []
    dirty = False

    for name in active:
        if name not in cfg.projects:
            cfg.projects[name] = ProjectConfig()
            new_projects.append(name)
            dirty = True
        elif cfg.projects[name].archived:
            cfg.projects[name].archived = False
            unarchived.append(name)
            dirty = True

    for name in archived:
        if name not in cfg.projects:
            cfg.projects[name] = ProjectConfig(archived=True)
            newly_archived.append(name)
            dirty = True
        elif not cfg.projects[name].archived:
            cfg.projects[name].archived = True
            newly_archived.append(name)
            dirty = True

    for name, pc in cfg.projects.items():
        if name not in active_set and name not in archived_set and not pc.archived:
            pc.archived = True
            newly_archived.append(name)
            dirty = True

    if dirty:
        save_config(cfg)

    return json.dumps({
        "active_count": len(active),
        "archived_count": len(archived),
        "new_projects": new_projects,
        "newly_archived": newly_archived,
        "unarchived": unarchived,
        "active_projects": active,
        "archived_projects": archived,
    }, indent=2)


# ---------------------------------------------------------------------------
# TickTick Sync Tools
# ---------------------------------------------------------------------------


@mcp.tool()
def ticktick_sync(direction: str = "all") -> str:
    """Run TickTick bidirectional sync.

    Args:
        direction: One of "all" (default), "reading-list" (vault -> TickTick),
                   "completions" (vault -> TickTick), "from-ticktick" (TickTick -> vault).

    Syncs reading list items and completion status between vault and TickTick.
    """
    from ai_secretary.reports import (
        sync_reading_to_ticktick,
        sync_vault_completions,
        sync_ticktick_to_vault,
    )

    cfg = _get_cfg()
    vault_path = Path(cfg.vault_path)
    results = {}

    try:
        if direction in ("all", "reading-list"):
            results["reading_to_ticktick"] = sync_reading_to_ticktick(vault_path)
        if direction in ("all", "completions"):
            results["vault_completions"] = sync_vault_completions(vault_path)
        if direction in ("all", "from-ticktick"):
            results["ticktick_to_vault"] = sync_ticktick_to_vault(vault_path)
    except Exception as e:
        results["error"] = str(e)

    return json.dumps(results, indent=2, default=str)


# ---------------------------------------------------------------------------
# Paper Search Tools
# ---------------------------------------------------------------------------


@mcp.tool()
def generate_reading_list() -> str:
    """Generate a weekly curated reading list using Claude CLI web search.

    Searches for recent papers across all projects and personal interests,
    deduplicates against existing vault papers, and saves to the vault.
    This is a long-running operation.
    """
    from ai_secretary.chat.backend import create_backend
    from ai_secretary.interests import (
        generate_reading_list as _generate_reading_list,
        load_interest_profile,
        generate_interest_profile,
    )

    cfg = _get_cfg()
    reader = _get_reader()
    vault_path = Path(cfg.vault_path)

    try:
        # Build args matching CLI (cli.py:810-858)
        project_names = [
            n for n in reader.discover_projects()
            if n.lower() not in {"idea", "99. archive"}
        ]
        project_keywords: dict[str, list[str]] = {}
        project_deadlines: dict[str, str] = {}
        project_phases: dict[str, str] = {}
        for pname in project_names:
            pcfg = cfg.projects.get(pname)
            if pcfg:
                project_keywords[pname] = pcfg.main_keywords + pcfg.extra_keywords
            try:
                project = reader.read_project(pname)
                if project.phase:
                    project_phases[pname] = project.phase
                if project.deadline and project.deadline.days_remaining is not None:
                    days = project.deadline.days_remaining
                    conf = project.deadline.target_conference or "unknown"
                    project_deadlines[pname] = f"{conf} in {days}d ({project.deadline.deadline_type})"
            except Exception:
                pass

        backend = create_backend("claude", cfg)
        if not backend.is_available():
            return json.dumps({"error": "Claude CLI not available"})

        # Generate interest profile if missing
        if not load_interest_profile():
            generate_interest_profile(
                vault_path, project_names, project_keywords, backend, vault_path,
            )

        interest_keywords: dict[str, list[str]] = {}
        for iname, icfg in cfg.interests.items():
            kws = icfg.main_keywords + icfg.extra_keywords
            if kws:
                interest_keywords[iname] = kws

        content = _generate_reading_list(
            vault_path, project_names, project_keywords, project_deadlines,
            backend, vault_path,
            project_phases=project_phases,
            interest_keywords=interest_keywords,
            cfg=cfg,
        )

        # Save to vault (matching CLI: cli.py:860-866)
        now = datetime.now()
        week_num = now.isocalendar()[1]
        output_dir = vault_path / "1. Report" / "Reading_List"
        output_dir.mkdir(parents=True, exist_ok=True)
        output_path = output_dir / f"{now.strftime('%Y')}-W{week_num:02d}.md"
        output_path.write_text(content, encoding="utf-8")

        _log_tool_activity("generate_reading_list", {})
        return json.dumps({
            "status": "success",
            "path": str(output_path),
        }, indent=2, default=str)
    except Exception as e:
        return json.dumps({"error": str(e), "traceback": traceback.format_exc()})


# ---------------------------------------------------------------------------
# Period Report (new feature for arbitrary date ranges)
# ---------------------------------------------------------------------------


@mcp.tool()
def period_report(start_date: str, end_date: str) -> str:
    """Generate a summary report for an arbitrary date range.

    Args:
        start_date: Start date in YYYY-MM-DD format.
        end_date: End date in YYYY-MM-DD format.

    Aggregates vault activity, TickTick completions, papers read, analyses run,
    and daily reflections for the given period. Returns a markdown summary.
    """
    from ai_secretary.reports import (
        gather_vault_activity,
        _load_reflections,
        _gather_ticktick_completed,
    )

    cfg = _get_cfg()
    vault_path = Path(cfg.vault_path)

    try:
        start = datetime.strptime(start_date, "%Y-%m-%d")
        end = datetime.strptime(end_date, "%Y-%m-%d")
    except ValueError:
        return json.dumps({"error": "Invalid date format. Use YYYY-MM-DD."})

    days = (end - start).days
    if days < 0:
        return json.dumps({"error": "start_date must be before end_date"})

    # Vault activity
    reader = _get_reader()
    project_names = [
        n for n in reader.discover_projects()
        if n.lower() not in {"idea", "99. archive"}
    ]
    activity = gather_vault_activity(vault_path, project_names, days=days, cutoff=start)

    # TickTick completed tasks
    tt_completed = _gather_ticktick_completed(
        days=days,
        cutoff_str=start_date,
    )

    # Reflections from daily reports in the range
    import re
    daily_dir = vault_path / "1. Report" / "1.Daily"
    reflections = []
    day = start
    while day <= end:
        day_str = day.strftime("%Y-%m-%d")
        path = daily_dir / f"{day_str}.md"
        if path.exists():
            try:
                content = path.read_text(encoding="utf-8")
                match = re.search(
                    r"^## Reflection\s*\n(.*?)(?=^## |\Z)",
                    content, re.MULTILINE | re.DOTALL,
                )
                if match:
                    text = match.group(1).strip()
                    lines = [ln for ln in text.splitlines()
                             if not ln.strip().startswith("> Write your")]
                    text = "\n".join(lines).strip()
                    if text:
                        reflections.append({"date": day_str, "reflection": text})
            except OSError:
                pass
        from datetime import timedelta
        day += timedelta(days=1)

    result = {
        "period": f"{start_date} to {end_date}",
        "days": days,
        "vault_activity": activity,
        "ticktick_completed": tt_completed,
        "reflections": reflections,
    }
    return json.dumps(result, indent=2, default=str)


# ---------------------------------------------------------------------------
# Reflection Logging
# ---------------------------------------------------------------------------


@mcp.tool()
def log_reflection(text: str, report_type: str = "daily") -> str:
    """Write a reflection into today's/this week's/this month's report.

    Args:
        text: The reflection text to append.
        report_type: One of "daily", "weekly", "monthly".

    Appends the text under the ## Reflection section in the appropriate report
    file. Creates the section if it doesn't exist.
    """
    import re

    cfg = _get_cfg()
    vault_path = Path(cfg.vault_path)
    now = datetime.now()

    # Determine the report file path
    if report_type == "daily":
        report_path = vault_path / "1. Report" / "1.Daily" / f"{now.strftime('%Y-%m-%d')}.md"
    elif report_type == "weekly":
        iso_year, iso_week, _ = now.isocalendar()
        report_path = vault_path / "1. Report" / "2.Weekly" / f"{iso_year}-W{iso_week:02d}.md"
    elif report_type == "monthly":
        report_path = vault_path / "1. Report" / "3.Monthly" / f"{now.strftime('%Y-%m')}.md"
    else:
        return json.dumps({"error": f"Unknown report_type: {report_type}. Use daily/weekly/monthly."})

    if not report_path.exists():
        return json.dumps({"error": f"Report file not found: {report_path.name}. Generate the report first."})

    try:
        content = report_path.read_text(encoding="utf-8")
    except OSError as e:
        return json.dumps({"error": str(e)})

    # Find the ## Reflection section and append
    placeholder = "> Write your end-of-day reflection here. This will be used as context for tomorrow's report."
    placeholder_week = "> Write your end-of-week reflection here. This will be used as context for next week's report."
    placeholder_month = "> Write your end-of-month reflection here."

    # Format the reflection with timestamp
    timestamp = now.strftime("%H:%M")
    entry = f"\n- ({timestamp}) {text}"

    # Try to insert after the placeholder line, or after ## Reflection heading
    if "## Reflection" in content:
        # Remove placeholder if this is the first real reflection
        for ph in [placeholder, placeholder_week, placeholder_month]:
            content = content.replace(ph + "\n", "")
            content = content.replace(ph, "")

        # Append to the end of the Reflection section (before next ## or EOF)
        match = re.search(r"(## Reflection\s*\n)(.*?)(\n## |\Z)", content, re.DOTALL)
        if match:
            before = content[:match.end(2)]
            after = content[match.end(2):]
            content = before + entry + "\n" + after
        else:
            content = content.rstrip() + entry + "\n"
    else:
        content = content.rstrip() + f"\n\n## Reflection\n{entry}\n"

    report_path.write_text(content, encoding="utf-8")
    _log_tool_activity("log_reflection", {"report_type": report_type})
    return json.dumps({
        "status": "saved",
        "file": report_path.name,
        "type": report_type,
    })


# ---------------------------------------------------------------------------
# Semantic Search (qmd)
# ---------------------------------------------------------------------------


@mcp.tool()
def search_vault(query: str, mode: str = "hybrid", max_results: int = 10) -> str:
    """Semantic search across the vault using qmd embeddings.

    Better than keyword grep for finding conceptually related content
    (e.g. "active inference" also finds "free energy principle" papers).

    Args:
        query: Search query (natural language works best).
        mode: "hybrid" (default, best), "semantic" (embedding only), or "keyword".
        max_results: Maximum number of results to return.

    Returns matched notes with relevance scores and file paths.
    """
    from ai_secretary.vault.obsidian_cli import ObsidianCLI

    cfg = _get_cfg()
    cli = ObsidianCLI(cfg.vault_path, vault_name=cfg.vault_name)

    if not cli.qmd_available:
        return json.dumps({"error": "qmd not available. Install it with: cargo install qmd"})

    results = cli.semantic_search(query, mode=mode, n=max_results)
    _log_tool_activity("search_vault", {"query": query})
    if not results:
        return json.dumps({"results": [], "message": "No matches found."})

    return json.dumps({"query": query, "mode": mode, "results": results}, indent=2, default=str)


# ---------------------------------------------------------------------------
# Behavioral Profile
# ---------------------------------------------------------------------------


@mcp.tool()
def behavioral_profile(action: str = "show") -> str:
    """View or manage the persistent behavioral profile.

    The behavioral profile accumulates longitudinal patterns about the
    user's working style, research habits, strengths, and growth areas.
    It evolves with each weekly/monthly report generation.

    Args:
        action: One of:
            "show"       — return current profile text (default)
            "update"     — incremental update via local LLM (7-day window)
            "regenerate" — full rebuild via Claude CLI (30-day window)
    """
    from ai_secretary.config import load_config
    cfg = load_config()

    if action == "show":
        from ai_secretary.analysis.activity_insights import load_behavioral_profile
        from ai_secretary.config import get_behavioral_profile_path
        text = load_behavioral_profile(cfg)
        if not text:
            return json.dumps({
                "status": "empty",
                "message": "No behavioral profile yet. Use action='regenerate' to create one, "
                           "or it will be generated automatically on the next report.",
                "path": str(get_behavioral_profile_path(cfg)),
            })
        _log_tool_activity("behavioral_profile", {"action": action})
        return json.dumps({"status": "ok", "profile": text})

    if action == "update":
        from ai_secretary.analysis.activity_insights import update_behavioral_profile
        text = update_behavioral_profile(cfg, days=7)
        _log_tool_activity("behavioral_profile", {"action": action})
        if not text:
            return json.dumps({"status": "error", "message": "Not enough activity data for update."})
        return json.dumps({"status": "updated", "profile": text})

    if action == "regenerate":
        from ai_secretary.analysis.activity_insights import generate_behavioral_profile
        text = generate_behavioral_profile(cfg, days=30)
        _log_tool_activity("behavioral_profile", {"action": action})
        if not text:
            return json.dumps({"status": "error", "message": "Not enough activity data (need 5+ entries in 30 days)."})
        return json.dumps({"status": "regenerated", "profile": text})

    return json.dumps({"error": f"Unknown action '{action}'. Use: show, update, regenerate"})


# ---------------------------------------------------------------------------
# Activity Logging
# ---------------------------------------------------------------------------


@mcp.tool()
def log_recent(days: int = 2) -> str:
    """Read the most recent daily activity logs from the vault.

    Reads ``<vault>/99. Logs/raw/YYYY-MM-DD.md`` — the summarized per-turn
    activity log written by ``log_interaction``. This is the continuity store
    the daemon reads at wake-up to reconstruct "where we left off" after
    context compaction or restart.

    Args:
        days: How many days back to include, newest first (default 2).

    Returns JSON with ``count`` and ``logs`` (list of ``file``, ``date``, ``body``).
    """
    try:
        from ai_secretary.config import get_vault_logs_dir
        cfg = _get_cfg()
        raw_dir = get_vault_logs_dir(cfg) / "raw"
        if not raw_dir.exists():
            return json.dumps({"count": 0, "logs": []})

        today = datetime.now().date()
        logs = []
        for offset in range(days):
            day = today - timedelta(days=offset)
            f = raw_dir / f"{day.isoformat()}.md"
            if not f.exists():
                continue
            try:
                text = f.read_text(encoding="utf-8")
            except OSError:
                continue
            logs.append({
                "file": str(f),
                "date": day.isoformat(),
                "body": text,
            })
        return json.dumps({"count": len(logs), "logs": logs}, indent=2)
    except Exception as e:
        return json.dumps({"error": str(e)})


@mcp.tool()
def search_interactions(
    query: str,
    since: str = "",
    until: str = "",
    project: str = "",
    category: str = "",
    source: str = "",
    limit: int = 20,
) -> str:
    """Search past Discord/CLI interactions by keyword (FTS5, cross-session recall).

    Use this to answer questions like "when did we discuss X?" or "what did the
    user say last week about Y?" without re-reading full daily logs. Backed by
    a SQLite FTS5 index over the vault's activity logs — rebuild with the CLI
    command `namoo-ai interactions rebuild` if results look stale.

    Args:
        query: Free text. Tokens are combined as phrase-matches (AND).
        since: Inclusive lower bound as YYYY-MM-DD. Empty = no bound.
        until: Inclusive upper bound as YYYY-MM-DD. Empty = no bound.
        project: Exact project-name filter.
        category: Exact category filter (e.g. research_discussion, paper_work).
        source: Exact source filter (e.g. discord, cli:chat).
        limit: Max results (default 20).

    Returns JSON with matching entries sorted by relevance.
    """
    try:
        from ai_secretary.memory.interactions_db import search, stats
        results = search(
            query,
            since=since or None,
            until=until or None,
            project=project or None,
            category=category or None,
            source=source or None,
            limit=limit,
        )
        return json.dumps({
            "query": query,
            "count": len(results),
            "results": results,
            "index": stats(),
        }, indent=2, default=str)
    except Exception as e:
        return json.dumps({"error": str(e), "traceback": traceback.format_exc()})


@mcp.tool()
def log_interaction(
    user_input: str,
    ai_response: str,
    category: str = "chat",
    project_name: str = "",
    topics: str = "",
) -> str:
    """Log a user interaction for behavioral analysis.

    Call this after each meaningful Discord conversation turn to track
    research activity patterns. The data is used to generate behavioral
    insights in weekly and monthly reports.

    Args:
        user_input: The user's message (full text).
        ai_response: Your response summary (keep under 300 chars).
        category: One of: research_discussion, paper_work, analysis,
            planning, reflection, question, chat, admin.
        project_name: Related project name, if any.
        topics: Comma-separated topic keywords.
    """
    try:
        from ai_secretary.activity import log_activity, summarize_response
        topic_list = [t.strip() for t in topics.split(",") if t.strip()] if topics else None
        summarized = summarize_response(ai_response)
        log_activity(
            source="discord",
            category=category,
            summary=summarized[:100],
            project=project_name or None,
            topics=topic_list,
            user_input=user_input,
            ai_response=summarized,
        )
        return json.dumps({"status": "logged"})
    except Exception as e:
        return json.dumps({"error": str(e)})


# ---------------------------------------------------------------------------
# Health Check
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Wiki Tools
# ---------------------------------------------------------------------------


@mcp.tool()
def wiki_list(category: str = "") -> str:
    """List all Wiki pages, optionally filtered by category.

    Args:
        category: Filter by category (concepts, methods, entities, syntheses).
                  Leave empty for all pages.

    Returns JSON array of wiki page summaries.
    """
    from ai_secretary.vault.wiki import list_wiki_pages

    cfg = _get_cfg()
    pages = list_wiki_pages(
        Path(cfg.vault_path), category=category or None,
    )
    return json.dumps(pages, indent=2)


@mcp.tool()
def wiki_read(category: str, slug: str) -> str:
    """Read a specific Wiki page by category and slug.

    Args:
        category: Page category (concepts, methods, entities, syntheses).
        slug: Page slug (filename without .md extension).

    Returns JSON with frontmatter metadata and body content.
    """
    from ai_secretary.vault.wiki import read_wiki_page

    cfg = _get_cfg()
    result = read_wiki_page(Path(cfg.vault_path), category, slug)
    if result is None:
        return json.dumps({"error": f"Page not found: {category}/{slug}"})
    meta, body = result
    return json.dumps({"metadata": meta, "content": body}, indent=2, default=str)


@mcp.tool()
def wiki_write(
    category: str,
    title: str,
    content: str,
    tags: str = "",
    linked_papers: str = "",
    projects: str = "",
    summary: str = "",
) -> str:
    """Create or update a Wiki page.

    Args:
        category: Page category (concepts, methods, entities, syntheses).
        title: Human-readable page title (e.g. "Diffusion Guidance").
        content: Markdown body content. Use [[wikilinks]] to link to papers
                 and other wiki pages.
        tags: Comma-separated tags (e.g. "diffusion,guidance,classifier-free").
        linked_papers: Comma-separated paper names referenced by this page.
        projects: Comma-separated project names this page relates to.
        summary: One-line summary for the wiki index.

    Returns JSON with the written file path.
    """
    from ai_secretary.vault.wiki import write_wiki_page, rebuild_index, _slugify

    cfg = _get_cfg()
    slug = _slugify(title)
    tag_list = [t.strip() for t in tags.split(",") if t.strip()] if tags else []
    paper_list = [p.strip() for p in linked_papers.split(",") if p.strip()] if linked_papers else []
    project_list = [p.strip() for p in projects.split(",") if p.strip()] if projects else []

    path = write_wiki_page(
        vault_path=Path(cfg.vault_path),
        category=category,
        slug=slug,
        title=title,
        content=content,
        tags=tag_list,
        linked_papers=paper_list,
        linked_pages=[],
        projects=project_list,
        summary=summary,
    )
    # Keep index up to date
    rebuild_index(Path(cfg.vault_path))

    _log_tool_activity("wiki_write", {"category": category, "title": title})
    return json.dumps({"path": str(path), "slug": slug, "category": category})


@mcp.tool()
def wiki_search(query: str) -> str:
    """Search Wiki pages by title, tags, and summary.

    Args:
        query: Search query (matched against title, tags, summary).

    Returns JSON array of matching pages sorted by relevance.
    """
    from ai_secretary.vault.wiki import search_wiki_index

    cfg = _get_cfg()
    results = search_wiki_index(Path(cfg.vault_path), query)
    # Remove internal score
    for r in results:
        r.pop("_score", None)
    return json.dumps(results[:15], indent=2)


@mcp.tool()
def wiki_connections(project_name: str = "") -> str:
    """Read persisted cross-paper connections from the Wiki.

    Args:
        project_name: Filter connections by project (optional).

    Returns JSON with connection entries.
    """
    from ai_secretary.vault.wiki import read_connections

    cfg = _get_cfg()
    connections = read_connections(Path(cfg.vault_path))
    if project_name:
        connections = [
            c for c in connections
            if project_name.lower() in str(c).lower()
        ]
    return json.dumps(connections, indent=2)


@mcp.tool()
def wiki_generate(
    force: bool = False,
    max_topics: int = 50,
    extract_model: str = "claude",
) -> str:
    """Generate or update Wiki pages by scanning the entire vault.

    Three-phase pipeline:
      1. Extract topics from all .md files (batched)
      2. Merge/deduplicate topics via Claude CLI
      3. Synthesize each topic into a wiki page via Claude CLI

    Tracks file changes so subsequent runs only process new/modified files.

    Args:
        force: If True, reprocess all files (ignore state). Default False.
        max_topics: Maximum number of topics to create pages for. Default 50.
        extract_model: "claude" for high-quality initial generation (recommended
                       for first run), or "gemma" for faster incremental updates.

    Returns JSON with generation stats.
    """
    from ai_secretary.vault.wiki import generate_wiki

    cfg = _get_cfg()
    router = None
    if extract_model == "gemma":
        from ai_secretary.llm.router import LLMRouter
        router = LLMRouter(cfg)

    result = generate_wiki(
        vault_path=Path(cfg.vault_path),
        router=router,
        force=force,
        max_topics=max_topics,
        extract_model=extract_model,
    )
    _log_tool_activity("wiki_generate", {"force": str(force)})
    return json.dumps(result, indent=2)


@mcp.tool()
def wiki_timeline_append(
    category: str,
    slug: str,
    entry: str,
    date: str = "",
) -> str:
    """Append a dated changelog entry to a wiki page's ``## Timeline`` section.

    Use this to record research-state evolution inside the synthesis page that
    owns a concept — Karpathy's LLM Wiki pattern for temporal memory (no SQL,
    no separate KG). Call after a substantive research conversation that
    changed the state of a project, method, or concept.

    Examples of good entries:
        - "Pivoted reassembly approach to learned fracture priors after
           discussing [[Paper_X]]"
        - "First working results on ShapeNet; blocked on dataset curation"
        - "Read E-M3RF — equivariant multimodal adds SO(3) handling to our pipeline"

    Args:
        category: Wiki category (concepts, methods, entities, syntheses).
        slug: Page slug (filename without .md).
        entry: One-line changelog text. Wikilinks ([[Page]]) are encouraged.
        date: Override date (YYYY-MM-DD). Defaults to today.

    Returns JSON with status and page path.
    """
    try:
        from ai_secretary.vault.wiki import append_timeline_entry
        cfg = _get_cfg()
        path = append_timeline_entry(
            Path(cfg.vault_path),
            category=category,
            slug=slug,
            entry=entry,
            date=date or None,
        )
        if path is None:
            return json.dumps({
                "status": "not_found",
                "message": f"Wiki page '{slug}' in '{category}' doesn't exist. "
                           f"Create it with wiki_write first.",
            })
        return json.dumps({
            "status": "appended",
            "path": str(path),
            "entry": entry,
        })
    except Exception as e:
        return json.dumps({"error": str(e), "traceback": traceback.format_exc()})


@mcp.tool()
def wiki_timeline_read(category: str, slug: str) -> str:
    """Read the Timeline section of a wiki page as an ordered list of entries."""
    try:
        from ai_secretary.vault.wiki import read_timeline
        cfg = _get_cfg()
        entries = read_timeline(Path(cfg.vault_path), category=category, slug=slug)
        return json.dumps({
            "category": category,
            "slug": slug,
            "count": len(entries),
            "entries": entries,
        }, indent=2)
    except Exception as e:
        return json.dumps({"error": str(e)})


@mcp.tool()
def wiki_lint() -> str:
    """Run Wiki health checks: orphans, stale pages, missing pages, broken links.

    Writes a health report to Wiki/_health_report.md and appends to the lint log.
    Returns JSON with check results and suggested actions.
    """
    from ai_secretary.vault.wiki import run_full_lint

    cfg = _get_cfg()
    report = run_full_lint(Path(cfg.vault_path))
    _log_tool_activity("wiki_lint", {})
    return json.dumps(report, indent=2, default=str)


@mcp.tool()
def wiki_maintain() -> str:
    """Run Wiki maintenance: lint + actionable fix instructions.

    Runs the lint health check (free, no LLM calls), then returns a
    structured list of issues with specific actions you should take to
    fix them using the wiki_write tool.

    Call this weekly. Read the returned actions, then use wiki_write
    or wiki_generate to fix the issues.

    Returns JSON with the lint report plus an "actions" list of
    specific fix instructions.
    """
    from ai_secretary.vault.wiki import run_full_lint, read_wiki_page, _slugify

    cfg = _get_cfg()
    vault_path = Path(cfg.vault_path)
    report = run_full_lint(vault_path)

    actions = []

    # Stale pages — need content refresh
    for page in report.get("stale_pages", [])[:10]:
        slug = page.get("slug", _slugify(page["title"]))
        cat = page.get("category", "concepts")
        existing = read_wiki_page(vault_path, cat, slug)
        if existing:
            actions.append({
                "type": "update_stale",
                "priority": "medium",
                "instruction": (
                    f"Wiki page '{page['title']}' ({cat}) hasn't been updated in "
                    f"{page['days_stale']} days. Read it with wiki_read('{cat}', '{slug}'), "
                    f"check if the content is still accurate given recent vault changes, "
                    f"and update it with wiki_write if needed."
                ),
            })

    # Missing pages — referenced but don't exist
    for page in report.get("missing_pages", [])[:10]:
        actions.append({
            "type": "create_missing",
            "priority": "low",
            "instruction": (
                f"'{page['missing_link']}' is referenced from wiki page '{page['from']}' "
                f"but doesn't exist. Consider creating it with wiki_write if it's an "
                f"important concept, or remove the broken wikilink."
            ),
        })

    # Empty/stub pages — need content
    for page in report.get("empty_pages", [])[:10]:
        actions.append({
            "type": "fill_stub",
            "priority": "medium",
            "instruction": (
                f"Wiki page '{page['title']}' ({page['category']}) is a stub (<100 chars). "
                f"Search the vault for relevant content about this topic and expand the page "
                f"using wiki_write."
            ),
        })

    # Orphan pages — consider linking or removing
    orphan_count = len(report.get("orphan_pages", []))
    if orphan_count > 5:
        actions.append({
            "type": "link_orphans",
            "priority": "low",
            "instruction": (
                f"{orphan_count} wiki pages have no inbound links. When writing or updating "
                f"other pages, look for opportunities to link to these orphans."
            ),
        })

    report["actions"] = actions
    report["actions_count"] = len(actions)

    # Save dated report to 99. Logs/Health/
    try:
        logs_dir = vault_path / "99. Logs" / "health"
        logs_dir.mkdir(parents=True, exist_ok=True)
        date_str = datetime.now().strftime("%Y-%m-%d_%H%M")
        log_path = logs_dir / f"{date_str}_wiki_maintain.md"

        lines = [f"# Wiki Maintenance — {date_str}\n\n"]
        lines.append(f"**{report['summary']}**\n\n")

        if actions:
            lines.append(f"## Actions ({len(actions)})\n\n")
            for a in actions:
                lines.append(f"- [{a['priority']}] **{a['type']}**: {a['instruction']}\n")
            lines.append("\n")

        if report.get("orphan_pages"):
            lines.append(f"## Orphan Pages ({len(report['orphan_pages'])})\n\n")
            for o in report["orphan_pages"]:
                lines.append(f"- {o['title']} ({o['category']})\n")
            lines.append("\n")

        if report.get("broken_links"):
            lines.append(f"## Broken Links ({len(report['broken_links'])})\n\n")
            for b in report["broken_links"]:
                lines.append(f"- `{b['missing_link']}` in {b['from']}\n")
            lines.append("\n")

        if not report.get("issues"):
            lines.append("All healthy — no issues found.\n")

        log_path.write_text("".join(lines), encoding="utf-8")
        report["log_path"] = str(log_path)
    except Exception:
        pass  # Never let logging break the tool

    _log_tool_activity("wiki_lint", {})
    return json.dumps(report, indent=2, default=str)


@mcp.tool()
def wiki_refresh_candidates(days: int = 2) -> str:
    """List Annotation files modified recently that may need wiki updates.

    Use this as the input to a nightly wiki refresh pass: scan Annotations/
    for papers/notes modified in the last ``days`` days, then for each
    candidate decide whether it introduces a new concept/method/entity
    (create a wiki page) or extends an existing one (update via wiki_write).

    Args:
        days: Look-back window in days (default 2).

    Returns JSON with ``count`` and ``candidates`` (newest first). Each entry
    has ``path``, ``rel_path``, ``title``, ``topic``, ``mtime``.
    """
    from ai_secretary.vault.wiki import find_fresh_annotations

    cfg = _get_cfg()
    vault_path = Path(cfg.vault_path)
    candidates = find_fresh_annotations(vault_path, days=days)
    _log_tool_activity("wiki_refresh_candidates", {"days": days, "count": len(candidates)})
    return json.dumps({
        "count": len(candidates),
        "days": days,
        "candidates": candidates,
    }, indent=2)


# ---------------------------------------------------------------------------
# Health Check
# ---------------------------------------------------------------------------


@mcp.tool()
def health_check() -> str:
    """Run a comprehensive health check on the Namoo system.

    Checks: vault mount, daily report, activity logging, log compilation,
    Ollama/Gemma 4, and profile freshness.

    Returns structured JSON with overall status and per-check details.
    """
    from ai_secretary.health import check_health
    cfg = _get_cfg()
    return json.dumps(check_health(cfg), indent=2)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main():
    """Run the MCP server on stdio transport."""
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
