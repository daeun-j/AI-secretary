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

    def __init__(self, project: Project, context_filename: str = "1. AI_Context.md"):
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

    @staticmethod
    def _extract_phase(project_path: Path, tracker_file: str) -> str:
        """Extract the phase property from the tracker's YAML frontmatter."""
        import yaml as _yaml

        tracker_path = project_path / tracker_file
        if not tracker_path.exists():
            return "Unknown"
        try:
            content = tracker_path.read_text(encoding="utf-8")
        except OSError:
            return "Unknown"
        if not content.startswith("---"):
            return "Unknown"
        end = content.find("---", 3)
        if end == -1:
            return "Unknown"
        try:
            meta = _yaml.safe_load(content[3:end])
            return meta.get("phase", "Unknown") if isinstance(meta, dict) else "Unknown"
        except Exception:
            return "Unknown"

    def generate_summary(
        self,
        router: LLMRouter,
        tracker_file: str = "2. Project Tracker.md",
        vault_path: Path | None = None,
        reference_file: str = "3. Reference.md",
    ) -> tuple[str, str]:
        """Generate AI context summary for the project.

        Reads these files:
          1. Idea files (full content, no truncation)
          2. Project Tracker (full content + [[wikilinks]] resolved)
          3. Reference.md (full content, no wikilink resolution)
          4. Wiki synthesis (cross-project concept summaries, if Wiki exists)

        Returns (summary_text, phase).
        """
        from ai_secretary.analysis.idea_analyzer import _read_project_tracker

        # Extract phase from tracker frontmatter
        phase = self._extract_phase(self.project.path, tracker_file)

        file_contents = ""

        # --- 1. Idea files (full content) ---
        for name, content in self.project.raw_content.items():
            fname = name.rsplit("/", 1)[-1] if "/" in name else name
            if "idea" in fname.lower():
                file_contents += f"\n### {name} [PRIORITY — FULL CONTENT]\n{content}\n"

        # --- 2. Tracker with wikilink resolution ---
        tracker_text = _read_project_tracker(
            self.project.path,
            tracker_file=tracker_file,
            vault_path=vault_path,
        )
        file_contents += (
            f"\n### {tracker_file} [PRIORITY — FULL CONTENT + WIKILINKS]\n{tracker_text}\n"
        )

        # --- 3. Reference.md (full content, no wikilink resolution) ---
        ref_path = self.project.path / reference_file
        if ref_path.exists():
            try:
                ref_raw = ref_path.read_text(encoding="utf-8")
                # Strip frontmatter
                if ref_raw.startswith("---"):
                    end = ref_raw.find("---", 3)
                    if end != -1:
                        ref_raw = ref_raw[end + 3:].strip()
                file_contents += (
                    f"\n### {reference_file} [FULL CONTENT]\n{ref_raw}\n"
                )
            except OSError:
                pass

        # --- 4. Wiki synthesis (cross-project knowledge) ---
        if vault_path:
            try:
                from ai_secretary.vault.wiki import get_wiki_context
                wiki_ctx = get_wiki_context(vault_path, self.project.name)
                if wiki_ctx:
                    file_contents += f"\n{wiki_ctx}\n"
            except Exception:
                pass  # Wiki not yet initialized — no problem

        prompt = CONTEXT_SUMMARY_PROMPT.format(
            project_name=self.project.name,
            phase=phase,
            file_contents=file_contents,
        )
        response = router.generate(
            prompt=prompt,
            role="thinker",
            max_tokens=4096,
        )
        return response.content, phase

    def update_context_file(
        self,
        router: LLMRouter,
        tracker_file: str = "2. Project Tracker.md",
        vault_path: Path | None = None,
        reference_file: str = "3. Reference.md",
    ) -> Path:
        """Regenerate and write the AI context file."""
        summary, phase = self.generate_summary(
            router,
            tracker_file=tracker_file,
            vault_path=vault_path,
            reference_file=reference_file,
        )
        path = write_context_file(
            project_path=self.project.path,
            project_name=self.project.name,
            summary=summary,
            filename=self.context_filename,
            phase=phase,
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
    from ai_secretary.vault.wikilinks import write_vault_md
    write_vault_md(output_path, content, vault_path=vault_path)
    return output_path
