"""Behavioral insights from user activity logs.

Reads JSONL activity logs and uses LLMs to generate behavioral analysis
for weekly and monthly reports.
- Weekly: qwen3 via Ollama (free, local)
- Monthly: Claude CLI (deeper qualitative analysis)

Also manages a persistent ``behavioral_profile.md`` that accumulates
longitudinal patterns across weeks/months (analogous to interest_profile.md).
"""
from __future__ import annotations

import json
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from ai_secretary.activity import read_activity, summarize_activity
from ai_secretary.config import get_user_description

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
BEHAVIORAL_PROFILE_PATH = _PROJECT_ROOT / "config" / "behavioral_profile.md"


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
# Persistent behavioral profile
# ---------------------------------------------------------------------------


def _sync_behavioral_profile_to_vault(vault_path: Path) -> None:
    """Copy behavioral profile into the vault's Agent/ folder."""
    dest = vault_path / "Agent" / "behavioral_profile.md"
    if BEHAVIORAL_PROFILE_PATH.exists():
        import shutil
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.copy2(BEHAVIORAL_PROFILE_PATH, dest)
        except OSError:
            pass


def load_behavioral_profile() -> str:
    """Load existing behavioral profile, or return empty string."""
    if BEHAVIORAL_PROFILE_PATH.exists():
        try:
            return BEHAVIORAL_PROFILE_PATH.read_text(encoding="utf-8")
        except OSError:
            pass
    return ""


def _build_focus_context(days: int) -> str:
    """Build a focus time summary from TickTick for behavioral context."""
    try:
        from ai_secretary.ticktick import get_focus_data

        now = datetime.now()
        start_dt = now - timedelta(days=days)
        start_str = start_dt.strftime("%Y%m%d")
        end_str = now.strftime("%Y%m%d")
        focus = get_focus_data(start_date=start_str, end_date=end_str)

        if not focus.get("available") or focus["total_minutes"] == 0:
            return ""

        parts: list[str] = []
        total_h = focus["total_minutes"] / 60
        parts.append(f"Total focus time: {total_h:.1f}h over {days} days ({total_h / max(days, 1):.1f}h/day avg)")

        if focus.get("by_project"):
            proj_strs = []
            for proj, mins in sorted(focus["by_project"].items(), key=lambda x: x[1], reverse=True):
                if mins > 0:
                    proj_strs.append(f"{proj}: {mins / 60:.1f}h")
            if proj_strs:
                parts.append(f"By project: {', '.join(proj_strs[:10])}")

        if focus.get("by_tag"):
            tag_strs = []
            for tag, mins in sorted(focus["by_tag"].items(), key=lambda x: x[1], reverse=True):
                if mins > 0:
                    tag_strs.append(f"{tag}: {mins / 60:.1f}h")
            if tag_strs:
                parts.append(f"By tag: {', '.join(tag_strs[:10])}")

        if focus.get("daily"):
            nonzero = [d for d in focus["daily"] if d.get("duration", 0) > 0]
            active_days = len(nonzero)
            parts.append(f"Active focus days: {active_days}/{days}")
            if nonzero:
                durations = [d["duration"] for d in nonzero]
                parts.append(
                    f"Session range: {min(durations)}–{max(durations)} min/day"
                )

        return "\n".join(parts)
    except Exception:
        return ""


