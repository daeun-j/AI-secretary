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


def _fix_unclosed_code_fences(text: str) -> str:
    """Close any unclosed code fences in markdown text."""
    in_fence = False
    lines = text.split("\n")
    result = []
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("```"):
            if in_fence:
                # Closing fence
                in_fence = False
            else:
                # Opening fence
                in_fence = True
        elif in_fence and stripped.startswith("## "):
            # A heading inside a code block means the fence was never closed
            result.append("```")
            in_fence = False
        result.append(line)
    if in_fence:
        result.append("```")
    return "\n".join(result)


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
        "code URL": paper.code_url or "",
        "supplemental": "",
        "data Set": [],
        "field": paper.categories[:5] if paper.categories else [paper.source],
        "status": "AI-Summarized",
        "relevance": int(paper.relevance_score),
        "context": "Full_Paper" if paper.full_context else "Abstract_Only",
        "tags": paper_tags,
    }

    lines = [_frontmatter(meta)]

    if paper.detailed_summary:
        lines.append(paper.detailed_summary)
    elif paper.summary:
        lines.append(paper.summary)
    else:
        lines.append(f"## Abstract\n{paper.abstract}\n")

    lines.append("\n")
    # Validate wikilinks — paper summaries routinely mention other work
    # and Gemma/Gemini love to invent [[links]] to non-existent pages.
    from ai_secretary.vault.wikilinks import write_vault_md
    write_vault_md(output_path, "".join(lines), project_name=project_name)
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
            full_tag = " (Full)" if p.full_context else ""
            lines.append(f"### [[{p.filename_stem}|{p.title}]]{full_tag}\n")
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

    # Validate wikilinks — digest bodies embed many [[paper]] references,
    # some of which may miss the filename_stem → bold fallback.
    from ai_secretary.vault.wikilinks import write_vault_md
    write_vault_md(output_path, "".join(lines), project_name=project_name)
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
        # Already a bullet point — strip only the bullet prefix
        if stripped.startswith("- "):
            point = stripped[2:].strip()
            if point and not point.startswith("["):
                points.append(point)
        elif stripped.startswith("* "):
            point = stripped[2:].strip()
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
        lines.append(_fix_unclosed_code_fences(analysis.full_content))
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

    # Idea analyses are LLM-heavy — always validate wikilinks.
    from ai_secretary.vault.wikilinks import write_vault_md
    write_vault_md(
        output_path, "".join(lines), project_name=analysis.project_name,
    )
    return output_path


def write_context_file(
    project_path: Path,
    project_name: str,
    summary: str,
    filename: str = "1. AI_Context.md",
    phase: str = "",
) -> Path:
    """Write or update AI context file for a project."""
    output_path = project_path / filename
    date_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    meta = {
        "type": "ai-context",
        "project": project_name,
        "phase": phase or "Unknown",
        "last_updated": date_str,
        "tags": ["ai-generated", "context"],
    }
    content = _frontmatter(meta) + f"# AI Context - {project_name}\n\n{summary}\n"
    # AI_Context.md is heavily LLM-generated and loaded into chat context —
    # broken links here compound across every future chat session.
    from ai_secretary.vault.wikilinks import write_vault_md
    write_vault_md(output_path, content, project_name=project_name)
    return output_path


def write_reference_md(
    project_path: Path,
    organized_content: str,
    project_name: str,
    reference_file: str = "3. Reference.md",
) -> Path:
    """Write or update the organized Reference file for a project.

    If the reference file already exists, saves to Reference_AI_Draft.md to
    avoid overwriting the researcher's manual edits. If it doesn't exist,
    creates the reference file directly.

    Args:
        project_path: Path to the project folder.
        organized_content: LLM-generated organized paper list content.
        project_name: Name of the project.
        reference_file: Name of the reference file.

    Returns:
        Path to the written file.
    """
    existing_ref = project_path / reference_file

    if existing_ref.exists():
        # Don't overwrite user's manual reference file
        output_path = project_path / "Reference_AI_Draft.md"
    else:
        output_path = project_path / reference_file

    meta = {
        "type": "ai-reference",
        "project": project_name,
        "generated": datetime.now().strftime("%Y-%m-%d"),
        "tags": ["ai-generated", "reference"],
    }

    content = _frontmatter(meta) + organized_content + "\n"
    from ai_secretary.vault.wikilinks import write_vault_md
    write_vault_md(output_path, content, project_name=project_name)
    return output_path


