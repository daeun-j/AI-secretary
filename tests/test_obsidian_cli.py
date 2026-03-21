from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from ai_secretary.vault.obsidian_cli import ObsidianCLI


@pytest.fixture
def mock_vault(tmp_path):
    """Create a temporary vault with linked notes."""
    # Create folder structure
    (tmp_path / "Project" / "TestProject" / "Reference").mkdir(parents=True)
    (tmp_path / "Annotations" / "Motion").mkdir(parents=True)

    # Note A references B and C
    (tmp_path / "Project" / "TestProject" / "Idea.md").write_text(
        "---\ntags: [test]\n---\n# Ideas\n- Use [[Paper B]] approach\n- See [[Paper C|some alias]]\n",
        encoding="utf-8",
    )

    # Reference page
    (tmp_path / "Project" / "TestProject" / "Reference.md").write_text(
        "# References\n- [[Paper B]]\n- [[Paper C]]\n- [[Orphan Paper]]\n",
        encoding="utf-8",
    )

    # Paper B (annotation)
    (tmp_path / "Annotations" / "Motion" / "Paper B.md").write_text(
        "---\ntitle: Paper B\nyear: 2024\ntags: [motion]\n---\nPaper B content about motion.\n",
        encoding="utf-8",
    )

    # Paper C (in Reference folder)
    (tmp_path / "Project" / "TestProject" / "Reference" / "Paper C.md").write_text(
        "---\ntitle: Paper C\nyear: 2023\n---\nPaper C about diffusion.\n",
        encoding="utf-8",
    )

    # Orphan note (not linked from anywhere)
    (tmp_path / "Project" / "TestProject" / "Reference" / "Orphan Note.md").write_text(
        "---\ntitle: Orphan Note\n---\nThis note is not linked.\n",
        encoding="utf-8",
    )

    # A note with frontmatter to test update_frontmatter
    (tmp_path / "test_note.md").write_text(
        "---\ntitle: Test\ntags: [a, b]\n---\n# Test Note\nContent here.\n",
        encoding="utf-8",
    )

    return tmp_path


class TestCLIAvailable:
    def test_cli_found(self, mock_vault):
        with patch("shutil.which", return_value="/usr/local/bin/obsidian-cli"):
            ocli = ObsidianCLI(mock_vault)
            assert ocli.cli_available is True

    def test_cli_not_found(self, mock_vault):
        with patch("shutil.which", return_value=None):
            ocli = ObsidianCLI(mock_vault)
            assert ocli.cli_available is False

    def test_cli_available_cached(self, mock_vault):
        with patch("shutil.which", return_value="/usr/local/bin/obsidian-cli") as mock_which:
            ocli = ObsidianCLI(mock_vault)
            _ = ocli.cli_available
            _ = ocli.cli_available
            mock_which.assert_called_once()


class TestVaultRelative:
    def test_absolute_path(self, mock_vault):
        ocli = ObsidianCLI(mock_vault)
        abs_path = mock_vault / "Project" / "TestProject" / "Idea.md"
        assert ocli._to_vault_relative(abs_path) == "Project/TestProject/Idea.md"

    def test_relative_path(self, mock_vault):
        ocli = ObsidianCLI(mock_vault)
        assert ocli._to_vault_relative("Project/TestProject/Idea.md") == "Project/TestProject/Idea.md"


class TestSafeMove:
    def test_move_with_cli(self, mock_vault):
        with patch("shutil.which", return_value="/usr/local/bin/obsidian-cli"):
            ocli = ObsidianCLI(mock_vault, vault_name="TestVault")
            with patch.object(ocli, "_run") as mock_run:
                result = ocli.safe_move(
                    "Annotations/Motion/Paper B.md",
                    "Annotations/Diffusion/Paper B.md",
                )
                mock_run.assert_called_once_with([
                    "move",
                    "Annotations/Motion/Paper B.md",
                    "Annotations/Diffusion/Paper B.md",
                ])
                assert result == mock_vault / "Annotations/Diffusion/Paper B.md"

    def test_move_fallback_without_cli(self, mock_vault):
        with patch("shutil.which", return_value=None):
            ocli = ObsidianCLI(mock_vault)
            dest_dir = mock_vault / "Annotations" / "Moved"
            dest_dir.mkdir(parents=True)

            src = "Annotations/Motion/Paper B.md"
            dest = "Annotations/Moved/Paper B.md"
            result = ocli.safe_move(src, dest)

            assert result == mock_vault / dest
            assert result.exists()
            assert not (mock_vault / src).exists()


