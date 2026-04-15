"""Report generation for daily, weekly, and monthly research reports.

Generates Obsidian-compatible markdown reports with:
- Project status, deadlines, paper counts
- TickTick task integration (overdue, due today, completed)
- Google Calendar events
- Claude CLI-powered AI insights and prioritization
"""
from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import yaml

from ai_secretary.config import get_user_description


# Phase priority order for sorting (lower = higher priority in display)
_PHASE_ORDER: dict[str, int] = {
    "Writing": 0,
    "Under Review": 1,
    "Revising": 2,
    "Experimenting": 3,
    "Implementing": 4,
    "Formulating": 5,
    "Exploring": 6,
    "Paused": 7,
    "Done": 8,
}


# ---------------------------------------------------------------------------
# Helper: paper status counting
# ---------------------------------------------------------------------------


def _count_paper_statuses(ref_dir: Path) -> dict[str, int]:
    """Count papers by status in a Reference/ folder.

    Scans ``*.md`` files for YAML frontmatter ``status:`` field.
    Papers in the ``Reference/Complete/`` subfolder are counted
    as ``Complete`` regardless of frontmatter.

    Returns:
        Dict with keys: ``AI-Summarized``, ``to read``, ``Reading``,
        ``Complete``, ``Skipped``.
    """
    counts: dict[str, int] = {
        "AI-Summarized": 0,
        "to read": 0,
        "Reading": 0,
        "Complete": 0,
        "Skipped": 0,
        "Referenced": 0,
    }
    # Count wikilink references from Reference.md files at parent level
    # (e.g., "3. Reference.md" with [[paper]] links)
    parent = ref_dir.parent
    if parent.exists():
        import re
        wikilink_re = re.compile(r"\[\[([^\]|]+)")
        for f in parent.glob("*Reference*.md"):
            if f.is_file():
                try:
                    text = f.read_text(encoding="utf-8")
                    # Skip frontmatter
                    body = text
                    if text.startswith("---"):
                        end = text.find("---", 3)
                        if end != -1:
                            body = text[end + 3:]
                    counts["Referenced"] += len(wikilink_re.findall(body))
                except OSError:
                    continue

    if not ref_dir.exists():
        return counts

    for f in ref_dir.glob("*.md"):
        try:
            content = f.read_text(encoding="utf-8")
            if content.startswith("---"):
                end = content.find("---", 3)
                if end != -1:
                    meta = yaml.safe_load(content[3:end]) or {}
                    status = meta.get("status", "AI-Summarized")
                    if status in counts:
                        counts[status] += 1
                    else:
                        counts["AI-Summarized"] += 1
        except (OSError, yaml.YAMLError):
            continue

    # Also check Complete/ subfolder
    complete_dir = ref_dir / "Complete"
    if complete_dir.exists():
        for f in complete_dir.glob("*.md"):
            counts["Complete"] += 1

    return counts


# ---------------------------------------------------------------------------
# Helper: project data gathering
# ---------------------------------------------------------------------------


def gather_project_data(reader, cfg, include_archived: bool = False) -> list[dict]:
    """Gather status data for all active projects.

    Iterates over discovered projects (excluding ``idea`` and
    ``99. archive``), reads each one via *reader*, and collects
    phase, deadline, paper counts, activity recency, context
    staleness, and open question counts.

    When ``include_archived`` is True, also walks ``99. Archive/`` and
    emits entries with ``archived=True``. Archived entries are read
    from their archive path so their tracker/context is still accessible.

    Returns:
        Sorted list of project data dicts, ordered by deadline
        urgency then phase priority.
    """
    project_names = reader.discover_projects()
    _exclude = {"idea", "99. archive"}
    project_names = [n for n in project_names if n.lower() not in _exclude]
    archived_names: list[str] = []
    if include_archived:
        archived_names = [
            n for n in reader.discover_archived_projects()
            if n.lower() not in _exclude
        ]

    if not project_names:
        return []

    now = datetime.now()
    projects_data: list[dict] = []

    # Reading list recency (global — shared across all projects)
    last_reading_list_days: int | None = None
    reading_list_dir = Path(cfg.vault_path) / "1. Report" / "Reading_List"
    if reading_list_dir.exists():
        rl_files = sorted(reading_list_dir.glob("*.md"), reverse=True)
        if rl_files:
            try:
                rl_mtime = datetime.fromtimestamp(os.path.getmtime(rl_files[0]))
                last_reading_list_days = (now.date() - rl_mtime.date()).days
            except OSError:
                pass

    for pname in project_names:
        try:
            project = reader.read_project(pname)
        except Exception:
            projects_data.append({
                "name": pname,
                "error": True,
                "phase": "Unknown",
                "deadline_days": None,
                "target": "",
                "dl_type": "",
                "paper_counts": {
                    "AI-Summarized": 0,
                    "to read": 0,
                    "Reading": 0,
                    "Complete": 0,
                    "Skipped": 0,
                    "Referenced": 0,
                },
                "last_reading_list_days": None,
                "last_analysis_days": None,
                "has_context": False,
                "context_stale": False,
                "open_questions": 0,
            })
            continue

        phase = project.phase or "Unknown"

        # Paper status counts
        ref_dir = project.path / "Reference"
        paper_counts = _count_paper_statuses(ref_dir)

        # Recent activity from state file
        last_analysis_days: int | None = None
        state_path = project.path / ".ai_secretary_state.json"
        if state_path.exists():
            try:
                state = json.loads(state_path.read_text(encoding="utf-8"))
                if state.get("last_analysis"):
                    last_analysis_dt = datetime.fromisoformat(
                        state["last_analysis"],
                    )
                    last_analysis_days = (now.date() - last_analysis_dt.date()).days
            except (OSError, json.JSONDecodeError, ValueError):
                pass

        # Context staleness (mtime of AI_Context file)
        context_path = project.path / cfg.output.context_file
        has_context = context_path.exists()
        context_stale = False
        if has_context:
            try:
                context_mtime = datetime.fromtimestamp(
                    os.path.getmtime(context_path),
                )
                context_stale = (now - context_mtime).days > 7
            except OSError:
                pass

        # Open questions count
        open_questions = 0
        q_path = project.path / cfg.output.questions_file
        if q_path.exists():
            try:
                open_questions = q_path.read_text(encoding="utf-8").count(
                    "- [ ]",
                )
            except OSError:
                pass

        # Deadline info
        deadline_days: int | None = None
        target = ""
        dl_type = ""
        if project.deadline and project.deadline.deadline:
            target = project.deadline.target_conference or ""
            dl_type = project.deadline.deadline_type or ""
            deadline_days = project.deadline.days_remaining

        projects_data.append({
            "name": pname,
            "error": False,
            "archived": False,
            "phase": phase,
            "deadline_days": deadline_days,
            "target": target,
            "dl_type": dl_type,
            "paper_counts": paper_counts,
            "last_reading_list_days": last_reading_list_days,
            "last_analysis_days": last_analysis_days,
            "has_context": has_context,
            "context_stale": context_stale,
            "open_questions": open_questions,
        })

    # Sort: projects with deadlines first (ascending days), then by phase
    def _sort_key(d: dict) -> tuple:
        has_deadline = d["deadline_days"] is not None
        days = d["deadline_days"] if has_deadline else 9999
        phase_rank = _PHASE_ORDER.get(d["phase"], 5)
        return (not has_deadline, days, phase_rank)

    projects_data.sort(key=_sort_key)

    for aname in archived_names:
        projects_data.append({
            "name": aname,
            "error": False,
            "archived": True,
            "phase": "Archived",
            "deadline_days": None,
            "target": "",
            "dl_type": "",
            "paper_counts": {
                "AI-Summarized": 0, "to read": 0, "Reading": 0,
                "Complete": 0, "Skipped": 0, "Referenced": 0,
            },
            "last_reading_list_days": last_reading_list_days,
            "last_analysis_days": None,
            "has_context": False,
            "context_stale": False,
            "open_questions": 0,
        })

    return projects_data


# ---------------------------------------------------------------------------
# Helper: TickTick context gathering
# ---------------------------------------------------------------------------


def gather_ticktick_context(
    deadline_only: bool = True,
    horizon_days: int | None = 3,
) -> dict:
    """Gather task data from TickTick if configured.

    Fetches all projects/tasks and classifies them into overdue,
    due-today, upcoming, and high-priority buckets.  Falls back
    gracefully if TickTick is not configured or import fails.

    Args:
        deadline_only: When True (default, for daily report), skip tasks
            without a due_date.  When False (for weekly report), include
            ALL open tasks.
        horizon_days: When set, only include tasks with deadlines up to
            this many days in the future (plus all overdue and due-today).
            None means no horizon filter (include all).  Default is 3
            for daily reports.

    Returns:
        Dict with keys: ``available``, ``overdue``, ``due_today``,
        ``upcoming``, ``high_priority``, ``all_tasks``.
    """
    empty: dict = {
        "available": False,
        "overdue": [],
        "due_today": [],
        "upcoming": [],
        "high_priority": [],
        "all_tasks": [],
    }
    try:
        from ai_secretary.ticktick import (
            is_configured,
            get_all_projects,
            get_project_tasks,
        )

        if not is_configured():
            return empty

        # Gather all uncompleted tasks across all projects
        projects = get_all_projects()
        if not projects:
            return empty

        project_names: dict[str, str] = {
            p["id"]: p.get("name", "") for p in projects
        }
        all_tasks: list[dict] = []

        today = datetime.now()
        today_str = today.strftime("%Y-%m-%d")
        horizon_str: str | None = None
        if horizon_days is not None:
            horizon_str = (today + timedelta(days=horizon_days)).strftime(
                "%Y-%m-%d",
            )

        for project in projects:
            tasks = get_project_tasks(project["id"])
            for task in tasks:
                if task.get("status", 0) != 0:
                    continue  # Skip completed tasks
                due_raw = task.get("dueDate", "") or ""
                due_date = due_raw[:10] if due_raw else ""
                start_raw = task.get("startDate", "") or ""
                start_date = start_raw[:10] if start_raw else ""
                if deadline_only and not due_date:
                    continue  # Skip tasks without a deadline
                priority = task.get("priority", 0)
                # Apply horizon filter: skip tasks due beyond the
                # horizon.  Only exception: Duration tasks where
                # today falls within [startDate, dueDate].
                if (
                    horizon_str
                    and due_date
                    and due_date > horizon_str
                ):
                    in_duration = (
                        start_date
                        and start_date <= today_str <= due_date
                    )
                    if not in_duration:
                        continue
                all_tasks.append({
                    "title": task.get("title", ""),
                    "due_date": due_date,
                    "start_date": start_date,
                    "priority": priority,
                    "project": project_names.get(
                        task.get("projectId", ""), "",
                    ),
                    "tags": task.get("tags", []) or [],
                    "id": task.get("id", ""),
                })

        # Classify
        overdue: list[dict] = []
        due_today: list[dict] = []
        upcoming: list[dict] = []
        high_priority: list[dict] = []

        for t in all_tasks:
            if t["due_date"]:
                if t["due_date"] < today_str:
                    overdue.append(t)
                elif t["due_date"] == today_str:
                    due_today.append(t)
                elif t["due_date"] > today_str:
                    upcoming.append(t)
            if t["priority"] >= 3:
                high_priority.append(t)

        # Sort overdue by date ascending, upcoming by date ascending,
        # high priority by priority descending
        overdue.sort(key=lambda x: x["due_date"])
        upcoming.sort(key=lambda x: x["due_date"])
        high_priority.sort(key=lambda x: x["priority"], reverse=True)

        return {
            "available": True,
            "overdue": overdue,
            "due_today": due_today,
            "upcoming": upcoming,
            "high_priority": high_priority,
            "all_tasks": all_tasks,
        }
    except Exception:
        return empty


def _gather_ticktick_completed(
    days: int = 7,
    cutoff_str: str | None = None,
    end_str: str | None = None,
) -> list[dict]:
    """Gather recently completed TickTick tasks.

    Uses the ``/project/all/completed`` endpoint via ``get_completed_tasks``.

    Args:
        days: Look-back window in days (fallback if cutoff_str not provided).
        cutoff_str: Window start date as ``YYYY-MM-DD`` string.
        end_str: Window end date as ``YYYY-MM-DD`` string (inclusive).
            If not provided, defaults to today.

    Returns:
        List of completed task dicts, or empty list.
    """
    try:
        from ai_secretary.ticktick import is_configured, get_completed_tasks

        if not is_configured():
            return []

        if cutoff_str:
            raw = get_completed_tasks(
                start_date=cutoff_str,
                end_date=end_str or datetime.now().strftime("%Y-%m-%d"),
            )
        else:
            raw = get_completed_tasks(days=days)
        completed: list[dict] = []
        for task in raw:
            completed_date = (task.get("completedTime", "") or "")[:10]
            completed.append({
                "title": task.get("title", ""),
                "completed_date": completed_date,
                "project": task.get("project_name", ""),
            })
        return completed
    except Exception:
        return []