IDEA_NOTE_TEMPLATE = """\
---
date: {date}
status: raw
tags: []
related_interests: []
---
# {title}

## Core Intuition


## Problem


## Approach Sketch


## Related Work / Inspiration


## Open Questions


## Notes

"""


def _build_project_template(
    idea_file: str = "0. Idea.md",
    reference_file: str = "3. Reference.md",
    todo_file: str = "5. TODO.md",
) -> dict[str, str]:
    """Build the project template dict with configurable filenames."""
    return {
        idea_file: """\
---
type: project-idea
project: {project_name}
created: {date}
tags: []
---
# {project_name} - Research Ideas

{idea_content}
""",
        reference_file: """\
---
type: reference
project: {project_name}
created: {date}
tags: []
---
# {project_name} - References

""",
        todo_file: """\
---
type: todo
project: {project_name}
created: {date}
tags: []
---
# {project_name} - TODO

- [ ] Define core research question
- [ ] Literature review
- [ ] Initial experiment design
""",
    }


# Default template for backward compat
PROJECT_TEMPLATE = _build_project_template()


PROJECT_TRACKER_TEMPLATE = """\
---
type: project-tracker
project: {project_name}
created: {date}
phase: Exploring
target_conference:
deadline:
deadline_type:
notification_date:
tags: [project-tracker]
---
# {project_name} - Project Tracker

> [!info] AI Integration
> This file is for **you** to maintain manually. The AI reads it during `analyze`, `chat`, and `idea develop` but **never modifies it**. Keep it updated to get better AI feedback.
>
> **Phase** (frontmatter property): `Exploring` / `Formulating` / `Implementing` / `Experimenting` / `Writing` / `Under Review` / `Revising` / `Paused` / `Done`
>
> **Deadline Tracking**: Set `target_conference` (e.g., CVPR 2026), `deadline` (YYYY-MM-DD), `deadline_type` (submission/camera-ready/workshop), and `notification_date` (YYYY-MM-DD) in frontmatter.
>
> **Wikilinks**: You can use `[[wikilinks]]` anywhere in this file to reference other notes (papers, ideas, experiments, etc.). The AI will automatically read the linked pages for richer context.
> To prevent the AI from reading a specific link, add `(Don't Read)` right after it: `[[Some Note]] (Don't Read)`.

## Current Focus
<!-- What are you actively working on right now? 2-3 sentences. -->


## Recent Progress
<!-- Bullet points of what changed recently. -->
-

## Key Decisions Made
<!-- Important choices and their rationale. -->
-

## Blockers & Issues
<!-- What's preventing progress? -->
-

## Next Steps
<!-- Prioritized action list. -->
- [ ]

## Experiment Log

| Date | Experiment | Result | Insight |
|------|-----------|--------|---------|
|      |           |        |         |

## Method Evolution
<!-- How has your approach changed over time? Record pivots and why. -->


## Notes
<!-- Freeform notes, scratch space. -->

"""


def write_idea_template(vault_path: Path, template_folder: str = "Template") -> Path:
    """Write the idea note template to the vault's Template folder for Obsidian reuse."""
    template_dir = vault_path / template_folder
    template_dir.mkdir(parents=True, exist_ok=True)
    output_path = template_dir / "Idea Note.md"
    # Write template with literal {placeholders} for Obsidian Templater
    content = """\
---
date: {{date:YYYY-MM-DD}}
status: raw
tags: []
related_interests: []
---
# {{title}}

## Core Intuition


## Problem


## Approach Sketch


## Related Work / Inspiration


## Open Questions


## Notes

"""
    output_path.write_text(content, encoding="utf-8")
    return output_path


def write_idea_note(
    vault_path: Path,
    idea_name: str,
    potential_folder: str = "idea/potential",
) -> Path:
    """Create a new idea note from template in Project/idea/potential/."""
    output_dir = vault_path / "Project" / potential_folder
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"{idea_name}.md"
    if output_path.exists():
        raise FileExistsError(f"Idea note already exists: {output_path}")
    date_str = datetime.now().strftime("%Y-%m-%d")
    title = idea_name.replace("_", " ").replace("-", " ").title()
    content = IDEA_NOTE_TEMPLATE.format(date=date_str, title=title)
    output_path.write_text(content, encoding="utf-8")
    return output_path


