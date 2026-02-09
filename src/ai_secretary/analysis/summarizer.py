from __future__ import annotations

from ai_secretary.analysis.prompts import PAPER_SUMMARY_PROMPT
from ai_secretary.llm.router import LLMRouter
from ai_secretary.vault.models import PaperResult, Project


def summarize_paper(
    paper: PaperResult,
    project: Project,
    router: LLMRouter,
) -> str:
    """Summarize a single paper using the summarizer role."""
    project_context = (
        f"{project.name} - "
        f"Keywords: {', '.join(project.keywords[:10])}. "
        f"Ideas: {'; '.join(project.ideas[:3])}"
    )

    # Detect short/missing abstracts (common with Google Scholar)
    abstract_text = paper.abstract[:1500]
    if len(paper.abstract.strip()) < 100:
        abstract_note = (
            "NOTE: The abstract is very short or incomplete (likely from Google Scholar). "
            "Infer the paper's content from the title and any available text. "
            "Still fill in all sections with your best technical inference.\n\n"
        )
    else:
        abstract_note = ""

    prompt = PAPER_SUMMARY_PROMPT.format(
        project_context=project_context,
        title=paper.title,
        authors=", ".join(paper.authors[:5]),
        abstract=abstract_text,
        abstract_note=abstract_note,
    )
    response = router.generate(
        prompt=prompt,
        role="summarizer",
        max_tokens=2048,
    )
    return response.content


def summarize_papers(
    papers: list[PaperResult],
    project: Project,
    router: LLMRouter,
    relevance_threshold: int = 5,
) -> list[PaperResult]:
    """Summarize papers above relevance threshold."""
    for paper in papers:
        if paper.relevance_score >= relevance_threshold:
            try:
                paper.summary = summarize_paper(paper, project, router)
            except Exception:
                paper.summary = f"# Abstract\n{paper.abstract}\n"
    return papers
