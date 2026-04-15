"""Health check for Namoo system components.

Checks vault mount, daily report, activity logging, Ollama/Gemma,
profiles, and log compilation. Returns structured status for
Discord alerts and CLI display.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path


def check_health(cfg=None) -> dict:
    """Run all health checks and return structured status.

    Returns:
        Dict with 'status' ('healthy' | 'degraded' | 'unhealthy'),
        'checks' (list of individual check results),
        and 'summary' (human-readable summary).
    """
    if cfg is None:
        from ai_secretary.config import load_config
        cfg = load_config()

    checks = []
    checks.append(_check_vault(cfg))
    checks.append(_check_daily_report(cfg))
    checks.append(_check_weekly_report(cfg))
    checks.append(_check_monthly_report(cfg))
    checks.append(_check_reading_list(cfg))
    checks.append(_check_activity_logging(cfg))
    checks.append(_check_log_compilation(cfg))
    checks.append(_check_ollama())
    checks.append(_check_profiles(cfg))

    failed = [c for c in checks if c["status"] == "fail"]
    warned = [c for c in checks if c["status"] == "warn"]

    if failed:
        status = "unhealthy"
    elif warned:
        status = "degraded"
    else:
        status = "healthy"

    # Build summary
    lines = []
    for c in checks:
        icon = {"pass": "+", "warn": "!", "fail": "X"}[c["status"]]
        lines.append(f"[{icon}] {c['name']}: {c['message']}")

    summary = "\n".join(lines)

    return {
        "status": status,
        "checks": checks,
        "summary": summary,
        "failed_count": len(failed),
        "warned_count": len(warned),
    }


def _check_vault(cfg) -> dict:
    """Check if Obsidian vault is mounted and accessible."""
    vault_path = Path(cfg.vault_path)
    project_dir = vault_path / "Project"

    if not vault_path.exists():
        return {"name": "Vault Mount", "status": "fail",
                "message": f"Vault not found at {vault_path}"}
    if not project_dir.exists():
        return {"name": "Vault Mount", "status": "fail",
                "message": "Vault exists but Project/ dir missing — mount may be stale"}

    return {"name": "Vault Mount", "status": "pass", "message": "Accessible"}


def _check_daily_report(cfg) -> dict:
    """Check if today's daily report was generated."""
    vault_path = Path(cfg.vault_path)
    today = datetime.now().strftime("%Y-%m-%d")
    yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")

    today_report = vault_path / "1. Report" / "1.Daily" / f"{today}.md"
    yesterday_report = vault_path / "1. Report" / "1.Daily" / f"{yesterday}.md"

    if today_report.exists():
        return {"name": "Daily Report", "status": "pass",
                "message": f"Today's report exists ({today})"}

    # It's early morning — check if it's before the 8:03 AM cron
    now = datetime.now()
    if now.hour < 9:
        if yesterday_report.exists():
            return {"name": "Daily Report", "status": "pass",
                    "message": f"Pre-cron; yesterday's report exists ({yesterday})"}
        return {"name": "Daily Report", "status": "warn",
                "message": f"Pre-cron; yesterday's report also missing ({yesterday})"}

    # After 9 AM and no report
    if yesterday_report.exists():
        return {"name": "Daily Report", "status": "fail",
                "message": f"Today's report missing (cron may have failed)"}
    return {"name": "Daily Report", "status": "fail",
            "message": "Today AND yesterday's reports missing — cron broken?"}