# ---------------------------------------------------------------------------
# Helper: vault activity scanning
# ---------------------------------------------------------------------------


def gather_vault_activity(
    vault_path: Path,
    project_names: list[str],
    days: int = 7,
    cutoff: datetime | None = None,
) -> dict:
    """Count recent vault activity across projects.

    Scans modification times of files in Reference/, AI_Analysis/,
    ArXiv_Digest/, and AI_Discussion/ folders.

    Args:
        vault_path: Root path of the Obsidian vault.
        project_names: Active project names (excluding idea/archive).
        days: Look-back window (fallback if cutoff not provided).
        cutoff: Explicit cutoff datetime. If provided, ``days`` is ignored.

    Returns:
        Dict with ``papers_completed``, ``analyses_run``,
        ``digests_generated``, ``discussions``, and
        ``papers_by_project``.
    """
    if cutoff is None:
        cutoff = datetime.now() - timedelta(days=days)
    papers_completed = 0
    analyses_run = 0
    digests_generated = 0
    discussions = 0
    papers_by_project: dict[str, int] = {}

    for pname in project_names:
        project_dir = vault_path / "Project" / pname
        project_papers = 0

        # Papers completed: Reference/Complete/ and Reference/*.md with
        # status=Complete
        ref_dir = project_dir / "Reference"
        if ref_dir.exists():
            # Check Complete/ subfolder
            complete_dir = ref_dir / "Complete"
            if complete_dir.exists():
                for f in complete_dir.glob("*.md"):
                    try:
                        mtime = datetime.fromtimestamp(f.stat().st_mtime)
                        if mtime >= cutoff:
                            project_papers += 1
                    except OSError:
                        continue

            # Check main Reference/*.md for status=Complete
            for f in ref_dir.glob("*.md"):
                try:
                    content = f.read_text(encoding="utf-8")
                    if not content.startswith("---"):
                        continue
                    end = content.find("---", 3)
                    if end == -1:
                        continue
                    meta = yaml.safe_load(content[3:end]) or {}
                    if meta.get("status") == "Complete":
                        mtime = datetime.fromtimestamp(f.stat().st_mtime)
                        if mtime >= cutoff:
                            project_papers += 1
                except (OSError, yaml.YAMLError):
                    continue

        if project_papers > 0:
            papers_by_project[pname] = project_papers
        papers_completed += project_papers

        # Analyses generated
        analysis_dir = project_dir / "AI_Analysis"
        if analysis_dir.exists():
            for f in analysis_dir.glob("*.md"):
                try:
                    mtime = datetime.fromtimestamp(f.stat().st_mtime)
                    if mtime >= cutoff:
                        analyses_run += 1
                except OSError:
                    continue

        # Digests generated
        digest_dir = project_dir / "ArXiv_Digest"
        if digest_dir.exists():
            for f in digest_dir.glob("*.md"):
                try:
                    mtime = datetime.fromtimestamp(f.stat().st_mtime)
                    if mtime >= cutoff:
                        digests_generated += 1
                except OSError:
                    continue

        # Discussions saved
        discussion_dir = project_dir / "AI_Discussion"
        if discussion_dir.exists():
            for f in discussion_dir.glob("*.md"):
                try:
                    mtime = datetime.fromtimestamp(f.stat().st_mtime)
                    if mtime >= cutoff:
                        discussions += 1
                except OSError:
                    continue

    return {
        "papers_completed": papers_completed,
        "analyses_run": analyses_run,
        "digests_generated": digests_generated,
        "discussions": discussions,
        "papers_by_project": papers_by_project,
    }


# ---------------------------------------------------------------------------
# Helper: AI insight generation via Claude CLI
# ---------------------------------------------------------------------------


def _generate_ai_insights(
    context_text: str,
    report_type: str,
    cfg,
) -> str:
    """Generate AI-powered insights using a CLI backend.

    Creates a temporary system prompt file and sends the gathered
    report context to the configured CLI backend in non-interactive mode.

    Args:
        context_text: Assembled report data as plaintext context.
        report_type: One of ``daily``, ``weekly``, ``monthly``.
        cfg: Application ``Config`` object.

    Returns:
        Markdown string with AI insights, or empty string on failure.
    """
    try:
        from ai_secretary.chat.backend import create_backend

        report_backend = getattr(cfg.chat, "report_backend", "claude") if hasattr(cfg, "chat") else "claude"
        backend = create_backend(report_backend, cfg)
        if not backend.is_available():
            return ""

        system_content = (
            f"You are a concise research advisor for {get_user_description(cfg)}. "
            "You have deep understanding of AI/ML research workflows. "
            "Provide actionable, specific recommendations. "
            "Use markdown formatting with headers (###). "
            "Be brief: 3-5 bullet points per section. "
            "Do NOT use tools or search the web. Just analyze the data provided."
        )

        prompts = {
            "daily": (
                "Based on the following research project data, provide:\n\n"
                "### Today's Priority\n"
                "The single most important thing to focus on today, considering deadlines, "
                "paper status, and yesterday's reflection.\n\n"
                "### Suggested Tasks\n"
                "Generate 3-5 specific, concrete tasks for today. Each task should be actionable "
                "and achievable in one day. Format as checkbox items:\n"
                "- [ ] Task description\n\n"
                "Consider: today's calendar schedule and free time slots, approaching deadlines, "
                "overdue TickTick tasks, papers to read, "
                "stale AI context, and any issues mentioned in reflections.\n\n"
                "### Warnings\n"
                "Urgent issues that need immediate attention (approaching deadlines, overdue tasks). "
                "Only flag missing reflections if the PREVIOUS REFLECTIONS section in the data is actually empty.\n\n"
                f"DATA:\n{context_text}"
            ),
            "weekly": (
                "Based on the following weekly research data and daily reflections, provide:\n\n"
                "### This Week's Highlights\n"
                "Notable accomplishments, breakthroughs, or progress worth celebrating.\n\n"
                "### Areas Needing Attention\n"
                "Projects or tasks falling behind. Be specific about what's at risk.\n\n"
                "### Next Week's Plan\n"
                "Generate 5-7 specific, concrete tasks for next week. Each task should be tied "
                "to a specific project or goal. Format as checkbox items:\n"
                "- [ ] Task description (Project Name)\n\n"
                "Prioritize based on: deadline urgency, reading backlog, context staleness, "
                "and patterns/issues from daily reflections.\n\n"
                f"DATA:\n{context_text}"
            ),
            "monthly": (
                "Based on the following monthly research data, provide:\n\n"
                "### Research Velocity\n"
                "Assessment of overall research speed and output.\n\n"
                "### Progress Assessment\n"
                "Which projects are on track, which aren't.\n\n"
                "### Strategic Recommendations\n"
                "High-level suggestions for the coming month.\n\n"
                f"DATA:\n{context_text}"
            ),
        }

        prompt = prompts.get(report_type, prompts["daily"])

        # Write system prompt to temp file (same pattern as interests.py)
        tmp = tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".md",
            prefix=f"report-{report_type}-",
            delete=False,
            encoding="utf-8",
        )
        tmp.write(system_content)
        tmp.close()
        system_path = Path(tmp.name)

        try:
            response = backend.send_message(
                prompt=prompt,
                system_prompt_path=system_path,
                working_dir=Path(cfg.vault_path),
                timeout=120,
            )
            text = response.content or ""
            # Reject responses that look like CLI errors rather than insights
            if text.lower().startswith("error:") or "not found" in text.lower():
                return ""
            return text
        finally:
            system_path.unlink(missing_ok=True)

    except Exception:
        return ""


# ---------------------------------------------------------------------------
# Helper: build suggested actions
# ---------------------------------------------------------------------------


def _build_suggested_actions(projects_data: list[dict]) -> list[str]:
    """Generate a list of suggested action items from project data.

    Produces human-readable action items for overdue searches, missing
    or stale contexts, unread papers, and urgent deadlines.
    """
    actions: list[str] = []

    valid = [d for d in projects_data if not d.get("error")]

    # Reading list staleness
    # last_reading_list_days is the same for all projects, grab from first valid
    rl_days = None
    for d in valid:
        rl_days = d.get("last_reading_list_days")
        if rl_days is not None:
            break
    if rl_days is None or rl_days > 7:
        actions.append(
            "Generate weekly reading list -- run `report reading-list`"
        )

    # No AI context
    for d in valid:
        if not d["has_context"]:
            actions.append(f"Generate AI context for {d['name']}")

    # Stale context
    for d in valid:
        if d["has_context"] and d["context_stale"]:
            actions.append(
                f"Refresh AI context for {d['name']} (stale >7 days)",
            )

    # Papers to read
    for d in valid:
        count = d["paper_counts"]["to read"]
        if count > 0:
            actions.append(f"Read {count} queued paper(s) for {d['name']}")

    # Urgent deadlines (<14 days)
    for d in valid:
        dd = d["deadline_days"]
        if dd is not None and 0 <= dd < 14:
            actions.append(
                f"Focus on {d['name']} -- deadline in {dd} days",
            )

    return actions


# ---------------------------------------------------------------------------
# Helper: build common markdown sections
# ---------------------------------------------------------------------------


def _build_deadline_section(projects_data: list[dict]) -> list[str]:
    """Build the Deadlines markdown section."""
    deadline_projects = [
        d
        for d in projects_data
        if d["deadline_days"] is not None and not d.get("error")
    ]
    if not deadline_projects:
        return []

    lines = ["## Deadlines"]
    for d in deadline_projects:
        days = d["deadline_days"]
        conf = d["target"]
        dl = d["dl_type"]
        conf_str = conf
        if dl:
            conf_str += f" ({dl})"
        if days < 0:
            days_str = f"{abs(days)} days past"
        elif days == 0:
            days_str = "TODAY"
        else:
            days_str = f"{days} days left"
        lines.append(
            f"- {conf_str} -- {days_str} -- {d['name']} ({d['phase']})",
        )
    lines.append("")
    return lines


def _build_ticktick_section(tt: dict) -> list[str]:
    """Build the TickTick Tasks markdown section."""
    if not tt["available"]:
        return []

    has_content = (
        tt["overdue"] or tt["due_today"]
        or tt.get("upcoming") or tt["high_priority"]
    )
    if not has_content:
        return []

    lines = ["## TickTick Tasks"]

    if tt["overdue"]:
        lines.append("")
        lines.append("### Urgent")
        lines.append("> [!warning] These tasks are past their deadline and need immediate attention.")
        lines.append("")
        for t in tt["overdue"]:
            proj = f" [{t['project']}]" if t["project"] else ""
            days_late = (datetime.now() - datetime.strptime(t["due_date"], "%Y-%m-%d")).days
            lines.append(
                f"- {t['title']} (due: {t['due_date']}, {days_late}d overdue){proj}",
            )

    if tt["due_today"]:
        lines.append("")
        lines.append("### Due Today")
        for t in tt["due_today"]:
            proj = f" [{t['project']}]" if t["project"] else ""
            lines.append(f"- {t['title']}{proj}")

    if tt.get("upcoming"):
        lines.append("")
        lines.append("### Upcoming")
        for t in tt["upcoming"]:
            proj = f" [{t['project']}]" if t["project"] else ""
            lines.append(f"- {t['title']} (due: {t['due_date']}){proj}")

    if tt["high_priority"]:
        lines.append("")
        lines.append("### High Priority")
        for t in tt["high_priority"]:
            proj = f" [{t['project']}]" if t["project"] else ""
            due = f" (due: {t['due_date']})" if t["due_date"] else ""
            lines.append(f"- {t['title']}{due}{proj}")

    lines.append("")
    return lines


def _build_project_priorities_section(projects_data: list[dict]) -> list[str]:
    """Build the Project Priorities markdown section."""
    lines = [
        "## Project Priorities",
        "> Sorted by deadline urgency, then by phase activity level",
        "",
    ]

    for i, d in enumerate(projects_data, 1):
        if d.get("error"):
            lines.append(f"### {i}. {d['name']}")
            lines.append("- Note: Could not read project data")
            lines.append("")
            continue

        lines.append(f"### {i}. {d['name']}")
        lines.append(f"- Phase: {d['phase']}")

        # Target/deadline line
        if d["target"]:
            conf_str = d["target"]
            if d["dl_type"]:
                conf_str += f" ({d['dl_type']}"
                if d["deadline_days"] is not None:
                    conf_str += f", {d['deadline_days']}d left"
                conf_str += ")"
            lines.append(f"- Target: {conf_str}")

        # Papers line — show total and only actionable breakdowns
        pc = d["paper_counts"]
        total_papers = sum(pc.values())
        if total_papers == 0:
            lines.append("- Papers: 0")
        else:
            parts = [f"{total_papers} total"]
            if pc["to read"] > 0:
                parts.append(f"{pc['to read']} to read")
            if pc["Reading"] > 0:
                parts.append(f"{pc['Reading']} reading")
            if pc["Complete"] > 0:
                parts.append(f"{pc['Complete']} complete")
            lines.append(f"- Papers: {', '.join(parts)}")

        # Recent activity line
        activity_parts = []
        if d["last_reading_list_days"] is not None:
            activity_parts.append(f"Last reading list {d['last_reading_list_days']}d ago")
        if d["last_analysis_days"] is not None:
            activity_parts.append(
                f"last analysis {d['last_analysis_days']}d ago",
            )
        if activity_parts:
            lines.append(f"- Recent: {', '.join(activity_parts)}")

        # Notes
        if not d["has_context"]:
            lines.append(
                "- Note: No AI context yet -- run `memory update`",
            )
        elif d["context_stale"]:
            lines.append(
                "- Note: AI context is stale (>7 days) -- "
                "run `memory update`",
            )

        if d["open_questions"] > 0:
            lines.append(f"- Open Questions: {d['open_questions']}")

        lines.append("")

    return lines


