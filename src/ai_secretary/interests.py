"""Research interest profile management.

Tracks the user's evolving research interests by analyzing their paper
annotations and completed readings. Uses Claude CLI to generate and
incrementally update an interest profile for smarter paper recommendations.
"""
from __future__ import annotations

import re
import tempfile
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import yaml

from ai_secretary.config import PROJECT_ROOT, get_user_description, get_interest_profile_path


def _get_profile_path(cfg=None) -> Path:
    """Get interest profile path from config, with fallback."""
    if cfg is not None:
        return get_interest_profile_path(cfg)
    from ai_secretary.config import load_config
    try:
        return get_interest_profile_path(load_config())
    except Exception:
        _root = Path(__file__).resolve().parent.parent.parent
        return _root / "config" / "interest_profile.md"


# Backward compat alias — code that imports INTEREST_PROFILE_PATH directly
INTEREST_PROFILE_PATH = _get_profile_path()


def scan_recent_annotations(
    vault_path: Path,
    days: int = 30,
) -> list[dict[str, str]]:
    """Scan Annotations/ for recently modified papers.

    Returns list of {"title": ..., "folder": ..., "content": ..., "modified": ...}.
    """
    annotations_dir = vault_path / "Annotations"
    if not annotations_dir.exists():
        return []

    cutoff = datetime.now() - timedelta(days=days)
    results = []

    for md_file in sorted(annotations_dir.rglob("*.md")):
        if md_file.name.startswith("."):
            continue
        try:
            mtime = datetime.fromtimestamp(md_file.stat().st_mtime)
            if mtime < cutoff:
                continue
            content = md_file.read_text(encoding="utf-8")
            # Get folder path relative to Annotations/
            rel = md_file.relative_to(annotations_dir)
            folder = str(rel.parent) if rel.parent != Path(".") else ""
            results.append({
                "title": md_file.stem,
                "folder": folder,
                "content": content[:3000],
                "modified": mtime.strftime("%Y-%m-%d"),
            })
        except OSError:
            continue

    return sorted(results, key=lambda x: x["modified"], reverse=True)


def scan_completed_papers(
    vault_path: Path,
    project_names: list[str],
    days: int = 30,
) -> list[dict[str, str]]:
    """Scan Reference/ and Reference/Complete/ for completed papers.

    Looks for papers with status: Complete in frontmatter, or papers
    in the Reference/Complete/ subfolder.
    """
    cutoff = datetime.now() - timedelta(days=days)
    results = []

    for pname in project_names:
        ref_dir = vault_path / "Project" / pname / "Reference"
        if not ref_dir.exists():
            continue

        # Check all Reference/*.md for status: Complete
        for md_file in ref_dir.glob("*.md"):
            try:
                content = md_file.read_text(encoding="utf-8")
                if not content.startswith("---"):
                    continue
                end = content.find("---", 3)
                if end == -1:
                    continue
                meta = yaml.safe_load(content[3:end]) or {}
                if meta.get("status") == "Complete":
                    mtime = datetime.fromtimestamp(md_file.stat().st_mtime)
                    if mtime >= cutoff:
                        results.append({
                            "title": md_file.stem,
                            "project": pname,
                            "content": content[:3000],
                            "modified": mtime.strftime("%Y-%m-%d"),
                            "status": "Complete",
                        })
            except (OSError, yaml.YAMLError):
                continue

        # Check Reference/Complete/ subfolder
        complete_dir = ref_dir / "Complete"
        if complete_dir.exists():
            for md_file in complete_dir.glob("*.md"):
                try:
                    mtime = datetime.fromtimestamp(md_file.stat().st_mtime)
                    if mtime >= cutoff:
                        content = md_file.read_text(encoding="utf-8")
                        results.append({
                            "title": md_file.stem,
                            "project": pname,
                            "content": content[:3000],
                            "modified": mtime.strftime("%Y-%m-%d"),
                            "status": "Complete",
                        })
                except OSError:
                    continue

    return sorted(results, key=lambda x: x["modified"], reverse=True)


def scan_skipped_papers(
    vault_path: Path,
    project_names: list[str],
) -> list[str]:
    """Scan for papers with status: Skipped (negative signal).

    Checks both Reference/ folders across projects and the Annotations/ folder.
    """
    skipped = []
    seen: set[str] = set()

    def _check_file(md_file: Path) -> None:
        try:
            content = md_file.read_text(encoding="utf-8")
            if not content.startswith("---"):
                return
            end = content.find("---", 3)
            if end == -1:
                return
            meta = yaml.safe_load(content[3:end]) or {}
            if meta.get("status") == "Skipped":
                name = md_file.stem
                if name not in seen:
                    seen.add(name)
                    skipped.append(name)
        except (OSError, yaml.YAMLError):
            pass

    # Scan Reference/ across projects
    for pname in project_names:
        ref_dir = vault_path / "Project" / pname / "Reference"
        if ref_dir.exists():
            for md_file in ref_dir.rglob("*.md"):
                _check_file(md_file)

    # Scan Annotations/
    annotations_dir = vault_path / "Annotations"
    if annotations_dir.exists():
        for md_file in annotations_dir.rglob("*.md"):
            _check_file(md_file)

    return skipped


