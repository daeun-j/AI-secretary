from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

import yaml

from ai_secretary.vault.models import (
    ConnectionResult,
    IdeaAnalysis,
    PaperResult,
)


def _frontmatter(meta: dict) -> str:
    """Render YAML frontmatter block."""
    dumped = yaml.dump(meta, default_flow_style=False, sort_keys=False, allow_unicode=True)
    return f"---\n{dumped}---\n\n"


def _extract_paper_keywords(title: str, abstract: str) -> list[str]:
    """Extract meaningful keywords from paper title and abstract."""
    # Common stopwords to skip
    stop = {
        "a", "an", "the", "and", "or", "in", "on", "of", "for", "to", "with",
        "is", "are", "was", "by", "from", "at", "as", "that", "this", "we",
        "our", "its", "can", "be", "have", "has", "been", "do", "does", "not",
        "more", "than", "also", "into", "both", "each", "new", "via", "using",
        "based", "show", "propose", "method", "approach", "paper", "results",
        "model", "models", "proposed", "use", "used", "which", "these", "those",
        "between", "over", "across", "through", "such", "well", "two", "first",
    }
    text = f"{title} {abstract[:300]}".lower()
    # Extract 2-word phrases from title
    title_words = re.sub(r"[^a-z\s]", "", title.lower()).split()
    keywords = []
    for i in range(len(title_words) - 1):
        w1, w2 = title_words[i], title_words[i + 1]
        if w1 not in stop and w2 not in stop and len(w1) > 2 and len(w2) > 2:
            keywords.append(f"{w1}_{w2}")
    # Also add significant single words from title
    for w in title_words:
        if w not in stop and len(w) > 3 and w not in keywords:
            keywords.append(w)
    return keywords[:8]


def write_paper_reference(
    project_path: Path,
    paper: PaperResult,
    project_name: str,
    folder_name: str = "Reference",
) -> Path:
    """Write an individual paper summary as a Reference markdown file.

    Matches the user's existing annotation format with frontmatter:
    year, authors, link, code URL, supplemental, data Set, field,
    status, relevance, tags.
    """
    output_dir = project_path / folder_name
    output_dir.mkdir(parents=True, exist_ok=True)

    filename = f"{paper.filename_stem}.md"
    output_path = output_dir / filename

    paper_tags = _extract_paper_keywords(paper.title, paper.abstract)

    if paper.source == "scholar":
        link = paper.arxiv_id if paper.arxiv_id.startswith("http") else ""
    else:
        link = f"https://arxiv.org/abs/{paper.arxiv_id}"

    meta = {
        "year": paper.published.year,
        "authors": paper.authors[:10],
        "link": link,
        "code URL": "",
        "supplemental": "",
        "data Set": [],
        "field": paper.categories[:5] if paper.categories else [paper.source],
        "status": "AI-Summarized",
        "relevance": int(paper.relevance_score),
        "tags": paper_tags,
    }

    lines = [_frontmatter(meta)]

    if paper.summary:
        lines.append(paper.summary)
    else:
        lines.append(f"# Abstract\n{paper.abstract}\n")

    lines.append("\n")
    output_path.write_text("".join(lines), encoding="utf-8")
    return output_path


def write_arxiv_digest(
    project_path: Path,
    project_name: str,
    papers: list[PaperResult],
    connections: list[ConnectionResult],
    search_keywords: list[str] | None = None,
    folder_name: str = "ArXiv_Digest",
    reference_folder: str = "Reference",
    date: datetime | None = None,
) -> Path:
    """Write ArXiv digest markdown to project folder, linking to Reference pages.

    Only includes papers with relevance >= 5.
    """
    date = date or datetime.now()
    date_str = date.strftime("%Y-%m-%d")
    output_dir = project_path / folder_name
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"{date_str}.md"

    highly_relevant = [p for p in papers if p.relevance_score >= 7]
    relevant = [p for p in papers if 5 <= p.relevance_score < 7]

    meta = {
        "date": date_str,
        "type": "ai-arxiv-digest",
        "project": project_name,
        "papers_found": len(papers),
        "papers_relevant": len(highly_relevant),
        "tags": ["ai-generated", "arxiv-digest"],
    }

    lines = [_frontmatter(meta)]
    lines.append(f"# ArXiv Digest - {date_str}\n\n")

    # Build title → wikilink lookup for connections
    paper_wikilinks: dict[str, str] = {}
    for p in papers:
        paper_wikilinks[p.title.lower()] = f"[[{p.filename_stem}|{p.title}]]"

    if highly_relevant:
        lines.append("## Highly Relevant Papers\n\n")
        for p in sorted(highly_relevant, key=lambda x: -x.relevance_score):
            lines.append(f"### [[{p.filename_stem}|{p.title}]]\n")
            lines.append(f"- **Relevance**: {p.relevance_score:.0f}/10\n")
            if p.summary:
                lines.append(f"- **Summary**:\n")
                bullet_points = _extract_bullet_summary(p.summary)
                for bp in bullet_points:
                    lines.append(f"  - {bp}\n")
            lines.append("\n")

    if connections:
        lines.append("## Connections\n\n")
        for c in connections:
            # Use [[wikilinks]] for paper references when possible
            source_ref = paper_wikilinks.get(c.source.lower(), f"**{c.source}**")
            target_ref = paper_wikilinks.get(c.target.lower(), f"**{c.target}**")
            lines.append(f"- {source_ref} + {target_ref}\n")
            lines.append(f"  - {c.description}\n")
            if c.confidence:
                lines.append(f"  - Confidence: {c.confidence:.0%}\n")
        lines.append("\n")

    if relevant:
        lines.append("## Related Papers\n\n")
        for p in sorted(relevant, key=lambda x: -x.relevance_score):
            lines.append(f"- [[{p.filename_stem}|{p.title}]]\n")
            lines.append(f"  - **Relevance**: {p.relevance_score:.0f}/10\n")
            if p.summary:
                lines.append(f"  - **Summary**:\n")
                bullet_points = _extract_bullet_summary(p.summary)
                for bp in bullet_points:
                    lines.append(f"    - {bp}\n")
        lines.append("\n")

    output_path.write_text("".join(lines), encoding="utf-8")
    return output_path


