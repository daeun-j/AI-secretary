from __future__ import annotations

import re
from datetime import datetime, timedelta

import arxiv

from ai_secretary.config import ArxivConfig
from ai_secretary.llm.router import LLMRouter
from ai_secretary.vault.models import PaperResult, Project


def _sanitize_query(text: str) -> str:
    """Strip LaTeX, markdown, and special chars that break ArXiv API."""
    # Remove LaTeX math blocks: $...$ and $$...$$
    text = re.sub(r"\$\$.*?\$\$", " ", text, flags=re.DOTALL)
    text = re.sub(r"\$[^$]+?\$", " ", text)
    # Remove LaTeX commands: \mathcal{L}, \text{foo}, etc.
    text = re.sub(r"\\[a-zA-Z]+\{[^}]*\}", " ", text)
    text = re.sub(r"\\[a-zA-Z]+", " ", text)
    # Remove markdown bold/italic
    text = re.sub(r"\*{1,3}", "", text)
    # Remove special chars that ArXiv can't handle
    text = re.sub(r"[{}^~\\$#|<>]", " ", text)
    # Collapse whitespace
    text = re.sub(r"\s+", " ", text).strip()
    return text


def build_search_queries(
    project: Project,
    config: ArxivConfig,
    main_keywords: list[str] | None = None,
    extra_keywords: list[str] | None = None,
) -> list[str]:
    """Build ArXiv search queries from main and extra keywords.

    Strategy:
    - main_keywords: core terms. Each one generates its own independent query.
      These define the core search scope.
    - extra_keywords: broadening terms. All ORed into one additional query.
      These catch related papers outside the main scope.
    - If no main_keywords, falls back to project name + vault-extracted keywords.
    """
    queries = []

    main = main_keywords or []
    extra = extra_keywords or []

    # Sanitize
    main = [_sanitize_query(k) for k in main if _sanitize_query(k)]
    extra = [_sanitize_query(k) for k in extra if _sanitize_query(k)]

    if main:
        # Each main keyword is its own query (defines core scope)
        for mk in main:
            if len(mk) >= 3:
                queries.append(f'"{mk}"')
        # Extra keywords as one OR query (broadens search)
        if extra:
            extra_phrases = [f'"{e}"' for e in extra if len(e) >= 3]
            if extra_phrases:
                queries.append(" OR ".join(extra_phrases))
    else:
        # Fallback: project name + vault keywords
        clean_name = _sanitize_query(project.name)
        if len(clean_name) >= 5:
            queries.append(f'"{clean_name}"')

        if project.keywords:
            clean_kw = [_sanitize_query(k) for k in project.keywords[:10]]
            phrases = [k for k in clean_kw if len(k) >= 3]
            if phrases:
                queries.append(" OR ".join(f'"{p}"' for p in phrases))

    return queries


def search_arxiv(
    project: Project,
    config: ArxivConfig,
    categories: list[str] | None = None,
    main_keywords: list[str] | None = None,
    extra_keywords: list[str] | None = None,
) -> list[PaperResult]:
    """Search ArXiv for papers relevant to a project."""
    cats = categories or config.default_categories
    queries = build_search_queries(project, config, main_keywords, extra_keywords)
    if not queries:
        return []

    cutoff = datetime.now() - timedelta(days=config.search_window_days)
    seen_ids: set[str] = set()
    results: list[PaperResult] = []

    client = arxiv.Client()

    for query_text in queries:
        cat_filter = " OR ".join(f"cat:{c}" for c in cats)
        full_query = f"({query_text}) AND ({cat_filter})"

        search = arxiv.Search(
            query=full_query,
            max_results=config.max_results_per_project,
            sort_by=arxiv.SortCriterion.SubmittedDate,
            sort_order=arxiv.SortOrder.Descending,
        )

        try:
            for paper in client.results(search):
                arxiv_id = paper.entry_id.split("/")[-1]
                if arxiv_id in seen_ids:
                    continue
                seen_ids.add(arxiv_id)

                pub_date = paper.published.replace(tzinfo=None)
                if pub_date < cutoff:
                    continue

                results.append(
                    PaperResult(
                        arxiv_id=arxiv_id,
                        title=paper.title.replace("\n", " "),
                        authors=[a.name for a in paper.authors],
                        abstract=paper.summary.replace("\n", " "),
                        published=pub_date,
                        categories=[c for c in paper.categories if c in cats] or list(paper.categories[:3]),
                        pdf_url=paper.pdf_url or "",
                    )
                )
        except Exception:
            # Skip queries that fail (bad chars, API errors) and continue
            continue

    return results


