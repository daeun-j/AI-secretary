"""Wiki layer — persistent, compounding knowledge synthesis.

Maintains a structured collection of concept/method/entity/synthesis pages
in the Obsidian vault. Pages are interlinked with [[wikilinks]] and updated
incrementally as new papers are ingested, analyses run, or connections found.

Architecture (Karpathy's LLM Wiki pattern):
  Raw sources (papers, annotations) → Wiki (synthesized, interlinked) → AI_Context
  The wiki is LLM-maintained; the researcher reads it in Obsidian.

Generation pipeline:
  1. Scan ALL .md files in vault
  2. Gemma 4 (local, role=context_builder) extracts concepts/methods/entities
  3. Claude CLI synthesizes each topic into a wiki page
  4. State file tracks processed files for incremental updates
"""
from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from pathlib import Path

import yaml

from ai_secretary.vault.models import ConnectionResult
from ai_secretary.vault.reader import extract_wikilinks, parse_frontmatter

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

WIKI_DIR = "Wiki"
CATEGORIES = ("concepts", "methods", "entities", "syntheses")
INDEX_FILE = "index.md"
CONNECTIONS_FILE = "connections.md"
LINT_LOG_FILE = "_lint_log.md"
HEALTH_REPORT_FILE = "_health_report.md"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _frontmatter(meta: dict) -> str:
    """Render YAML frontmatter block."""
    dumped = yaml.dump(
        meta, default_flow_style=False, sort_keys=False, allow_unicode=True,
    )
    return f"---\n{dumped}---\n\n"


def _slugify(title: str) -> str:
    """Convert a title to a filesystem-safe slug."""
    slug = title.lower().strip()
    slug = re.sub(r"[^\w\s-]", "", slug)
    slug = re.sub(r"[\s]+", "_", slug)
    slug = re.sub(r"_+", "_", slug).strip("_")
    return slug[:80]


def _now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


# ---------------------------------------------------------------------------
# Wiki page I/O
# ---------------------------------------------------------------------------

def _wiki_root(vault_path: Path) -> Path:
    return vault_path / WIKI_DIR


def ensure_wiki_structure(vault_path: Path) -> Path:
    """Create the Wiki directory tree if it doesn't exist."""
    root = _wiki_root(vault_path)
    root.mkdir(exist_ok=True)
    for cat in CATEGORIES:
        (root / cat).mkdir(exist_ok=True)
    return root


def read_wiki_page(vault_path: Path, category: str, slug: str) -> tuple[dict, str] | None:
    """Read a wiki page, returning (frontmatter, body) or None."""
    path = _wiki_root(vault_path) / category / f"{slug}.md"
    if not path.exists():
        return None
    text = path.read_text(encoding="utf-8")
    return parse_frontmatter(text)


# ---------------------------------------------------------------------------
# Timeline sections (LLM-maintained dated changelog per synthesis page)
# ---------------------------------------------------------------------------

TIMELINE_HEADING = "## Timeline"
TIMELINE_MAX_ENTRIES = 40  # cap to keep pages from growing unbounded


def append_timeline_entry(
    vault_path: Path,
    category: str,
    slug: str,
    entry: str,
    *,
    date: str | None = None,
) -> Path | None:
    """Append a dated entry to a wiki page's ``## Timeline`` section.

    Creates the Timeline section if missing. Entries are stored as a bullet
    list sorted newest-first, with a YYYY-MM-DD prefix. This replaces a
    relational KG (idea #1 original) with the Karpathy LLM Wiki pattern —
    temporal reasoning lives inside the synthesis page that owns the concept.

    Args:
        vault_path: Obsidian vault root
        category: Wiki category (concepts/methods/entities/syntheses)
        slug: Page slug (filename without .md)
        entry: The changelog text to append (one line, no leading bullet)
        date: Override the date prefix; defaults to today (YYYY-MM-DD)

    Returns the page path on success, None if the page doesn't exist.
    """
    path = _wiki_root(vault_path) / category / f"{slug}.md"
    if not path.exists():
        return None

    text = path.read_text(encoding="utf-8")
    meta, body = parse_frontmatter(text)

    date_prefix = date or datetime.now().strftime("%Y-%m-%d")
    new_line = f"- {date_prefix} — {entry.strip()}"

    lines = body.splitlines()
    try:
        heading_idx = lines.index(TIMELINE_HEADING)
    except ValueError:
        heading_idx = -1

    if heading_idx < 0:
        # No Timeline section yet — append to the end of the body
        if body and not body.endswith("\n"):
            body += "\n"
        body += f"\n{TIMELINE_HEADING}\n\n{new_line}\n"
    else:
        # Find the section's extent: from heading to next ## or EOF
        end_idx = len(lines)
        for i in range(heading_idx + 1, len(lines)):
            if lines[i].startswith("## "):
                end_idx = i
                break

        # Existing bullet lines in the section
        section_body = lines[heading_idx + 1:end_idx]
        bullets = [ln for ln in section_body if ln.strip().startswith("- ")]
        non_bullet_head = []
        for ln in section_body:
            if ln.strip().startswith("- "):
                break
            non_bullet_head.append(ln)

        # Drop exact duplicate if present
        bullets = [b for b in bullets if b.strip() != new_line.strip()]
        bullets.append(new_line)

        # Sort by leading YYYY-MM-DD date, newest first. Lines without a
        # parseable date prefix sink to the bottom.
        def _date_key(bullet: str) -> str:
            s = bullet.strip().lstrip("- ").strip()
            return s[:10] if len(s) >= 10 and s[4] == "-" and s[7] == "-" else "0000-00-00"
        bullets.sort(key=_date_key, reverse=True)

        if len(bullets) > TIMELINE_MAX_ENTRIES:
            bullets = bullets[:TIMELINE_MAX_ENTRIES]

        # Rebuild section
        new_section: list[str] = [TIMELINE_HEADING]
        # Preserve any intro text before the bullets (blank lines / prose)
        if non_bullet_head and non_bullet_head[0].strip():
            new_section.extend(non_bullet_head)
        else:
            new_section.append("")
        new_section.extend(bullets)
        new_section.append("")

        lines = lines[:heading_idx] + new_section + lines[end_idx:]
        body = "\n".join(lines)
        if not body.endswith("\n"):
            body += "\n"

    # Touch updated timestamp
    meta["updated"] = _now_str()
    # Validate wikilinks in the body (LLM-generated timeline entries may
    # invent links). Use first linked project for project-ref rewriting.
    from ai_secretary.vault.wikilinks import write_vault_md
    projects = meta.get("projects") or []
    project_ctx = projects[0] if projects else None
    write_vault_md(
        path, _frontmatter(meta) + body,
        project_name=project_ctx, vault_path=vault_path,
    )
    return path


