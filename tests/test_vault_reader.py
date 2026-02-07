from __future__ import annotations

from ai_secretary.vault.reader import (
    VaultReader,
    extract_keywords_from_text,
    extract_todos,
    extract_wikilinks,
    parse_frontmatter,
)


def test_parse_frontmatter():
    text = "---\ntitle: Test\nyear: 2024\n---\n\nBody content here."
    meta, body = parse_frontmatter(text)
    assert meta["title"] == "Test"
    assert meta["year"] == 2024
    assert "Body content" in body


def test_parse_frontmatter_no_frontmatter():
    text = "Just some text without frontmatter."
    meta, body = parse_frontmatter(text)
    assert meta == {}
    assert body == text


def test_extract_wikilinks():
    text = "See [[Paper A]] and [[Paper B|alias]] for details. Also [[Note C]]."
    links = extract_wikilinks(text)
    assert links == ["Paper A", "Paper B", "Note C"]


def test_extract_keywords():
    text = "# Title\nSome text with **diffusion models** and #machine-learning tag."
    keywords = extract_keywords_from_text(text)
    assert "diffusion models" in keywords
    assert "machine learning" in keywords


def test_extract_todos():
    text = "- [ ] Read paper\n- [x] Done task\n- [ ] Write code\nNormal line"
    todos = extract_todos(text)
    assert todos == ["Read paper", "Write code"]


def test_discover_projects(test_vault):
    reader = VaultReader(test_vault)
    projects = reader.discover_projects()
    assert "TestProject" in projects


def test_read_project(test_vault):
    reader = VaultReader(test_vault)
    project = reader.read_project("TestProject")
    assert project.name == "TestProject"
    assert len(project.referenced_papers) > 0
    assert "Referenced Paper" in project.referenced_papers
    assert len(project.todos) == 2
    assert any("diffusion" in k for k in project.keywords)


def test_read_annotations(test_vault):
    reader = VaultReader(test_vault)
    annotations = reader.read_annotations()
    assert "TestTopic" in annotations
    ann = annotations["TestTopic"][0]
    assert ann.title == "A Sample Paper on Diffusion"
    assert ann.year == 2024
    assert "diffusion" in ann.tags


def test_get_all_known_paper_titles(test_vault):
    reader = VaultReader(test_vault)
    titles = reader.get_all_known_paper_titles()
    assert "a sample paper on diffusion" in titles
