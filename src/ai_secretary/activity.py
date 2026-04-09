"""Activity logger for tracking user interactions across Discord and CLI.

Write path: JSONL buffer at .env/activity/ (fast, atomic appends).
Compiled daily into Obsidian vault at 99. Logs/raw/YYYY-MM-DD.md
with Gemma-generated tags and summary. JSONL is deleted after compilation.

Read path: reads from vault .md files first, falls back to JSONL for
today's uncompiled entries. The vault .md is the source of truth.
"""
from __future__ import annotations

import fcntl
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from ai_secretary.config import PROJECT_ROOT


def summarize_response(text: str) -> str:
    """Summarize an AI response for activity logging using local LLM.

    Returns a 1-2 sentence summary. Falls back to truncation if
    Ollama is unavailable.
    """
    if not text or len(text) <= 300:
        return text

    try:
        from ai_secretary.llm.ollama_client import OllamaClient
        from ai_secretary.config import load_config
        try:
            cfg = load_config()
            model = cfg.roles["summarizer"].model if "summarizer" in cfg.roles else "gemma4:26b"
        except Exception:
            model = "gemma4:26b"
        client = OllamaClient(model=model)
        result = client.generate(
            prompt=(
                "Summarize this AI assistant response in 1-2 sentences. "
                "Capture what was discussed/done, not how. Be concise.\n\n"
                f"{text}"
            ),
            system_prompt="You are a concise summarizer. Output only the summary, nothing else.",
            temperature=0.1,
            max_tokens=150,
            think=False,
        )
        summary = result.content.strip()
        if summary:
            return summary
    except Exception:
        pass

    # Fallback: strip markdown syntax that breaks log structure, then truncate cleanly
    clean = text.replace("\n---", "\n").replace("\n## ", "\n").replace("\n# ", "\n")
    # Find a clean cut point
    if len(clean) > 500:
        for sep in (". ", ".\n", "? ", "?\n"):
            pos = clean[:500].rfind(sep)
            if pos > 200:
                return clean[:pos + 1].strip()
        clean = clean[:500]
    return clean.strip()

ACTIVITY_DIR = PROJECT_ROOT / ".env" / "activity"

# Recognized categories for interaction classification
CATEGORIES = {
    "research_discussion",  # Brainstorming, methodology, analysis talk
    "paper_work",           # Search, read, summarize, ingest papers
    "analysis",             # Project analysis, deep analysis
    "writing",              # Writing papers, docs, notes
    "planning",             # Setting goals, prioritizing, scheduling
    "reflection",           # End-of-day reflections, self-assessment
    "admin",                # Config, setup, sync, vault management
    "report",               # Report generation, reading lists
    "idea_development",     # Idea exploration, development, promotion
    "question",             # Asking questions, seeking clarification
    "chat",                 # General conversation, unclassified
}


def _get_vault_log_path() -> Path | None:
    """Get today's vault log file path. Returns None if vault unavailable."""
    try:
        from ai_secretary.config import load_config, get_vault_logs_dir
        return get_vault_logs_dir(load_config()) / "raw" / f"{datetime.now().strftime('%Y-%m-%d')}.md"
    except Exception:
        return None


def _ensure_daily_note(log_path: Path, date_str: str) -> None:
    """Create today's vault log note with basic frontmatter if it doesn't exist."""
    if log_path.exists():
        return
    log_path.parent.mkdir(parents=True, exist_ok=True)
    header = (
        f"---\ndate: '{date_str}'\ntype: activity-log\n"
        f"projects_touched: []\ntotal_interactions: 0\n"
        f"categories: {{}}\ntags: [activity, daily-log]\n---\n\n"
        f"# Activity Log — {date_str}\n\n"
    )
    log_path.write_text(header, encoding="utf-8")


