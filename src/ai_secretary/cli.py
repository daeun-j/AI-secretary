from __future__ import annotations

from pathlib import Path

import click
from rich.console import Console
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table

from ai_secretary.config import DEFAULT_CONFIG_PATH, Config, ProjectConfig, init_config, load_config, save_config

console = Console()


def _get_config(config_path: str | None = None) -> Config:
    path = Path(config_path) if config_path else None
    try:
        return load_config(path)
    except FileNotFoundError as e:
        console.print(f"[red]Error:[/red] {e}")
        raise SystemExit(1)


def _get_router(config: Config):
    from ai_secretary.llm.router import LLMRouter
    return LLMRouter(config)


def _get_vault_reader(config: Config):
    from ai_secretary.vault.reader import VaultReader
    return VaultReader(config.vault_path)


@click.group()
@click.option("--config", "config_path", default=None, help="Config file path")
@click.pass_context
def cli(ctx, config_path):
    """AI Secretary - Research Assistant for Obsidian."""
    ctx.ensure_object(dict)
    ctx.obj["config_path"] = config_path


@cli.command()
def init():
    """Interactive setup - create config file."""
    console.print(Panel("AI Secretary Setup", style="bold blue"))

    if DEFAULT_CONFIG_PATH.exists():
        if not click.confirm(f"Config already exists at {DEFAULT_CONFIG_PATH}. Overwrite?"):
            console.print("Aborted.")
            return

    vault_path = click.prompt(
        "Obsidian vault path",
        type=str,
    )
    vault = Path(vault_path).expanduser().resolve()
    if not vault.exists():
        console.print(f"[yellow]Warning:[/yellow] Path {vault} does not exist yet.")

    path = init_config(str(vault))
    console.print(f"[green]Config created at:[/green] {path}")
    console.print("Edit it to add your API keys and project settings.")


@cli.group()
def config():
    """Configuration commands."""
    pass


@config.command("show")
@click.pass_context
def config_show(ctx):
    """Show current configuration."""
    cfg = _get_config(ctx.obj.get("config_path"))
    table = Table(title="AI Secretary Configuration")
    table.add_column("Setting", style="cyan")
    table.add_column("Value", style="white")

    table.add_row("Vault Path", cfg.vault_path)
    table.add_row("Gemini API Key", "***" if cfg.gemini_api_key else "[red]NOT SET[/red]")
    table.add_row("OpenAI API Key", "***" if cfg.openai_api_key else "[red]NOT SET[/red]")
    table.add_row("ArXiv Categories", ", ".join(cfg.arxiv.default_categories))
    table.add_row("Search Window", f"{cfg.arxiv.search_window_days} days")
    table.add_row("Relevance Threshold", str(cfg.arxiv.relevance_threshold))
    table.add_row("Configured Projects", str(len(cfg.projects)))

    console.print(table)

    # Show roles
    role_table = Table(title="LLM Roles")
    role_table.add_column("Role", style="cyan")
    role_table.add_column("Provider", style="white")
    role_table.add_column("Model", style="white")
    role_table.add_column("Temp", style="white")
    for name, role in cfg.roles.items():
        role_table.add_row(name, role.provider, role.model, str(role.temperature))
    console.print(role_table)

    # Show projects
    if cfg.projects:
        proj_table = Table(title="Projects")
        proj_table.add_column("Project", style="cyan")
        proj_table.add_column("Keywords", style="white")
        proj_table.add_column("Categories", style="white")
        for name, pcfg in cfg.projects.items():
            kw = ", ".join(pcfg.extra_keywords[:5])
            if len(pcfg.extra_keywords) > 5:
                kw += f" (+{len(pcfg.extra_keywords) - 5})"
            cats = ", ".join(pcfg.categories) if pcfg.categories else "(default)"
            proj_table.add_row(name, kw, cats)
        console.print(proj_table)


@config.command("sync")
@click.pass_context
def config_sync(ctx):
    """Discover new projects from vault and add them to config."""
    cfg = _get_config(ctx.obj.get("config_path"))
    reader = _get_vault_reader(cfg)
    vault_projects = reader.discover_projects()

    new_projects = []
    for pname in vault_projects:
        if pname not in cfg.projects:
            # Read project to extract keywords
            try:
                project = reader.read_project(pname)
                keywords = project.keywords[:10]
            except FileNotFoundError:
                keywords = []

            cfg.projects[pname] = ProjectConfig(
                extra_keywords=keywords,
                categories=None,
            )
            new_projects.append(pname)

    if new_projects:
        config_path = Path(ctx.obj.get("config_path")) if ctx.obj.get("config_path") else None
        save_config(cfg, config_path)
        for pname in new_projects:
            kw = ", ".join(cfg.projects[pname].extra_keywords[:5]) or "(none)"
            console.print(f"  [green]Added:[/green] {pname} (keywords: {kw})")
        console.print(f"\n[green]Config updated with {len(new_projects)} new project(s).[/green]")
        console.print(f"Edit {config_path or DEFAULT_CONFIG_PATH} to refine keywords and categories.")
    else:
        console.print("[yellow]All vault projects are already in config.[/yellow]")


@cli.group()
def papers():
    """Paper search and discovery commands."""
    pass