class TestFindBacklinks:
    def test_find_backlinks(self, mock_vault):
        ocli = ObsidianCLI(mock_vault)
        backlinks = ocli.find_backlinks("Paper B")

        # Idea.md and Reference.md both link to Paper B
        assert len(backlinks) == 2
        assert any("Idea.md" in bl for bl in backlinks)
        assert any("Reference.md" in bl for bl in backlinks)

    def test_find_backlinks_with_alias(self, mock_vault):
        ocli = ObsidianCLI(mock_vault)
        backlinks = ocli.find_backlinks("Paper C")

        # Idea.md has [[Paper C|some alias]] and Reference.md has [[Paper C]]
        assert len(backlinks) == 2

    def test_no_backlinks(self, mock_vault):
        ocli = ObsidianCLI(mock_vault)
        backlinks = ocli.find_backlinks("Nonexistent Paper")
        assert backlinks == []


class TestFindOrphans:
    def test_find_orphans_in_scope(self, mock_vault):
        ocli = ObsidianCLI(mock_vault)
        orphans = ocli.find_orphans("Project/TestProject/Reference")

        # "Orphan Note.md" is not linked, but "Paper C.md" is linked
        assert len(orphans) == 1
        assert any("Orphan Note" in o for o in orphans)

    def test_find_orphans_no_scope(self, mock_vault):
        ocli = ObsidianCLI(mock_vault)
        orphans = ocli.find_orphans()
        # Should find orphan notes across the entire vault
        assert isinstance(orphans, list)


class TestVaultStats:
    def test_stats(self, mock_vault):
        ocli = ObsidianCLI(mock_vault)
        stats = ocli.vault_stats()

        assert "Project" in stats
        assert "Annotations" in stats
        assert "_total" in stats
        assert stats["_total"] > 0
        # We created: Idea.md, Reference.md, Paper C.md, Orphan Note.md under Project
        # Paper B.md under Annotations
        # test_note.md at root (no top-level folder)
        assert stats["Annotations"] == 1
        assert stats["Project"] >= 3


class TestUpdateFrontmatter:
    def test_update_frontmatter_fallback(self, mock_vault):
        with patch("shutil.which", return_value=None):
            ocli = ObsidianCLI(mock_vault)
            result = ocli.update_frontmatter("test_note.md", "status", "reviewed")
            assert result is True

            content = (mock_vault / "test_note.md").read_text(encoding="utf-8")
            assert "status: reviewed" in content
            # Original content preserved
            assert "title: Test" in content
            assert "# Test Note" in content

    def test_update_frontmatter_no_existing(self, mock_vault):
        with patch("shutil.which", return_value=None):
            # Create a note without frontmatter
            (mock_vault / "no_fm.md").write_text("# Just a heading\nSome content.\n")
            ocli = ObsidianCLI(mock_vault)
            result = ocli.update_frontmatter("no_fm.md", "tags", "new")
            assert result is True

            content = (mock_vault / "no_fm.md").read_text(encoding="utf-8")
            assert content.startswith("---\n")
            assert "tags: new" in content


class TestCreateNote:
    def test_create_note(self, mock_vault):
        ocli = ObsidianCLI(mock_vault)
        content = "---\ntitle: New Note\n---\n# New Note\nHello world.\n"
        result = ocli.create_note("Project/NewProject/note.md", content)

        assert result.exists()
        assert result.read_text(encoding="utf-8") == content


class TestSearchNotes:
    def test_search_notes(self, mock_vault):
        ocli = ObsidianCLI(mock_vault)
        # Force grep fallback — qmd won't have a collection for temp dirs
        ocli._qmd_available = False
        results = ocli.search_notes("diffusion")

        assert len(results) >= 1
        # Paper C mentions diffusion
        assert any("Paper C" in r[0] for r in results)

    def test_search_notes_scoped(self, mock_vault):
        ocli = ObsidianCLI(mock_vault)
        results = ocli.search_notes("motion", scope="Annotations")

        assert len(results) >= 1
        assert all(r[0].startswith("Annotations") for r in results)

    def test_search_no_results(self, mock_vault):
        ocli = ObsidianCLI(mock_vault)
        results = ocli.search_notes("xyznonexistent123")
        assert results == []


