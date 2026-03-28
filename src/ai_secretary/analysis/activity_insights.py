"""Behavioral insights from user activity logs.

Reads JSONL activity logs and uses LLMs to generate behavioral analysis
for weekly and monthly reports.
- Weekly: qwen3 via Ollama (free, local)
- Monthly: Claude CLI (deeper qualitative analysis)
"""
from __future__ import annotations

import json
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from ai_secretary.activity import read_activity, summarize_activity
from ai_secretary.config import get_user_description


def generate_weekly_insights(
    cfg,
    end_date: str | None = None,
) -> str:
    """Generate behavioral insights for the past week using qwen3.

    Returns:
        Markdown string with behavioral insights, or empty string
        if insufficient data.
    """
    now = datetime.now()
    if end_date:
        end_dt = datetime.strptime(end_date, "%Y-%m-%d")
    else:
        end_dt = now
    start_dt = end_dt - timedelta(days=7)

    entries = read_activity(
        start_date=start_dt.strftime("%Y-%m-%d"),
        end_date=end_dt.strftime("%Y-%m-%d"),
    )

    if len(entries) < 3:
        return ""

    context_text = _build_context(entries)
    prompt = (
        f"You are analyzing {get_user_description(cfg)}'s research activity for the past week. "
        "Based on the activity log below, provide a brief behavioral analysis.\n\n"
        "Write in markdown with these sections:\n\n"
        "### Work Patterns\n"
        "When and how they work (time distribution, preferred channels, session lengths). "
        "Note any patterns — e.g., heavy Discord use vs CLI, morning vs evening work.\n\n"
        "### Focus Distribution\n"
        "Which projects got attention, which were neglected. "
        "Is the distribution aligned with their deadlines and priorities?\n\n"
        "### Habits & Observations\n"
        "2-3 specific observations about their research habits this week. "
        "What went well? What could improve? Be constructive and specific.\n\n"
        "Keep each section to 2-4 bullet points. Be direct, not generic.\n\n"
        f"DATA:\n{context_text}"
    )

    return _call_ollama(prompt, cfg)


def generate_monthly_insights(
    cfg,
    end_date: str | None = None,
) -> str:
    """Generate deeper behavioral analysis for the past month using Claude CLI.

    Returns:
        Markdown string with research growth analysis, or empty string.
    """
    now = datetime.now()
    if end_date:
        end_dt = datetime.strptime(end_date, "%Y-%m-%d")
    else:
        end_dt = now
    start_dt = end_dt - timedelta(days=30)

    entries = read_activity(
        start_date=start_dt.strftime("%Y-%m-%d"),
        end_date=end_dt.strftime("%Y-%m-%d"),
    )

    if len(entries) < 5:
        return ""

    context_text = _build_context(entries)
    prompt = (
        f"You are analyzing {get_user_description(cfg)}'s research activity for the past month. "
        "Based on the activity log below, provide a deeper behavioral analysis.\n\n"
        "The log includes their actual messages and AI responses — use these to "
        "understand HOW they think, not just WHAT they did.\n\n"
        "Write in markdown with these sections:\n\n"
        "### Research Rhythm\n"
        "Overall work patterns over the month — consistency, intensity trends, "
        "active vs inactive periods. How sustainable is this pace?\n\n"
        "### Strengths\n"
        "What the student does well based on their interaction patterns. "
        "Look at the quality of their questions, how they follow up, "
        "whether they connect ideas across projects.\n\n"
        "### Growth Areas\n"
        "Where there's room for improvement. Be specific — cite actual "
        "examples from the log. Focus on patterns, not one-off events.\n\n"
        "### Recommendations\n"
        "3-5 specific, actionable recommendations for the coming month. "
        "Tie each to observed patterns.\n\n"
        "Keep each section to 3-5 bullet points. Be honest but constructive.\n\n"
        f"DATA:\n{context_text}"
    )

    return _call_claude_cli(prompt, cfg)


# ---------------------------------------------------------------------------
# Context builder
# ---------------------------------------------------------------------------


def _build_context(entries: list[dict]) -> str:
    """Build a rich context string from activity entries."""
    stats = summarize_activity(entries)

    parts: list[str] = []

    parts.append("=== ACTIVITY STATISTICS ===")
    parts.append(f"Total interactions: {stats['total']}")
    parts.append(f"Active days: {stats['active_days']}")
    parts.append(f"By source: {json.dumps(stats['by_source'])}")
    parts.append(f"By category: {json.dumps(stats['by_category'])}")
    parts.append(f"By project: {json.dumps(stats['by_project'])}")
    if stats["topics"]:
        parts.append(f"Top topics: {json.dumps(stats['topics'])}")

    parts.append("\n=== INTERACTION LOG (chronological) ===")
    for e in entries:
        ts = e.get("ts", "?")[:16]
        src = e.get("source", "?")
        cat = e.get("category", "?")
        proj = e.get("project", "")
        proj_str = f" [{proj}]" if proj else ""

        # Include user input and AI response when available
        user_in = e.get("user_input", "")
        ai_out = e.get("ai_response", "")

        if user_in:
            parts.append(f"{ts} | {src} | {cat}{proj_str}")
            parts.append(f"  User: {user_in}")
            if ai_out:
                parts.append(f"  AI: {ai_out}")
        else:
            summary = e.get("summary", "")
            parts.append(f"{ts} | {src} | {cat} | {summary}{proj_str}")

    return "\n".join(parts)


# ---------------------------------------------------------------------------
# LLM backends
# ---------------------------------------------------------------------------

_SYSTEM_PROMPT = (
    "You are a research advisor analyzing a student's work patterns. "
    "You have access to their interaction logs with an AI research secretary. "
    "Be concise, specific, and constructive. Use evidence from the data. "
    "Never be generic — every point should be tied to something in the log. "
    "Output only markdown, no preamble."
)


def _call_ollama(prompt: str, cfg) -> str:
    """Call qwen3 via Ollama for weekly analysis."""
    try:
        from ai_secretary.llm.ollama_client import OllamaClient

        model = "qwen3:latest"
        if hasattr(cfg, "roles") and "context_builder" in cfg.roles:
            role_cfg = cfg.roles["context_builder"]
            if role_cfg.provider == "ollama":
                model = role_cfg.model

        client = OllamaClient(model=model)
        response = client.generate(
            prompt=prompt,
            system_prompt=_SYSTEM_PROMPT,
            temperature=0.4,
            max_tokens=2048,
        )
        return response.content or ""
    except Exception:
        return ""


def _call_claude_cli(prompt: str, cfg) -> str:
    """Call Claude CLI for monthly analysis (deeper qualitative insights)."""
    try:
        from ai_secretary.chat.backend import create_backend

        backend = create_backend("claude", cfg)
        if not backend.is_available():
            # Fall back to ollama if Claude CLI not available
            return _call_ollama(prompt, cfg)

        # Write system prompt to temp file
        tmp = tempfile.NamedTemporaryFile(
            mode="w", suffix=".md", prefix="activity-monthly-",
            delete=False, encoding="utf-8",
        )
        tmp.write(_SYSTEM_PROMPT)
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
            if text.lower().startswith("error:"):
                return _call_ollama(prompt, cfg)
            return text
        finally:
            system_path.unlink(missing_ok=True)

    except Exception:
        return _call_ollama(prompt, cfg)