@papers.command("search")
@click.option("-p", "--project", "project_name", default=None, help="Specific project name")
@click.option("--max-results", default=None, type=int, help="Max results per project")
@click.pass_context
def papers_search(ctx, project_name, max_results):
    """Search ArXiv and Google Scholar for relevant papers."""
    from ai_secretary.analysis.connections import find_connections
    from ai_secretary.analysis.summarizer import summarize_papers
    from ai_secretary.arxiv.search import build_search_queries, search_and_filter
    from ai_secretary.memory.context import ProjectContext
    from ai_secretary.scholar.search import search_scholar
    from ai_secretary.vault.writer import write_arxiv_digest

    cfg = _get_config(ctx.obj.get("config_path"))
    router = _get_router(cfg)
    reader = _get_vault_reader(cfg)

    if max_results:
        cfg.arxiv.max_results_per_project = max_results

    known_titles = reader.get_all_known_paper_titles()
    annotations = reader.read_annotations()

    if project_name:
        project_names = [project_name]
    else:
        project_names = reader.discover_projects()

    if not project_names:
        console.print("[yellow]No projects found in vault.[/yellow]")
        return

    for pname in project_names:
        console.print(f"\n[bold blue]Searching papers for:[/bold blue] {pname}")

        try:
            project = reader.read_project(pname)
        except FileNotFoundError:
            console.print(f"  [red]Project not found: {pname}[/red]")
            continue

        # Get project config
        proj_cfg = cfg.projects.get(pname)

        # Merge extra keywords from config into project keywords
        if proj_cfg and proj_cfg.extra_keywords:
            project.keywords = list(dict.fromkeys(project.keywords + proj_cfg.extra_keywords))

        # Attach related annotations
        for topic, anns in annotations.items():
            for ann in anns:
                if ann.tags and any(t.lower() in pname.lower() for t in ann.tags):
                    project.annotations.append(ann)

        categories = proj_cfg.categories if proj_cfg and proj_cfg.categories else None
        main_kw = proj_cfg.main_keywords if proj_cfg else []
        extra_kw = proj_cfg.extra_keywords if proj_cfg else []

        # Collect search keywords for display
        search_keywords = main_kw + extra_kw if (main_kw or extra_kw) else project.keywords[:15]

        sources = cfg.arxiv.search_sources

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            papers = []

            # ArXiv search
            if "arxiv" in sources:
                task = progress.add_task("Searching ArXiv...", total=None)
                arxiv_papers = search_and_filter(
                    project, cfg.arxiv, known_titles, router, categories,
                    main_keywords=main_kw, extra_keywords=extra_kw,
                )
                papers.extend(arxiv_papers)
                progress.update(task, description=f"ArXiv: {len(arxiv_papers)} relevant papers")

            # Google Scholar search
            if "scholar" in sources:
                task_s = progress.add_task("Searching Google Scholar...", total=None)
                from datetime import datetime, timedelta
                year_from = (datetime.now() - timedelta(days=cfg.arxiv.search_window_days * 4)).year
                scholar_papers = search_scholar(
                    main_keywords=main_kw,
                    extra_keywords=extra_kw,
                    project_name=pname,
                    max_results=cfg.arxiv.max_results_per_project,
                    year_from=year_from,
                )
                # Deduplicate against ArXiv results and known titles
                arxiv_titles = {p.title.lower().strip() for p in papers}
                for sp in scholar_papers:
                    if sp.title.lower().strip() not in known_titles and sp.title.lower().strip() not in arxiv_titles:
                        papers.append(sp)
                # Score scholar papers for relevance
                from ai_secretary.arxiv.search import score_relevance
                scholar_only = [p for p in papers if p.source == "scholar" and p.relevance_score == 0.0]
                if scholar_only:
                    score_relevance(scholar_only, project, router)
                    # Filter low relevance
                    papers = [p for p in papers if p.relevance_score >= 5]
                progress.update(task_s, description=f"Scholar: {len([p for p in papers if p.source == 'scholar'])} relevant papers")

            papers.sort(key=lambda p: -p.relevance_score)

            if not papers:
                console.print("  [yellow]No relevant papers found.[/yellow]")
                continue

            progress.update(task, description="Summarizing papers...")
            papers = summarize_papers(papers, project, router)

            progress.update(task, description="Finding connections...")
            relevant = [p for p in papers if p.relevance_score >= cfg.arxiv.relevance_threshold]
            connections = find_connections(relevant, project, router) if relevant else []

        # Write Reference pages for summarized papers only
        from ai_secretary.vault.writer import write_paper_reference
        ref_count = 0
        for p in papers:
            if p.summary:
                write_paper_reference(
                    project_path=project.path,
                    paper=p,
                    project_name=pname,
                )
                ref_count += 1

        # Write digest with search keywords and links to Reference pages
        output_path = write_arxiv_digest(
            project_path=project.path,
            project_name=pname,
            papers=papers,
            connections=connections,
            search_keywords=search_keywords,
            folder_name=cfg.output.arxiv_digest_folder,
        )

        # Update memory
        pctx = ProjectContext(project, cfg.output.context_file)
        pctx.record_arxiv_search([p.arxiv_id for p in papers])

        # Print summary
        relevant_count = len([p for p in papers if p.relevance_score >= cfg.arxiv.relevance_threshold])
        console.print(f"  [green]Found {len(papers)} papers, {relevant_count} highly relevant[/green]")
        console.print(f"  [green]Reference pages created:[/green] {ref_count}")
        console.print(f"  [green]Digest written to:[/green] {output_path}")
        if connections:
            console.print(f"  [green]Connections found:[/green] {len(connections)}")

    # Print usage
    console.print(f"\n[dim]Gemini requests: {router.usage.gemini_requests} (remaining today: {router.usage.gemini_remaining})[/dim]")
    console.print(f"[dim]OpenAI tokens: {router.usage.openai_tokens}[/dim]")


