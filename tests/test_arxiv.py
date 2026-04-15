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


def test_search_arxiv_chat_empty_query():
    from ai_secretary.arxiv.search import search_arxiv_chat

    # Empty / too-short queries should return empty immediately
    assert search_arxiv_chat("") == []
    assert search_arxiv_chat("ab") == []
    assert search_arxiv_chat("  ") == []


def test_search_arxiv_chat_sanitizes_latex():
    from ai_secretary.arxiv.search import search_arxiv_chat

    # A query that is entirely LaTeX should sanitize to empty and return []
    assert search_arxiv_chat("$x$") == []


def test_arxiv_tag_regex():
    import re

    text = (
        "Let me look that up.\n"
        "<<ARXIV: diffusion models for motion generation>>\n"
        "<<ARXIV: active inference robotics>>\n"
        "Some other text <<LOOKUP: SomeOtherPaper>>"
    )
    arxiv_queries = re.findall(r'<<ARXIV:\s*(.+?)>>', text)
    assert len(arxiv_queries) == 2
    assert arxiv_queries[0] == "diffusion models for motion generation"
    assert arxiv_queries[1] == "active inference robotics"

    # Ensure LOOKUP is not caught by ARXIV regex
    assert "SomeOtherPaper" not in arxiv_queries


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
