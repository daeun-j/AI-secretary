"""Rolling chat summary — per-project conversation continuity layer.

When the user runs ``/save`` in chat mode, this module asks Gemma to distill
the newly-saved chunk together with the previous summary into a refreshed
narrative of "where this research discussion left off". The refreshed summary
is loaded automatically the next time the user starts chat for the same
project, so conversational state survives across sessions.

Design decisions:

* **Per-project, not global**: each project has its own
  ``<project>/AI_Discussion/_rolling_summary.md`` so topic bleed across
  projects is impossible.
* **Narrative voice, not pattern voice**: the prompt asks for "what was
  discussed, decided, left open" — deliberately different from
  ``behavioral_profile.md`` which captures user work patterns. Same source
  material, different compression.
* **Bounded length (~400 words)**: the LLM is asked to retire stale items,
  not just append. Prevents unbounded growth.
* **Drift auditing**: the last 3 summary revisions are kept in a folded
  ``<details>`` block at the bottom of the file so the researcher can see
  how the summary changed over time. Zero cost, easy to inspect in Obsidian.
* **Gemma via roles["summarizer"]**: reuses the existing local model that
  already handles ``activity.summarize_response()`` — no new dependencies.

Related existing layers (complementary, not competing):

* ``activity.py`` logs every turn for cross-source behavioral analysis
  (behavioral profile, reports).
* ``memory/interactions_db.py`` (FTS5) answers "when did we discuss X?"
  via keyword recall.
* Rolling summary here answers "where did this thread leave off?"
  via narrative synthesis.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime
from pathlib import Path

import yaml

logger = logging.getLogger(__name__)

SUMMARY_FILENAME = "_rolling_summary.md"
MAX_WORDS = 400
MAX_REVISIONS_KEPT = 3
REVISION_SENTINEL_START = "<details>"
REVISION_SENTINEL_END = "</details>"
REVISION_HEADER = "<summary>Revision history (older → newer)</summary>"


# ---------------------------------------------------------------------------
# File I/O
# ---------------------------------------------------------------------------


def _summary_path(project_path: Path, discussion_folder: str) -> Path:
    return project_path / discussion_folder / SUMMARY_FILENAME


def _parse_summary_file(text: str) -> tuple[dict, str, str]:
    """Split a summary file into (frontmatter, body, revisions_block).

    body is the currently-active summary (everything between frontmatter
    and the revision history <details> block). revisions_block is the
    raw <details>...</details> text (may be empty).
    """
    meta: dict = {}
    rest = text
    if text.startswith("---\n"):
        end = text.find("\n---\n", 4)
        if end > 0:
            try:
                meta = yaml.safe_load(text[4:end]) or {}
            except yaml.YAMLError:
                meta = {}
            rest = text[end + 5:]

    # Split body vs. revision history
    rev_idx = rest.find(REVISION_SENTINEL_START)
    if rev_idx >= 0:
        body = rest[:rev_idx].rstrip() + "\n"
        revisions = rest[rev_idx:].rstrip() + "\n"
    else:
        body = rest.rstrip() + "\n"
        revisions = ""
    return meta, body, revisions


def load_rolling_summary(
    project_path: Path,
    discussion_folder: str,
) -> str:
    """Return the active summary body (no frontmatter, no revision log)."""
    path = _summary_path(project_path, discussion_folder)
    if not path.exists():
        return ""
    try:
        _, body, _ = _parse_summary_file(path.read_text(encoding="utf-8"))
    except OSError as exc:
        logger.warning("load_rolling_summary read failed: %s", exc)
        return ""
    # Strip the top-level title if present so it composes cleanly in context
    lines = [ln for ln in body.splitlines() if not ln.startswith("# ")]
    return "\n".join(lines).strip()


# ---------------------------------------------------------------------------
# Revision history management
# ---------------------------------------------------------------------------


def _render_revision_block(existing_revisions: str, prev_body: str, prev_updated: str, prev_saves: int) -> str:
    """Append the previous body to the revision history, keep last N revisions."""
    new_entry = (
        f"\n### {prev_updated or 'unknown'} (save #{prev_saves or '?'})\n\n"
        f"{prev_body.strip()}\n"
    )

    # Parse existing entries out of the old <details> block
    entries: list[str] = []
    if existing_revisions:
        inner = existing_revisions
        inner = inner.replace(REVISION_SENTINEL_START, "").replace(REVISION_SENTINEL_END, "")
        inner = inner.replace(REVISION_HEADER, "").strip()
        parts = re.split(r"(?=^### )", inner, flags=re.MULTILINE)
        entries = [p.rstrip() + "\n" for p in parts if p.strip()]

    entries.append(new_entry)
    # Chronological — newest at the bottom so the <details> reads top-old → bottom-new
    entries = entries[-MAX_REVISIONS_KEPT:]

    body = REVISION_SENTINEL_START + "\n" + REVISION_HEADER + "\n"
    body += "".join(entries)
    body += REVISION_SENTINEL_END + "\n"
    return body


# ---------------------------------------------------------------------------
# Formatting chat turns for the LLM
# ---------------------------------------------------------------------------


def _format_chunk(messages: list[dict]) -> str:
    """Render newly-saved turns as plain transcript for the summarizer."""
    lines = []
    for m in messages:
        role = m.get("role", "?").upper()
        content = (m.get("content") or "").strip()
        if not content:
            continue
        lines.append(f"{role}: {content}")
        lines.append("")
    return "\n".join(lines).strip()


def _word_count(text: str) -> int:
    return len(text.split())


# ---------------------------------------------------------------------------
# Wikilink validation & rewriting
# ---------------------------------------------------------------------------


# Wikilink validation is delegated to the universal resolver so every
# LLM→vault write path shares the same rules and cached file index.
from ai_secretary.vault.wikilinks import (  # noqa: E402
    resolve_vault_root as _resolve_vault_root,
    validate_wikilinks as _validate_wikilinks_universal,
)


def _enforce_word_cap(summary: str, cap: int = MAX_WORDS) -> str:
    """Hard safety cap. Gemma usually respects the prompt but defense in depth."""
    words = summary.split()
    if len(words) <= cap:
        return summary
    trimmed = " ".join(words[:cap])
    return trimmed + "\n\n_[hard-capped at {} words]_\n".format(cap)


# ---------------------------------------------------------------------------
# Update API
# ---------------------------------------------------------------------------


def update_rolling_summary(
    *,
    project_path: Path,
    project_name: str,
    new_messages: list[dict],
    discussion_folder: str = "AI_Discussion",
    cfg=None,
) -> tuple[Path | None, str, int]:
    """Refresh the rolling summary after a ``/save``.

    Returns ``(path, new_body, word_count)``. If the LLM call fails the
    previous summary is preserved unchanged and a warning is logged —
    never clobber good data on a failed call.
    """
    if not new_messages:
        return None, "", 0

    path = _summary_path(project_path, discussion_folder)
    path.parent.mkdir(parents=True, exist_ok=True)

    # Load previous state
    prev_meta: dict = {}
    prev_body = ""
    prev_revisions = ""
    if path.exists():
        try:
            prev_meta, prev_body, prev_revisions = _parse_summary_file(
                path.read_text(encoding="utf-8"),
            )
        except OSError:
            pass

    prev_saves = int(prev_meta.get("saves", 0) or 0)
    prev_updated = str(prev_meta.get("updated", "")).strip()

    # Assemble prompt inputs
    chunk_text = _format_chunk(new_messages)
    previous_for_prompt = prev_body.strip() or "(none — this is the first save)"

    # Run local summarizer
    new_summary_body = _call_summarizer(
        project_name=project_name,
        previous_summary=previous_for_prompt,
        new_chunk=chunk_text,
        cfg=cfg,
    )
    if not new_summary_body.strip():
        logger.warning(
            "Rolling summary update: LLM returned empty; keeping previous summary"
        )
        return path if path.exists() else None, prev_body, _word_count(prev_body)

    # Validate every wikilink against the vault. Strips broken ones to bold,
    # rewrites project-name references to the conventional form. Delegates
    # to vault.wikilinks so every LLM→vault path shares the same rules.
    vault_root_for_links = _resolve_vault_root(project_path)
    new_summary_body, _link_report = _validate_wikilinks_universal(
        new_summary_body,
        vault_path=vault_root_for_links,
        project_name=project_name,
    )
    if _link_report.get("rewritten_project") or _link_report.get("stripped"):
        logger.info(
            "rolling summary wikilinks: %d kept, %d rewritten (project), %d stripped (broken)",
            _link_report.get("kept", 0),
            _link_report.get("rewritten_project", 0),
            _link_report.get("stripped", 0),
        )

    new_summary_body = _enforce_word_cap(new_summary_body)
    new_saves = prev_saves + 1
    now = datetime.now().strftime("%Y-%m-%d %H:%M")

    # Build revision history — only if there was a previous body to archive
    revisions_block = prev_revisions
    if prev_body.strip():
        revisions_block = _render_revision_block(
            existing_revisions=prev_revisions,
            prev_body=prev_body,
            prev_updated=prev_updated,
            prev_saves=prev_saves,
        )

    meta = {
        "type": "chat-rolling-summary",
        "project": project_name,
        "updated": now,
        "saves": new_saves,
        "word_count": _word_count(new_summary_body),
        "tags": ["chat-summary", "ai-maintained"],
    }
    frontmatter = (
        "---\n"
        + yaml.dump(meta, default_flow_style=False, sort_keys=False).strip()
        + "\n---\n\n"
    )
    title = f"# Chat History Summary — {project_name}\n\n"

    pieces = [frontmatter, title, new_summary_body.strip(), "\n"]
    if revisions_block:
        pieces.append("\n" + revisions_block)

    # Final write goes through write_vault_md so any lingering links in
    # the archived revision history block also pass validation. The body
    # validation above already cleaned the active summary — this is
    # idempotent on already-clean text.
    from ai_secretary.vault.wikilinks import write_vault_md
    write_vault_md(
        path, "".join(pieces),
        project_name=project_name, vault_path=vault_root_for_links,
    )
    return path, new_summary_body.strip(), _word_count(new_summary_body)


# ---------------------------------------------------------------------------
# LLM call (local Gemma via roles["summarizer"])
# ---------------------------------------------------------------------------


def _call_summarizer(
    *,
    project_name: str,
    previous_summary: str,
    new_chunk: str,
    cfg=None,
) -> str:
    """Call Gemma with CHAT_ROLLING_SUMMARY_PROMPT. Never raises."""
    try:
        from ai_secretary.analysis.prompts import CHAT_ROLLING_SUMMARY_PROMPT
        from ai_secretary.config import load_config
        from ai_secretary.llm.ollama_client import OllamaClient
    except Exception as exc:
        logger.warning("summary module imports failed: %s", exc)
        return ""

    if cfg is None:
        try:
            cfg = load_config()
        except Exception:
            cfg = None

    model = "gemma4:26b"
    if cfg is not None and hasattr(cfg, "roles") and "summarizer" in cfg.roles:
        model = cfg.roles["summarizer"].model

    prompt = CHAT_ROLLING_SUMMARY_PROMPT.format(
        project_name=project_name,
        previous_summary=previous_summary,
        new_chunk=new_chunk,
        max_words=MAX_WORDS,
    )

    try:
        client = OllamaClient(model=model)
        result = client.generate(
            prompt=prompt,
            system_prompt=(
                "You maintain rolling research-conversation summaries. "
                "Output only the summary body — no preamble, no explanations."
            ),
            temperature=0.2,
            max_tokens=900,
            think=False,
        )
        text = (result.content or "").strip()
        # Strip common preamble patterns the model sometimes adds
        for prefix in ("Here is", "Here's", "Updated summary:", "Summary:"):
            if text.lower().startswith(prefix.lower()):
                nl = text.find("\n")
                if nl >= 0:
                    text = text[nl + 1:].strip()
                break
        return text
    except Exception as exc:
        logger.warning("rolling summary LLM call failed: %s", exc)
        return ""