def read_timeline(
    vault_path: Path,
    category: str,
    slug: str,
) -> list[str]:
    """Read the bullet entries of a wiki page's ``## Timeline`` section."""
    path = _wiki_root(vault_path) / category / f"{slug}.md"
    if not path.exists():
        return []
    _, body = parse_frontmatter(path.read_text(encoding="utf-8"))
    lines = body.splitlines()
    try:
        idx = lines.index(TIMELINE_HEADING)
    except ValueError:
        return []
    out: list[str] = []
    for ln in lines[idx + 1:]:
        if ln.startswith("## "):
            break
        if ln.strip().startswith("- "):
            out.append(ln.strip()[2:])
    return out


def write_wiki_page(
    vault_path: Path,
    category: str,
    slug: str,
    title: str,
    content: str,
    *,
    tags: list[str] | None = None,
    linked_papers: list[str] | None = None,
    linked_pages: list[str] | None = None,
    projects: list[str] | None = None,
    summary: str = "",
) -> Path:
    """Write or overwrite a wiki page with proper frontmatter."""
    ensure_wiki_structure(vault_path)
    path = _wiki_root(vault_path) / category / f"{slug}.md"

    # Preserve created date if page already exists
    created = _now_str()
    if path.exists():
        existing = path.read_text(encoding="utf-8")
        meta, _ = parse_frontmatter(existing)
        if meta.get("created"):
            created = meta["created"]

    meta = {
        "title": title,
        "type": f"wiki-{category.rstrip('s')}",
        "category": category,
        "created": created,
        "updated": _now_str(),
        "tags": tags or [],
        "linked_papers": linked_papers or [],
        "linked_pages": linked_pages or [],
        "projects": projects or [],
        "summary": summary,
    }
    text = _frontmatter(meta) + content
    # Validate wikilinks in the LLM-generated body before persisting.
    # Use the first linked project (if any) as context so project-name
    # references get rewritten to the canonical [[1. AI_Context|X]] form.
    from ai_secretary.vault.wikilinks import write_vault_md
    project_ctx = (projects or [None])[0]
    write_vault_md(path, text, project_name=project_ctx, vault_path=vault_path)
    return path


def delete_wiki_page(vault_path: Path, category: str, slug: str) -> bool:
    """Delete a wiki page. Returns True if it existed."""
    path = _wiki_root(vault_path) / category / f"{slug}.md"
    if path.exists():
        path.unlink()
        return True
    return False


def list_wiki_pages(
    vault_path: Path, category: str | None = None,
) -> list[dict]:
    """List all wiki pages, optionally filtered by category.

    Returns list of dicts with keys: title, category, slug, path, summary,
    updated, tags, linked_papers, projects.
    """
    root = _wiki_root(vault_path)
    if not root.exists():
        return []

    cats = [category] if category else list(CATEGORIES)
    pages = []
    for cat in cats:
        cat_dir = root / cat
        if not cat_dir.exists():
            continue
        for md_file in sorted(cat_dir.glob("*.md")):
            if md_file.name.startswith("_"):
                continue
            try:
                text = md_file.read_text(encoding="utf-8")
                meta, _ = parse_frontmatter(text)
                pages.append({
                    "title": meta.get("title", md_file.stem),
                    "category": cat,
                    "slug": md_file.stem,
                    "path": str(md_file),
                    "summary": meta.get("summary", ""),
                    "updated": meta.get("updated", ""),
                    "tags": meta.get("tags", []),
                    "linked_papers": meta.get("linked_papers", []),
                    "projects": meta.get("projects", []),
                })
            except OSError:
                continue
    return pages


def search_wiki_index(vault_path: Path, query: str) -> list[dict]:
    """Search wiki pages by matching query against title, summary, and tags.

    Returns matching pages sorted by relevance (title match > tag > summary).
    """
    query_lower = query.lower()
    query_words = set(query_lower.split())
    pages = list_wiki_pages(vault_path)
    scored = []
    for page in pages:
        score = 0
        title_lower = page["title"].lower()
        if query_lower in title_lower:
            score += 10
        elif query_words & set(title_lower.split()):
            score += 5
        for tag in page.get("tags", []):
            if query_lower in tag.lower():
                score += 3
        if query_lower in page.get("summary", "").lower():
            score += 2
        if score > 0:
            page["_score"] = score
            scored.append(page)
    scored.sort(key=lambda p: p["_score"], reverse=True)
    return scored


# ---------------------------------------------------------------------------
# Index management
# ---------------------------------------------------------------------------

