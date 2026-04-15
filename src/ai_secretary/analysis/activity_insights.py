"""Behavioral insights from user activity logs.

Reads JSONL activity logs and uses LLMs to generate behavioral analysis
for weekly and monthly reports.
- Weekly: Gemma 4 26B via Ollama (free, local)
- Monthly: Claude-directed Gemma pre-digest → Claude CLI synthesis

Monthly rebuild uses a 4-step pipeline:
  1. Claude reads current profile + most recent week's raw logs
  2. Claude generates a focus prompt telling Gemma what to extract
  3. Gemma digests each older week's raw logs guided by the focus prompt
  4. Claude rebuilds the profile from focused digests + current week raw + structured data

Also manages a persistent ``behavioral_profile.md`` that accumulates
longitudinal patterns across weeks/months (analogous to interest_profile.md).
"""
from __future__ import annotations

import json
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from ai_secretary.activity import read_activity, summarize_activity
from ai_secretary.config import get_user_description, get_behavioral_profile_path


def _get_profile_path(cfg=None) -> Path:
    """Get behavioral profile path from config, with fallback."""
    if cfg is not None:
        return get_behavioral_profile_path(cfg)
    # Fallback for load_behavioral_profile() calls without cfg
    from ai_secretary.config import load_config
    try:
        return get_behavioral_profile_path(load_config())
    except Exception:
        # Last resort: old location
        _root = Path(__file__).resolve().parent.parent.parent.parent
        return _root / "config" / "behavioral_profile.md"


def generate_weekly_insights(
    cfg,
    end_date: str | None = None,
) -> str:
    """Generate behavioral insights for the past week using local LLM.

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


def load_behavioral_profile(cfg=None) -> str:
    """Load existing behavioral profile from vault, or return empty string."""
    path = _get_profile_path(cfg)
    if path.exists():
        try:
            return path.read_text(encoding="utf-8")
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


def _build_calendar_context(days: int) -> str:
    """Build a calendar summary for behavioral context."""
    try:
        from ai_secretary.calendar import get_upcoming_events, is_available

        if not is_available():
            return ""

        events = get_upcoming_events(days=days)
        if not events:
            return ""

        parts: list[str] = []
        total_meetings = len(events)
        parts.append(f"Total meetings/events: {total_meetings} over {days} days")

        # Count meetings per day and calculate hours
        from collections import defaultdict
        day_events: dict[str, list[dict]] = defaultdict(list)
        total_meeting_hours = 0.0
        for ev in events:
            start_str = ev.get("start", "")
            end_str = ev.get("end", "")
            day_key = start_str[:10] if start_str else "unknown"
            day_events[day_key].append(ev)

            # Estimate duration if start/end are available
            if start_str and end_str and not ev.get("all_day"):
                try:
                    s = datetime.fromisoformat(start_str)
                    e = datetime.fromisoformat(end_str)
                    total_meeting_hours += (e - s).total_seconds() / 3600
                except (ValueError, TypeError):
                    pass

        active_days = len(day_events)
        if active_days > 0:
            avg_hours = total_meeting_hours / days
            parts.append(f"Avg meeting hours/day: {avg_hours:.1f}h")
            meetings_per_day = {d: len(evs) for d, evs in day_events.items()}
            heavy = [d for d, c in meetings_per_day.items() if c >= 3]
            free_days = days - active_days
            if heavy:
                parts.append(f"Heavy meeting days (3+): {', '.join(sorted(heavy))}")
            parts.append(f"Meeting-free days: {free_days}/{days}")

        return "\n".join(parts)
    except Exception:
        return ""


def _build_task_context(days: int) -> str:
    """Build a task management summary from TickTick for behavioral context."""
    try:
        from ai_secretary.ticktick import (
            get_all_tasks,
            get_completed_tasks,
            get_overdue_tasks,
            is_configured,
        )

        if not is_configured():
            return ""

        parts: list[str] = []

        # Active tasks
        active = get_all_tasks()
        parts.append(f"Active tasks: {len(active)}")

        # Overdue tasks
        overdue = get_overdue_tasks()
        parts.append(f"Overdue tasks: {len(overdue)}")
        if overdue:
            now = datetime.now()
            overdue_details: list[str] = []
            for t in overdue[:10]:
                title = t.get("title", "Untitled")
                due_str = t.get("dueDate", "")
                days_late = "?"
                if due_str:
                    try:
                        due_dt = datetime.fromisoformat(
                            due_str.replace("+0000", "+00:00") if "+0000" in due_str else due_str
                        )
                        days_late = str((now - due_dt.replace(tzinfo=None)).days)
                    except (ValueError, TypeError):
                        pass
                overdue_details.append(f"  - {title} ({days_late} days overdue)")
            parts.extend(overdue_details)

        # Completed tasks in window
        completed = get_completed_tasks(days=days)
        parts.append(f"Tasks completed (last {days} days): {len(completed)}")

        # Completion velocity
        if days > 0:
            velocity = len(completed) / days
            parts.append(f"Completion velocity: {velocity:.1f} tasks/day")

        return "\n".join(parts)
    except Exception:
        return ""


def _build_vault_context(days: int) -> str:
    """Build a reading/annotation summary from the Obsidian vault."""
    try:
        from ai_secretary.config import load_config
        from ai_secretary.interests import scan_recent_annotations

        cfg = load_config()
        vault_path = Path(cfg.vault_path)

        annotations = scan_recent_annotations(vault_path, days=days)
        if not annotations:
            return ""

        parts: list[str] = []
        parts.append(f"Papers read/annotated (last {days} days): {len(annotations)}")

        # Which folders got new papers (shows topic focus)
        from collections import Counter
        folder_counts = Counter(a["folder"] for a in annotations if a.get("folder"))
        if folder_counts:
            folder_strs = [f"{f}: {c}" for f, c in folder_counts.most_common(10)]
            parts.append(f"Topic folders with activity: {', '.join(folder_strs)}")

        # Recent titles for context
        recent_titles = [a["title"] for a in annotations[:10]]
        if recent_titles:
            parts.append(f"Recent papers: {', '.join(recent_titles)}")

        return "\n".join(parts)
    except Exception:
        return ""


_PROFILE_FORMAT_TEMPLATE = """\
# Behavioral Profile
Last updated: {today}