def generate_behavioral_profile(
    cfg,
    days: int = 30,
) -> str:
    """Generate a fresh behavioral profile from activity logs and focus data.

    Uses Claude CLI to analyze interaction history and TickTick focus time
    to produce a structured profile of working patterns, strengths, and habits.

    Args:
        cfg: Application config.
        days: Look-back window in days (default 30).

    Returns:
        The generated profile text, or empty string on failure.
    """
    entries = read_activity(days=days)
    if len(entries) < 5:
        return ""

    context_text = _build_context(entries)
    focus_text = _build_focus_context(days)
    today = datetime.now().strftime("%Y-%m-%d")

    focus_section = ""
    if focus_text:
        focus_section = f"\n=== FOCUS TIME DATA ({days} days) ===\n{focus_text}\n"

    prompt = f"""\
Analyze this researcher's interaction history and generate a Behavioral Profile.

{context_text}
{focus_section}
Generate a Behavioral Profile in this EXACT format.

# Behavioral Profile
Last updated: {today}

## Work Patterns
(When they work, how long sessions last, preferred channels — Discord vs CLI, \
morning vs evening tendencies, weekday vs weekend patterns. \
Use focus time data to quantify actual deep work hours and consistency.)

## Research Style
(How they approach research — depth-first vs breadth-first, how they move between \
projects, reading-to-writing ratio, how they handle stuck moments)

## Strengths
(What they consistently do well — quality of questions, follow-through, \
cross-project connections, use of tools)

## Growth Areas
(Persistent patterns that could improve — procrastination tendencies, \
project neglect, shallow vs deep engagement, unbalanced focus)

## Communication Preferences
(How they interact with the AI secretary — terse vs detailed prompts, \
preferred response style, what triggers frustration or engagement)

## Active Habits
(Recurring positive behaviors to reinforce — systematic paper reading, \
regular reflections, consistent planning, etc.)

Be specific and grounded in the actual data. Every observation should trace \
to something in the log or focus data. Do not be generic.
"""

    profile = _call_claude_cli(prompt, cfg)
    if not profile:
        profile = _call_ollama(prompt, cfg)
    if not profile:
        return ""

    BEHAVIORAL_PROFILE_PATH.parent.mkdir(parents=True, exist_ok=True)
    BEHAVIORAL_PROFILE_PATH.write_text(profile, encoding="utf-8")

    vault_path = Path(cfg.vault_path)
    _sync_behavioral_profile_to_vault(vault_path)

    return profile


def update_behavioral_profile(
    cfg,
    days: int = 7,
) -> str:
    """Incrementally update the behavioral profile from recent activity.

    Like a gradient update: ADD new observations, BOOST confirmed patterns,
    KEEP everything else, DEMOTE only after extended absence of a pattern.

    Args:
        cfg: Application config.
        days: Look-back window for recent activity (default 7).

    Returns:
        The updated profile text, or empty string on failure.
    """
    current_profile = load_behavioral_profile()
    if not current_profile:
        return generate_behavioral_profile(cfg, days=30)

    entries = read_activity(days=days)
    if len(entries) < 3:
        return current_profile  # Not enough new data to update

    context_text = _build_context(entries)
    focus_text = _build_focus_context(days)
    today = datetime.now().strftime("%Y-%m-%d")

    focus_section = ""
    if focus_text:
        focus_section = f"\n=== FOCUS TIME DATA (last {days} days) ===\n{focus_text}\n"

    prompt = f"""\
Update this Behavioral Profile based on recent activity data.

CURRENT PROFILE:
{current_profile}

RECENT ACTIVITY (last {days} days):
{context_text}
{focus_section}
RULES FOR UPDATING:
- ADD: New behavioral patterns observed in recent activity (1-2 new items max)
- BOOST: Patterns confirmed by recent activity (mention more prominently)
- KEEP: Everything else stays the same
- DEMOTE: Only if a pattern has had ZERO evidence for 4+ weeks
- DO NOT dramatically change the profile — this is an incremental update
- Update "Last updated" date to {today}
- Preserve the exact section structure
Output the COMPLETE updated profile in the same format.
"""

    if days <= 7:
        updated = _call_ollama(prompt, cfg)
    else:
        updated = _call_claude_cli(prompt, cfg)
        if not updated:
            updated = _call_ollama(prompt, cfg)

    if not updated:
        return current_profile

    BEHAVIORAL_PROFILE_PATH.parent.mkdir(parents=True, exist_ok=True)
    BEHAVIORAL_PROFILE_PATH.write_text(updated, encoding="utf-8")

    vault_path = Path(cfg.vault_path)
    _sync_behavioral_profile_to_vault(vault_path)

    return updated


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
