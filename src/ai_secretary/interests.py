"""Research interest profile management.

Tracks the user's evolving research interests by analyzing their paper
annotations and completed readings. Uses Claude CLI to generate and
incrementally update an interest profile for smarter paper recommendations.
"""
from __future__ import annotations

import re
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import yaml


INTEREST_PROFILE_PATH = Path.home() / ".ai-secretary" / "interest_profile.md"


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

    for topic_dir in sorted(annotations_dir.iterdir()):
        if not topic_dir.is_dir() or topic_dir.name.startswith("."):
            continue
        for md_file in topic_dir.glob("*.md"):
            try:
                mtime = datetime.fromtimestamp(md_file.stat().st_mtime)
                if mtime < cutoff:
                    continue
                content = md_file.read_text(encoding="utf-8")
                results.append({
                    "title": md_file.stem,
                    "folder": topic_dir.name,
                    "content": content[:3000],  # limit per paper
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
    """Scan for papers with status: Skipped (negative signal)."""
    skipped = []
    for pname in project_names:
        ref_dir = vault_path / "Project" / pname / "Reference"
        if not ref_dir.exists():
            continue
        for md_file in ref_dir.glob("*.md"):
            try:
                content = md_file.read_text(encoding="utf-8")
                if not content.startswith("---"):
                    continue
                end = content.find("---", 3)
                if end == -1:
                    continue
                meta = yaml.safe_load(content[3:end]) or {}
                if meta.get("status") == "Skipped":
                    skipped.append(md_file.stem)
            except (OSError, yaml.YAMLError):
                continue
    return skipped


def load_interest_profile() -> str:
    """Load existing interest profile, or return empty string."""
    if INTEREST_PROFILE_PATH.exists():
        try:
            return INTEREST_PROFILE_PATH.read_text(encoding="utf-8")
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

    # Save profile
    INTEREST_PROFILE_PATH.parent.mkdir(parents=True, exist_ok=True)
    INTEREST_PROFILE_PATH.write_text(profile, encoding="utf-8")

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

    # Save updated profile
    INTEREST_PROFILE_PATH.write_text(updated_profile, encoding="utf-8")
    return updated_profile


def scan_all_vault_papers(
    vault_path: Path,
    project_names: list[str],
) -> dict[str, str]:
    """Scan all paper titles in the vault (Annotations/ + Reference/).

    Returns dict mapping lowercase paper title -> wikilink path.
    Used for deduplication and wikilink generation.
    """
    papers = {}

    # Scan Annotations/
    annotations_dir = vault_path / "Annotations"
    if annotations_dir.exists():
        for topic_dir in annotations_dir.iterdir():
            if not topic_dir.is_dir() or topic_dir.name.startswith("."):
                continue
            for md_file in topic_dir.glob("*.md"):
                title = md_file.stem
                # Remove year prefix if present (e.g., "2024_EnergyMoGen..." -> keep full for matching)
                papers[title.lower()] = f"[[{title}]]"

    # Scan Reference/ across all projects
    for pname in project_names:
        ref_dir = vault_path / "Project" / pname / "Reference"
        if not ref_dir.exists():
            continue
        for md_file in ref_dir.glob("*.md"):
            title = md_file.stem
            papers[title.lower()] = f"[[{title}]]"
        # Also check Complete/
        complete_dir = ref_dir / "Complete"
        if complete_dir.exists():
            for md_file in complete_dir.glob("*.md"):
                title = md_file.stem
                papers[title.lower()] = f"[[{title}]]"

    return papers


READING_TRACKER_PATH = Path.home() / ".ai-secretary" / "reading_tracker.json"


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


def generate_reading_list(
    vault_path: Path,
    project_names: list[str],
    project_keywords: dict[str, list[str]],
    project_deadlines: dict[str, str],
    backend,
    working_dir: Path,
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

    kw_text = "PROJECT KEYWORDS:\n"
    for pname, kws in project_keywords.items():
        if kws:
            kw_text += f"- {pname}: {', '.join(kws)}\n"

    # Gather existing papers for deduplication
    vault_papers = scan_all_vault_papers(vault_path, project_names)

    already_read_text = ""
    if vault_papers:
        # Show a sample of paper titles (not all 200+)
        sample_titles = list(vault_papers.keys())[:50]
        already_read_text = (
            "PAPERS ALREADY IN MY VAULT (DO NOT recommend these):\n"
            + "\n".join(f"- {t}" for t in sample_titles)
            + f"\n(+ {len(vault_papers) - len(sample_titles)} more)\n\n"
            if len(vault_papers) > 50
            else "PAPERS ALREADY IN MY VAULT (DO NOT recommend these):\n"
            + "\n".join(f"- {t}" for t in sample_titles)
            + "\n\n"
        )

    # Gather vault paper wikilinks for the prompt
    vault_links_text = ""
    if vault_papers:
        vault_links_text = (
            "VAULT PAPER WIKILINKS — if you recommend a paper that matches one of these, "
            "use the [[wikilink]] format:\n"
            + "\n".join(f"- {title}: {link}" for title, link in list(vault_papers.items())[:30])
            + "\n\n"
        )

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

    now = datetime.now()
    week_num = now.isocalendar()[1]

    prompt = f"""\
Generate a curated weekly reading list for this PhD researcher.

INTEREST PROFILE:
{profile if profile else "(no profile yet -- use project keywords below)"}

{kw_text}

{deadline_text}

{already_read_text}

{carryover_text}

SEARCH FOR PAPERS using your web search capability. Find:

1. **Priority Reads** (2-3 papers): Directly relevant to upcoming deadlines or current \
project phase. Search ArXiv and Google Scholar for the most relevant recent papers.

2. **Recommended** (3-5 papers): Aligned with the researcher's demonstrated interests \
from the profile. Can include papers from the last 1-2 years. Search for papers matching \
the "Methods I'm Drawn To" and "Active Research Directions" sections.

3. **Exploratory** (1-2 papers): Classic or highly-cited papers the researcher should \
know, OR papers from adjacent fields that could inspire new connections. These can be \
older landmark papers.

IMPORTANT RULES:
- DO NOT recommend papers listed in "PAPERS ALREADY IN MY VAULT" — the researcher has already read them.
- If a carry-over paper from last week is still relevant, include it again.
- If a paper you find already exists in the vault, use the [[wikilink]] format for its title.
- DO NOT make up papers. Use your web search to find REAL papers with real ArXiv IDs or URLs.
- If you cannot find enough papers via search, include fewer rather than hallucinating.

FORMAT each paper as:
- [ ] **Paper Title** (Authors, Year)
  ArXiv/URL: [full URL here]
  Why: (1 sentence explaining relevance)

At the end, include a SOURCES section with the full title and URL of every recommended paper:
## Sources
- **Paper Title** — [full URL]
"""

    system_content = (
        "You are a research paper recommendation system for a PhD student. "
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

    # Build the final markdown with frontmatter
    meta = {
        "date": now.strftime("%Y-%m-%d"),
        "type": "reading-list",
        "week": week_num,
        "status": "active",
        "tags": ["ai-generated", "reading-list"],
    }

    content = (
        f"---\n{yaml.dump(meta, default_flow_style=False, sort_keys=False)}---\n\n"
        f"# Reading List — Week {week_num} "
        f"({now.strftime('%b %d')}-"
        f"{(now + timedelta(days=6)).strftime('%b %d, %Y')})\n\n"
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