@papers.command("interests")
@click.option("-n", "--name", "interest_name", default=None, help="Specific interest name")
@click.option("--max-results", default=None, type=int, help="Max results per interest")
@click.pass_context
def papers_interests(ctx, interest_name, max_results):
    """Search papers for personal interests / future project ideas."""
    from ai_secretary.analysis.summarizer import summarize_papers
    from ai_secretary.arxiv.search import score_relevance, search_and_filter
    from ai_secretary.scholar.search import search_scholar
    from ai_secretary.vault.writer import write_arxiv_digest, write_paper_reference

    cfg = _get_config(ctx.obj.get("config_path"))
    router = _get_router(cfg)
    reader = _get_vault_reader(cfg)

    if max_results:
        cfg.arxiv.max_results_per_project = max_results

    if not cfg.interests:
        console.print("[yellow]No interests configured. Add them to config.yaml under 'interests:'[/yellow]")
        return

    known_titles = reader.get_all_known_paper_titles()

    if interest_name:
        if interest_name not in cfg.interests:
            console.print(f"[red]Interest '{interest_name}' not found in config.[/red]")
            return
        interest_names = [interest_name]
    else:
        interest_names = list(cfg.interests.keys())

    # Output under Project/idea/
    vault_path = Path(cfg.vault_path)
    idea_base = vault_path / "Project" / "idea"

    for iname in interest_names:
        console.print(f"\n[bold magenta]Searching interests:[/bold magenta] {iname}")

        icfg = cfg.interests[iname]
        main_kw = icfg.main_keywords
        extra_kw = icfg.extra_keywords
        categories = icfg.categories
        search_keywords = main_kw + extra_kw

        # Create a lightweight Project object for scoring context
        from ai_secretary.vault.models import Project
        interest_project = Project(
            name=iname,
            path=idea_base / iname,
            keywords=main_kw + extra_kw,
        )

        sources = cfg.arxiv.search_sources

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            papers = []

            if "arxiv" in sources:
                task = progress.add_task("Searching ArXiv...", total=None)
                arxiv_papers = search_and_filter(
                    interest_project, cfg.arxiv, known_titles, router, categories,
                    main_keywords=main_kw, extra_keywords=extra_kw,
                )
                papers.extend(arxiv_papers)
                progress.update(task, description=f"ArXiv: {len(arxiv_papers)} relevant papers")

            if "scholar" in sources:
                task_s = progress.add_task("Searching Google Scholar...", total=None)
                from datetime import datetime, timedelta
                year_from = (datetime.now() - timedelta(days=cfg.arxiv.search_window_days * 4)).year
                scholar_papers = search_scholar(
                    main_keywords=main_kw,
                    extra_keywords=extra_kw,
                    project_name=iname,
                    max_results=cfg.arxiv.max_results_per_project,
                    year_from=year_from,
                )
                arxiv_titles = {p.title.lower().strip() for p in papers}
                for sp in scholar_papers:
                    if sp.title.lower().strip() not in known_titles and sp.title.lower().strip() not in arxiv_titles:
                        papers.append(sp)
                scholar_only = [p for p in papers if p.source == "scholar" and p.relevance_score == 0.0]
                if scholar_only:
                    score_relevance(scholar_only, interest_project, router)
                    papers = [p for p in papers if p.relevance_score >= 5]
                progress.update(task_s, description=f"Scholar: {len([p for p in papers if p.source == 'scholar'])} relevant papers")

            papers.sort(key=lambda p: -p.relevance_score)

            if not papers:
                console.print("  [yellow]No relevant papers found.[/yellow]")
                continue

            progress.update(task, description="Summarizing papers...")
            papers = summarize_papers(papers, interest_project, router)

        # Write Reference pages under Project/idea/<interest>/Reference/
        interest_path = idea_base / iname
        ref_count = 0
        for p in papers:
            if p.summary:
                write_paper_reference(
                    project_path=interest_path,
                    paper=p,
                    project_name=iname,
                )
                ref_count += 1

        # Write digest
        output_path = write_arxiv_digest(
            project_path=interest_path,
            project_name=iname,
            papers=papers,
            connections=[],
            search_keywords=search_keywords,
            folder_name="ArXiv_Digest",
        )

        console.print(f"  [green]Found {len(papers)} papers[/green]")
        console.print(f"  [green]Reference pages created:[/green] {ref_count}")
        console.print(f"  [green]Digest written to:[/green] {output_path}")

    console.print(f"\n[dim]Gemini requests: {router.usage.gemini_requests} (remaining today: {router.usage.gemini_remaining})[/dim]")
    console.print(f"[dim]OpenAI tokens: {router.usage.openai_tokens}[/dim]")