def load_interest_profile(cfg=None) -> str:
    """Load existing interest profile from vault, or return empty string."""
    path = _get_profile_path(cfg)
    if path.exists():
        try:
            return path.read_text(encoding="utf-8")
        except OSError:
            pass
    return ""


def generate_interest_profile(
    vault_path: Path,
    project_names: list[str],
    project_keywords: dict[str, list[str]],
    backend,
    working_dir: Path,
) -> str:
    """Generate a fresh interest profile by analyzing annotations and completed papers.

    Uses Claude CLI to analyze reading patterns and generate the profile.

    Args:
        vault_path: Path to the Obsidian vault.
        project_names: List of active project names.
        project_keywords: Dict of project_name -> keywords from config.
        backend: A ChatBackend instance (Claude CLI) for generation.
        working_dir: Working directory for the backend.

    Returns:
        The generated profile text.
    """
    # Gather data
    annotations = scan_recent_annotations(vault_path, days=90)
    completed = scan_completed_papers(vault_path, project_names, days=90)
    skipped = scan_skipped_papers(vault_path, project_names)

    # Build context
    ann_text = ""
    if annotations:
        ann_text = "RECENT ANNOTATIONS (papers I read and summarized):\n\n"
        for a in annotations[:15]:  # limit to 15 most recent
            ann_text += f"### {a['title']} ({a['folder']}, {a['modified']})\n"
            ann_text += f"{a['content'][:1500]}\n\n"

    completed_text = ""
    if completed:
        completed_text = "COMPLETED PAPERS (finished reading):\n\n"
        for c in completed[:10]:
            completed_text += f"### {c['title']} ({c['project']}, {c['modified']})\n"
            completed_text += f"{c['content'][:1500]}\n\n"

    skipped_text = ""
    if skipped:
        skipped_text = f"SKIPPED PAPERS (not interested): {', '.join(skipped[:20])}\n\n"

    kw_text = "PROJECT KEYWORDS:\n"
    for pname, kws in project_keywords.items():
        if kws:
            kw_text += f"- {pname}: {', '.join(kws)}\n"

    prompt = f"""\
Analyze this researcher's reading patterns and generate a Research Interest Profile.

{kw_text}

{ann_text}

{completed_text}

{skipped_text}

Generate a Research Interest Profile in this EXACT format:

# Research Interest Profile
Last updated: {datetime.now().strftime("%Y-%m-%d")}

## Active Research Directions
(List 5-8 specific research directions based on what they actually read, not just project keywords)

## Methods I'm Drawn To
(List specific methods, architectures, loss functions, frameworks they engage with repeatedly)

## What I Care About in Papers
(What qualities make a paper interesting to this researcher? Mathematical rigor? Practical results? Novel architecture?)

## Recent Reading Patterns
(Summarize the last month's reading: which topics, any shifts in focus, emerging interests)

## Gaps I'm Looking For
(Based on their projects and reading, what's missing from the literature that they might be searching for?)

## Topics to Avoid
(Based on skipped papers and reading patterns, what topics seem less interesting)

Be specific and technical. Base everything on the actual papers they read, not assumptions.
"""

    # Write prompt context to temp file for system prompt
    system_content = (
        "You are analyzing a PhD researcher's paper reading history to build "
        "their interest profile. Be specific and grounded in the actual papers "
        "they read. Don't hallucinate interests they haven't demonstrated."
    )
    tmp = tempfile.NamedTemporaryFile(
        mode="w", suffix=".md", prefix="interest-profile-",
        delete=False, encoding="utf-8",
    )
    tmp.write(system_content)
    tmp.close()
    system_path = Path(tmp.name)

    try:
        response = backend.send_message(
            prompt=prompt,
            system_prompt_path=system_path,
            working_dir=working_dir,
        )
        profile = response.content
    finally:
        system_path.unlink(missing_ok=True)

    # Save profile directly to vault
    profile_path = _get_profile_path()
    profile_path.parent.mkdir(parents=True, exist_ok=True)
    profile_path.write_text(profile, encoding="utf-8")

    return profile


