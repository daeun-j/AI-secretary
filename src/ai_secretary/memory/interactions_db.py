"""SQLite FTS5 index over interaction log entries.

Karpathy LLM Wiki pattern endorses FTS5/grep over markdown — no vector DBs.
This module provides that retrieval layer for Discord/CLI interaction logs
that currently live as markdown in ``<vault>/99. Logs/raw/YYYY-MM-DD.md``
and JSONL fallback at ``.env/activity/``.

Write path:
    log_activity() → (vault .md + FTS5 index insert, best-effort)

Read path:
    search(query) — FTS5 MATCH with optional since/until/project/category filters
    rebuild_from_vault(cfg) — backfill from existing vault log markdown files

The DB is advisory. The vault markdown files remain the source of truth;
the FTS5 index can be rebuilt from them at any time.
"""
from __future__ import annotations

import logging
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from ai_secretary.config import PROJECT_ROOT

logger = logging.getLogger(__name__)

DB_PATH = PROJECT_ROOT / ".env" / "interactions.db"

_SCHEMA = """
CREATE VIRTUAL TABLE IF NOT EXISTS interactions USING fts5(
    ts UNINDEXED,
    source UNINDEXED,
    category UNINDEXED,
    project UNINDEXED,
    topics,
    summary,
    user_input,
    ai_response,
    tokenize = 'porter unicode61'
);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    """Open the interactions DB, creating schema on first use."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(_SCHEMA)
        yield conn
        conn.commit()
    finally:
        conn.close()


def index_entry(
    *,
    ts: str,
    source: str,
    category: str,
    summary: str = "",
    project: str | None = None,
    topics: list[str] | None = None,
    user_input: str | None = None,
    ai_response: str | None = None,
) -> None:
    """Insert a single interaction row into FTS5. Best-effort, never raises."""
    try:
        topics_str = " ".join(topics) if topics else ""
        with _connect() as conn:
            conn.execute(
                "INSERT INTO interactions "
                "(ts, source, category, project, topics, summary, user_input, ai_response) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    ts,
                    source,
                    category,
                    project or "",
                    topics_str,
                    summary,
                    user_input or "",
                    ai_response or "",
                ),
            )
    except Exception as exc:
        logger.debug("interactions_db.index_entry failed: %s", exc)


def _escape_fts_query(query: str) -> str:
    """Sanitize a user query for FTS5 MATCH.

    FTS5 treats unescaped quotes/parens as syntax. We wrap each whitespace
    token in double quotes and escape internal quotes. This turns free text
    into a conjunction of phrase matches, which is what users usually want.
    """
    tokens = [t for t in query.split() if t]
    if not tokens:
        return '""'
    safe = []
    for tok in tokens:
        tok = tok.replace('"', '""')
        safe.append(f'"{tok}"')
    return " ".join(safe)