def search_arxiv_deep(
    project: Project,
    config: ArxivConfig,
    categories: list[str] | None = None,
    main_keywords: list[str] | None = None,
    extra_keywords: list[str] | None = None,
    years: int = 5,
    max_results: int = 100,
) -> list[PaperResult]:
    """Deep ArXiv search for literature review (multi-year window, relevance-sorted).

    Unlike search_arxiv which finds recent papers (7-day window sorted by date),
    this searches a wider time range sorted by relevance for comprehensive
    literature review and Reference.md generation.
    """
    cats = categories or config.default_categories
    queries = build_search_queries(project, config, main_keywords, extra_keywords)
    if not queries:
        return []

    cutoff = datetime.now() - timedelta(days=years * 365)
    seen_ids: set[str] = set()
    results: list[PaperResult] = []

    client = arxiv.Client()

    for query_text in queries:
        cat_filter = " OR ".join(f"cat:{c}" for c in cats)
        full_query = f"({query_text}) AND ({cat_filter})"

        search = arxiv.Search(
            query=full_query,
            max_results=max_results,
            sort_by=arxiv.SortCriterion.Relevance,
        )

        try:
            for paper in client.results(search):
                arxiv_id = paper.entry_id.split("/")[-1]
                if arxiv_id in seen_ids:
                    continue
                seen_ids.add(arxiv_id)

                pub_date = paper.published.replace(tzinfo=None)
                if pub_date < cutoff:
                    continue

                results.append(
                    PaperResult(
                        arxiv_id=arxiv_id,
                        title=paper.title.replace("\n", " "),
                        authors=[a.name for a in paper.authors],
                        abstract=paper.summary.replace("\n", " "),
                        published=pub_date,
                        categories=[c for c in paper.categories if c in cats] or list(paper.categories[:3]),
                        pdf_url=paper.pdf_url or "",
                    )
                )
        except Exception:
            continue

    return results


def search_arxiv_chat(
    query: str,
    categories: list[str] | None = None,
    max_results: int = 5,
    years: int = 3,
) -> list[PaperResult]:
    """Lightweight ArXiv search for interactive chat (no LLM scoring).

    Takes a free-form query string, sanitizes it, and returns papers sorted
    by ArXiv relevance. Designed for the <<ARXIV: query>> tag in chat mode.
    """
    clean = _sanitize_query(query)
    if len(clean) < 3:
        return []

    cats = categories or ["cs.CV", "cs.AI", "cs.LG", "cs.SD", "cs.RO"]
    cutoff = datetime.now() - timedelta(days=years * 365)

    cat_filter = " OR ".join(f"cat:{c}" for c in cats)
    full_query = f"({clean}) AND ({cat_filter})"

    search = arxiv.Search(
        query=full_query,
        max_results=max_results,
        sort_by=arxiv.SortCriterion.Relevance,
    )

    results: list[PaperResult] = []
    client = arxiv.Client()

    try:
        for paper in client.results(search):
            pub_date = paper.published.replace(tzinfo=None)
            if pub_date < cutoff:
                continue
            results.append(
                PaperResult(
                    arxiv_id=paper.entry_id.split("/")[-1],
                    title=paper.title.replace("\n", " "),
                    authors=[a.name for a in paper.authors],
                    abstract=paper.summary.replace("\n", " "),
                    published=pub_date,
                    categories=list(paper.categories[:3]),
                    pdf_url=paper.pdf_url or "",
                )
            )
    except Exception:
        pass

    return results


def deduplicate(
    papers: list[PaperResult],
    known_titles: set[str],
) -> list[PaperResult]:
    """Remove papers already in Zotero or annotations."""
    filtered = []
    for p in papers:
        title_lower = p.title.lower().strip()
        if title_lower not in known_titles:
            filtered.append(p)
    return filtered


def score_relevance(
    papers: list[PaperResult],
    project: Project,
    router: LLMRouter,
    research_goal: str = "",
) -> list[PaperResult]:
    """Score paper relevance using the searcher role.

    Args:
        research_goal: Research Goal section extracted from AI_Context.md.
            If provided, used as the primary project context for scoring.
    """
    if not papers:
        return papers

    if research_goal:
        project_context = (
            f"Project: {project.name}\n"
            f"Research Goal:\n{research_goal}\n"
        )
    else:
        project_context = (
            f"Project: {project.name}\n"
            f"Keywords: {', '.join(project.keywords[:15])}\n"
            f"Ideas: {'; '.join(project.ideas[:5])}\n"
        )

    for paper in papers:
        prompt = (
            f"Rate the relevance of this paper to the research project on a scale of 0-10.\n\n"
            f"PROJECT CONTEXT:\n{project_context}\n\n"
            f"PAPER:\nTitle: {paper.title}\nAbstract: {paper.abstract}\n\n"
            f"Reply with ONLY a single integer 0-10."
        )
        try:
            response = router.generate(
                prompt=prompt,
                role="searcher",
                max_tokens=16,
            )
            score_match = re.search(r"\b(\d+)\b", response.content.strip())
            paper.relevance_score = float(score_match.group(1)) if score_match else 5.0
            paper.relevance_score = min(10.0, max(0.0, paper.relevance_score))
        except Exception:
            paper.relevance_score = 5.0

    return papers


def search_and_filter(
    project: Project,
    config: ArxivConfig,
    known_titles: set[str],
    router: LLMRouter,
    categories: list[str] | None = None,
    main_keywords: list[str] | None = None,
    extra_keywords: list[str] | None = None,
    min_relevance: int = 5,
    research_goal: str = "",
) -> list[PaperResult]:
    """Full pipeline: search -> dedup -> score -> filter -> sort."""
    papers = search_arxiv(project, config, categories, main_keywords, extra_keywords)
    papers = deduplicate(papers, known_titles)
    papers = score_relevance(papers, project, router, research_goal=research_goal)
    papers = [p for p in papers if p.relevance_score >= min_relevance]
    papers.sort(key=lambda p: -p.relevance_score)
    return papers
