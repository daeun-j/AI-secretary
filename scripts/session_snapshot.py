#!/usr/bin/env python3
"""Claude Code hook handler — save session snapshots into the Obsidian vault.

Fires on PreCompact and SessionEnd via .claude/settings.local.json. Reads the
hook JSON from stdin, grabs ``transcript_path``, and writes a Markdown snapshot
to ``<vault>/99. Logs/sessions/YYYY-MM-DD_HHMM_<event>.md`` so daemon reasoning
survives context compaction and daemon restarts.

Obsidian-first: snapshots are vault-native, wikilinkable, human-readable —
not hidden in ~/.claude/projects/. This keeps "one place for everything"
and lets ``wiki_maintain`` later synthesize session notes into wiki pages.

This script must stay fast (no LLM calls) — hooks run inline and block
the event they're attached to. Raw capture only; synthesis is async via
`wiki_maintain`.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

# Allow import from project src when running as a hook command
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

MAX_TURNS = 20                 # newest N transcript turns to capture
MAX_CHARS_PER_TURN = 1200      # per-turn cap
MAX_TOTAL_CHARS = 18000        # overall cap (keeps snapshot Obsidian-friendly)


def _vault_sessions_dir() -> Path | None:
    """Resolve the vault sessions directory from project config."""
    try:
        from ai_secretary.config import get_vault_logs_dir, load_config
        cfg = load_config()
        d = get_vault_logs_dir(cfg) / "sessions"
        d.mkdir(parents=True, exist_ok=True)
        return d
    except Exception:
        return None


def _read_transcript(transcript_path: str) -> list[dict]:
    """Read a Claude Code JSONL transcript; return parsed records."""
    try:
        path = Path(transcript_path)
        if not path.exists():
            return []
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        records = []
        for line in lines:
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return records
    except Exception:
        return []


def _extract_text(msg_content) -> str:
    """Claude Code content can be a string or list of blocks. Normalize to text."""
    if isinstance(msg_content, str):
        return msg_content
    if isinstance(msg_content, list):
        parts = []
        for block in msg_content:
            if not isinstance(block, dict):
                parts.append(str(block))
                continue
            btype = block.get("type")
            if btype == "text":
                parts.append(block.get("text", ""))
            elif btype == "tool_use":
                name = block.get("name", "tool")
                parts.append(f"[tool_use: {name}]")
            elif btype == "tool_result":
                parts.append("[tool_result]")
        return "\n".join(p for p in parts if p)
    return str(msg_content)


def _format_turn(record: dict) -> tuple[str, str] | None:
    """Extract (role, text) from a transcript record. None if unrecognized."""
    msg = record.get("message") or record
    if not isinstance(msg, dict):
        return None
    role = msg.get("role") or record.get("type") or "unknown"
    content = msg.get("content", "")
    text = _extract_text(content).strip()
    if not text:
        return None
    if len(text) > MAX_CHARS_PER_TURN:
        text = text[:MAX_CHARS_PER_TURN].rstrip() + "…"
    return role, text


def _build_snapshot(hook_payload: dict) -> str:
    """Build the snapshot markdown body from a hook payload."""
    event = hook_payload.get("hook_event_name", "unknown")
    matcher = hook_payload.get("trigger") or hook_payload.get("matcher") or ""
    session_id = hook_payload.get("session_id", "")
    transcript_path = hook_payload.get("transcript_path", "")
    cwd = hook_payload.get("cwd", "")

    now = datetime.now()
    date_iso = now.strftime("%Y-%m-%d %H:%M")

    records = _read_transcript(transcript_path)
    turns: list[tuple[str, str]] = []
    for rec in records[-MAX_TURNS * 2:]:  # oversample; many records are tool metadata
        formatted = _format_turn(rec)
        if formatted:
            turns.append(formatted)
    turns = turns[-MAX_TURNS:]  # keep last N

    # Frontmatter — Obsidian-friendly
    fm = {
        "date": date_iso,
        "type": "session-snapshot",
        "event": event,
        "trigger": matcher,
        "session_id": session_id,
        "tags": ["session", "namoo", f"event-{event.lower()}"],
    }
    fm_lines = ["---"]
    for k, v in fm.items():
        if isinstance(v, list):
            fm_lines.append(f"{k}:")
            for item in v:
                fm_lines.append(f"  - {item}")
        else:
            fm_lines.append(f"{k}: {json.dumps(v) if isinstance(v, str) and ':' in v else v}")
    fm_lines.append("---")

    body = [
        "\n".join(fm_lines),
        "",
        f"# Session Snapshot — {date_iso}",
        "",
        f"**Event**: `{event}`" + (f" ({matcher})" if matcher else ""),
        f"**CWD**: `{cwd}`" if cwd else "",
        f"**Transcript**: `{transcript_path}`" if transcript_path else "",
        "",
        "> [!note] Captured before Claude Code compacted context. Raw turns "
        "preserved verbatim so daemon reasoning isn't lost on restart.",
        "",
        "## Recent Turns",
        "",
    ]
    body = [line for line in body if line is not None]

    total = 0
    if not turns:
        body.append("_No turns recovered from transcript._")
    for role, text in turns:
        header = f"### {role}"
        body.append(header)
        body.append("")
        for line in text.splitlines():
            body.append(f"> {line}" if line else ">")
        body.append("")
        total += len(text)
        if total >= MAX_TOTAL_CHARS:
            body.append("_[truncated — snapshot cap reached]_")
            break

    return "\n".join(body) + "\n"


def main() -> int:
    try:
        raw = sys.stdin.read()
    except Exception:
        raw = ""
    try:
        hook_payload = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        hook_payload = {"raw_stdin": raw[:500]}

    sessions_dir = _vault_sessions_dir()
    if sessions_dir is None:
        # Vault unavailable (mount down?) — write to fallback
        sessions_dir = PROJECT_ROOT / ".env" / "sessions"
        sessions_dir.mkdir(parents=True, exist_ok=True)

    event = hook_payload.get("hook_event_name", "hook")
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    out_path = sessions_dir / f"{stamp}_{event}.md"

    try:
        snapshot = _build_snapshot(hook_payload)
        out_path.write_text(snapshot, encoding="utf-8")
    except Exception as exc:
        # Never let hook failure break the session
        err_path = sessions_dir / f"{stamp}_{event}_error.txt"
        err_path.write_text(f"{type(exc).__name__}: {exc}\n", encoding="utf-8")
        return 0

    # Hooks speak JSON on stdout — keep silent so nothing leaks into the UI
    return 0


if __name__ == "__main__":
    sys.exit(main())