@cli.command()
@click.option("-p", "--project", "project_name", default=None, help="Specific project name")
@click.option("--deep", is_flag=True, help="Deep analysis with mathematical rigor")
@click.pass_context
def analyze(ctx, project_name, deep):
    """Analyze research ideas with AI (multi-step pipeline)."""
    from ai_secretary.analysis.idea_analyzer import analyze_idea
    from ai_secretary.memory.context import ProjectContext
    from ai_secretary.vault.writer import write_idea_analysis

    cfg = _get_config(ctx.obj.get("config_path"))
    router = _get_router(cfg)
    reader = _get_vault_reader(cfg)
    annotations = reader.read_annotations()

    if project_name:
        project_names = [project_name]
    else:
        project_names = reader.discover_projects()

    if not project_names:
        console.print("[yellow]No projects found.[/yellow]")
        return

    for pname in project_names:
        console.print(f"\n[bold blue]Analyzing:[/bold blue] {pname} {'[deep mode]' if deep else ''}")

        try:
            project = reader.read_project(pname)
        except FileNotFoundError:
            console.print(f"  [red]Project not found: {pname}[/red]")
            continue

        # --- Improvement #3: Fix annotation matching ---
        # Use project keywords from config (not substring match on project name)
        project_cfg = cfg.projects.get(pname)
        match_keywords: set[str] = set()
        if project_cfg:
            match_keywords.update(k.lower() for k in project_cfg.main_keywords)
            match_keywords.update(k.lower() for k in project_cfg.extra_keywords)
        # Also add vault-extracted keywords
        match_keywords.update(k.lower() for k in project.keywords[:20])
        # Add project name words as fallback
        match_keywords.update(w.lower() for w in pname.split() if len(w) > 2)

        related_anns = []
        for _topic, anns in annotations.items():
            for ann in anns:
                if not ann.tags:
                    continue
                ann_tags_lower = {t.lower() for t in ann.tags}
                # Match if any annotation tag overlaps with project keywords
                if ann_tags_lower & match_keywords:
                    related_anns.append(ann)

        # --- Improvement #1: Load recent papers from Reference folder ---
        recent_papers = _load_recent_papers(project.path)

        # --- Load Reference.md content + resolve linked papers ---
        ref_md_content, linked_papers = _load_reference_md(
            project.path, Path(cfg.vault_path)
        )

        # --- Improvement #2: Use AI_Context ---
        pctx = ProjectContext(project, cfg.output.context_file)
        ai_context = pctx.get_context_for_prompt()

        # --- Run multi-step analysis with progress ---
        step_labels = {
            1: "Step 1/5: Building context...",
            2: "Step 2/5: Formulating problem...",
            3: "Step 3/5: Assessing novelty...",
            4: "Step 4/5: Designing experiments...",
            5: "Step 5/5: Generating suggestions...",
        }

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task("Step 1/5: Building context...", total=None)

            def on_step(name: str, num: int, total: int):
                label = step_labels.get(num, f"Step {num}/{total}: {name}...")
                progress.update(task, description=label)

            analysis = analyze_idea(
                project=project,
                router=router,
                annotations=related_anns,
                deep=deep,
                recent_papers=recent_papers,
                ai_context=ai_context,
                analysis_folder=cfg.output.analysis_folder,
                reference_md_content=ref_md_content,
                linked_papers=linked_papers,
                on_step=on_step,
            )

        output_path = write_idea_analysis(
            project_path=project.path,
            analysis=analysis,
            folder_name=cfg.output.analysis_folder,
        )

        pctx.record_analysis()

        n_papers = len(recent_papers) if recent_papers else 0
        n_linked = len(linked_papers) if linked_papers else 0
        n_anns = len(related_anns)
        console.print(f"  [dim]Context: {n_papers} recent papers, {n_linked} linked references, "
                       f"{n_anns} annotations, {'with' if ai_context else 'no'} AI context[/dim]")
        console.print(f"  [green]Analysis written to:[/green] {output_path}")

    console.print(f"\n[dim]Gemini requests: {router.usage.gemini_requests}[/dim]")
    console.print(f"[dim]OpenAI tokens: {router.usage.openai_tokens}[/dim]")


