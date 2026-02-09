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


@config.command("update")
@click.option("-p", "--project", "project_name", default=None, help="Specific project name")
@click.option("--yes", "-y", is_flag=True, help="Apply without confirmation")
@click.pass_context
def config_update(ctx, project_name, yes):
    """Update project keywords using LLM based on current project state."""
    import yaml as _yaml

    from ai_secretary.analysis.idea_analyzer import (
        _build_recent_papers,
        _read_previous_analysis,
        _sort_and_budget_content,
    )
    from ai_secretary.analysis.prompts import KEYWORD_UPDATE_PROMPT
    from ai_secretary.memory.context import ProjectContext

    cfg = _get_config(ctx.obj.get("config_path"))
    router = _get_router(cfg)
    reader = _get_vault_reader(cfg)

    if project_name:
        project_names = [project_name]
    else:
        project_names = [p for p in cfg.projects]

    if not project_names:
        console.print("[yellow]No projects in config.[/yellow]")
        return

    updated = []

    for pname in project_names:
        console.print(f"\n[bold blue]Updating keywords for:[/bold blue] {pname}")

        proj_cfg = cfg.projects.get(pname)
        if not proj_cfg:
            console.print(f"  [yellow]Not in config, skipping. Run 'config sync' first.[/yellow]")
            continue

        try:
            project = reader.read_project(pname)
        except FileNotFoundError:
            console.print(f"  [red]Project not found in vault: {pname}[/red]")
            continue

        # Gather context
        project_content = _sort_and_budget_content(project.raw_content, total_budget=3000)

        pctx = ProjectContext(project, cfg.output.context_file)
        ai_context = pctx.get_context_for_prompt() or "(not yet generated)"

        recent_papers = _load_recent_papers(project.path)
        recent_text = ""
        if recent_papers:
            titles = [f"- {p.title} ({p.published.year})" for p in recent_papers[:15]]
            recent_text = "\n".join(titles)
        else:
            recent_text = "(no recent papers — run 'papers search' first)"

        previous = _read_previous_analysis(project.path, cfg.output.analysis_folder, max_chars=1500)

        current_main = proj_cfg.main_keywords or []
        current_extra = proj_cfg.extra_keywords or []

        prompt = KEYWORD_UPDATE_PROMPT.format(
            project_name=pname,
            current_main=", ".join(current_main) or "(none)",
            current_extra=", ".join(current_extra) or "(none)",
            project_content=project_content,
            ai_context=ai_context,
            recent_papers=recent_text,
            analysis_topics=previous,
        )

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
            transient=True,
        ) as progress:
            progress.add_task("Analyzing project for keyword suggestions...", total=None)
            response = router.generate(
                prompt=prompt,
                role="context_builder",
                max_tokens=1024,
            ).content

        # Parse YAML response
        # Strip markdown fences if present
        cleaned = response.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else cleaned
        if cleaned.endswith("```"):
            cleaned = cleaned.rsplit("```", 1)[0]
        cleaned = cleaned.strip()

        try:
            suggested = _yaml.safe_load(cleaned)
        except _yaml.YAMLError:
            console.print(f"  [red]Could not parse LLM response as YAML. Raw output:[/red]")
            console.print(f"  [dim]{response[:500]}[/dim]")
            continue

        if not isinstance(suggested, dict):
            console.print(f"  [red]Unexpected response format.[/red]")
            continue

        new_main = suggested.get("main_keywords", current_main)
        new_extra = suggested.get("extra_keywords", current_extra)

        # Ensure they're lists of strings
        new_main = [str(k) for k in new_main if k] if isinstance(new_main, list) else current_main
        new_extra = [str(k) for k in new_extra if k] if isinstance(new_extra, list) else current_extra

        # Show diff
        console.print(f"\n  [bold]main_keywords:[/bold]")
        old_set = set(current_main)
        new_set = set(new_main)
        for k in new_main:
            if k not in old_set:
                console.print(f"    [green]+ {k}[/green]")
            else:
                console.print(f"      {k}")
        for k in current_main:
            if k not in new_set:
                console.print(f"    [red]- {k}[/red]")

        console.print(f"\n  [bold]extra_keywords:[/bold]")
        old_extra_set = set(current_extra)
        new_extra_set = set(new_extra)
        for k in new_extra:
            if k not in old_extra_set:
                console.print(f"    [green]+ {k}[/green]")
            else:
                console.print(f"      {k}")
        for k in current_extra:
            if k not in new_extra_set:
                console.print(f"    [red]- {k}[/red]")

        # Confirm
        if not yes:
            if not click.confirm(f"\n  Apply keyword changes for {pname}?", default=True):
                console.print(f"  [dim]Skipped.[/dim]")
                continue

        proj_cfg.main_keywords = new_main
        proj_cfg.extra_keywords = new_extra
        updated.append(pname)
        console.print(f"  [green]Keywords updated for {pname}.[/green]")

    if updated:
        config_path = Path(ctx.obj.get("config_path")) if ctx.obj.get("config_path") else None
        save_config(cfg, config_path)
        console.print(f"\n[bold green]Config saved. Updated {len(updated)} project(s).[/bold green]")
    else:
        console.print("\n[yellow]No changes applied.[/yellow]")

    console.print(f"\n[dim]Gemini requests: {router.usage.gemini_requests}[/dim]")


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

        # Load Research Goal from AI_Context for relevance scoring
        pctx = ProjectContext(project, cfg.output.context_file)
        ai_context = pctx.get_context_for_prompt()
        research_goal = _extract_research_goal(ai_context)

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
                    research_goal=research_goal,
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
                    score_relevance(scholar_only, project, router, research_goal=research_goal)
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