def rebuild_index(vault_path: Path) -> Path:
    """Rebuild Wiki/index.md from all existing wiki pages."""
    ensure_wiki_structure(vault_path)
    pages = list_wiki_pages(vault_path)

    lines = ["# Wiki Index\n\n"]
    lines.append(f"_Auto-generated on {_now_str()}. {len(pages)} pages total._\n\n")

    for cat in CATEGORIES:
        cat_pages = [p for p in pages if p["category"] == cat]
        if not cat_pages:
            continue
        lines.append(f"## {cat.title()}\n\n")
        for p in sorted(cat_pages, key=lambda x: x["title"]):
            summary = f" — {p['summary']}" if p.get("summary") else ""
            projects = ""
            if p.get("projects"):
                projects = f" ({', '.join(p['projects'])})"
            lines.append(f"- [[{p['slug']}|{p['title']}]]{summary}{projects}\n")
        lines.append("\n")

    index_path = _wiki_root(vault_path) / INDEX_FILE
    index_path.write_text("".join(lines), encoding="utf-8")
    return index_path


# ---------------------------------------------------------------------------
# Connection persistence
# ---------------------------------------------------------------------------

def persist_connections(
    vault_path: Path,
    connections: list[ConnectionResult],
    project_name: str,
) -> Path:
    """Append discovered connections to Wiki/connections.md.

    Does not duplicate entries that already exist (matched by source+target).
    """
    ensure_wiki_structure(vault_path)
    conn_path = _wiki_root(vault_path) / CONNECTIONS_FILE

    # Load existing connections to avoid duplicates
    existing_pairs: set[tuple[str, str]] = set()
    existing_content = ""
    if conn_path.exists():
        raw = conn_path.read_text(encoding="utf-8")
        _, existing_content = parse_frontmatter(raw)
        # Parse existing source→target pairs
        for line in existing_content.splitlines():
            m = re.match(r"- \*\*(.+?)\*\* → \*\*(.+?)\*\*", line)
            if m:
                existing_pairs.add((m.group(1).strip(), m.group(2).strip()))

    new_entries = []
    for conn in connections:
        pair = (conn.source.strip(), conn.target.strip())
        if pair in existing_pairs:
            continue
        existing_pairs.add(pair)
        conf = f"{conn.confidence:.0%}" if conn.confidence else ""
        ctype = f" [{conn.connection_type}]" if conn.connection_type else ""
        new_entries.append(
            f"- **{conn.source}** → **{conn.target}**{ctype} {conf}\n"
            f"  {conn.description} _(from {project_name}, {_now_str()})_\n"
        )

    if not new_entries:
        return conn_path

    # Build file
    meta = {
        "type": "wiki-connections",
        "updated": _now_str(),
        "total": len(existing_pairs),
    }
    if conn_path.exists() and existing_content:
        # Append to existing body
        body = existing_content.rstrip("\n") + "\n\n" + "\n".join(new_entries)
    else:
        body = "# Cross-Paper Connections\n\n" + "\n".join(new_entries)

    # Validate wikilinks in the connection descriptions — the LLM-generated
    # "source → target" lines often reference papers/concepts by name.
    from ai_secretary.vault.wikilinks import write_vault_md
    write_vault_md(
        conn_path, _frontmatter(meta) + body,
        project_name=project_name, vault_path=vault_path,
    )
    return conn_path


def read_connections(vault_path: Path) -> list[dict]:
    """Read all persisted connections from Wiki/connections.md.

    Returns list of dicts with keys: source, target, type, confidence,
    description, project, date.
    """
    conn_path = _wiki_root(vault_path) / CONNECTIONS_FILE
    if not conn_path.exists():
        return []

    text = conn_path.read_text(encoding="utf-8")
    _, body = parse_frontmatter(text)

    connections = []
    for line in body.splitlines():
        m = re.match(
            r"- \*\*(.+?)\*\* → \*\*(.+?)\*\*"
            r"(?:\s*\[(.+?)\])?"
            r"(?:\s*(\d+%))?"
            r"$",
            line,
        )
        if m:
            connections.append({
                "source": m.group(1),
                "target": m.group(2),
                "type": m.group(3) or "",
                "confidence": m.group(4) or "",
            })
    return connections


# ---------------------------------------------------------------------------
# Wiki context for AI_Context generation
# ---------------------------------------------------------------------------

def get_wiki_context(vault_path: Path, project_name: str) -> str:
    """Build a concise wiki digest for a project to enrich AI_Context.

    Returns a text block summarizing relevant wiki pages — concept pages
    that reference this project's papers, cross-project connections, etc.
    """
    pages = list_wiki_pages(vault_path)
    if not pages:
        return ""

    relevant = []
    for page in pages:
        # Pages that explicitly list this project
        if project_name in page.get("projects", []):
            relevant.append(page)
            continue
        # Pages whose tags overlap with project name words
        proj_words = set(project_name.lower().replace("_", " ").split())
        tag_words = {t.lower() for t in page.get("tags", [])}
        if proj_words & tag_words:
            relevant.append(page)

    if not relevant:
        return ""

    lines = ["### Wiki Knowledge (cross-project synthesis)\n"]
    for page in relevant[:10]:
        summary = page.get("summary", "")
        papers = page.get("linked_papers", [])
        paper_str = f" (papers: {', '.join(papers[:5])})" if papers else ""
        lines.append(f"- **{page['title']}** [{page['category']}]: {summary}{paper_str}")

    # Also include recent connections for this project
    conn_path = _wiki_root(vault_path) / CONNECTIONS_FILE
    if conn_path.exists():
        try:
            raw = conn_path.read_text(encoding="utf-8")
            project_conns = [
                line for line in raw.splitlines()
                if project_name in line and line.startswith("- **")
            ]
            if project_conns:
                lines.append("\n**Recent connections:**")
                for c in project_conns[:5]:
                    lines.append(c)
        except OSError:
            pass

    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Lint — wiki health checks
