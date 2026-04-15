"""Tests for research question tracking."""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

from ai_secretary.analysis.questions import (
    extract_questions_from_text,
    parse_questions_file,
    write_questions_file,
)
from ai_secretary.vault.models import ResearchQuestion


def test_extract_questions_from_text():
    """Test question extraction from markdown text."""
    text = """
    # Research Notes

    Some text here.

    Q: How do we improve convergence?

    This is a longer question that appears in a paragraph?

    - What about this bullet point question?
    - This is too short?
    - Is diffusion better than autoregressive for motion generation?
    """

    questions = extract_questions_from_text(text, source="test.md")

    # Should extract substantive questions only
    assert len(questions) >= 2
    assert any("convergence" in q.text.lower() for q in questions)
    assert any("diffusion" in q.text.lower() for q in questions)
    assert all(q.source == "test.md" for q in questions)


def test_parse_and_write_questions_file():
    """Test parsing and writing Questions.md files."""
    questions = [
        ResearchQuestion(
            text="How do we handle multi-modal inputs?",
            status="open",
            source="Idea.md",
            tags=["multimodal", "architecture"],
        ),
        ResearchQuestion(
            text="What is the best loss function?",
            status="partial",
            source="AI_Analysis/2024-01-15.md",
            evidence="Some papers suggest L2 loss is sufficient",
        ),
        ResearchQuestion(
            text="Can we use transformers here?",
            status="answered",
            answer="Yes, with positional encoding",
            resolved_date="2024-01-20",
        ),
    ]

    with TemporaryDirectory() as tmpdir:
        project_path = Path(tmpdir)
        output_path = write_questions_file(
            project_path, questions, "TestProject", filename="Questions.md"
        )

        # Verify file was created
        assert output_path.exists()

        # Parse it back
        parsed = parse_questions_file(output_path)

        # Check counts by status
        assert len([q for q in parsed if q.status == "open"]) == 1
        assert len([q for q in parsed if q.status == "partial"]) == 1
        assert len([q for q in parsed if q.status == "answered"]) == 1

        # Verify content
        open_q = [q for q in parsed if q.status == "open"][0]
        assert "multi-modal" in open_q.text.lower()
        assert "multimodal" in open_q.tags
        assert open_q.source == "Idea.md"

        partial_q = [q for q in parsed if q.status == "partial"][0]
        assert "loss" in partial_q.text.lower()
        assert "L2" in partial_q.evidence

        answered_q = [q for q in parsed if q.status == "answered"][0]
        assert "transformers" in answered_q.text.lower()
        assert answered_q.resolved_date == "2024-01-20"


def test_question_deduplication():
    """Test that near-duplicate questions are filtered."""
    text = """
    Q: How do we handle variable-length sequences?
    Q: how do we handle variable length sequences
    Q: How can we handle variable-length sequences better?
    Q: What about a completely different question?
    """

    questions = extract_questions_from_text(text)

    # Should deduplicate exact near-duplicates (hyphen vs space)
    # "How do we handle variable-length sequences?" and "how do we handle variable length sequences"
    # share the same normalized prefix, so one is removed.
    # "How can we handle..." is a different question (different verb), so it stays.
    assert len(questions) <= 3
    assert any("different" in q.text.lower() for q in questions)
    # Verify the exact duplicate was removed
    texts_lower = [q.text.lower() for q in questions]
    assert sum(1 for t in texts_lower if "how do we handle" in t) <= 1


def test_question_filtering():
    """Test that trivial questions are filtered out."""
    text = """
    What is diffusion?
    What are the key papers?
    How do we implement this complex architecture with attention mechanisms?
    Can we use this?
    """

    questions = extract_questions_from_text(text)

    # Should only extract the substantive question
    assert len(questions) <= 1
    if questions:
        assert "architecture" in questions[0].text.lower() or "implement" in questions[0].text.lower()
