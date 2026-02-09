from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from ai_secretary.analysis.prompts import CONTEXT_SUMMARY_PROMPT
from ai_secretary.llm.router import LLMRouter
from ai_secretary.vault.models import Project
from ai_secretary.vault.writer import write_context_file


class ProjectContext:
    """Manages persistent AI context for a project."""

    def __init__(self, project: Project, context_filename: str = "AI_Context.md"):
        self.project = project
        self.context_filename = context_filename
        self._state_path = project.path / ".ai_secretary_state.json"
        self._state = self._load_state()

    def _load_state(self) -> dict:
        if self._state_path.exists():
            try:
                return json.loads(self._state_path.read_text())
            except (json.JSONDecodeError, OSError):
                pass
        return {
            "last_scan": None,
            "last_arxiv_search": None,
            "last_analysis": None,
            "searched_paper_ids": [],
            "file_hashes": {},
        }

    def _save_state(self) -> None:
        self._state_path.write_text(
            json.dumps(self._state, indent=2, default=str),
            encoding="utf-8",
        )

    @property
    def last_scan(self) -> datetime | None:
        ts = self._state.get("last_scan")
        if ts:
            return datetime.fromisoformat(ts)
        return None

    @property
    def last_arxiv_search(self) -> datetime | None:
        ts = self._state.get("last_arxiv_search")
        if ts:
            return datetime.fromisoformat(ts)
        return None

    def record_scan(self) -> None:
        self._state["last_scan"] = datetime.now().isoformat()
        self._save_state()

    def record_arxiv_search(self, paper_ids: list[str]) -> None:
        self._state["last_arxiv_search"] = datetime.now().isoformat()
        existing = set(self._state.get("searched_paper_ids", []))
        existing.update(paper_ids)
        self._state["searched_paper_ids"] = list(existing)
        self._save_state()

    def record_analysis(self) -> None:
        self._state["last_analysis"] = datetime.now().isoformat()
        self._save_state()

    def get_searched_paper_ids(self) -> set[str]:
        return set(self._state.get("searched_paper_ids", []))

    def has_changes_since_last_scan(self) -> bool:
        """Check if project files changed since last scan."""
        last = self.last_scan
        if last is None:
            return True
        for md_file in self.project.path.rglob("*.md"):
            if md_file.name.startswith("."):
                continue
            try:
                mtime = datetime.fromtimestamp(md_file.stat().st_mtime)
                if mtime > last:
                    return True
            except OSError:
                continue
        return False

    def generate_summary(self, router: LLMRouter) -> str:
        """Generate AI context summary for the project."""
        # Priority files: include in full
        priority_names = {"Idea.md", "Ideas.md", "Progression.md"}
        priority_content = ""
        other_content = ""
        other_budget = 15000

        for name, content in self.project.raw_content.items():
            # Check if filename (last part of path) is a priority file
            fname = name.rsplit("/", 1)[-1] if "/" in name else name
            if fname in priority_names:
                priority_content += f"\n### {name} [PRIORITY — FULL CONTENT]\n{content}\n"
            else:
                truncated = content[:1500]
                entry = f"\n### {name}\n{truncated}\n"
                if len(other_content) + len(entry) <= other_budget:
                    other_content += entry

        file_contents = priority_content + other_content

        prompt = CONTEXT_SUMMARY_PROMPT.format(
            project_name=self.project.name,
            file_contents=file_contents,
        )
        response = router.generate(
            prompt=prompt,
            role="thinker",
            max_tokens=4096,
        )
        return response.content

    def update_context_file(self, router: LLMRouter) -> Path:
        """Regenerate and write the AI context file."""
        summary = self.generate_summary(router)
        path = write_context_file(
            project_path=self.project.path,
            project_name=self.project.name,
            summary=summary,
            filename=self.context_filename,
        )
        self.record_scan()
        return path

    def get_context_for_prompt(self) -> str:
        """Get existing context to include in prompts."""
        ctx_path = self.project.path / self.context_filename
        if ctx_path.exists():
            try:
                return ctx_path.read_text(encoding="utf-8")
            except OSError:
                pass
        parts = [f"Project: {self.project.name}"]
        if self.project.keywords:
            parts.append(f"Keywords: {', '.join(self.project.keywords[:15])}")
        if self.project.ideas:
            parts.append(f"Ideas: {'; '.join(self.project.ideas[:5])}")
        return "\n".join(parts)


def update_global_context(
    vault_path: Path,
    projects: list[Project],
    router: LLMRouter,
    filename: str = "AI_Context_Global.md",
) -> Path:
    """Write global cross-project context file at vault root."""
    parts = []
    for proj in projects:
        parts.append(
            f"## {proj.name}\n"
            f"- Keywords: {', '.join(proj.keywords[:10])}\n"
            f"- Ideas: {len(proj.ideas)}\n"
            f"- References: {len(proj.referenced_papers)}\n"
        )

    summary = "\n".join(parts)
    output_path = vault_path / filename
    from ai_secretary.vault.writer import _frontmatter
    meta = {
        "type": "ai-context-global",
        "last_updated": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "projects": [p.name for p in projects],
        "tags": ["ai-generated", "context"],
    }
    content = (
        _frontmatter(meta)
        + "# Global Research Context\n\n"
        + summary
    )
    output_path.write_text(content, encoding="utf-8")
    return output_path