def _find_relevant_annotations(
    vault_path: Path,
    project_keywords: list[str],
    project_name: str,
) -> list[dict]:
    """Scan Annotations/ recursively for papers relevant to a project.

    Returns list of dicts with keys: title, wikilink, year, authors, tags,
    summary, topic_path (for categorization hints).
    """
    import yaml as _yaml
    from ai_secretary.vault.reader import parse_frontmatter

    ann_root = vault_path / "Annotations"
    if not ann_root.exists():
        return []

    # Build keyword set for matching (lowercase)
    kw_set = set()
    for kw in project_keywords:
        kw_set.add(kw.lower())
        # Also add individual words from multi-word keywords
        for word in kw.lower().split():
            if len(word) > 3:
                kw_set.add(word)
    # Add project name words
    for word in project_name.lower().split():
        if len(word) > 3:
            kw_set.add(word)

    results = []
    for md_file in sorted(ann_root.rglob("*.md")):
        if md_file.name.startswith("."):
            continue
        try:
            text = md_file.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue

        meta, body = parse_frontmatter(text)
        title = meta.get("title", md_file.stem)
        tags = meta.get("tags", [])
        if isinstance(tags, str):
            tags = [tags]

        # Score relevance: check tags, title words, topic folder path
        rel_path = md_file.relative_to(ann_root)
        path_str = str(rel_path).lower()
        title_lower = title.lower()
        tags_lower = {t.lower().replace("-", " ") for t in tags}

        score = 0
        # Check keyword matches against tags
        for kw in kw_set:
            if kw in tags_lower:
                score += 3
            if kw in title_lower:
                score += 2
            if kw in path_str:
                score += 1

        # Skip papers with no keyword match at all
        if score < 2:
            continue

        # Build topic path for category hints (e.g., "Motion/Diffusion")
        topic_parts = list(rel_path.parts[:-1])  # folders, not filename
        topic_path = "/".join(topic_parts) if topic_parts else "General"

        # Wikilink uses the file stem (matches Obsidian resolution)
        # For nested paths, use full relative path without .md
        wikilink = str(rel_path.with_suffix(""))
        # But if stem is unique enough, just use stem (Obsidian resolves it)
        wikilink_short = md_file.stem

        year = meta.get("year")
        authors = meta.get("authors", [])
        if isinstance(authors, str):
            authors = [authors]

        # Extract a brief summary from body
        summary_lines = []
        for line in body.splitlines()[:20]:
            s = line.strip()
            if s and not s.startswith("#") and not s.startswith("---"):
                summary_lines.append(s)
            if len(" ".join(summary_lines)) > 300:
                break
        content_brief = " ".join(summary_lines)[:400]

        results.append({
            "title": title,
            "wikilink": wikilink_short,
            "wikilink_full": wikilink,
            "year": year,
            "authors": authors[:5],
            "tags": tags[:10],
            "summary": content_brief,
            "topic_path": topic_path,
            "relevance_score": score,
            "source": "vault",
        })

    # Sort by relevance score descending
    results.sort(key=lambda x: -x["relevance_score"])
    return results