## Work Patterns
(When they work, how long sessions last, preferred channels — Discord vs CLI, \
morning vs evening tendencies, weekday vs weekend patterns. \
Use focus time data to quantify actual deep work hours and consistency. \
Cross-reference with calendar — are meetings fragmenting deep work blocks?)

## Research Style
(How they approach research — depth-first vs breadth-first, how they move between \
projects, reading-to-writing ratio, how they handle stuck moments. \
Cross-reference vault reading patterns with focus time allocation.)

## Strengths
(What they consistently do well — quality of questions, follow-through, \
cross-project connections, use of tools)

## Weaknesses & Coaching Triggers
(Direct, honest assessment of persistent problem patterns. For EACH weakness, \
provide a concrete coaching trigger — a specific condition that should prompt \
the AI secretary to intervene. Format each as:)
- **[Weakness name]**: [Description grounded in data]
  → Trigger: [Specific condition and suggested intervention]

(Examples of what to look for: writing avoidance despite heavy reading, \
project drift/neglect, overdue task accumulation, meeting overload crushing \
deep work, inconsistent planning, shallow engagement with papers, \
procrastination patterns visible in timing data)

## Expertise Map
(Topics where the user is expert vs intermediate vs learning, based on \
the depth and sophistication of their questions and discussions. \
This helps the AI secretary calibrate explanation depth per topic.)
- Expert: [topics where questions show deep knowledge]
- Intermediate: [topics with solid but not expert engagement]
- Learning: [topics where questions are foundational]

## Communication Preferences
(How they interact with the AI secretary — terse vs detailed prompts, \
preferred response style, what triggers frustration or engagement. \
Include explanation preferences: do they want equations, analogies, \
code examples? How technical should responses be by default?)