def _load_recent_papers(project_path: Path) -> list:
    """Load recent papers from the project's Reference folder.

    Reads YAML frontmatter from Reference/*.md files to reconstruct
    basic PaperResult-like data for the analyzer.
    """
    from ai_secretary.vault.models import PaperResult

    ref_dir = project_path / "Reference"
    if not ref_dir.exists():
        return []

    import yaml
    from datetime import datetime

    papers = []
    for md_file in sorted(ref_dir.glob("*.md"), reverse=True)[:20]:
        try:
            text = md_file.read_text(encoding="utf-8")
        except OSError:
            continue

        # Parse frontmatter
        if not text.startswith("---"):
            continue
        end = text.find("---", 3)
        if end == -1:
            continue
        try:
            meta = yaml.safe_load(text[3:end])
        except yaml.YAMLError:
            continue
        if not isinstance(meta, dict):
            continue

        # Extract body (after frontmatter)
        body = text[end + 3:].strip()

        # Reconstruct a lightweight PaperResult
        title = md_file.stem.replace("_", " ")
        authors = meta.get("authors", [])
        if isinstance(authors, str):
            authors = [authors]
        relevance = meta.get("relevance", 5)
        link = meta.get("link", "")
        year = meta.get("year", datetime.now().year)

        papers.append(PaperResult(
            arxiv_id=link if link else md_file.stem,
            title=title,
            authors=authors[:5],
            abstract=body[:500],
            published=datetime(year, 1, 1),
            relevance_score=float(relevance),
            summary=body[:1000],
        ))

    return papers


def _load_reference_md(
    project_path: Path,
    vault_path: Path,
) -> tuple[str, dict[str, str]]:
    """Load Reference.md and resolve its [[wikilinks]] to paper content.

    Reads <project>/Reference.md which contains the researcher's organized
    paper list with [[Paper Name]] wikilinks and inline notes.
    Then resolves each wikilink by searching the Annotations folder
    for the corresponding .md file.

    Returns:
        (reference_md_content, linked_papers) where linked_papers is
        {paper_name: frontmatter+body summary}.
    """
    import re

    ref_path = project_path / "Reference.md"
    if not ref_path.exists():
        return "", {}

    try:
        content = ref_path.read_text(encoding="utf-8")
    except OSError:
        return "", {}

    # Extract [[wikilinks]] — handle both [[name]] and [[path|display]]
    wikilinks = re.findall(r"\[\[([^\]|]+)(?:\|[^\]]+)?\]\]", content)
    if not wikilinks:
        return content, {}

    # Build a lookup index: filename_stem -> full_path
    # Search in Annotations/ folder (where papers live in the vault)
    annotations_root = vault_path / "Annotations"
    paper_index: dict[str, Path] = {}
    if annotations_root.exists():
        for md_file in annotations_root.rglob("*.md"):
            paper_index[md_file.stem] = md_file

    # Also check Reference/ folder inside the project itself
    ref_dir = project_path / "Reference"
    if ref_dir.exists():
        for md_file in ref_dir.glob("*.md"):
            paper_index[md_file.stem] = md_file

    # Resolve wikilinks to paper content
    linked_papers: dict[str, str] = {}
    for link_name in wikilinks:
        # Wikilinks can be full paths like "Annotations/Motion/Paper Name"
        # or just "Paper Name". Extract the stem for matching.
        link_stem = link_name.rsplit("/", 1)[-1].strip()

        if link_stem not in paper_index:
            continue
        if link_stem in linked_papers:
            continue  # already resolved

        paper_path = paper_index[link_stem]
        try:
            text = paper_path.read_text(encoding="utf-8")
        except OSError:
            continue

        # Parse frontmatter for structured info
        meta_str = ""
        body = text
        if text.startswith("---"):
            end = text.find("---", 3)
            if end != -1:
                try:
                    import yaml
                    meta = yaml.safe_load(text[3:end])
                    if isinstance(meta, dict):
                        year = meta.get("year", "")
                        authors = meta.get("authors", [])
                        if isinstance(authors, list):
                            authors = authors[:3]
                        meta_str = f"({year}, {', '.join(str(a) for a in authors)}) "
                except Exception:
                    pass
                body = text[end + 3:].strip()

        # Take first meaningful content (skip headings/empty lines)
        summary_lines = []
        for line in body.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            summary_lines.append(stripped)
            if len(" ".join(summary_lines)) > 300:
                break

        summary = " ".join(summary_lines)[:400]
        linked_papers[link_stem] = f"{meta_str}{summary}"

        # Cap at 30 resolved papers to control context size
        if len(linked_papers) >= 30:
            break

    return content, linked_papers


CHAT_SYSTEM_PROMPT = """\
You are an AI research advisor for a PhD student. You have deep context about their project loaded below.

PROJECT: {project_name}

AI CONTEXT:
{ai_context}

RESEARCHER'S PAPER ORGANIZATION (Reference.md):
{reference_md}

RECENT ARXIV PAPERS:
{recent_papers}

PREVIOUS ANALYSIS HIGHLIGHTS:
{previous_analysis}

KEY PROJECT FILES:
{project_files}

Guidelines:
- Be technical and precise. Use proper notation: $inline$ and $$block$$.
- Reference specific papers by name using [[wikilinks]].
- Build on the researcher's existing ideas — don't start from scratch.
- When suggesting methods, name specific architectures, loss functions, and papers.
- Be honest about weaknesses and limitations.
- Keep responses focused and actionable.
"""