class TestQmdAvailable:
    def test_qmd_found(self, mock_vault):
        with patch("shutil.which") as mock_which:
            mock_which.return_value = "/usr/local/bin/qmd"
            ocli = ObsidianCLI(mock_vault)
            assert ocli.qmd_available is True
            mock_which.assert_called_with("qmd")

    def test_qmd_not_found(self, mock_vault):
        with patch("shutil.which", return_value=None):
            ocli = ObsidianCLI(mock_vault)
            assert ocli.qmd_available is False

    def test_qmd_available_cached(self, mock_vault):
        with patch("shutil.which") as mock_which:
            mock_which.return_value = "/usr/local/bin/qmd"
            ocli = ObsidianCLI(mock_vault)
            _ = ocli.qmd_available
            _ = ocli.qmd_available
            # which is called for both cli and qmd, but qmd should only be called once
            qmd_calls = [c for c in mock_which.call_args_list if c == (("qmd",),)]
            assert len(qmd_calls) == 1


class TestQmdIndex:
    def test_index_success(self, mock_vault):
        ocli = ObsidianCLI(mock_vault, vault_name="TestVault")
        ocli._qmd_available = True
        with patch.object(ocli, "_run_qmd") as mock_run:
            result = ocli.qmd_index()
            assert result is True
            assert mock_run.call_count == 2
            # First call: collection add
            mock_run.assert_any_call([
                "collection", "add", str(mock_vault),
                "--name", "TestVault",
                "--mask", "**/*.md",
            ])
            # Second call: embed (no -f)
            mock_run.assert_any_call(["embed"])

    def test_index_force(self, mock_vault):
        ocli = ObsidianCLI(mock_vault, vault_name="TestVault")
        ocli._qmd_available = True
        with patch.object(ocli, "_run_qmd") as mock_run:
            result = ocli.qmd_index(force=True)
            assert result is True
            # Second call: embed with -f
            mock_run.assert_any_call(["embed", "-f"])

    def test_index_not_available(self, mock_vault):
        ocli = ObsidianCLI(mock_vault)
        ocli._qmd_available = False
        result = ocli.qmd_index()
        assert result is False


class TestSemanticSearch:
    def test_hybrid_search(self, mock_vault):
        ocli = ObsidianCLI(mock_vault, vault_name="TestVault")
        ocli._qmd_available = True
        mock_results = [
            {"path": str(mock_vault / "note1.md"), "score": 0.95, "snippet": "relevant text"},
            {"path": str(mock_vault / "note2.md"), "score": 0.80, "snippet": "other text"},
        ]
        with patch.object(ocli, "_run_qmd") as mock_run:
            mock_run.return_value = MagicMock(stdout='[{"path": "note1.md", "score": 0.95, "snippet": "relevant text"}]')
            results = ocli.semantic_search("test query")
            assert len(results) == 1
            assert results[0]["score"] == 0.95
            # Verify hybrid mode uses "query" command
            args = mock_run.call_args[0][0]
            assert args[0] == "query"

    def test_keyword_mode(self, mock_vault):
        ocli = ObsidianCLI(mock_vault, vault_name="TestVault")
        ocli._qmd_available = True
        with patch.object(ocli, "_run_qmd") as mock_run:
            mock_run.return_value = MagicMock(stdout="[]")
            ocli.semantic_search("test", mode="keyword")
            args = mock_run.call_args[0][0]
            assert args[0] == "search"

    def test_semantic_mode(self, mock_vault):
        ocli = ObsidianCLI(mock_vault, vault_name="TestVault")
        ocli._qmd_available = True
        with patch.object(ocli, "_run_qmd") as mock_run:
            mock_run.return_value = MagicMock(stdout="[]")
            ocli.semantic_search("test", mode="semantic")
            args = mock_run.call_args[0][0]
            assert args[0] == "vsearch"

    def test_fallback_when_unavailable(self, mock_vault):
        ocli = ObsidianCLI(mock_vault)
        ocli._qmd_available = False
        results = ocli.semantic_search("test query")
        assert results == []


class TestSearchNotesUpgrade:
    def test_uses_qmd_when_available(self, mock_vault):
        ocli = ObsidianCLI(mock_vault, vault_name="TestVault")
        ocli._qmd_available = True
        mock_results = [
            {"path": str(mock_vault / "note.md"), "score": 0.9, "snippet": "found it"},
        ]
        with patch.object(ocli, "semantic_search", return_value=mock_results) as mock_sem:
            results = ocli.search_notes("test query")
            mock_sem.assert_called_once_with("test query", mode="hybrid", n=50)
            assert len(results) == 1
            assert results[0][1] == "found it"

    def test_falls_back_to_grep(self, mock_vault):
        ocli = ObsidianCLI(mock_vault)
        ocli._qmd_available = False
        # Should use the grep-based fallback
        results = ocli.search_notes("diffusion")
        assert len(results) >= 1
        assert any("Paper C" in r[0] for r in results)