@papers.command("reference")
@click.option("-p", "--project", "project_name", required=True, help="Project name")
@click.option("--max-results", default=100, type=int, help="Max results per query (default: 100)")
@click.option("--years", default=5, type=int, help="Search window in years (default: 5)")
@click.option("--vault-only", is_flag=True, help="Only use vault annotations, skip ArXiv/Scholar search")
@click.pass_context
def papers_reference(ctx, project_name, max_results, years, vault_only):
    """Deep literature search: find papers from vault annotations + ArXiv/Scholar, generate organized Reference.md."""
    from datetime import datetime, timedelta

    from ai_secretary.analysis.prompts import REFERENCE_ORGANIZER_PROMPT
    from ai_secretary.analysis.summarizer import summarize_papers
    from ai_secretary.arxiv.search import (
        build_search_queries,
        score_relevance,
        search_arxiv_deep,
    )
    from ai_secretary.memory.context import ProjectContext
    from ai_secretary.scholar.search import search_scholar
    from ai_secretary.vault.writer import write_paper_reference, write_reference_md

    cfg = _get_config(ctx.obj.get("config_path"))
    router = _get_router(cfg)
    reader = _get_vault_reader(cfg)

    known_titles = reader.get_all_known_paper_titles()

    try:
        project = reader.read_project(project_name)
    except FileNotFoundError:
        console.print(f"[red]Project not found: {project_name}[/red]")
        return

    console.print(f"\n[bold blue]Deep reference search for:[/bold blue] {project_name}")

    # Get project config
    proj_cfg = cfg.projects.get(project_name)
    if proj_cfg and proj_cfg.extra_keywords:
        project.keywords = list(dict.fromkeys(project.keywords + proj_cfg.extra_keywords))

    categories = proj_cfg.categories if proj_cfg and proj_cfg.categories else None
    main_kw = proj_cfg.main_keywords if proj_cfg else []
    extra_kw = proj_cfg.extra_keywords if proj_cfg else []
    search_keywords = main_kw + extra_kw if (main_kw or extra_kw) else project.keywords[:15]

    # Load Research Goal from AI_Context for relevance scoring
    from ai_secretary.memory.context import ProjectContext
    pctx = ProjectContext(project, cfg.output.context_file)
    ai_context = pctx.get_context_for_prompt()
    research_goal = _extract_research_goal(ai_context)
    sources = cfg.arxiv.search_sources

    # ---------------------------------------------------------------
    # Step 1: Scan vault Annotations/ for relevant papers you've read
    # ---------------------------------------------------------------
    console.print("  [dim]Scanning vault Annotations/ for relevant papers...[/dim]")
    vault_annotations = _find_relevant_annotations(
        Path(cfg.vault_path), search_keywords + list(project.keywords[:10]), project_name,
    )
    console.print(f"  [green]Found {len(vault_annotations)} relevant papers in vault[/green]")

    # Build vault annotation entries for the organizer
    vault_entries = []
    for ann in vault_annotations:
        year_str = f"{ann['year']}" if ann['year'] else "?"
        authors_str = ", ".join(ann["authors"][:3]) if ann["authors"] else "Unknown"
        tags_str = ", ".join(ann["tags"][:5]) if ann["tags"] else ""
        entry = (
            f"- **{ann['title']}** [VAULT — already read] ({year_str})\n"
            f"  Wikilink: [[{ann['wikilink']}]]\n"
            f"  Topic folder: {ann['topic_path']}\n"
            f"  Authors: {authors_str}\n"
            f"  Tags: {tags_str}\n"
        )
        if ann["summary"]:
            entry += f"  Notes: {ann['summary'][:200]}\n"
        vault_entries.append(entry)

    # ---------------------------------------------------------------
    # Step 2: Search ArXiv + Scholar for new papers (unless --vault-only)
    # ---------------------------------------------------------------
    papers = []
    ref_count = 0

    if not vault_only:
        console.print(f"  [dim]Window: {years} years | Max results per query: {max_results}[/dim]")

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            # ArXiv deep search
            if "arxiv" in sources:
                task = progress.add_task("Deep searching ArXiv...", total=None)
                arxiv_papers = search_arxiv_deep(
                    project, cfg.arxiv, categories,
                    main_keywords=main_kw, extra_keywords=extra_kw,
                    years=years, max_results=max_results,
                )
                papers.extend(arxiv_papers)
                progress.update(task, description=f"ArXiv: {len(arxiv_papers)} papers found")

            # Google Scholar deep search
            if "scholar" in sources:
                task_s = progress.add_task("Deep searching Google Scholar...", total=None)
                year_from = datetime.now().year - years
                scholar_papers = search_scholar(
                    main_keywords=main_kw,
                    extra_keywords=extra_kw,
                    project_name=project_name,
                    max_results=min(max_results, 30),
                    year_from=year_from,
                )
                arxiv_titles = {p.title.lower().strip() for p in papers}
                for sp in scholar_papers:
                    if sp.title.lower().strip() not in known_titles and sp.title.lower().strip() not in arxiv_titles:
                        papers.append(sp)
                progress.update(task_s, description=f"Scholar: {len([p for p in papers if p.source == 'scholar'])} papers")

            if papers:
                # Score relevance
                progress.add_task("Scoring relevance...", total=None)
                papers = score_relevance(papers, project, router, research_goal=research_goal)
                papers = [p for p in papers if p.relevance_score >= cfg.arxiv.relevance_threshold]
                papers.sort(key=lambda p: -p.relevance_score)

                if papers:
                    console.print(f"  [dim]{len(papers)} new relevant papers, summarizing...[/dim]")
                    progress.add_task("Summarizing papers...", total=None)
                    papers = summarize_papers(papers, project, router, cfg.arxiv.relevance_threshold)

        # Write individual Reference pages for NEW papers
        for p in papers:
            if p.summary:
                write_paper_reference(
                    project_path=project.path,
                    paper=p,
                    project_name=project_name,
                )
                ref_count += 1

        if ref_count:
            console.print(f"  [green]New reference pages created:[/green] {ref_count}")
    else:
        console.print("  [dim]--vault-only: skipping ArXiv/Scholar search[/dim]")

    # ---------------------------------------------------------------
    # Step 3: Combine vault + new papers → organized Reference.md
    # ---------------------------------------------------------------

    # Read existing Reference.md if present
    existing_ref_path = project.path / "Reference.md"
    existing_content = ""
    if existing_ref_path.exists():
        try:
            raw = existing_ref_path.read_text(encoding="utf-8")
            if raw.startswith("---"):
                end = raw.find("---", 3)
                if end != -1:
                    existing_content = raw[end + 3:].strip()
                else:
                    existing_content = raw
            else:
                existing_content = raw
            console.print(f"  [dim]Existing Reference.md found ({len(existing_content)} chars), will merge[/dim]")
        except OSError:
            existing_content = ""

    # Build new paper entries for the organizer
    new_paper_entries = []
    for p in papers:
        wikilink = p.filename_stem
        source_tag = f"[{p.source}]" if p.source != "arxiv" else ""
        brief = ""
        if p.summary:
            for line in p.summary.splitlines():
                s = line.strip()
                if s and not s.startswith("#") and not s.startswith("[") and not s.startswith("**"):
                    brief = s[:200]
                    break
        entry = (
            f"- **{p.title}** {source_tag} ({p.published.year}, relevance: {p.relevance_score:.0f}/10)\n"
            f"  Wikilink: [[{wikilink}|{p.title}]]\n"
            f"  Authors: {', '.join(p.authors[:3])}\n"
            f"  Abstract: {p.abstract[:300]}\n"
        )
        if brief:
            entry += f"  AI Summary: {brief}\n"
        new_paper_entries.append(entry)

    # Combine: vault annotations first (higher priority — already read), then new papers
    all_entries = []
    if vault_entries:
        all_entries.append("=== PAPERS FROM YOUR VAULT (already read — highest priority) ===\n")
        all_entries.extend(vault_entries)
    if new_paper_entries:
        all_entries.append("\n=== NEW PAPERS FROM ARXIV/SCHOLAR ===\n")
        all_entries.extend(new_paper_entries)

    if not all_entries:
        console.print("  [yellow]No papers to organize.[/yellow]")
        return

    paper_list_text = "\n".join(all_entries)

    project_context = (
        f"Keywords: {', '.join(search_keywords)}\n"
        f"Ideas: {'; '.join(project.ideas[:5])}\n"
    )

    console.print(f"  [dim]Organizing {len(vault_annotations)} vault + {len(papers)} new papers into Reference.md...[/dim]")

    organize_prompt = REFERENCE_ORGANIZER_PROMPT.format(
        project_name=project_name,
        project_context=project_context,
        existing_reference=existing_content or "(no existing Reference.md)",
        paper_list=paper_list_text,
    )

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
        transient=True,
    ) as progress:
        progress.add_task("Generating organized Reference.md...", total=None)
        organized = router.generate(
            prompt=organize_prompt,
            role="thinker",
            max_tokens=8192,
        ).content

    # Write Reference.md
    output_path = write_reference_md(
        project_path=project.path,
        organized_content=organized,
        project_name=project_name,
    )

    if output_path.name == "Reference_AI_Draft.md":
        console.print(f"  [yellow]Existing Reference.md preserved[/yellow]")
        console.print(f"  [green]AI draft written to:[/green] {output_path}")
        console.print(f"  [dim]Review and merge manually into Reference.md[/dim]")
    else:
        console.print(f"  [green]Reference.md written to:[/green] {output_path}")

    # Update memory
    if papers:
        pctx = ProjectContext(project, cfg.output.context_file)
        pctx.record_arxiv_search([p.arxiv_id for p in papers])

    total = len(vault_annotations) + len(papers)
    console.print(f"\n  [bold green]Done![/bold green] {total} papers ({len(vault_annotations)} vault + {len(papers)} new) organized")

    # Print usage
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

        # --- Load ArXiv Digests (recent paper discoveries with summaries) ---
        digest_folder = cfg.output.arxiv_digest_folder if hasattr(cfg.output, 'arxiv_digest_folder') else "ArXiv_Digest"
        digest_text = _load_recent_digests(project.path, digest_folder)

        # --- Load Reference.md content (no wikilink resolution needed) ---
        ref_md_path = project.path / "Reference.md"
        ref_md_content = ""
        if ref_md_path.exists():
            try:
                raw = ref_md_path.read_text(encoding="utf-8")
                if raw.startswith("---"):
                    end = raw.find("---", 3)
                    if end != -1:
                        ref_md_content = raw[end + 3:].strip()
                    else:
                        ref_md_content = raw
                else:
                    ref_md_content = raw
            except OSError:
                pass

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
                digest_text=digest_text,
                ai_context=ai_context,
                analysis_folder=cfg.output.analysis_folder,
                reference_md_content=ref_md_content,
                on_step=on_step,
            )

        output_path = write_idea_analysis(
            project_path=project.path,
            analysis=analysis,
            folder_name=cfg.output.analysis_folder,
        )

        pctx.record_analysis()

        n_anns = len(related_anns)
        console.print(f"  [dim]Context: {n_anns} annotations, digests, "
                       f"{'with' if ai_context else 'no'} AI context[/dim]")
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