## Timing Awareness
(How behavior varies by time of day and day of week. \
Cross-reference calendar, focus time, and interaction timing to identify: \
when they do deep work, when they're in meeting mode, when they're winding down. \
This tells the AI secretary how to calibrate response length and proactivity.)

## Proactive Behavior Rules
(Based on ALL the data, define 3-5 specific rules for when the AI secretary \
should proactively intervene vs stay passive. Each rule should specify: \
the signal pattern, the threshold, and the suggested action. \
Cross-reference multiple data sources for each rule.)

## Active Habits
(Recurring positive behaviors to reinforce — systematic paper reading, \
regular reflections, consistent planning, etc.)
"""


def _split_entries_by_week(
    entries: list[dict],
    days: int,
) -> list[tuple[str, list[dict]]]:
    """Split activity entries into weekly buckets.

    Returns list of (week_label, entries) sorted oldest-first.
    The most recent (partial) week comes last.
    """
    if not entries:
        return []

    now = datetime.now()
    start = now - timedelta(days=days)
    weeks: dict[str, list[dict]] = {}

    for entry in entries:
        ts = entry.get("ts", "")
        if not ts:
            continue
        try:
            dt = datetime.fromisoformat(ts)
        except (ValueError, TypeError):
            continue
        # Week number relative to start
        week_offset = (dt - start).days // 7
        week_start = start + timedelta(weeks=week_offset)
        week_end = week_start + timedelta(days=6)
        label = f"{week_start.strftime('%Y-%m-%d')} to {week_end.strftime('%Y-%m-%d')}"
        weeks.setdefault(label, []).append(entry)

    return sorted(weeks.items(), key=lambda x: x[0])


def _generate_focus_prompt(
    current_profile: str,
    recent_raw: str,
    cfg,
) -> str:
    """Step 2: Claude generates a focus prompt for Gemma's weekly digests.

    Claude reads the current profile + most recent week's raw logs and
    produces specific questions/focus areas for Gemma to extract from
    older weeks' logs.
    """
    prompt = f"""\
You are preparing to rebuild a researcher's behavioral profile. You have the
current profile and the most recent week's raw interaction logs.

Your task: generate a FOCUS PROMPT that will guide a local LLM (Gemma) to
extract the most relevant behavioral signals from older weeks' raw logs.

CURRENT PROFILE:
{current_profile}

MOST RECENT WEEK'S RAW LOGS (for reference — what's happening now):
{recent_raw[:4000]}

Generate a focus prompt with 8-12 specific extraction questions. The prompt
should tell Gemma EXACTLY what to look for in each week's logs. Be specific
and tie questions to the current profile state.

Structure your output as a single prompt that starts with "FOCUS AREAS:" and
lists numbered questions. Examples of good focus questions:
- "Did the user show writing avoidance? Count interactions that were reading
  vs writing vs analysis. Quote any messages showing resistance to writing."
- "Track project switching — which projects were active each day? Were there
  days with 3+ project switches (fragmentation signal)?"
- "Look for signs of [specific weakness from profile] improving or worsening.
  Quote specific interactions that show this."
- "How did the user react to AI suggestions? Did they accept, push back, or
  ignore? What does this reveal about communication preferences?"
- "What times of day show the deepest engagement (long messages, follow-up
  questions, technical depth)?"