# ---------------------------------------------------------------------------

def lint_wiki(vault_path: Path) -> dict:
    """Run health checks on the Wiki and return a structured report.

    Checks:
      - orphan_pages: wiki pages with no inbound [[wikilinks]] from other pages
      - missing_pages: concepts referenced in wikilinks but with no wiki page
      - stale_pages: pages not updated in > 30 days
      - broken_links: wikilinks in wiki pages that don't resolve to any file
      - empty_pages: pages with less than 100 chars of body
      - unlinked_papers: papers mentioned in connections but not on any wiki page

    Returns dict with lists under each check key plus a 'summary' string.
    """
    root = _wiki_root(vault_path)
    if not root.exists():
        return {"summary": "Wiki directory does not exist.", "issues": []}

    pages = list_wiki_pages(vault_path)
    slug_set = {p["slug"] for p in pages}
    title_set = {p["title"].lower() for p in pages}

    # Build inbound link counts
    inbound: dict[str, int] = {p["slug"]: 0 for p in pages}
    outbound_missing: list[dict] = []

    all_referenced_slugs: set[str] = set()
    for page in pages:
        page_path = Path(page["path"])
        try:
            text = page_path.read_text(encoding="utf-8")
        except OSError:
            continue
        links = extract_wikilinks(text)
        for link in links:
            link_slug = _slugify(link)
            all_referenced_slugs.add(link_slug)
            if link_slug in inbound:
                inbound[link_slug] += 1
            elif link.lower() not in title_set:
                # Not a wiki page and not matching any title
                outbound_missing.append({
                    "from": page["title"],
                    "missing_link": link,
                })

    # Orphan pages (no inbound links from other wiki pages)
    orphans = [
        {"title": p["title"], "category": p["category"], "slug": p["slug"]}
        for p in pages if inbound.get(p["slug"], 0) == 0
    ]

    # Missing pages (referenced but don't exist)
    missing = []
    seen_missing: set[str] = set()
    for item in outbound_missing:
        link = item["missing_link"]
        if link not in seen_missing:
            seen_missing.add(link)
            missing.append(item)

    # Stale pages (not updated in 30+ days)
    stale = []
    now = datetime.now()
    for page in pages:
        updated_str = page.get("updated", "")
        if not updated_str:
            continue
        try:
            updated = datetime.strptime(updated_str, "%Y-%m-%d %H:%M")
            days = (now - updated).days
            if days > 30:
                stale.append({
                    "title": page["title"],
                    "category": page["category"],
                    "days_stale": days,
                })
        except ValueError:
            continue

    # Empty pages
    empty = []
    for page in pages:
        try:
            text = Path(page["path"]).read_text(encoding="utf-8")
            _, body = parse_frontmatter(text)
            if len(body.strip()) < 100:
                empty.append({
                    "title": page["title"],
                    "category": page["category"],
                })
        except OSError:
            continue

    # Build summary
    issues = []
    if orphans:
        issues.append(f"{len(orphans)} orphan pages (no inbound links)")
    if missing:
        issues.append(f"{len(missing)} missing pages (referenced but not created)")
    if stale:
        issues.append(f"{len(stale)} stale pages (>30 days old)")
    if empty:
        issues.append(f"{len(empty)} empty/stub pages")

    summary = (
        f"Wiki health: {len(pages)} pages, "
        + (", ".join(issues) if issues else "all healthy")
        + f". Checked {_now_str()}"
    )

    return {
        "summary": summary,
        "total_pages": len(pages),
        "orphan_pages": orphans,
        "missing_pages": missing,
        "stale_pages": stale,
        "empty_pages": empty,
        "broken_links": outbound_missing,
        "issues": issues,
    }


def write_health_report(vault_path: Path, report: dict) -> Path:
    """Write lint results to Wiki/_health_report.md (overwritten each run)."""
    ensure_wiki_structure(vault_path)
    root = _wiki_root(vault_path)
    path = root / HEALTH_REPORT_FILE

    lines = [f"# Wiki Health Report\n\n"]
    lines.append(f"_{report['summary']}_\n\n")

    if report.get("orphan_pages"):
        lines.append("## Orphan Pages\n\n")
        lines.append("Pages with no inbound links — consider linking them or removing.\n\n")
        for o in report["orphan_pages"]:
            lines.append(f"- [[{o['slug']}|{o['title']}]] ({o['category']})\n")
        lines.append("\n")

    if report.get("missing_pages"):
        lines.append("## Missing Pages\n\n")
        lines.append("Referenced in wikilinks but no page exists yet.\n\n")
        for m in report["missing_pages"]:
            lines.append(f"- `{m['missing_link']}` (referenced from {m['from']})\n")
        lines.append("\n")

    if report.get("stale_pages"):
        lines.append("## Stale Pages\n\n")
        lines.append("Not updated in 30+ days.\n\n")
        for s in report["stale_pages"]:
            lines.append(f"- [[{s.get('slug', _slugify(s['title']))}|{s['title']}]] — {s['days_stale']} days\n")
        lines.append("\n")

    if report.get("empty_pages"):
        lines.append("## Empty/Stub Pages\n\n")
        for e in report["empty_pages"]:
            lines.append(f"- {e['title']} ({e['category']})\n")
        lines.append("\n")

    if not report.get("issues"):
        lines.append("All checks passed — wiki is healthy.\n")

    path.write_text("".join(lines), encoding="utf-8")
    return path


