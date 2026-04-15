"""Tests for the Wiki layer (vault/wiki.py)."""
from __future__ import annotations

import pytest
from pathlib import Path

from ai_secretary.vault.wiki import (
    _slugify,
    ensure_wiki_structure,
    write_wiki_page,
    read_wiki_page,
    delete_wiki_page,
    list_wiki_pages,
    search_wiki_index,
    rebuild_index,
    persist_connections,
    read_connections,
    lint_wiki,
    run_full_lint,
    get_wiki_context,
    CATEGORIES,
)
from ai_secretary.vault.models import ConnectionResult


@pytest.fixture
def vault(tmp_path):
    """Create a minimal vault directory for testing."""
    return tmp_path


class TestSlugify:
    def test_basic(self):
        assert _slugify("Diffusion Guidance") == "diffusion_guidance"

    def test_special_chars(self):
        assert _slugify("Score-Based Generative Models") == "score-based_generative_models"

    def test_truncation(self):
        long = "a" * 100
        assert len(_slugify(long)) <= 80

    def test_empty(self):
        assert _slugify("") == ""


class TestWikiStructure:
    def test_ensure_creates_dirs(self, vault):
        root = ensure_wiki_structure(vault)
        assert root.exists()
        for cat in CATEGORIES:
            assert (root / cat).exists()

    def test_idempotent(self, vault):
        ensure_wiki_structure(vault)
        ensure_wiki_structure(vault)  # should not raise


class TestWikiPageIO:
    def test_write_and_read(self, vault):
        path = write_wiki_page(
            vault, "concepts", "test_concept", "Test Concept",
            content="# Test\n\nSome content here.",
            tags=["diffusion", "guidance"],
            linked_papers=["Paper A", "Paper B"],
            projects=["MotionGen"],
            summary="A test concept page",
        )
        assert path.exists()
        result = read_wiki_page(vault, "concepts", "test_concept")
        assert result is not None
        meta, body = result
        assert meta["title"] == "Test Concept"
        assert meta["category"] == "concepts"
        assert "diffusion" in meta["tags"]
        assert "Paper A" in meta["linked_papers"]
        assert "MotionGen" in meta["projects"]
        assert "Some content here." in body

    def test_read_nonexistent(self, vault):
        ensure_wiki_structure(vault)
        assert read_wiki_page(vault, "concepts", "nope") is None

    def test_update_preserves_created(self, vault):
        write_wiki_page(vault, "concepts", "test", "Test", content="v1")
        result1 = read_wiki_page(vault, "concepts", "test")
        created1 = result1[0]["created"]

        write_wiki_page(vault, "concepts", "test", "Test Updated", content="v2")
        result2 = read_wiki_page(vault, "concepts", "test")
        assert result2[0]["created"] == created1
        assert result2[0]["title"] == "Test Updated"
        assert "v2" in result2[1]

    def test_delete(self, vault):
        write_wiki_page(vault, "methods", "foo", "Foo", content="bar")
        assert delete_wiki_page(vault, "methods", "foo") is True
        assert delete_wiki_page(vault, "methods", "foo") is False

    def test_list_pages(self, vault):
        write_wiki_page(vault, "concepts", "a", "Alpha", content="x", summary="first")
        write_wiki_page(vault, "methods", "b", "Beta", content="y", summary="second")
        write_wiki_page(vault, "concepts", "c", "Gamma", content="z")

        all_pages = list_wiki_pages(vault)
        assert len(all_pages) == 3

        concept_pages = list_wiki_pages(vault, category="concepts")
        assert len(concept_pages) == 2

        method_pages = list_wiki_pages(vault, category="methods")
        assert len(method_pages) == 1

    def test_list_empty_vault(self, vault):
        assert list_wiki_pages(vault) == []


class TestSearch:
    def test_search_by_title(self, vault):
        write_wiki_page(vault, "concepts", "diffusion", "Diffusion Models",
                        content="x", summary="Generative models using noise")
        write_wiki_page(vault, "methods", "flow", "Flow Matching",
                        content="y", summary="Alternative to diffusion")

        results = search_wiki_index(vault, "diffusion")
        assert len(results) >= 1
        assert results[0]["title"] == "Diffusion Models"

    def test_search_by_tag(self, vault):
        write_wiki_page(vault, "concepts", "smpl", "SMPL Body Model",
                        content="x", tags=["body", "mesh", "parametric"])

        results = search_wiki_index(vault, "parametric")
        assert len(results) == 1
        assert results[0]["title"] == "SMPL Body Model"

    def test_search_no_match(self, vault):
        write_wiki_page(vault, "concepts", "a", "Alpha", content="x")
        assert search_wiki_index(vault, "zzzznothing") == []