def _build_papers_overview_table(projects_data: list[dict]) -> list[str]:
    """Build the Papers Overview markdown table.

    Only shown when there are actionable items (to read, reading).
    Shows total count and actionable columns only.
    """
    # Check if any project has actionable paper items
    has_actionable = any(
        not d.get("error")
        and (d["paper_counts"]["to read"] > 0 or d["paper_counts"]["Reading"] > 0)
        for d in projects_data
    )
    if not has_actionable:
        return []

    lines = [
        "## Papers Overview",
        "| Project | Total | To Read | Reading | Complete |",
        "|---------|-------|---------|---------|----------|",
    ]
    for d in projects_data:
        if d.get("error"):
            lines.append(f"| {d['name']} | -- | -- | -- | -- |")
            continue
        pc = d["paper_counts"]
        total = sum(pc.values())
        short_name = d["name"][:20] + ("..." if len(d["name"]) > 20 else "")
        lines.append(
            f"| {short_name} | {total} | {pc['to read']} | "
            f"{pc['Reading']} | {pc['Complete']} |",
        )
    lines.append("")
    return lines


def _build_reading_section(vault_path: Path) -> tuple[list[str], list[dict]]:
    """Build Today's Reading section from current reading list.

    Returns:
        Tuple of (markdown lines, unchecked items list).
    """
    try:
        from ai_secretary.interests import get_current_reading_list

        _, reading_items = get_current_reading_list(vault_path)
    except Exception:
        return [], []

    unchecked = [item for item in reading_items if not item["checked"]]
    if not unchecked:
        return [], []

    lines = [
        "## Today's Reading",
        "> From this week's reading list -- unchecked items:\n",
    ]
    for item in unchecked[:5]:  # Show top 5
        cat = f" *({item['category']})*" if item["category"] else ""
        lines.append(f"- [ ] {item['title']}{cat}")
    lines.append("")

    return lines, unchecked


def _build_focus_distribution_section(
    focus_data: dict,
    period: str = "month",
) -> list[str]:
    """Build detailed focus time distribution section with tables and visual bars.

    Args:
        focus_data: Dict from get_focus_data() with available, total_minutes,
            daily, by_tag, by_project, by_task.
        period: "week" or "month" for labeling.

    Returns:
        List of markdown lines.
    """
    if not focus_data.get("available"):
        return ["> No focus time data available", ""]

    lines = ["## Focus Distribution", ""]
    total_minutes = focus_data["total_minutes"]
    total_hours = total_minutes / 60
    daily = focus_data.get("daily", [])
    active_days = sum(1 for d in daily if d["duration"] > 0)
    total_days = len(daily) or 1

    # ── Summary stats ──
    avg_all = total_hours / total_days if total_days > 0 else 0
    avg_active = total_hours / active_days if active_days > 0 else 0
    inactive_days = total_days - active_days
    lines.append(f"Total: {total_hours:.1f}h over {total_days} days "
                 f"({active_days} active, {inactive_days} off)")
    lines.append(f"Average: {avg_all:.1f}h/day overall, "
                 f"{avg_active:.1f}h on active days")
    lines.append("")

    # ── Helper for visual bar ──
    def _bar(value: float, max_value: float, width: int = 20) -> str:
        if max_value <= 0:
            return ""
        filled = round(value / max_value * width)
        return "█" * filled + "░" * (width - filled)

    # ── Daily heatmap table ──
    if daily:
        lines.append("### Daily Activity")
        lines.append("")
        # Parse day strings to readable dates
        max_dur = max((d["duration"] for d in daily), default=1) or 1

        # Group by week for monthly, show all for weekly
        if period == "month" and len(daily) > 10:
            # Weekly aggregation for monthly view
            lines.append("| Week | Mon | Tue | Wed | Thu | Fri | Sat | Sun | Total |")
            lines.append("|------|-----|-----|-----|-----|-----|-----|-----|-------|")

            # Group daily entries into weeks
            from collections import defaultdict
            weeks: dict[str, list] = defaultdict(lambda: [0] * 7)
            week_labels: dict[str, str] = {}
            for d in daily:
                day_str = str(d["day"])
                try:
                    dt = datetime.strptime(day_str, "%Y%m%d")
                    iso_year, iso_week, iso_day = dt.isocalendar()
                    week_key = f"{iso_year}-W{iso_week:02d}"
                    weeks[week_key][iso_day - 1] = d["duration"]
                    if week_key not in week_labels:
                        # Monday of that week
                        mon = dt - timedelta(days=iso_day - 1)
                        week_labels[week_key] = mon.strftime("%b %d")
                except ValueError:
                    continue

            for wk in sorted(weeks.keys()):
                vals = weeks[wk]
                cells = []
                for v in vals:
                    if v > 0:
                        cells.append(f"{v/60:.1f}")
                    else:
                        cells.append("-")
                wk_total = sum(vals) / 60
                label = week_labels.get(wk, wk)
                lines.append(f"| {label} | {' | '.join(cells)} | {wk_total:.1f}h |")
            lines.append("")
        else:
            # Day-by-day for weekly view
            lines.append("| Date | Hours | Distribution |")
            lines.append("|------|-------|-------------|")
            for d in daily:
                day_str = str(d["day"])
                dur_h = d["duration"] / 60
                try:
                    dt = datetime.strptime(day_str, "%Y%m%d")
                    label = dt.strftime("%a %b %d")
                except ValueError:
                    label = day_str
                bar = _bar(d["duration"], max_dur, 15)
                lines.append(f"| {label} | {dur_h:.1f}h | {bar} |")
            lines.append("")

    # ── By Project table ──
    by_project = focus_data.get("by_project", {})
    filtered_proj = {k: v for k, v in by_project.items()
                     if v > 0 and k not in ("HABIT_CATEGORY", "UNKNOWN_CATEGORY")}
    if filtered_proj:
        lines.append("### Time by Project")
        lines.append("")
        lines.append("| Project | Hours | % | Distribution |")
        lines.append("|---------|-------|---|-------------|")
        max_proj = max(filtered_proj.values()) if filtered_proj else 1
        for proj, mins in sorted(filtered_proj.items(), key=lambda x: x[1], reverse=True):
            hrs = mins / 60
            pct = (mins / total_minutes * 100) if total_minutes > 0 else 0
            bar = _bar(mins, max_proj, 15)
            lines.append(f"| {proj} | {hrs:.1f}h | {pct:.0f}% | {bar} |")
        lines.append("")

    # ── By Tag table ──
    by_tag = focus_data.get("by_tag", {})
    filtered_tag = {k: v for k, v in by_tag.items()
                    if v > 0 and k not in ("HABIT_CATEGORY", "UNKNOWN_CATEGORY")}
    if filtered_tag:
        lines.append("### Time by Tag")
        lines.append("")
        lines.append("| Tag | Hours | % | Distribution |")
        lines.append("|-----|-------|---|-------------|")
        max_tag = max(filtered_tag.values()) if filtered_tag else 1
        for tag, mins in sorted(filtered_tag.items(), key=lambda x: x[1], reverse=True):
            hrs = mins / 60
            pct = (mins / total_minutes * 100) if total_minutes > 0 else 0
            bar = _bar(mins, max_tag, 15)
            lines.append(f"| {tag} | {hrs:.1f}h | {pct:.0f}% | {bar} |")
        lines.append("")

    # ── By Task table ──
    by_task = focus_data.get("by_task", {})
    filtered_task = {k: v for k, v in by_task.items()
                     if v > 0 and k not in ("UNKNOWN_CATEGORY",)}
    if filtered_task:
        lines.append("### Time by Task")
        lines.append("")
        lines.append("| Task | Hours | % | Distribution |")
        lines.append("|------|-------|---|-------------|")
        max_task = max(filtered_task.values()) if filtered_task else 1
        for task, mins in sorted(filtered_task.items(), key=lambda x: x[1], reverse=True):
            hrs = mins / 60
            pct = (mins / total_minutes * 100) if total_minutes > 0 else 0
            bar = _bar(mins, max_task, 15)
            lines.append(f"| {task} | {hrs:.1f}h | {pct:.0f}% | {bar} |")
        lines.append("")

    return lines


def _build_context_for_ai(
    projects_data: list[dict],
    tt: dict,
    cal_events: list[dict] | None = None,
    vault_activity: dict | None = None,
    reading_items: list[dict] | None = None,
    reflections: str | None = None,
) -> str:
    """Assemble a plain-text summary of all gathered data for the AI.

    This context string is sent to Claude CLI for insight generation.
    """
    parts: list[str] = []

    # Projects
    parts.append("=== PROJECTS ===")
    for d in projects_data:
        if d.get("error"):
            parts.append(f"- {d['name']}: ERROR reading project")
            continue
        line = f"- {d['name']}: phase={d['phase']}"
        if d["deadline_days"] is not None:
            line += f", deadline={d['deadline_days']}d ({d['target']})"
        pc = d["paper_counts"]
        total_papers = sum(pc.values())
        line += (
            f", papers(total={total_papers}, "
            f"to_read={pc['to read']}, reading={pc['Reading']}, "
            f"complete={pc['Complete']})"
        )
        if d["last_reading_list_days"] is not None:
            line += f", last_reading_list={d['last_reading_list_days']}d_ago"
        if d["last_analysis_days"] is not None:
            line += f", last_analysis={d['last_analysis_days']}d_ago"
        if d["context_stale"]:
            line += ", CONTEXT_STALE"
        if d["open_questions"] > 0:
            line += f", open_questions={d['open_questions']}"
        parts.append(line)

    # Calendar
    if cal_events:
        parts.append("\n=== CALENDAR ===")
        for e in cal_events:
            if e["all_day"]:
                parts.append(f"- (all day) {e['summary']}")
            else:
                parts.append(
                    f"- {e['start_time']}-{e['end_time']} {e['summary']}",
                )
        # Include available hours and free time slots
        try:
            from ai_secretary.calendar import compute_available_hours
            free_hours, free_slots = compute_available_hours(cal_events)
            parts.append(
                f"Available: {free_hours:.1f}h free today (9:00-22:00)",
            )
            if free_slots:
                slot_strs = [f"{s}-{e}" for s, e in free_slots]
                parts.append(f"Free slots: {', '.join(slot_strs)}")
        except Exception:
            pass

    # TickTick
    if tt and tt.get("available"):
        parts.append("\n=== TICKTICK ===")
        if tt["overdue"]:
            parts.append(
                f"URGENT — {len(tt['overdue'])} overdue tasks: "
                f"{', '.join(t['title'] for t in tt['overdue'][:5])}",
            )
        if tt["due_today"]:
            parts.append(
                f"Due today: {len(tt['due_today'])} tasks "
                f"({', '.join(t['title'] for t in tt['due_today'][:5])})",
            )
        if tt.get("upcoming"):
            parts.append(
                f"Upcoming (next few days): {len(tt['upcoming'])} tasks "
                f"({', '.join(t['title'] for t in tt['upcoming'][:5])})",
            )
        if tt["high_priority"]:
            parts.append(
                f"High priority: {len(tt['high_priority'])} tasks",
            )
        deadline_open = [t for t in tt["all_tasks"] if t.get("due_date")]
        parts.append(f"Open tasks with deadlines: {len(deadline_open)}")

    # Vault activity
    if vault_activity:
        parts.append("\n=== VAULT ACTIVITY ===")
        parts.append(
            f"Papers completed: {vault_activity['papers_completed']}, "
            f"Analyses: {vault_activity['analyses_run']}, "
            f"Digests: {vault_activity['digests_generated']}, "
            f"Discussions: {vault_activity['discussions']}",
        )
        if vault_activity.get("papers_by_project"):
            for pname, count in vault_activity["papers_by_project"].items():
                parts.append(f"  {pname}: {count} papers completed")

    # Reading
    if reading_items:
        unchecked = [r for r in reading_items if not r.get("checked")]
        checked = [r for r in reading_items if r.get("checked")]
        parts.append(
            f"\n=== READING LIST === "
            f"({len(checked)} read, {len(unchecked)} remaining)",
        )

    # Reflections from previous reports
    if reflections:
        parts.append("\n=== PREVIOUS REFLECTIONS ===")
        parts.append(reflections)

    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Helper: load reflections from previous reports
# ---------------------------------------------------------------------------