def append_lint_log(vault_path: Path, summary: str) -> Path:
    """Append a lint run entry to Wiki/_lint_log.md."""
    ensure_wiki_structure(vault_path)
    path = _wiki_root(vault_path) / LINT_LOG_FILE

    entry = f"\n## [{_now_str()}] lint\n\n{summary}\n\n---\n"

    if path.exists():
        existing = path.read_text(encoding="utf-8")
        path.write_text(existing + entry, encoding="utf-8")
    else:
        header = "# Wiki Lint Log\n\nChronological record of lint runs.\n\n---\n"
        path.write_text(header + entry, encoding="utf-8")
    return path


def run_full_lint(vault_path: Path) -> dict:
    """Run lint, write health report, append to lint log. Returns report."""
    report = lint_wiki(vault_path)
    write_health_report(vault_path, report)
    append_lint_log(vault_path, report["summary"])
    rebuild_index(vault_path)
    return report


def find_fresh_annotations(
    vault_path: Path, days: int = 2,
) -> list[dict]:
    """List Annotation files modified in the last N days that may need wiki updates.

    Returns newest first. Each entry: path, title, rel_path, mtime (ISO),
    topic (folder after Annotations/ — e.g. "Pose Estimation/Dataset").

    The caller (Namoo) decides whether each warrants a wiki page edit —
    the signal here is just "new material since the last wiki refresh."
    """
    annotations_root = vault_path / "Annotations"
    if not annotations_root.exists():
        return []

    cutoff = datetime.now() - timedelta(days=days)
    results: list[dict] = []
    for md_file in annotations_root.rglob("*.md"):
        if md_file.name.startswith("_"):
            continue
        try:
            mtime = datetime.fromtimestamp(md_file.stat().st_mtime)
        except OSError:
            continue
        if mtime < cutoff:
            continue
        rel = md_file.relative_to(annotations_root)
        topic = str(rel.parent) if rel.parent != Path(".") else ""
        results.append({
            "path": str(md_file),
            "rel_path": str(rel),
            "title": md_file.stem,
            "topic": topic,
            "mtime": mtime.strftime("%Y-%m-%d %H:%M"),
        })
    results.sort(key=lambda e: e["mtime"], reverse=True)
    return results


# ---------------------------------------------------------------------------
# Wiki generation — scan vault, extract topics, synthesize pages
# ---------------------------------------------------------------------------

# Folders to skip when scanning the vault
_SKIP_DIRS = {
    ".obsidian", ".trash", ".git", ".env", "node_modules",
    "Wiki",  # don't read our own output
}

_STATE_FILE = ".wiki_state.json"

EXTRACT_PROMPT = """\
You are analyzing a batch of research vault files to identify key knowledge topics.

Extract the most important CONCEPTS, METHODS, and ENTITIES from the content below.
- CONCEPTS: theoretical ideas, paradigms, problem formulations (e.g. "Classifier-Free Guidance", "Motion Manifold")
- METHODS: specific algorithms, architectures, techniques (e.g. "Score Matching", "Denoising Diffusion", "NeRF")
- ENTITIES: datasets, benchmarks, body models, tools (e.g. "HumanML3D", "SMPL", "KIT-ML")

IMPORTANT RULES:
- Use CANONICAL names: "SMPL" not "SMPL body model" or "SMPL / SMPL-X". Group variants under one name.
- Group related items: "SMPL" covers SMPL, SMPL-X, SMPL+H. "Diffusion Models" covers DDPM, DDIM, score-based.
- Use Title Case for names: "Flow Matching" not "flow matching"
- Skip trivial/generic topics: "Deep Learning", "Neural Network", "Machine Learning", "Optimization"
- Focus on topics that appear across MULTIPLE sources

FORMAT — output a valid JSON array (NO markdown fences, NO commentary):
[
  {{
    "name": "Topic Name",
    "category": "concept",
    "description": "Brief description from the source material",
    "sources": ["file1.md", "Paper Title"],
    "related": ["Other Topic"],
    "tags": ["tag1", "tag2"]
  }}
]

Aim for 10-25 high-quality, deduplicated topics per batch.

VAULT CONTENT:
{content}
"""

MERGE_PROMPT = """\
You are deduplicating and organizing a list of topics extracted from a research vault.

The topics below were extracted in batches and contain duplicates, near-duplicates,
and poorly grouped items. Your job:

1. MERGE duplicates and near-duplicates into a single canonical entry:
   - "Energy-Based Models (EBMs)" + "Energy-Based Models (EBM)" → "Energy-Based Models"
   - "SMPL Body Model" + "SMPL-X" + "SMPL / SMPL-X" → "SMPL" (entity)
   - "Diffusion Models" + "Diffusion Models for Motion" → "Diffusion Models" (method)
   When merging, combine their sources and related lists.

2. CATEGORIZE correctly:
   - concepts: theoretical ideas, paradigms, problem formulations
   - methods: algorithms, architectures, specific techniques
   - entities: datasets, benchmarks, body models, tools, software

3. REMOVE topics that are:
   - Too generic ("Generative Model", "Pose Estimation" without specifics)
   - Too narrow (only 1 source and not a key concept)

4. ENSURE canonical naming:
   - Title Case: "Score Matching" not "score matching"
   - No parenthetical variants: "Flow Matching" not "Flow Matching (FM)"
   - Concise: "VAE" not "Variational Autoencoders (VAEs)"

Output a valid JSON array with the merged topics. Include ALL fields.
Each entry must have: name, category, description, sources (merged), related (merged), tags.

RAW TOPICS:
{topics_json}
"""