def _check_weekly_report(cfg) -> dict:
    """Check if this week's or last week's report exists.

    Weekly reports generate Sunday 9:30 PM, so we check:
    - Current ISO week: if today is Mon+, last week's should exist
    - If today is Sunday, this week's may not exist yet (generates tonight)
    """
    vault_path = Path(cfg.vault_path)
    now = datetime.now()
    iso_year, iso_week, iso_day = now.isocalendar()

    # Current week's report
    current_week = vault_path / "1. Report" / "2.Weekly" / f"{iso_year}-W{iso_week:02d}.md"
    # Last week's report
    last_week_dt = now - timedelta(weeks=1)
    ly, lw, _ = last_week_dt.isocalendar()
    last_week = vault_path / "1. Report" / "2.Weekly" / f"{ly}-W{lw:02d}.md"

    if current_week.exists():
        return {"name": "Weekly Report", "status": "pass",
                "message": f"W{iso_week:02d} exists"}

    # Sunday — hasn't fired yet (9:30 PM)
    if iso_day == 7 and now.hour < 22:
        if last_week.exists():
            return {"name": "Weekly Report", "status": "pass",
                    "message": f"W{iso_week:02d} pending (Sunday pre-cron); W{lw:02d} exists"}
        return {"name": "Weekly Report", "status": "warn",
                "message": f"W{iso_week:02d} pending; W{lw:02d} also missing"}

    # Mon-Sat: last Sunday's should have generated
    if last_week.exists():
        # It's early in the week, current week report doesn't exist yet — that's normal
        # Only warn if we're past Wednesday and no current week report
        # Actually weekly only fires Sunday, so current week won't exist until next Sunday
        return {"name": "Weekly Report", "status": "pass",
                "message": f"W{lw:02d} exists (W{iso_week:02d} generates Sunday)"}

    return {"name": "Weekly Report", "status": "fail",
            "message": f"Last week's report W{lw:02d} missing — cron may have failed"}


def _check_monthly_report(cfg) -> dict:
    """Check if this month's or last month's report exists."""
    vault_path = Path(cfg.vault_path)
    now = datetime.now()

    current_month = now.strftime("%Y-%m")
    current_report = vault_path / "1. Report" / "3.Monthly" / f"{current_month}.md"

    # Last month
    if now.month == 1:
        last_month_dt = now.replace(year=now.year - 1, month=12, day=1)
    else:
        last_month_dt = now.replace(month=now.month - 1, day=1)
    last_month = last_month_dt.strftime("%Y-%m")
    last_report = vault_path / "1. Report" / "3.Monthly" / f"{last_month}.md"

    if current_report.exists():
        return {"name": "Monthly Report", "status": "pass",
                "message": f"{current_month} exists"}

    # Early in month — current month's report won't exist until month end
    if now.day <= 5:
        # But last month's should exist
        if last_report.exists():
            return {"name": "Monthly Report", "status": "pass",
                    "message": f"{last_month} exists ({current_month} generates end of month)"}
        return {"name": "Monthly Report", "status": "fail",
                "message": f"Last month's report {last_month} missing"}

    # Mid/late month — current month doesn't exist yet (normal, generates end of month)
    if last_report.exists():
        return {"name": "Monthly Report", "status": "pass",
                "message": f"{last_month} exists ({current_month} pending end of month)"}

    return {"name": "Monthly Report", "status": "fail",
            "message": f"{last_month} missing — may have been skipped"}


def _check_reading_list(cfg) -> dict:
    """Check if a recent reading list was generated (generated weekly)."""
    vault_path = Path(cfg.vault_path)
    reading_dir = vault_path / "1. Report" / "Reading_List"

    if not reading_dir.exists():
        return {"name": "Reading List", "status": "warn",
                "message": "Reading_List directory not found"}

    # Find the most recent reading list
    lists = sorted(reading_dir.glob("*.md"))
    if not lists:
        return {"name": "Reading List", "status": "warn",
                "message": "No reading lists found"}

    latest = lists[-1]
    mtime = datetime.fromtimestamp(latest.stat().st_mtime)
    age_days = (datetime.now() - mtime).days

    if age_days <= 10:
        return {"name": "Reading List", "status": "pass",
                "message": f"Latest: {latest.name} ({age_days}d ago)"}
    if age_days <= 21:
        return {"name": "Reading List", "status": "warn",
                "message": f"Latest: {latest.name} ({age_days}d ago — getting stale)"}

    return {"name": "Reading List", "status": "fail",
            "message": f"Latest: {latest.name} ({age_days}d ago — very stale)"}


