from __future__ import annotations

import os
import re
from datetime import datetime
from pathlib import Path

from ai_secretary.config import get_user_description
from ai_secretary.analysis.prompts import (
    ANALYSIS_CRITIQUE_PROMPT,
    ANALYSIS_CRITIQUE_TOUGH_PROMPT,
    ANALYSIS_NOVELTY_PIVOT_PROMPT,
    ANALYSIS_REFINED_FORMULATION_PROMPT,
    ANALYSIS_STEP1_CONTEXT_PROMPT,
    ANALYSIS_STEP2_DEEP_PROMPT,
    ANALYSIS_STEP2_FORMULATION_PROMPT,
    ANALYSIS_STEP3_NOVELTY_PROMPT,
    ANALYSIS_STEP4_EXPERIMENTS_PROMPT,
    ANALYSIS_STEP5_SUGGESTIONS_PROMPT,
    EVIDENCE_REFORMULATION_PROMPT,
    EVIDENCE_TRIAGE_PROMPT,
    LIGHT_VERIFICATION_PROMPT,
    VERIFICATION_RUBRIC_PROMPT,
    MULTIMODEL_FORMULATION_PROMPT,
    MULTIMODEL_DEEP_EXTRA,
    MULTIMODEL_CLAUDE_SYSTEM,
    MULTIMODEL_CLAUDE_SYSTEM_TOUGH_EXTRA,
    MULTIMODEL_CRITIQUE_PROMPT,
    MULTIMODEL_CRITIQUE_EVIDENCE_INSTRUCTION,
    MULTIMODEL_REFINE_PROMPT,
    MULTIMODEL_SYNTHESIS_PROMPT,
    # Feedback mode system
    FEEDBACK_MODES,
    FOCUS_AREA_INSTRUCTION,
    USER_GUIDANCE_SECTION,
    MODE_SYSTEM_EXTRAS,
    MODE_PROMPTS,
    STEP_LABELS,
    OUTPUT_SECTION_LABELS,
)
from ai_secretary.llm.router import LLMRouter
from ai_secretary.vault.models import Annotation, IdeaAnalysis, PaperResult, Project

import logging

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Improvement #6: Smarter content selection
# ---------------------------------------------------------------------------

# Files matching these keywords get higher priority (more token budget).
_HIGH_PRIORITY = ("idea", "concept", "proposal", "hypothesis", "plan")
_MED_PRIORITY = ("experiment", "result", "log", "note", "analysis")
_LOW_PRIORITY = ("reference", "readme", "template", "archive")


def _priority_score(filename: str) -> int:
    """Score a filename for relevance to idea analysis. Higher = more important."""
    name = filename.lower()
    if any(k in name for k in _HIGH_PRIORITY):
        return 3
    if any(k in name for k in _MED_PRIORITY):
        return 2
    if any(k in name for k in _LOW_PRIORITY):
        return 0
    return 1


def _sort_and_budget_content(
    raw_content: dict[str, str],
    total_budget: int = 6000,
) -> str:
    """Sort project files by relevance and allocate token budget smartly.

    High-priority files (Idea.md, etc.) get up to 2500 chars each.
    Medium-priority get up to 1500 chars.
    Low-priority get up to 500 chars.
    Everything is capped at total_budget.
    """
    budget_map = {3: 2500, 2: 1500, 1: 1000, 0: 500}

    scored = []
    for name, content in raw_content.items():
        score = _priority_score(name)
        scored.append((score, name, content))

    # Sort by priority (desc), then alphabetically
    scored.sort(key=lambda x: (-x[0], x[1]))

    parts = []
    used = 0
    for score, name, content in scored:
        if used >= total_budget:
            break
        limit = min(budget_map.get(score, 1000), total_budget - used)
        truncated = content[:limit]
        parts.append(f"### {name}\n{truncated}")
        used += len(truncated)

    return "\n\n".join(parts) if parts else "(no project files found)"


def _build_detailed_notes(
    raw_content: dict[str, str],
    deep: bool = False,
) -> str:
    """Build detailed notes for step 2. Deep mode gets a bigger budget."""
    budget = 12000 if deep else 6000
    return _sort_and_budget_content(raw_content, total_budget=budget)


# ---------------------------------------------------------------------------
# Improvement #1: Recent papers context
# ---------------------------------------------------------------------------

def _build_recent_papers(
    recent_papers: list[PaperResult] | None,
    max_papers: int = 10,
) -> str:
    """Format recently found ArXiv/Scholar papers for analysis context."""
    if not recent_papers:
        return "(no recent papers available — run 'papers search' first)"

    # Sort by relevance, take top N
    sorted_papers = sorted(recent_papers, key=lambda p: -p.relevance_score)[:max_papers]
    lines = []
    for p in sorted_papers:
        source_tag = f"[{p.source}]" if p.source != "arxiv" else ""
        lines.append(
            f"- **{p.title}** {source_tag} (relevance: {p.relevance_score:.0f}/10)\n"
            f"  {p.abstract[:200]}..."
        )
        if p.summary:
            # Extract first substantive line from summary
            for sl in p.summary.splitlines():
                stripped = sl.strip()
                if stripped and not stripped.startswith("#") and not stripped.startswith("["):
                    lines.append(f"  *Summary*: {stripped[:150]}")
                    break
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Improvement #5: Previous analysis awareness
# ---------------------------------------------------------------------------

