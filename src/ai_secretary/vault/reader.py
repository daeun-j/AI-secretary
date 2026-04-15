from __future__ import annotations

import re
from pathlib import Path

import yaml

from ai_secretary.vault.models import Annotation, Project, ProjectDeadline


def parse_frontmatter(text: str) -> tuple[dict, str]:
    """Extract YAML frontmatter and body from markdown."""
    match = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)", text, re.DOTALL)
    if not match:
        return {}, text
    try:
        meta = yaml.safe_load(match.group(1)) or {}
    except yaml.YAMLError:
        meta = {}
    return meta, match.group(2)


def extract_wikilinks(text: str) -> list[str]:
    """Extract [[wikilink]] references from text."""
    return re.findall(r"\[\[([^\]|]+)(?:\|[^\]]+)?\]\]", text)


def extract_keywords_from_text(text: str) -> list[str]:
    """Extract likely research keywords from markdown text (headings, bold, tags)."""
    keywords = set()
    # Tags like #keyword
    for tag in re.findall(r"#([a-zA-Z][\w-]+)", text):
        keywords.add(tag.lower().replace("-", " "))
    # Bold text as potential keywords
    for bold in re.findall(r"\*\*([^*]+)\*\*", text):
        if len(bold.split()) <= 4:
            keywords.add(bold.lower())
    # Filter out junk: hex codes, LaTeX, single chars, pure numbers, etc.
    cleaned = set()
    for kw in keywords:
        # Skip hex-like strings (e.g., d2b3ffa6)
        if re.fullmatch(r"[0-9a-f]{6,}", kw):
            continue
        # Skip LaTeX fragments
        if "$" in kw or "\\" in kw or "mathcal" in kw:
            continue
        # Skip single characters or too short
        if len(kw) < 3:
            continue
        # Skip lines ending with ':'
        if kw.endswith(":"):
            continue
        # Skip pure numbers
        if re.fullmatch(r"[\d.]+", kw):
            continue
        cleaned.add(kw)
    return list(cleaned)


def extract_todos(text: str) -> list[str]:
    """Extract TODO items from markdown."""
    todos = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("- [ ]"):
            todos.append(stripped[5:].strip())
    return todos


def _parse_idea_sections(body: str) -> dict[str, str]:
    """Parse markdown sections from an idea note body."""
    sections = {}
    current_heading = ""
    current_lines = []
    for line in body.splitlines():
        if line.startswith("## "):
            if current_heading:
                sections[current_heading] = "\n".join(current_lines).strip()
            current_heading = line[3:].strip()
            current_lines = []
        elif line.startswith("# "):
            # Skip the title heading
            continue
        else:
            current_lines.append(line)
    if current_heading:
        sections[current_heading] = "\n".join(current_lines).strip()
    return sections


