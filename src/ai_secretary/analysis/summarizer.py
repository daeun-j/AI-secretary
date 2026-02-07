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
    prompt = PAPER_SUMMARY_PROMPT.format(
        project_context=project_context,
        title=paper.title,
        authors=", ".join(paper.authors[:5]),
        abstract=paper.abstract[:1500],
    )
    response = router.generate(
        prompt=prompt,
        role="summarizer",
        max_tokens=1024,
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
