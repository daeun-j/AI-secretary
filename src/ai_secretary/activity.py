"""Activity logger for tracking user interactions across Discord and CLI.

Logs interactions as JSONL files in .env/activity/YYYY-MM-DD.jsonl.
Both MCP server (Namoo/Discord) and CLI commands use the same logger.
"""
from __future__ import annotations

import fcntl
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from ai_secretary.config import PROJECT_ROOT


def summarize_response(text: str) -> str:
    """Summarize an AI response for activity logging using local qwen3.

    Returns a 1-2 sentence summary. Falls back to truncation if
    Ollama is unavailable.
    """
    if not text or len(text) <= 300:
        return text

    try:
        from ai_secretary.llm.ollama_client import OllamaClient
        client = OllamaClient(model="qwen3:latest")
        result = client.generate(
            prompt=(
                "Summarize this AI assistant response in 1-2 sentences. "
                "Capture what was discussed/done, not how. Be concise.\n\n"
                f"{text[:3000]}"
            ),
            system_prompt="You are a concise summarizer. Output only the summary, nothing else.",
            temperature=0.1,
            max_tokens=150,
        )
        summary = result.content.strip()
        if summary:
            return summary
    except Exception:
        pass

    return text[:500]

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
    """Append an activity entry to today's log file.

    Args:
        source: Origin of interaction. Examples:
            "discord" — Namoo Discord bot interaction
            "cli:chat" — CLI chat command
            "cli:analyze" — CLI analyze command
            "cli:papers" — CLI papers search/reference
            "cli:report" — CLI report generation
            "cli:idea" — CLI idea commands
            "mcp:tool_name" — MCP tool invocation
        category: One of CATEGORIES (best-effort, unchecked).
        summary: Brief description of the interaction.
        project: Project name if applicable.
        topics: List of topic keywords.
        user_input: The user's actual message/question (full text).
        ai_response: Summarized AI response (truncated to ~300 chars).
        metadata: Additional data (e.g., paper count, command args).
    """
    ACTIVITY_DIR.mkdir(parents=True, exist_ok=True)

    entry = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "source": source,
        "category": category,
        "summary": summary,
    }
    if project:
        entry["project"] = project
    if topics:
        entry["topics"] = topics
    if user_input:
        entry["user_input"] = user_input
    if ai_response:
        entry["ai_response"] = ai_response[:500]
    if metadata:
        entry["meta"] = metadata

    log_file = ACTIVITY_DIR / f"{datetime.now().strftime('%Y-%m-%d')}.jsonl"

    line = json.dumps(entry, ensure_ascii=False) + "\n"
    with open(log_file, "a", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            f.write(line)
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def read_activity(
    days: int = 7,
    start_date: str | None = None,
    end_date: str | None = None,
) -> list[dict]:
    """Read activity entries for a date range.

    Args:
        days: Look-back window from today (default 7).
        start_date: Explicit start as YYYY-MM-DD (overrides days).
        end_date: Explicit end as YYYY-MM-DD (defaults to today).

    Returns:
        List of activity dicts, sorted by timestamp.
    """
    if not ACTIVITY_DIR.exists():
        return []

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

    entries: list[dict] = []
    current = start_dt
    from datetime import timedelta
    while current.date() <= end_dt.date():
        log_file = ACTIVITY_DIR / f"{current.strftime('%Y-%m-%d')}.jsonl"
        if log_file.exists():
            try:
                for line in log_file.read_text(encoding="utf-8").splitlines():
                    line = line.strip()
                    if line:
                        entries.append(json.loads(line))
            except (OSError, json.JSONDecodeError):
                pass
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