def update_interest_profile(
    vault_path: Path,
    project_names: list[str],
    project_keywords: dict[str, list[str]],
    backend,
    working_dir: Path,
    days_lookback: int = 14,
) -> str:
    """Incrementally update the interest profile based on recent reading.

    This is a GRADUAL update -- ADD new interests, BOOST confirmed ones,
    KEEP everything else, DEMOTE only after extended disengagement.
    Like a gradient update, not a parameter reset.

    Returns the updated profile text.
    """
    current_profile = load_interest_profile()
    if not current_profile:
        # No existing profile -- generate from scratch
        return generate_interest_profile(
            vault_path, project_names, project_keywords, backend, working_dir,
        )

    # Scan only recent activity
    recent_annotations = scan_recent_annotations(vault_path, days=days_lookback)
    recent_completed = scan_completed_papers(vault_path, project_names, days=days_lookback)
    recent_skipped = scan_skipped_papers(vault_path, project_names)

    if not recent_annotations and not recent_completed:
        # No new reading activity -- no update needed
        return current_profile

    # Build context of recent activity
    recent_text = "RECENT READING ACTIVITY (last 2 weeks):\n\n"
    for a in recent_annotations[:10]:
        recent_text += f"- {a['title']} ({a['folder']}, {a['modified']})\n"
        recent_text += f"  Summary excerpt: {a['content'][:500]}\n\n"
    for c in recent_completed[:5]:
        recent_text += f"- COMPLETED: {c['title']} ({c['project']}, {c['modified']})\n"
        recent_text += f"  Content excerpt: {c['content'][:500]}\n\n"

    skipped_text = ""
    if recent_skipped:
        skipped_text = f"\nRECENTLY SKIPPED: {', '.join(recent_skipped[:10])}\n"

    prompt = f"""\
Update this Research Interest Profile based on recent reading activity.

CURRENT PROFILE:
{current_profile}

{recent_text}
{skipped_text}

RULES FOR UPDATING:
- ADD: New interests demonstrated by recent reading (1-2 new items max)
- BOOST: Interests confirmed by recent reading (mention them more prominently)
- KEEP: Everything else stays the same
- DEMOTE: Only if a topic has had ZERO engagement for 4+ weeks
- DO NOT dramatically change the profile -- this is an incremental update
- Update "Last updated" date to {datetime.now().strftime("%Y-%m-%d")}
- Update "Recent Reading Patterns" section with latest activity

Output the COMPLETE updated profile in the same format.
"""

    system_content = (
        "You are incrementally updating a researcher's interest profile. "
        "Make minimal, gradual changes. This is like a gradient update -- "
        "small steps, not a reset. Preserve the structure exactly."
    )
    tmp = tempfile.NamedTemporaryFile(
        mode="w", suffix=".md", prefix="interest-update-",
        delete=False, encoding="utf-8",
    )
    tmp.write(system_content)
    tmp.close()
    system_path = Path(tmp.name)

    try:
        response = backend.send_message(
            prompt=prompt,
            system_prompt_path=system_path,
            working_dir=working_dir,
        )
        updated_profile = response.content
    finally:
        system_path.unlink(missing_ok=True)

    # Save updated profile directly to vault
    profile_path = _get_profile_path()
    profile_path.parent.mkdir(parents=True, exist_ok=True)
    profile_path.write_text(updated_profile, encoding="utf-8")
    return updated_profile


def _normalize_paper_title(filename_stem: str) -> str:
    """Normalize a vault filename to a short searchable title.

    '2024_SyncViolinist_ Music-Oriented Violin Motion...' → 'syncviolinist music-oriented violin motion'
    """
    title = filename_stem.lower()
    # Strip leading year prefix
    title = re.sub(r"^\d{4}[_\s-]+", "", title)
    # Replace underscores with spaces
    title = title.replace("_", " ")
    # Collapse whitespace
    title = re.sub(r"\s+", " ", title).strip()
    return title


def _extract_link(md_path: Path) -> str:
    """Extract the 'link' property from a paper's YAML frontmatter."""
    try:
        content = md_path.read_text(encoding="utf-8")
        if not content.startswith("---"):
            return ""
        end = content.find("---", 3)
        if end == -1:
            return ""
        meta = yaml.safe_load(content[3:end]) or {}
        return str(meta.get("link", "") or "")
    except (OSError, yaml.YAMLError):
        return ""


@dataclass
class VaultPaper:
    """A paper found in the vault."""
    filename: str       # original filename stem
    wikilink: str       # [[wikilink]]
    normalized: str     # short normalized title for fuzzy matching
    link: str           # ArXiv/URL from frontmatter


