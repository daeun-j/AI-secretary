"""Deterministic refresh of dynamic sections in research_status.md.

Reads each project's ``2. Project Tracker.md`` frontmatter and rewrites only
the ``## Project Maturity`` table, preserving every other section of the file.
No LLM calls — pure data retrieval.
"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from ai_secretary.config import Config, get_research_status_path
from ai_secretary.vault.reader import VaultReader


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

_SKIP_PROJECTS = {"idea", "99. archive"}

_TABLE_HEADER_RE = re.compile(r"^## Project Maturity\s*$", re.MULTILINE)
_NEXT_SECTION_RE = re.compile(r"^## ", re.MULTILINE)
_LAST_UPDATED_RE = re.compile(r"^Last updated:\s*.*$", re.MULTILINE)


def _format_target(conference: str, deadline: str) -> str:
    if not conference:
        return "—"
    if deadline:
        try:
            year = datetime.strptime(deadline, "%Y-%m-%d").year
            return f"{conference} {year}"
        except ValueError:
            pass
    return conference


def _collect_rows(cfg: Config) -> list[tuple[str, str, str, str]]:
    """Return ``(name, phase, target, deadline)`` rows sorted by phase priority."""
    reader = VaultReader(cfg.vault_path)
    rows: list[tuple[str, str, str, str]] = []
    for name in reader.discover_projects():
        if name.lower() in _SKIP_PROJECTS:
            continue
        try:
            project = reader.read_project(name)
        except Exception:
            continue
        phase = project.phase or ""
        conference = ""
        deadline = ""
        if project.deadline is not None:
            conference = project.deadline.target_conference or ""
            deadline = project.deadline.deadline or ""
        rows.append((name, phase, _format_target(conference, deadline), deadline))
    rows.sort(key=lambda r: (_PHASE_ORDER.get(r[1], 99), r[0].lower()))
    return rows


def _build_table(rows: list[tuple[str, str, str, str]]) -> str:
    header = "| Project | Phase | Target | Deadline |"
    sep = "|---------|-------|--------|----------|"
    if not rows:
        return f"{header}\n{sep}\n| _(no projects)_ | — | — | — |"
    lines = [header, sep]
    for name, phase, target, deadline in rows:
        lines.append(f"| {name} | {phase or '—'} | {target} | {deadline or '—'} |")
    return "\n".join(lines)


def refresh_project_maturity(cfg: Config) -> tuple[bool, str, Path | None]:
    """Rewrite the ``## Project Maturity`` table in ``research_status.md``.

    Preserves every other section. Also bumps the ``Last updated:`` line if
    present.

    Returns:
        ``(success, message, path)``. ``success=False`` if the file or section
        is missing.
    """
    path = get_research_status_path(cfg)
    if not path.exists():
        return False, f"research_status.md not found at {path}", None

    content = path.read_text(encoding="utf-8")
    header_match = _TABLE_HEADER_RE.search(content)
    if not header_match:
        return False, "## Project Maturity section not found", path

    section_start = header_match.end()
    next_section = _NEXT_SECTION_RE.search(content, pos=section_start)
    section_end = next_section.start() if next_section else len(content)

    rows = _collect_rows(cfg)
    today = datetime.now().strftime("%Y-%m-%d")
    new_section = (
        "\n(Auto-populated from vault Project/*/2. Project Tracker.md — "
        f"last refreshed {today})\n\n"
        + _build_table(rows)
        + "\n\n"
    )

    new_content = content[: header_match.end()] + new_section + content[section_end:]
    new_content = _LAST_UPDATED_RE.sub(
        f"Last updated: {today}", new_content, count=1,
    )

    if new_content == content:
        return True, "No changes", path

    path.write_text(new_content, encoding="utf-8")
    return True, f"Refreshed {len(rows)} projects", path