@cli.command()
@click.option("-p", "--project", "project_name", required=True, help="Project name")
@click.option("--role", default="thinker", help="LLM role to use (default: thinker)")
@click.pass_context
def chat(ctx, project_name, role):
    """Interactive research discussion with project context loaded."""
    from datetime import datetime
    from ai_secretary.analysis.idea_analyzer import (
        _build_recent_papers,
        _read_previous_analysis,
        _sort_and_budget_content,
    )
    from ai_secretary.memory.context import ProjectContext
    from rich.markdown import Markdown

    cfg = _get_config(ctx.obj.get("config_path"))
    router = _get_router(cfg)
    reader = _get_vault_reader(cfg)

    # Load project
    try:
        project = reader.read_project(project_name)
    except FileNotFoundError:
        console.print(f"[red]Project not found: {project_name}[/red]")
        return

    console.print(f"\n[bold blue]Loading context for:[/bold blue] {project_name}")

    # Load all context
    recent_papers = _load_recent_papers(project.path)
    ref_md_content, linked_papers = _load_reference_md(
        project.path, Path(cfg.vault_path)
    )
    pctx = ProjectContext(project, cfg.output.context_file)
    ai_context = pctx.get_context_for_prompt()
    previous_analysis = _read_previous_analysis(
        project.path, cfg.output.analysis_folder,
    )
    project_files = _sort_and_budget_content(
        project.raw_content, total_budget=4000,
    )
    recent_text = _build_recent_papers(recent_papers)

    # Build reference context
    ref_lines = []
    if ref_md_content:
        ref_lines.append(ref_md_content[:2000])
    if linked_papers:
        for name, content in list(linked_papers.items())[:10]:
            ref_lines.append(f"- **{name}**: {content[:150]}")
    ref_text = "\n".join(ref_lines) if ref_lines else "(no Reference.md)"

    # Build system prompt
    system = CHAT_SYSTEM_PROMPT.format(
        project_name=project_name,
        ai_context=ai_context or "(not yet generated)",
        reference_md=ref_text,
        recent_papers=recent_text,
        previous_analysis=previous_analysis,
        project_files=project_files,
    )

    # Stats
    n_papers = len(recent_papers)
    n_linked = len(linked_papers) if linked_papers else 0
    n_refs = len(project.referenced_papers)
    console.print(f"  [dim]{n_papers} recent papers, {n_linked} linked references, "
                   f"{n_refs} total refs, role: {role}[/dim]")
    console.print(f"  [dim]Commands: /add <url or file> /save /role <name> /refresh /clear /exit[/dim]")
    console.print()

    # Conversation loop
    history: list[dict[str, str]] = []
    current_role = role

    while True:
        try:
            user_input = console.input("[bold green]You >[/bold green] ").strip()
        except (EOFError, KeyboardInterrupt):
            console.print("\n[dim]Goodbye![/dim]")
            break

        if not user_input:
            continue

        # Handle commands
        if user_input.startswith("/"):
            cmd_parts = user_input.split(maxsplit=1)
            cmd = cmd_parts[0].lower()
            cmd_arg = cmd_parts[1] if len(cmd_parts) > 1 else ""

            if cmd == "/exit" or cmd == "/quit":
                console.print("[dim]Goodbye![/dim]")
                break

            elif cmd == "/save":
                save_path = _save_chat_history(
                    project.path, project_name, history,
                )
                console.print(f"  [green]Saved to:[/green] {save_path}")
                continue

            elif cmd == "/role":
                if cmd_arg and cmd_arg in cfg.roles:
                    current_role = cmd_arg
                    console.print(f"  [dim]Switched to role: {current_role}[/dim]")
                else:
                    available = ", ".join(cfg.roles.keys())
                    console.print(f"  [dim]Available roles: {available}[/dim]")
                continue

            elif cmd == "/refresh":
                project = reader.read_project(project_name)
                recent_papers = _load_recent_papers(project.path)
                recent_text = _build_recent_papers(recent_papers)
                console.print("  [dim]Context refreshed.[/dim]")
                continue

            elif cmd == "/clear":
                history.clear()
                console.print("  [dim]Conversation cleared.[/dim]")
                continue

            elif cmd == "/add":
                if not cmd_arg:
                    console.print("  [dim]Usage: /add <url> or /add <filename> or /add [[Paper Name]][/dim]")
                    continue
                added = _add_external_context(
                    cmd_arg, Path(cfg.vault_path), history, console,
                )
                if not added:
                    console.print("  [yellow]Could not load content.[/yellow]")
                continue

            elif cmd == "/help":
                console.print("  [dim]/add URL — fetch web page and add to conversation[/dim]")
                console.print("  [dim]/add [[Paper]] — load a paper from vault Annotations[/dim]")
                console.print("  [dim]/add filename.md — load a markdown file from vault[/dim]")
                console.print("  [dim]/save    — save conversation to AI_Discussion/[/dim]")
                console.print("  [dim]/role X  — switch LLM role (thinker, evaluator, etc.)[/dim]")
                console.print("  [dim]/refresh — reload project context[/dim]")
                console.print("  [dim]/clear   — clear conversation history[/dim]")
                console.print("  [dim]/exit    — quit chat[/dim]")
                continue

            else:
                console.print(f"  [dim]Unknown command: {cmd}. Type /help[/dim]")
                continue

        # Build prompt with conversation history
        history.append({"role": "user", "content": user_input})
        prompt = _build_chat_prompt(history)

        # Generate response
        try:
            with Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                console=console,
                transient=True,
            ) as progress:
                progress.add_task("Thinking...", total=None)
                response = router.generate(
                    prompt=prompt,
                    role=current_role,
                    max_tokens=4096,
                )

            assistant_msg = response.content
            history.append({"role": "assistant", "content": assistant_msg})

            # Render as markdown
            console.print()
            console.print(Markdown(assistant_msg))
            console.print()

        except Exception as e:
            console.print(f"  [red]Error: {e}[/red]")
            history.pop()  # Remove the failed user message