class VaultReader:
    """Reads and parses an Obsidian vault structure."""

    def __init__(self, vault_path: str | Path):
        self.vault_path = Path(vault_path)
        if not self.vault_path.exists():
            raise FileNotFoundError(f"Vault not found: {self.vault_path}")

    def discover_projects(self) -> list[str]:
        """Find all project folders under Project/."""
        project_root = self.vault_path / "Project"
        if not project_root.exists():
            return []
        return [
            d.name
            for d in sorted(project_root.iterdir())
            if d.is_dir() and not d.name.startswith(".")
        ]

    def discover_archived_projects(self) -> list[str]:
        """Find archived project folders under Project/99. Archive/.

        Walks depth 1 and 2 under the archive root to cover both flat entries
        (e.g. ``Motion Generation``) and grouped entries (e.g. ``0. Done/EEG``).
        Returns bare project names (leaf folder names).
        """
        archive_root = self.vault_path / "Project" / "99. Archive"
        if not archive_root.exists():
            return []
        names: set[str] = set()
        for entry in archive_root.iterdir():
            if not entry.is_dir() or entry.name.startswith("."):
                continue
            has_subprojects = any(
                child.is_dir() and not child.name.startswith(".")
                for child in entry.iterdir()
            ) and not (entry / "_project.yaml").exists()
            if has_subprojects:
                for child in entry.iterdir():
                    if child.is_dir() and not child.name.startswith("."):
                        names.add(child.name)
            else:
                names.add(entry.name)
        return sorted(names)

    def read_project(self, project_name: str) -> Project:
        """Read a full project with all its context."""
        project_path = self.vault_path / "Project" / project_name
        if not project_path.exists():
            raise FileNotFoundError(f"Project not found: {project_path}")

        project = Project(name=project_name, path=project_path)

        # Read all markdown files
        for md_file in sorted(project_path.rglob("*.md")):
            if md_file.name.startswith("."):
                continue
            rel = md_file.relative_to(project_path)
            try:
                text = md_file.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue

            project.raw_content[str(rel)] = text
            meta, body = parse_frontmatter(text)

            # Extract references
            project.referenced_papers.extend(extract_wikilinks(body))

            # Extract keywords from Idea or Reference files (handles numbered prefixes)
            stem_lower = md_file.stem.lower()
            if any(kw in stem_lower for kw in ("idea", "reference")):
                project.keywords.extend(extract_keywords_from_text(body))
                # Capture ideas as paragraphs starting with specific markers
                for line in body.splitlines():
                    line_s = line.strip()
                    if line_s and (
                        line_s.startswith("- ") or line_s.startswith("* ")
                    ):
                        project.ideas.append(line_s.lstrip("-* ").strip())

            project.todos.extend(extract_todos(body))

        # Deduplicate
        project.referenced_papers = list(dict.fromkeys(project.referenced_papers))
        project.keywords = list(dict.fromkeys(project.keywords))

        # Parse tracker frontmatter for phase + deadline
        for name, content in project.raw_content.items():
            if "tracker" in name.lower():
                meta, _ = parse_frontmatter(content)
                project.phase = meta.get("phase", "")
                project.deadline = ProjectDeadline(
                    target_conference=meta.get("target_conference", "") or "",
                    deadline=str(meta.get("deadline", "") or ""),
                    deadline_type=meta.get("deadline_type", "") or "",
                    notification_date=str(meta.get("notification_date", "") or ""),
                )
                break

        return project

    def read_annotations(self) -> dict[str, list[Annotation]]:
        """Read all annotations organized by topic folder."""
        ann_root = self.vault_path / "Annotations"
        if not ann_root.exists():
            return {}

        result: dict[str, list[Annotation]] = {}
        for topic_dir in sorted(ann_root.iterdir()):
            if not topic_dir.is_dir() or topic_dir.name.startswith("."):
                continue
            annotations = []
            for md_file in sorted(topic_dir.glob("*.md")):
                try:
                    text = md_file.read_text(encoding="utf-8")
                except (UnicodeDecodeError, OSError):
                    continue
                meta, body = parse_frontmatter(text)
                ann = Annotation(
                    title=meta.get("title", md_file.stem),
                    path=md_file,
                    year=meta.get("year"),
                    authors=meta.get("authors", []),
                    tags=meta.get("tags", []),
                    fields=meta.get("fields", []),
                    content_summary=body[:500],
                    topic_folder=topic_dir.name,
                )
                annotations.append(ann)
            if annotations:
                result[topic_dir.name] = annotations
        return result

    def read_bibliography(self) -> set[str]:
        """Read Zotero.bib and return set of known paper titles for dedup."""
        bib_path = self.vault_path / "Zotero.bib"
        if not bib_path.exists():
            return set()

        known_titles: set[str] = set()
        try:
            import bibtexparser
            with open(bib_path) as f:
                bib = bibtexparser.load(f)
            for entry in bib.entries:
                title = entry.get("title", "").strip("{}")
                if title:
                    known_titles.add(title.lower())
        except ImportError:
            # Fallback: simple regex parsing
            text = bib_path.read_text(encoding="utf-8", errors="replace")
            for m in re.finditer(r"title\s*=\s*\{([^}]+)\}", text):
                known_titles.add(m.group(1).lower())
        return known_titles

    def get_all_known_paper_titles(self) -> set[str]:
        """Get all paper titles known from annotations + bibliography."""
        titles = self.read_bibliography()
        for topic, annotations in self.read_annotations().items():
            for ann in annotations:
                titles.add(ann.title.lower())
        return titles

    def discover_ideas(self, potential_folder: str = "idea/potential") -> list[str]:
        """Find all idea notes in Project/idea/potential/."""
        potential_root = self.vault_path / "Project" / potential_folder
        if not potential_root.exists():
            return []
        return sorted([
            f.stem for f in potential_root.glob("*.md")
            if not f.name.startswith(".")
        ])

    def read_idea_note(self, idea_name: str, potential_folder: str = "idea/potential"):
        """Read a single idea note from potential/."""
        from ai_secretary.vault.models import IdeaNote

        idea_path = self.vault_path / "Project" / potential_folder / f"{idea_name}.md"
        if not idea_path.exists():
            raise FileNotFoundError(f"Idea note not found: {idea_path}")

        text = idea_path.read_text(encoding="utf-8")
        meta, body = parse_frontmatter(text)
        sections = _parse_idea_sections(body)

        # Extract open questions from the "Open Questions" section
        oq_text = sections.get("Open Questions", "")
        open_questions = []
        for line in oq_text.splitlines():
            stripped = line.strip().lstrip("-* ")
            if stripped and not stripped.startswith("#"):
                open_questions.append(stripped)

        return IdeaNote(
            name=idea_name,
            path=idea_path,
            status=meta.get("status", "raw"),
            tags=meta.get("tags", []) or [],
            related_interests=meta.get("related_interests", []) or [],
            core_intuition=sections.get("Core Intuition", ""),
            problem=sections.get("Problem", ""),
            approach_sketch=sections.get("Approach Sketch", ""),
            open_questions=open_questions,
            raw_content=body,
            date=str(meta.get("date", "")),
        )