def _format_entry_md(
    ts: str, source: str, category: str, summary: str,
    project: str = "", topics: list[str] | None = None,
    user_input: str = "", ai_response: str = "",
) -> str:
    """Format a single activity entry as markdown."""
    time_str = ts[11:16] if len(ts) > 11 else ts
    proj_link = f" [[0. Idea|{project}]]" if project else ""
    lines = [f"## {time_str} | {source} | {category}{proj_link}", ""]

    # Tags
    all_tags = [f"#{t.replace(' ', '-')}" for t in (topics or [])]
    if not all_tags:
        all_tags = [f"#{category.replace('_', '-')}"]
    lines.append(f"**Tags**: {' '.join(all_tags)}")
    lines.append("")

    if summary:
        lines.append(f"**Summary**: {summary}")
        lines.append("")

    if user_input:
        display = user_input
        if display.startswith("[Earlier turns summarized]"):
            display = display.split("]", 1)[-1].strip()
        lines.append("> **User**:")
        for uline in display.splitlines():
            lines.append(f"> {uline}")
        lines.append("")

    if ai_response:
        safe_ai = ai_response
        # Downgrade headers to avoid breaking entry structure
        safe_ai = safe_ai.replace("\n## ", "\n### ").replace("\n# ", "\n### ")
        # Replace --- horizontal rules (conflicts with our entry separators)
        safe_ai = safe_ai.replace("\n---\n", "\n\n").replace("\n---", "\n")
        lines.append(f"**AI**: {safe_ai}")
        lines.append("")

    lines.extend(["---", ""])
    return "\n".join(lines)


def _truncate_clean(text: str, max_len: int) -> str:
    """Truncate text at a clean boundary (sentence or paragraph end)."""
    if len(text) <= max_len:
        return text
    # Try to cut at last paragraph break before max_len
    cut = text[:max_len]
    para = cut.rfind("\n\n")
    if para > max_len * 0.5:
        return cut[:para].rstrip()
    # Fall back to last sentence end
    for sep in (". ", ".\n", "? ", "?\n"):
        pos = cut.rfind(sep)
        if pos > max_len * 0.4:
            return cut[:pos + 1].rstrip()
    return cut.rstrip()