def _load_reflections(vault_path: Path, report_type: str, now: datetime) -> str:
    """Load reflection text from previous reports for AI context.

    For ``daily``: extracts the ``## Reflection`` section from yesterday's
    daily report.

    For ``weekly``: collects daily reflections from Monday through yesterday,
    plus last week's weekly reflection.

    For ``monthly``: collects weekly reflections from all weeks in the
    current month.

    Args:
        vault_path: Root path of the Obsidian vault.
        report_type: One of ``daily``, ``weekly``, or ``monthly``.
        now: Current datetime (for date calculations).

    Returns:
        Concatenated reflection text, or empty string if none found.
    """
    import re

    def _extract_reflection(file_path: Path) -> str:
        """Extract text between ## Reflection and the next ## heading."""
        if not file_path.exists():
            return ""
        try:
            content = file_path.read_text(encoding="utf-8")
        except OSError:
            return ""
        match = re.search(
            r"^## Reflection\s*\n(.*?)(?=^## |\Z)",
            content,
            re.MULTILINE | re.DOTALL,
        )
        if match:
            text = match.group(1).strip()
            # Remove placeholder line(s), keep actual reflection below
            lines = text.splitlines()
            lines = [ln for ln in lines if not ln.strip().startswith("> Write your")]
            text = "\n".join(lines).strip()
            return text
        return ""

    if report_type == "daily":
        yesterday = now - timedelta(days=1)
        daily_dir = vault_path / "1. Report" / "1.Daily"
        path = daily_dir / f"{yesterday.strftime('%Y-%m-%d')}.md"
        return _extract_reflection(path)

    if report_type == "weekly":
        parts: list[str] = []
        monday = now - timedelta(days=now.weekday())
        yesterday = now - timedelta(days=1)

        daily_dir = vault_path / "1. Report" / "1.Daily"
        day = monday
        while day <= yesterday:
            path = daily_dir / f"{day.strftime('%Y-%m-%d')}.md"
            reflection = _extract_reflection(path)
            if reflection:
                label = day.strftime("%A (%Y-%m-%d)")
                parts.append(f"{label}: {reflection}")
            day += timedelta(days=1)

        # Last week's weekly reflection
        iso_year, iso_week, _ = now.isocalendar()
        last_week_num = iso_week - 1
        last_week_year = iso_year
        if last_week_num < 1:
            last_week_year -= 1
            # Get the last ISO week of the previous year
            from datetime import date
            dec31 = date(last_week_year, 12, 31)
            last_week_num = dec31.isocalendar()[1]
            if last_week_num == 1:
                last_week_num = 52

        weekly_dir = vault_path / "1. Report" / "2.Weekly"
        weekly_path = weekly_dir / f"{last_week_year}-W{last_week_num:02d}.md"
        weekly_reflection = _extract_reflection(weekly_path)
        if weekly_reflection:
            parts.append(f"Last week's reflection: {weekly_reflection}")

        return "\n".join(parts)

    if report_type == "monthly":
        parts: list[str] = []
        weekly_dir = vault_path / "1. Report" / "2.Weekly"

        # Collect weekly reflections from the current month.
        # Iterate weeks whose Monday falls in the current month (or whose
        # range overlaps the month) up to the current week.
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        iso_year_now, iso_week_now, _ = now.isocalendar()

        # Walk backwards from current week to find all weeks in this month
        from datetime import date as _date

        day = month_start
        seen_weeks: set[str] = set()
        while day <= now:
            iso_year, iso_week, _ = day.isocalendar()
            week_key = f"{iso_year}-W{iso_week:02d}"
            if week_key not in seen_weeks:
                seen_weeks.add(week_key)
                weekly_path = weekly_dir / f"{week_key}.md"
                reflection = _extract_reflection(weekly_path)
                if reflection:
                    parts.append(f"Week {iso_week} reflection: {reflection}")
            day += timedelta(days=1)

        # Also collect daily reflections for the current month
        daily_dir = vault_path / "1. Report" / "1.Daily"
        day = month_start
        yesterday = now - timedelta(days=1)
        while day <= yesterday:
            path = daily_dir / f"{day.strftime('%Y-%m-%d')}.md"
            reflection = _extract_reflection(path)
            if reflection:
                label = day.strftime("%A (%Y-%m-%d)")
                parts.append(f"{label}: {reflection}")
            day += timedelta(days=1)

        return "\n".join(parts)

    return ""


# ---------------------------------------------------------------------------
# Helper: project file-change scanning (weekly report)
# ---------------------------------------------------------------------------


def _gather_project_changes(
    vault_path: Path,
    project_names: list[str],
    days: int = 7,
    cutoff: datetime | None = None,
) -> dict[str, dict]:
    """Scan recent file changes per project for meaningful activity tracking.

    For each project, scans:
    - Progression/ entries (daily notes about what researcher did)
    - All file modifications grouped by subfolder type
    - New files vs modified files

    Args:
        vault_path: Root path of the Obsidian vault.
        project_names: Active project names.
        days: Look-back window (fallback if cutoff not provided).
        cutoff: Explicit cutoff datetime. If provided, ``days`` is ignored.

    Returns:
        Dict mapping project name to change summary dict.
    """
    if cutoff is None:
        cutoff = datetime.now() - timedelta(days=days)
    changes: dict[str, dict] = {}

    for pname in project_names:
        project_dir = vault_path / "Project" / pname
        if not project_dir.exists():
            continue

        project_changes: dict = {
            "progression_entries": [],
            "modified_files": [],
            "new_files": [],
            "activity_areas": [],  # e.g. "Writing", "Reference", "Experiments"
        }

        # Scan Progression/ folder for recent entries
        progression_dir = project_dir / "Progression"
        if progression_dir.exists():
            for f in sorted(progression_dir.glob("*.md"), reverse=True):
                try:
                    mtime = datetime.fromtimestamp(f.stat().st_mtime)
                    if mtime >= cutoff:
                        # Read first ~500 chars for context
                        content = f.read_text(encoding="utf-8")[:500]
                        project_changes["progression_entries"].append({
                            "name": f.stem,
                            "content": content,
                        })
                except OSError:
                    continue

        # Scan all files for modifications
        area_set: set[str] = set()
        try:
            for f in project_dir.rglob("*"):
                if not f.is_file() or f.suffix not in (".md", ".py", ".tex", ".bib", ".pdf"):
                    continue
                try:
                    mtime = datetime.fromtimestamp(f.stat().st_mtime)
                    if mtime < cutoff:
                        continue
                except OSError:
                    continue

                # Determine area from relative path
                rel = f.relative_to(project_dir)
                parts = rel.parts
                area = parts[0] if len(parts) > 1 else "Root"
                area_set.add(area)

                # Track file info
                rel_str = str(rel)
                # Crude new-vs-modified: if created this week
                try:
                    ctime = datetime.fromtimestamp(f.stat().st_birthtime)
                    if ctime >= cutoff:
                        project_changes["new_files"].append(rel_str)
                    else:
                        project_changes["modified_files"].append(rel_str)
                except (OSError, AttributeError):
                    project_changes["modified_files"].append(rel_str)
        except OSError:
            pass

        project_changes["activity_areas"] = sorted(area_set)
        if (project_changes["progression_entries"]
                or project_changes["modified_files"]
                or project_changes["new_files"]):
            changes[pname] = project_changes

    return changes


# ---------------------------------------------------------------------------
# Helper: weekly TickTick section builder
# ---------------------------------------------------------------------------


def _build_weekly_ticktick_section(
    tt: dict,
    tt_completed: list[dict],
) -> list[str]:
    """Build restructured weekly TickTick section with deadline/open/completed."""
    if not tt.get("available"):
        return []

    lines = ["## TickTick Summary", ""]

    # --- Separate overdue from upcoming deadline tasks ---
    today_str = datetime.now().strftime("%Y-%m-%d")
    overdue_tasks = [t for t in tt["all_tasks"] if t.get("due_date") and t["due_date"] < today_str]
    deadline_tasks = [t for t in tt["all_tasks"] if t.get("due_date") and t["due_date"] >= today_str]

    if overdue_tasks:
        overdue_tasks.sort(key=lambda t: t["due_date"])
        lines.append("### Urgent")
        lines.append("> [!warning] These tasks are past their deadline and need immediate attention.")
        lines.append("")
        for t in overdue_tasks:
            proj = f" [{t['project']}]" if t.get("project") else ""
            days_late = (datetime.now() - datetime.strptime(t["due_date"], "%Y-%m-%d")).days
            lines.append(
                f"- {t['title']} (due: {t['due_date']}, {days_late}d overdue){proj}",
            )
        lines.append("")

    if deadline_tasks:
        deadline_tasks.sort(key=lambda t: t["due_date"])
        lines.append("### Deadline Tasks")
        for t in deadline_tasks:
            proj = f" [{t['project']}]" if t.get("project") else ""
            today_marker = ""
            if t["due_date"] == today_str:
                today_marker = " — today"
            lines.append(
                f"- {t['title']} (due: {t['due_date']}{today_marker}){proj}",
            )
        lines.append("")

    # --- Completed This Week ---
    if tt_completed:
        lines.append("### Completed This Week")
        for t in tt_completed:
            proj = f" [{t.get('project', '')}]" if t.get("project") else ""
            lines.append(f"- {t['title']}{proj}")
        lines.append("")

    # Summary line
    lines.append(
        f"> {len(tt_completed)} completed, "
        f"{len(deadline_tasks)} with deadlines",
    )
    lines.append("")

    return lines


# ---------------------------------------------------------------------------
# Helper: weekly AI section generation via Claude CLI
# ---------------------------------------------------------------------------


