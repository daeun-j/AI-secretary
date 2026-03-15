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


def _fetch_events(time_min: str, time_max: str) -> list[dict]:
    """Fetch calendar events via gws CLI."""
    if not is_available():
        return []

    params = json.dumps({
        "calendarId": "primary",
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
            return []

        # Parse JSON — skip the first line if it's "Using keyring backend: keyring"
        output = result.stdout.strip()
        # Find the first '{' to skip any non-JSON prefix lines
        json_start = output.find("{")
        if json_start == -1:
            return []

        data = json.loads(output[json_start:])
        items = data.get("items", [])

    except (subprocess.TimeoutExpired, json.JSONDecodeError, OSError):
        return []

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
                start_dt = datetime.fromisoformat(start_dt_str)
                end_dt = datetime.fromisoformat(end_dt_str)
                start_time = start_dt.strftime("%H:%M")
                end_time = end_dt.strftime("%H:%M")
                start_str = start_dt_str
                end_str = end_dt_str
            except ValueError:
                start_time = ""
                end_time = ""
                start_str = start_dt_str
                end_str = end_dt_str

        # Get calendar name from organizer or source
        calendar_name = ""
        if item.get("organizer", {}).get("displayName"):
            calendar_name = item["organizer"]["displayName"]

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

    return events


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
            lines.append(f"- **{time_str}** {e['summary']}{location}")

    if all_day_events:
        lines.append("")
        for e in all_day_events:
            lines.append(f"- (all day) {e['summary']}")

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