def _build_chat_prompt(history: list[dict[str, str]]) -> str:
    """Build a prompt with conversation history for the LLM."""
    if len(history) <= 1:
        # Just the current message
        return history[-1]["content"]

    # Include conversation history (keep last 10 turns to fit context)
    max_turns = 20  # 10 user + 10 assistant
    recent = history[-max_turns:]

    parts = ["Previous conversation:\n"]
    for msg in recent[:-1]:
        role_label = "Researcher" if msg["role"] == "user" else "Advisor"
        parts.append(f"{role_label}: {msg['content']}\n")

    parts.append(f"\nCurrent question:\n{recent[-1]['content']}")
    return "\n".join(parts)


def _save_chat_history(
    project_path: Path,
    project_name: str,
    history: list[dict[str, str]],
) -> Path:
    """Save chat conversation as markdown to the project folder."""
    from datetime import datetime
    import yaml

    output_dir = project_path / "AI_Discussion"
    output_dir.mkdir(parents=True, exist_ok=True)

    now = datetime.now()
    filename = f"{now.strftime('%Y-%m-%d_%H%M')}.md"
    output_path = output_dir / filename

    meta = {
        "date": now.strftime("%Y-%m-%d %H:%M"),
        "type": "ai-discussion",
        "project": project_name,
        "turns": len([m for m in history if m["role"] == "user"]),
        "tags": ["ai-generated", "discussion"],
    }

    lines = [f"---\n{yaml.dump(meta, default_flow_style=False, sort_keys=False)}---\n\n"]
    lines.append(f"# Research Discussion - {project_name}\n\n")

    for msg in history:
        if msg["role"] == "user":
            lines.append(f"## Q: {msg['content']}\n\n")
        else:
            lines.append(f"{msg['content']}\n\n---\n\n")

    output_path.write_text("".join(lines), encoding="utf-8")
    return output_path


def _add_external_context(
    arg: str,
    vault_path: Path,
    history: list[dict[str, str]],
    console: Console,
) -> bool:
    """Add external context (URL or vault file) to conversation.

    Handles:
    - URLs (http/https) — fetches and extracts text
    - [[wikilinks]] — resolves from vault Annotations/
    - File paths — reads from vault or absolute path

    Returns True if content was added successfully.
    """
    arg = arg.strip()

    # --- URL ---
    if arg.startswith("http://") or arg.startswith("https://"):
        return _add_url_context(arg, history, console)

    # --- [[wikilink]] ---
    if arg.startswith("[[") and arg.endswith("]]"):
        paper_name = arg[2:-2].split("|")[0].strip()
        return _add_vault_file(paper_name, vault_path, history, console)

    # --- Plain name or file path ---
    return _add_vault_file(arg, vault_path, history, console)


def _add_url_context(
    url: str,
    history: list[dict[str, str]],
    console: Console,
) -> bool:
    """Fetch a URL and add its content to conversation context."""
    import re
    import urllib.request
    import urllib.error

    console.print(f"  [dim]Fetching {url}...[/dim]")

    # Special handling for ArXiv URLs — extract abstract directly
    arxiv_match = re.match(r"https?://arxiv\.org/abs/([0-9.]+)", url)

    try:
        req = urllib.request.Request(url, headers={
            "User-Agent": "AI-Secretary/0.1 (Research Assistant)"
        })
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, OSError, TimeoutError) as e:
        console.print(f"  [red]Fetch failed: {e}[/red]")
        return False

    # Extract text from HTML
    text = _html_to_text(raw)

    if arxiv_match:
        # Try to extract title + abstract more precisely
        title_match = re.search(r"Title:\s*(.+?)(?:Authors:|$)", text, re.DOTALL)
        abstract_match = re.search(r"Abstract:\s*(.+?)(?:Subjects:|Comments:|$)", text, re.DOTALL)
        if title_match and abstract_match:
            title = title_match.group(1).strip()[:200]
            abstract = abstract_match.group(1).strip()[:2000]
            text = f"ArXiv Paper: {title}\n\nAbstract: {abstract}"
        else:
            text = text[:3000]
        label = f"ArXiv paper {arxiv_match.group(1)}"
    else:
        text = text[:3000]
        label = url[:60]

    # Add as a context message in history
    history.append({
        "role": "user",
        "content": f"[Added context from {label}]\n\n{text}",
    })
    console.print(f"  [green]Added:[/green] {label} ({len(text)} chars)")
    return True


