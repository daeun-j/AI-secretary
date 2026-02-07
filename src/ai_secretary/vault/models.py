from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path


@dataclass
class Annotation:
    """A paper annotation from the vault."""
    title: str
    path: Path
    year: int | None = None
    authors: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    fields: list[str] = field(default_factory=list)
    content_summary: str = ""
    topic_folder: str = ""


@dataclass
class Project:
    """A research project from the vault."""
    name: str
    path: Path
    keywords: list[str] = field(default_factory=list)
    referenced_papers: list[str] = field(default_factory=list)
    ideas: list[str] = field(default_factory=list)
    todos: list[str] = field(default_factory=list)
    annotations: list[Annotation] = field(default_factory=list)
    raw_content: dict[str, str] = field(default_factory=dict)


@dataclass
class PaperResult:
    """A paper found via search (ArXiv or Google Scholar)."""
    arxiv_id: str
    title: str
    authors: list[str]
    abstract: str
    published: datetime
    categories: list[str] = field(default_factory=list)
    pdf_url: str = ""
    relevance_score: float = 0.0
    summary: str = ""
    connection_to_project: str = ""
    source: str = "arxiv"  # "arxiv" or "scholar"

    @property
    def author_last_name(self) -> str:
        if not self.authors:
            return "Unknown"
        last = self.authors[0].split()[-1] if self.authors[0] else "Unknown"
        return last

    @property
    def filename_stem(self) -> str:
        year = self.published.strftime("%Y")
        safe_title = self.title.replace(":", "").replace("/", "").replace("\\", "")
        words = safe_title.split()[:5]
        short = "_".join(words)
        return f"{year}_{short}_{self.author_last_name}"


@dataclass
class ConnectionResult:
    """A discovered connection between papers/ideas."""
    source: str
    target: str
    description: str
    confidence: float = 0.0
    connection_type: str = ""  # e.g. "method", "problem", "dataset"


@dataclass
class IdeaAnalysis:
    """Result of AI idea analysis."""
    project_name: str
    date: datetime
    problem_formulation: str = ""
    mathematical_framework: str = ""
    novelty_assessment: str = ""
    feasibility: str = ""
    suggested_experiments: list[str] = field(default_factory=list)
    full_content: str = ""
