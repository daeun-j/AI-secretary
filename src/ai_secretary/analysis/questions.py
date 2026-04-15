"""Research question tracking — extraction, persistence, and paper matching."""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

import yaml

from ai_secretary.vault.models import ResearchQuestion


def extract_questions_from_text(
    text: str,
    source: str = "",
) -> list[ResearchQuestion]:
    """Extract research question patterns from markdown text.

    Detects:
    - Sentences ending with ?
    - Lines starting with "Q:" or "Question:"
    - Bullet points containing ?
    Filters out short or rhetorical questions.
    """
    questions: list[ResearchQuestion] = []
    seen: set[str] = set()
    today = datetime.now().strftime("%Y-%m-%d")

    for line in text.splitlines():
        stripped = line.strip().lstrip("-*[] ~x>")
        if not stripped:
            continue

        candidate = ""

        # Pattern 1: lines starting with Q: or Question:
        qmatch = re.match(r"^(?:Q|Question)\s*:\s*(.+)", stripped, re.IGNORECASE)
        if qmatch:
            candidate = qmatch.group(1).strip()
        # Pattern 2: sentences ending with ?
        elif stripped.endswith("?") and len(stripped) > 20:
            candidate = stripped

        if candidate and candidate.lower() not in seen:
            # Filter rhetorical / trivial questions
            if _is_substantive_question(candidate):
                seen.add(candidate.lower())
                questions.append(ResearchQuestion(
                    text=candidate,
                    source=source,
                    source_date=today,
                ))

    return _deduplicate_questions(questions)


def _is_substantive_question(text: str) -> bool:
    """Filter out rhetorical, trivial, or non-research questions."""
    trivial_starts = (
        "what is", "what are",
        "can we", "should we", "is it", "are there",
    )
    lower = text.lower()
    # Too short
    if len(text) < 20:
        return False
    # Skip questions that are just definitions (very short + trivial phrasing)
    if lower.startswith(trivial_starts) and len(text) < 35:
        return False
    # Skip markdown formatting artifacts
    if text.startswith("[") or text.startswith("!"):
        return False
    return True


def extract_questions_from_project(
    project_path: Path,
    analysis_folder: str = "AI_Analysis",
    idea_file: str = "0. Idea.md",
) -> list[ResearchQuestion]:
    """Extract questions from Idea file and recent AI_Analysis files."""
    questions: list[ResearchQuestion] = []

    # From Idea file (try configured name, then legacy names)
    for name in (idea_file, "Idea.md", "Ideas.md"):
        idea_path = project_path / name
        if idea_path.exists():
            text = idea_path.read_text(encoding="utf-8")
            questions.extend(extract_questions_from_text(text, source=name))
            break  # Only use the first match

    # From recent AI_Analysis (last 3 files)
    analysis_dir = project_path / analysis_folder
    if analysis_dir.exists():
        analysis_files = sorted(analysis_dir.glob("*.md"), reverse=True)[:3]
        for md_file in analysis_files:
            text = md_file.read_text(encoding="utf-8")
            questions.extend(extract_questions_from_text(text, source=md_file.name))

    return _deduplicate_questions(questions)


def parse_questions_file(questions_path: Path) -> list[ResearchQuestion]:
    """Parse a Questions.md file into structured ResearchQuestion objects.

    Format:
    - [ ] question text #tag1 #tag2
      - Source: filename
      - Related: [[Paper A]], [[Paper B]]
    - [~] partially answered question
      - Evidence: some evidence text
    - [x] answered question
      - Answer: the answer
      - Resolved: 2024-01-15
    """
    if not questions_path.exists():
        return []

    text = questions_path.read_text(encoding="utf-8")
    questions: list[ResearchQuestion] = []
    current_q: ResearchQuestion | None = None

    for line in text.splitlines():
        stripped = line.strip()

        # Checkbox patterns
        open_match = re.match(r"^-\s*\[\s*\]\s*(.+)", stripped)
        partial_match = re.match(r"^-\s*\[~\]\s*(.+)", stripped)
        answered_match = re.match(r"^-\s*\[x\]\s*(.+)", stripped, re.IGNORECASE)

        if open_match or partial_match or answered_match:
            # Save previous question
            if current_q:
                questions.append(current_q)

            if open_match:
                q_text = open_match.group(1).strip()
                status = "open"
            elif partial_match:
                q_text = partial_match.group(1).strip()
                status = "partial"
            else:
                q_text = answered_match.group(1).strip()
                status = "answered"

            # Extract inline tags
            tags = re.findall(r"#(\w+)", q_text)
            q_text = re.sub(r"\s*#\w+", "", q_text).strip()

            current_q = ResearchQuestion(text=q_text, status=status, tags=tags)
            continue

        # Sub-items for current question
        if current_q and stripped.startswith("- "):
            sub = stripped[2:].strip()
            if sub.lower().startswith("source:"):
                current_q.source = sub[7:].strip()
            elif sub.lower().startswith("related:"):
                papers = re.findall(r"\[\[(.+?)\]\]", sub)
                current_q.related_papers = papers
            elif sub.lower().startswith("evidence:"):
                current_q.evidence = sub[9:].strip()
            elif sub.lower().startswith("answer:"):
                current_q.answer = sub[7:].strip()
            elif sub.lower().startswith("resolved:"):
                current_q.resolved_date = sub[9:].strip()
            elif sub.lower().startswith("gap:"):
                # Additional evidence note
                current_q.evidence += f" Gap: {sub[4:].strip()}"

    # Don't forget the last question
    if current_q:
        questions.append(current_q)

    return questions