def _extract_brief_summary(summary: str) -> str:
    """Extract a brief one-line summary from the full structured summary."""
    for line in summary.splitlines():
        stripped = line.strip()
        # Skip headings, empty lines, and markdown formatting
        if not stripped or stripped.startswith("#") or stripped.startswith("**"):
            continue
        if stripped.startswith("["):
            # Template placeholder, skip
            continue
        # Return first substantive line
        return stripped[:200]
    return summary[:200]


def _extract_bullet_summary(summary: str) -> list[str]:
    """Extract key points from the full summary as bullet points."""
    points = []
    for line in summary.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        # Skip markdown headings
        if stripped.startswith("#"):
            continue
        # Already a bullet point — clean it up
        if stripped.startswith("- ") or stripped.startswith("* "):
            point = stripped.lstrip("-* ").strip()
            if point and not point.startswith("["):
                points.append(point)
        # Regular text line — include if substantive
        elif len(stripped) > 30 and not stripped.startswith("[") and not stripped.startswith("**"):
            points.append(stripped)
    # Return up to 6 key points
    return points[:6] if points else [summary[:200]]


def write_idea_analysis(
    project_path: Path,
    analysis: IdeaAnalysis,
    folder_name: str = "AI_Analysis",
    date: datetime | None = None,
) -> Path:
    """Write idea analysis markdown to project folder."""
    date = date or datetime.now()
    date_str = date.strftime("%Y-%m-%d")
    output_dir = project_path / folder_name
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"{date_str}.md"

    meta = {
        "date": date_str,
        "type": "ai-idea-analysis",
        "project": analysis.project_name,
        "tags": ["ai-generated", "idea-analysis"],
    }

    lines = [_frontmatter(meta)]
    lines.append(f"# Idea Analysis - {date_str}\n\n")

    if analysis.full_content:
        lines.append(analysis.full_content)
    else:
        if analysis.problem_formulation:
            lines.append("## Problem Formulation\n\n")
            lines.append(f"{analysis.problem_formulation}\n\n")
        if analysis.mathematical_framework:
            lines.append("## Mathematical Framework\n\n")
            lines.append(f"{analysis.mathematical_framework}\n\n")
        if analysis.novelty_assessment:
            lines.append("## Novelty Assessment\n\n")
            lines.append(f"{analysis.novelty_assessment}\n\n")
        if analysis.feasibility:
            lines.append("## Feasibility\n\n")
            lines.append(f"{analysis.feasibility}\n\n")
        if analysis.suggested_experiments:
            lines.append("## Suggested Experiments\n\n")
            for i, exp in enumerate(analysis.suggested_experiments, 1):
                lines.append(f"{i}. {exp}\n")
            lines.append("\n")

    output_path.write_text("".join(lines), encoding="utf-8")
    return output_path


def write_context_file(
    project_path: Path,
    project_name: str,
    summary: str,
    filename: str = "AI_Context.md",
) -> Path:
    """Write or update AI context file for a project."""
    output_path = project_path / filename
    date_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    meta = {
        "type": "ai-context",
        "project": project_name,
        "last_updated": date_str,
        "tags": ["ai-generated", "context"],
    }
    content = _frontmatter(meta) + f"# AI Context - {project_name}\n\n{summary}\n"
    output_path.write_text(content, encoding="utf-8")
    return output_path


def write_reference_md(
    project_path: Path,
    organized_content: str,
    project_name: str,
) -> Path:
    """Write or update the organized Reference.md for a project.

    If Reference.md already exists, saves to Reference_AI_Draft.md to avoid
    overwriting the researcher's manual edits. If it doesn't exist, creates
    Reference.md directly.

    Args:
        project_path: Path to the project folder.
        organized_content: LLM-generated organized paper list content.
        project_name: Name of the project.

    Returns:
        Path to the written file.
    """
    existing_ref = project_path / "Reference.md"

    if existing_ref.exists():
        # Don't overwrite user's manual Reference.md
        output_path = project_path / "Reference_AI_Draft.md"
    else:
        output_path = project_path / "Reference.md"

    meta = {
        "type": "ai-reference",
        "project": project_name,
        "generated": datetime.now().strftime("%Y-%m-%d"),
        "tags": ["ai-generated", "reference"],
    }

    content = _frontmatter(meta) + organized_content + "\n"
    output_path.write_text(content, encoding="utf-8")
    return output_path
