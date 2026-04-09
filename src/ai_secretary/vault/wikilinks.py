"""Universal wikilink validator for LLM-generated vault content.

LLMs (Gemma, Claude, Gemini) routinely invent ``[[WikiLink]]`` references to
concepts, papers, or models that do not have corresponding files in the
Obsidian vault. Those broken links pollute the vault: they show up red in
Obsidian, clutter the graph view, and trigger ``wiki_lint`` false positives.

This module provides a single chokepoint that every LLM→vault write path
should call before persisting generated text. It scans the vault once per
interpreter process (cached), then for each ``[[target]]`` or
``[[target|alias]]``:

- **Target exists in vault** → keep the link unchanged.
- **Target matches the current project name** → rewrite as the canonical
  ``[[1. AI_Context|{project_name}]]`` form (the vault's convention for
  project references).
- **Already the ``1. AI_Context`` form** → keep unchanged.
- **Broken link** → strip the brackets and convert to ``**bold**`` so the
  emphasis is preserved but the link itself is gone.

Usage (from any module that writes LLM output to the vault):

    from ai_secretary.vault.wikilinks import validate_wikilinks

    cleaned, report = validate_wikilinks(
        llm_output,
        vault_path=cfg.vault_path,
        project_name=project_name,  # optional, enables project-ref rewrite
    )
    path.write_text(cleaned, encoding="utf-8")

The ``report`` dict contains counts of kept/rewritten/stripped links — log
it at DEBUG or INFO level, but never raise. Link validation must never
block a vault write on failure.
"""
from __future__ import annotations

import logging
import re
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Vault convention: project name references link to the project's
# AI_Context file with the project name as the display alias.
PROJECT_LINK_TEMPLATE = "[[1. AI_Context|{project}]]"
PROJECT_AI_CONTEXT_TARGET = "1. AI_Context"

# How long to cache the vault file index before rescanning (seconds).
# One minute is short enough that new files become visible quickly during
# an active session but long enough to avoid hammering rglob on every write.
_INDEX_TTL_SECONDS = 60

# Match [[target]] or [[target|alias]] — disallow nested brackets and pipes
# in the target so image embeds and display tricks don't get mangled.
_WIKILINK_RE = re.compile(r"\[\[([^\[\]|]+?)(?:\|([^\]]+))?\]\]")


# ---------------------------------------------------------------------------
# Vault file index (cached)
# ---------------------------------------------------------------------------


_index_cache: dict[str, tuple[float, set[str]]] = {}


def _build_vault_file_index(vault_path: Path) -> set[str]:
    """Return the set of lowercase ``.md`` stems anywhere under ``vault_path``.

    Obsidian resolves ``[[Foo]]`` to any ``Foo.md`` in the vault regardless of
    subdirectory, so a flat stem set is sufficient for the exists check.
    Results are cached per-vault for ``_INDEX_TTL_SECONDS``.
    """
    key = str(vault_path.resolve())
    now = time.time()
    cached = _index_cache.get(key)
    if cached and now - cached[0] < _INDEX_TTL_SECONDS:
        return cached[1]

    stems: set[str] = set()
    try:
        for md in vault_path.rglob("*.md"):
            stems.add(md.stem.lower())
    except OSError as exc:
        logger.warning("wikilinks index scan failed for %s: %s", vault_path, exc)

    _index_cache[key] = (now, stems)
    return stems


def invalidate_index_cache(vault_path: Path | None = None) -> None:
    """Drop the cached file index so the next validate call rebuilds.

    Call after creating new vault files in bulk (e.g. after paper ingest
    or a wiki_generate run) if you need subsequent links to the new files
    to resolve immediately.
    """
    if vault_path is None:
        _index_cache.clear()
        return
    _index_cache.pop(str(vault_path.resolve()), None)


def resolve_vault_root(path: Path) -> Path | None:
    """Walk up from a subpath to the vault root.

    Heuristic: the vault root is the nearest ancestor that contains a
    ``Project`` subdirectory (and is itself not named ``Project``). Falls
    back to ``config.load_config().vault_path`` if that fails.
    """
    for candidate in [path, *path.parents]:
        if (candidate / "Project").is_dir() and candidate.name != "Project":
            return candidate
    try:
        from ai_secretary.config import load_config
        return Path(load_config().vault_path)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# The resolver
# ---------------------------------------------------------------------------