RULES:
- Reference specific weaknesses, strengths, and patterns from the current profile
- Ask for QUOTES from the raw logs, not just summaries — quotes preserve how the user thinks
- Include at least 2 questions about whether existing profile observations still hold
- Include at least 2 questions looking for NEW patterns not yet in the profile
- Keep it actionable — Gemma should know exactly what to extract
- Output ONLY the focus prompt, nothing else
"""
    result = _call_claude_cli(prompt, cfg)
    if not result:
        # Fallback: generic focus prompt if Claude is unavailable
        result = (
            "FOCUS AREAS:\n"
            "1. What projects did the user work on? How much time on each?\n"
            "2. What times of day show the most engagement?\n"
            "3. What was the reading-to-writing ratio?\n"
            "4. Were there signs of procrastination or avoidance?\n"
            "5. How did the user respond to AI suggestions?\n"
            "6. What topics generated the deepest discussions?\n"
            "7. Were there any frustration signals or communication pattern changes?\n"
            "8. Quote any messages that reveal how the user thinks about their research.\n"
        )
    return result


def _digest_week_with_gemma(
    week_label: str,
    entries: list[dict],
    focus_prompt: str,
    cfg,
) -> str:
    """Step 3: Gemma digests one week's raw logs guided by Claude's focus prompt.

    Returns a focused weekly digest (not a generic summary).
    """
    raw_context = _build_context(entries)
    stats = summarize_activity(entries)

    prompt = f"""\
You are analyzing one week of a researcher's interaction logs with their AI
research secretary. Extract behavioral signals guided by the focus areas below.

WEEK: {week_label}
STATS: {stats['total']} interactions, {stats['active_days']} active days
Projects: {json.dumps(stats.get('by_project', {}))}
Categories: {json.dumps(stats.get('by_category', {}))}

{focus_prompt}

RAW INTERACTION LOG:
{raw_context}

OUTPUT FORMAT:
For each focus area, provide a brief answer (2-4 sentences) with specific
evidence. QUOTE the user's actual words when they reveal thinking patterns,
reactions, or preferences. If a focus area has no relevant data this week,
say "No signal this week."