def scan_all_vault_papers(
    vault_path: Path,
    project_names: list[str],
) -> list[VaultPaper]:
    """Scan all paper titles in the vault (Annotations/ + Reference/).

    Returns list of VaultPaper with normalized titles and links for
    deduplication and wikilink generation.
    """
    papers = []
    seen = set()

    def _add(md_file: Path) -> None:
        if md_file.name.startswith("."):
            return
        title = md_file.stem
        key = title.lower()
        if key in seen:
            return
        seen.add(key)
        papers.append(VaultPaper(
            filename=title,
            wikilink=f"[[{title}]]",
            normalized=_normalize_paper_title(title),
            link=_extract_link(md_file),
        ))

    # Scan Annotations/ (recursive — handles nested folders like Motion/Sound/)
    annotations_dir = vault_path / "Annotations"
    if annotations_dir.exists():
        for md_file in annotations_dir.rglob("*.md"):
            _add(md_file)

    # Scan Reference/ across all projects
    for pname in project_names:
        ref_dir = vault_path / "Project" / pname / "Reference"
        if not ref_dir.exists():
            continue
        for md_file in ref_dir.rglob("*.md"):
            _add(md_file)

    return papers


READING_TRACKER_PATH = PROJECT_ROOT / "config" / "reading_tracker.json"