def _generate_weekly_ai_sections(
    projects_data: list[dict],
    tt: dict,
    tt_completed: list[dict],
    project_changes: dict[str, dict],
    cal_events: list[dict],
    vault_activity: dict,
    reading_items: list[dict],
    reflections: str,
    cfg,
    focus_start: str = "",
    focus_end: str = "",
) -> str:
    """Generate comprehensive weekly AI sections using a CLI backend.

    Pre-fetches TickTick focus data in Python and passes it as context.
    Makes ONE CLI call (no tools) to generate: Productivity Analysis,
    Project Insights, Notable Events, and Advisor's Feedback.

    Returns:
        Markdown string with all AI sections, or empty string on failure.
    """
    try:
        from ai_secretary.chat.backend import create_backend

        report_backend = getattr(cfg.chat, "report_backend", "claude") if hasattr(cfg, "chat") else "claude"
        backend = create_backend(report_backend, cfg)
        if not backend.is_available():
            return ""

        # Pre-fetch TickTick focus data
        focus_data: dict = {"available": False, "total_minutes": 0, "daily": [], "by_tag": {}, "by_project": {}, "by_task": {}}
        try:
            from ai_secretary.ticktick import get_focus_data
            focus_data = get_focus_data(start_date=focus_start, end_date=focus_end, force_refresh=True) if focus_start else get_focus_data(days=7, force_refresh=True)
        except Exception as exc:
            import sys
            print(f"Warning: Could not fetch focus data: {exc}", file=sys.stderr)

        # Build comprehensive context
        parts: list[str] = []

        # --- Project data with changes ---
        parts.append("=== PROJECTS ===")
        for d in projects_data:
            if d.get("error"):
                parts.append(f"- {d['name']}: ERROR reading project")
                continue
            line = f"- {d['name']}: phase={d['phase']}"
            if d["deadline_days"] is not None:
                line += f", deadline={d['deadline_days']}d ({d['target']})"
            # Phase meanings
            phase_meanings = {
                "Under Review": "Paper SUBMITTED, waiting for reviewer feedback",
                "Revising": "Revising paper based on reviewer feedback",
                "Writing": "Writing the paper draft",
                "Experimenting": "Running experiments",
                "Implementing": "Implementing the method",
                "Formulating": "Formulating the research idea",
                "Exploring": "Early exploration stage",
                "Paused": "Work paused",
                "Done": "Project completed",
            }
            if d["phase"] in phase_meanings:
                line += f" [{phase_meanings[d['phase']]}]"
            if d["context_stale"]:
                line += ", CONTEXT_STALE"
            if d["open_questions"] > 0:
                line += f", open_questions={d['open_questions']}"
            parts.append(line)

            # Project changes this week
            pchanges = project_changes.get(d["name"])
            if pchanges:
                if pchanges["activity_areas"]:
                    parts.append(f"  Activity areas: {', '.join(pchanges['activity_areas'])}")
                if pchanges["new_files"]:
                    parts.append(f"  New files: {', '.join(pchanges['new_files'][:10])}")
                if pchanges["modified_files"]:
                    parts.append(f"  Modified: {', '.join(pchanges['modified_files'][:10])}")
                for entry in pchanges["progression_entries"][:3]:
                    parts.append(f"  Progression [{entry['name']}]: {entry['content'][:200]}")
            else:
                parts.append("  No file activity this week")

        # --- TickTick tasks ---
        parts.append("\n=== TICKTICK TASKS ===")
        if tt.get("available"):
            parts.append(f"Completed this week: {len(tt_completed)}")
            for t in tt_completed[:10]:
                parts.append(f"  - {t['title']}")
            if tt["overdue"]:
                parts.append(
                    f"URGENT — {len(tt['overdue'])} overdue tasks:"
                )
                for t in tt["overdue"][:5]:
                    days_late = (datetime.now() - datetime.strptime(t["due_date"], "%Y-%m-%d")).days
                    parts.append(f"  - {t['title']} (due: {t['due_date']}, {days_late}d overdue)")
            deadline_open = [t for t in tt["all_tasks"] if t.get("due_date")]
            parts.append(f"Open tasks with deadlines: {len(deadline_open)}")

        # --- Vault activity ---
        parts.append("\n=== VAULT ACTIVITY ===")
        parts.append(
            f"Papers completed: {vault_activity['papers_completed']}, "
            f"Analyses: {vault_activity['analyses_run']}, "
            f"Digests: {vault_activity['digests_generated']}, "
            f"Discussions: {vault_activity['discussions']}",
        )

        # --- Focus/Pomo data ---
        if focus_data.get("available"):
            parts.append("\n=== FOCUS TIME (TickTick Pomo) ===")
            total_hours = focus_data["total_minutes"] / 60
            parts.append(f"Total focused: {total_hours:.1f} hours this week")
            if focus_data["daily"]:
                daily_strs = []
                for d in focus_data["daily"]:
                    day_str = str(d["day"])
                    dur_h = d["duration"] / 60
                    if dur_h > 0:
                        daily_strs.append(f"{day_str}: {dur_h:.1f}h")
                if daily_strs:
                    parts.append(f"Daily: {', '.join(daily_strs)}")
            if focus_data.get("by_tag"):
                tag_strs = []
                for tag, mins in sorted(focus_data["by_tag"].items(), key=lambda x: x[1], reverse=True):
                    if mins > 0 and tag not in ("HABIT_CATEGORY", "UNKNOWN_CATEGORY"):
                        tag_strs.append(f"{tag}: {mins/60:.1f}h")
                if tag_strs:
                    parts.append(f"By tag: {', '.join(tag_strs)}")
            if focus_data.get("by_project"):
                proj_strs = []
                for proj, mins in sorted(focus_data["by_project"].items(), key=lambda x: x[1], reverse=True):
                    if mins > 0 and proj not in ("HABIT_CATEGORY", "UNKNOWN_CATEGORY"):
                        proj_strs.append(f"{proj}: {mins/60:.1f}h")
                if proj_strs:
                    parts.append(f"By project: {', '.join(proj_strs)}")
            if focus_data.get("by_task"):
                task_strs = []
                for task, mins in sorted(focus_data["by_task"].items(), key=lambda x: x[1], reverse=True):
                    if mins > 0 and task not in ("UNKNOWN_CATEGORY",):
                        task_strs.append(f"{task}: {mins/60:.1f}h")
                if task_strs:
                    parts.append(f"By task: {', '.join(task_strs)}")

        # --- Calendar events ---
        if cal_events:
            parts.append("\n=== NEXT WEEK'S CALENDAR ===")
            for e in cal_events:
                date_str = e.get("start", "")[:10]
                try:
                    day_name = datetime.strptime(date_str, "%Y-%m-%d").strftime("%A")
                except (ValueError, TypeError):
                    day_name = ""
                if e["all_day"]:
                    parts.append(f"- (all day) {e['summary']} [{day_name} {date_str}]")
                else:
                    parts.append(
                        f"- {e['start_time']}-{e['end_time']} {e['summary']} "
                        f"[{day_name} {date_str}]",
                    )

        # --- Reading ---
        if reading_items:
            unchecked = [r for r in reading_items if not r.get("checked")]
            checked = [r for r in reading_items if r.get("checked")]
            parts.append(
                f"\n=== READING LIST === ({len(checked)} read, {len(unchecked)} remaining)",
            )

        # --- Reflections ---
        if reflections:
            parts.append("\n=== DAILY REFLECTIONS THIS WEEK ===")
            parts.append(reflections)

        # --- Behavioral profile (longitudinal context) ---
        try:
            from ai_secretary.analysis.activity_insights import load_behavioral_profile
            bp_text = load_behavioral_profile()
            if bp_text:
                parts.append("\n=== BEHAVIORAL PROFILE (accumulated over time) ===")
                parts.append(bp_text)
        except Exception:
            pass

        context_text = "\n".join(parts)

        system_content = (
            f"You are a research advisor for {get_user_description(cfg)} "
            f"working on AI/deep learning. "
            "You write concise, insightful weekly analysis. "
            "Use markdown formatting. Be direct and specific.\n\n"
            "IMPORTANT phase meanings:\n"
            "- 'Under Review' = paper is SUBMITTED, student is WAITING for reviewers\n"
            "- 'Revising' = addressing reviewer feedback\n"
            "- 'Writing' = drafting the paper\n"
            "- 'Experimenting' = running experiments\n\n"
            "Do NOT use tools. Just analyze the data provided.\n"
        )

        prompt = (
            "Based on the following weekly data, generate these sections. "
            "Focus/pomodoro time data is included in the DATA section if available.\n\n"
            "Generate EXACTLY these 4 markdown sections:\n\n"
            "## Productivity Analysis\n"
            "Summarize the week's productivity:\n"
            "- Total focused hours (from TickTick focus data) and daily breakdown\n"
            "- Time distribution by category/tag (from focus_by_tag)\n"
            "- Tasks completed vs overdue\n"
            "- Vault activity (papers read, analyses, discussions)\n"
            "- Overall productivity assessment (concrete, not generic)\n"
            "Keep it factual and data-driven. No bold text overuse.\n\n"
            "## Project Insights\n"
            "For EACH active project, provide meaningful feedback:\n"
            "- What actually changed this week (based on file activity and progression notes)\n"
            "- Current trajectory -- is progress appropriate for the phase?\n"
            "- What the student seems to be struggling with or stuck on\n"
            "- Concrete next step suggestion\n"
            "Do NOT obsess over paper counts or digest numbers -- focus on real research progress.\n"
            "Remember: 'Under Review' means the paper is submitted and waiting.\n\n"
            "## Notable Events Next Week\n"
            "From the calendar data, pick ONLY important or unusual events:\n"
            "- Skip routine recurring meetings (lab meetings, standups, regular classes)\n"
            "- Highlight: deadlines, one-time events, talks, reviews, visitors, conferences\n"
            "- If nothing notable, say so briefly\n"
            "List as bullet points with date and time.\n\n"
            "## Advisor's Feedback\n"
            "Write as a supportive but honest PhD advisor reviewing this week:\n"
            "- Acknowledge what went well\n"
            "- Point out concerns (missed days, overdue tasks, stalled projects)\n"
            "- Give strategic advice for prioritization\n"
            "- End with one specific, actionable recommendation\n"
            "Tone: mentor-like, direct, encouraging but not sugarcoating.\n\n"
            f"DATA:\n{context_text}"
        )

        tmp = tempfile.NamedTemporaryFile(
            mode="w", suffix=".md", prefix="weekly-ai-",
            delete=False, encoding="utf-8",
        )
        tmp.write(system_content)
        tmp.close()
        system_path = Path(tmp.name)

        try:
            response = backend.send_message(
                prompt=prompt,
                system_prompt_path=system_path,
                working_dir=Path(cfg.vault_path),
                timeout=300,
            )
            return response.content
        finally:
            system_path.unlink(missing_ok=True)

    except Exception:
        return ""


# ===================================================================
# MAIN REPORT GENERATORS
# ===================================================================


def generate_daily_report(
    cfg,
    reader,
    no_ai: bool = False,
) -> tuple[str, dict, Path]:
    """Generate the daily morning report.

    Produces an Obsidian-compatible markdown file with project status,
    deadlines, TickTick tasks, paper overview, reading list, optional
    AI insights, and suggested actions.

    Args:
        cfg: Application ``Config`` object.
        reader: ``VaultReader`` instance.
        no_ai: If True, skip Claude CLI AI insight generation.

    Returns:
        Tuple of (markdown content, summary data dict, output path).
    """
    now = datetime.now()
    today_str = now.strftime("%Y-%m-%d")
    day_long = now.strftime("%A, %B %-d, %Y")
    vault_path = Path(cfg.vault_path)

    # ── Gather all data ──
    projects_data = gather_project_data(reader, cfg)

    tt = gather_ticktick_context()

    cal_events: list[dict] = []
    try:
        from ai_secretary.calendar import (
            get_todays_events,
            format_events_for_report,
            is_available as cal_available,
        )
        if cal_available():
            cal_events = get_todays_events()
    except Exception as exc:
        import sys
        print(f"Warning: Could not fetch calendar events: {exc}", file=sys.stderr)

    reading_lines, unchecked_items = _build_reading_section(vault_path)

    # ── Build Markdown Report ──
    lines: list[str] = []

    # Frontmatter
    lines.append("---")
    lines.append(f"date: {today_str}")
    lines.append("type: daily-report")
    lines.append("tags: [ai-generated, report, daily]")
    lines.append("---")
    lines.append(f"# Daily Report -- {day_long}")
    lines.append("")

    # 1. Calendar events
    if cal_events:
        try:
            cal_section = format_events_for_report(cal_events)
            if cal_section:
                lines.append(cal_section)
        except Exception:
            pass

    # 2. Deadlines
    lines.extend(_build_deadline_section(projects_data))

    # 3. TickTick Tasks
    lines.extend(_build_ticktick_section(tt))

    # 4. Project Priorities
    lines.extend(_build_project_priorities_section(projects_data))

    # 5. Papers Overview table
    lines.extend(_build_papers_overview_table(projects_data))

    # 6. Today's Reading
    lines.extend(reading_lines)

    # Load yesterday's reflection for AI context
    reflections = _load_reflections(vault_path, "daily", now)

    # 7. AI Insights
    has_ai_insights = False
    if not no_ai:
        context_text = _build_context_for_ai(
            projects_data, tt, cal_events=cal_events,
            reflections=reflections,
        )
        ai_text = _generate_ai_insights(context_text, "daily", cfg)
        if ai_text:
            has_ai_insights = True
            lines.append("## AI Insights")
            lines.append(ai_text)
            lines.append("")

    # 8. Suggested Actions (always shown as fallback/complement)
    actions = _build_suggested_actions(projects_data)
    if actions:
        lines.append("## Suggested Actions")
        for action in actions:
            lines.append(f"- [ ] {action}")
        lines.append("")

    # 9. Reflection (user fills manually)
    lines.append("## Reflection")
    lines.append("> Write your end-of-day reflection here. This will be used as context for tomorrow's report.")
    lines.append("")
    lines.append("")

    report_content = "\n".join(lines)

    # Write to vault
    report_dir = vault_path / "1. Report" / "1.Daily"
    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / f"{today_str}.md"
    # AI insights sections in reports often embed [[links]] to projects
    # and papers — validate before writing.
    from ai_secretary.vault.wikilinks import write_vault_md
    write_vault_md(report_path, report_content)

    # Summary data
    phase_counts: dict[str, int] = {}
    for d in projects_data:
        if not d.get("error"):
            phase_counts[d["phase"]] = phase_counts.get(d["phase"], 0) + 1

    deadline_count = len(
        [d for d in projects_data if d["deadline_days"] is not None],
    )

    tt_stats = {}
    if tt["available"]:
        tt_stats = {
            "overdue": len(tt["overdue"]),
            "due_today": len(tt["due_today"]),
            "high_priority": len(tt["high_priority"]),
            "total_open": len(tt["all_tasks"]),
        }

    # Build terminal-friendly summaries
    phase_summary = ", ".join(
        f"{v} {k}"
        for k, v in sorted(phase_counts.items(), key=lambda x: _PHASE_ORDER.get(x[0], 5))
    )

    deadline_projects = [
        d for d in projects_data
        if d["deadline_days"] is not None and not d.get("error")
    ]
    deadline_parts = []
    for d in deadline_projects[:3]:
        deadline_parts.append(
            f"{d['target']} {d['deadline_days']}d ({d['name'][:12]})",
        )
    deadline_summary = ", ".join(deadline_parts) if deadline_parts else "None"

    summary_data = {
        "deadline_count": deadline_count,
        "deadline_summary": deadline_summary,
        "project_count": len(projects_data),
        "phase_counts": phase_counts,
        "phase_summary": phase_summary,
        "action_count": len(actions),
        "reading_count": len(unchecked_items),
        "ticktick_available": tt["available"],
        "ticktick_stats": tt_stats,
        "has_ai_insights": has_ai_insights,
        "cal_events": cal_events,
    }

    # Compile yesterday's activity log to vault (Gemma-enriched Obsidian note)
    try:
        from ai_secretary.activity import compile_daily_log
        yesterday = (now - timedelta(days=1)).strftime("%Y-%m-%d")
        compile_daily_log(yesterday, cfg=cfg)
    except Exception:
        pass

    return report_content, summary_data, report_path


# ---------------------------------------------------------------------------
# Weekly report
# ---------------------------------------------------------------------------