def log_activity(
    source: str,
    category: str,
    summary: str,
    project: str | None = None,
    topics: list[str] | None = None,
    user_input: str | None = None,
    ai_response: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Append an activity entry to today's vault log file.

    Writes directly to vault 99. Logs/raw/YYYY-MM-DD.md as markdown.
    Falls back to .env/activity/ JSONL if vault is unavailable.

    Args:
        source: Origin of interaction (discord, cli:chat, mcp:tool_name, etc.)
        category: One of CATEGORIES (best-effort, unchecked).
        summary: Brief description of the interaction.
        project: Project name if applicable.
        topics: List of topic keywords.
        user_input: The user's actual message/question (full text).
        ai_response: Summarized AI response (truncated to ~500 chars).
        metadata: Additional data (e.g., paper count, command args).
    """
    now = datetime.now()
    ts = now.isoformat(timespec="seconds")
    date_str = now.strftime("%Y-%m-%d")

    # Format the entry as markdown
    entry_md = _format_entry_md(
        ts=ts, source=source, category=category, summary=summary,
        project=project or "", topics=topics,
        user_input=user_input or "", ai_response=ai_response or "",
    )

    # Index into FTS5 (best-effort, never raises)
    try:
        from ai_secretary.memory.interactions_db import index_entry
        index_entry(
            ts=ts, source=source, category=category, summary=summary,
            project=project, topics=topics,
            user_input=user_input, ai_response=ai_response,
        )
    except Exception:
        pass

    # Write to vault .md (primary)
    vault_path = _get_vault_log_path()
    if vault_path:
        try:
            _ensure_daily_note(vault_path, date_str)
            # Insert before ## Summary if it exists, otherwise append
            content = vault_path.read_text(encoding="utf-8")
            summary_marker = "\n## Summary\n"
            if summary_marker in content:
                # Insert entry before the summary section
                idx = content.index(summary_marker)
                content = content[:idx] + entry_md + content[idx:]
            else:
                content += entry_md
            with open(vault_path, "w", encoding="utf-8") as f:
                fcntl.flock(f, fcntl.LOCK_EX)
                try:
                    f.write(content)
                finally:
                    fcntl.flock(f, fcntl.LOCK_UN)
            return  # Success — vault is the source of truth
        except Exception:
            pass  # Fall through to JSONL fallback

    # Fallback: write JSONL if vault unavailable (e.g. mount down)
    ACTIVITY_DIR.mkdir(parents=True, exist_ok=True)
    entry = {
        "ts": ts, "source": source, "category": category, "summary": summary,
    }
    if project:
        entry["project"] = project
    if topics:
        entry["topics"] = topics
    if user_input:
        entry["user_input"] = user_input
    if ai_response:
        entry["ai_response"] = ai_response
    if metadata:
        entry["meta"] = metadata

    log_file = ACTIVITY_DIR / f"{date_str}.jsonl"
    line = json.dumps(entry, ensure_ascii=False) + "\n"
    with open(log_file, "a", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            f.write(line)
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)



def _read_entries_from_jsonl(date_str: str) -> list[dict]:
    """Read entries from a JSONL file (used for today's uncompiled buffer)."""
    log_file = ACTIVITY_DIR / f"{date_str}.jsonl"
    entries = []
    if log_file.exists():
        try:
            for line in log_file.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line:
                    entries.append(json.loads(line))
        except (OSError, json.JSONDecodeError):
            pass
    return entries


def _parse_entries_from_md(md_path: Path) -> list[dict]:
    """Parse activity entries from a compiled vault .md file.

    Extracts structured data from the markdown format produced by
    ``_build_note_body()``. Each entry starts with ``## HH:MM | source | category``.
    """
    if not md_path.exists():
        return []

    try:
        text = md_path.read_text(encoding="utf-8")
    except OSError:
        return []

    # Parse frontmatter for the date
    date_str = ""
    if text.startswith("---"):
        end = text.find("---", 3)
        if end > 0:
            fm = text[3:end]
            for line in fm.splitlines():
                if line.strip().startswith("date:"):
                    date_str = line.split(":", 1)[1].strip().strip("'\"")
                    break

    import re
    entries = []
    # Split on entry headers: ## HH:MM | source | category
    entry_pattern = re.compile(
        r"^## (\d{2}:\d{2}) \| ([^\|]+)\| ([^\[|\n]+)(?:\[\[0\. Idea\|([^\]]+)\]\])?",
        re.MULTILINE,
    )
    matches = list(entry_pattern.finditer(text))

    for i, m in enumerate(matches):
        time_str = m.group(1).strip()
        source = m.group(2).strip()
        category = m.group(3).strip()
        project = m.group(4).strip() if m.group(4) else ""

        # Extract the block between this match and the next
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        block = text[start:end]

        # Parse fields from the block
        summary = ""
        user_input = ""
        ai_response = ""
        topics: list[str] = []

        summary_match = re.search(r"\*\*Summary\*\*:\s*(.+)", block)
        if summary_match:
            summary = summary_match.group(1).strip()

        # Extract user blockquote (lines starting with >)
        user_lines = []
        in_user = False
        for line in block.splitlines():
            if "> **User**:" in line:
                in_user = True
                continue
            if in_user:
                if line.startswith("> "):
                    user_lines.append(line[2:])
                elif line.strip() == ">":
                    user_lines.append("")
                else:
                    in_user = False
        if user_lines:
            user_input = "\n".join(user_lines).strip()

        ai_match = re.search(r"\*\*AI\*\*:\s*(.+)", block, re.DOTALL)
        if ai_match:
            # Take until next section marker or ---
            ai_text = ai_match.group(1)
            ai_text = ai_text.split("\n---")[0].split("\n## ")[0].strip()
            ai_response = ai_text

        # Extract topic tags (#tag format)
        tag_matches = re.findall(r"#([\w-]+)", block)
        topics = [t for t in tag_matches if t not in ("activity", "daily-log")]

        ts = f"{date_str}T{time_str}:00" if date_str else time_str

        entry = {"ts": ts, "source": source, "category": category, "summary": summary}
        if project:
            entry["project"] = project
        if topics:
            entry["topics"] = topics
        if user_input:
            entry["user_input"] = user_input
        if ai_response:
            entry["ai_response"] = ai_response

        entries.append(entry)

    return entries


def read_activity(
    days: int = 7,
    start_date: str | None = None,
    end_date: str | None = None,
) -> list[dict]:
    """Read activity entries for a date range.

    Reads from vault .md files (compiled logs) first. Falls back to JSONL
    for today's uncompiled entries.

    Args:
        days: Look-back window from today (default 7).
        start_date: Explicit start as YYYY-MM-DD (overrides days).
        end_date: Explicit end as YYYY-MM-DD (defaults to today).

    Returns:
        List of activity dicts, sorted by timestamp.
    """
    today = datetime.now()
    if end_date:
        end_dt = datetime.strptime(end_date, "%Y-%m-%d")
    else:
        end_dt = today
    if start_date:
        start_dt = datetime.strptime(start_date, "%Y-%m-%d")
    else:
        from datetime import timedelta
        start_dt = today - timedelta(days=days)

    # Get vault logs dir
    vault_raw_dir = None
    try:
        from ai_secretary.config import load_config, get_vault_logs_dir
        vault_raw_dir = get_vault_logs_dir(load_config()) / "raw"
    except Exception:
        pass

    entries: list[dict] = []
    current = start_dt
    from datetime import timedelta
    today_str = today.strftime("%Y-%m-%d")
    while current.date() <= end_dt.date():
        date_str = current.strftime("%Y-%m-%d")

        # Try vault .md first (compiled logs)
        found = False
        if vault_raw_dir:
            md_file = vault_raw_dir / f"{date_str}.md"
            if md_file.exists():
                md_entries = _parse_entries_from_md(md_file)
                if md_entries:
                    entries.extend(md_entries)
                    found = True

        # Fall back to JSONL (today's buffer or uncompiled)
        if not found:
            entries.extend(_read_entries_from_jsonl(date_str))

        current += timedelta(days=1)

    entries.sort(key=lambda e: e.get("ts", ""))
    return entries


def summarize_activity(entries: list[dict]) -> dict:
    """Compute basic stats from activity entries.

    Returns dict with:
        total: total interaction count
        by_source: {source: count}
        by_category: {category: count}
        by_project: {project: count}
        active_days: number of unique days with activity
        topics: {topic: count} (top topics)
    """
    by_source: dict[str, int] = {}
    by_category: dict[str, int] = {}
    by_project: dict[str, int] = {}
    topic_counts: dict[str, int] = {}
    days_seen: set[str] = set()

    for e in entries:
        src = e.get("source", "unknown")
        cat = e.get("category", "unknown")
        proj = e.get("project")

        by_source[src] = by_source.get(src, 0) + 1
        by_category[cat] = by_category.get(cat, 0) + 1
        if proj:
            by_project[proj] = by_project.get(proj, 0) + 1

        ts = e.get("ts", "")
        if ts:
            days_seen.add(ts[:10])

        for t in e.get("topics", []):
            topic_counts[t] = topic_counts.get(t, 0) + 1

    # Sort topics by frequency
    top_topics = dict(
        sorted(topic_counts.items(), key=lambda x: x[1], reverse=True)[:20]
    )

    return {
        "total": len(entries),
        "by_source": by_source,
        "by_category": by_category,
        "by_project": by_project,
        "active_days": len(days_seen),
        "topics": top_topics,
    }


_SUMMARY_PROMPT = """\
Given these activity log entries from {date}, generate:
1. A list of 3-8 topic tags (single words or hyphenated, e.g. diffusion-models, RL, DDSP)
2. A 2-3 sentence summary of the day's key research themes and activities

LOG ENTRIES:
{entries_text}

Respond in EXACTLY this format (no other text):
TAGS: tag1, tag2, tag3, ...
SUMMARY: Your 2-3 sentence summary here.
"""


def _build_note_body(entries: list[dict]) -> str:
    """Build the markdown body from JSONL entries, preserving raw text."""
    lines = []
    for e in entries:
        ts = e.get("ts", "?")[:16]
        time_str = ts[11:] if len(ts) > 11 else ts
        src = e.get("source", "?")
        cat = e.get("category", "?")
        proj = e.get("project", "")
        summary = e.get("summary", "")
        user_in = e.get("user_input", "")
        ai_out = e.get("ai_response", "")
        topics = e.get("topics", [])

        # Header: time | source | category + optional project wikilink
        proj_link = f" [[0. Idea|{proj}]]" if proj else ""
        lines.append(f"## {time_str} | {src} | {cat}{proj_link}")
        lines.append("")

        # Tags — always generate from topics + category
        all_entry_tags = [f"#{t.replace(' ', '-')}" for t in topics]
        # Add category-based tag if no topics exist
        if not all_entry_tags:
            all_entry_tags = [f"#{cat.replace('_', '-')}"]
        tag_str = " ".join(all_entry_tags)
        lines.append(f"**Tags**: {tag_str}")
        lines.append("")

        # Summary (from JSONL)
        if summary:
            lines.append(f"**Summary**: {summary}")
            lines.append("")

        # Raw user input (preserved as-is in blockquote)
        if user_in:
            # Clean up [Earlier turns summarized] prefix if present
            display = user_in
            if display.startswith("[Earlier turns summarized]"):
                display = display.split("]", 1)[-1].strip()
            lines.append("> **User**:")
            for uline in display.splitlines():
                lines.append(f"> {uline}")
            lines.append("")

        # AI response (already summarized in JSONL)
        # Downgrade any ## headers in AI text to ### to avoid breaking entry structure
        if ai_out:
            safe_ai = ai_out.replace("\n## ", "\n### ").replace("\n# ", "\n### ")
            lines.append(f"**AI**: {safe_ai}")
            lines.append("")

        lines.append("---")
        lines.append("")

    return "\n".join(lines)


def compile_daily_log(
    date_str: str,
    vault_logs_dir: Path | None = None,
    cfg=None,
) -> str | None:
    """Finalize a day's vault log note: update frontmatter stats, add Gemma summary.

    Entries are already in the vault .md (written by log_activity during the day).
    This function reads the existing note, parses entries for stats, calls Gemma
    for tags + daily summary, and rewrites the frontmatter.

    Also handles legacy JSONL files: if a JSONL exists but no vault .md,
    converts the JSONL to vault format first.

    Args:
        date_str: Date as YYYY-MM-DD.
        vault_logs_dir: Path to vault raw/ logs directory.
        cfg: Config object.

    Returns:
        Path to the finalized note, or None if no data.
    """
    from ai_secretary.config import load_config, get_vault_logs_dir
    if cfg is None:
        cfg = load_config()
    if vault_logs_dir is None:
        vault_logs_dir = get_vault_logs_dir(cfg) / "raw"

    vault_logs_dir.mkdir(parents=True, exist_ok=True)
    note_path = vault_logs_dir / f"{date_str}.md"

    # Legacy: if JSONL exists but no vault .md, convert first
    jsonl_file = ACTIVITY_DIR / f"{date_str}.jsonl"
    if jsonl_file.exists() and not note_path.exists():
        entries = []
        for line in jsonl_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        if entries:
            body = _build_note_body(entries)
            note_path.write_text(
                f"---\ndate: '{date_str}'\ntype: activity-log\n"
                f"tags: [activity, daily-log]\n---\n\n"
                f"# Activity Log — {date_str}\n\n{body}",
                encoding="utf-8",
            )
        # Archive the JSONL
        try:
            archive_dir = ACTIVITY_DIR / "archive"
            archive_dir.mkdir(parents=True, exist_ok=True)
            jsonl_file.rename(archive_dir / jsonl_file.name)
        except OSError:
            pass

    if not note_path.exists():
        return None

    # Read the existing note
    content = note_path.read_text(encoding="utf-8")

    # Parse entries for stats
    entries = _parse_entries_from_md(note_path)
    if not entries:
        return str(note_path)

    stats = summarize_activity(entries)
    projects = list(stats.get("by_project", {}).keys())
    categories = stats.get("by_category", {})

    # Build compact text for Gemma
    entries_text_lines = []
    for e in entries:
        parts = [e.get("category", ""), e.get("summary", "")]
        if e.get("project"):
            parts.append(f"[{e['project']}]")
        if e.get("topics"):
            parts.append(f"topics: {', '.join(e['topics'])}")
        entries_text_lines.append(" | ".join(p for p in parts if p))
    entries_text = "\n".join(entries_text_lines)

    # Call Gemma for tags + summary
    extra_tags: list[str] = []
    daily_summary = ""
    try:
        from ai_secretary.llm.ollama_client import OllamaClient
        model = cfg.roles["context_builder"].model if "context_builder" in cfg.roles else "gemma4:26b"
        client = OllamaClient(model=model)
        result = client.generate(
            prompt=_SUMMARY_PROMPT.format(date=date_str, entries_text=entries_text),
            system_prompt="You generate tags and summaries. Follow the format exactly.",
            temperature=0.2,
            max_tokens=512,
            think=False,
        )
        for resp_line in result.content.strip().splitlines():
            if resp_line.startswith("TAGS:"):
                raw_tags = resp_line[5:].strip()
                extra_tags = [t.strip().lstrip("#") for t in raw_tags.split(",") if t.strip()]
            elif resp_line.startswith("SUMMARY:"):
                daily_summary = resp_line[8:].strip()
    except Exception:
        pass

    # Rebuild frontmatter with final stats
    import yaml
    all_tags = ["activity", "daily-log"] + extra_tags
    meta = {
        "date": date_str,
        "type": "activity-log",
        "projects_touched": projects,
        "total_interactions": len(entries),
        "categories": categories,
        "tags": all_tags,
    }
    new_frontmatter = "---\n" + yaml.dump(meta, default_flow_style=False, sort_keys=False).strip() + "\n---"

    # Extract body (everything after frontmatter + title)
    body_start = content.find(f"# Activity Log")
    if body_start < 0:
        body_start = content.find("\n---\n", 3)
        body_start = body_start + 5 if body_start >= 0 else 0
    body = content[body_start:]

    # Remove old summary if exists (will re-add)
    import re
    body = re.sub(r"\n## Summary\n.*$", "", body, flags=re.DOTALL).rstrip()

    # Reassemble
    parts = [new_frontmatter, "", body]
    if daily_summary:
        parts.extend(["", "", "## Summary", "", daily_summary])

    note_path.write_text("\n".join(parts) + "\n", encoding="utf-8")
    return str(note_path)


def compile_all_logs(cfg=None) -> list[str]:
    """Compile all existing JSONL logs that don't yet have vault notes.

    Returns list of generated note paths.
    """
    if not ACTIVITY_DIR.exists():
        return []

    from ai_secretary.config import load_config, get_vault_logs_dir
    if cfg is None:
        cfg = load_config()
    vault_raw_dir = get_vault_logs_dir(cfg) / "raw"
    vault_raw_dir.mkdir(parents=True, exist_ok=True)

    generated = []
    for jsonl_file in sorted(ACTIVITY_DIR.glob("*.jsonl")):
        date_str = jsonl_file.stem
        vault_note = vault_raw_dir / f"{date_str}.md"
        if vault_note.exists():
            continue  # Already compiled
        result = compile_daily_log(date_str, vault_raw_dir, cfg)
        if result:
            generated.append(result)
    return generated
