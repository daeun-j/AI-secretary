from __future__ import annotations

import os
import re
from datetime import datetime
from pathlib import Path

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
)
from ai_secretary.llm.router import LLMRouter
from ai_secretary.vault.models import Annotation, IdeaAnalysis, PaperResult, Project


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
            f"- {ann.title} ({ann.year}): {ann.content_summary[:100]}"
        )
    return "\n".join(lines) if lines else "(none)"


def _build_reference_context(
    reference_md_content: str,
    max_chars: int = 4000,
) -> str:
    """Build reference context from Reference.md.

    Args:
        reference_md_content: Raw content of the project's Reference.md file.
            Contains [[wikilinks]] organized by category with inline notes.
    """
    if not reference_md_content:
        return "(no Reference.md found)"

    parts = []
    parts.append("### Reference.md (researcher's paper organization)\n")
    parts.append(reference_md_content[:max_chars])

    return "\n".join(parts)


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
    """
    ann_text = _build_annotations(annotations or project.annotations)
    recent_text = digest_text or "(no recent digests — run 'papers search' first)"
    previous_text, evolution_summary = _read_previous_analysis(project.path, analysis_folder)
    _vault = Path(vault_path) if vault_path else None
    tracker_text = _read_project_tracker(project.path, tracker_file, vault_path=_vault)
    ideas_content = _sort_and_budget_content(project.raw_content, total_budget=4000)
    detailed_notes = _build_detailed_notes(project.raw_content, deep=deep)
    existing_work = _build_existing_work(project)
    reference_context = _build_reference_context(reference_md_content)

    # Calculate total steps: 8 (with optional pivot step at 6)
    total_steps = 8
    current_step = 0
    max_formulation_tokens = 4096 if deep else 2048

    def _report(step_name: str, step_num: int):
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
        ideas_content=ideas_content,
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
        context_brief=context_brief,
        detailed_notes=detailed_notes,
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

    # Include critique context
    critique_context = f"\nCRITIQUE SUMMARY:\n{critique[:1000]}\n" if critique else ""
    step8_prompt = ANALYSIS_STEP5_SUGGESTIONS_PROMPT.format(
        project_name=project.name,
        formulation=refined_formulation[:2000],  # Use refined formulation
        novelty=novelty[:1500],
        experiments=experiments[:1500],
        reference_context=reference_context,
        open_questions=open_questions or "(no open questions tracked yet)",
    )
    # Append critique context
    step8_prompt += f"\n\nADDITIONAL CONTEXT - KEY WEAKNESSES IDENTIFIED:\n{critique_context}"

    suggestions = router.generate(
        prompt=step8_prompt,
        role="thinker",
        max_tokens=4096,
    ).content

    # ------------------------------------------------------------------
    # Assemble final output
    # ------------------------------------------------------------------
    critique_mode = "Tough — NeurIPS/ICML Reviewer" if tough else "Constructive"

    sections = []
    sections.append(f"> [!info] Analysis Mode: {'Deep' if deep else 'Standard'} | Critique: {critique_mode}\n")
    sections.append(f"## Context Brief\n\n{context_brief}\n")
    sections.append(f"## Problem Formulation (Original)\n\n{formulation}\n")

    # Use Obsidian callout (collapsed by default) instead of HTML <details>
    critique_lines = critique.strip().splitlines()
    critique_callout = "\n".join(f"> {line}" for line in critique_lines)
    sections.append(f"> [!warning]- Adversarial Critique — {critique_mode}\n>\n{critique_callout}\n")

    sections.append(f"## Problem Formulation (Refined)\n\n{refined_formulation}\n")
    sections.append(f"## Novelty Assessment\n\n{novelty}\n")

    if pivot_suggestions:
        sections.append(f"\n> [!warning] Novelty rated **{novelty_level}** — pivot suggestions included\n")
        sections.append(f"## Pivot Suggestions\n\n{pivot_suggestions}\n")

    sections.append(f"## Experiment Design\n\n{experiments}\n")
    sections.append(f"## Suggestions\n\n{suggestions}\n")

    full = "\n".join(sections)

    return IdeaAnalysis(
        project_name=project.name,
        date=datetime.now(),
        full_content=full,
        critique_text=critique,
        refined_formulation=refined_formulation,
        mode="tough" if tough else ("deep" if deep else "standard"),
    )