def generate_weekly_report(
    cfg,
    reader,
    no_ai: bool = False,
) -> tuple[str, dict, Path]:
    """Generate a weekly research report.

    Produces an Obsidian-compatible markdown file with restructured TickTick
    summary, AI-powered productivity analysis, project insights, notable
    calendar events, and advisor's feedback.
    """
    now = datetime.now()
    today_str = now.strftime("%Y-%m-%d")
    week_num = now.isocalendar()[1]
    vault_path = Path(cfg.vault_path)

    # Date range for the week (Monday 00:00 to Sunday 23:59)
    week_start = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=now.weekday())
    week_end = week_start + timedelta(days=6, hours=23, minutes=59, seconds=59)
    date_range = (
        f"{week_start.strftime('%b %d')} - {week_end.strftime('%b %d, %Y')}"
    )
    week_start_str = week_start.strftime("%Y-%m-%d")
    week_start_yyyymmdd = week_start.strftime("%Y%m%d")
    week_end_yyyymmdd = (week_start + timedelta(days=6)).strftime("%Y%m%d")

    # ── Gather all data ──
    projects_data = gather_project_data(reader, cfg)
    project_names = [d["name"] for d in projects_data if not d.get("error")]

    vault_activity = gather_vault_activity(vault_path, project_names, cutoff=week_start)
    tt = gather_ticktick_context(deadline_only=False, horizon_days=None)  # Include ALL tasks for weekly
    week_end_str = (week_start + timedelta(days=6)).strftime("%Y-%m-%d")
    tt_completed = _gather_ticktick_completed(cutoff_str=week_start_str, end_str=week_end_str)

    # Project changes (this week: Monday to now)
    project_changes = _gather_project_changes(vault_path, project_names, cutoff=week_start)

    # Reading progress
    try:
        from ai_secretary.interests import get_current_reading_list
        _, reading_items = get_current_reading_list(vault_path)
    except Exception:
        reading_items = []

    # Calendar - next 7 days
    upcoming_events: list[dict] = []
    try:
        from ai_secretary.calendar import (
            get_upcoming_events,
            is_available as cal_available,
        )
        if cal_available():
            upcoming_events = get_upcoming_events(7)
    except Exception:
        pass

    # Load daily reflections from the week for AI context
    reflections = _load_reflections(vault_path, "weekly", now)

    # ── Build Markdown Report ──
    lines: list[str] = []

    # Frontmatter
    meta = {
        "date": today_str,
        "type": "weekly-report",
        "week": week_num,
        "tags": ["ai-generated", "report", "weekly"],
    }
    lines.append("---")
    lines.append(
        yaml.dump(meta, default_flow_style=False, sort_keys=False).strip(),
    )
    lines.append("---")
    lines.append(f"# Weekly Report -- Week {week_num} ({date_range})")
    lines.append("")

    # 1. Focus Distribution (detailed tables — always shown)
    focus_data_for_display: dict = {"available": False, "total_minutes": 0, "daily": [], "by_tag": {}, "by_project": {}, "by_task": {}}
    try:
        from ai_secretary.ticktick import get_focus_data as _get_focus
        focus_data_for_display = _get_focus(start_date=week_start_yyyymmdd, end_date=week_end_yyyymmdd, force_refresh=True)
    except Exception as exc:
        import sys
        print(f"Warning: Could not fetch weekly focus data: {exc}", file=sys.stderr)
    lines.extend(_build_focus_distribution_section(focus_data_for_display, period="week"))

    # 2. TickTick Summary (restructured: deadline/open/completed)
    lines.extend(_build_weekly_ticktick_section(tt, tt_completed))

    # 3. AI Sections (Productivity, Project Insights, Notable Events, Advisor's Feedback)
    has_ai_insights = False
    if not no_ai:
        ai_text = _generate_weekly_ai_sections(
            projects_data=projects_data,
            tt=tt,
            tt_completed=tt_completed,
            project_changes=project_changes,
            cal_events=upcoming_events,
            vault_activity=vault_activity,
            reading_items=reading_items,
            reflections=reflections,
            cfg=cfg,
            focus_start=week_start_yyyymmdd,
            focus_end=week_end_yyyymmdd,
        )
        if ai_text:
            has_ai_insights = True
            lines.append(ai_text)
            lines.append("")

    # 4. Suggested Actions (fallback complement)
    actions = _build_suggested_actions(projects_data)
    if actions:
        lines.append("## Action Items")
        for action in actions:
            lines.append(f"- [ ] {action}")
        lines.append("")

    # 5. Behavioral Insights (from activity logs, uses local LLM)
    if not no_ai:
        try:
            from ai_secretary.analysis.activity_insights import generate_weekly_insights
            behavior_text = generate_weekly_insights(
                cfg, end_date=now.strftime("%Y-%m-%d"),
            )
            if behavior_text:
                lines.append("## Behavioral Insights")
                lines.append(behavior_text)
                lines.append("")
        except Exception:
            pass

    # 6. Reflection
    lines.append("## Reflection")
    lines.append("> Write your end-of-week reflection here. This will be used as context for next week's report.")
    lines.append("")
    lines.append("")

    report_content = "\n".join(lines)

    # Write to vault
    report_dir = vault_path / "1. Report" / "2.Weekly"
    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / f"{now.strftime('%Y')}-W{week_num:02d}.md"
    from ai_secretary.vault.wikilinks import write_vault_md
    write_vault_md(report_path, report_content)

    # Refresh Project Maturity table in research_status.md (deterministic, no LLM)
    try:
        from ai_secretary.profile_refresh import refresh_project_maturity
        refresh_project_maturity(cfg)
    except Exception:
        pass

    # Update behavioral profile (incremental, 7-day window)
    if not no_ai:
        try:
            from ai_secretary.analysis.activity_insights import update_behavioral_profile
            update_behavioral_profile(cfg, days=7)
        except Exception:
            pass

    # Update interest profile (incremental, 14-day window)
    if not no_ai:
        try:
            from ai_secretary.interests import update_interest_profile, load_interest_profile
            from ai_secretary.chat.backend import create_backend
            if load_interest_profile():
                _backend = create_backend("claude", cfg)
                if _backend.is_available():
                    from ai_secretary.vault.reader import VaultReader
                    _reader = VaultReader(vault_path)
                    _project_names = [n for n in _reader.discover_projects()
                                      if n.lower() not in {"idea", "99. archive"}]
                    _project_keywords = {}
                    for pname, pcfg in cfg.projects.items():
                        if pcfg.archived:
                            continue
                        _project_keywords[pname] = pcfg.main_keywords + pcfg.extra_keywords
                    update_interest_profile(
                        vault_path, _project_names, _project_keywords, _backend, vault_path,
                    )
        except Exception:
            pass

    # Summary data
    phase_counts: dict[str, int] = {}
    for d in projects_data:
        if not d.get("error"):
            phase_counts[d["phase"]] = phase_counts.get(d["phase"], 0) + 1

    checked_count = sum(1 for r in reading_items if r.get("checked"))
    unchecked_count = sum(1 for r in reading_items if not r.get("checked"))

    summary_data = {
        "week_num": week_num,
        "date_range": date_range,
        "project_count": len(projects_data),
        "phase_counts": phase_counts,
        "vault_activity": vault_activity,
        "ticktick_available": tt.get("available", False),
        "tasks_completed": len(tt_completed),
        "tasks_open": len(tt.get("all_tasks", [])),
        "reading_checked": checked_count,
        "reading_total": checked_count + unchecked_count,
        "action_count": len(actions),
        "has_ai_insights": has_ai_insights,
    }

    return report_content, summary_data, report_path


# ---------------------------------------------------------------------------
# Monthly report
# ---------------------------------------------------------------------------


def _generate_monthly_ai_sections(
    projects_data: list[dict],
    tt: dict,
    tt_completed: list[dict],
    project_changes: dict[str, dict],
    vault_activity: dict,
    focus_data: dict,
    reading_digest: dict,
    cfg,
    reflections: str = "",
) -> str:
    """Generate comprehensive monthly AI sections using a CLI backend.

    Returns markdown with: Research Progress, Productivity Trends,
    Strategic Assessment, Advisor's Feedback, Goals for Next Month.
    """
    try:
        from ai_secretary.chat.backend import create_backend

        report_backend = getattr(cfg.chat, "report_backend", "claude") if hasattr(cfg, "chat") else "claude"
        backend = create_backend(report_backend, cfg)
        if not backend.is_available():
            return ""

        parts: list[str] = []

        # Projects with changes
        parts.append("=== PROJECTS ===")
        phase_meanings = {
            "Under Review": "Paper SUBMITTED, waiting for reviewer feedback",
            "Revising": "Revising paper based on reviewer feedback",
            "Writing": "Writing the paper draft",
            "Experimenting": "Running experiments",
            "Implementing": "Implementing the method",
            "Formulating": "Formulating the research idea",
            "Exploring": "Early exploration stage",
            "Paused": "Work paused",
            "Done": "Project completed",
        }
        for d in projects_data:
            if d.get("error"):
                parts.append(f"- {d['name']}: ERROR")
                continue
            line = f"- {d['name']}: phase={d['phase']}"
            if d["phase"] in phase_meanings:
                line += f" [{phase_meanings[d['phase']]}]"
            if d["deadline_days"] is not None:
                line += f", deadline={d['deadline_days']}d ({d['target']})"
            if d["context_stale"]:
                line += ", CONTEXT_STALE"
            if d["open_questions"] > 0:
                line += f", open_questions={d['open_questions']}"
            parts.append(line)

            pchanges = project_changes.get(d["name"])
            if pchanges:
                if pchanges["activity_areas"]:
                    parts.append(f"  Activity areas: {', '.join(pchanges['activity_areas'])}")
                if pchanges["new_files"]:
                    parts.append(f"  New files ({len(pchanges['new_files'])}): {', '.join(pchanges['new_files'][:10])}")
                if pchanges["modified_files"]:
                    parts.append(f"  Modified ({len(pchanges['modified_files'])}): {', '.join(pchanges['modified_files'][:10])}")
                for entry in pchanges["progression_entries"][:5]:
                    parts.append(f"  Progression [{entry['name']}]: {entry['content'][:200]}")
            else:
                parts.append("  No file activity this month")

        # TickTick
        parts.append("\n=== TICKTICK ===")
        if tt.get("available"):
            parts.append(f"Completed (30d): {len(tt_completed)}")
            for t in tt_completed[:15]:
                parts.append(f"  - {t['title']}")
            if tt["overdue"]:
                parts.append(
                    f"URGENT — {len(tt['overdue'])} overdue tasks: "
                    f"{', '.join(t['title'] for t in tt['overdue'][:5])}"
                )
            deadline_open = [t for t in tt["all_tasks"] if t.get("due_date")]
            parts.append(f"Open tasks with deadlines: {len(deadline_open)}")

        # Vault activity
        parts.append("\n=== VAULT ACTIVITY (30 days) ===")
        parts.append(
            f"Papers completed: {vault_activity['papers_completed']}, "
            f"Analyses: {vault_activity['analyses_run']}, "
            f"Digests: {vault_activity['digests_generated']}, "
            f"Discussions: {vault_activity['discussions']}",
        )

        # Focus data
        if focus_data.get("available"):
            parts.append("\n=== FOCUS TIME (30 days) ===")
            total_hours = focus_data["total_minutes"] / 60
            parts.append(f"Total focused: {total_hours:.1f} hours")
            if focus_data["daily"]:
                # Group by week for monthly view
                active_days = sum(1 for d in focus_data["daily"] if d["duration"] > 0)
                total_days = len(focus_data["daily"])
                avg_per_active_day = (total_hours / active_days) if active_days > 0 else 0
                parts.append(f"Active days: {active_days}/{total_days} ({avg_per_active_day:.1f}h avg on active days)")
            if focus_data.get("by_tag"):
                tag_strs = []
                for tag, mins in sorted(focus_data["by_tag"].items(), key=lambda x: x[1], reverse=True):
                    if mins > 0 and tag not in ("HABIT_CATEGORY", "UNKNOWN_CATEGORY"):
                        tag_strs.append(f"{tag}: {mins/60:.1f}h")
                if tag_strs:
                    parts.append(f"By tag: {', '.join(tag_strs)}")
            if focus_data.get("by_project"):
                proj_strs = []
                for proj, mins in sorted(focus_data["by_project"].items(), key=lambda x: x[1], reverse=True):
                    if mins > 0 and proj not in ("HABIT_CATEGORY", "UNKNOWN_CATEGORY"):
                        proj_strs.append(f"{proj}: {mins/60:.1f}h")
                if proj_strs:
                    parts.append(f"By project: {', '.join(proj_strs)}")
            if focus_data.get("by_task"):
                task_strs = []
                for task, mins in sorted(focus_data["by_task"].items(), key=lambda x: x[1], reverse=True):
                    if mins > 0 and task not in ("UNKNOWN_CATEGORY",):
                        task_strs.append(f"{task}: {mins/60:.1f}h")
                if task_strs:
                    parts.append(f"By task: {', '.join(task_strs)}")

        # Reading
        if reading_digest["total_items"] > 0:
            parts.append(f"\n=== READING === ({reading_digest['checked']}/{reading_digest['total_items']} completed, {reading_digest['completion_pct']:.0f}%)")

        # Reflections (weekly + daily from this month)
        if reflections:
            parts.append("\n=== REFLECTIONS THIS MONTH ===")
            parts.append(reflections)

        # --- Behavioral profile (longitudinal context) ---
        try:
            from ai_secretary.analysis.activity_insights import load_behavioral_profile
            bp_text = load_behavioral_profile()
            if bp_text:
                parts.append("\n=== BEHAVIORAL PROFILE (accumulated over time) ===")
                parts.append(bp_text)
        except Exception:
            pass

        context_text = "\n".join(parts)

        system_content = (
            f"You are a senior research advisor for {get_user_description(cfg)} "
            f"working on AI/deep learning. "
            "You write insightful monthly analysis with strategic depth. "
            "Use markdown formatting. Be direct, specific, and constructive.\n\n"
            "IMPORTANT phase meanings:\n"
            "- 'Under Review' = paper is SUBMITTED, student is WAITING for reviewers\n"
            "- 'Revising' = addressing reviewer feedback\n"
            "- 'Writing' = drafting the paper\n"
            "- 'Experimenting' = running experiments\n\n"
            "Do NOT use tools. Just analyze the data provided.\n"
        )

        prompt = (
            "Based on the following monthly data, generate EXACTLY these 5 sections:\n\n"
            "## Research Progress\n"
            "For each active project:\n"
            "- What happened this month (based on file changes, progression notes)\n"
            "- Whether the pace is appropriate for the current phase\n"
            "- Key milestones hit or missed\n"
            "Remember: 'Under Review' means paper submitted and waiting.\n"
            "Do NOT focus on paper/digest counts -- focus on actual research progress.\n\n"
            "## Productivity Trends\n"
            "Analyze the focus time data:\n"
            "- Total hours and how they compare to a healthy PhD workload\n"
            "- Distribution across projects/tags -- is time allocation aligned with priorities?\n"
            "- Active days vs inactive days -- any concerning patterns?\n"
            "- Task completion rate and overdue situation\n\n"
            "## Strategic Assessment\n"
            "Big-picture view:\n"
            "- What's working well (momentum, consistency, progress)\n"
            "- What's at risk (stalled projects, approaching deadlines, neglected areas)\n"
            "- Time allocation vs priority alignment\n"
            "- Specific bottlenecks or concerns\n\n"
            "## Advisor's Feedback\n"
            "Write as a supportive but honest PhD advisor doing a monthly check-in:\n"
            "- Overall assessment of the month\n"
            "- Specific praise for what went well\n"
            "- Frank concerns about pace, focus, or direction\n"
            "- Reference specific weekly/daily reflections if available -- what themes emerge?\n"
            "- One key strategic recommendation for next month\n"
            "Tone: experienced mentor, direct, caring but not sugarcoating.\n\n"
            "## Goals for Next Month\n"
            "Generate 5-8 specific, actionable goals:\n"
            "- Tied to specific projects and deadlines\n"
            "- Realistic given the current pace and available time\n"
            "- Format as checkbox items: - [ ] Goal description (Project Name)\n"
            "- Prioritize by urgency and impact\n\n"
            f"DATA:\n{context_text}"
        )

        tmp = tempfile.NamedTemporaryFile(
            mode="w", suffix=".md", prefix="monthly-ai-",
            delete=False, encoding="utf-8",
        )
        tmp.write(system_content)
        tmp.close()
        system_path = Path(tmp.name)

        try:
            response = backend.send_message(
                prompt=prompt,
                system_prompt_path=system_path,
                working_dir=Path(cfg.vault_path),
                timeout=300,
            )
            return response.content
        finally:
            system_path.unlink(missing_ok=True)

    except Exception:
        return ""