def search(
    query: str,
    *,
    since: str | None = None,
    until: str | None = None,
    project: str | None = None,
    category: str | None = None,
    source: str | None = None,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """Search interactions with FTS5 and optional metadata filters.

    Args:
        query: free text — tokenized into phrase matches
        since/until: ISO date (YYYY-MM-DD) — inclusive bounds on ts
        project/category/source: exact-match filters
        limit: max results (default 20)

    Returns: list of dicts sorted by FTS5 bm25 rank, most relevant first.
    """
    if not query or not query.strip():
        return []

    fts_query = _escape_fts_query(query)
    clauses = ["interactions MATCH ?"]
    params: list[Any] = [fts_query]

    if since:
        clauses.append("ts >= ?")
        params.append(since)
    if until:
        # Inclusive day bound: append T23:59 if only a date
        if len(until) == 10:
            until = f"{until}T23:59:59"
        clauses.append("ts <= ?")
        params.append(until)
    if project:
        clauses.append("project = ?")
        params.append(project)
    if category:
        clauses.append("category = ?")
        params.append(category)
    if source:
        clauses.append("source = ?")
        params.append(source)

    sql = (
        "SELECT ts, source, category, project, topics, summary, "
        "user_input, ai_response, bm25(interactions) AS rank "
        "FROM interactions WHERE " + " AND ".join(clauses) + " "
        "ORDER BY rank LIMIT ?"
    )
    params.append(limit)

    try:
        with _connect() as conn:
            rows = conn.execute(sql, params).fetchall()
    except sqlite3.OperationalError as exc:
        logger.warning("interactions_db.search failed: %s", exc)
        return []

    results = []
    for r in rows:
        results.append({
            "ts": r["ts"],
            "source": r["source"],
            "category": r["category"],
            "project": r["project"] or "",
            "topics": r["topics"].split() if r["topics"] else [],
            "summary": r["summary"],
            "user_input": r["user_input"],
            "ai_response": r["ai_response"],
            "rank": r["rank"],
        })
    return results


def stats() -> dict[str, Any]:
    """Return row count and ts range of the index."""
    try:
        with _connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n, MIN(ts) AS first, MAX(ts) AS last "
                "FROM interactions"
            ).fetchone()
            return {
                "total": row["n"] or 0,
                "first_ts": row["first"] or "",
                "last_ts": row["last"] or "",
                "db_path": str(DB_PATH),
            }
    except Exception as exc:
        return {"error": str(exc), "db_path": str(DB_PATH)}


def clear() -> None:
    """Drop all indexed rows (keep schema)."""
    with _connect() as conn:
        conn.execute("DELETE FROM interactions")


def rebuild_from_vault(cfg=None) -> dict[str, Any]:
    """Backfill the FTS5 index from existing vault log markdown files.

    Scans ``<vault>/99. Logs/raw/*.md`` and JSONL fallback in ``.env/activity/``.
    Clears the index first so rebuilds are idempotent.
    """
    from ai_secretary.activity import (
        ACTIVITY_DIR,
        _parse_entries_from_md,
        _read_entries_from_jsonl,
    )
    from ai_secretary.config import get_vault_logs_dir, load_config

    if cfg is None:
        cfg = load_config()

    clear()
    inserted = 0
    files_seen = 0

    # Vault .md files (primary)
    try:
        vault_raw = get_vault_logs_dir(cfg) / "raw"
        if vault_raw.exists():
            for md_file in sorted(vault_raw.glob("*.md")):
                files_seen += 1
                for entry in _parse_entries_from_md(md_file):
                    index_entry(
                        ts=entry.get("ts", ""),
                        source=entry.get("source", ""),
                        category=entry.get("category", ""),
                        summary=entry.get("summary", ""),
                        project=entry.get("project"),
                        topics=entry.get("topics"),
                        user_input=entry.get("user_input"),
                        ai_response=entry.get("ai_response"),
                    )
                    inserted += 1
    except Exception as exc:
        logger.warning("rebuild_from_vault: md scan failed: %s", exc)

    # JSONL fallback (uncompiled today + any stragglers)
    try:
        if ACTIVITY_DIR.exists():
            for jf in sorted(ACTIVITY_DIR.glob("*.jsonl")):
                files_seen += 1
                for entry in _read_entries_from_jsonl(jf.stem):
                    index_entry(
                        ts=entry.get("ts", ""),
                        source=entry.get("source", ""),
                        category=entry.get("category", ""),
                        summary=entry.get("summary", ""),
                        project=entry.get("project"),
                        topics=entry.get("topics"),
                        user_input=entry.get("user_input"),
                        ai_response=entry.get("ai_response"),
                    )
                    inserted += 1
    except Exception as exc:
        logger.warning("rebuild_from_vault: jsonl scan failed: %s", exc)

    # Record rebuild timestamp
    try:
        with _connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO meta(key, value) VALUES(?, ?)",
                ("last_rebuild", datetime.now().isoformat(timespec="seconds")),
            )
    except Exception:
        pass

    return {
        "status": "ok",
        "files_scanned": files_seen,
        "entries_indexed": inserted,
        "db_path": str(DB_PATH),
    }