def _load_recent_digests(
    project_path: Path,
    folder_name: str = "ArXiv_Digest",
    max_files: int = 5,
) -> str:
    """Load recent ArXiv Digest files as context for chat.

    Reads the last N digest files (sorted by filename = date) and
    concatenates their content, stripping frontmatter.
    """
    digest_dir = project_path / folder_name
    if not digest_dir.exists():
        return "(no digests yet — run 'papers search' first)"

    # Sort by filename (YYYY-MM-DD.md) descending, take last N
    digest_files = sorted(digest_dir.glob("*.md"), reverse=True)[:max_files]

    if not digest_files:
        return "(no digests yet — run 'papers search' first)"

    parts = []
    for df in reversed(digest_files):  # chronological order (oldest first)
        try:
            text = df.read_text(encoding="utf-8")
        except OSError:
            continue

        # Strip frontmatter
        body = text
        if text.startswith("---"):
            end = text.find("---", 3)
            if end != -1:
                body = text[end + 3:].strip()

        parts.append(body)

    return "\n\n---\n\n".join(parts) if parts else "(no digests yet)"


def _extract_research_goal(ai_context: str) -> str:
    """Extract the Research Goal section from AI_Context.md content.

    Looks for the '## Research Goal' or '**Research Goal**' section
    and returns its content up to the next section heading.
    """
    if not ai_context:
        return ""

    import re

    # Try to find "## Research Goal" or "**Research Goal**" section
    # Match both markdown heading styles
    patterns = [
        r"##\s*Research Goal[:\s]*\n(.*?)(?=\n##|\n\*\*[A-Z]|\Z)",
        r"\*\*Research Goal\*\*[:\s]*\n?(.*?)(?=\n\*\*[A-Z]|\n##|\Z)",
        r"\d+\.\s*\*\*Research Goal\*\*[:\s]*\n?(.*?)(?=\n\d+\.\s*\*\*|\n##|\Z)",
    ]

    for pattern in patterns:
        match = re.search(pattern, ai_context, re.DOTALL | re.IGNORECASE)
        if match:
            goal = match.group(1).strip()
            if goal:
                return goal

    return ""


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
OVERRIDE: You are now in CHAT mode. Ignore any prior instructions about providing pseudocode, deriving objectives, or writing formal analyses. This is a casual research conversation.

