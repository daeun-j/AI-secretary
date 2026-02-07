from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

from ai_secretary.analysis.prompts import (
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
    max_chars: int = 2000,
) -> str:
    """Read the most recent previous analysis for evolution tracking."""
    analysis_dir = project_path / analysis_folder
    if not analysis_dir.exists():
        return "(no previous analysis found)"

    # Find most recent analysis file
    md_files = sorted(analysis_dir.glob("*.md"), reverse=True)
    if not md_files:
        return "(no previous analysis found)"

    latest = md_files[0]
    try:
        content = latest.read_text(encoding="utf-8")
    except OSError:
        return "(could not read previous analysis)"

    # Strip frontmatter
    if content.startswith("---"):
        end = content.find("---", 3)
        if end != -1:
            content = content[end + 3:].strip()

    # Extract key sections: novelty, experiments, formulation
    extracted = []
    current_section = None
    for line in content.splitlines():
        if line.startswith("## "):
            current_section = line.strip()
            lsec = current_section.lower()
            if any(k in lsec for k in ("novelty", "experiment", "formulation", "feasibility")):
                extracted.append(f"\n{current_section}")
        elif current_section and any(
            k in current_section.lower()
            for k in ("novelty", "experiment", "formulation", "feasibility")
        ):
            extracted.append(line)

    result = "\n".join(extracted).strip()
    if not result:
        # Fallback: just use first N chars
        result = content[:max_chars]

    date_hint = latest.stem  # e.g. "2026-02-05"
    return f"[From {date_hint}]\n{result[:max_chars]}"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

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
    linked_papers: dict[str, str] | None = None,
    max_chars: int = 4000,
) -> str:
    """Build rich reference context from Reference.md + resolved linked papers.

    Args:
        reference_md_content: Raw content of the project's Reference.md file.
            Contains [[wikilinks]] organized by category with inline notes.
        linked_papers: Dict of {paper_name: summary_content} for resolved wikilinks.
    """
    if not reference_md_content:
        return "(no Reference.md found)"

    parts = []

    # Include the Reference.md structure (categories + notes about each paper)
    # This is valuable because the user organized papers by topic with annotations
    parts.append("### Reference.md (researcher's paper organization)\n")
    parts.append(reference_md_content[:2500])

    # Add resolved linked paper summaries
    if linked_papers:
        parts.append("\n\n### Resolved Paper Details\n")
        used = sum(len(p) for p in parts)
        for name, content in linked_papers.items():
            if used >= max_chars:
                break
            snippet = content[:300]
            entry = f"- **{name}**: {snippet}\n"
            parts.append(entry)
            used += len(entry)

    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Main multi-step analysis
# ---------------------------------------------------------------------------

