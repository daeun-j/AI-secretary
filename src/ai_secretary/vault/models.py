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
class ProjectDeadline:
    """Deadline tracking info parsed from Project Tracker frontmatter."""
    target_conference: str = ""
    deadline: str = ""  # YYYY-MM-DD
    deadline_type: str = ""  # submission / camera-ready / workshop
    notification_date: str = ""  # YYYY-MM-DD

    @property
    def days_remaining(self) -> int | None:
        """Days until deadline, or None if not set."""
        if not self.deadline:
            return None
        try:
            from datetime import datetime
            dl = datetime.strptime(self.deadline, "%Y-%m-%d").date()
            today = datetime.now().date()
            return (dl - today).days
        except ValueError:
            return None


@dataclass
class Project:
    """A research project from the vault."""
    name: str
    path: Path
    phase: str = ""
    deadline: ProjectDeadline | None = None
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
    detailed_summary: str = ""
    connection_to_project: str = ""
    source: str = "arxiv"  # "arxiv" or "scholar"
    full_context: bool = False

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
    critique_text: str = ""
    refined_formulation: str = ""
    verification_text: str = ""
    evidence_dossier: str = ""
    evidence_papers: list[str] = field(default_factory=list)
    mode: str = "standard"  # standard | tough | deep


@dataclass
class IdeaNote:
    """A raw idea note from Project/idea/potential/."""
    name: str
    path: Path
    status: str = "raw"  # raw | developing | ready | promoted
    tags: list[str] = field(default_factory=list)
    related_interests: list[str] = field(default_factory=list)
    core_intuition: str = ""
    problem: str = ""
    approach_sketch: str = ""
    open_questions: list[str] = field(default_factory=list)
    raw_content: str = ""
    date: str = ""


@dataclass
class ResearchQuestion:
    """A tracked research question."""
    text: str
    status: str = "open"  # open | partial | answered
    tags: list[str] = field(default_factory=list)
    source: str = ""
    source_date: str = ""
    related_papers: list[str] = field(default_factory=list)
    evidence: str = ""
    answer: str = ""
    resolved_date: str = ""


@dataclass
class CritiqueResult:
    """Result of adversarial critique step in iterative analysis."""
    critique_text: str
    severity_ratings: dict[str, str] = field(default_factory=dict)
    has_fatal_issues: bool = False
    key_weaknesses: list[str] = field(default_factory=list)