def validate_wikilinks(
    text: str,
    *,
    vault_path: Path | str | None,
    project_name: str | None = None,
) -> tuple[str, dict[str, Any]]:
    """Validate every wikilink in ``text`` against the vault.

    Args:
        text: The content to validate (typically LLM output).
        vault_path: Vault root. If None, all links are treated as unknown
            and only the project-name rewrite rule is applied.
        project_name: When provided, links whose target or alias matches
            this name are rewritten to the canonical
            ``[[1. AI_Context|{project_name}]]`` form.

    Returns:
        A tuple ``(cleaned_text, report)`` where ``report`` has keys
        ``{"kept": int, "rewritten_project": int, "stripped": int,
        "total": int}``.

    Never raises. On any internal error the original text is returned with
    an empty report.
    """
    if not text or "[[" not in text:
        return text, {"kept": 0, "rewritten_project": 0, "stripped": 0, "total": 0}

    try:
        stems: set[str] = set()
        if vault_path is not None:
            vp = Path(vault_path)
            if vp.exists():
                stems = _build_vault_file_index(vp)

        project_key = project_name.strip().lower() if project_name else ""

        counts = {"kept": 0, "rewritten_project": 0, "stripped": 0, "total": 0}

        def _repl(m: re.Match) -> str:
            counts["total"] += 1
            target = m.group(1).strip()
            alias = (m.group(2) or "").strip()
            display = alias or target

            # Already the conventional project form — always keep.
            if target == PROJECT_AI_CONTEXT_TARGET:
                counts["kept"] += 1
                return m.group(0)

            # Exists anywhere in the vault — keep unchanged.
            if stems and target.lower() in stems:
                counts["kept"] += 1
                return m.group(0)

            # Target or display matches the project — apply convention.
            if project_key and (
                target.lower() == project_key or display.lower() == project_key
            ):
                counts["rewritten_project"] += 1
                return PROJECT_LINK_TEMPLATE.format(project=project_name)

            # Broken link — strip to bold, preserving the display text.
            counts["stripped"] += 1
            return f"**{display}**"

        cleaned = _WIKILINK_RE.sub(_repl, text)
        return cleaned, counts
    except Exception as exc:
        logger.warning("validate_wikilinks failed; returning original text: %s", exc)
        return text, {"kept": 0, "rewritten_project": 0, "stripped": 0, "total": 0, "error": str(exc)}


def log_report(report: dict[str, Any], *, context: str = "") -> None:
    """Convenience logger for link validation reports.

    Only logs when at least one link was touched, to keep noise down.
    """
    if not report or report.get("total", 0) == 0:
        return
    kept = report.get("kept", 0)
    rewrote = report.get("rewritten_project", 0)
    stripped = report.get("stripped", 0)
    if rewrote or stripped:
        logger.info(
            "wikilinks[%s]: %d kept, %d rewrote to project form, %d stripped as broken",
            context or "?", kept, rewrote, stripped,
        )


# ---------------------------------------------------------------------------
# Convenience writer — one-line migration target for LLM→vault call sites
# ---------------------------------------------------------------------------


def write_vault_md(
    path: Path,
    content: str,
    *,
    project_name: str | None = None,
    vault_path: Path | str | None = None,
    encoding: str = "utf-8",
) -> dict[str, Any]:
    """Write LLM-generated markdown to the vault with wikilink validation.

    Drop-in replacement for ``path.write_text(content, encoding="utf-8")``
    at call sites that persist LLM output. Validates every ``[[wikilink]]``
    against the vault file index, rewrites project references to the
    canonical form, and strips broken links to bold — then writes.

    Use this at every place where LLM-generated content lands in the vault
    (wiki pages, AI_Context.md, paper references, report AI insights,
    analyses, etc.). Do NOT use for verbatim user content, activity logs,
    or JSON state files.

    Args:
        path: Destination markdown file.
        content: The markdown content to validate and write.
        project_name: Current project context. When provided, references
            to this project name are rewritten to
            ``[[1. AI_Context|{project_name}]]``.
        vault_path: Optional vault root override. If None, auto-resolves
            by walking up from ``path`` until a directory containing
            ``Project/`` is found.
        encoding: File encoding (default utf-8).

    Returns the link validation report dict.
    """
    if vault_path is None:
        vault_path = resolve_vault_root(path)

    cleaned, report = validate_wikilinks(
        content,
        vault_path=vault_path,
        project_name=project_name,
    )
    log_report(report, context=path.name)

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(cleaned, encoding=encoding)
    return report