class TestIndex:
    def test_rebuild_index(self, vault):
        write_wiki_page(vault, "concepts", "a", "Alpha", content="x", summary="first")
        write_wiki_page(vault, "methods", "b", "Beta", content="y", summary="second")

        index_path = rebuild_index(vault)
        assert index_path.exists()
        text = index_path.read_text()
        assert "Alpha" in text
        assert "Beta" in text
        assert "2 pages total" in text


class TestConnections:
    def test_persist_and_read(self, vault):
        conns = [
            ConnectionResult("Paper A", "Paper B", "Shared method", 0.9, "method"),
            ConnectionResult("Paper C", "Paper A", "Extends work", 0.7, "extension"),
        ]
        persist_connections(vault, conns, "MotionGen")

        result = read_connections(vault)
        assert len(result) >= 2

    def test_no_duplicates(self, vault):
        conn = [ConnectionResult("X", "Y", "Same thing", 0.8, "method")]
        persist_connections(vault, conn, "Proj1")
        persist_connections(vault, conn, "Proj1")  # same connection again

        text = (vault / "Wiki" / "connections.md").read_text()
        # Should appear only once
        assert text.count("**X** → **Y**") == 1

    def test_append_new(self, vault):
        c1 = [ConnectionResult("A", "B", "First", 0.8, "method")]
        c2 = [ConnectionResult("C", "D", "Second", 0.7, "dataset")]
        persist_connections(vault, c1, "P1")
        persist_connections(vault, c2, "P2")

        text = (vault / "Wiki" / "connections.md").read_text()
        assert "**A** → **B**" in text
        assert "**C** → **D**" in text


class TestWikiContext:
    def test_context_for_project(self, vault):
        write_wiki_page(vault, "concepts", "diff", "Diffusion",
                        content="x", projects=["MotionGen"],
                        summary="Noise-based generative models",
                        linked_papers=["DDPM", "ScoreNet"])

        ctx = get_wiki_context(vault, "MotionGen")
        assert "Diffusion" in ctx
        assert "MotionGen" not in ctx or "cross-project" in ctx.lower() or "Wiki" in ctx

    def test_no_wiki(self, vault):
        # No Wiki dir at all
        assert get_wiki_context(vault, "SomeProject") == ""

    def test_no_relevant_pages(self, vault):
        write_wiki_page(vault, "concepts", "x", "Unrelated",
                        content="x", projects=["OtherProject"])
        assert get_wiki_context(vault, "MotionGen") == ""


class TestLint:
    def test_lint_empty(self, vault):
        ensure_wiki_structure(vault)
        report = lint_wiki(vault)
        assert report["total_pages"] == 0
        assert not report["issues"]

    def test_lint_finds_orphans(self, vault):
        # Two pages that don't link to each other
        write_wiki_page(vault, "concepts", "a", "Alpha", content="standalone page")
        write_wiki_page(vault, "concepts", "b", "Beta", content="also standalone")

        report = lint_wiki(vault)
        assert len(report["orphan_pages"]) == 2

    def test_lint_stale_not_triggered_on_fresh(self, vault):
        write_wiki_page(vault, "concepts", "a", "Alpha", content="fresh page")
        report = lint_wiki(vault)
        assert len(report["stale_pages"]) == 0

    def test_lint_empty_pages(self, vault):
        write_wiki_page(vault, "concepts", "stub", "Stub", content="tiny")
        report = lint_wiki(vault)
        assert len(report["empty_pages"]) == 1

    def test_full_lint_writes_files(self, vault):
        write_wiki_page(vault, "concepts", "a", "Alpha", content="x" * 200)
        report = run_full_lint(vault)

        assert (vault / "Wiki" / "_health_report.md").exists()
        assert (vault / "Wiki" / "_lint_log.md").exists()
        assert (vault / "Wiki" / "index.md").exists()
        assert "summary" in report

    def test_no_wiki_dir(self, vault):
        report = lint_wiki(vault)
        assert "does not exist" in report["summary"]
