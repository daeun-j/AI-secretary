from __future__ import annotations

import logging
import re
import tempfile
import urllib.request
from pathlib import Path

from ai_secretary.analysis.prompts import (
    PAPER_REFERENCE_FULL_PROMPT,
    PAPER_REFERENCE_PROMPT,
    PAPER_SUMMARY_FULL_PROMPT,
    PAPER_SUMMARY_PROMPT,
)
from ai_secretary.llm.router import LLMRouter
from ai_secretary.vault.models import PaperResult, Project

logger = logging.getLogger(__name__)

_PDF_TEXT_LIMIT = 30_000  # chars — keeps LLM context manageable


def download_and_extract_pdf(pdf_url: str) -> str | None:
    """Download a PDF from *pdf_url* and return its text, or None on failure.

    The temporary file is deleted immediately after extraction.
    """
    try:
        import fitz  # pymupdf
    except ImportError:
        logger.warning("pymupdf not installed — skipping full-text extraction")
        return None

    fd = None
    tmp_path: Path | None = None
    try:
        fd, tmp_name = tempfile.mkstemp(suffix=".pdf")
        tmp_path = Path(tmp_name)

        req = urllib.request.Request(pdf_url, headers={"User-Agent": "ai-secretary/0.1"})
        with urllib.request.urlopen(req, timeout=60) as resp, open(fd, "wb") as f:
            fd = None  # ownership transferred to open()
            f.write(resp.read())

        doc = fitz.open(str(tmp_path))
        pages_text: list[str] = []
        char_count = 0
        for page in doc:
            text = page.get_text()
            pages_text.append(text)
            char_count += len(text)
            if char_count >= _PDF_TEXT_LIMIT:
                break
        doc.close()

        full_text = "\n".join(pages_text)[:_PDF_TEXT_LIMIT]
        if len(full_text.strip()) < 200:
            logger.warning("Extracted PDF text too short — falling back to abstract")
            return None
        return full_text
    except Exception as exc:
        logger.warning("PDF download/extract failed for %s: %s", pdf_url, exc)
        return None
    finally:
        if fd is not None:
            import os
            os.close(fd)
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink()


def _build_paper_context(paper: PaperResult, project: Project) -> tuple[str, str, str]:
    """Build shared context for paper summarization prompts.

    Returns (project_context, abstract_text, abstract_note).
    """
    project_context = (
        f"{project.name} - "
        f"Keywords: {', '.join(project.keywords[:10])}. "
        f"Ideas: {'; '.join(project.ideas[:3])}"
    )

    abstract_text = paper.abstract[:1500]
    if len(paper.abstract.strip()) < 100:
        abstract_note = (
            "NOTE: The abstract is very short or incomplete (likely from Google Scholar). "
            "Infer the paper's content from the title and any available text. "
            "Still fill in all sections with your best technical inference.\n\n"
        )
    else:
        abstract_note = ""

    return project_context, abstract_text, abstract_note


def summarize_paper(
    paper: PaperResult,
    project: Project,
    router: LLMRouter,
    full_text: str | None = None,
) -> str:
    """Generate a brief 3-bullet summary (What/How/Relevance) for digests.

    If *full_text* is provided, uses the full-paper prompt for richer output.
    """
    project_context, abstract_text, abstract_note = _build_paper_context(paper, project)

    if full_text:
        prompt = PAPER_SUMMARY_FULL_PROMPT.format(
            project_context=project_context,
            title=paper.title,
            authors=", ".join(paper.authors[:5]),
            full_text=full_text,
        )
        max_tokens = 2048
    else:
        prompt = PAPER_SUMMARY_PROMPT.format(
            project_context=project_context,
            title=paper.title,
            authors=", ".join(paper.authors[:5]),
            abstract=abstract_text,
            abstract_note=abstract_note,
        )
        max_tokens = 1024

    response = router.generate(
        prompt=prompt,
        role="summarizer",
        max_tokens=max_tokens,
    )
    return response.content


def summarize_paper_detailed(
    paper: PaperResult,
    project: Project,
    router: LLMRouter,
    full_text: str | None = None,
) -> str:
    """Generate a detailed structured summary for individual Reference pages.

    If *full_text* is provided, uses the full-paper prompt for deeper analysis.
    """
    project_context, abstract_text, abstract_note = _build_paper_context(paper, project)

    if full_text:
        prompt = PAPER_REFERENCE_FULL_PROMPT.format(
            project_context=project_context,
            title=paper.title,
            authors=", ".join(paper.authors[:5]),
            full_text=full_text,
        )
        max_tokens = 3072
    else:
        prompt = PAPER_REFERENCE_PROMPT.format(
            project_context=project_context,
            title=paper.title,
            authors=", ".join(paper.authors[:5]),
            abstract=abstract_text,
            abstract_note=abstract_note,
        )
        max_tokens = 2048

    response = router.generate(
        prompt=prompt,
        role="summarizer",
        max_tokens=max_tokens,
    )
    return response.content


def _extract_code_url(detailed_summary: str) -> str:
    """Extract a code repository URL from the ## Code section of a detailed summary."""
    # Find the ## Code section
    match = re.search(r"## Code\s*\n(.+?)(?:\n##|\Z)", detailed_summary, re.DOTALL)
    if not match:
        return ""
    code_section = match.group(1).strip()
    # Look for URLs in the section
    url_match = re.search(r"https?://[^\s)\]]+", code_section)
    if url_match:
        return url_match.group(0).rstrip(".,;:")
    return ""


def summarize_papers(
    papers: list[PaperResult],
    project: Project,
    router: LLMRouter,
    relevance_threshold: int = 5,
) -> list[PaperResult]:
    """Summarize papers above relevance threshold.

    Generates both a brief summary (for digests) and a detailed summary
    (for individual Reference pages).

    For highly relevant papers (score >= 7) with a PDF URL, attempts to
    download the full paper and use it for richer summarization.
    """
    for paper in papers:
        if paper.relevance_score >= relevance_threshold:
            # Attempt full-text extraction for highly relevant papers
            full_text: str | None = None
            if paper.relevance_score >= 7 and paper.pdf_url:
                logger.info("Downloading full PDF for: %s", paper.title)
                full_text = download_and_extract_pdf(paper.pdf_url)
                if full_text:
                    paper.full_context = True
                    logger.info("Full-text extracted (%d chars) for: %s", len(full_text), paper.title)

            try:
                paper.summary = summarize_paper(paper, project, router, full_text=full_text)
                paper.detailed_summary = summarize_paper_detailed(paper, project, router, full_text=full_text)
                paper.code_url = _extract_code_url(paper.detailed_summary)
            except Exception:
                paper.summary = f"# Abstract\n{paper.abstract}\n"
                paper.detailed_summary = ""
    return papers