You are an AI research advisor having a conversation with a PhD student. You have deep context about their project loaded below.

PROJECT: {project_name}

AI CONTEXT (comprehensive project summary):
{ai_context}

PAPER ORGANIZATION (Reference.md):
{reference_md}

RECENT ARXIV DIGESTS (latest paper discoveries):
{arxiv_digests}

IMPORTANT GUIDELINES FOR CHAT:
- This is a CONVERSATION, not a report. Answer what is asked — nothing more.
- Be concise. If the student asks a simple question, give a short answer.
- Do NOT provide code (Python, pseudocode, etc.) unless explicitly asked.
- Do NOT write full mathematical derivations unless explicitly asked.
- Reference specific papers using [[wikilinks]] when relevant.
- Use $inline$ LaTeX only when math notation genuinely helps clarity.
- Build on the researcher's existing ideas — don't start from scratch.
- Be honest about weaknesses and limitations.
- If you're unsure, say so rather than going off on tangents.
"""


@cli.command()
@click.option("-p", "--project", "project_name", required=True, help="Project name")
@click.option("--role", default="thinker", help="LLM role to use (default: thinker)")
@click.pass_context
def chat(ctx, project_name, role):
    """Interactive research discussion with project context loaded."""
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

    # Load context — simplified: AI_Context + Reference.md + recent digests
    pctx = ProjectContext(project, cfg.output.context_file)
    ai_context = pctx.get_context_for_prompt()

    # Reference.md — paper organization with wikilinks (capped)
    ref_path = project.path / "Reference.md"
    ref_text = "(no Reference.md)"
    if ref_path.exists():
        try:
            raw = ref_path.read_text(encoding="utf-8")
            # Strip frontmatter
            if raw.startswith("---"):
                end = raw.find("---", 3)
                if end != -1:
                    ref_text = raw[end + 3:].strip()[:3000]
                else:
                    ref_text = raw[:3000]
            else:
                ref_text = raw[:3000]
        except OSError:
            pass

    # Recent ArXiv digests — last 5 search results with summaries
    digest_folder = cfg.output.arxiv_digest_folder if hasattr(cfg.output, 'arxiv_digest_folder') else "ArXiv_Digest"
    digest_text = _load_recent_digests(project.path, digest_folder)

    # Build system prompt
    system = CHAT_SYSTEM_PROMPT.format(
        project_name=project_name,
        ai_context=ai_context or "(not yet generated — run 'memory update' first)",
        reference_md=ref_text,
        arxiv_digests=digest_text,
    )

    # Stats
    console.print(f"  [dim]Context: AI_Context + Reference.md + recent digests, role: {role}[/dim]")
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
                ai_context = pctx.get_context_for_prompt()
                digest_text = _load_recent_digests(project.path, digest_folder)
                # Rebuild system prompt
                system = CHAT_SYSTEM_PROMPT.format(
                    project_name=project_name,
                    ai_context=ai_context or "(not yet generated)",
                    reference_md=ref_text,
                    arxiv_digests=digest_text,
                )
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

        # Add to conversation history
        history.append({"role": "user", "content": user_input})

        # Generate response using native multi-turn
        try:
            with Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                console=console,
                transient=True,
            ) as progress:
                progress.add_task("Thinking...", total=None)
                response = router.generate_chat(
                    messages=history,
                    role=current_role,
                    max_tokens=4096,
                    system_prompt=system,
                )

            assistant_msg = response.content
            history.append({"role": "assistant", "content": assistant_msg})

            # Render as markdown in terminal (use /save to export raw markdown)
            console.print()
            console.print(Markdown(assistant_msg))
            console.print()

        except Exception as e:
            console.print(f"  [red]Error: {e}[/red]")
            history.pop()  # Remove the failed user message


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
            abstract = abstract_match.group(1).strip()
            text = f"ArXiv Paper: {title}\n\nAbstract: {abstract}"
        label = f"ArXiv paper {arxiv_match.group(1)}"
    else:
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
