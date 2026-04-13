"""Google Calendar integration via gws CLI (Google Workspace CLI).

Uses `gws calendar` commands to fetch today's events and upcoming schedule.
Requires: `gws auth setup` to be completed first.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from datetime import datetime, timedelta


def is_available() -> bool:
    """Check if gws CLI is installed."""
    return shutil.which("gws") is not None


def _now_rfc3339() -> str:
    """Get current time in RFC3339 format with timezone offset."""
    from datetime import timezone
    return datetime.now(timezone.utc).astimezone().isoformat()


def _date_rfc3339(dt: datetime) -> str:
    """Convert naive datetime to RFC3339 with local timezone offset."""
    from datetime import timezone
    local_tz = datetime.now(timezone.utc).astimezone().tzinfo
    return dt.replace(tzinfo=local_tz, microsecond=0).isoformat()


def get_todays_events() -> list[dict]:
    """Get today's calendar events.

    Returns list of {"summary": ..., "start": ..., "end": ..., "calendar": ..., "all_day": bool}
    sorted by start time.
    """
    now = datetime.now()
    today_start = _date_rfc3339(now.replace(hour=0, minute=0, second=0))
    today_end = _date_rfc3339((now + timedelta(days=1)).replace(hour=0, minute=0, second=0))

    return _fetch_events(today_start, today_end)


def get_upcoming_events(days: int = 7) -> list[dict]:
    """Get events for the next N days."""
    now = datetime.now()
    start = _date_rfc3339(now.replace(microsecond=0))
    end = _date_rfc3339(now + timedelta(days=days))

    return _fetch_events(start, end)


def _get_calendar_ids() -> list[str]:
    """Return calendar IDs from config, falling back to ['primary']."""
    try:
        from ai_secretary.config import load_config
        cfg = load_config()
        if cfg.calendar_ids:
            return cfg.calendar_ids
    except Exception:
        pass
    return ["primary"]


def _fetch_events(time_min: str, time_max: str) -> list[dict]:
    """Fetch calendar events via gws CLI from all relevant calendars."""
    if not is_available():
        return []

    calendar_ids = _get_calendar_ids()
    items: list[dict] = []

    for cal_id in calendar_ids:
        params = json.dumps({
            "calendarId": cal_id,
            "timeMin": time_min,
            "timeMax": time_max,
            "singleEvents": True,
            "orderBy": "startTime",
        })

        try:
            result = subprocess.run(
                ["gws", "calendar", "events", "list", "--params", params],
                capture_output=True, text=True, timeout=15,
            )
            if result.returncode != 0:
                continue

            output = result.stdout.strip()
            json_start = output.find("{")
            if json_start == -1:
                continue

            data = json.loads(output[json_start:])
            for item in data.get("items", []):
                item["_calendar_id"] = cal_id
            items.extend(data.get("items", []))

        except (subprocess.TimeoutExpired, json.JSONDecodeError, OSError):
            continue

    events = []
    for item in items:
        summary = item.get("summary", "(no title)")

        # Parse start time
        start_raw = item.get("start", {})
        end_raw = item.get("end", {})
        all_day = "date" in start_raw and "dateTime" not in start_raw

        if all_day:
            start_str = start_raw.get("date", "")
            end_str = end_raw.get("date", "")
            start_time = ""
            end_time = ""
        else:
            start_dt_str = start_raw.get("dateTime", "")
            end_dt_str = end_raw.get("dateTime", "")
            try:
                # Normalize to system local time before formatting — events
                # from non-primary calendars may arrive in UTC (trailing 'Z')
                # while others use a fixed offset; strftime would otherwise
                # report wall-clock time in the source tz, not local.
                start_dt = datetime.fromisoformat(start_dt_str).astimezone()
                end_dt = datetime.fromisoformat(end_dt_str).astimezone()
                start_time = start_dt.strftime("%H:%M")
                end_time = end_dt.strftime("%H:%M")
                start_str = start_dt.isoformat()
                end_str = end_dt.isoformat()
            except ValueError:
                start_time = ""
                end_time = ""
                start_str = start_dt_str
                end_str = end_dt_str

        # Get calendar name from organizer, displayName, or calendar ID
        calendar_name = (
            item.get("organizer", {}).get("displayName")
            or item.get("_calendar_id", "")
        )

        events.append({
            "summary": summary,
            "start": start_str,
            "end": end_str,
            "start_time": start_time,
            "end_time": end_time,
            "all_day": all_day,
            "calendar": calendar_name,
            "location": item.get("location", ""),
        })

    # Sort by start time: all-day events first, then timed events
    events.sort(key=lambda e: (not e["all_day"], e["start_time"] or "00:00", e["start"]))
    return events


def compute_available_hours(
    events: list[dict],
    work_start: int = 9,
    work_end: int = 22,
) -> tuple[float, list[tuple[str, str]]]:
    """Compute available (free) hours within working hours from calendar events.

    Working hours are work_start:00 to work_end:00 (default 9am-10pm).
    Lunch, dinner, and other blocked time should already be in the calendar.

    Args:
        events: List of event dicts from get_todays_events().
        work_start: Start of working hours (24h format, default 9).
        work_end: End of working hours (24h format, default 22).

    Returns:
        Tuple of (total_free_hours, list of (start_time_str, end_time_str) free slots).
    """
    total_minutes = (work_end - work_start) * 60

    # Collect busy intervals as (start_minute, end_minute) relative to midnight
    busy: list[tuple[int, int]] = []
    for e in events:
        if e["all_day"]:
            continue
        if not e["start_time"] or not e["end_time"]:
            continue
        try:
            sh, sm = map(int, e["start_time"].split(":"))
            eh, em = map(int, e["end_time"].split(":"))
            start_min = sh * 60 + sm
            end_min = eh * 60 + em
            # Clamp to working hours
            start_min = max(start_min, work_start * 60)
            end_min = min(end_min, work_end * 60)
            if start_min < end_min:
                busy.append((start_min, end_min))
        except (ValueError, AttributeError):
            continue

    if not busy:
        start_str = f"{work_start:02d}:00"
        end_str = f"{work_end:02d}:00"
        return total_minutes / 60, [(start_str, end_str)]

    # Merge overlapping intervals
    busy.sort()
    merged: list[tuple[int, int]] = [busy[0]]
    for s, e in busy[1:]:
        if s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))

    # Compute free slots
    free_slots: list[tuple[str, str]] = []
    cursor = work_start * 60
    for bs, be in merged:
        if cursor < bs:
            sh, sm = divmod(cursor, 60)
            eh, em = divmod(bs, 60)
            free_slots.append((f"{sh:02d}:{sm:02d}", f"{eh:02d}:{em:02d}"))
        cursor = max(cursor, be)
    if cursor < work_end * 60:
        sh, sm = divmod(cursor, 60)
        free_slots.append((f"{sh:02d}:{sm:02d}", f"{work_end:02d}:00"))

    busy_minutes = sum(e - s for s, e in merged)
    free_hours = (total_minutes - busy_minutes) / 60
    return free_hours, free_slots


def format_events_for_report(events: list[dict]) -> str:
    """Format calendar events as markdown for the daily report."""
    if not events:
        return ""

    lines = ["## Today's Schedule\n"]

    timed_events = [e for e in events if not e["all_day"]]
    all_day_events = [e for e in events if e["all_day"]]

    if timed_events:
        for e in timed_events:
            time_str = f"{e['start_time']}-{e['end_time']}" if e['start_time'] else ""
            location = f" @ {e['location']}" if e.get("location") else ""
            lines.append(f"- {time_str} {e['summary']}{location}")

    if all_day_events:
        lines.append("")
        for e in all_day_events:
            lines.append(f"- (all day) {e['summary']}")

    # Available hours computation
    free_hours, free_slots = compute_available_hours(events)
    lines.append("")
    lines.append(f"Available: {free_hours:.1f}h free today (9:00-22:00)")
    if free_slots:
        slot_strs = [f"{s}-{e}" for s, e in free_slots]
        lines.append(f"Free slots: {', '.join(slot_strs)}")

    lines.append("")
    return "\n".join(lines)


def format_events_for_terminal(events: list[dict]) -> str:
    """Format calendar events for Rich terminal display."""
    if not events:
        return "  [dim]No events today[/dim]"

    lines = []
    for e in events:
        if e["all_day"]:
            lines.append(f"  [dim](all day)[/dim] {e['summary']}")
        else:
            lines.append(f"  [cyan]{e['start_time']}-{e['end_time']}[/cyan] {e['summary']}")

    return "\n".join(lines)