Start with a 1-line week summary, then address each focus area.
"""
    result = _call_ollama(prompt, cfg)
    if not result:
        # Fallback: return raw stats if Gemma fails
        result = (
            f"Week {week_label}: {stats['total']} interactions, "
            f"{stats['active_days']} active days. "
            f"Projects: {json.dumps(stats.get('by_project', {}))}. "
            f"(Gemma digest failed — raw stats only)"
        )

    # Save digest to vault summary directory
    try:
        from ai_secretary.config import get_vault_logs_dir
        summary_dir = get_vault_logs_dir(cfg) / "summary"
        summary_dir.mkdir(parents=True, exist_ok=True)
        # Use week start date as filename
        week_start = week_label.split(" to ")[0] if " to " in week_label else week_label
        summary_path = summary_dir / f"week_{week_start}.md"
        summary_content = (
            f"---\ntype: weekly-digest\nweek: \"{week_label}\"\n"
            f"interactions: {stats['total']}\nactive_days: {stats['active_days']}\n"
            f"tags: [weekly-digest, activity-summary]\n---\n\n"
            f"# Weekly Digest — {week_label}\n\n{result}\n"
        )
        from ai_secretary.vault.wikilinks import write_vault_md
        write_vault_md(summary_path, summary_content)
    except Exception:
        pass  # Saving summary is best-effort

    return result


def generate_behavioral_profile(
    cfg,
    days: int = 30,
) -> str:
    """Generate a fresh behavioral profile using Claude-directed Gemma pre-digest.

    4-step pipeline:
      1. Load current profile + split activity into weeks
      2. Claude generates a focus prompt for Gemma based on current profile
      3. Gemma digests each older week's logs guided by the focus prompt
      4. Claude rebuilds the profile from focused digests + current week raw
         + structured data (focus time, calendar, tasks, vault)

    Falls back to single-pass Claude if there's no existing profile or
    insufficient data for the multi-step pipeline.

    Args:
        cfg: Application config.
        days: Look-back window in days (default 30).

    Returns:
        The generated profile text, or empty string on failure.
    """
    entries = read_activity(days=days)
    if len(entries) < 5:
        return ""

    today = datetime.now().strftime("%Y-%m-%d")
    current_profile = load_behavioral_profile()

    # Structured data (compact, goes directly to Claude)
    focus_text = _build_focus_context(days)
    calendar_text = _build_calendar_context(days)
    task_text = _build_task_context(days)
    vault_text = _build_vault_context(days)

    structured_sections = ""
    if focus_text:
        structured_sections += f"\n=== FOCUS TIME DATA ({days} days) ===\n{focus_text}\n"
    if calendar_text:
        structured_sections += f"\n=== CALENDAR DATA ({days} days) ===\n{calendar_text}\n"
    if task_text:
        structured_sections += f"\n=== TASK DATA ({days} days) ===\n{task_text}\n"
    if vault_text:
        structured_sections += f"\n=== VAULT / READING DATA ({days} days) ===\n{vault_text}\n"

    # Split entries into weeks
    weekly_buckets = _split_entries_by_week(entries, days)

    # Use multi-step pipeline if we have a profile and multiple weeks
    if current_profile and len(weekly_buckets) >= 2:
        profile = _generate_profile_multistep(
            cfg, weekly_buckets, current_profile,
            structured_sections, today,
        )
    else:
        # First-time generation or single week: send everything to Claude
        context_text = _build_context(entries)
        profile = _generate_profile_single_pass(
            cfg, context_text, structured_sections, today,
        )

    if not profile:
        return ""

    profile_path = _get_profile_path(cfg)
    profile_path.parent.mkdir(parents=True, exist_ok=True)
    from ai_secretary.vault.wikilinks import write_vault_md
    write_vault_md(profile_path, profile)

    return profile


def _generate_profile_multistep(
    cfg,
    weekly_buckets: list[tuple[str, list[dict]]],
    current_profile: str,
    structured_sections: str,
    today: str,
) -> str:
    """Multi-step profile rebuild: Claude directs → Gemma digests → Claude synthesizes."""

    # The most recent week stays raw (freshest signal for Claude)
    recent_label, recent_entries = weekly_buckets[-1]
    recent_raw = _build_context(recent_entries)
    older_weeks = weekly_buckets[:-1]

    # --- Step 2: Claude generates focus prompt ---
    focus_prompt = _generate_focus_prompt(current_profile, recent_raw, cfg)

    # --- Step 3: Gemma digests each older week ---
    weekly_digests: list[str] = []
    for week_label, week_entries in older_weeks:
        if len(week_entries) < 2:
            # Too few entries to digest — include raw
            stats = summarize_activity(week_entries)
            weekly_digests.append(
                f"### {week_label} ({stats['total']} interactions)\n"
                f"(Sparse week — raw data)\n{_build_context(week_entries)}"
            )
            continue
        digest = _digest_week_with_gemma(week_label, week_entries, focus_prompt, cfg)
        weekly_digests.append(f"### {week_label}\n{digest}")

    digests_text = "\n\n".join(weekly_digests)

    # --- Step 4: Claude synthesizes ---
    prompt = f"""\
Rebuild this researcher's Behavioral Profile using the data below.

You have:
1. The CURRENT PROFILE (from last month — may be outdated)
2. FOCUSED WEEKLY DIGESTS (older weeks, pre-analyzed by a local LLM guided
   by your focus prompt — contains extracted behavioral signals and quotes)
3. THIS WEEK'S RAW LOGS (most recent, unprocessed — your freshest signal)
4. STRUCTURED DATA (focus time, calendar, tasks, vault — already compact)

=== CURRENT PROFILE ===
{current_profile}

=== FOCUSED WEEKLY DIGESTS (older weeks) ===
{digests_text}

=== THIS WEEK'S RAW INTERACTION LOG ===
{recent_raw}

{structured_sections}

REBUILD the profile using this EXACT format:
{_PROFILE_FORMAT_TEMPLATE.format(today=today)}

CRITICAL INSTRUCTIONS:
- Use the weekly digests to identify TRENDS across weeks (improving, worsening, stable)
- Use this week's raw logs for the freshest, most detailed behavioral signals
- Cross-reference across all data sources — the value is in SYNTHESIS
- Compare against the current profile: what changed? What stayed the same?
- Every observation should trace to specific evidence from the data
- For Weaknesses & Coaching Triggers: only ADD new ones with strong multi-source evidence;
  mark existing ones as improving/stable/worsening based on weekly trends