def _read_previous_analysis(
    project_path: Path,
    analysis_folder: str = "AI_Analysis",
) -> tuple[str, str]:
    """Read the last 2-3 previous analyses for evolution tracking.

    Returns:
        (full_text, evolution_summary) where full_text contains the concatenated
        analyses separated by date headers, and evolution_summary is a structured
        comparison of how the work has evolved.
    """
    analysis_dir = project_path / analysis_folder
    if not analysis_dir.exists():
        return "(no previous analysis found)", "(first analysis)"

    # Find most recent 3 analysis files (sorted by name = date)
    md_files = sorted(analysis_dir.glob("*.md"), reverse=True)[:3]
    if not md_files:
        return "(no previous analysis found)", "(first analysis)"

    analyses = []
    for md_file in reversed(md_files):  # chronological order (oldest first)
        try:
            content = md_file.read_text(encoding="utf-8")
        except OSError:
            continue

        # Strip frontmatter
        if content.startswith("---"):
            end = content.find("---", 3)
            if end != -1:
                content = content[end + 3:].strip()

        date_hint = md_file.stem  # e.g. "2026-02-05"
        analyses.append((date_hint, content))

    if not analyses:
        return "(no previous analysis found)", "(first analysis)"

    # Build full text with date separators
    full_parts = []
    for date_hint, content in analyses:
        full_parts.append(f"=== Analysis from {date_hint} ===\n\n{content}")
    full_text = "\n\n".join(full_parts)

    # Build evolution summary
    evolution_parts = []
    for date_hint, content in analyses:
        # Extract novelty rating
        novelty_match = re.search(
            r"Rate:\s*\[?\s*(Low|Moderate|Moderate-High|High|Very High)",
            content, re.IGNORECASE,
        )
        novelty_rating = novelty_match.group(1).strip() if novelty_match else "Unknown"

        # Extract mode (deep/standard/tough)
        mode = "standard"
        if "Deep" in content[:200]:
            mode = "deep"
        if "Tough" in content[:200]:
            mode = "tough"

        # Extract first 2 sentences from context brief
        brief = ""
        brief_match = re.search(r"## Context Brief\s*\n\s*(.*?)(?:\n\n|\n##)", content, re.DOTALL)
        if brief_match:
            sentences = brief_match.group(1).strip().split(". ")
            brief = ". ".join(sentences[:2]).strip()
            if brief and not brief.endswith("."):
                brief += "."

        evolution_parts.append(
            f"- **{date_hint}** [mode: {mode}, novelty: {novelty_rating}]: {brief}"
        )

    evolution_summary = "\n".join(evolution_parts)
    if len(analyses) > 1:
        evolution_summary += (
            "\n\nCompare the formulations across these analyses to identify "
            "what evolved: did the problem definition shift? Did novelty improve? "
            "Were critiques from earlier analyses addressed?"
        )

    return full_text, evolution_summary


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_wikilinks(
    content: str,
    vault_path: Path | None,
    max_linked: int = 10,
    max_chars_per_link: int = 2000,
) -> str:
    """Resolve [[wikilinks]] in content by reading the linked files.

    Links followed by ``(Don't Read)`` are skipped.
    Returns the additional context from linked pages.
    """
    if not vault_path:
        return ""

    # Match [[link]] or [[link|display]] NOT followed by (Don't Read)
    # First, find ALL wikilinks
    all_links = re.findall(r"\[\[([^\]|]+)(?:\|[^\]]+)?\]\](\s*\(Don't Read\))?", content)
    if not all_links:
        return ""

    # Filter out Don't Read links
    links_to_read = [name for name, dont_read in all_links if not dont_read]
    if not links_to_read:
        return ""

    # Deduplicate while preserving order
    seen = set()
    unique_links = []
    for link in links_to_read:
        if link not in seen:
            seen.add(link)
            unique_links.append(link)

    # Build a filename lookup index (stem -> path) from vault
    # Search project path first, then full vault
    linked_parts = []
    for link_name in unique_links[:max_linked]:
        found_path = None
        # Try exact match in project path first
        for search_root in [vault_path]:
            if found_path:
                break
            for md_file in search_root.rglob("*.md"):
                if md_file.stem == link_name:
                    found_path = md_file
                    break
        if not found_path:
            continue
        try:
            linked_content = found_path.read_text(encoding="utf-8")
        except OSError:
            continue
        # Strip frontmatter
        if linked_content.startswith("---"):
            end = linked_content.find("---", 3)
            if end != -1:
                linked_content = linked_content[end + 3:].strip()
        if linked_content:
            linked_parts.append(
                f"### Linked: [[{link_name}]]\n{linked_content[:max_chars_per_link]}"
            )

    return "\n\n".join(linked_parts)


def _read_project_tracker(
    project_path: Path,
    tracker_file: str = "Project Tracker.md",
    vault_path: Path | None = None,
) -> str:
    """Read the researcher's Project Tracker note and resolve its wikilinks.

    Wikilinks in the tracker are resolved by reading the linked vault pages,
    unless followed by ``(Don't Read)``.

    Returns the content (stripped of frontmatter) plus linked page content,
    or a placeholder if the file is missing or appears unfilled.
    """
    tracker_path = project_path / tracker_file
    if not tracker_path.exists():
        return "(no Project Tracker found — create one to give the AI better context about your current state)"

    try:
        content = tracker_path.read_text(encoding="utf-8")
    except OSError:
        return "(could not read Project Tracker)"

    # Strip frontmatter
    if content.startswith("---"):
        end = content.find("---", 3)
        if end != -1:
            content = content[end + 3:].strip()

    # Simple heuristic: if the tracker looks unfilled, note it
    if content.count("- ") < 3:
        return "(Project Tracker exists but appears unfilled — update it for better AI feedback)"

    # Resolve wikilinks
    linked_context = _resolve_wikilinks(content, vault_path)
    if linked_context:
        content += f"\n\n---\n## Referenced Notes (auto-loaded from wikilinks)\n\n{linked_context}"

    return content


def _build_annotations(annotations: list[Annotation]) -> str:
    if not annotations:
        return "(none)"
    parts = []
    for ann in annotations[:15]:
        parts.append(
            f"- {ann.title} ({ann.year}, {', '.join(ann.tags[:5])}): "
            f"{ann.content_summary[:150]}"
        )
    return "\n".join(parts)


def _build_existing_work(project: Project) -> str:
    """Build a list of existing papers/annotations for novelty assessment."""
    lines = []
    for ref in project.referenced_papers[:15]:
        lines.append(f"- [[{ref}]]")
    for ann in project.annotations[:10]:
        lines.append(
            f"- [[{ann.path.stem}|{ann.title}]] ({ann.year}): {ann.content_summary[:100]}"
        )
    return "\n".join(lines) if lines else "(none)"


