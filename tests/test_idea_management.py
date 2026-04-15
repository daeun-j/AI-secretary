"""Tests for idea management functionality (Phase 2)."""
from __future__ import annotations

from pathlib import Path
from datetime import datetime
import tempfile
import shutil

import pytest

from ai_secretary.vault.writer import (
    IDEA_NOTE_TEMPLATE,
    PROJECT_TEMPLATE,
    write_idea_template,
    write_idea_note,
    write_promoted_project,
)
from ai_secretary.vault.reader import VaultReader, _parse_idea_sections
from ai_secretary.vault.models import IdeaNote


def test_idea_note_template_format():
    """Test that IDEA_NOTE_TEMPLATE has expected structure."""
    assert "date: {date}" in IDEA_NOTE_TEMPLATE
    assert "status: raw" in IDEA_NOTE_TEMPLATE
    assert "## Core Intuition" in IDEA_NOTE_TEMPLATE
    assert "## Problem" in IDEA_NOTE_TEMPLATE
    assert "## Approach Sketch" in IDEA_NOTE_TEMPLATE
    assert "## Open Questions" in IDEA_NOTE_TEMPLATE


def test_project_template_format():
    """Test that PROJECT_TEMPLATE has expected files."""
    assert "0. Idea.md" in PROJECT_TEMPLATE
    assert "3. Reference.md" in PROJECT_TEMPLATE
    assert "5. TODO.md" in PROJECT_TEMPLATE

    # Check that Idea file includes idea_content placeholder
    assert "{idea_content}" in PROJECT_TEMPLATE["0. Idea.md"]


def test_write_idea_template(tmp_path):
    """Test writing the idea template to vault Template folder."""
    vault_path = tmp_path / "vault"
    vault_path.mkdir()

    result = write_idea_template(vault_path, "Template")

    assert result.exists()
    assert result.name == "Idea Note.md"
    assert result.parent.name == "Template"

    content = result.read_text()
    # Should have literal {{placeholders}} for Obsidian Templater
    assert "{{date:YYYY-MM-DD}}" in content
    assert "{{title}}" in content


def test_write_idea_note(tmp_path):
    """Test creating a new idea note from template."""
    vault_path = tmp_path / "vault"
    vault_path.mkdir()

    result = write_idea_note(vault_path, "test_idea", "idea/potential")

    assert result.exists()
    assert result.name == "test_idea.md"
    assert "Project/idea/potential" in str(result)

    content = result.read_text()
    # Should have current date filled in
    today = datetime.now().strftime("%Y-%m-%d")
    assert f"date: {today}" in content
    assert "status: raw" in content
    assert "# Test Idea" in content  # Title formatted


def test_write_idea_note_duplicate(tmp_path):
    """Test that creating duplicate idea note raises error."""
    vault_path = tmp_path / "vault"
    vault_path.mkdir()

    write_idea_note(vault_path, "test_idea", "idea/potential")

    with pytest.raises(FileExistsError):
        write_idea_note(vault_path, "test_idea", "idea/potential")


def test_write_promoted_project(tmp_path):
    """Test promoting an idea to a full project."""
    vault_path = tmp_path / "vault"
    vault_path.mkdir()

    idea_content = "## Core Intuition\nTest intuition\n\n## Problem\nTest problem"
    discussion = "**User**: question\n**Assistant**: answer"

    result = write_promoted_project(
        vault_path,
        "TestProject",
        idea_content=idea_content,
        discussion_content=discussion,
    )

    assert result.exists()
    assert result.name == "TestProject"
    assert (result / "0. Idea.md").exists()
    assert (result / "3. Reference.md").exists()
    assert (result / "5. TODO.md").exists()
    assert (result / "Progression").is_dir()
    assert (result / "Info").is_dir()
    assert (result / "Reference").exists()
    assert (result / "ArXiv_Digest").exists()
    assert (result / "AI_Analysis").exists()

    # Check that idea content was seeded
    idea_md = (result / "0. Idea.md").read_text()
    assert "Test intuition" in idea_md
    assert "**User**: question" in idea_md


def test_write_promoted_project_duplicate(tmp_path):
    """Test that promoting to existing project raises error."""
    vault_path = tmp_path / "vault"
    vault_path.mkdir()

    write_promoted_project(vault_path, "TestProject")

    with pytest.raises(FileExistsError):
        write_promoted_project(vault_path, "TestProject")


def test_parse_idea_sections():
    """Test parsing markdown sections from idea note body."""
    body = """# My Idea

## Core Intuition
This is my intuition.

## Problem
This is the problem.

## Approach Sketch
Here's my approach.

## Notes
Some notes here.
"""

    sections = _parse_idea_sections(body)

    assert "Core Intuition" in sections
    assert sections["Core Intuition"] == "This is my intuition."
    assert sections["Problem"] == "This is the problem."
    assert sections["Approach Sketch"] == "Here's my approach."
    assert sections["Notes"] == "Some notes here."


def test_discover_ideas(tmp_path):
    """Test discovering idea notes in potential folder."""
    vault_path = tmp_path / "vault"
    vault_path.mkdir()

    # Create a few idea notes
    write_idea_note(vault_path, "idea1", "idea/potential")
    write_idea_note(vault_path, "idea2", "idea/potential")
    write_idea_note(vault_path, "idea3", "idea/potential")

    reader = VaultReader(vault_path)
    ideas = reader.discover_ideas("idea/potential")

    assert len(ideas) == 3
    assert "idea1" in ideas
    assert "idea2" in ideas
    assert "idea3" in ideas


def test_discover_ideas_empty(tmp_path):
    """Test discovering ideas when folder doesn't exist."""
    vault_path = tmp_path / "vault"
    vault_path.mkdir()

    reader = VaultReader(vault_path)
    ideas = reader.discover_ideas("idea/potential")

    assert ideas == []


def test_read_idea_note(tmp_path):
    """Test reading a complete idea note."""
    vault_path = tmp_path / "vault"
    vault_path.mkdir()

    # Create idea note with content
    idea_path = write_idea_note(vault_path, "test_idea", "idea/potential")

    # Add some content to the sections
    content = idea_path.read_text()
    content = content.replace("## Core Intuition\n\n", "## Core Intuition\n\nMy core intuition\n\n")
    content = content.replace("## Problem\n\n", "## Problem\n\nThe problem statement\n\n")
    content = content.replace("## Open Questions\n\n", "## Open Questions\n\n- Question 1?\n- Question 2?\n\n")
    idea_path.write_text(content)

    # Read it back
    reader = VaultReader(vault_path)
    note = reader.read_idea_note("test_idea", "idea/potential")

    assert isinstance(note, IdeaNote)
    assert note.name == "test_idea"
    assert note.status == "raw"
    assert note.core_intuition == "My core intuition"
    assert note.problem == "The problem statement"
    assert len(note.open_questions) == 2
    assert "Question 1?" in note.open_questions
    assert "Question 2?" in note.open_questions


def test_read_idea_note_not_found(tmp_path):
    """Test reading non-existent idea note raises error."""
    vault_path = tmp_path / "vault"
    vault_path.mkdir()

    reader = VaultReader(vault_path)

    with pytest.raises(FileNotFoundError):
        reader.read_idea_note("nonexistent", "idea/potential")