- Be specific and grounded. Do not be generic.
"""

    profile = _call_claude_cli(prompt, cfg)
    if not profile:
        # Fallback: try with just recent data
        context_text = _build_context(
            [e for _, entries in weekly_buckets for e in entries]
        )
        profile = _generate_profile_single_pass(
            cfg, context_text, structured_sections, today,
        )
    return profile


def _generate_profile_single_pass(
    cfg,
    context_text: str,
    structured_sections: str,
    today: str,
) -> str:
    """Single-pass profile generation (first time or fallback)."""
    prompt = f"""\
Analyze this researcher's interaction history and generate a Behavioral Profile.

{context_text}
{structured_sections}
Generate a Behavioral Profile in this EXACT format:
{_PROFILE_FORMAT_TEMPLATE.format(today=today)}

CRITICAL INSTRUCTION: Cross-reference across data sources. Do NOT just describe \
each data source separately. The value is in SYNTHESIS — e.g., "heavy meeting \
weeks correlate with task overdue spikes" or "reading bursts happen on low-meeting \
days but writing doesn't follow." Every observation should connect 2+ data sources \
when possible.

Be specific and grounded in the actual data. Every observation should trace \
to something in the logs, focus data, calendar, tasks, or vault. Do not be generic.
"""

    profile = _call_claude_cli(prompt, cfg)
    if not profile:
        profile = _call_ollama(prompt, cfg)
    return profile or ""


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
    calendar_text = _build_calendar_context(days)
    task_text = _build_task_context(days)
    vault_text = _build_vault_context(days)
    today = datetime.now().strftime("%Y-%m-%d")

    focus_section = ""
    if focus_text:
        focus_section = f"\n=== FOCUS TIME DATA (last {days} days) ===\n{focus_text}\n"

    calendar_section = ""
    if calendar_text:
        calendar_section = f"\n=== CALENDAR DATA (last {days} days) ===\n{calendar_text}\n"

    task_section = ""
    if task_text:
        task_section = f"\n=== TASK DATA (last {days} days) ===\n{task_text}\n"

    vault_section = ""
    if vault_text:
        vault_section = f"\n=== VAULT / READING DATA (last {days} days) ===\n{vault_text}\n"

    prompt = f"""\
Update this Behavioral Profile based on recent activity data.

CURRENT PROFILE:
{current_profile}

RECENT ACTIVITY (last {days} days):
{context_text}
{focus_section}{calendar_section}{task_section}{vault_section}
RULES FOR UPDATING:
- ADD: New behavioral patterns observed in recent activity (1-2 new items max)
- BOOST: Patterns confirmed by recent activity (mention more prominently)
- KEEP: Everything else stays the same
- DEMOTE: Only if a pattern has had ZERO evidence for 4+ weeks
- DO NOT dramatically change the profile — this is an incremental update
- Update "Last updated" date to {today}
- The profile now includes these sections: Work Patterns, Research Style, Strengths, \
Weaknesses & Coaching Triggers, Expertise Map, Communication Preferences, \
Timing Awareness, Proactive Behavior Rules, Active Habits
- Cross-reference data sources in your analysis — don't describe each source in isolation
- For Weaknesses & Coaching Triggers: only ADD a new weakness if strong multi-source evidence exists; \
only REMOVE if the pattern has been absent for 4+ weeks
- For Expertise Map: update only when question sophistication clearly shifts
- For Proactive Behavior Rules: refine thresholds based on what triggers actually worked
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

    profile_path = _get_profile_path(cfg)
    profile_path.parent.mkdir(parents=True, exist_ok=True)
    from ai_secretary.vault.wikilinks import write_vault_md
    write_vault_md(profile_path, updated)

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
    """Call local LLM via Ollama for weekly analysis."""
    try:
        from ai_secretary.llm.ollama_client import OllamaClient

        model = "gemma4:26b"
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