def _extract_valid_stems(paper_links: str) -> dict[str, str]:
    """Extract stem -> full wikilink mapping from paper_links reference string."""
    stems: dict[str, str] = {}
    for match in re.finditer(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", paper_links):
        stem = match.group(1).strip()
        display = match.group(2) or stem
        stems[stem.lower()] = f"[[{stem}|{display}]]"
    return stems


def _sanitize_wikilinks(
    text: str,
    valid_stems: dict[str, str],
) -> str:
    """Fix malformed or broken wikilinks in LLM output.

    - Fixes pipes missing (spaces instead of |)
    - Removes wikilinks that don't match any known paper/vault note
    - Preserves wikilinks that match known stems
    """
    def _replace_wikilink(match: re.Match) -> str:
        full = match.group(1)
        # Already pipe-separated: [[stem|display]]
        if "|" in full:
            stem, display = full.split("|", 1)
            stem = stem.strip()
            display = display.strip()
            if stem.lower() in valid_stems:
                return valid_stems[stem.lower()]
            # Stem not known — return plain text
            return display

        # No pipe — could be malformed (spaces instead of |) or simple [[stem]]
        content = full.strip()

        # Check direct match first
        if content.lower() in valid_stems:
            return valid_stems[content.lower()]

        # Try to match against known stems (the LLM may have appended a
        # short display name after spaces, e.g. "StemName    ShortName")
        for known_key, known_link in valid_stems.items():
            if content.lower().startswith(known_key):
                return known_link
            if known_key.startswith(content.lower()):
                return known_link

        # No match — return plain text (just the content, no brackets)
        return content

    return re.sub(r"\[\[([^\]]+)\]\]", _replace_wikilink, text)


def _build_paper_links_reference(
    reference_md_content: str,
    digest_text: str,
    project: Project,
    annotations: list[Annotation] | None = None,
) -> str:
    """Build a paper name → link format reference for LLM prompts.

    Extracts all known papers from vault (Reference.md, digests, annotations)
    and formats them as [[wikilink|title]] so the LLM can use proper links
    instead of **bold** when referencing papers.
    """
    links = []
    seen_stems: set[str] = set()

    # 1. Wikilinks from Reference.md (researcher's organized paper list)
    if reference_md_content:
        for match in re.finditer(
            r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", reference_md_content
        ):
            stem = match.group(1).strip()
            display = match.group(2) or stem
            if stem not in seen_stems:
                seen_stems.add(stem)
                links.append(f"- [[{stem}|{display}]]")

    # 2. Wikilinks from ArXiv digests (recently found papers)
    if digest_text:
        for match in re.finditer(
            r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", digest_text
        ):
            stem = match.group(1).strip()
            display = match.group(2) or stem
            if stem not in seen_stems:
                seen_stems.add(stem)
                links.append(f"- [[{stem}|{display}]]")

    # 3. Annotations (paper annotations in vault)
    if annotations:
        for ann in annotations:
            stem = ann.path.stem
            if stem not in seen_stems:
                seen_stems.add(stem)
                links.append(f"- [[{stem}|{ann.title}]]")

    # 4. Referenced papers from project (catch-all)
    for ref in project.referenced_papers:
        if ref not in seen_stems:
            seen_stems.add(ref)
            links.append(f"- [[{ref}]]")

    if not links:
        return "(no paper links available)"

    return "\n".join(links[:60])


def _build_reference_context(
    reference_md_content: str,
) -> str:
    """Build reference context from the project's reference file.

    Full content without wikilink resolution — same as chat mode.
    """
    if not reference_md_content:
        return "(no reference file found)"

    return f"### Reference (researcher's paper organization)\n\n{reference_md_content}"


def _extract_novelty_level(novelty_text: str) -> str:
    """Extract novelty rating from the assessment text."""
    match = re.search(
        r"Rate:\s*\[?\s*(Low|Moderate|Moderate-High|High|Very High)",
        novelty_text,
        re.IGNORECASE,
    )
    if match:
        return match.group(1).strip()
    return "Unknown"


# ---------------------------------------------------------------------------
# Deep mode: Evidence gathering & verification helpers
# ---------------------------------------------------------------------------

_STOP_WORDS = frozenset(
    "a an the is are was were be been being have has had do does did "
    "will would shall should may might can could of in to for on with "
    "at by from as into through during before after above below between "
    "and or but not no nor so yet both either neither each every all "
    "any few more most other some such than too very this that these those "
    "it its we our they their he she his her which what where when how "
    "i my me you your if then also".split()
)


def _extract_search_terms(text: str, max_chars: int = 120) -> str:
    """Extract key terms from text for a concise search query."""
    # Tokenize, lowercase, drop stop words and short tokens
    words = re.findall(r"[a-zA-Z][a-zA-Z0-9-]+", text)
    seen = set()
    terms = []
    for w in words:
        low = w.lower()
        if low in _STOP_WORDS or len(low) < 3 or low in seen:
            continue
        seen.add(low)
        terms.append(low)
    # Build query up to max_chars
    query = ""
    for term in terms:
        candidate = f"{query} {term}".strip() if query else term
        if len(candidate) > max_chars:
            break
        query = candidate
    return query or text[:max_chars]


def _clean_qmd_snippet(snippet: str) -> str:
    """Remove diff markers and other artifacts from qmd search snippets."""
    lines = snippet.splitlines()
    cleaned = []
    for line in lines:
        stripped = line.strip()
        # Skip diff headers like "@@ -11,4 @@ ..." or "(10 before, 32 after)"
        if re.match(r"^@@\s", stripped):
            continue
        if re.match(r"^\(\d+\s+before,\s+\d+\s+after\)", stripped):
            continue
        # Skip lines that are purely diff metadata
        if re.match(r"^@@.*@@", stripped):
            continue
        cleaned.append(line)
    return "\n".join(cleaned).strip()


def _extract_search_queries(llm_output: str) -> list[str]:
    """Parse QUERY: ... lines from LLM triage output."""
    queries = []
    for line in llm_output.splitlines():
        line = line.strip()
        if line.upper().startswith("QUERY:"):
            query = line[len("QUERY:"):].strip()
            if query:
                queries.append(query)
    return queries


def _parse_triage_decision(llm_output: str) -> tuple[bool, str, list[str]]:
    """Parse triage output into (need_arxiv, reason, queries).

    Returns:
        (need_arxiv, reason, queries) where need_arxiv is True if NEED_ARXIV.
    """
    need_arxiv = False
    reason = ""
    queries = []

    for line in llm_output.splitlines():
        line_stripped = line.strip()
        if line_stripped.upper().startswith("DECISION:"):
            decision = line_stripped[len("DECISION:"):].strip().upper()
            need_arxiv = "NEED_ARXIV" in decision
        elif line_stripped.upper().startswith("REASON:"):
            reason = line_stripped[len("REASON:"):].strip()
        elif line_stripped.upper().startswith("QUERY:"):
            q = line_stripped[len("QUERY:"):].strip()
            if q:
                queries.append(q)

    return need_arxiv, reason, queries


def _parse_verification_verdict(text: str) -> tuple[str, str, float]:
    """Extract PASS/REVISE verdict, scores summary, and average from verification text.

    Returns:
        (verdict, scores_summary, average)
    """
    verdict = "PASS"
    scores_summary = ""
    average = 0.0

    for line in text.splitlines():
        line_stripped = line.strip()
        if line_stripped.upper().startswith("VERDICT:"):
            v = line_stripped[len("VERDICT:"):].strip().upper()
            if "REVISE" in v:
                verdict = "REVISE"
            else:
                verdict = "PASS"
        elif line_stripped.upper().startswith("SCORES:"):
            scores_summary = line_stripped
        elif line_stripped.upper().startswith("AVERAGE:"):
            try:
                avg_str = line_stripped[len("AVERAGE:"):].strip().rstrip(".")
                average = float(avg_str)
            except ValueError:
                pass

    return verdict, scores_summary, average


def _gather_evidence(
    formulation: str,
    project: Project,
    router: LLMRouter,
    arxiv_config,
    known_titles: set[str] | None,
    vault_path: str | Path | None,
    vault_name: str | None,
    project_name: str,
    cfg,
    previous_evidence: str,
    digest_text: str,
    on_step: callable = None,
    step_offset: int = 0,
    total_steps: int = 12,
) -> tuple[str, list[str], str]:
    """Smart evidence pipeline: vault search → triage → conditional ArXiv.

    Returns:
        (dossier_text, evidence_paper_titles, triage_reason, verified_stems)
    """
    dossier_parts = []
    evidence_paper_titles = []
    triage_reason = ""
    verified_stems: dict[str, str] = {}  # stem_lower -> [[stem|display]]

    # --- 1. Always search vault first (fast, free) ---
    vault_results_text = "(no vault search results)"
    if vault_path:
        try:
            from ai_secretary.vault.obsidian_cli import ObsidianCLI
            ocli = ObsidianCLI(str(vault_path), vault_name=vault_name)
            if ocli.qmd_available:
                vault_root = Path(vault_path)
                # Extract key terms from formulation for targeted search
                formulation_query = _extract_search_terms(formulation)
                search_queries = [
                    project_name,
                    formulation_query,
                ]
                vault_hits = []
                for sq in search_queries:
                    results = ocli.semantic_search(sq, mode="hybrid", n=10)
                    for item in results:
                        item_path = item.get("path", "")

                        # Resolve the actual vault file path
                        abs_path = None
                        if item_path:
                            p = Path(item_path)
                            if p.is_absolute():
                                abs_path = p if p.exists() else None
                            else:
                                candidate = vault_root / p
                                abs_path = candidate if candidate.exists() else None

                        # Extract stem for wikilink
                        stem = ""
                        if abs_path:
                            try:
                                rel = abs_path.relative_to(vault_root)
                            except ValueError:
                                rel = abs_path
                            stem = rel.stem
                        elif item_path:
                            stem = Path(item_path).stem
                        else:
                            stem = item.get("title", "Unknown")

                        # Get content: try qmd snippet first, fall back to reading file
                        snippet = item.get("content", item.get("text", item.get("snippet", "")))
                        if isinstance(snippet, str):
                            snippet = snippet.strip()[:400]

                        if not snippet and abs_path:
                            # Read actual file content as fallback
                            try:
                                file_text = abs_path.read_text(encoding="utf-8")
                                # Strip frontmatter
                                if file_text.startswith("---"):
                                    end = file_text.find("---", 3)
                                    if end != -1:
                                        file_text = file_text[end + 3:].strip()
                                snippet = file_text[:400]
                            except OSError:
                                snippet = ""

                        # Clean diff markers and artifacts from qmd snippets
                        if snippet:
                            snippet = _clean_qmd_snippet(snippet)

                        if not snippet:
                            continue  # Skip entries with no content

                        # Use title from qmd if available, otherwise clean stem
                        display_title = item.get("title", "") or stem.replace("_", " ")

                        # Only create [[wikilink]] if the file is verified to exist
                        if abs_path:
                            vault_hits.append(f"- [[{stem}|{display_title}]]\n\t- {snippet}")
                            verified_stems[stem.lower()] = f"[[{stem}|{display_title}]]"
                        else:
                            vault_hits.append(f"- **{display_title}**\n\t- {snippet}")

                # Deduplicate by stem
                seen_stems = set()
                unique_hits = []
                for h in vault_hits:
                    # Extract stem from [[stem|...]]
                    m = re.match(r"- \[\[([^|\]]+)", h)
                    key = m.group(1) if m else h
                    if key not in seen_stems:
                        seen_stems.add(key)
                        unique_hits.append(h)

                if unique_hits:
                    vault_results_text = "\n".join(unique_hits[:15])
                    dossier_parts.append("### Vault Evidence\n" + vault_results_text)
        except Exception as e:
            logger.warning(f"Vault search failed during evidence gathering: {e}")

    # --- 2. LLM Triage: do we need ArXiv? ---
    existing_evidence = previous_evidence
    if digest_text:
        existing_evidence += f"\n\nRECENT DIGESTS:\n{digest_text[:2000]}"

    triage_output = router.generate(
        prompt=EVIDENCE_TRIAGE_PROMPT.format(
            project_name=project_name,
            formulation=formulation[:2000],
            existing_evidence=existing_evidence[:2000],
            vault_results=vault_results_text[:2000],
        ),
        role="evaluator",
        max_tokens=512,
    ).content

    need_arxiv, triage_reason, triage_queries = _parse_triage_decision(triage_output)

    # --- 3. Conditional ArXiv search ---
    if need_arxiv and triage_queries and arxiv_config:
        try:
            from ai_secretary.arxiv.search import search_arxiv, deduplicate
            from ai_secretary.analysis.summarizer import download_and_extract_pdf

            arxiv_papers: list[PaperResult] = []
            for query in triage_queries[:5]:
                # Create a temporary project-like config for the query
                hits = search_arxiv(
                    project=project,
                    config=arxiv_config,
                    main_keywords=[query],
                )
                arxiv_papers.extend(hits)

            # Deduplicate against known titles
            if known_titles:
                arxiv_papers = deduplicate(arxiv_papers, known_titles)

            # Sort by relevance if scored, else by date
            arxiv_papers.sort(key=lambda p: -p.relevance_score if p.relevance_score else 0)
            top_papers = arxiv_papers[:5]

            if top_papers:
                arxiv_parts = []
                for p in top_papers:
                    # Use [title](url) for external ArXiv papers
                    arxiv_url = f"https://arxiv.org/abs/{p.arxiv_id}" if p.arxiv_id else ""
                    if arxiv_url:
                        paper_ref = f"[{p.title}]({arxiv_url})"
                    else:
                        paper_ref = p.title
                    arxiv_parts.append(
                        f"- {paper_ref} (relevance: {p.relevance_score:.0f}/10)\n"
                        f"\t- Abstract: {p.abstract[:300]}..."
                    )
                    evidence_paper_titles.append(p.title)
                dossier_parts.append(
                    "### ArXiv Papers Found\n" + "\n".join(arxiv_parts)
                )

                # Download top 3 PDFs for full text (no truncation)
                pdf_parts = []
                for p in top_papers[:3]:
                    if p.pdf_url:
                        full_text = download_and_extract_pdf(p.pdf_url)
                        if full_text:
                            arxiv_url = f"https://arxiv.org/abs/{p.arxiv_id}" if p.arxiv_id else ""
                            paper_ref = f"[{p.title}]({arxiv_url})" if arxiv_url else p.title
                            pdf_parts.append(
                                f"- {paper_ref}\n"
                                f"\t- Full text:\n{full_text}"
                            )
                if pdf_parts:
                    dossier_parts.append(
                        "### Full Paper Excerpts\n" + "\n".join(pdf_parts)
                    )
        except Exception as e:
            logger.warning(f"ArXiv evidence search failed: {e}")
            triage_reason += f" (ArXiv search failed: {e})"

    # --- 4. Assemble dossier ---
    if not dossier_parts:
        dossier = "(no additional evidence gathered)"
    else:
        dossier = "\n\n".join(dossier_parts)

    return dossier, evidence_paper_titles, triage_reason, verified_stems


# ---------------------------------------------------------------------------
# Main multi-step analysis
# ---------------------------------------------------------------------------

def analyze_idea(
    project: Project,
    router: LLMRouter,
    annotations: list[Annotation] | None = None,
    deep: bool = False,
    tough: bool = False,
    digest_text: str = "",
    ai_context: str = "",
    analysis_folder: str = "AI_Analysis",
    reference_md_content: str = "",
    on_step: callable = None,
    open_questions: str = "",
    tracker_file: str = "Project Tracker.md",
    vault_path: str | Path | None = None,
    arxiv_config=None,
    known_titles: set[str] | None = None,
    vault_name: str | None = None,
    cfg=None,
) -> IdeaAnalysis:
    """Analyze a project's research ideas using a multi-step LLM pipeline.

    Args:
        project: The research project to analyze.
        router: LLM router for generation.
        annotations: Related annotations from vault.
        deep: If True, uses extended prompts with more mathematical rigor.
        tough: If True, uses harsh adversarial critique (NeurIPS reviewer mode).
        digest_text: Content from recent ArXiv Digest files with paper summaries.
        ai_context: Persistent AI context string for the project.
        analysis_folder: Name of the analysis output folder.
        reference_md_content: Raw content of <project>/Reference.md.
        on_step: Optional callback(step_name, step_number, total_steps)
                 for progress reporting.
        arxiv_config: ArxivConfig for deep mode evidence search.
        known_titles: Known paper titles for deduplication.
        vault_name: Obsidian vault name for qmd search.
        cfg: Full Config object for deep mode.
    """
    ann_text = _build_annotations(annotations or project.annotations)
    recent_text = digest_text or "(no recent digests — run 'papers search' first)"
    previous_text, evolution_summary = _read_previous_analysis(project.path, analysis_folder)
    _vault = Path(vault_path) if vault_path else None
    tracker_text = _read_project_tracker(project.path, tracker_file, vault_path=_vault)
    existing_work = _build_existing_work(project)
    reference_context = _build_reference_context(reference_md_content)
    paper_links = _build_paper_links_reference(
        reference_md_content, digest_text, project, annotations,
    )

    # Calculate total steps: 8 standard, up to 12 for deep iterative
    # Deep adds: evidence gathering, verification, (conditional) round 2 reformulation + re-verify
    iterative_deep = deep and arxiv_config is not None
    total_steps = 12 if iterative_deep else 8
    current_step = 0
    max_formulation_tokens = 4096 if deep else 2048

    # Deep mode state
    evidence_dossier = ""
    evidence_paper_titles: list[str] = []
    verification_text = ""
    triage_reason = ""
    round2_formulation = ""
    round2_verification = ""

    def _report(step_name: str, step_num: int):
        nonlocal total_steps
        if on_step:
            on_step(step_name, step_num, total_steps)

    # ------------------------------------------------------------------
    # Step 1: Context synthesis (context_builder role — fast, cheap)
    # ------------------------------------------------------------------
    current_step += 1
    _report("Building context", current_step)

    step1_prompt = ANALYSIS_STEP1_CONTEXT_PROMPT.format(
        project_name=project.name,
        ai_context=ai_context or "(no persistent context yet)",
        project_tracker=tracker_text,
        reference_context=reference_context,
        recent_papers=recent_text,
        annotations=ann_text,
        previous_analysis=previous_text,
        analysis_evolution=evolution_summary,
    )
    context_brief = router.generate(
        prompt=step1_prompt,
        role="context_builder",
        max_tokens=1024,
    ).content

    # ------------------------------------------------------------------
    # Step 2: Problem formulation + Math framework (thinker role — deep)
    # ------------------------------------------------------------------
    current_step += 1
    _report("Formulating problem", current_step)

    step2_template = ANALYSIS_STEP2_DEEP_PROMPT if deep else ANALYSIS_STEP2_FORMULATION_PROMPT
    step2_prompt = step2_template.format(
        project_name=project.name,
        ai_context=ai_context or "(no persistent context yet)",
        context_brief=context_brief,
        reference_context=reference_context,
    )
    formulation = router.generate(
        prompt=step2_prompt,
        role="thinker",
        max_tokens=max_formulation_tokens,
    ).content

    # ------------------------------------------------------------------
    # Step 3: Adversarial Critique (NEW)
    # ------------------------------------------------------------------
    current_step += 1
    _report("Adversarial critique", current_step)

    critique_prompt_template = ANALYSIS_CRITIQUE_TOUGH_PROMPT if tough else ANALYSIS_CRITIQUE_PROMPT
    critique_temperature = 0.2 if tough else 0.4
    critique_max_tokens = 3072 if tough else 2048

    step3 = router.generate(
        prompt=critique_prompt_template.format(
            project_name=project.name,
            formulation=formulation[:3000],
            recent_papers=recent_text,
            paper_links=paper_links,
        ),
        role="evaluator",
        temperature=critique_temperature,
        max_tokens=critique_max_tokens,
    )
    critique = step3.content

    # ------------------------------------------------------------------
    # Step 4: Refined Formulation (NEW)
    # ------------------------------------------------------------------
    current_step += 1
    _report("Refining formulation", current_step)

    step4 = router.generate(
        prompt=ANALYSIS_REFINED_FORMULATION_PROMPT.format(
            project_name=project.name,
            formulation=formulation,
            critique=critique[:3000],
        ),
        role="thinker",
        max_tokens=max_formulation_tokens,
    )
    refined_formulation = step4.content

    # ------------------------------------------------------------------
    # Steps 4b-4e: Deep Iterative — Evidence, Verification, Round 2
    #              (only when iterative_deep is True)
    # ------------------------------------------------------------------
    if iterative_deep:
        # Step 4b: Gather evidence (vault + conditional ArXiv)
        current_step += 1
        _report("Gathering evidence", current_step)

        evidence_dossier, evidence_paper_titles, triage_reason, vault_evidence_stems = _gather_evidence(
            formulation=refined_formulation,
            project=project,
            router=router,
            arxiv_config=arxiv_config,
            known_titles=known_titles,
            vault_path=vault_path,
            vault_name=vault_name,
            project_name=project.name,
            cfg=cfg,
            previous_evidence=previous_text,
            digest_text=digest_text,
        )

        # Step 4c: Verification rubric
        current_step += 1
        _report("Verifying formulation", current_step)

        verification_output = router.generate(
            prompt=VERIFICATION_RUBRIC_PROMPT.format(
                project_name=project.name,
                formulation=refined_formulation[:3000],
                evidence_dossier=evidence_dossier[:3000],
                recent_papers=recent_text,
            ),
            role="evaluator",
            max_tokens=2048,
        ).content
        verification_text = verification_output

        verdict, scores_summary, avg_score = _parse_verification_verdict(verification_output)

        # Step 4d-4e: Round 2 (conditional on REVISE verdict)
        round2_formulation = ""
        round2_verification = ""
        if verdict == "REVISE":
            # Step 4d: Re-formulate with evidence
            current_step += 1
            _report("Round 2: Re-formulating with evidence", current_step)

            round2_output = router.generate(
                prompt=EVIDENCE_REFORMULATION_PROMPT.format(
                    project_name=project.name,
                    formulation=refined_formulation,
                    verification=verification_output[:2000],
                    evidence_dossier=evidence_dossier[:3000],
                ),
                role="thinker",
                max_tokens=4096,
            ).content
            round2_formulation = round2_output

            # Use Round 2 formulation for remaining steps
            refined_formulation = round2_formulation

            # Step 4e: Light re-verification
            current_step += 1
            _report("Round 2: Re-verifying", current_step)

            round2_verification = router.generate(
                prompt=LIGHT_VERIFICATION_PROMPT.format(
                    project_name=project.name,
                    formulation=refined_formulation[:3000],
                    evidence_dossier=evidence_dossier[:2000],
                ),
                role="evaluator",
                max_tokens=1024,
            ).content
        else:
            # PASS — adjust total_steps down since Round 2 is skipped
            total_steps -= 2

    # ------------------------------------------------------------------
    # Step 5: Novelty assessment (evaluator role — uses refined formulation)
    # ------------------------------------------------------------------
    current_step += 1
    _report("Assessing novelty", current_step)

    # Extract previous novelty sections from all analyses
    prev_novelty = ""
    if "(no previous analysis" not in previous_text:
        # Handle multi-analysis format (files separated by === Analysis from ... ===)
        sections = re.split(r"=== Analysis from (\d{4}-\d{2}-\d{2}) ===", previous_text)
        novelty_parts = []
        # sections[0] is text before first separator (empty), then alternating date/content
        for i in range(1, len(sections), 2):
            date_tag = sections[i] if i < len(sections) else ""
            content_block = sections[i + 1] if i + 1 < len(sections) else ""
            # Extract novelty section from this analysis
            in_novelty = False
            novelty_lines = []
            for line in content_block.splitlines():
                if "novelty" in line.lower() and line.startswith("## "):
                    in_novelty = True
                    novelty_lines.append(line)
                elif in_novelty:
                    if line.startswith("## "):
                        break
                    novelty_lines.append(line)
            if novelty_lines:
                novelty_parts.append(f"[From {date_tag}]\n" + "\n".join(novelty_lines))
        if novelty_parts:
            prev_novelty = "\n\n".join(novelty_parts)
        else:
            # Fallback: try simple line-based extraction
            for line in previous_text.splitlines():
                if "novelty" in line.lower() or prev_novelty:
                    prev_novelty += line + "\n"
                    if line.startswith("## ") and prev_novelty.count("## ") > 1:
                        break

    step5_prompt = ANALYSIS_STEP3_NOVELTY_PROMPT.format(
        project_name=project.name,
        formulation=refined_formulation[:3000],  # Use refined formulation
        recent_papers=recent_text,
        existing_work=existing_work,
        previous_novelty=prev_novelty or "(first analysis)",
        paper_links=paper_links,
    )
    novelty = router.generate(
        prompt=step5_prompt,
        role="evaluator",
        max_tokens=2048,
    ).content

    # ------------------------------------------------------------------
    # Step 6: Novelty Pivot (NEW, CONDITIONAL)
    # ------------------------------------------------------------------
    novelty_level = _extract_novelty_level(novelty)
    pivot_suggestions = ""
    if novelty_level.lower() in ("low", "moderate"):
        current_step += 1
        _report(f"Generating pivot suggestions (novelty: {novelty_level})", current_step)

        step6 = router.generate(
            prompt=ANALYSIS_NOVELTY_PIVOT_PROMPT.format(
                novelty_level=novelty_level,
                project_name=project.name,
                formulation=refined_formulation[:2000],
                novelty=novelty[:1500],
                recent_papers=recent_text,
            ),
            role="thinker",
            max_tokens=2048,
        )
        pivot_suggestions = step6.content

    # ------------------------------------------------------------------
    # Step 7: Experiments + Feasibility (uses refined formulation)
    # ------------------------------------------------------------------
    current_step += 1
    _report("Designing experiments", current_step)

    step7_prompt = ANALYSIS_STEP4_EXPERIMENTS_PROMPT.format(
        project_name=project.name,
        formulation=refined_formulation[:2000],  # Use refined formulation
        novelty=novelty[:1500],
        recent_papers=recent_text,
        paper_links=paper_links,
    )
    experiments = router.generate(
        prompt=step7_prompt,
        role="evaluator",
        max_tokens=2048,
    ).content

    # ------------------------------------------------------------------
    # Step 8: Suggestions (includes critique context)
    # ------------------------------------------------------------------
    current_step += 1
    _report("Generating suggestions", current_step)

    # Include critique + evidence context
    critique_context = f"\nCRITIQUE SUMMARY:\n{critique[:1000]}\n" if critique else ""
    evidence_context = f"\nEVIDENCE DOSSIER:\n{evidence_dossier[:1500]}\n" if evidence_dossier else ""
    step8_prompt = ANALYSIS_STEP5_SUGGESTIONS_PROMPT.format(
        project_name=project.name,
        formulation=refined_formulation[:2000],  # Use refined formulation
        novelty=novelty[:1500],
        experiments=experiments[:1500],
        reference_context=reference_context,
        open_questions=open_questions or "(no open questions tracked yet)",
        paper_links=paper_links,
        user_description=get_user_description(cfg) if cfg is not None else "a researcher",
    )
    # Append critique + evidence context
    step8_prompt += f"\n\nADDITIONAL CONTEXT - KEY WEAKNESSES IDENTIFIED:\n{critique_context}"
    step8_prompt += evidence_context

    suggestions = router.generate(
        prompt=step8_prompt,
        role="thinker",
        max_tokens=4096,
    ).content

    # ------------------------------------------------------------------
    # Assemble final output
    # ------------------------------------------------------------------
    critique_mode = "Tough — NeurIPS/ICML Reviewer" if tough else "Constructive"
    mode_label = "Deep (Iterative)" if iterative_deep else ("Deep" if deep else "Standard")

    sections = []
    sections.append(f"> [!info] Analysis Mode: {mode_label} | Critique: {critique_mode}\n")
    sections.append(f"## Context Brief\n\n{context_brief}\n")
    sections.append(f"## Problem Formulation (Original)\n\n{formulation}\n")

    # Use Obsidian callout (collapsed by default) instead of HTML <details>
    critique_lines = critique.strip().splitlines()
    critique_callout = "\n".join(f"> {line}" for line in critique_lines)
    sections.append(f"> [!warning]- Adversarial Critique — {critique_mode}\n>\n{critique_callout}\n")

    sections.append(f"## Problem Formulation (Refined)\n\n{refined_formulation}\n")

    # Deep iterative sections: Evidence Dossier + Verification + Round 2
    if iterative_deep and evidence_dossier:
        triage_note = f"> [!note] Triage: {triage_reason}\n" if triage_reason else ""
        sections.append(f"## Evidence Dossier\n{triage_note}\n{evidence_dossier}\n")

    if iterative_deep and verification_text:
        sections.append(f"## Verification (Round 1)\n\n{verification_text}\n")

    if iterative_deep and round2_formulation:
        sections.append(f"## Problem Formulation (Round 2)\n\n{round2_formulation}\n")
        if round2_verification:
            sections.append(f"## Verification (Round 2)\n\n{round2_verification}\n")

    sections.append(f"## Novelty Assessment\n\n{novelty}\n")

    if pivot_suggestions:
        sections.append(f"\n> [!warning] Novelty rated **{novelty_level}** — pivot suggestions included\n")
        sections.append(f"## Pivot Suggestions\n\n{pivot_suggestions}\n")

    sections.append(f"## Experiment Design\n\n{experiments}\n")
    sections.append(f"## Suggestions\n\n{suggestions}\n")

    full = "\n".join(sections)

    # Post-process: fix/remove broken wikilinks in LLM-generated output
    valid_stems = _extract_valid_stems(paper_links)
    if iterative_deep:
        valid_stems.update(vault_evidence_stems)
    full = _sanitize_wikilinks(full, valid_stems)

    return IdeaAnalysis(
        project_name=project.name,
        date=datetime.now(),
        full_content=full,
        critique_text=critique,
        refined_formulation=refined_formulation,
        verification_text=verification_text,
        evidence_dossier=evidence_dossier,
        evidence_papers=evidence_paper_titles,
        mode="tough" if tough else ("deep" if deep else "standard"),
    )


# ---------------------------------------------------------------------------
# Multi-model analysis (Gemini Pro + Claude CLI)
# ---------------------------------------------------------------------------

def analyze_idea_multimodel(
    project: Project,
    router: LLMRouter,
    cfg,
    annotations: list[Annotation] | None = None,
    deep: bool = False,
    tough: bool = False,
    digest_text: str = "",
    ai_context: str = "",
    analysis_folder: str = "AI_Analysis",
    reference_md_content: str = "",
    on_step: callable = None,
    open_questions: str = "",
    tracker_file: str = "Project Tracker.md",
    vault_path: str | Path | None = None,
    feedback_mode: str = "stress_test",
    focus_area: str = "",
    reviewer_comments: str = "",
    on_critique: callable = None,
) -> IdeaAnalysis:
    """Analyze a project's research ideas using a 4-step multi-model dialogue.

    The pipeline adapts based on ``feedback_mode``:

    - **explore**: Compare 3-4 research directions, evaluate, develop top one(s)
    - **formulate**: Formalize approach with constructive feedback
    - **stress_test**: Adversarial critique (default, original behavior)
    - **pre_submit**: Simulate reviewer panel before submission
    - **post_review**: Respond to actual reviewer comments (requires reviewer_comments)

    Steps (model assignment is constant, prompts vary by mode):
        1. Gemini Pro (API) — Formulation / exploration / review analysis
        2. Claude CLI — Critique / evaluation / reviewer simulation / classification
        3. Gemini Pro (API) — Refinement / development / response drafting
        4. Claude CLI (--resume) — Synthesis / recommendation / rebuttal

    If ``on_critique`` is provided, the pipeline pauses after step 2 to let
    the researcher review and annotate the feedback before step 3.

    Args:
        project: The research project to analyze.
        router: LLM router for Gemini Pro generation.
        cfg: Full Config object.
        annotations: Related annotations from vault.
        deep: If True, uses extended prompts + web search in critique.
        tough: If True, uses harsh NeurIPS reviewer critique.
        digest_text: Content from recent ArXiv Digest files.
        ai_context: Persistent AI context string.
        analysis_folder: Name of the analysis output folder.
        reference_md_content: Raw content of <project>/Reference.md.
        on_step: Optional callback(step_name, step_number, total_steps).
        open_questions: Open research questions text.
        tracker_file: Tracker filename.
        vault_path: Path to the Obsidian vault root.
        feedback_mode: One of 'explore', 'formulate', 'stress_test',
            'pre_submit', 'post_review'.
        focus_area: Optional specific area to focus feedback on.
        reviewer_comments: Actual reviewer comments (required for post_review).
        on_critique: Optional callback(critique_text) -> str. Called after
            step 2 with critique text. Return "" to address all points,
            "SKIP" to skip refinement, or free-text guidance.
    """
    import tempfile

    if feedback_mode not in MODE_PROMPTS:
        raise ValueError(
            f"Unknown feedback_mode '{feedback_mode}'. "
            f"Choose from: {', '.join(MODE_PROMPTS)}"
        )

    if feedback_mode == "post_review" and not reviewer_comments:
        raise ValueError("post_review mode requires reviewer_comments")

    # --- Context assembly (reuse existing helpers) ---
    ann_text = _build_annotations(annotations or project.annotations)
    recent_text = digest_text or "(no recent digests — run 'papers search' first)"
    _previous_text, evolution_summary = _read_previous_analysis(project.path, analysis_folder)
    _vault = Path(vault_path) if vault_path else None
    tracker_text = _read_project_tracker(project.path, tracker_file, vault_path=_vault)
    existing_work = _build_existing_work(project)
    reference_context = _build_reference_context(reference_md_content)
    paper_links = _build_paper_links_reference(
        reference_md_content, digest_text, project, annotations,
    )

    total_steps = 4
    max_formulation_tokens = 4096 if deep else 2048

    def _report(step_name: str, step_num: int):
        if on_step:
            on_step(step_name, step_num, total_steps)

    # --- Build prompt context dict ---
    focus_instruction = (
        FOCUS_AREA_INSTRUCTION.format(focus_area=focus_area) if focus_area else ""
    )
    evidence_instruction = (
        MULTIMODEL_CRITIQUE_EVIDENCE_INSTRUCTION if deep else ""
    )

    ctx = {
        "project_name": project.name,
        "ai_context": ai_context or "(no persistent context yet)",
        "project_tracker": tracker_text,
        "annotations": ann_text,
        "recent_papers": recent_text,
        "analysis_evolution": evolution_summary,
        "reference_context": reference_context,
        "deep_extra": MULTIMODEL_DEEP_EXTRA if deep else "",
        "focus_instruction": focus_instruction,
        "existing_work": existing_work,
        "paper_links": paper_links,
        "evidence_instruction": evidence_instruction,
        "open_questions": open_questions or "(no open questions tracked yet)",
        "user_guidance_section": "",
        "reviewer_comments": reviewer_comments or "",
        "user_description": get_user_description(cfg),
        # Filled progressively:
        "formulation": "",
        "critique": "",
        "refined_formulation": "",
    }

    # --- Mode-based prompt selection ---
    step1_tmpl, step2_tmpl, step3_tmpl, step4_tmpl = MODE_PROMPTS[feedback_mode]
    labels = STEP_LABELS[feedback_mode]

    # --- Create Claude CLI backend ---
    from ai_secretary.chat.backend import create_backend

    claude_backend = create_backend("claude", cfg)
    if not claude_backend.is_available():
        raise RuntimeError("Claude CLI not available — cannot run multi-model analysis")

    # Write system prompt to a temp file
    mode_extra = MODE_SYSTEM_EXTRAS.get(feedback_mode, "")
    system_content = MULTIMODEL_CLAUDE_SYSTEM.format(
        tough_extra=MULTIMODEL_CLAUDE_SYSTEM_TOUGH_EXTRA if tough else mode_extra,
        user_description=get_user_description(cfg),
    )
    tmp = tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False)
    tmp.write(system_content)
    tmp.flush()
    tmp.close()
    system_prompt_path = Path(tmp.name)

    try:
        # ==============================================================
        # Step 1: Gemini Pro
        # ==============================================================
        _report(labels[0], 1)

        step1_prompt = step1_tmpl.format(**ctx)
        formulation = router.generate(
            prompt=step1_prompt,
            role="thinker",
            max_tokens=max_formulation_tokens,
        ).content
        ctx["formulation"] = formulation

        # ==============================================================
        # Step 2: Claude CLI
        # ==============================================================
        _report(labels[1], 2)

        step2_prompt = step2_tmpl.format(**ctx)
        response2 = claude_backend.send_message(
            prompt=step2_prompt,
            system_prompt_path=system_prompt_path,
            working_dir=Path(cfg.vault_path),
            timeout=600 if deep else 300,
        )
        critique = response2.content
        session_id = response2.session_id
        ctx["critique"] = critique

        if not session_id:
            raise RuntimeError(
                "Claude CLI did not return a session_id — cannot resume for synthesis"
            )

        if not critique or critique == "(no response)":
            raise RuntimeError("Claude CLI returned empty response in step 2")

        # Detect API errors leaked into response content
        if "API Error:" in critique or '"type":"error"' in critique:
            raise RuntimeError(f"Claude CLI returned an API error in step 2: {critique[:200]}")

        # ==============================================================
        # Critique checkpoint — let researcher review and steer
        # ==============================================================
        skip_refine = False
        if on_critique:
            user_guidance = on_critique(critique)
            if user_guidance == "SKIP":
                skip_refine = True
            elif user_guidance:
                ctx["user_guidance_section"] = USER_GUIDANCE_SECTION.format(
                    user_guidance=user_guidance,
                )

        # ==============================================================
        # Step 3: Gemini Pro
        # ==============================================================
        if skip_refine:
            _report("Skipping refinement (researcher approved)", 3)
            refined_formulation = formulation
        else:
            _report(labels[2], 3)
            step3_prompt = step3_tmpl.format(**ctx)
            refined_formulation = router.generate(
                prompt=step3_prompt,
                role="thinker",
                max_tokens=4096,
            ).content
        ctx["refined_formulation"] = refined_formulation

        # ==============================================================
        # Step 4: Claude CLI (resume)
        # ==============================================================
        _report(labels[3], 4)

        step4_prompt = step4_tmpl.format(**ctx)
        response4 = claude_backend.send_message(
            prompt=step4_prompt,
            system_prompt_path=system_prompt_path,
            working_dir=Path(cfg.vault_path),
            session_id=session_id,
            timeout=300,
        )
        synthesis = response4.content

    finally:
        # Clean up temp system prompt file
        try:
            os.unlink(system_prompt_path)
        except OSError:
            pass

    # ==============================================================
    # Assemble final output
    # ==============================================================
    mode_desc = FEEDBACK_MODES.get(feedback_mode, feedback_mode)
    mode_label = f"{mode_desc}{' (Deep)' if deep else ''}"
    critique_mode = "Tough — NeurIPS/ICML Reviewer" if tough else "Standard"

    out_labels = OUTPUT_SECTION_LABELS[feedback_mode]
    # out_labels: (step1_label, step2_label, step3_label)

    sections = []
    sections.append(
        f"> [!info] Mode: {mode_label} | Critique: {critique_mode}"
        f" | Models: Gemini Pro + Claude\n"
    )
    if focus_area:
        sections.append(f"> [!tip] Focus: {focus_area}\n")

    sections.append(f"## {out_labels[0]} (Gemini Pro)\n\n{formulation}\n")

    # Critique/evaluation as collapsed callout
    critique_lines = critique.strip().splitlines()
    critique_callout = "\n".join(f"> {line}" for line in critique_lines)
    sections.append(
        f"> [!warning]- {out_labels[1]} (Claude) — {critique_mode}\n>\n"
        f"{critique_callout}\n"
    )

    if not skip_refine:
        sections.append(
            f"## {out_labels[2]} (Gemini Pro)\n\n{refined_formulation}\n"
        )
    sections.append(f"---\n\n{synthesis}\n")

    full = "\n".join(sections)

    # Post-process: fix/remove broken wikilinks
    valid_stems = _extract_valid_stems(paper_links)
    full = _sanitize_wikilinks(full, valid_stems)

    return IdeaAnalysis(
        project_name=project.name,
        date=datetime.now(),
        problem_formulation=formulation,
        critique_text=critique,
        refined_formulation=refined_formulation,
        novelty_assessment="",
        full_content=full,
        mode=f"{feedback_mode}{'-deep' if deep else ''}",
    )