def _load_reading_tracker() -> dict:
    """Load the reading tracker state.

    Format: {"papers": {"paper title (lower)": {"weeks": N, "line": "...", "first_seen": "..."}}}
    """
    import json
    if READING_TRACKER_PATH.exists():
        try:
            return json.loads(READING_TRACKER_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            pass
    return {"papers": {}}


def _save_reading_tracker(tracker: dict) -> None:
    import json
    READING_TRACKER_PATH.parent.mkdir(parents=True, exist_ok=True)
    READING_TRACKER_PATH.write_text(
        json.dumps(tracker, indent=2, default=str), encoding="utf-8",
    )


def update_reading_tracker(vault_path: Path) -> dict[str, list[str]]:
    """Update the reading tracker from the most recent reading list.

    Scans the latest reading list for checked/unchecked items:
    - Checked items → removed from tracker (completed)
    - Unchecked items → week count incremented

    Returns dict with three keys:
      "carry_over": papers unchecked 1 week (keep same priority)
      "deprioritize": papers unchecked 2 weeks (lower priority)
      "drop": papers unchecked 3+ weeks (remove, assume not interested)
    """
    tracker = _load_reading_tracker()
    papers = tracker.get("papers", {})

    # Read the most recent reading list
    reading_dir = vault_path / "1. Report" / "Reading_List"
    if not reading_dir.exists():
        return {"carry_over": [], "deprioritize": [], "drop": []}

    files = sorted(reading_dir.glob("*.md"), reverse=True)
    if not files:
        return {"carry_over": [], "deprioritize": [], "drop": []}

    latest = files[0]
    try:
        content = latest.read_text(encoding="utf-8")
    except OSError:
        return {"carry_over": [], "deprioritize": [], "drop": []}

    # Parse checked and unchecked items
    checked = []
    unchecked = []
    for line in content.splitlines():
        title_match = re.search(r"\*\*(.+?)\*\*", line)
        if not title_match:
            continue
        title = title_match.group(1).lower()
        if "- [x]" in line:
            checked.append(title)
        elif "- [ ]" in line:
            unchecked.append((title, line.strip()))

    # Remove checked papers from tracker
    for title in checked:
        papers.pop(title, None)

    # Increment week count for unchecked, add new ones
    today = datetime.now().strftime("%Y-%m-%d")
    for title, line in unchecked:
        if title in papers:
            papers[title]["weeks"] += 1
        else:
            papers[title] = {"weeks": 1, "line": line, "first_seen": today}

    # Categorize
    carry_over = []
    deprioritize = []
    drop = []
    remaining = {}

    for title, info in papers.items():
        weeks = info["weeks"]
        line = info["line"]
        if weeks >= 3:
            drop.append(line)
            # Don't keep in tracker
        elif weeks == 2:
            deprioritize.append(line)
            remaining[title] = info
        else:  # weeks == 1
            carry_over.append(line)
            remaining[title] = info

    tracker["papers"] = remaining
    _save_reading_tracker(tracker)

    return {"carry_over": carry_over, "deprioritize": deprioritize, "drop": drop}


def _normalize_reading_list_output(content: str) -> str:
    """Post-process Claude CLI reading list output to fix formatting issues.

    Fixes:
    - Removes Claude's thinking/meta-commentary text
    - Adds missing ``- [ ] **Title**`` checkbox lines for orphaned ArXiv/URL entries
      by looking up paper titles from the Sources section at the bottom
    """
    import re as _re

    lines = content.splitlines()

    # ── Pass 1: extract URL→title mapping from Sources section ──
    sources: dict[str, str] = {}
    in_sources = False
    for line in lines:
        stripped = line.strip()
        if stripped == "## Sources" or stripped == "# Sources":
            in_sources = True
            continue
        if in_sources:
            # Format: - **Title** — URL  or  - **Title** — [URL](URL)
            m = _re.match(
                r"^-\s+\*\*(.+?)\*\*\s*[—–-]+\s*"
                r"(?:\[)?(https?://[^\s\]\)]+)",
                stripped,
            )
            if m:
                sources[m.group(2).strip()] = m.group(1).strip()

    # ── Pass 2: remove pre-content thinking text ──
    cleaned: list[str] = []
    found_heading = False
    for line in lines:
        stripped = line.strip()
        if not found_heading:
            if stripped.startswith("#"):
                found_heading = True
                cleaned.append(line)
            elif not stripped:
                cleaned.append(line)
            # Skip non-heading, non-empty lines before first heading (thinking text)
            continue
        else:
            cleaned.append(line)

    # ── Pass 3: fix orphaned ArXiv/URL lines ──
    result: list[str] = []
    i = 0
    while i < len(cleaned):
        stripped = cleaned[i].strip()

        # Detect indented ArXiv/URL line (starts with spaces + ArXiv: or URL:)
        is_url_line = _re.match(r"^\s+(ArXiv|URL):\s*(https?://\S+)", cleaned[i])
        if is_url_line:
            # Check if the previous non-empty line already has a checkbox
            has_checkbox = False
            for j in range(len(result) - 1, -1, -1):
                prev = result[j].strip()
                if prev:
                    if "- [ ]" in prev or "- [x]" in prev:
                        has_checkbox = True
                    break

            if not has_checkbox:
                url = is_url_line.group(2).strip()
                title = sources.get(url)
                if title:
                    result.append(f"- [ ] **{title}**")

        result.append(cleaned[i])
        i += 1

    return "\n".join(result)


def generate_reading_list(
    vault_path: Path,
    project_names: list[str],
    project_keywords: dict[str, list[str]],
    project_deadlines: dict[str, str],
    backend,
    working_dir: Path,
    project_phases: dict[str, str] | None = None,
    interest_keywords: dict[str, list[str]] | None = None,
    cfg=None,
) -> str:
    """Generate a weekly reading list using the interest profile + Claude CLI web search.

    Claude CLI will use its built-in web search to find both recent and
    classic/important papers aligned with the user's interests.

    Returns the reading list markdown content.
    """
    profile = load_interest_profile()

    # Build deadline context
    deadline_text = ""
    if project_deadlines:
        deadline_text = "UPCOMING DEADLINES:\n"
        for pname, dl in project_deadlines.items():
            deadline_text += f"- {pname}: {dl}\n"

    # Gather existing papers for POST-GENERATION dedup (not sent to Claude — saves tokens)
    vault_papers = scan_all_vault_papers(vault_path, project_names)
    vault_normalized = {vp.normalized for vp in vault_papers}
    vault_arxiv_ids: set[str] = set()
    for vp in vault_papers:
        if vp.link:
            match = re.search(r"arxiv\.org/abs/(\d+\.\d+)", vp.link)
            if match:
                vault_arxiv_ids.add(match.group(1))

    # Smart carry-over with week tracking
    tracker_result = update_reading_tracker(vault_path)
    carryover_text = ""
    if tracker_result["carry_over"]:
        carryover_text += (
            "CARRY-OVER (unchecked 1 week — include again, same priority):\n"
            + "\n".join(tracker_result["carry_over"])
            + "\n\n"
        )
    if tracker_result["deprioritize"]:
        carryover_text += (
            "DEPRIORITIZE (unchecked 2 weeks — include but lower priority):\n"
            + "\n".join(tracker_result["deprioritize"])
            + "\n\n"
        )
    if tracker_result["drop"]:
        carryover_text += (
            "DROPPED (unchecked 3+ weeks — do NOT include, assume not interested):\n"
            + "\n".join(tracker_result["drop"])
            + "\n\n"
        )

    # TickTick reading tasks — collected here, appended directly to output (not left to Claude)
    ticktick_tasks: list[dict] = []
    try:
        from ai_secretary.ticktick import get_tasks_by_tag, is_configured
        if is_configured():
            ticktick_tasks = get_tasks_by_tag("Reading")
    except ImportError:
        pass

    # Tell Claude about TickTick tasks so it doesn't duplicate them
    ticktick_text = ""
    if ticktick_tasks:
        paper_names = []
        for t in ticktick_tasks:
            # Items (subtasks/checklist) contain the actual paper names
            items = t.get("items", [])
            if items:
                paper_names.extend(items)
            else:
                paper_names.append(t["title"])
        ticktick_text = (
            "NOTE: The user has these papers in their TickTick reading list "
            "(they will be added separately — DO NOT include them in your recommendations):\n"
            + "\n".join(f"- {p}" for p in paper_names)
            + "\n\n"
        )

    now = datetime.now()
    week_num = now.isocalendar()[1]

    # Budget: carry-over and deprioritized papers first, new papers fill remaining
    max_papers = 15
    n_carryover = len(tracker_result["carry_over"]) + len(tracker_result["deprioritize"])
    new_paper_budget = max(0, max_papers - n_carryover)

    # Build per-project context (ALL projects, even those without keywords)
    if project_phases is None:
        project_phases = {}
    project_sections = ""
    for pname in project_names:
        phase = project_phases.get(pname, "")
        pkws = project_keywords.get(pname, [])
        pdl = project_deadlines.get(pname, "")
        project_sections += f"\n### {pname}"
        parts = []
        if phase:
            parts.append(phase)
        if pdl:
            parts.append(pdl)
        if parts:
            project_sections += f" ({', '.join(parts)})"
        project_sections += "\n"
        if pkws:
            project_sections += f"Keywords: {', '.join(pkws)}\n"
        else:
            project_sections += "Keywords: (none configured — infer from project name)\n"

    # Build interests context
    interest_sections = ""
    if interest_keywords:
        for iname, ikws in interest_keywords.items():
            if ikws:
                interest_sections += f"\n### {iname}\n"
                interest_sections += f"Keywords: {', '.join(ikws)}\n"

    prompt = f"""\
Generate a curated weekly reading list for this PhD researcher.

HARD LIMIT: The TOTAL number of papers must be AT MOST {max_papers}. \
There are {n_carryover} carry-over/deprioritized papers that MUST be included first, \
leaving room for {new_paper_budget} NEW papers. Distribute new papers across sections wisely.

INTEREST PROFILE:
{profile if profile else "(no profile yet -- use project keywords below)"}

ACTIVE PROJECTS:
{project_sections}

PERSONAL INTERESTS:
{interest_sections if interest_sections else "(none configured)"}

{deadline_text}

{carryover_text}

{ticktick_text}
SEARCH FOR PAPERS using your web search capability.

STRICT FORMAT RULE — EVERY paper entry MUST follow this EXACT format with NO exceptions:
- [ ] **Full Paper Title** (First Author et al., Year)
  ArXiv: https://arxiv.org/abs/XXXX.XXXXX
  Why: One sentence explaining relevance to this project/interest

NEVER output an ArXiv URL or "Why:" line without a `- [ ]` checkbox line directly above it.
NEVER output any thinking, commentary, or meta-text (e.g., "Let me search...", "Now I have all papers...").
Output ONLY the structured reading list with no preamble or conclusion.

PRIORITY ORDER — include papers in this order until the {max_papers}-paper limit is reached:
1. Carry-over papers (unchecked 1 week) — MUST include ALL of these
2. Deprioritized papers (unchecked 2 weeks) — MUST include ALL of these
3. NEW papers found via web search — fill remaining slots ({new_paper_budget} available)

Organize the output with these EXACT sections in this order:

# Projects
For EACH project listed above (include ALL of them), create a subsection.
First include any carry-over/deprioritized papers for that project, then add new papers \
with remaining budget:

## [Project Name] (Phase, deadline info)

If there are carry-over papers from last week for this project, include them FIRST:

**↩ Carry-over (unchecked 1 week):**
- [ ] **Paper Title** (First Author et al., Year)
  ArXiv: https://arxiv.org/abs/XXXX.XXXXX
  Why: (1 sentence)

**⤵ Deprioritized (unchecked 2 weeks):**
- [ ] **Paper Title** (First Author et al., Year)
  ArXiv: https://arxiv.org/abs/XXXX.XXXXX
  Why: (1 sentence)

Then add NEW papers (if budget remains):
- [ ] **Paper Title** (First Author et al., Year)
  ArXiv: https://arxiv.org/abs/XXXX.XXXXX
  Why: (1 sentence explaining relevance to THIS project)

# Interests
Based on the researcher's interest profile and personal interests, create subsections \
for interest topics you find relevant papers for:

## [Interest Topic]
- [ ] **Paper Title** (First Author et al., Year)
  ArXiv: https://arxiv.org/abs/XXXX.XXXXX
  Why: (1 sentence)

# General / Cross-Project
Papers that span multiple projects or don't fit a single project:

- [ ] **Paper Title** (First Author et al., Year)
  ArXiv: https://arxiv.org/abs/XXXX.XXXXX
  Why: (1 sentence)

# Exploratory
Papers from adjacent fields, classic landmark papers, or intellectually stimulating reads:

- [ ] **Paper Title** (First Author et al., Year)
  ArXiv: https://arxiv.org/abs/XXXX.XXXXX
  Why: (1 sentence)

IMPORTANT RULES:
- TOTAL papers MUST NOT exceed {max_papers} (carry-over + deprioritized + new combined)
- EVERY paper MUST have a `- [ ]` checkbox line with a `**bold title**` — NO EXCEPTIONS
- You MUST include a subsection for EVERY project listed above, even if you only find 1 paper
- Carry-over and deprioritized papers MUST be included — they count toward the {max_papers} limit
- DO NOT make up papers. Use your web search to find REAL papers with real ArXiv IDs or URLs
- If you cannot find enough papers via search, include fewer rather than hallucinating
- Papers in the user's TickTick reading list are handled separately — do NOT duplicate them

At the end, include:
## Sources
- **Paper Title** — [full URL]
"""

    system_content = (
        f"You are a research paper recommendation system for {get_user_description(cfg) if cfg is not None else 'a researcher'}. "
        "Use your web search tools to find REAL papers. "
        "Never fabricate paper titles, authors, or ArXiv IDs. "
        "If web search returns no results for a topic, say so honestly."
    )
    tmp = tempfile.NamedTemporaryFile(
        mode="w", suffix=".md", prefix="reading-list-",
        delete=False, encoding="utf-8",
    )
    tmp.write(system_content)
    tmp.close()
    system_path = Path(tmp.name)

    try:
        response = backend.send_message(
            prompt=prompt,
            system_prompt_path=system_path,
            working_dir=working_dir,
        )
        reading_list_body = response.content
    finally:
        system_path.unlink(missing_ok=True)

    reading_list_body = _normalize_reading_list_output(reading_list_body)

    # Post-generation dedup: filter out papers already in vault
    if vault_papers:
        # Parse into paper blocks: each block = checkbox line + following indented lines
        all_lines = reading_list_body.splitlines()
        blocks: list[tuple[int, int, str, str]] = []  # (start, end, title, arxiv_id)
        i = 0
        while i < len(all_lines):
            line = all_lines[i]
            if "- [ ]" in line and "**" in line:
                block_start = i
                title_match = re.search(r"\*\*(.+?)\*\*", line)
                block_title = title_match.group(1) if title_match else ""
                block_arxiv = ""
                # Collect following indented/associated lines (ArXiv, Why, etc.)
                j = i + 1
                while j < len(all_lines):
                    next_line = all_lines[j].strip()
                    if not next_line or next_line.startswith("- [ ]") or next_line.startswith("- [x]") or next_line.startswith("#") or next_line.startswith("**"):
                        break
                    # Extract ArXiv ID from the block's URL line
                    aid = re.search(r"arxiv\.org/abs/(\d+\.\d+)", next_line)
                    if aid:
                        block_arxiv = aid.group(1)
                    j += 1
                blocks.append((block_start, j, block_title, block_arxiv))
                i = j
            else:
                i += 1

        # Determine which blocks to remove
        remove_ranges: set[tuple[int, int]] = set()
        removed = 0
        stopwords = {"the", "a", "an", "of", "for", "in", "on", "and", "with", "to", "from", "by"}
        for block_start, block_end, block_title, block_arxiv in blocks:
            # Check 1: ArXiv ID match
            if block_arxiv and block_arxiv in vault_arxiv_ids:
                remove_ranges.add((block_start, block_end))
                removed += 1
                continue
            # Check 2: Title match (handles both short and long titles)
            if block_title:
                paper_norm = _normalize_paper_title(block_title)
                paper_words = set(paper_norm.split()) - stopwords
                for vt in vault_normalized:
                    vault_words = set(vt.split()) - stopwords
                    if not paper_words or not vault_words:
                        continue
                    overlap = paper_words & vault_words
                    # Short titles (1-2 words): any word match counts
                    if len(paper_words) <= 2:
                        if overlap and any(len(w) >= 4 for w in overlap):
                            remove_ranges.add((block_start, block_end))
                            removed += 1
                            break
                    # Long titles (3+ words): require 3+ word overlap
                    elif len(overlap) >= 3:
                        remove_ranges.add((block_start, block_end))
                        removed += 1
                        break

        # Rebuild without removed blocks
        if removed > 0:
            filtered_lines = []
            for idx, line in enumerate(all_lines):
                if any(start <= idx < end for start, end in remove_ranges):
                    continue
                filtered_lines.append(line)
            reading_list_body = "\n".join(filtered_lines)

    # Enforce hard limit of max_papers by trimming excess (last papers first)
    all_lines = reading_list_body.splitlines()
    paper_blocks: list[tuple[int, int, bool]] = []  # (start, end, is_carryover)
    i = 0
    while i < len(all_lines):
        line = all_lines[i]
        if "- [ ]" in line and "**" in line:
            block_start = i
            # Check if this paper is under a carry-over/deprioritize heading
            is_carryover = False
            for lookback in range(1, min(block_start + 1, 5)):
                prev = all_lines[block_start - lookback].strip()
                if prev.startswith("**↩") or prev.startswith("**⤵"):
                    is_carryover = True
                    break
                if prev.startswith("#") or prev.startswith("- ["):
                    break
            j = i + 1
            while j < len(all_lines):
                next_line = all_lines[j].strip()
                if (not next_line or next_line.startswith("- [ ]")
                        or next_line.startswith("- [x]")
                        or next_line.startswith("#")
                        or next_line.startswith("**")):
                    break
                j += 1
            paper_blocks.append((block_start, j, is_carryover))
            i = j
        else:
            i += 1

    if len(paper_blocks) > max_papers:
        # Remove excess non-carryover papers from the end
        new_papers = [(s, e) for s, e, co in paper_blocks if not co]
        to_remove: set[tuple[int, int]] = set()
        excess = len(paper_blocks) - max_papers
        for start, end in reversed(new_papers):
            if excess <= 0:
                break
            to_remove.add((start, end))
            excess -= 1
        # If still over limit, trim carryover from the end too
        if excess > 0:
            carryover_papers = [(s, e) for s, e, co in paper_blocks if co]
            for start, end in reversed(carryover_papers):
                if excess <= 0:
                    break
                to_remove.add((start, end))
                excess -= 1
        if to_remove:
            filtered = []
            for idx, line in enumerate(all_lines):
                if any(s <= idx < e for s, e in to_remove):
                    continue
                filtered.append(line)
            reading_list_body = "\n".join(filtered)

    # Build the final markdown with frontmatter
    meta = {
        "date": now.strftime("%Y-%m-%d"),
        "type": "reading-list",
        "week": week_num,
        "status": "active",
        "tags": ["ai-generated", "reading-list"],
    }

    # Build TickTick section (guaranteed, not AI-generated)
    ticktick_section = ""
    if ticktick_tasks:
        ticktick_section = "\n## 📋 My Reading List (TickTick)\n\n"
        for t in ticktick_tasks:
            due = f" (due: {t['due_date'][:10]})" if t["due_date"] else ""
            items = t.get("items", [])
            if items:
                # Subtask items contain the actual paper names
                ticktick_section += f"**{t['title']}**{due}\n"
                for item in items:
                    ticktick_section += f"- [ ] {item}\n"
            else:
                ticktick_section += f"- [ ] **{t['title']}**{due}\n"
        ticktick_section += "\n"

    content = (
        f"---\n{yaml.dump(meta, default_flow_style=False, sort_keys=False)}---\n\n"
        f"# Reading List — Week {week_num} "
        f"({now.strftime('%b %d')}-"
        f"{(now + timedelta(days=6)).strftime('%b %d, %Y')})\n\n"
        f"{ticktick_section}"
        f"{reading_list_body}\n"
    )

    return content


def get_current_reading_list(vault_path: Path) -> tuple[str, list[dict]]:
    """Read the current week's reading list and parse checkbox items.

    Returns (file_content, list_of_items) where each item is:
    {"title": ..., "checked": bool, "category": ..., "line": ...}
    """
    reading_dir = vault_path / "1. Report" / "Reading_List"
    if not reading_dir.exists():
        return "", []

    # Find the most recent reading list
    files = sorted(reading_dir.glob("*.md"), reverse=True)
    if not files:
        return "", []

    latest = files[0]
    content = latest.read_text(encoding="utf-8")

    # Parse checkbox items
    items = []
    current_category = ""
    for line in content.splitlines():
        if line.startswith("## ") or line.startswith("### "):
            current_category = line.lstrip("#").strip()
        elif "- [ ]" in line or "- [x]" in line:
            checked = "- [x]" in line
            title_match = re.search(r"\*\*(.+?)\*\*", line)
            title = title_match.group(1) if title_match else line.strip()
            items.append({
                "title": title,
                "checked": checked,
                "category": current_category,
                "line": line.strip(),
            })

    return content, items
