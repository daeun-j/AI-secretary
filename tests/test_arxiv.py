from __future__ import annotations

from datetime import datetime

from ai_secretary.config import ArxivConfig
from ai_secretary.vault.models import PaperResult, Project


def test_paper_result_filename():
    paper = PaperResult(
        arxiv_id="2026.12345",
        title="A Novel Approach to Dance Generation",
        authors=["John Smith", "Jane Doe"],
        abstract="We propose...",
        published=datetime(2026, 1, 15),
    )
    assert paper.author_last_name == "Smith"
    stem = paper.filename_stem
    assert stem.startswith("2026_")
    assert "Smith" in stem


def test_paper_result_no_authors():
    paper = PaperResult(
        arxiv_id="2026.99999",
        title="Test Paper",
        authors=[],
        abstract="...",
        published=datetime(2026, 2, 1),
    )
    assert paper.author_last_name == "Unknown"


def test_build_search_queries():
    from ai_secretary.arxiv.search import build_search_queries

    project = Project(
        name="Test Motion Generation",
        path="/tmp/test",
        keywords=["dance generation", "motion synthesis"],
        ideas=[],
    )
    config = ArxivConfig()

    # With main + extra keywords
    queries = build_search_queries(
        project, config,
        main_keywords=["dance motion generation"],
        extra_keywords=["diffusion editing", "text-to-motion"],
    )
    assert len(queries) >= 1
    # Main keyword should appear in query
    assert any("dance motion generation" in q for q in queries)
    # Extra keywords should be ORed alongside
    assert any("diffusion editing" in q for q in queries)

    # Without main keywords - falls back to project name + vault keywords
    queries_fallback = build_search_queries(project, config)
    assert len(queries_fallback) >= 1
    assert any("Test Motion Generation" in q for q in queries_fallback)


def test_deduplicate():
    from ai_secretary.arxiv.search import deduplicate

    papers = [
        PaperResult(
            arxiv_id="1", title="Known Paper", authors=[], abstract="",
            published=datetime.now(),
        ),
        PaperResult(
            arxiv_id="2", title="New Paper", authors=[], abstract="",
            published=datetime.now(),
        ),
    ]
    known = {"known paper"}
    result = deduplicate(papers, known)
    assert len(result) == 1
    assert result[0].title == "New Paper"