def _html_to_text(html: str) -> str:
    """Simple HTML to text conversion."""
    import re
    # Remove script/style blocks
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", html, flags=re.DOTALL | re.IGNORECASE)
    # Remove HTML tags
    text = re.sub(r"<[^>]+>", " ", text)
    # Decode common entities
    text = text.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    text = text.replace("&quot;", '"').replace("&#39;", "'").replace("&nbsp;", " ")
    # Collapse whitespace
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _add_vault_file(
    name: str,
    vault_path: Path,
    history: list[dict[str, str]],
    console: Console,
) -> bool:
    """Find and add a vault markdown file to conversation context."""
    name = name.strip()

    # Try as absolute/relative path first
    candidates = []
    as_path = Path(name)
    if as_path.exists() and as_path.is_file():
        candidates.append(as_path)
    # Try relative to vault
    vault_rel = vault_path / name
    if vault_rel.exists() and vault_rel.is_file():
        candidates.append(vault_rel)
    # Try with .md extension
    if not name.endswith(".md"):
        vault_rel_md = vault_path / f"{name}.md"
        if vault_rel_md.exists():
            candidates.append(vault_rel_md)

    # Search in Annotations/ (recursive)
    if not candidates:
        annotations_root = vault_path / "Annotations"
        if annotations_root.exists():
            # Search by filename stem
            search_stem = name.rsplit("/", 1)[-1]
            for md_file in annotations_root.rglob("*.md"):
                if md_file.stem == search_stem:
                    candidates.append(md_file)
                    break

    # Search in Project/ (recursive)
    if not candidates:
        project_root = vault_path / "Project"
        if project_root.exists():
            search_stem = name.rsplit("/", 1)[-1]
            for md_file in project_root.rglob("*.md"):
                if md_file.stem == search_stem:
                    candidates.append(md_file)
                    break

    if not candidates:
        console.print(f"  [yellow]Not found: {name}[/yellow]")
        console.print(f"  [dim]Searched: vault root, Annotations/, Project/[/dim]")
        return False

    file_path = candidates[0]
    try:
        content = file_path.read_text(encoding="utf-8")
    except OSError as e:
        console.print(f"  [red]Read failed: {e}[/red]")
        return False

    # Strip frontmatter for cleaner context
    body = content
    if content.startswith("---"):
        end = content.find("---", 3)
        if end != -1:
            body = content[end + 3:].strip()

    # Cap at reasonable size
    body = body[:4000]
    label = file_path.stem

    history.append({
        "role": "user",
        "content": f"[Added context: {label}]\n\n{body}",
    })

    rel = file_path.relative_to(vault_path) if file_path.is_relative_to(vault_path) else file_path.name
    console.print(f"  [green]Added:[/green] {rel} ({len(body)} chars)")
    return True


@cli.group()
def memory():
    """AI memory and context commands."""
    pass


@memory.command("show")
@click.option("-p", "--project", "project_name", default=None, help="Specific project name")
@click.pass_context
def memory_show(ctx, project_name):
    """Show AI context for projects."""
    from ai_secretary.memory.context import ProjectContext

    cfg = _get_config(ctx.obj.get("config_path"))
    reader = _get_vault_reader(cfg)

    if project_name:
        project_names = [project_name]
    else:
        project_names = reader.discover_projects()

    for pname in project_names:
        try:
            project = reader.read_project(pname)
        except FileNotFoundError:
            console.print(f"[red]Project not found: {pname}[/red]")
            continue

        pctx = ProjectContext(project, cfg.output.context_file)

        panel_content = pctx.get_context_for_prompt()
        info_lines = []
        if pctx.last_scan:
            info_lines.append(f"Last scan: {pctx.last_scan.strftime('%Y-%m-%d %H:%M')}")
        if pctx.last_arxiv_search:
            info_lines.append(f"Last ArXiv search: {pctx.last_arxiv_search.strftime('%Y-%m-%d %H:%M')}")
        info_lines.append(f"Known paper IDs: {len(pctx.get_searched_paper_ids())}")
        info_lines.append(f"Has changes: {'Yes' if pctx.has_changes_since_last_scan() else 'No'}")

        console.print(Panel(
            panel_content[:2000] + "\n\n[dim]" + "\n".join(info_lines) + "[/dim]",
            title=f"Context: {pname}",
            border_style="blue",
        ))


@memory.command("update")
@click.option("-p", "--project", "project_name", default=None, help="Specific project name")
@click.pass_context
def memory_update(ctx, project_name):
    """Re-scan vault and refresh AI context."""
    from ai_secretary.memory.context import ProjectContext, update_global_context

    cfg = _get_config(ctx.obj.get("config_path"))
    router = _get_router(cfg)
    reader = _get_vault_reader(cfg)

    if project_name:
        project_names = [project_name]
    else:
        project_names = reader.discover_projects()

    projects = []
    for pname in project_names:
        try:
            project = reader.read_project(pname)
        except FileNotFoundError:
            console.print(f"[red]Project not found: {pname}[/red]")
            continue

        projects.append(project)
        pctx = ProjectContext(project, cfg.output.context_file)

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task(f"Updating context for {pname}...", total=None)
            path = pctx.update_context_file(router)

        console.print(f"  [green]Updated:[/green] {path}")

    if len(projects) > 1:
        global_path = update_global_context(
            vault_path=Path(cfg.vault_path),
            projects=projects,
            router=router,
        )
        console.print(f"\n[green]Global context updated:[/green] {global_path}")


if __name__ == "__main__":
    cli()
