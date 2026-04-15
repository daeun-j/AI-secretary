"""Google Scholar search module."""
from __future__ import annotations

import re
from datetime import datetime

from ai_secretary.vault.models import PaperResult


def _sanitize_query(text: str) -> str:
    """Strip LaTeX, markdown, and special chars."""
    text = re.sub(r"\$\$.*?\$\$", " ", text, flags=re.DOTALL)
    text = re.sub(r"\$[^$]+?\$", " ", text)
    text = re.sub(r"\\[a-zA-Z]+\{[^}]*\}", " ", text)
    text = re.sub(r"\\[a-zA-Z]+", " ", text)
    text = re.sub(r"\*{1,3}", "", text)
    text = re.sub(r"[{}^~\\$#|<>]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def search_scholar(
    main_keywords: list[str] | None = None,
    extra_keywords: list[str] | None = None,
    project_name: str = "",
    max_results: int = 10,
    year_from: int | None = None,
) -> list[PaperResult]:
    """Search Google Scholar for papers.

    Args:
        main_keywords: Core search terms.
        extra_keywords: Additional broadening terms.
        project_name: Fallback search term.
        max_results: Maximum papers to return.
        year_from: Only include papers from this year onwards.

    Returns:
        List of PaperResult with source="scholar".
    """
    try:
        from scholarly import scholarly
    except ImportError:
        return []

    # Build query string
    main = [_sanitize_query(k) for k in (main_keywords or []) if _sanitize_query(k)]
    extra = [_sanitize_query(k) for k in (extra_keywords or []) if _sanitize_query(k)]

    if main and extra:
        query = f"({' OR '.join(main)}) ({' OR '.join(extra)})"
    elif main:
        query = " OR ".join(main)
    elif extra:
        query = " OR ".join(extra)
    else:
        query = _sanitize_query(project_name)

    if not query or len(query) < 5:
        return []

    results: list[PaperResult] = []
    seen_titles: set[str] = set()

    try:
        search_results = scholarly.search_pubs(query, year_low=year_from)

        for _ in range(max_results):
            try:
                pub = next(search_results)
            except StopIteration:
                break

            bib = pub.get("bib", {})
            title = bib.get("title", "").strip()
            if not title:
                continue

            # Deduplicate within results
            title_lower = title.lower()
            if title_lower in seen_titles:
                continue
            seen_titles.add(title_lower)

            abstract = bib.get("abstract", "")
            authors = bib.get("author", [])
            if isinstance(authors, str):
                authors = [a.strip() for a in authors.split(" and ")]

            # Parse year
            year_str = bib.get("pub_year", "")
            try:
                year = int(year_str)
                pub_date = datetime(year, 1, 1)
            except (ValueError, TypeError):
                pub_date = datetime.now()

            # Use URL or eprint as ID
            url = pub.get("pub_url", "") or pub.get("eprint_url", "")
            paper_id = bib.get("url", url) or f"scholar_{title_lower[:30]}"

            results.append(
                PaperResult(
                    arxiv_id=paper_id,
                    title=title,
                    authors=authors[:10],
                    abstract=abstract,
                    published=pub_date,
                    pdf_url=pub.get("eprint_url", ""),
                    source="scholar",
                )
            )

    except Exception:
        # Scholar can be rate-limited or blocked; fail gracefully
        pass

    return results