SYNTHESIZE_PROMPT = """\
You are writing a wiki page for a PhD researcher's Obsidian knowledge vault.

Topic: {topic_name}
Category: {category}
Related wiki pages that exist: {existing_pages}
Related topics: {related}

EXTRACTED INFORMATION FROM VAULT:
{extracted_info}

RELEVANT SOURCE EXCERPTS:
{source_excerpts}

Write a comprehensive wiki page in Obsidian markdown. Follow these rules:
- Start with a clear 2-3 sentence definition/overview
- Use ## sections as appropriate: Overview, Key Ideas, Methods/Approaches, Related Work, Connections, Open Questions
- Reference specific papers using [[wikilinks]] ONLY when you see the exact filename in the source excerpts
- Link to related wiki pages using [[slug|Display Name]] — ONLY use slugs from the "existing pages" list above
- Use $inline$ LaTeX for mathematical notation when it aids clarity
- Be specific and technical — this is for a PhD researcher, not a general audience
- Keep it concise (~300-500 words) — this is a wiki page, not a survey paper
- Omit sections that have no content rather than leaving them empty
- Do NOT invent wikilinks to pages that don't exist

Output ONLY the page content (no frontmatter — that's added automatically).
"""


class WikiState:
    """Track which vault files have been processed for wiki generation."""

    def __init__(self, vault_path: Path):
        self._path = _wiki_root(vault_path) / _STATE_FILE
        self._state = self._load()

    def _load(self) -> dict:
        if self._path.exists():
            try:
                return json.loads(self._path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                pass
        return {
            "last_generation": None,
            "processed_files": {},  # path -> mtime
            "extracted_topics": [],  # topic names
        }

    def save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(
            json.dumps(self._state, indent=2, default=str),
            encoding="utf-8",
        )

    @property
    def last_generation(self) -> str | None:
        return self._state.get("last_generation")

    def get_changed_files(self, all_files: dict[str, float]) -> dict[str, float]:
        """Return files that are new or modified since last processing.

        Args:
            all_files: dict of {relative_path: mtime_timestamp}

        Returns:
            dict of changed files (new or mtime > stored mtime).
        """
        processed = self._state.get("processed_files", {})
        changed = {}
        for path, mtime in all_files.items():
            stored_mtime = processed.get(path)
            if stored_mtime is None or mtime > stored_mtime:
                changed[path] = mtime
        return changed

    def mark_processed(self, files: dict[str, float]) -> None:
        """Mark files as processed with their current mtime."""
        self._state.setdefault("processed_files", {}).update(files)
        self._state["last_generation"] = _now_str()

    def record_topics(self, topics: list[str]) -> None:
        """Record extracted topic names."""
        existing = set(self._state.get("extracted_topics", []))
        existing.update(topics)
        self._state["extracted_topics"] = sorted(existing)


def scan_vault_files(vault_path: Path) -> dict[str, float]:
    """Scan all .md files in the vault, returning {relative_path: mtime}.

    Skips hidden dirs, Wiki dir itself, and non-md files.
    """
    files = {}
    for md_file in vault_path.rglob("*.md"):
        # Check if any parent dir should be skipped
        rel = md_file.relative_to(vault_path)
        parts = rel.parts
        if any(p in _SKIP_DIRS or p.startswith(".") for p in parts):
            continue
        try:
            mtime = md_file.stat().st_mtime
            files[str(rel)] = mtime
        except OSError:
            continue
    return files


def _read_file_content(vault_path: Path, rel_path: str, max_chars: int = 3000) -> str:
    """Read a vault file, strip frontmatter, truncate to max_chars."""
    path = vault_path / rel_path
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        return ""
    _, body = parse_frontmatter(raw)
    body = body.strip()
    if len(body) > max_chars:
        body = body[:max_chars] + "\n...(truncated)"
    return body


def _batch_files(
    files: dict[str, float], batch_size: int = 20,
) -> list[list[str]]:
    """Split file paths into batches."""
    paths = sorted(files.keys())
    return [paths[i:i + batch_size] for i in range(0, len(paths), batch_size)]


def _parse_extraction(text: str) -> list[dict]:
    """Parse Gemma 4 extraction output (JSON array)."""
    # Try to find JSON array in the response
    text = text.strip()
    # Strip markdown code fences if present
    if text.startswith("```"):
        lines = text.splitlines()
        text = "\n".join(
            line for line in lines
            if not line.strip().startswith("```")
        )
    try:
        topics = json.loads(text)
        if isinstance(topics, list):
            return topics
    except json.JSONDecodeError:
        pass
    # Try to find JSON array within text
    match = re.search(r"\[[\s\S]*\]", text)
    if match:
        try:
            return json.loads(match.group())
        except json.JSONDecodeError:
            pass
    logger.warning("Failed to parse extraction output as JSON")
    return []


def _call_claude_cli(prompt: str, system: str = "", timeout: int = 120) -> str:
    """Call Claude CLI in one-shot mode and return the text response."""
    claude_bin = shutil.which("claude")
    if not claude_bin:
        # Try known paths
        for p in [
            Path.home() / ".local" / "bin" / "claude",
            Path("/usr/local/bin/claude"),
        ]:
            if p.is_file() and p.stat().st_mode & 0o111:
                claude_bin = str(p)
                break
    if not claude_bin:
        raise RuntimeError("Claude CLI not found in PATH")

    cmd = [claude_bin, "-p", prompt, "--output-format", "json"]

    system_path = None
    if system:
        tmp = tempfile.NamedTemporaryFile(
            mode="w", suffix=".md", prefix="wiki-synth-",
            delete=False, encoding="utf-8",
        )
        tmp.write(system)
        tmp.close()
        system_path = Path(tmp.name)
        cmd += ["--system-prompt-file", str(system_path)]

    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout,
        )
        text = result.stdout.strip()
        if not text:
            return result.stderr.strip() or "(no response)"
        try:
            data = json.loads(text)
            if isinstance(data, list):
                # Verbose JSON array
                for item in data:
                    if item.get("type") == "result":
                        return item.get("result", "")
                # Fall back to assistant text blocks
                parts = []
                for item in data:
                    if item.get("type") == "assistant":
                        for block in item.get("message", {}).get("content", []):
                            if block.get("type") == "text":
                                parts.append(block["text"])
                return "\n\n".join(parts)
            return data.get("result", text)
        except (json.JSONDecodeError, TypeError):
            return text
    finally:
        if system_path:
            system_path.unlink(missing_ok=True)