def analyze_idea(
    project: Project,
    router: LLMRouter,
    annotations: list[Annotation] | None = None,
    deep: bool = False,
    recent_papers: list[PaperResult] | None = None,
    ai_context: str = "",
    analysis_folder: str = "AI_Analysis",
    reference_md_content: str = "",
    linked_papers: dict[str, str] | None = None,
    on_step: callable = None,
) -> IdeaAnalysis:
    """Analyze a project's research ideas using a multi-step LLM pipeline.

    Args:
        project: The research project to analyze.
        router: LLM router for generation.
        annotations: Related annotations from vault.
        deep: If True, uses extended prompts with more mathematical rigor.
        recent_papers: Recently found papers from ArXiv/Scholar search.
        ai_context: Persistent AI context string for the project.
        analysis_folder: Name of the analysis output folder.
        reference_md_content: Raw content of <project>/Reference.md.
        linked_papers: Dict of {paper_name: content} resolved from [[wikilinks]].
        on_step: Optional callback(step_name, step_number, total_steps)
                 for progress reporting.
    """
    ann_text = _build_annotations(annotations or project.annotations)
    recent_text = _build_recent_papers(recent_papers)
    previous_text = _read_previous_analysis(project.path, analysis_folder)
    ideas_content = _sort_and_budget_content(project.raw_content, total_budget=4000)
    detailed_notes = _build_detailed_notes(project.raw_content, deep=deep)
    existing_work = _build_existing_work(project)
    reference_context = _build_reference_context(
        reference_md_content, linked_papers,
    )

    total_steps = 5
    def _report(step_name: str, step_num: int):
        if on_step:
            on_step(step_name, step_num, total_steps)

    # ------------------------------------------------------------------
    # Step 1: Context synthesis (context_builder role — fast, cheap)
    # ------------------------------------------------------------------
    _report("Building context", 1)

    step1_prompt = ANALYSIS_STEP1_CONTEXT_PROMPT.format(
        project_name=project.name,
        ai_context=ai_context or "(no persistent context yet)",
        ideas_content=ideas_content,
        recent_papers=recent_text,
        annotations=ann_text,
        previous_analysis=previous_text,
    )
    context_brief = router.generate(
        prompt=step1_prompt,
        role="context_builder",
        max_tokens=1024,
    ).content

    # ------------------------------------------------------------------
    # Step 2: Problem formulation + Math framework (thinker role — deep)
    # ------------------------------------------------------------------
    _report("Formulating problem", 2)

    step2_template = ANALYSIS_STEP2_DEEP_PROMPT if deep else ANALYSIS_STEP2_FORMULATION_PROMPT
    step2_prompt = step2_template.format(
        project_name=project.name,
        context_brief=context_brief,
        detailed_notes=detailed_notes,
    )
    formulation = router.generate(
        prompt=step2_prompt,
        role="thinker",
        max_tokens=4096 if deep else 2048,
    ).content

    # ------------------------------------------------------------------
    # Step 3: Novelty assessment (evaluator role — critical eye)
    # ------------------------------------------------------------------
    _report("Assessing novelty", 3)

    # Extract previous novelty section if available
    prev_novelty = ""
    if "(no previous analysis" not in previous_text:
        for line in previous_text.splitlines():
            if "novelty" in line.lower() or prev_novelty:
                prev_novelty += line + "\n"
                if line.startswith("## ") and prev_novelty.count("## ") > 1:
                    break

    step3_prompt = ANALYSIS_STEP3_NOVELTY_PROMPT.format(
        project_name=project.name,
        formulation=formulation[:3000],
        recent_papers=recent_text,
        existing_work=existing_work,
        previous_novelty=prev_novelty or "(first analysis)",
    )
    novelty = router.generate(
        prompt=step3_prompt,
        role="evaluator",
        max_tokens=2048,
    ).content

    # ------------------------------------------------------------------
    # Step 4: Experiments + Feasibility (evaluator role)
    # ------------------------------------------------------------------
    _report("Designing experiments", 4)

    step4_prompt = ANALYSIS_STEP4_EXPERIMENTS_PROMPT.format(
        project_name=project.name,
        formulation=formulation[:2000],
        novelty=novelty[:1500],
        recent_papers=recent_text,
    )
    experiments = router.generate(
        prompt=step4_prompt,
        role="evaluator",
        max_tokens=2048,
    ).content

    # ------------------------------------------------------------------
    # Step 5: Suggestions (thinker role — constructive advisor)
    # ------------------------------------------------------------------
    _report("Generating suggestions", 5)

    step5_prompt = ANALYSIS_STEP5_SUGGESTIONS_PROMPT.format(
        project_name=project.name,
        formulation=formulation[:2000],
        novelty=novelty[:1500],
        experiments=experiments[:1500],
        reference_context=reference_context,
    )
    suggestions = router.generate(
        prompt=step5_prompt,
        role="thinker",
        max_tokens=4096,
    ).content

    # ------------------------------------------------------------------
    # Assemble final output
    # ------------------------------------------------------------------
    sections = [
        f"# Idea Analysis - {project.name}\n",
        f"*Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}*\n",
        f"*Mode: {'Deep' if deep else 'Standard'} | "
        f"Steps: context → formulation → novelty → experiments → suggestions*\n",
    ]

    # Include evolution note if we have previous analysis
    if "(no previous analysis" not in previous_text:
        date_hint = previous_text.split("\n")[0] if previous_text else ""
        sections.append(
            f"\n> [!info] Evolution\n"
            f"> This analysis builds on a previous analysis {date_hint}. "
            f"Changes in direction and new findings are reflected below.\n"
        )

    if recent_papers:
        n_papers = len(recent_papers)
        top_paper = max(recent_papers, key=lambda p: p.relevance_score)
        sections.append(
            f"\n> [!note] Recent Landscape\n"
            f"> {n_papers} recent papers were considered. "
            f"Most relevant: **{top_paper.title}** ({top_paper.relevance_score:.0f}/10)\n"
        )

    sections.append(f"\n{formulation}\n")
    sections.append(f"\n{novelty}\n")
    sections.append(f"\n{experiments}\n")
    sections.append(f"\n{suggestions}\n")

    full = "\n".join(sections)

    return IdeaAnalysis(
        project_name=project.name,
        date=datetime.now(),
        full_content=full,
    )
