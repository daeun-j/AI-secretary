from __future__ import annotations

import json
import logging
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

import yaml

from ai_secretary.vault.reader import extract_wikilinks

logger = logging.getLogger(__name__)


@dataclass
class ObsidianCLI:
    """Python wrapper around obsidian-cli Go binary for vault operations."""

    vault_path: Path
    vault_name: str | None = None
    _cli_available: bool | None = None
    _qmd_available: bool | None = None

    def __init__(self, vault_path: str | Path, vault_name: str | None = None):
        self.vault_path = Path(vault_path)
        self.vault_name = vault_name
        self._cli_available = None
        self._qmd_available = None

    @property
    def cli_available(self) -> bool:
        """Check if obsidian-cli is installed (cached)."""
        if self._cli_available is None:
            self._cli_available = shutil.which("obsidian-cli") is not None
        return self._cli_available

    @property
    def qmd_available(self) -> bool:
        """Check if qmd is installed (cached)."""
        if self._qmd_available is None:
            self._qmd_available = shutil.which("qmd") is not None
        return self._qmd_available

    def _run(self, args: list[str]) -> subprocess.CompletedProcess:
        """Core subprocess executor for obsidian-cli commands."""
        cmd = ["obsidian-cli"] + args
        if self.vault_name:
            cmd.extend(["--vault", self.vault_name])
        return subprocess.run(cmd, capture_output=True, text=True, check=True)

    def _run_qmd(self, args: list[str]) -> subprocess.CompletedProcess:
        """Core subprocess executor for qmd commands."""
        cmd = ["qmd"] + args
        return subprocess.run(cmd, capture_output=True, text=True, check=True)

    def qmd_index(self, force: bool = False) -> bool:
        """Index vault with qmd for semantic search."""
        if not self.qmd_available:
            return False

        collection_name = self.vault_name or self.vault_path.name
        try:
            self._run_qmd([
                "collection", "add", str(self.vault_path),
                "--name", collection_name,
                "--mask", "**/*.md",
            ])
            self._run_qmd(["embed"] + (["-f"] if force else []))
            return True
        except (subprocess.CalledProcessError, OSError) as e:
            logger.error(f"qmd index failed: {e}")
            return False

    def qmd_status(self) -> str | None:
        """Get qmd collection status."""
        try:
            result = self._run_qmd(["status"])
            return result.stdout
        except (subprocess.CalledProcessError, OSError):
            return None

    def semantic_search(
        self, query: str, mode: str = "hybrid", n: int = 10, collection: str | None = None,
    ) -> list[dict]:
        """Search vault using qmd semantic search.

        Args:
            query: Search query string.
            mode: Search mode - "keyword", "semantic", or "hybrid".
            n: Maximum number of results.
            collection: Collection name override.
        """
        if not self.qmd_available:
            return []

        # qmd fails on very long queries; truncate to ~150 chars
        if len(query) > 150:
            query = query[:150].rsplit(" ", 1)[0]

        cmd_map = {"keyword": "search", "semantic": "vsearch", "hybrid": "query"}
        qmd_cmd = cmd_map.get(mode, "query")

        args = [qmd_cmd, query, "--json", "-n", str(n)]
        coll = collection or self.vault_name or self.vault_path.name
        args += ["-c", coll]

        try:
            result = self._run_qmd(args)
            return json.loads(result.stdout)
        except subprocess.CalledProcessError as e:
            stderr = (e.stderr or "").strip()
            logger.warning(f"qmd search failed: {stderr or e}")
            return []
        except (OSError, json.JSONDecodeError) as e:
            logger.warning(f"qmd search failed: {e}")
            return []

    def _to_vault_relative(self, path: str | Path) -> str:
        """Convert absolute path to vault-relative path."""
        p = Path(path)
        if p.is_absolute():
            return str(p.relative_to(self.vault_path))
        return str(p)

    def safe_move(self, src: str | Path, dest: str | Path) -> Path:
        """Move file and update wikilinks if obsidian-cli available."""
        rel_src = self._to_vault_relative(src)
        rel_dest = self._to_vault_relative(dest)

        if self.cli_available:
            self._run(["move", rel_src, rel_dest])
        else:
            # Fallback to shutil
            abs_src = self.vault_path / rel_src
            abs_dest = self.vault_path / rel_dest
            abs_dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(abs_src), str(abs_dest))
            logger.warning("obsidian-cli not found; moved without updating wikilinks")

        return self.vault_path / rel_dest

    def batch_move(
        self, pattern: str, dest_folder: str | Path, dry_run: bool = False
    ) -> list[tuple[Path, Path]]:
        """Move multiple files matching pattern to destination folder."""
        dest_path = Path(dest_folder)
        moves = []

        for match in self.vault_path.glob(pattern):
            if not match.is_file():
                continue
            dest = dest_path / match.name
            moves.append((match, dest))

            if not dry_run:
                self.safe_move(match, dest)

        return moves

    def find_backlinks(self, note_name: str) -> list[str]:
        """Find all notes that link to the given note."""
        pattern = f"[[{note_name}"
        backlinks = []

        for md_file in self.vault_path.rglob("*.md"):
            # Skip hidden files/dirs
            if any(part.startswith(".") for part in md_file.parts):
                continue

            # Skip the note itself
            if md_file.stem == note_name:
                continue

            try:
                content = md_file.read_text(encoding="utf-8")
                if pattern in content:
                    rel_path = str(md_file.relative_to(self.vault_path))
                    backlinks.append(rel_path)
            except Exception as e:
                logger.warning(f"Failed to read {md_file}: {e}")

        return sorted(backlinks)

    def find_orphans(self, scope: str | Path | None = None) -> list[str]:
        """Find notes that are not linked by any other note."""
        # Step 1: Build set of all wikilink targets across vault
        all_targets = set()
        for md_file in self.vault_path.rglob("*.md"):
            if any(part.startswith(".") for part in md_file.parts):
                continue
            try:
                content = md_file.read_text(encoding="utf-8")
                links = extract_wikilinks(content)
                all_targets.update(links)
            except Exception as e:
                logger.warning(f"Failed to read {md_file}: {e}")

        # Step 2: Check files in scope
        if scope is None:
            search_path = self.vault_path
        else:
            search_path = self.vault_path / scope

        orphans = []
        for md_file in search_path.rglob("*.md"):
            if any(part.startswith(".") for part in md_file.parts):
                continue

            # Check if note stem appears in wikilink targets
            if md_file.stem not in all_targets:
                rel_path = str(md_file.relative_to(self.vault_path))
                orphans.append(rel_path)

        return sorted(orphans)

    def vault_stats(self) -> dict[str, int]:
        """Count markdown files per top-level directory."""
        stats = {}
        total = 0

        for top_dir in self.vault_path.iterdir():
            if not top_dir.is_dir() or top_dir.name.startswith("."):
                continue

            count = sum(1 for _ in top_dir.rglob("*.md") if not any(
                part.startswith(".") for part in _.parts
            ))
            stats[top_dir.name] = count
            total += count

        stats["_total"] = total
        return stats

    def open_note(self, note_path: str | Path, section: str | None = None) -> bool:
        """Open note in Obsidian."""
        rel_path = self._to_vault_relative(note_path)

        try:
            if self.cli_available:
                self._run(["open", rel_path])
                return True
            else:
                # Fallback to obsidian:// URI
                if self.vault_name:
                    vault_param = quote(self.vault_name)
                else:
                    vault_param = quote(self.vault_path.name)

                file_param = quote(rel_path)
                uri = f"obsidian://open?vault={vault_param}&file={file_param}"

                if section:
                    uri += f"#{quote(section)}"

                subprocess.run(["open", uri], check=True)
                return True
        except Exception as e:
            logger.error(f"Failed to open note: {e}")
            return False

    def open_daily(self) -> bool:
        """Open daily note in Obsidian."""
        try:
            if self.cli_available:
                self._run(["daily"])
                return True
            else:
                logger.warning("obsidian-cli not found; cannot open daily note")
                return False
        except Exception as e:
            logger.error(f"Failed to open daily note: {e}")
            return False

    def update_frontmatter(self, note_path: str | Path, key: str, value: str) -> bool:
        """Update frontmatter key in note."""
        rel_path = self._to_vault_relative(note_path)
        abs_path = self.vault_path / rel_path

        try:
            if self.cli_available:
                self._run(["fm", "--edit", rel_path, key, value])
                return True
            else:
                # Fallback: manual YAML parsing
                content = abs_path.read_text(encoding="utf-8")
                lines = content.split("\n")

                if lines and lines[0].strip() == "---":
                    # Find end of frontmatter
                    end_idx = -1
                    for i in range(1, len(lines)):
                        if lines[i].strip() == "---":
                            end_idx = i
                            break

                    if end_idx > 0:
                        # Parse existing frontmatter
                        fm_text = "\n".join(lines[1:end_idx])
                        fm_data = yaml.safe_load(fm_text) or {}
                        fm_data[key] = value

                        # Reconstruct
                        new_fm = yaml.dump(fm_data, default_flow_style=False, allow_unicode=True)
                        new_content = f"---\n{new_fm}---\n" + "\n".join(lines[end_idx + 1:])
                        abs_path.write_text(new_content, encoding="utf-8")
                        return True

                # No frontmatter - prepend
                new_content = f"---\n{key}: {value}\n---\n{content}"
                abs_path.write_text(new_content, encoding="utf-8")
                return True
        except Exception as e:
            logger.error(f"Failed to update frontmatter: {e}")
            return False

    def create_note(self, path: str | Path, content: str) -> Path:
        """Create note with content."""
        full_path = self.vault_path / path
        full_path.parent.mkdir(parents=True, exist_ok=True)
        full_path.write_text(content, encoding="utf-8")
        return full_path

    def search_notes(
        self, query: str, scope: str | Path | None = None
    ) -> list[tuple[str, str]]:
        """Search notes for query string.

        Uses qmd semantic search when available, falls back to grep.
        """
        # Use qmd when available and no scope restriction
        if self.qmd_available and scope is None:
            raw = self.semantic_search(query, mode="hybrid", n=50)
            results = []
            for item in raw:
                path = item.get("path", "")
                snippet = item.get("snippet", item.get("content", ""))
                if isinstance(snippet, str):
                    snippet = snippet[:200].strip()
                else:
                    snippet = ""
                # Make path relative to vault
                try:
                    rel = str(Path(path).relative_to(self.vault_path))
                except ValueError:
                    rel = path
                results.append((rel, snippet))
            return results

        # Fallback: case-insensitive grep
        if scope is None:
            search_path = self.vault_path
        else:
            search_path = self.vault_path / scope

        query_lower = query.lower()
        results = []

        for md_file in search_path.rglob("*.md"):
            if any(part.startswith(".") for part in md_file.parts):
                continue

            try:
                content = md_file.read_text(encoding="utf-8")
                for line in content.split("\n"):
                    if query_lower in line.lower():
                        rel_path = str(md_file.relative_to(self.vault_path))
                        results.append((rel_path, line.strip()))

                        if len(results) >= 50:
                            return results
            except Exception as e:
                logger.warning(f"Failed to read {md_file}: {e}")

        return results