def write_questions_file(
    project_path: Path,
    questions: list[ResearchQuestion],
    project_name: str,
    filename: str = "Questions.md",
) -> Path:
    """Write Questions.md in Obsidian-compatible format."""
    output_path = project_path / filename
    date_str = datetime.now().strftime("%Y-%m-%d")

    meta = {
        "type": "research-questions",
        "project": project_name,
        "last_updated": date_str,
        "tags": ["research-questions"],
    }
    dumped = yaml.dump(meta, default_flow_style=False, sort_keys=False, allow_unicode=True)
    lines = [f"---\n{dumped}---\n"]

    # Group by status
    open_qs = [q for q in questions if q.status == "open"]
    partial_qs = [q for q in questions if q.status == "partial"]
    answered_qs = [q for q in questions if q.status == "answered"]

    if open_qs:
        lines.append("\n## Open Questions\n")
        for q in open_qs:
            tag_str = " ".join(f"#{t}" for t in q.tags) if q.tags else ""
            lines.append(f"- [ ] {q.text} {tag_str}\n".rstrip() + "\n")
            if q.source:
                lines.append(f"  - Source: {q.source}\n")
            if q.related_papers:
                refs = ", ".join(f"[[{p}]]" for p in q.related_papers)
                lines.append(f"  - Related: {refs}\n")

    if partial_qs:
        lines.append("\n## Partially Answered\n")
        for q in partial_qs:
            tag_str = " ".join(f"#{t}" for t in q.tags) if q.tags else ""
            lines.append(f"- [~] {q.text} {tag_str}\n".rstrip() + "\n")
            if q.source:
                lines.append(f"  - Source: {q.source}\n")
            if q.evidence:
                lines.append(f"  - Evidence: {q.evidence}\n")
            if q.related_papers:
                refs = ", ".join(f"[[{p}]]" for p in q.related_papers)
                lines.append(f"  - Related: {refs}\n")

    if answered_qs:
        lines.append("\n## Answered\n")
        for q in answered_qs:
            tag_str = " ".join(f"#{t}" for t in q.tags) if q.tags else ""
            lines.append(f"- [x] {q.text} {tag_str}\n".rstrip() + "\n")
            if q.answer:
                lines.append(f"  - Answer: {q.answer}\n")
            if q.resolved_date:
                lines.append(f"  - Resolved: {q.resolved_date}\n")
            if q.related_papers:
                refs = ", ".join(f"[[{p}]]" for p in q.related_papers)
                lines.append(f"  - Related: {refs}\n")

    # Questions file often references papers by filename stem via [[...]].
    # Validate so any renamed or missing papers become bold instead of broken.
    from ai_secretary.vault.wikilinks import write_vault_md
    write_vault_md(output_path, "".join(lines))
    return output_path


def check_questions_against_papers(
    questions: list[ResearchQuestion],
    digest_text: str,
    router,
    question_check_prompt: str,
) -> list[tuple[ResearchQuestion, str]]:
    """Check if recent papers address any open questions.

    Args:
        questions: Open research questions to check.
        digest_text: Concatenated ArXiv digest text with paper summaries.
        router: LLMRouter instance.
        question_check_prompt: The prompt template to use.

    Returns:
        List of (question, match_description) tuples.
    """
    if not questions or not digest_text:
        return []

    # Format questions for the prompt
    q_text = "\n".join(f"{i+1}. {q.text}" for i, q in enumerate(questions[:10]))

    response = router.generate(
        prompt=question_check_prompt.format(
            questions=q_text,
            papers=digest_text[:6000],
        ),
        role="searcher",
        max_tokens=1024,
    )

    # Parse matches from response
    matches: list[tuple[ResearchQuestion, str]] = []
    current_q_idx = -1
    for line in response.content.splitlines():
        stripped = line.strip()
        q_match = re.match(r"QUESTION:\s*(.+)", stripped, re.IGNORECASE)
        m_match = re.match(r"MATCH:\s*(Yes|Partial)", stripped, re.IGNORECASE)
        e_match = re.match(r"EVIDENCE:\s*(.+)", stripped, re.IGNORECASE)

        if q_match:
            # Find which question this matches
            q_text_found = q_match.group(1).strip()
            for i, q in enumerate(questions[:10]):
                if q.text.lower()[:50] in q_text_found.lower() or q_text_found.lower()[:50] in q.text.lower():
                    current_q_idx = i
                    break
        elif m_match and current_q_idx >= 0:
            pass  # We know there's a match
        elif e_match and current_q_idx >= 0:
            evidence = e_match.group(1).strip()
            matches.append((questions[current_q_idx], evidence))
            current_q_idx = -1

    return matches


def _deduplicate_questions(questions: list[ResearchQuestion]) -> list[ResearchQuestion]:
    """Remove near-duplicate questions based on normalized text."""
    seen: set[str] = set()
    unique: list[ResearchQuestion] = []
    for q in questions:
        # Normalize: lowercase, replace hyphens with spaces, strip punctuation, collapse whitespace
        normalized = q.text.lower().replace("-", " ")
        normalized = re.sub(r"[^\w\s]", "", normalized)
        normalized = re.sub(r"\s+", " ", normalized).strip()
        # Check first 60 chars to catch near-duplicates
        key = normalized[:60]
        if key not in seen:
            seen.add(key)
            unique.append(q)
    return unique