def _merge_topics(
    accumulated: dict[str, dict], new_topics: list[dict],
) -> None:
    """Merge newly extracted topics into accumulated dict (by name)."""
    for topic in new_topics:
        name = topic.get("name", "").strip()
        if not name:
            continue
        key = name.lower()
        if key in accumulated:
            # Merge sources and related
            existing = accumulated[key]
            existing_sources = set(existing.get("sources", []))
            existing_sources.update(topic.get("sources", []))
            existing["sources"] = sorted(existing_sources)
            existing_related = set(existing.get("related", []))
            existing_related.update(topic.get("related", []))
            existing["related"] = sorted(existing_related)
            existing_tags = set(existing.get("tags", []))
            existing_tags.update(topic.get("tags", []))
            existing["tags"] = sorted(existing_tags)
            # Keep the longer description
            if len(topic.get("description", "")) > len(existing.get("description", "")):
                existing["description"] = topic["description"]
        else:
            accumulated[key] = {
                "name": name,
                "category": topic.get("category", "concept"),
                "description": topic.get("description", ""),
                "sources": topic.get("sources", []),
                "related": topic.get("related", []),
                "tags": topic.get("tags", []),
            }


def generate_wiki(
    vault_path: Path,
    router=None,
    *,
    force: bool = False,
    max_topics: int = 50,
    extract_model: str = "claude",
    progress_callback=None,
) -> dict:
    """Generate or update wiki pages from vault content.

    Three-phase pipeline:
      Phase 1 (Extract): Scan vault → batch files → extract topics
      Phase 2 (Merge): Deduplicate, group, and clean the topic taxonomy
      Phase 3 (Synthesize): Write a wiki page for each topic

    Args:
        vault_path: Path to Obsidian vault root.
        router: LLMRouter instance (for Gemma 4 extraction). Only used when
                extract_model="gemma".
        force: If True, process all files regardless of state.
        max_topics: Maximum number of topics to synthesize pages for.
        extract_model: "claude" (high quality, uses Claude CLI for all phases)
                       or "gemma" (faster, uses Gemma 4 for extraction only).
                       Default "claude" for initial generation.
        progress_callback: Optional callable(stage, detail) for progress updates.

    Returns:
        dict with keys: files_scanned, files_processed, topics_extracted,
        pages_created, pages_updated.
    """
    ensure_wiki_structure(vault_path)
    state = WikiState(vault_path)

    def _progress(stage: str, detail: str = "") -> None:
        if progress_callback:
            progress_callback(stage, detail)
        logger.info("wiki generate: %s %s", stage, detail)

    # --- Phase 0: Scan vault ---
    _progress("scan", "scanning vault files...")
    all_files = scan_vault_files(vault_path)
    _progress("scan", f"found {len(all_files)} .md files")

    if force:
        changed_files = all_files
    else:
        changed_files = state.get_changed_files(all_files)

    if not changed_files:
        _progress("done", "no changed files — wiki is up to date")
        return {
            "files_scanned": len(all_files),
            "files_processed": 0,
            "topics_extracted": 0,
            "pages_created": 0,
            "pages_updated": 0,
        }

    _progress("extract", f"processing {len(changed_files)} changed files...")

    # --- Phase 1: Extract topics (parallel for Claude, sequential for Gemma) ---
    batch_size = 80 if extract_model == "claude" else 40
    max_chars = 800 if extract_model == "claude" else 1200
    batches = _batch_files(changed_files, batch_size=batch_size)
    accumulated_topics: dict[str, dict] = {}

    def _extract_batch(batch_idx: int, batch: list[str]) -> list[dict]:
        """Extract topics from a single batch. Thread-safe."""
        content_parts = []
        for rel_path in batch:
            body = _read_file_content(vault_path, rel_path, max_chars=max_chars)
            if body and len(body) > 50:
                content_parts.append(f"--- SOURCE: {rel_path} ---\n{body}")
        if not content_parts:
            return []

        content_block = "\n\n".join(content_parts)
        if len(content_block) > 80000:
            content_block = content_block[:80000] + "\n...(truncated)"

        prompt = EXTRACT_PROMPT.format(content=content_block)

        if extract_model == "claude":
            raw_text = _call_claude_cli(
                prompt=prompt,
                system="Extract research topics as a JSON array. Output ONLY valid JSON, no commentary.",
                timeout=300,
            )
        else:
            from ai_secretary.llm.ollama_client import OllamaClient
            _ollama = OllamaClient(model="gemma4:26b")
            response = _ollama.generate(
                prompt=prompt, temperature=0.2, max_tokens=8192, think=False,
            )
            raw_text = response.content

        return _parse_extraction(raw_text)

    # Parallel extraction for Claude (API calls), sequential for Gemma (local GPU)
    max_workers = 5 if extract_model == "claude" else 1
    _progress("extract", f"{len(batches)} batches, {max_workers} parallel workers")

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(_extract_batch, i, batch): i
            for i, batch in enumerate(batches)
        }
        for future in as_completed(futures):
            batch_idx = futures[future]
            try:
                topics = future.result()
                _merge_topics(accumulated_topics, topics)
                _progress("extract", f"  batch {batch_idx + 1}/{len(batches)} → {len(topics)} topics")
            except Exception as e:
                logger.warning("Extraction failed for batch %d: %s", batch_idx + 1, e)
                continue

    if not accumulated_topics:
        _progress("done", "no topics extracted")
        state.mark_processed(changed_files)
        state.save()
        return {
            "files_scanned": len(all_files),
            "files_processed": len(changed_files),
            "topics_extracted": 0,
            "pages_created": 0,
            "pages_updated": 0,
        }

    _progress("extract", f"total: {len(accumulated_topics)} raw topics")

    # --- Phase 2: Merge / deduplicate via Claude CLI ---
    _progress("merge", "deduplicating and grouping topics via Claude CLI...")

    raw_topics_list = sorted(
        accumulated_topics.values(),
        key=lambda t: len(t.get("sources", [])),
        reverse=True,
    )
    # Send top topics to merge (keep it under context limit)
    topics_for_merge = raw_topics_list[:150]
    topics_json = json.dumps(topics_for_merge, indent=1)

    try:
        merge_result = _call_claude_cli(
            prompt=MERGE_PROMPT.format(topics_json=topics_json),
            system="Deduplicate and organize research topics. Output ONLY a valid JSON array.",
            timeout=300,
        )
        merged_topics = _parse_extraction(merge_result)
        if not merged_topics:
            logger.warning("Merge step returned no topics, using raw topics")
            merged_topics = topics_for_merge
        _progress("merge", f"merged to {len(merged_topics)} clean topics")
    except Exception as e:
        logger.warning("Merge step failed (%s), using raw topics", e)
        merged_topics = topics_for_merge

    # --- Phase 3: Synthesize wiki pages via Claude CLI (parallel) ---
    ranked = sorted(
        merged_topics,
        key=lambda t: len(t.get("sources", [])),
        reverse=True,
    )[:max_topics]

    # Pre-compute all slugs so synthesis prompts can reference existing pages
    all_planned_slugs = []
    for topic in ranked:
        name = topic.get("name", "").strip()
        if name:
            all_planned_slugs.append(_slugify(name))
    existing_pages_str = ", ".join(all_planned_slugs) or "(none)"

    pages_created = 0
    pages_updated = 0

    def _synthesize_topic(j: int, topic: dict) -> tuple[bool, bool]:
        """Synthesize one wiki page. Returns (success, is_update)."""
        name = topic.get("name", "").strip()
        if not name:
            return False, False
        category = topic.get("category", "concept")
        cat_dir = {
            "concept": "concepts",
            "method": "methods",
            "entity": "entities",
        }.get(category, "concepts")
        slug = _slugify(name)

        existing = read_wiki_page(vault_path, cat_dir, slug)
        is_update = existing is not None

        source_excerpts = []
        for source in topic.get("sources", [])[:8]:
            body = _read_file_content(vault_path, source, max_chars=1500)
            if body:
                source_excerpts.append(f"--- {source} ---\n{body}")

        related = ", ".join(topic.get("related", [])[:10]) or "(none identified)"
        excerpts_text = (
            "\n\n".join(source_excerpts) if source_excerpts
            else "(no source excerpts available)"
        )

        prompt = SYNTHESIZE_PROMPT.format(
            topic_name=name,
            category=category,
            existing_pages=existing_pages_str,
            related=related,
            extracted_info=topic.get("description", ""),
            source_excerpts=excerpts_text,
        )

        content = _call_claude_cli(
            prompt=prompt,
            system="You are writing wiki pages for a PhD researcher's Obsidian vault. "
                   "Output ONLY the page content in markdown. No frontmatter, no code fences.",
            timeout=180,
        )

        if not content or len(content.strip()) < 50:
            return False, False

        write_wiki_page(
            vault_path=vault_path,
            category=cat_dir,
            slug=slug,
            title=name,
            content=content,
            tags=topic.get("tags", []),
            linked_papers=topic.get("sources", []),
            linked_pages=[_slugify(r) for r in topic.get("related", [])],
            projects=[],
            summary=topic.get("description", "")[:200],
        )
        return True, is_update

    _progress("synthesize", f"{len(ranked)} topics, 5 parallel workers")

    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = {
            executor.submit(_synthesize_topic, j, topic): (j, topic)
            for j, topic in enumerate(ranked)
        }
        for future in as_completed(futures):
            j, topic = futures[future]
            try:
                success, is_update = future.result()
                if success:
                    if is_update:
                        pages_updated += 1
                    else:
                        pages_created += 1
                    _progress("synthesize", f"  [{pages_created + pages_updated}/{len(ranked)}] {topic.get('name', '')}")
            except Exception as e:
                logger.warning("Synthesis failed for '%s': %s", topic.get("name", "?"), e)

    # --- Finalize ---
    state.mark_processed(changed_files)
    state.record_topics([t.get("name", "") for t in ranked if t.get("name")])
    state.save()
    rebuild_index(vault_path)

    _progress("done", f"{pages_created} created, {pages_updated} updated")

    return {
        "files_scanned": len(all_files),
        "files_processed": len(changed_files),
        "topics_extracted": len(accumulated_topics),
        "topics_after_merge": len(merged_topics),
        "pages_created": pages_created,
        "pages_updated": pages_updated,
    }
