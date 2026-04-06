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
from datetime import datetime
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
    data = gather_project_data(reader, cfg)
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

    Scans the vault for project folders and updates the config file
    with any new projects found.
    """
    from ai_secretary.config import load_config, save_config
    from ai_secretary.vault.reader import VaultReader

    cfg = load_config()
    reader = VaultReader(cfg.vault_path)
    discovered = reader.discover_projects()
    _exclude = {"idea", "99. archive"}
    discovered = [n for n in discovered if n.lower() not in _exclude]

    new_projects = [p for p in discovered if p not in cfg.projects]
    if new_projects:
        from ai_secretary.config import ProjectConfig

        for p in new_projects:
            cfg.projects[p] = ProjectConfig()
        save_config(cfg)

    return json.dumps({
        "total_projects": len(discovered),
        "new_projects": new_projects,
        "all_projects": discovered,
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