def write_project_tracker(
    project_path: Path,
    project_name: str,
    tracker_file: str = "Project Tracker.md",
) -> Path:
    """Create a Project Tracker note in the project folder.

    Never overwrites an existing tracker — the researcher maintains this file.
    """
    output_path = project_path / tracker_file
    if output_path.exists():
        return output_path  # Never overwrite
    date_str = datetime.now().strftime("%Y-%m-%d")
    content = PROJECT_TRACKER_TEMPLATE.format(
        project_name=project_name,
        date=date_str,
    )
    output_path.write_text(content, encoding="utf-8")
    return output_path


def write_tracker_template(
    vault_path: Path,
    template_folder: str = "Template",
) -> Path:
    """Write a reusable Project Tracker template to the vault's Template folder."""
    template_dir = vault_path / template_folder
    template_dir.mkdir(parents=True, exist_ok=True)
    output_path = template_dir / "Project Tracker.md"
    content = """\
---
date: {{date:YYYY-MM-DD}}
type: project-tracker
project: "{{title}}"
phase: Exploring
target_conference:
deadline:
deadline_type:
notification_date:
tags: [project-tracker]
---
# {{title}} - Project Tracker

> [!info] AI Integration
> This file is for **you** to maintain manually. The AI reads it during `analyze`, `chat`, and `idea develop` but **never modifies it**. Keep it updated to get better AI feedback.
>
> **Phase** (frontmatter property): `Exploring` / `Formulating` / `Implementing` / `Experimenting` / `Writing` / `Under Review` / `Revising` / `Paused` / `Done`
>
> **Deadline Tracking**: Set `target_conference` (e.g., CVPR 2026), `deadline` (YYYY-MM-DD), `deadline_type` (submission/camera-ready/workshop), and `notification_date` (YYYY-MM-DD) in frontmatter.
>
> **Wikilinks**: You can use `[[wikilinks]]` anywhere in this file to reference other notes (papers, ideas, experiments, etc.). The AI will automatically read the linked pages for richer context.
> To prevent the AI from reading a specific link, add `(Don't Read)` right after it: `[[Some Note]] (Don't Read)`.

## Current Focus


## Recent Progress
-

## Key Decisions Made
-

## Blockers & Issues
-

## Next Steps
- [ ]

## Experiment Log

| Date | Experiment | Result | Insight |
|------|-----------|--------|---------|
|      |           |        |         |

## Method Evolution


## Notes

"""
    output_path.write_text(content, encoding="utf-8")
    return output_path


def write_promoted_project(
    vault_path: Path,
    project_name: str,
    idea_content: str = "",
    discussion_content: str = "",
    idea_file: str = "0. Idea.md",
    reference_file: str = "3. Reference.md",
    todo_file: str = "5. TODO.md",
    tracker_file: str = "2. Project Tracker.md",
    progression_folder: str = "Progression",
    info_folder: str = "Info",
) -> Path:
    """Create a full project folder structure from a promoted idea.

    Creates: Idea file (seeded), Reference file, TODO file
    Plus empty ArXiv_Digest/, AI_Analysis/, Reference/, Progression/, Info/ folders.
    """
    project_dir = vault_path / "Project" / project_name
    if project_dir.exists():
        raise FileExistsError(f"Project folder already exists: {project_dir}")
    project_dir.mkdir(parents=True, exist_ok=True)

    date_str = datetime.now().strftime("%Y-%m-%d")

    # Seed idea content from the idea note + discussion
    combined_content = idea_content
    if discussion_content:
        combined_content += f"\n\n---\n\n## Discussion Notes\n\n{discussion_content}\n"

    template = _build_project_template(idea_file, reference_file, todo_file)
    for filename, tmpl in template.items():
        content = tmpl.format(
            project_name=project_name,
            date=date_str,
            idea_content=combined_content if filename == idea_file else "",
        )
        (project_dir / filename).write_text(content, encoding="utf-8")

    # Create empty output folders
    for folder in ["Reference", "ArXiv_Digest", "AI_Analysis", progression_folder, info_folder]:
        (project_dir / folder).mkdir(exist_ok=True)

    # Create Project Tracker
    write_project_tracker(project_dir, project_name, tracker_file)

    # Ensure vault template exists
    write_tracker_template(vault_path)

    return project_dir
