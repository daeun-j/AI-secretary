from __future__ import annotations

import re

from ai_secretary.analysis.prompts import CONNECTION_FINDER_PROMPT
from ai_secretary.llm.router import LLMRouter
from ai_secretary.vault.models import Annotation, ConnectionResult, PaperResult, Project


def _format_existing_papers(project: Project) -> str:
    lines = []
    for ref in project.referenced_papers[:20]:
        lines.append(f"- {ref}")
    for ann in project.annotations[:10]:
        lines.append(f"- {ann.title} ({ann.topic_folder}): {ann.content_summary[:100]}")
    return "\n".join(lines) if lines else "(none found)"


def _format_new_papers(papers: list[PaperResult]) -> str:
    lines = []
    for p in papers[:15]:
        lines.append(f"- {p.title} (relevance: {p.relevance_score:.0f}/10): {p.abstract[:150]}...")
    return "\n".join(lines) if lines else "(none)"


def _parse_connections(text: str) -> list[ConnectionResult]:
    connections = []
    blocks = re.split(r"CONNECTION:", text)[1:]
    for block in blocks:
        source = ""
        target = ""
        desc = ""
        confidence = 0.5
        conn_type = ""
        for line in block.strip().splitlines():
            line = line.strip().lstrip("- ")
            if line.lower().startswith("source:"):
                source = line.split(":", 1)[1].strip()
            elif line.lower().startswith("target:"):
                target = line.split(":", 1)[1].strip()
            elif line.lower().startswith("type:"):
                conn_type = line.split(":", 1)[1].strip()
            elif line.lower().startswith("confidence:"):
                try:
                    confidence = float(line.split(":", 1)[1].strip())
                except ValueError:
                    confidence = 0.5
            elif line.lower().startswith("description:"):
                desc = line.split(":", 1)[1].strip()
        if source and target and desc:
            connections.append(
                ConnectionResult(
                    source=source,
                    target=target,
                    description=desc,
                    confidence=confidence,
                    connection_type=conn_type,
                )
            )
    return connections


def find_connections(
    papers: list[PaperResult],
    project: Project,
    router: LLMRouter,
) -> list[ConnectionResult]:
    """Find connections between new papers and existing work."""
    if not papers:
        return []

    prompt = CONNECTION_FINDER_PROMPT.format(
        project_name=project.name,
        keywords=", ".join(project.keywords[:15]),
        ideas="; ".join(project.ideas[:5]) or "(no explicit ideas found)",
        existing_papers=_format_existing_papers(project),
        new_papers=_format_new_papers(papers),
    )
    response = router.generate(
        prompt=prompt,
        role="connector",
        max_tokens=2048,
    )
    return _parse_connections(response.content)