def generate_monthly_report(
    cfg,
    reader,
    no_ai: bool = False,
) -> tuple[str, dict, Path]:
    """Generate a monthly research report.

    Provides productivity overview, focus time analysis, AI-powered
    project insights, strategic assessment, and advisor's feedback.
    """
    now = datetime.now()
    today_str = now.strftime("%Y-%m-%d")
    month_name = now.strftime("%B")
    year = now.year
    month_str = now.strftime("%Y-%m")
    vault_path = Path(cfg.vault_path)

    # ── Gather all data ──
    projects_data = gather_project_data(reader, cfg)
    project_names = [d["name"] for d in projects_data if not d.get("error")]

    # Compute month boundaries (1st to last day)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    # Last day of month
    if now.month == 12:
        next_month_start = now.replace(year=now.year + 1, month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
    else:
        next_month_start = now.replace(month=now.month + 1, day=1, hour=0, minute=0, second=0, microsecond=0)
    month_end = next_month_start - timedelta(seconds=1)
    month_start_str = month_start.strftime("%Y-%m-%d")
    month_start_yyyymmdd = month_start.strftime("%Y%m%d")
    month_end_yyyymmdd = month_end.strftime("%Y%m%d")

    vault_activity = gather_vault_activity(vault_path, project_names, cutoff=month_start)
    tt = gather_ticktick_context(deadline_only=False, horizon_days=None)
    month_end_str = month_end.strftime("%Y-%m-%d")
    tt_completed = _gather_ticktick_completed(cutoff_str=month_start_str, end_str=month_end_str)

    # Project changes (this month)
    project_changes = _gather_project_changes(vault_path, project_names, cutoff=month_start)

    # Focus data (this month)
    focus_data: dict = {"available": False, "total_minutes": 0, "daily": [], "by_tag": {}, "by_project": {}, "by_task": {}}
    try:
        from ai_secretary.ticktick import get_focus_data
        focus_data = get_focus_data(start_date=month_start_yyyymmdd, end_date=month_end_yyyymmdd, force_refresh=True)
    except Exception as exc:
        import traceback
        traceback.print_exc()

    # Reading digest
    reading_digest = _scan_monthly_reading(vault_path, now)

    # Load weekly + daily reflections from this month for AI context
    reflections = _load_reflections(vault_path, "monthly", now)

    # ── Build Markdown Report ──
    lines: list[str] = []

    # Frontmatter
    meta = {
        "date": today_str,
        "type": "monthly-report",
        "month": month_str,
        "tags": ["ai-generated", "report", "monthly"],
    }
    lines.append("---")
    lines.append(
        yaml.dump(meta, default_flow_style=False, sort_keys=False).strip(),
    )
    lines.append("---")
    lines.append(f"# Monthly Report -- {month_name} {year}")
    lines.append("")

    # 1. Focus Distribution (detailed tables)
    lines.extend(_build_focus_distribution_section(focus_data, period="month"))

    # Task stats summary
    lines.append("## Task Summary")
    lines.append("")
    lines.append(f"- Completed this month: {len(tt_completed)}")
    if tt.get("available"):
        deadline_tasks = [t for t in tt["all_tasks"] if t.get("due_date")]
        open_tasks = [t for t in tt["all_tasks"] if not t.get("due_date")]
        lines.append(f"- Open: {len(deadline_tasks)} with deadlines, {len(open_tasks)} without")
        if tt["overdue"]:
            lines.append(f"- **Urgent**: {len(tt['overdue'])} overdue tasks")
            for t in tt["overdue"]:
                days_late = (datetime.now() - datetime.strptime(t["due_date"], "%Y-%m-%d")).days
                lines.append(f"  - {t['title']} ({days_late}d overdue)")
    lines.append("")

    # (No per-task TickTick listing for monthly — stats already shown above)

    # 3. AI Sections
    has_ai_insights = False
    if not no_ai:
        ai_text = _generate_monthly_ai_sections(
            projects_data=projects_data,
            tt=tt,
            tt_completed=tt_completed,
            project_changes=project_changes,
            vault_activity=vault_activity,
            focus_data=focus_data,
            reading_digest=reading_digest,
            cfg=cfg,
            reflections=reflections,
        )
        if ai_text:
            has_ai_insights = True
            lines.append(ai_text)
            lines.append("")

    # 4. Fallback goals (if AI didn't generate)
    if not has_ai_insights:
        goals = _generate_monthly_goals(projects_data, vault_activity)
        if goals:
            lines.append("## Goals for Next Month")
            for goal in goals:
                lines.append(f"- [ ] {goal}")
            lines.append("")

    # 5. Research Growth (from activity logs, uses local LLM)
    if not no_ai:
        try:
            from ai_secretary.analysis.activity_insights import generate_monthly_insights
            growth_text = generate_monthly_insights(
                cfg, end_date=now.strftime("%Y-%m-%d"),
            )
            if growth_text:
                lines.append("## Research Growth")
                lines.append(growth_text)
                lines.append("")
        except Exception:
            pass

    # 6. Reflection
    lines.append("## Reflection")
    lines.append("> Write your end-of-month reflection here.")
    lines.append("")
    lines.append("")

    report_content = "\n".join(lines)

    # Write to vault
    report_dir = vault_path / "1. Report" / "3.Monthly"
    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / f"{month_str}.md"
    from ai_secretary.vault.wikilinks import write_vault_md
    write_vault_md(report_path, report_content)

    # Deep rebuild of behavioral profile (30-day window, Claude CLI)
    if not no_ai:
        try:
            from ai_secretary.analysis.activity_insights import generate_behavioral_profile
            generate_behavioral_profile(cfg, days=30)
        except Exception:
            pass

    # Update interest profile (incremental, 14-day window)
    if not no_ai:
        try:
            from ai_secretary.interests import update_interest_profile, load_interest_profile
            from ai_secretary.chat.backend import create_backend
            if load_interest_profile():
                _backend = create_backend("claude", cfg)
                if _backend.is_available():
                    from ai_secretary.vault.reader import VaultReader
                    _reader = VaultReader(vault_path)
                    _project_names = [n for n in _reader.discover_projects()
                                      if n.lower() not in {"idea", "99. archive"}]
                    _project_keywords = {}
                    for pname, pcfg in cfg.projects.items():
                        if pcfg.archived:
                            continue
                        _project_keywords[pname] = pcfg.main_keywords + pcfg.extra_keywords
                    update_interest_profile(
                        vault_path, _project_names, _project_keywords, _backend, vault_path,
                    )
        except Exception:
            pass

    # Summary data
    phase_counts: dict[str, int] = {}
    for d in projects_data:
        if not d.get("error"):
            phase_counts[d["phase"]] = phase_counts.get(d["phase"], 0) + 1

    summary_data = {
        "month": month_str,
        "month_name": f"{month_name} {year}",
        "project_count": len(projects_data),
        "phase_counts": phase_counts,
        "vault_activity": vault_activity,
        "ticktick_available": tt.get("available", False),
        "tasks_completed": len(tt_completed),
        "focus_hours": focus_data["total_minutes"] / 60 if focus_data.get("available") else 0,
        "reading_digest": reading_digest,
        "has_ai_insights": has_ai_insights,
    }

    return report_content, summary_data, report_path


def _scan_monthly_reading(vault_path: Path, now: datetime) -> dict:
    """Scan all weekly reading lists from the current month.

    Returns:
        Dict with ``total_items``, ``checked``, ``unchecked``,
        ``completion_pct``, ``lists_found``.
    """
    import re

    reading_dir = vault_path / "1. Report" / "Reading_List"
    if not reading_dir.exists():
        return {
            "total_items": 0,
            "checked": 0,
            "unchecked": 0,
            "completion_pct": 0.0,
            "lists_found": 0,
        }

    month_prefix = now.strftime("%Y")
    files = sorted(reading_dir.glob(f"{month_prefix}-W*.md"))

    # Filter to current month by checking if the week falls in this month
    month_files: list[Path] = []
    for f in files:
        # Parse week number from filename like 2026-W12.md
        match = re.search(r"W(\d+)", f.stem)
        if match:
            week_num = int(match.group(1))
            # Check if this week belongs to the current month
            # A week belongs to the month if its Thursday falls in the month
            # Correctly compute ISO week start using fromisocalendar
            week_start = datetime.fromisocalendar(now.year, week_num, 1)
            week_thursday = week_start + timedelta(days=3)
            if week_thursday.month == now.month:
                month_files.append(f)

    total_items = 0
    checked = 0
    unchecked = 0

    for f in month_files:
        try:
            content = f.read_text(encoding="utf-8")
            for line in content.splitlines():
                if "- [x]" in line:
                    checked += 1
                    total_items += 1
                elif "- [ ]" in line:
                    unchecked += 1
                    total_items += 1
        except OSError:
            continue

    completion_pct = (checked / total_items * 100) if total_items > 0 else 0.0

    return {
        "total_items": total_items,
        "checked": checked,
        "unchecked": unchecked,
        "completion_pct": completion_pct,
        "lists_found": len(month_files),
    }


def _generate_monthly_goals(
    projects_data: list[dict],
    vault_activity: dict,
) -> list[str]:
    """Auto-generate goal suggestions based on project state.

    Produces concrete, actionable goals derived from deadlines,
    project phases, and recent activity.
    """
    goals: list[str] = []

    valid = [d for d in projects_data if not d.get("error")]

    # Deadline-driven goals
    for d in valid:
        dd = d["deadline_days"]
        if dd is not None and 0 < dd <= 60:
            phase = d["phase"]
            if phase in ("Formulating", "Exploring"):
                goals.append(
                    f"Advance {d['name']} to implementation phase "
                    f"({d['target']} in {dd}d)",
                )
            elif phase in ("Implementing", "Experimenting"):
                goals.append(
                    f"Complete experiments for {d['name']} "
                    f"({d['target']} in {dd}d)",
                )
            elif phase == "Writing":
                goals.append(
                    f"Finalize draft for {d['name']} "
                    f"({d['target']} in {dd}d)",
                )

    # Activity-driven goals
    to_read_total = sum(
        d["paper_counts"]["to read"] for d in valid
    )
    if to_read_total > 10:
        goals.append(
            f"Clear paper backlog: {to_read_total} papers queued to read",
        )

    stale = [d["name"] for d in valid if d["context_stale"]]
    if stale:
        goals.append(
            f"Update AI context for: {', '.join(stale[:3])}",
        )

    # Velocity targets
    if vault_activity["papers_completed"] < 4:
        goals.append(
            "Increase reading pace to at least 1 paper/week",
        )

    return goals


# ===================================================================
# SYNC FUNCTIONS
# ===================================================================


def sync_ticktick_to_vault(vault_path: Path) -> dict:
    """Sync completed TickTick reading tasks back to the vault reading list.

    Finds TickTick tasks tagged "Reading" that were completed in the last
    14 days and checks off matching items (``- [ ]`` -> ``- [x]``) in the
    latest reading list file.

    Args:
        vault_path: Root path of the Obsidian vault.

    Returns:
        Dict with ``checked_off``, ``no_match``, ``already_checked`` counts.
    """
    stats = {"checked_off": 0, "no_match": 0, "already_checked": 0}

    try:
        from ai_secretary.ticktick import is_configured, get_completed_tasks

        if not is_configured():
            return stats

        # Get completed tasks from last 14 days, filter for "Reading" tag
        completed = get_completed_tasks(days=14)
        reading_completed = [
            t for t in completed
            if any(
                tag.lower() == "reading"
                for tag in (t.get("tags") or [])
            )
        ]

        if not reading_completed:
            return stats

        # Find the latest reading list file
        reading_dir = vault_path / "1. Report" / "Reading_List"
        if not reading_dir.exists():
            return stats

        md_files = sorted(
            [f for f in reading_dir.iterdir() if f.suffix == ".md"],
            key=lambda f: f.name,
            reverse=True,
        )
        if not md_files:
            return stats

        reading_file = md_files[0]
        try:
            content = reading_file.read_text(encoding="utf-8")
        except OSError:
            return stats

        lines = content.split("\n")
        modified = False

        for task in reading_completed:
            title = (task.get("title") or "").strip()
            if not title:
                continue
            title_lower = title.lower()

            matched = False
            for i, line in enumerate(lines):
                stripped = line.strip()
                if stripped.startswith("- [x]"):
                    # Already checked — see if it matches
                    line_text = stripped[5:].strip().lower()
                    if title_lower in line_text or line_text in title_lower:
                        stats["already_checked"] += 1
                        matched = True
                        break
                elif stripped.startswith("- [ ]"):
                    line_text = stripped[5:].strip().lower()
                    if title_lower in line_text or line_text in title_lower:
                        # Replace unchecked with checked, preserving indentation
                        lines[i] = line.replace("- [ ]", "- [x]", 1)
                        stats["checked_off"] += 1
                        modified = True
                        matched = True
                        break

            if not matched:
                stats["no_match"] += 1

        if modified:
            reading_file.write_text("\n".join(lines), encoding="utf-8")

    except Exception:
        pass

    return stats


def sync_reading_to_ticktick(vault_path: Path) -> dict:
    """Sync unchecked reading list items to TickTick.

    Creates TickTick tasks for each unchecked paper in the current
    weekly reading list, skipping items that already exist.

    Args:
        vault_path: Root path of the Obsidian vault.

    Returns:
        Dict with ``created``, ``skipped``, ``already_exists`` counts.
    """
    stats = {"created": 0, "skipped": 0, "already_exists": 0}

    try:
        from ai_secretary.interests import get_current_reading_list
        from ai_secretary.ticktick import (
            is_configured,
            get_tasks_by_tag,
            create_task,
        )

        if not is_configured():
            return stats

        _, reading_items = get_current_reading_list(vault_path)
        unchecked = [item for item in reading_items if not item["checked"]]

        if not unchecked:
            return stats

        # Get existing TickTick reading tasks to check for duplicates
        existing_tasks = get_tasks_by_tag("Reading")
        existing_titles: set[str] = set()
        for t in existing_tasks:
            existing_titles.add(t["title"].lower())
            # Also check subtask items
            for item in t.get("items", []):
                if isinstance(item, str):
                    existing_titles.add(item.lower())

        for item in unchecked:
            title = item["title"]
            if title.lower() in existing_titles:
                stats["already_exists"] += 1
            else:
                category = item.get("category", "")
                tags = ["Reading"] + ([category] if category else [])
                task = create_task(
                    title=title,
                    tags=tags,
                    content=f"From reading list — {category}" if category else None,
                )
                if task:
                    stats["created"] += 1
                    existing_titles.add(title.lower())
                else:
                    stats["skipped"] += 1

    except Exception:
        pass

    return stats


def sync_vault_completions(
    vault_path: Path,
    project_names: list[str],
) -> dict:
    """Sync completed vault papers to TickTick.

    Scans Reference/Complete/ and Reference/*.md with status=Complete
    across all projects.  For each completed paper, checks for a
    matching TickTick task and marks it complete if found.

    Args:
        vault_path: Root path of the Obsidian vault.
        project_names: Active project names.

    Returns:
        Dict with ``completed_in_ticktick``, ``no_match``,
        ``already_done`` counts.
    """
    stats = {
        "completed_in_ticktick": 0,
        "no_match": 0,
        "already_done": 0,
    }

    try:
        from ai_secretary.ticktick import (
            is_configured,
            get_all_tasks,
            complete_task,
        )

        if not is_configured():
            return stats

        # Collect all completed paper titles from vault
        completed_titles: list[str] = []
        for pname in project_names:
            ref_dir = vault_path / "Project" / pname / "Reference"
            if not ref_dir.exists():
                continue

            # Check main Reference/*.md for status: Complete
            for f in ref_dir.glob("*.md"):
                try:
                    content = f.read_text(encoding="utf-8")
                    if not content.startswith("---"):
                        continue
                    end = content.find("---", 3)
                    if end == -1:
                        continue
                    meta = yaml.safe_load(content[3:end]) or {}
                    if meta.get("status") == "Complete":
                        completed_titles.append(f.stem)
                except (OSError, yaml.YAMLError):
                    continue

            # Check Reference/Complete/ subfolder
            complete_dir = ref_dir / "Complete"
            if complete_dir.exists():
                for f in complete_dir.glob("*.md"):
                    completed_titles.append(f.stem)

        if not completed_titles:
            return stats

        # Get all TickTick tasks (active only — completed ones are "already_done")
        all_tasks = get_all_tasks(include_completed=True)

        # Build lookup: lowercase title -> task dict (with id + projectId + status)
        task_lookup: dict[str, dict] = {}
        for t in all_tasks:
            title_key = (t.get("title") or "").lower()
            if title_key:
                task_lookup[title_key] = t

        from ai_secretary.interests import _normalize_paper_title

        for title in completed_titles:
            normalized = _normalize_paper_title(title).lower()
            # Try exact and fuzzy matching against TickTick tasks
            matched_task = None
            for tt_title, task_info in task_lookup.items():
                paper_words = set(normalized.split()) - {
                    "the", "a", "an", "of", "for", "in",
                    "on", "and", "with", "to", "from", "by",
                }
                tt_words = set(tt_title.split()) - {
                    "the", "a", "an", "of", "for", "in",
                    "on", "and", "with", "to", "from", "by",
                }
                if (
                    len(paper_words) >= 3
                    and len(paper_words & tt_words) >= 3
                ):
                    matched_task = task_info
                    break

            if matched_task is None:
                stats["no_match"] += 1
            elif matched_task.get("status", 0) == 2:
                # Already completed in TickTick
                stats["already_done"] += 1
            else:
                # Actually complete the task via API
                project_id = matched_task.get("projectId", "")
                task_id = matched_task.get("id", "")
                if project_id and task_id and complete_task(project_id, task_id):
                    stats["completed_in_ticktick"] += 1
                else:
                    stats["no_match"] += 1

    except Exception:
        pass

    return stats


# ---------------------------------------------------------------------------
# Backfill AI insights into existing reports
# ---------------------------------------------------------------------------


def backfill_ai_insights(
    cfg,
    reader,
    report_type: str = "daily",
    date_str: str | None = None,
) -> tuple[bool, str, Path | None]:
    """Backfill missing AI Insights into an existing report.

    Reads the report file, checks if AI Insights are present,
    and if missing, generates them using the report's own content as context.

    Args:
        cfg: Application ``Config`` object.
        reader: ``VaultReader`` instance.
        report_type: One of ``"daily"``, ``"weekly"``, or ``"monthly"``.
        date_str: Date string (``YYYY-MM-DD`` for daily, ``YYYY-WNN`` for
            weekly, ``YYYY-MM`` for monthly). Defaults to today/current.

    Returns:
        Tuple of ``(success, message, report_path)``.
    """
    vault_path = Path(cfg.vault_path)
    now = datetime.now()

    # ── Determine default date string ──
    if date_str is None:
        if report_type == "daily":
            date_str = now.strftime("%Y-%m-%d")
        elif report_type == "weekly":
            date_str = f"{now.strftime('%Y')}-W{now.isocalendar()[1]:02d}"
        elif report_type == "monthly":
            date_str = now.strftime("%Y-%m")
        else:
            return (False, f"Unknown report type: {report_type}", None)

    # ── Resolve report file path ──
    type_dirs = {
        "daily": "1.Daily",
        "weekly": "2.Weekly",
        "monthly": "3.Monthly",
    }
    subdir = type_dirs.get(report_type)
    if subdir is None:
        return (False, f"Unknown report type: {report_type}", None)

    report_path = vault_path / "1. Report" / subdir / f"{date_str}.md"

    if not report_path.exists():
        return (False, "Report file not found", None)

    content = report_path.read_text(encoding="utf-8")

    # ── Check if AI insights are already present ──
    ai_markers = {
        "daily": "## AI Insights",
        "weekly": "## Productivity Analysis",
        "monthly": "## Research Progress",
    }
    # Monthly may also use "## Strategic Assessment" as marker
    marker = ai_markers.get(report_type, "## AI Insights")
    if marker in content:
        return (False, "AI insights already present", report_path)
    if report_type == "monthly" and "## Strategic Assessment" in content:
        return (False, "AI insights already present", report_path)

    # ── Strip YAML frontmatter to get report body ──
    report_body = content
    if content.startswith("---"):
        end_idx = content.find("---", 3)
        if end_idx != -1:
            report_body = content[end_idx + 3:].strip()

    # ── Generate AI insights using report body as context ──
    ai_text = _generate_ai_insights(report_body, report_type, cfg)
    if not ai_text:
        return (False, "AI insight generation failed (Claude CLI unavailable?)", report_path)

    # ── Insert AI text into the existing report ──
    if report_type == "daily":
        ai_section = f"## AI Insights\n{ai_text}\n\n"
        inserted = False
        for insert_marker in ["## Suggested Actions", "## Reflection"]:
            if insert_marker in content:
                content = content.replace(insert_marker, f"{ai_section}{insert_marker}", 1)
                inserted = True
                break
        if not inserted:
            # Append at end if no markers found
            content = content.rstrip() + "\n\n" + ai_section

    elif report_type == "weekly":
        ai_section = f"{ai_text}\n\n"
        inserted = False
        for insert_marker in ["## Action Items", "## Reflection"]:
            if insert_marker in content:
                content = content.replace(insert_marker, f"{ai_section}{insert_marker}", 1)
                inserted = True
                break
        if not inserted:
            content = content.rstrip() + "\n\n" + ai_section

    elif report_type == "monthly":
        import re

        ai_section = f"{ai_text}\n\n"
        # Remove fallback "## Goals for Next Month" section
        content = re.sub(
            r"## Goals for Next Month\n(?:- \[[ x]\] .*\n)*\n*",
            "",
            content,
        )
        if "## Reflection" in content:
            content = content.replace("## Reflection", f"{ai_section}## Reflection", 1)
        else:
            content = content.rstrip() + "\n\n" + ai_section

    # ── Write back ──
    # The AI-insights section we just injected may contain LLM wikilinks.
    from ai_secretary.vault.wikilinks import write_vault_md
    write_vault_md(report_path, content)

    return (True, "AI insights backfilled successfully", report_path)