def _check_activity_logging(cfg) -> dict:
    """Check if activity logging is working (vault .md file for today)."""
    from ai_secretary.config import get_vault_logs_dir

    vault_logs = get_vault_logs_dir(cfg) / "raw"
    today = datetime.now().strftime("%Y-%m-%d")
    yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")

    today_log = vault_logs / f"{today}.md"
    yesterday_log = vault_logs / f"{yesterday}.md"

    if today_log.exists() and today_log.stat().st_size > 100:
        return {"name": "Activity Logging", "status": "pass",
                "message": f"Today's log active ({today_log.stat().st_size} bytes)"}

    if yesterday_log.exists():
        return {"name": "Activity Logging", "status": "pass",
                "message": f"Yesterday's log exists; today's may not have entries yet"}

    return {"name": "Activity Logging", "status": "warn",
            "message": "No recent activity logs found"}


def _check_log_compilation(cfg) -> dict:
    """Check if yesterday's log has been compiled (has Summary section)."""
    from ai_secretary.config import get_vault_logs_dir

    vault_logs = get_vault_logs_dir(cfg) / "raw"
    yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
    yesterday_log = vault_logs / f"{yesterday}.md"

    if not yesterday_log.exists():
        return {"name": "Log Compilation", "status": "warn",
                "message": f"Yesterday's log ({yesterday}) not found"}

    content = yesterday_log.read_text(encoding="utf-8")
    if "## Summary" in content:
        return {"name": "Log Compilation", "status": "pass",
                "message": f"Yesterday compiled with summary"}

    return {"name": "Log Compilation", "status": "warn",
            "message": f"Yesterday's log exists but no summary — compile may not have run"}


def _check_ollama() -> dict:
    """Check if Ollama is running and Gemma 4 is available."""
    try:
        import requests
        resp = requests.get("http://localhost:11434/api/tags", timeout=5)
        resp.raise_for_status()
        models = resp.json().get("models", [])
        model_names = [m.get("name", "") for m in models]

        gemma_available = any("gemma4" in n for n in model_names)
        if gemma_available:
            return {"name": "Ollama / Gemma 4", "status": "pass",
                    "message": f"Running, gemma4 available ({len(models)} models loaded)"}
        return {"name": "Ollama / Gemma 4", "status": "warn",
                "message": f"Running but gemma4 not found. Models: {model_names}"}
    except Exception as e:
        return {"name": "Ollama / Gemma 4", "status": "fail",
                "message": f"Ollama not reachable: {e}"}


def _check_profiles(cfg) -> dict:
    """Check if behavioral and interest profiles exist and are reasonably recent."""
    from ai_secretary.config import get_behavioral_profile_path, get_interest_profile_path

    bp = get_behavioral_profile_path(cfg)
    ip = get_interest_profile_path(cfg)
    issues = []

    now = datetime.now()
    stale_days = 14  # Warn if profile older than 2 weeks

    for name, path in [("behavioral_profile", bp), ("interest_profile", ip)]:
        if not path.exists():
            issues.append(f"{name} missing")
        else:
            mtime = datetime.fromtimestamp(path.stat().st_mtime)
            age_days = (now - mtime).days
            if age_days > stale_days:
                issues.append(f"{name} stale ({age_days}d old)")

    if not issues:
        return {"name": "Profiles", "status": "pass",
                "message": "Both profiles exist and recent"}

    status = "fail" if any("missing" in i for i in issues) else "warn"
    return {"name": "Profiles", "status": status,
            "message": "; ".join(issues)}


def format_discord_alert(result: dict) -> str:
    """Format health check result for Discord notification."""
    icon = {"healthy": "**OK**", "degraded": "**WARN**", "unhealthy": "**ALERT**"}
    header = f"{icon.get(result['status'], '?')} Namoo Health: {result['status'].upper()}"

    lines = [header, "```"]
    lines.append(result["summary"])
    lines.append("```")

    if result["status"] != "healthy":
        fails = [c for c in result["checks"] if c["status"] in ("fail", "warn")]
        if fails:
            lines.append("**Action needed:**")
            for c in fails:
                lines.append(f"- {c['name']}: {c['message']}")

    return "\n".join(lines)
