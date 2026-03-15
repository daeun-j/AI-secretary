from __future__ import annotations

from datetime import datetime
from pathlib import Path

import click
from rich.console import Console
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table

from ai_secretary.config import DEFAULT_CONFIG_PATH, Config, ProjectConfig, init_config, load_config, save_config

console = Console()


def _latex_to_unicode(text: str) -> str:
    """Convert LaTeX math ($..$ and $$..$$) in text to Unicode approximations."""
    import re
    try:
        import flatlatex
        converter = flatlatex.converter()
        converter.allow_zw = False
    except ImportError:
        return text

    # Operators that flatlatex doesn't handle — replace before conversion
    _OPERATOR_MAP = {
        r'\log': 'log', r'\exp': 'exp', r'\sin': 'sin', r'\cos': 'cos',
        r'\tan': 'tan', r'\min': 'min', r'\max': 'max', r'\sup': 'sup',
        r'\inf': 'inf', r'\lim': 'lim', r'\det': 'det', r'\dim': 'dim',
        r'\arg': 'arg', r'\tanh': 'tanh', r'\sinh': 'sinh', r'\cosh': 'cosh',
        r'\softmax': 'softmax', r'\text': '', r'\mathrm': '', r'\operatorname': '',
    }

    def _convert(match: re.Match) -> str:
        latex = match.group(1)
        # Pre-process: replace text-mode operators
        for cmd, repl in _OPERATOR_MAP.items():
            latex = latex.replace(cmd, repl)
        try:
            return converter.convert(latex)
        except Exception:
            return match.group(0)

    # Replace $$...$$ (display math) first, then $...$ (inline math)
    text = re.sub(r'\$\$(.+?)\$\$', _convert, text, flags=re.DOTALL)
    text = re.sub(r'(?<!\$)\$([^\$]+?)\$(?!\$)', _convert, text)
    return text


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


def _get_obsidian_cli(config: Config):
    from ai_secretary.vault.obsidian_cli import ObsidianCLI
    return ObsidianCLI(config.vault_path, config.vault_name)


def _print_usage(router) -> None:
    """Print a concise usage summary after a command finishes."""
    console.print(f"\n[dim]{router.usage.summary()}[/dim]")


def _phase_style(phase: str) -> str:
    """Return Rich style for a project phase."""
    styles = {
        "Exploring": "dim cyan",
        "Formulating": "cyan",
        "Implementing": "blue",
        "Experimenting": "magenta",
        "Writing": "yellow",
        "Under Review": "bold yellow",
        "Revising": "bold red",
        "Paused": "dim",
        "Done": "bold green",
    }
    return styles.get(phase, "white")


def _count_paper_statuses(ref_dir: Path) -> dict[str, int]:
    """Count papers by status in a Reference/ folder."""
    import yaml
    counts = {"AI-Summarized": 0, "to read": 0, "Reading": 0, "Complete": 0, "Skipped": 0}
    if not ref_dir.exists():
        return counts
    for f in ref_dir.glob("*.md"):
        try:
            content = f.read_text(encoding="utf-8")
            if content.startswith("---"):
                end = content.find("---", 3)
                if end != -1:
                    meta = yaml.safe_load(content[3:end]) or {}
                    status = meta.get("status", "AI-Summarized")
                    if status in counts:
                        counts[status] += 1
                    else:
                        counts["AI-Summarized"] += 1
        except (OSError, yaml.YAMLError):
            continue
    # Also check Complete/ subfolder
    complete_dir = ref_dir / "Complete"
    if complete_dir.exists():
        for f in complete_dir.glob("*.md"):
            counts["Complete"] += 1
    return counts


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


@config.command("chat")
@click.option("--backend", type=click.Choice(["api", "gemini", "claude"], case_sensitive=False), default=None, help="Set default chat backend")
@click.option("--evaluate-primary", type=click.Choice(["api", "gemini", "claude"], case_sensitive=False), default=None, help="Set evaluate mode answerer")
@click.option("--evaluate-secondary", type=click.Choice(["api", "gemini", "claude"], case_sensitive=False), default=None, help="Set evaluate mode critic")
@click.pass_context
def config_chat(ctx, backend, evaluate_primary, evaluate_secondary):
    """Show or change chat backend settings."""
    from ai_secretary.config import save_config
    cfg = _get_config(ctx.obj.get("config_path"))

    # If no flags, just show current settings
    if not any([backend, evaluate_primary, evaluate_secondary]):
        table = Table(title="Chat Backend Settings")
        table.add_column("Setting", style="cyan")
        table.add_column("Value", style="white")
        table.add_row("Default Backend", cfg.chat.default_backend)
        table.add_row("Evaluate Primary", cfg.chat.evaluate_primary)
        table.add_row("Evaluate Secondary", cfg.chat.evaluate_secondary)
        table.add_row("Claude Tools", ", ".join(cfg.chat.claude_tools[:4]) + "...")
        table.add_row("Gemini Approval", cfg.chat.gemini_approval_mode)
        console.print(table)
        console.print("\n[dim]Change with: ai-secretary config chat --backend claude --evaluate-secondary api[/dim]")
        return

    # Apply changes
    changed = []
    if backend:
        cfg.chat.default_backend = backend
        changed.append(f"default_backend → {backend}")
    if evaluate_primary:
        cfg.chat.evaluate_primary = evaluate_primary
        changed.append(f"evaluate_primary → {evaluate_primary}")
    if evaluate_secondary:
        cfg.chat.evaluate_secondary = evaluate_secondary
        changed.append(f"evaluate_secondary → {evaluate_secondary}")

    save_config(cfg, ctx.obj.get("config_path"))
    for c in changed:
        console.print(f"  [green]Updated:[/green] {c}")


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

        previous, _ = _read_previous_analysis(project.path, cfg.output.analysis_folder)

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

    _print_usage(router)


@cli.command()
@click.pass_context
def dashboard(ctx):
    """Show research portfolio overview."""
    from datetime import datetime
    import json
    from collections import Counter

    cfg = _get_config(ctx.obj.get("config_path"))
    reader = _get_vault_reader(cfg)

    project_names = reader.discover_projects()
    _exclude = {"idea", "99. archive"}
    project_names = [n for n in project_names if n.lower() not in _exclude]

    if not project_names:
        console.print("[yellow]No projects found.[/yellow]")
        return

    now = datetime.now()

    # Gather data for all projects
    projects_data = []
    phase_counter = Counter()

    for name in project_names:
        try:
            project = reader.read_project(name)
        except Exception:
            projects_data.append({"name": name, "error": True})
            continue

        phase = project.phase or "Unknown"
        phase_counter[phase] += 1

        # Count files in folders
        ref_dir = project.path / "Reference"
        papers = len(list(ref_dir.glob("*.md"))) if ref_dir.exists() else 0

        digest_dir = project.path / cfg.output.arxiv_digest_folder
        digests = len(list(digest_dir.glob("*.md"))) if digest_dir.exists() else 0

        analysis_dir = project.path / cfg.output.analysis_folder
        analyses = len(list(analysis_dir.glob("*.md"))) if analysis_dir.exists() else 0

        disc_dir = project.path / cfg.output.discussion_folder
        chats = len(list(disc_dir.glob("*.md"))) if disc_dir.exists() else 0

        # Open questions
        q_path = project.path / cfg.output.questions_file
        open_questions = 0
        if q_path.exists():
            try:
                open_questions = q_path.read_text(encoding="utf-8").count("- [ ]")
            except OSError:
                pass

        # Deadline info
        deadline_days = None
        target = ""
        dl_type = ""
        if project.deadline and project.deadline.deadline:
            target = project.deadline.target_conference or ""
            dl_type = project.deadline.deadline_type or ""
            deadline_days = project.deadline.days_remaining

        projects_data.append({
            "name": name,
            "phase": phase,
            "target": target,
            "dl_type": dl_type,
            "deadline_days": deadline_days,
            "papers": papers,
            "digests": digests,
            "analyses": analyses,
            "chats": chats,
            "questions": open_questions,
            "error": False,
        })

    console.print()

    # ── Section 1: Project Overview ──
    t1 = Table(title="Research Portfolio", title_style="bold cyan", show_lines=False)
    t1.add_column("Project", style="white", min_width=20)
    t1.add_column("Phase", style="cyan", min_width=12)
    t1.add_column("Conference", style="white")
    t1.add_column("Deadline", style="white")

    for d in projects_data:
        if d.get("error"):
            t1.add_row(d["name"], "[red]error[/red]", "", "")
            continue

        phase_style = _phase_style(d["phase"])
        phase_display = f"[{phase_style}]{d['phase']}[/{phase_style}]"

        conf = d["target"]
        if conf and d["dl_type"]:
            conf += f" [dim]({d['dl_type']})[/dim]"

        dl = ""
        days = d["deadline_days"]
        if days is not None:
            if days < 0:
                dl = f"[dim]{abs(days)}d past[/dim]"
            elif days == 0:
                dl = "[bold red]TODAY[/bold red]"
            elif days <= 7:
                dl = f"[bold red]{days}d left[/bold red]"
            elif days <= 14:
                dl = f"[yellow]{days}d left[/yellow]"
            elif days <= 30:
                dl = f"{days}d left"
            else:
                dl = f"[dim]{days}d left[/dim]"

        t1.add_row(d["name"], phase_display, conf, dl)

    console.print(t1)
    console.print()

    # ── Section 2: Research Stats ──
    t2 = Table(title="Research Stats", title_style="bold cyan", show_lines=False)
    t2.add_column("Project", style="white", min_width=20)
    t2.add_column("Papers", justify="right")
    t2.add_column("Digests", justify="right")
    t2.add_column("Analyses", justify="right")
    t2.add_column("Chats", justify="right")
    t2.add_column("Questions", justify="right")

    totals = {"papers": 0, "digests": 0, "analyses": 0, "chats": 0, "questions": 0}

    for d in projects_data:
        if d.get("error"):
            t2.add_row(d["name"], *["—"] * 5)
            continue

        for k in totals:
            totals[k] += d[k]

        def _val(n):
            return "[dim]0[/dim]" if n == 0 else str(n)

        t2.add_row(
            d["name"],
            _val(d["papers"]), _val(d["digests"]), _val(d["analyses"]),
            _val(d["chats"]), _val(d["questions"]),
        )

    # Totals row
    t2.add_section()
    t2.add_row(
        "[bold]Total[/bold]",
        f"[bold]{totals['papers']}[/bold]",
        f"[bold]{totals['digests']}[/bold]",
        f"[bold]{totals['analyses']}[/bold]",
        f"[bold]{totals['chats']}[/bold]",
        f"[bold]{totals['questions']}[/bold]",
    )

    console.print(t2)
    console.print()

    # ── Section 3: Summary ──
    # Phase distribution
    phase_parts = [f"{count} {phase}" for phase, count in phase_counter.most_common()]
    console.print(f"  [dim]Phases:[/dim] {', '.join(phase_parts)}")

    # Ideas pipeline
    idea_dir = Path(cfg.vault_path) / "Project" / "idea" / "potential"
    idea_count = 0
    if idea_dir.exists():
        idea_count = len([f for f in idea_dir.glob("*.md") if not f.name.startswith(".")])
    console.print(f"  [dim]Ideas Pipeline:[/dim] {idea_count} potential")

    # Per-project keywords from config (vault projects)
    vault_project_set = {n.lower() for n in project_names}
    shown_kw = False
    for pname, pcfg in cfg.projects.items():
        if pname.lower() not in vault_project_set:
            continue
        kws = pcfg.main_keywords + pcfg.extra_keywords
        if kws:
            if not shown_kw:
                console.print()
                console.print("  [bold cyan]Project Keywords[/bold cyan]")
                shown_kw = True
            console.print(f"  [dim]{pname}:[/dim] {', '.join(kws)}")

    # Interest keywords from config
    if cfg.interests:
        console.print()
        console.print("  [bold cyan]Interest Keywords[/bold cyan]")
        for iname, icfg in cfg.interests.items():
            kws = icfg.main_keywords + icfg.extra_keywords
            if kws:
                console.print(f"  [dim]{iname}:[/dim] {', '.join(kws)}")

    console.print()


@cli.group()
@click.pass_context
def report(ctx):
    """Generate daily, weekly, and monthly reports."""
    pass


@report.command("daily")
@click.pass_context
def report_daily(ctx):
    """Generate daily morning report."""
    import json
    from datetime import datetime

    cfg = _get_config(ctx.obj.get("config_path"))
    reader = _get_vault_reader(cfg)

    project_names = reader.discover_projects()
    _exclude = {"idea", "99. archive"}
    project_names = [n for n in project_names if n.lower() not in _exclude]

    if not project_names:
        console.print("[yellow]No projects found.[/yellow]")
        return

    now = datetime.now()
    today_str = now.strftime("%Y-%m-%d")
    day_long = now.strftime("%A, %B %-d, %Y")

    # Phase priority order for sorting (lower = higher priority in display)
    _PHASE_ORDER = {
        "Writing": 0,
        "Under Review": 1,
        "Revising": 2,
        "Experimenting": 3,
        "Implementing": 4,
        "Formulating": 5,
        "Exploring": 6,
        "Paused": 7,
        "Done": 8,
    }

    # Gather data per project
    projects_data = []

    for pname in project_names:
        try:
            project = reader.read_project(pname)
        except Exception:
            projects_data.append({
                "name": pname,
                "error": True,
                "phase": "Unknown",
                "deadline_days": None,
                "target": "",
                "dl_type": "",
                "paper_counts": {"AI-Summarized": 0, "to read": 0, "Reading": 0, "Complete": 0, "Skipped": 0},
                "last_search_days": None,
                "last_analysis_days": None,
                "has_context": False,
                "context_stale": False,
                "open_questions": 0,
            })
            continue

        phase = project.phase or "Unknown"

        # Paper status counts
        ref_dir = project.path / "Reference"
        paper_counts = _count_paper_statuses(ref_dir)

        # Recent activity from state file
        last_search_days = None
        last_analysis_days = None
        state_path = project.path / ".ai_secretary_state.json"
        if state_path.exists():
            try:
                state = json.loads(state_path.read_text(encoding="utf-8"))
                if state.get("last_arxiv_search"):
                    last_search_dt = datetime.fromisoformat(state["last_arxiv_search"])
                    last_search_days = (now - last_search_dt).days
                if state.get("last_analysis"):
                    last_analysis_dt = datetime.fromisoformat(state["last_analysis"])
                    last_analysis_days = (now - last_analysis_dt).days
            except (OSError, json.JSONDecodeError, ValueError):
                pass

        # Context staleness (mtime of AI_Context file)
        context_path = project.path / cfg.output.context_file
        has_context = context_path.exists()
        context_stale = False
        if has_context:
            try:
                import os
                context_mtime = datetime.fromtimestamp(os.path.getmtime(context_path))
                context_stale = (now - context_mtime).days > 7
            except OSError:
                pass

        # Open questions count
        open_questions = 0
        q_path = project.path / cfg.output.questions_file
        if q_path.exists():
            try:
                open_questions = q_path.read_text(encoding="utf-8").count("- [ ]")
            except OSError:
                pass

        # Deadline info
        deadline_days = None
        target = ""
        dl_type = ""
        if project.deadline and project.deadline.deadline:
            target = project.deadline.target_conference or ""
            dl_type = project.deadline.deadline_type or ""
            deadline_days = project.deadline.days_remaining

        projects_data.append({
            "name": pname,
            "error": False,
            "phase": phase,
            "deadline_days": deadline_days,
            "target": target,
            "dl_type": dl_type,
            "paper_counts": paper_counts,
            "last_search_days": last_search_days,
            "last_analysis_days": last_analysis_days,
            "has_context": has_context,
            "context_stale": context_stale,
            "open_questions": open_questions,
        })

    # Sort: projects with deadlines first (ascending days), then by phase activity
    def _sort_key(d):
        has_deadline = d["deadline_days"] is not None
        days = d["deadline_days"] if has_deadline else 9999
        phase_rank = _PHASE_ORDER.get(d["phase"], 5)
        return (not has_deadline, days, phase_rank)

    projects_data.sort(key=_sort_key)

    # ── Build Markdown Report ──

    lines = []
    lines.append("---")
    lines.append(f"date: {today_str}")
    lines.append("type: daily-report")
    lines.append("tags: [ai-generated, report, daily]")
    lines.append("---")
    lines.append(f"# Daily Report — {day_long}")
    lines.append("")

    # Calendar events
    from ai_secretary.calendar import get_todays_events, format_events_for_report, is_available as cal_available
    cal_events = []
    if cal_available():
        cal_events = get_todays_events()
        cal_section = format_events_for_report(cal_events)
        if cal_section:
            lines.append(cal_section)

    # Deadlines section
    deadline_projects = [d for d in projects_data if d["deadline_days"] is not None and not d.get("error")]
    if deadline_projects:
        lines.append("## Deadlines")
        for d in deadline_projects:
            days = d["deadline_days"]
            conf = d["target"]
            dl = d["dl_type"]
            conf_str = conf
            if dl:
                conf_str += f" ({dl})"
            if days < 0:
                days_str = f"{abs(days)} days past"
            elif days == 0:
                days_str = "TODAY"
            else:
                days_str = f"{days} days left"
            lines.append(f"- **{conf_str}** — {days_str} — {d['name']} ({d['phase']})")
        lines.append("")

    # Project Priorities section
    lines.append("## Project Priorities")
    lines.append("> Sorted by deadline urgency, then by phase activity level")
    lines.append("")

    for i, d in enumerate(projects_data, 1):
        if d.get("error"):
            lines.append(f"### {i}. {d['name']}")
            lines.append("- **Note**: Could not read project data")
            lines.append("")
            continue

        lines.append(f"### {i}. {d['name']}")
        lines.append(f"- **Phase**: {d['phase']}")

        # Target/deadline line
        if d["target"]:
            conf_str = d["target"]
            if d["dl_type"]:
                conf_str += f" ({d['dl_type']}"
                if d["deadline_days"] is not None:
                    conf_str += f", {d['deadline_days']}d left"
                conf_str += ")"
            lines.append(f"- **Target**: {conf_str}")

        # Papers line
        pc = d["paper_counts"]
        total_papers = sum(pc.values())
        if total_papers == 0:
            lines.append("- **Papers**: 0")
        else:
            parts = []
            if pc["AI-Summarized"] > 0:
                parts.append(f"{pc['AI-Summarized']} summarized")
            if pc["to read"] > 0:
                parts.append(f"{pc['to read']} to read")
            if pc["Reading"] > 0:
                parts.append(f"{pc['Reading']} reading")
            if pc["Complete"] > 0:
                parts.append(f"{pc['Complete']} complete")
            if pc["Skipped"] > 0:
                parts.append(f"{pc['Skipped']} skipped")
            lines.append(f"- **Papers**: {', '.join(parts)}")

        # Recent activity line
        activity_parts = []
        if d["last_search_days"] is not None:
            activity_parts.append(f"Last search {d['last_search_days']}d ago")
        if d["last_analysis_days"] is not None:
            activity_parts.append(f"last analysis {d['last_analysis_days']}d ago")
        if activity_parts:
            lines.append(f"- **Recent**: {', '.join(activity_parts)}")

        # Notes
        if not d["has_context"]:
            lines.append(f"- **Note**: No AI context yet — run `memory update`")
        elif d["context_stale"]:
            lines.append(f"- **Note**: AI context is stale (>7 days) — run `memory update`")

        if d["open_questions"] > 0:
            lines.append(f"- **Open Questions**: {d['open_questions']}")

        lines.append("")

    # Papers Overview table
    lines.append("## Papers Overview")
    lines.append("| Project | AI-Summarized | To Read | Reading | Complete | Skipped |")
    lines.append("|---------|--------------|---------|---------|----------|---------|")
    for d in projects_data:
        if d.get("error"):
            lines.append(f"| {d['name']} | — | — | — | — | — |")
            continue
        pc = d["paper_counts"]
        short_name = d["name"][:20] + ("..." if len(d["name"]) > 20 else "")
        lines.append(
            f"| {short_name} | {pc['AI-Summarized']} | {pc['to read']} | "
            f"{pc['Reading']} | {pc['Complete']} | {pc['Skipped']} |"
        )
    lines.append("")

    # Suggested Actions
    actions = []

    # Search overdue (>7 days)
    overdue_search = [d["name"] for d in projects_data if not d.get("error") and (
        d["last_search_days"] is None or d["last_search_days"] > 7
    )]
    if overdue_search:
        if len(overdue_search) == len([d for d in projects_data if not d.get("error")]):
            actions.append("Run paper search — all projects overdue (>7 days since last search)")
        else:
            names = ", ".join(overdue_search[:3])
            if len(overdue_search) > 3:
                names += f" (+{len(overdue_search) - 3} more)"
            actions.append(f"Run paper search for: {names}")

    # No AI context
    no_context = [d["name"] for d in projects_data if not d.get("error") and not d["has_context"]]
    for pname in no_context:
        actions.append(f"Generate AI context for {pname}")

    # Stale context
    stale_context = [d["name"] for d in projects_data if not d.get("error") and d["has_context"] and d["context_stale"]]
    for pname in stale_context:
        actions.append(f"Refresh AI context for {pname} (stale >7 days)")

    # Papers to read
    to_read = [(d["name"], d["paper_counts"]["to read"]) for d in projects_data if not d.get("error") and d["paper_counts"]["to read"] > 0]
    for pname, count in to_read:
        actions.append(f"Read {count} queued paper(s) for {pname}")

    # Urgent deadlines (<14 days)
    urgent = [d for d in projects_data if not d.get("error") and d["deadline_days"] is not None and 0 <= d["deadline_days"] < 14]
    for d in urgent:
        actions.append(f"Focus on {d['name']} — deadline in {d['deadline_days']} days")

    if actions:
        lines.append("## Suggested Actions")
        for action in actions:
            lines.append(f"- [ ] {action}")
        lines.append("")

    # Reading list items (from current week's reading list)
    from ai_secretary.interests import get_current_reading_list
    _, reading_items = get_current_reading_list(Path(cfg.vault_path))
    unchecked = [item for item in reading_items if not item["checked"]]
    if unchecked:
        lines.append("## Today's Reading")
        lines.append("> From this week's reading list — unchecked items:\n")
        for item in unchecked[:5]:  # show top 5
            category_str = f" *({item['category']})*" if item["category"] else ""
            lines.append(f"- [ ] {item['title']}{category_str}")
        lines.append("")

    report_content = "\n".join(lines)

    # Write to vault
    report_dir = Path(cfg.vault_path) / "1. Report" / "1.Daily"
    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / f"{today_str}.md"
    report_path.write_text(report_content, encoding="utf-8")

    # Terminal summary
    phase_counts: dict[str, int] = {}
    for d in projects_data:
        if not d.get("error"):
            phase_counts[d["phase"]] = phase_counts.get(d["phase"], 0) + 1

    phase_summary = ", ".join(f"{v} {k}" for k, v in sorted(phase_counts.items(), key=lambda x: _PHASE_ORDER.get(x[0], 5)))

    deadline_summary_parts = []
    for d in deadline_projects[:3]:
        deadline_summary_parts.append(f"{d['target']} {d['deadline_days']}d ({d['name'][:12]})")
    deadline_summary = ", ".join(deadline_summary_parts) if deadline_summary_parts else "None"

    reading_msg = f", {len(unchecked)} papers to read" if unchecked else ""

    console.print(f"\n[bold]Daily Report — {day_long}[/bold]")
    console.print(f"  [dim]Deadlines:[/dim] {deadline_summary}")
    console.print(f"  [dim]Projects:[/dim] {len(projects_data)} ({phase_summary})")
    console.print(f"  [dim]Suggested:[/dim] {len(actions)} action(s){reading_msg}")

    # Show calendar in terminal
    if cal_events:
        from ai_secretary.calendar import format_events_for_terminal
        console.print(f"  [bold]Schedule:[/bold]")
        console.print(format_events_for_terminal(cal_events))

    console.print(f"  [dim]Saved to:[/dim] {report_path}")
    console.print()


@report.command("reading-list")
@click.pass_context
def report_reading_list(ctx):
    """Generate weekly reading list using interest profile + web search."""
    from ai_secretary.interests import generate_reading_list, load_interest_profile
    from ai_secretary.chat.backend import create_backend

    cfg = _get_config(ctx.obj.get("config_path"))
    reader = _get_vault_reader(cfg)
    vault_path = Path(cfg.vault_path)

    project_names = [n for n in reader.discover_projects() if n.lower() not in {"idea", "99. archive"}]

    # Gather keywords, deadlines, and phases
    project_keywords = {}
    project_deadlines = {}
    project_phases = {}
    for pname in project_names:
        pcfg = cfg.projects.get(pname)
        if pcfg:
            project_keywords[pname] = pcfg.main_keywords + pcfg.extra_keywords
        try:
            project = reader.read_project(pname)
            if project.phase:
                project_phases[pname] = project.phase
            if project.deadline and project.deadline.days_remaining is not None:
                days = project.deadline.days_remaining
                conf = project.deadline.target_conference or "unknown"
                project_deadlines[pname] = f"{conf} in {days}d ({project.deadline.deadline_type})"
        except Exception:
            pass

    if not load_interest_profile():
        console.print("[yellow]No interest profile yet. Generating one first...[/yellow]")
        from ai_secretary.interests import generate_interest_profile
        backend = create_backend("claude", cfg)
        if not backend.is_available():
            console.print("[red]Claude CLI not found.[/red]")
            return
        generate_interest_profile(vault_path, project_names, project_keywords, backend, vault_path)

    # Generate reading list
    backend = create_backend("claude", cfg)
    if not backend.is_available():
        console.print("[red]Claude CLI not found.[/red]")
        return

    console.print("[bold cyan]Generating weekly reading list...[/bold cyan]")
    console.print("[dim]Searching for papers via Claude CLI (this may take a moment)...[/dim]")

    # Gather interest keywords
    interest_keywords = {}
    for iname, icfg in cfg.interests.items():
        kws = icfg.main_keywords + icfg.extra_keywords
        if kws:
            interest_keywords[iname] = kws

    content = generate_reading_list(
        vault_path, project_names, project_keywords, project_deadlines,
        backend, vault_path,
        project_phases=project_phases,
        interest_keywords=interest_keywords,
    )

    # Write to vault
    now = datetime.now()
    week_num = now.isocalendar()[1]
    output_dir = vault_path / "1. Report" / "Reading_List"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"{now.strftime('%Y')}-W{week_num:02d}.md"
    output_path.write_text(content, encoding="utf-8")

    console.print(f"\n[green]Reading list saved to:[/green] {output_path}")

    # Show summary
    from rich.markdown import Markdown
    console.print()
    console.print(Markdown(content))


@cli.group()
@click.pass_context
def profile(ctx):
    """Manage research interest profile."""
    pass


@profile.command("update")
@click.option("--full", is_flag=True, help="Generate fresh profile (not incremental)")
@click.pass_context
def profile_update(ctx, full):
    """Update research interest profile from reading history."""
    from ai_secretary.interests import (
        generate_interest_profile,
        update_interest_profile,
        load_interest_profile,
        INTEREST_PROFILE_PATH,
    )
    from ai_secretary.chat.backend import create_backend

    cfg = _get_config(ctx.obj.get("config_path"))
    reader = _get_vault_reader(cfg)
    vault_path = Path(cfg.vault_path)

    # Get project names and keywords
    project_names = [n for n in reader.discover_projects() if n.lower() not in {"idea", "99. archive"}]
    project_keywords = {}
    for pname, pcfg in cfg.projects.items():
        project_keywords[pname] = pcfg.main_keywords + pcfg.extra_keywords

    # Use Claude CLI backend
    backend = create_backend("claude", cfg)
    if not backend.is_available():
        console.print("[red]Claude CLI not found. Install it to use profile features.[/red]")
        return

    console.print("[bold cyan]Updating research interest profile...[/bold cyan]")

    if full or not load_interest_profile():
        console.print("[dim]Generating fresh profile from reading history...[/dim]")
        profile_text = generate_interest_profile(
            vault_path, project_names, project_keywords, backend, vault_path,
        )
    else:
        console.print("[dim]Incremental update from recent reading...[/dim]")
        profile_text = update_interest_profile(
            vault_path, project_names, project_keywords, backend, vault_path,
        )

    console.print(f"\n[green]Profile saved to:[/green] {INTEREST_PROFILE_PATH}")
    # Show first few lines
    lines = profile_text.strip().split("\n")[:10]
    for line in lines:
        console.print(f"  [dim]{line}[/dim]")
    if len(profile_text.strip().split("\n")) > 10:
        console.print(f"  [dim]... ({len(profile_text.strip().split(chr(10)))} lines total)[/dim]")


@profile.command("show")
@click.pass_context
def profile_show(ctx):
    """Show current research interest profile."""
    from ai_secretary.interests import load_interest_profile, INTEREST_PROFILE_PATH
    from rich.markdown import Markdown

    profile_data = load_interest_profile()
    if not profile_data:
        console.print("[yellow]No interest profile yet. Run 'profile update' to generate one.[/yellow]")
        return

    console.print(f"[dim]Profile: {INTEREST_PROFILE_PATH}[/dim]\n")
    console.print(Markdown(profile_data))


@cli.group()
@click.pass_context
def ticktick(ctx):
    """TickTick integration (tasks, focus tracking)."""
    pass


@ticktick.command("setup")
@click.pass_context
def ticktick_setup(ctx):
    """Set up TickTick OAuth authentication."""
    from ai_secretary.ticktick import setup_oauth, is_configured

    if is_configured():
        console.print("[green]TickTick is already configured.[/green]")
        if not click.confirm("Re-authorize?"):
            return

    console.print("[bold cyan]TickTick OAuth Setup[/bold cyan]")
    console.print("[dim]1. Go to https://developer.ticktick.com and create an app[/dim]")
    console.print("[dim]2. Set redirect URI to: http://localhost:18321/callback[/dim]")
    console.print("[dim]3. Copy your Client ID and Client Secret below[/dim]\n")

    client_id = click.prompt("Client ID")
    client_secret = click.prompt("Client Secret")

    if setup_oauth(client_id, client_secret):
        console.print("\n[green]TickTick connected successfully![/green]")
    else:
        console.print("\n[red]Setup failed. Check your credentials.[/red]")


@ticktick.command("reading")
@click.pass_context
def ticktick_reading(ctx):
    """Show tasks tagged 'Reading' from TickTick."""
    from ai_secretary.ticktick import get_tasks_by_tag, is_configured

    if not is_configured():
        console.print("[yellow]TickTick not configured. Run 'ticktick setup' first.[/yellow]")
        return

    tasks = get_tasks_by_tag("Reading")
    if not tasks:
        console.print("[dim]No tasks tagged 'Reading' found.[/dim]")
        return

    total_items = sum(len(t.get("items", [])) for t in tasks)
    console.print(f"[bold cyan]TickTick Reading List ({total_items} papers in {len(tasks)} tasks)[/bold cyan]\n")
    for t in tasks:
        priority_icon = {"5": "🔴", "3": "🟡", "1": "🔵"}.get(str(t["priority"]), "⚪")
        due = f" (due: {t['due_date'][:10]})" if t["due_date"] else ""
        items = t.get("items", [])
        if items:
            console.print(f"  {priority_icon} [bold]{t['title']}[/bold]{due} ({len(items)} papers)")
            for item in items:
                console.print(f"     [ ] {item}")
        else:
            console.print(f"  {priority_icon} {t['title']}{due}")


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
    console.print("[yellow]Note: 'papers search' is being replaced by 'report reading-list' which provides smarter, interest-aware paper recommendations.[/yellow]\n")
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

            # Skip papers that already have a Reference page
            ref_dir = project.path / "Reference"
            existing_refs = set()
            if ref_dir.exists():
                existing_refs = {f.stem for f in ref_dir.glob("*.md")}

            new_papers = [p for p in papers if p.filename_stem not in existing_refs]
            existing_count = len(papers) - len(new_papers)
            if existing_count:
                progress.update(task, description=f"Skipping {existing_count} already summarized...")

            # Only summarize new papers
            if new_papers:
                progress.update(task, description=f"Summarizing {len(new_papers)} new papers...")
                new_papers = summarize_papers(new_papers, project, router)

            # Combine: new (summarized) + existing (unsummarized but included in digest)
            all_papers = new_papers + [p for p in papers if p.filename_stem in existing_refs]

            progress.update(task, description="Finding connections...")
            relevant = [p for p in all_papers if p.relevance_score >= cfg.arxiv.relevance_threshold]
            connections = find_connections(relevant, project, router) if relevant else []

        # Write Reference pages for NEW summarized papers only
        from ai_secretary.vault.writer import write_paper_reference
        ref_count = 0
        for p in new_papers:
            if p.summary:
                write_paper_reference(
                    project_path=project.path,
                    paper=p,
                    project_name=pname,
                )
                ref_count += 1

        # Write digest (includes all papers — new and existing)
        output_path = write_arxiv_digest(
            project_path=project.path,
            project_name=pname,
            papers=new_papers,
            connections=connections,
            search_keywords=search_keywords,
            folder_name=cfg.output.arxiv_digest_folder,
        )

        # --- Check if new papers address open questions ---
        questions_path = project.path / cfg.output.questions_file
        if questions_path.exists():
            try:
                from ai_secretary.analysis.questions import parse_questions_file, check_questions_against_papers
                from ai_secretary.analysis.prompts import QUESTION_CHECK_PROMPT
                open_qs = [q for q in parse_questions_file(questions_path) if q.status == "open"]
                if open_qs:
                    digest_folder = cfg.output.arxiv_digest_folder if hasattr(cfg.output, 'arxiv_digest_folder') else "ArXiv_Digest"
                    fresh_digest = _load_recent_digests(project.path, digest_folder, max_files=1)
                    if fresh_digest:
                        matches = check_questions_against_papers(
                            open_qs, fresh_digest, router, QUESTION_CHECK_PROMPT,
                        )
                        if matches:
                            console.print(f"\n  [bold yellow]Papers may address your open questions:[/bold yellow]")
                            for q, evidence in matches:
                                console.print(f"    [cyan]Q:[/cyan] {q.text[:80]}")
                                console.print(f"    [dim]{evidence}[/dim]")
            except Exception:
                pass  # Question checking is best-effort

        # Update memory
        pctx.record_arxiv_search([p.arxiv_id for p in all_papers])

        # Print summary
        relevant_count = len([p for p in all_papers if p.relevance_score >= cfg.arxiv.relevance_threshold])
        console.print(f"  [green]Found {len(all_papers)} papers ({len(new_papers)} new, {existing_count} already in Reference/)[/green]")
        console.print(f"  [green]New reference pages created:[/green] {ref_count}")
        console.print(f"  [green]Digest written to:[/green] {output_path}")
        if connections:
            console.print(f"  [green]Connections found:[/green] {len(connections)}")

    _print_usage(router)


@papers.command("interests")
@click.option("-n", "--name", "interest_name", default=None, help="Specific interest name")
@click.option("--max-results", default=None, type=int, help="Max results per interest")
@click.pass_context
def papers_interests(ctx, interest_name, max_results):
    """Search papers for personal interests / future project ideas."""
    console.print("[yellow]Note: 'papers interests' is being replaced by 'report reading-list' which covers both project and interest papers.[/yellow]\n")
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

    _print_usage(router)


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


def _find_annotations_qmd(
    vault_path: Path,
    project_name: str,
    cfg,
    project,
) -> list:
    """Find relevant annotations using qmd semantic search, with keyword fallback.

    Uses qmd to search the Annotations/ folder semantically using the project's
    keywords. Falls back to keyword-based tag matching if qmd is unavailable.
    """
    from ai_secretary.vault.reader import parse_frontmatter

    # Build search query from project keywords
    project_cfg = cfg.projects.get(project_name)
    search_terms = [project_name]
    if project_cfg:
        search_terms.extend(project_cfg.main_keywords[:5])
        search_terms.extend(project_cfg.extra_keywords[:3])
    search_terms.extend(project.keywords[:5])
    query = " ".join(dict.fromkeys(search_terms))  # deduplicate, preserve order

    # Try qmd semantic search
    try:
        from ai_secretary.vault.obsidian_cli import ObsidianCLI
        ocli = ObsidianCLI(str(vault_path), vault_name=cfg.vault_name if hasattr(cfg, 'vault_name') else None)
        if ocli.qmd_available:
            results = ocli.semantic_search(query, mode="hybrid", n=20)
            if results:
                from ai_secretary.vault.models import Annotation
                anns = []
                for item in results:
                    item_path = item.get("path", "")
                    # Only include results from Annotations/
                    if "Annotations" not in item_path and "Annotation" not in item_path:
                        continue
                    file_path = Path(item_path)
                    if not file_path.is_absolute():
                        file_path = vault_path / file_path
                    if not file_path.exists():
                        continue
                    try:
                        text = file_path.read_text(encoding="utf-8")
                    except (OSError, UnicodeDecodeError):
                        continue
                    meta, body = parse_frontmatter(text)
                    tags = meta.get("tags", [])
                    if isinstance(tags, str):
                        tags = [tags]
                    # Extract brief summary
                    summary_lines = []
                    for line in body.splitlines()[:20]:
                        s = line.strip()
                        if s and not s.startswith("#") and not s.startswith("---"):
                            summary_lines.append(s)
                        if len(" ".join(summary_lines)) > 300:
                            break
                    anns.append(Annotation(
                        title=meta.get("title", file_path.stem),
                        path=file_path,
                        year=meta.get("year"),
                        tags=tags,
                        content_summary=" ".join(summary_lines)[:400],
                    ))
                if anns:
                    return anns
    except Exception:
        pass  # Fall through to keyword-based fallback

    # Fallback: keyword-based tag matching
    annotations = reader_module_annotations(vault_path, project_name, cfg, project)
    return annotations


def reader_module_annotations(vault_path, project_name, cfg, project):
    """Keyword-based annotation fallback when qmd is unavailable."""
    from ai_secretary.vault.reader import VaultReader
    reader = VaultReader(vault_path)
    annotations = reader.read_annotations()

    project_cfg = cfg.projects.get(project_name)
    match_keywords: set[str] = set()
    if project_cfg:
        match_keywords.update(k.lower() for k in project_cfg.main_keywords)
        match_keywords.update(k.lower() for k in project_cfg.extra_keywords)
    match_keywords.update(k.lower() for k in project.keywords[:20])
    match_keywords.update(w.lower() for w in project_name.split() if len(w) > 2)

    related_anns = []
    for _topic, anns in annotations.items():
        for ann in anns:
            if not ann.tags:
                continue
            ann_tags_lower = {t.lower() for t in ann.tags}
            if ann_tags_lower & match_keywords:
                related_anns.append(ann)
    return related_anns


@papers.command("reference")
@click.option("-p", "--project", "project_name", required=True, help="Project name")
@click.option("--max-results", default=100, type=int, help="Max results per query (default: 100)")
@click.option("--years", default=5, type=int, help="Search window in years (default: 5)")
@click.option("--vault-only", is_flag=True, help="Only use vault annotations, skip ArXiv/Scholar search")
@click.option("--backend", type=click.Choice(["api", "claude"], case_sensitive=False), default=None, help="Search backend (default: from config)")
@click.pass_context
def papers_reference(ctx, project_name, max_results, years, vault_only, backend):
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
    reader = _get_vault_reader(cfg)
    router = None  # lazy init — only create if needed for API mode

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

    backend_type = backend or cfg.chat.default_backend

    # ---------------------------------------------------------------
    # Claude CLI backend — single-pass literature search
    # ---------------------------------------------------------------
    if backend_type != "api" and not vault_only:
        from ai_secretary.chat.backend import create_backend
        from ai_secretary.interests import scan_all_vault_papers, load_interest_profile

        cli_backend = create_backend("claude", cfg)
        if not cli_backend.is_available():
            console.print("[yellow]Claude CLI not found, falling back to API mode.[/yellow]")
        else:
            import tempfile

            # Gather context
            profile = load_interest_profile()
            vault_papers = scan_all_vault_papers(Path(cfg.vault_path), [project_name])

            # Build dedup list
            existing_titles = "\n".join(f"- {vp.normalized}" for vp in vault_papers[:100])
            arxiv_ids = set()
            for vp in vault_papers:
                if vp.link:
                    import re as _re
                    match = _re.search(r"arxiv\.org/abs/(\d+\.\d+)", vp.link)
                    if match:
                        arxiv_ids.add(match.group(1))

            # Read existing Reference.md
            existing_ref_path = project.path / cfg.output.reference_file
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
                except OSError:
                    pass

            # Scan vault annotations for this project
            vault_annotations = _find_relevant_annotations(
                Path(cfg.vault_path), search_keywords + list(project.keywords[:10]), project_name,
            )
            vault_entries = []
            for ann in vault_annotations[:30]:
                vault_entries.append(f"- [[{ann['wikilink']}]] ({ann.get('year', '?')})")

            prompt = f"""\
Perform a deep literature search for this research project and generate an organized Reference.md.

PROJECT: {project_name}
PHASE: {project.phase or 'Unknown'}
KEYWORDS: {', '.join(search_keywords)}

AI CONTEXT:
{ai_context[:3000] if ai_context else '(none)'}

INTEREST PROFILE (for understanding research context):
{profile[:2000] if profile else '(none)'}

EXISTING REFERENCE.MD (preserve this structure, add new papers):
{existing_content[:5000] if existing_content else '(no existing reference file)'}

PAPERS ALREADY IN VAULT (do NOT re-add — use [[wikilinks]] to reference):
{existing_titles[:3000] if existing_titles else '(none)'}

ARXIV IDs ALREADY IN VAULT (do NOT search for these):
{', '.join(sorted(arxiv_ids)) if arxiv_ids else '(none)'}

VAULT ANNOTATIONS RELEVANT TO THIS PROJECT:
{chr(10).join(vault_entries) if vault_entries else '(none found)'}

TASK:
1. Search ArXiv and Google Scholar for papers related to this project (last {years} years, plus important older papers)
2. Find at least 10-15 new relevant papers NOT already in the vault
3. For each new paper found, provide: title, authors, year, ArXiv/URL, and a 2-3 sentence summary of relevance
4. Generate an organized Reference.md that categorizes ALL papers (existing vault papers via [[wikilinks]] + new papers) into a hierarchical structure

OUTPUT FORMAT for Reference.md:
- Use hierarchical headings: # Category, ## Subcategory
- Each paper: `- [[wikilink|Title]]` for vault papers, `- **Title** (Authors, Year) [ArXiv link]` for new papers
- Group by methodology, topic, or contribution type
- Include brief notes on each paper's relevance to the project

DO NOT fabricate papers. Use web search to find real papers with real ArXiv IDs.
"""

            system_content = (
                "You are a research literature survey assistant. "
                "Use web search to find real papers. Never fabricate titles, authors, or ArXiv IDs."
            )
            tmp = tempfile.NamedTemporaryFile(
                mode="w", suffix=".md", prefix="reference-search-",
                delete=False, encoding="utf-8",
            )
            tmp.write(system_content)
            tmp.close()
            system_path = Path(tmp.name)

            console.print(f"  [bold cyan]Searching via Claude CLI (web search)...[/bold cyan]")
            console.print(f"  [dim]This may take a few minutes...[/dim]")

            try:
                response = cli_backend.send_message(
                    prompt=prompt,
                    system_prompt_path=system_path,
                    working_dir=Path(cfg.vault_path),
                )
                organized = response.content
            except Exception as e:
                console.print(f"[red]Claude CLI error: {e}[/red]")
                console.print("[yellow]Falling back to API mode...[/yellow]")
                organized = None
            finally:
                system_path.unlink(missing_ok=True)

            if organized:
                ref_path = write_reference_md(
                    project_path=project.path,
                    organized_content=organized,
                    project_name=project_name,
                    reference_file=cfg.output.reference_file,
                )
                console.print(f"\n  [green]Reference.md updated:[/green] {ref_path}")
                _print_usage(router) if router else None
                return

    # ---------------------------------------------------------------
    # API mode (existing behavior) — fallback
    # ---------------------------------------------------------------
    if router is None:
        router = _get_router(cfg)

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
    existing_ref_path = project.path / cfg.output.reference_file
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
            console.print(f"  [dim]Existing reference file found ({len(existing_content)} chars), will merge[/dim]")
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

    console.print(f"  [dim]Organizing {len(vault_annotations)} vault + {len(papers)} new papers into reference file...[/dim]")

    organize_prompt = REFERENCE_ORGANIZER_PROMPT.format(
        project_name=project_name,
        project_context=project_context,
        existing_reference=existing_content or "(no existing reference file)",
        paper_list=paper_list_text,
    )

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
        transient=True,
    ) as progress:
        progress.add_task("Generating organized reference file...", total=None)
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
        reference_file=cfg.output.reference_file,
    )

    if output_path.name == "Reference_AI_Draft.md":
        console.print(f"  [yellow]Existing reference file preserved[/yellow]")
        console.print(f"  [green]AI draft written to:[/green] {output_path}")
        console.print(f"  [dim]Review and merge manually into reference file[/dim]")
    else:
        console.print(f"  [green]Reference file written to:[/green] {output_path}")

    # Update memory
    if papers:
        pctx = ProjectContext(project, cfg.output.context_file)
        pctx.record_arxiv_search([p.arxiv_id for p in papers])

    total = len(vault_annotations) + len(papers)
    console.print(f"\n  [bold green]Done![/bold green] {total} papers ({len(vault_annotations)} vault + {len(papers)} new) organized")

    _print_usage(router)


@cli.command()
@click.option("-p", "--project", "project_name", default=None, help="Specific project name")
@click.option("--deep", is_flag=True, help="Deep analysis with mathematical rigor")
@click.option("--tough", is_flag=True, help="Harsh adversarial critique (NeurIPS reviewer mode)")
@click.pass_context
def analyze(ctx, project_name, deep, tough):
    """Analyze research ideas with AI (multi-step pipeline)."""
    from ai_secretary.analysis.idea_analyzer import analyze_idea
    from ai_secretary.memory.context import ProjectContext
    from ai_secretary.vault.writer import write_idea_analysis

    cfg = _get_config(ctx.obj.get("config_path"))
    router = _get_router(cfg)
    reader = _get_vault_reader(cfg)

    if project_name:
        project_names = [project_name]
    else:
        project_names = reader.discover_projects()

    if not project_names:
        console.print("[yellow]No projects found.[/yellow]")
        return

    for pname in project_names:
        mode_tags = []
        if deep:
            mode_tags.append("deep mode")
        if tough:
            mode_tags.append("tough critique")
        mode_str = f" [{', '.join(mode_tags)}]" if mode_tags else ""
        console.print(f"\n[bold blue]Analyzing:[/bold blue] {pname}{mode_str}")

        try:
            project = reader.read_project(pname)
        except FileNotFoundError:
            console.print(f"  [red]Project not found: {pname}[/red]")
            continue

        # --- Find related annotations via qmd semantic search ---
        related_anns = _find_annotations_qmd(
            Path(cfg.vault_path), pname, cfg, project,
        )

        # --- Load ArXiv Digests (recent paper discoveries with summaries) ---
        digest_folder = cfg.output.arxiv_digest_folder if hasattr(cfg.output, 'arxiv_digest_folder') else "ArXiv_Digest"
        digest_text = _load_recent_digests(project.path, digest_folder)

        # --- Load Reference.md content (no wikilink resolution needed) ---
        ref_md_path = project.path / cfg.output.reference_file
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

        # --- Load open research questions ---
        open_questions_text = ""
        questions_path = project.path / cfg.output.questions_file
        if questions_path.exists():
            try:
                from ai_secretary.analysis.questions import parse_questions_file
                open_qs = [q for q in parse_questions_file(questions_path) if q.status == "open"]
                if open_qs:
                    open_questions_text = "\n".join(f"- {q.text}" for q in open_qs[:10])
            except Exception:
                pass

        # --- Run multi-step analysis with progress ---
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task("Step 1: Building context...", total=None)

            def on_step(name: str, num: int, total: int):
                progress.update(task, description=f"Step {num}/{total}: {name}...")

            # Deep mode gets extra params for evidence gathering
            extra_deep_kwargs = {}
            if deep:
                extra_deep_kwargs = dict(
                    arxiv_config=cfg.arxiv,
                    known_titles=reader.get_all_known_paper_titles(),
                    vault_name=cfg.vault_name,
                    cfg=cfg,
                )

            analysis = analyze_idea(
                project=project,
                router=router,
                annotations=related_anns,
                deep=deep,
                tough=tough,
                digest_text=digest_text,
                ai_context=ai_context,
                analysis_folder=cfg.output.analysis_folder,
                reference_md_content=ref_md_content,
                on_step=on_step,
                open_questions=open_questions_text,
                tracker_file=cfg.output.tracker_file,
                vault_path=cfg.vault_path,
                **extra_deep_kwargs,
            )

        output_path = write_idea_analysis(
            project_path=project.path,
            analysis=analysis,
            folder_name=cfg.output.analysis_folder,
        )

        pctx.record_analysis()

        n_anns = len(related_anns)
        evidence_info = ""
        if deep and analysis.evidence_papers:
            evidence_info = f", {len(analysis.evidence_papers)} evidence papers"
        console.print(f"  [dim]Context: {n_anns} annotations, digests, "
                       f"{'with' if ai_context else 'no'} AI context + tracker{evidence_info}[/dim]")
        console.print(f"  [green]Analysis written to:[/green] {output_path}")

    _print_usage(router)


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


def _load_reference_summaries(
    project_path: Path,
    folder_name: str = "Reference",
    max_papers: int = 50,
    max_chars_per_paper: int = 400,
) -> str:
    """Load brief summaries from Reference/ paper pages for chat context.

    Returns a condensed index of all paper summaries so the AI knows what's
    available. Users can load full details via /add [[Paper Name]].
    """
    import yaml as _yaml

    ref_dir = project_path / folder_name
    if not ref_dir.exists():
        return ""

    entries = []
    for md_file in sorted(ref_dir.glob("*.md"), reverse=True)[:max_papers]:
        try:
            text = md_file.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue

        # Parse frontmatter for metadata
        year = ""
        relevance = ""
        if text.startswith("---"):
            end = text.find("---", 3)
            if end != -1:
                try:
                    meta = _yaml.safe_load(text[3:end])
                    if isinstance(meta, dict):
                        year = str(meta.get("year", ""))
                        relevance = str(meta.get("relevance", ""))
                except _yaml.YAMLError:
                    pass
                body = text[end + 3:].strip()
            else:
                body = text
        else:
            body = text

        # Extract brief summary (first substantive lines)
        summary_lines = []
        for line in body.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            summary_lines.append(stripped)
            if len(" ".join(summary_lines)) > max_chars_per_paper:
                break

        brief = " ".join(summary_lines)[:max_chars_per_paper]
        meta_tag = f"({year})" if year else ""
        rel_tag = f" [rel:{relevance}]" if relevance else ""
        entries.append(f"- **[[{md_file.stem}]]** {meta_tag}{rel_tag}: {brief}")

    return "\n".join(entries) if entries else ""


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
    reference_file: str = "3. Reference.md",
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

    ref_path = project_path / reference_file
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


IDEA_DEVELOP_SYSTEM_PROMPT = """\
You are an adversarial research advisor helping a PhD student develop a raw research idea \
into a concrete research project.

Your job is to stress-test the idea, find gaps, and help strengthen it until it's ready \
to become a real project.

IDEA NOTE:
{idea_content}

RELATED INTEREST PAPERS (ArXiv Digests from interest topics):
{interest_digests}

RELEVANT ANNOTATIONS:
{annotations}

OPEN QUESTIONS FROM THIS IDEA:
{open_questions}

GUIDELINES:
- Challenge assumptions vigorously. Ask "why?" and "what if not?"
- When the student describes a vague approach, demand specifics
- Decompose complex ideas into sub-problems
- Suggest specific papers from the digests that could inform the idea
- Reference papers using [[wikilinks]] when relevant
- Help identify: What is the core novelty? What is the simplest experiment to validate it?
- If the idea raises research questions, note them explicitly
- Probe the open questions listed above — can any be answered? Are they the right questions?
- Be constructive but brutally honest about weaknesses
- Use $inline$ LaTeX when mathematical precision helps
- If the idea seems ready for a full project, suggest using /promote
- You have access to the researcher's vault. When you NEED deeper content to ground your challenge or suggestion, use these tags:
  <<LOOKUP: Paper Name>> — loads the full summary of a specific paper from Reference/ or Annotations/.
  <<SEARCH: query>> — searches the entire vault (using semantic search) for relevant notes.
  <<ARXIV: search query>> — searches ArXiv for recent papers matching the query. Use when discussing topics not covered in the vault, or to verify claims against current literature. Use specific technical terms.
  Place these tags at the END of your response. The system will fetch the content and you can use it in your next reply.
  Only use these when you genuinely need more detail — not for every paper you mention.
"""


CHAT_SYSTEM_PROMPT = """\
You are an AI research advisor having a casual conversation with a PhD student. You have deep context about their project loaded below.

PROJECT: {project_name}

AI CONTEXT (comprehensive project summary):
{ai_context}

PROJECT TRACKER (researcher's current state):
{project_tracker}

PAPER ORGANIZATION (Reference):
{reference_md}

RECENT ARXIV DIGESTS (latest paper discoveries):
{arxiv_digests}

{open_questions}

RESPONSE STYLE — THIS IS CRITICAL:
- Talk like a knowledgeable colleague, NOT like a report generator.
- Match the length and formality of your response to the question. Simple question → short answer. Complex question → longer, but still conversational.
- Do NOT use numbered lists, bullet points, or headers unless the question specifically asks for a list or breakdown. Prefer flowing prose.
- Do NOT structure every response with sections like "Key Points:", "Summary:", "Recommendations:" etc.
- Do NOT provide code, pseudocode, or mathematical derivations unless explicitly asked.
- Use $inline$ LaTeX only when math notation genuinely helps clarity — not to show rigor.
- Reference specific papers using [[wikilinks]] when relevant, but weave them into the conversation naturally.
- Build on the researcher's existing ideas — don't start from scratch.
- Be honest about weaknesses and limitations.
- If you're unsure, say so rather than going off on tangents.
- Reference the project tracker to understand what the researcher is currently focused on and blocked by.
- If the conversation touches on a tracked open question, mention it.

VAULT ACCESS (use sparingly — only when you genuinely need more detail):
- <<LOOKUP: Paper Name>> — loads a specific paper from Reference/.
- <<SEARCH: query>> — semantic search across the vault.
- <<ARXIV: search query>> — searches ArXiv for recent papers.
  Place these tags at the END of your response. The system will fetch the content for your next reply.
- The researcher can also use /add [[Paper Name]] to manually load content.
"""


DEEP_CHAT_SYSTEM_PROMPT = """\
You are in DEEP CHAT mode — an adversarial research discussion.

You are a rigorous research advisor. Your approach:
1. CHALLENGE assumptions — when the student makes a claim, ask for evidence or counter-examples
2. DECOMPOSE problems — when discussing complex topics, break them into well-defined sub-problems
3. PLAY DEVIL'S ADVOCATE — present the strongest counter-argument to their position
4. TEST HYPOTHESES — search the loaded context for supporting and contradicting evidence

PROJECT: {project_name}

AI CONTEXT:
{ai_context}

PROJECT TRACKER (researcher's current state):
{project_tracker}

PAPER ORGANIZATION (Reference):
{reference_md}

RECENT ARXIV DIGESTS:
{arxiv_digests}

{open_questions}

GUIDELINES:
- Be Socratic: ask probing questions before giving answers
- When the student states a hypothesis, immediately look for counter-evidence in the papers above
- Use the project tracker to ground your challenges in the researcher's actual current focus and blockers
- Reference specific papers using [[wikilinks]]
- Use $inline$ and $$block$$ LaTeX when mathematical precision matters
- If you spot a logical flaw, say so directly — don't hedge
- Suggest experiments that could falsify claims
- Keep responses focused: address one point deeply rather than many superficially
- If the conversation touches on an open research question, proactively note it
- You have access to the researcher's vault. When you NEED deeper content to ground your argument or challenge, use these tags:
  <<LOOKUP: Paper Name>> — loads the full summary of a specific paper from Reference/ folder.
  <<SEARCH: query>> — searches the entire vault (using semantic search) for relevant notes.
  <<ARXIV: search query>> — searches ArXiv for recent papers matching the query. Use when discussing topics not covered in the vault, or to verify claims against current literature. Use specific technical terms.
  Place these tags at the END of your response. The system will fetch the content and you can use it in your next reply.
  Only use these when you genuinely need more detail — not for every paper you mention.
- The researcher can also use /add [[Paper Name]] to manually load any paper or file.
"""


@cli.command()
@click.option("-p", "--project", "project_name", required=True, help="Project name")
@click.option("--role", default="thinker", help="LLM role to use (default: thinker)")
@click.option("--deep", is_flag=True, help="Adversarial deep discussion mode")
@click.option(
    "--backend",
    type=click.Choice(["api", "gemini", "claude"], case_sensitive=False),
    default=None,
    help="Chat backend (default: from config, usually gemini)",
)
@click.option("--evaluate", is_flag=True, help="Dual-AI evaluate mode (primary answers, secondary critiques)")
@click.pass_context
def chat(ctx, project_name, role, deep, backend, evaluate):
    """Interactive research discussion with project context loaded."""
    from ai_secretary.memory.context import ProjectContext
    from rich.markdown import Markdown

    cfg = _get_config(ctx.obj.get("config_path"))
    backend_type = backend or cfg.chat.default_backend

    # For API mode, we need the router; for CLI modes we don't
    router = None
    if backend_type == "api" or evaluate:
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

    # Reference file — full content (no wikilink resolution)
    ref_path = project.path / cfg.output.reference_file
    ref_text = "(no reference file)"
    if ref_path.exists():
        try:
            raw = ref_path.read_text(encoding="utf-8")
            # Strip frontmatter
            if raw.startswith("---"):
                end = raw.find("---", 3)
                if end != -1:
                    ref_text = raw[end + 3:].strip()
                else:
                    ref_text = raw
            else:
                ref_text = raw
        except OSError:
            pass

    # Recent ArXiv digests — last 5 search results with summaries
    digest_folder = cfg.output.arxiv_digest_folder if hasattr(cfg.output, 'arxiv_digest_folder') else "ArXiv_Digest"
    digest_text = _load_recent_digests(project.path, digest_folder)

    # Load project tracker (with wikilink resolution)
    from ai_secretary.analysis.idea_analyzer import _read_project_tracker
    tracker_text = _read_project_tracker(
        project.path, cfg.output.tracker_file, vault_path=Path(cfg.vault_path),
    )

    # Load open research questions if Questions.md exists
    questions_text = ""
    questions_path = project.path / cfg.output.questions_file
    if questions_path.exists():
        try:
            from ai_secretary.analysis.questions import parse_questions_file
            open_qs = [q for q in parse_questions_file(questions_path) if q.status == "open"]
            if open_qs:
                questions_text = "OPEN RESEARCH QUESTIONS:\n" + "\n".join(
                    f"- {q.text}" for q in open_qs[:10]
                )
        except ImportError:
            pass  # questions module not yet available

    # Build system prompt
    if deep:
        system = DEEP_CHAT_SYSTEM_PROMPT.format(
            project_name=project_name,
            ai_context=ai_context or "(not yet generated — run 'memory update' first)",
            project_tracker=tracker_text,
            reference_md=ref_text,
            arxiv_digests=digest_text,
            open_questions=questions_text,
        )
        mode_label = "[bold red]DEEP MODE[/bold red] — adversarial discussion"
    else:
        system = CHAT_SYSTEM_PROMPT.format(
            project_name=project_name,
            ai_context=ai_context or "(not yet generated — run 'memory update' first)",
            project_tracker=tracker_text,
            reference_md=ref_text,
            arxiv_digests=digest_text,
            open_questions=questions_text,
        )
        mode_label = f"[dim]Role: {role}[/dim]"

    # Stats
    console.print(f"  {mode_label}")
    has_tracker = not tracker_text.startswith("(no Project Tracker") and not tracker_text.startswith("(Project Tracker exists but")
    tracker_tag = " + tracker" if has_tracker else ""
    console.print(f"  [dim]Context: AI_Context + Reference + recent digests{tracker_tag}[/dim]")

    # -----------------------------------------------------------------------
    # Route to CLI backends (passthrough or evaluate mode)
    # -----------------------------------------------------------------------
    if backend_type != "api" or evaluate:
        from ai_secretary.chat.backend import create_backend
        from ai_secretary.chat.context import (
            prepare_context_file,
            strip_vault_access_tags,
        )

        # Load persona for the role
        persona_text = ""
        if role in cfg.roles:
            persona_path = cfg.personas_dir / cfg.roles[role].persona
            if persona_path.exists():
                persona_text = persona_path.read_text(encoding="utf-8")

        # Strip API-only vault access tags from system prompt for CLI mode
        cli_system = strip_vault_access_tags(system)

        if evaluate:
            # --- Evaluate mode: dual-CLI ---
            from ai_secretary.chat.evaluate import run_evaluate_mode, EVALUATE_SYSTEM_PROMPT

            primary_type = cfg.chat.evaluate_primary
            secondary_type = cfg.chat.evaluate_secondary

            # Ensure router exists if any backend is API
            if "api" in (primary_type, secondary_type) and router is None:
                router = _get_router(cfg)
            primary_backend = create_backend(primary_type, cfg, router=router)
            secondary_backend = create_backend(secondary_type, cfg, router=router)

            # Check availability
            if not primary_backend.is_available():
                console.print(f"[red]Error: {primary_type} CLI not found. Install it or use --backend api[/red]")
                return
            if not secondary_backend.is_available():
                console.print(f"[red]Error: {secondary_type} CLI not found. Install it or use --backend api[/red]")
                return

            # Context files for primary and secondary
            # Skip CLI vault instructions for API backends
            primary_context = prepare_context_file(
                system_prompt=cli_system,
                persona_text=persona_text,
                vault_path=cfg.vault_path,
                project_name=project_name,
                digest_folder=digest_folder,
                include_custom_commands=False,
                include_vault_instructions=(primary_type != "api"),
            )
            secondary_context = prepare_context_file(
                system_prompt=EVALUATE_SYSTEM_PROMPT.format(
                    project_name=project_name,
                    ai_context_summary=ai_context[:2000] if ai_context else "(no context)",
                ),
                persona_text="",
                vault_path=cfg.vault_path,
                project_name=project_name,
                digest_folder=digest_folder,
                include_custom_commands=False,
                include_vault_instructions=(secondary_type != "api"),
            )

            console.print(f"  [dim]Evaluate: {primary_backend.name} → {secondary_backend.name}[/dim]")
            console.print(f"  [dim]Commands: /save /clear /exit[/dim]")
            console.print()

            run_evaluate_mode(
                primary=primary_backend,
                secondary=secondary_backend,
                primary_context_path=primary_context,
                secondary_context_path=secondary_context,
                working_dir=Path(cfg.vault_path),
                project_name=project_name,
                project_path=project.path,
                vault_path=Path(cfg.vault_path),
                ai_context_summary=ai_context[:2000] if ai_context else "",
                discussion_folder=cfg.output.discussion_folder,
                console=console,
            )
            return

        else:
            # --- Passthrough mode: single CLI ---
            from ai_secretary.chat.passthrough import run_passthrough_mode

            cli_backend = create_backend(backend_type, cfg)
            if not cli_backend.is_available():
                console.print(f"[red]Error: {backend_type} CLI not found. Install it or use --backend api[/red]")
                return

            context_path = prepare_context_file(
                system_prompt=cli_system,
                persona_text=persona_text,
                vault_path=cfg.vault_path,
                project_name=project_name,
                digest_folder=digest_folder,
                include_custom_commands=True,
            )

            console.print(f"  [dim]Backend: {cli_backend.name} CLI (passthrough)[/dim]")
            console.print(f"  [dim]Commands: /save /exit (others handled by CLI)[/dim]")
            console.print()

            run_passthrough_mode(
                backend=cli_backend,
                system_prompt_path=context_path,
                working_dir=Path(cfg.vault_path),
                project_name=project_name,
                project_path=project.path,
                vault_path=Path(cfg.vault_path),
                discussion_folder=cfg.output.discussion_folder,
                console=console,
            )
            return

    # -----------------------------------------------------------------------
    # API mode (existing behavior) — only reached when backend_type == "api"
    # -----------------------------------------------------------------------
    if router is None:
        router = _get_router(cfg)

    console.print(f"  [dim]Commands: /add /challenge /decompose /evidence /idea /save /role /refresh /clear /exit[/dim]")
    console.print()

    # ArXiv categories for <<ARXIV: ...>> tag
    _arxiv_cats = cfg.arxiv.default_categories

    # Conversation loop
    history: list[dict[str, str]] = []
    conversation_summary: str = ""
    last_saved_index: int = 0  # tracks how many messages were already saved
    last_saved_summary: str = ""  # summary at time of last save
    current_role = role

    while True:
        try:
            user_input = console.input("[bold green]You >[/bold green] ").strip()
        except (EOFError, KeyboardInterrupt):
            console.print("\n[dim]Goodbye![/dim]")
            _print_usage(router)
            break

        if not user_input:
            continue

        # Handle commands
        if user_input.startswith("/"):
            cmd_parts = user_input.split(maxsplit=1)
            cmd = cmd_parts[0].lower()
            cmd_arg = cmd_parts[1] if len(cmd_parts) > 1 else ""

            # Flag to generate response after command processing
            generate_after_command = False

            if cmd == "/exit" or cmd == "/quit":
                _print_usage(router)
                console.print("[dim]Goodbye![/dim]")
                break

            elif cmd == "/save":
                new_messages = history[last_saved_index:]
                if not new_messages:
                    console.print("  [dim]No new messages to save.[/dim]")
                    continue
                # Summary context for this segment: use summary at save time
                # minus what was already saved
                segment_summary = conversation_summary if conversation_summary != last_saved_summary else ""
                save_path = _save_chat_history(
                    project.path, project_name, new_messages,
                    conversation_summary=segment_summary,
                )
                last_saved_index = len(history)
                last_saved_summary = conversation_summary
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
                # Reload questions for both modes
                questions_text = ""
                questions_path = project.path / cfg.output.questions_file
                if questions_path.exists():
                    try:
                        from ai_secretary.analysis.questions import parse_questions_file
                        open_qs = [q for q in parse_questions_file(questions_path) if q.status == "open"]
                        if open_qs:
                            questions_text = "OPEN RESEARCH QUESTIONS:\n" + "\n".join(
                                f"- {q.text}" for q in open_qs[:10]
                            )
                    except ImportError:
                        pass
                # Reload tracker (with wikilink resolution)
                tracker_text = _read_project_tracker(
                    project.path, cfg.output.tracker_file, vault_path=Path(cfg.vault_path),
                )
                if deep:
                    system = DEEP_CHAT_SYSTEM_PROMPT.format(
                        project_name=project_name,
                        ai_context=ai_context or "(not yet generated)",
                        project_tracker=tracker_text,
                        reference_md=ref_text,
                        arxiv_digests=digest_text,
                        open_questions=questions_text,
                    )
                else:
                    system = CHAT_SYSTEM_PROMPT.format(
                        project_name=project_name,
                        ai_context=ai_context or "(not yet generated)",
                        project_tracker=tracker_text,
                        reference_md=ref_text,
                        arxiv_digests=digest_text,
                        open_questions=questions_text,
                    )
                console.print("  [dim]Context refreshed.[/dim]")
                continue

            elif cmd == "/clear":
                history.clear()
                conversation_summary = ""
                last_saved_index = 0
                last_saved_summary = ""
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

            elif cmd == "/challenge":
                history.append({
                    "role": "user",
                    "content": (
                        "[SYSTEM: The researcher requests a critical challenge of their last statement. "
                        "1) Identify the weakest assumption in what they just said. "
                        "2) Present the strongest possible counter-argument with specific evidence. "
                        "3) Ask a probing question that would test or falsify their claim. "
                        "Reference papers using [[wikilinks]] where relevant.]"
                    ),
                })
                generate_after_command = True

            elif cmd == "/decompose":
                topic = cmd_arg or "the current discussion topic"
                history.append({
                    "role": "user",
                    "content": (
                        f"[SYSTEM: Decompose '{topic}' into well-defined sub-problems. "
                        "For each sub-problem: "
                        "(a) state it precisely with formal notation if helpful, "
                        "(b) identify what is known vs unknown, "
                        "(c) suggest relevant papers from context, "
                        "(d) estimate difficulty. "
                        "Then recommend which sub-problem to tackle first and why.]"
                    ),
                })
                generate_after_command = True

            elif cmd == "/evidence":
                if not cmd_arg:
                    console.print("  [dim]Usage: /evidence <claim to check>[/dim]")
                    continue
                history.append({
                    "role": "user",
                    "content": (
                        f"[SYSTEM: Search all loaded context (AI context, ArXiv digests, Reference.md) "
                        f"for evidence about this claim: '{cmd_arg}'\n\n"
                        "Report:\n"
                        "**Supporting evidence**: Papers/notes that support this claim\n"
                        "**Contradicting evidence**: Papers/notes that contradict or complicate it\n"
                        "**Gaps**: What evidence would be needed but is missing?\n\n"
                        "Reference specific papers using [[wikilinks]].]"
                    ),
                })
                generate_after_command = True

            elif cmd == "/idea":
                history.append({
                    "role": "user",
                    "content": (
                        "[SYSTEM: Based on this conversation and all loaded context, "
                        "suggest 2-3 novel research ideas that emerge from the discussion.\n\n"
                        "For each idea:\n"
                        "1. **Core insight**: The key observation (1-2 sentences)\n"
                        "2. **Why novel**: How it differs from existing work (cite specific papers)\n"
                        "3. **Simplest validation**: The minimum experiment to test it\n"
                        "4. **Risk**: What could make this not work\n\n"
                        "Be specific and actionable. Reference papers using [[wikilinks]].]"
                    ),
                })
                generate_after_command = True

            elif cmd == "/help":
                console.print("  [dim]/add URL — fetch web page and add to conversation[/dim]")
                console.print("  [dim]/add [[Paper]] — load a paper from vault Annotations[/dim]")
                console.print("  [dim]/add filename.md — load a markdown file from vault[/dim]")
                console.print("  [dim]/challenge        — critique your last statement[/dim]")
                console.print("  [dim]/decompose [topic] — break into sub-problems[/dim]")
                console.print("  [dim]/evidence <claim>  — search context for evidence[/dim]")
                console.print("  [dim]/idea              — suggest novel research ideas[/dim]")
                console.print("  [dim]/save    — save conversation to AI_Discussion/[/dim]")
                console.print("  [dim]/role X  — switch LLM role (thinker, evaluator, etc.)[/dim]")
                console.print("  [dim]/refresh — reload project context[/dim]")
                console.print("  [dim]/clear   — clear conversation history[/dim]")
                console.print("  [dim]/exit    — quit chat[/dim]")
                continue

            else:
                console.print(f"  [dim]Unknown command: {cmd}. Type /help[/dim]")
                continue

            # Commands that requested a response
            if generate_after_command:
                try:
                    effective_system = _build_system_with_summary(system, conversation_summary)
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
                            system_prompt=effective_system,
                            max_tokens=4096,
                        )
                    history.append({"role": "assistant", "content": response.content})
                    # Process AI lookup/search requests
                    _process_ai_lookup_requests(
                        response.content, project.path, Path(cfg.vault_path), history, console,
                        arxiv_categories=_arxiv_cats,
                    )
                    # Summarize old turns if history is getting long
                    conversation_summary, _removed = _maybe_summarize_history(
                        history, conversation_summary, router, console,
                    )
                    last_saved_index = max(0, last_saved_index - _removed)
                    console.print(f"\n[bold blue]AI:[/bold blue]")
                    from rich.markdown import Markdown
                    console.print(Markdown(_latex_to_unicode(response.content)))
                    console.print()
                except Exception as e:
                    console.print(f"[red]Error: {e}[/red]")
                    history.pop()
                continue

        # Add to conversation history
        history.append({"role": "user", "content": user_input})

        # Generate response using native multi-turn
        try:
            effective_system = _build_system_with_summary(system, conversation_summary)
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
                    system_prompt=effective_system,
                )

            assistant_msg = response.content
            history.append({"role": "assistant", "content": assistant_msg})

            # Process AI lookup/search requests
            _process_ai_lookup_requests(
                assistant_msg, project.path, Path(cfg.vault_path), history, console,
                arxiv_categories=_arxiv_cats,
            )

            # Summarize old turns if history is getting long
            conversation_summary, _removed = _maybe_summarize_history(
                history, conversation_summary, router, console,
            )
            last_saved_index = max(0, last_saved_index - _removed)

            # Render as markdown in terminal (use /save to export raw markdown)
            console.print()
            console.print(Markdown(_latex_to_unicode(assistant_msg)))
            console.print()

        except Exception as e:
            console.print(f"  [red]Error: {e}[/red]")
            history.pop()  # Remove the failed user message


def _process_ai_lookup_requests(
    assistant_msg: str,
    project_path: Path,
    vault_path: Path,
    history: list[dict[str, str]],
    console: Console,
    *,
    arxiv_categories: list[str] | None = None,
) -> int:
    """Process <<LOOKUP: ...>>, <<SEARCH: ...>>, and <<ARXIV: ...>> tags in AI responses.

    When the AI needs deeper context, it places these tags at the end of its
    response. The system fetches the content and injects it into history so
    the AI can use it in subsequent turns.

    Args:
        arxiv_categories: ArXiv category list for ARXIV tag. When None, ARXIV
            tags are silently skipped.

    Returns the number of items loaded.
    """
    import re

    lookups = re.findall(r'<<LOOKUP:\s*(.+?)>>', assistant_msg)
    searches = re.findall(r'<<SEARCH:\s*(.+?)>>', assistant_msg)
    arxiv_queries = re.findall(r'<<ARXIV:\s*(.+?)>>', assistant_msg)

    if not lookups and not searches and not arxiv_queries:
        return 0

    count = 0

    # --- Handle LOOKUP: load specific papers from Reference/ ---
    ref_dir = project_path / "Reference"
    for paper_name in dict.fromkeys(lookups):
        paper_name = paper_name.strip()

        # Check if already loaded
        marker_check = f"[Source: {paper_name}]"
        if any(marker_check in msg.get("content", "") for msg in history):
            continue

        found_path = None
        if ref_dir.exists():
            # Exact match
            candidate = ref_dir / f"{paper_name}.md"
            if candidate.exists():
                found_path = candidate
            else:
                # Case-insensitive search
                for md_file in ref_dir.iterdir():
                    if md_file.suffix == ".md" and md_file.stem.lower() == paper_name.lower():
                        found_path = md_file
                        break

        # Also search Annotations/ if not found in Reference/
        if not found_path:
            annotations_root = vault_path / "Annotations"
            if annotations_root.exists():
                for md_file in annotations_root.rglob("*.md"):
                    if md_file.stem.lower() == paper_name.lower():
                        found_path = md_file
                        break

        if not found_path:
            console.print(f"  [dim]Lookup not found: {paper_name}[/dim]")
            continue

        try:
            content = found_path.read_text(encoding="utf-8")
        except OSError:
            continue

        # Strip frontmatter
        body = content
        if content.startswith("---"):
            end = content.find("---", 3)
            if end != -1:
                body = content[end + 3:].strip()

        history.append({
            "role": "user",
            "content": f"[Source: {paper_name}]\n\n{body}",
        })
        count += 1
        console.print(f"  [dim]Loaded: {paper_name}[/dim]")

    # --- Handle SEARCH: semantic vault search via qmd ---
    for query in dict.fromkeys(searches):
        query = query.strip()
        console.print(f"  [dim]Searching vault: {query}...[/dim]")

        try:
            from ai_secretary.vault.obsidian_cli import ObsidianCLI
            ocli = ObsidianCLI(str(vault_path))
            results = ocli.search_notes(query)
        except Exception:
            results = []

        if not results:
            history.append({
                "role": "user",
                "content": f"[Search results for '{query}']: No results found.",
            })
            count += 1
            continue

        # Format top results with snippets
        parts = [f"[Search results for '{query}']:"]
        for rel_path, snippet in results[:8]:
            parts.append(f"\n**{rel_path}**\n{snippet}")

        history.append({
            "role": "user",
            "content": "\n".join(parts),
        })
        count += 1
        console.print(f"  [dim]Found {min(len(results), 8)} results for: {query}[/dim]")

    # --- Handle ARXIV: live ArXiv search ---
    if arxiv_categories and arxiv_queries:
        from ai_secretary.arxiv.search import search_arxiv_chat

        for aq in dict.fromkeys(arxiv_queries):
            aq = aq.strip()

            # Dedup: skip if we already fetched this query
            marker = f"[ArXiv results for '{aq}']"
            if any(marker in msg.get("content", "") for msg in history):
                continue

            console.print(f"  [dim]Searching ArXiv: {aq}...[/dim]")
            papers = search_arxiv_chat(aq, categories=arxiv_categories)

            if not papers:
                history.append({
                    "role": "user",
                    "content": f"{marker}: No results found.",
                })
                count += 1
                continue

            parts = [f"{marker}:"]
            for p in papers:
                year = p.published.strftime("%Y")
                authors = ", ".join(p.authors[:3])
                if len(p.authors) > 3:
                    authors += " et al."
                snippet = p.abstract[:200] + ("..." if len(p.abstract) > 200 else "")
                parts.append(
                    f"\n**{p.title}** ({authors}, {year})\n"
                    f"ArXiv: {p.arxiv_id} | {p.pdf_url}\n"
                    f"{snippet}"
                )

            history.append({
                "role": "user",
                "content": "\n".join(parts),
            })
            count += 1
            console.print(f"  [dim]Found {len(papers)} ArXiv papers for: {aq}[/dim]")

    return count


def _maybe_summarize_history(
    history: list[dict[str, str]],
    conversation_summary: str,
    router,
    console: Console,
    keep_recent: int = 10,
) -> tuple[str, int]:
    """Summarize old conversation turns when history grows too long.

    Keeps the most recent ``keep_recent`` messages (default 10 = 5 turns)
    verbatim and compresses older messages into a rolling summary using the
    cheap ``summarizer`` role (Gemini Flash).

    Returns (updated_summary, num_messages_removed).  Mutates *history*
    in-place by removing the summarized messages.
    """
    if len(history) <= keep_recent:
        return conversation_summary, 0

    # Messages to summarize (everything except the most recent ones)
    num_to_remove = len(history) - keep_recent
    old_messages = history[:num_to_remove]

    old_text = "\n".join(
        f"{'User' if m['role'] == 'user' else 'AI'}: {m['content']}"
        for m in old_messages
    )

    previous = (
        f"Previous conversation summary:\n{conversation_summary}\n\n"
        if conversation_summary else ""
    )

    prompt = (
        f"{previous}"
        "Summarize the following conversation concisely, preserving:\n"
        "- Key topics discussed and conclusions reached\n"
        "- Important decisions or insights\n"
        "- Specific papers, methods, or ideas mentioned (keep [[wikilinks]])\n"
        "- Open questions or unresolved points\n\n"
        f"Conversation to summarize:\n{old_text}\n\n"
        "Write a concise summary (3-5 paragraphs max). "
        "Do NOT use headers or bullet lists — use flowing prose."
    )

    try:
        response = router.generate(prompt, role="summarizer", max_tokens=1024)
        # Trim history in-place
        del history[:num_to_remove]
        summarized_turns = len([m for m in old_messages if m["role"] == "user"])
        console.print(
            f"  [dim](Summarized {summarized_turns} older turns to save tokens)[/dim]"
        )
        return response.content, num_to_remove
    except Exception as e:
        console.print(f"  [dim yellow]Summary skipped: {e}[/dim yellow]")
        return conversation_summary, 0


def _build_system_with_summary(system: str, conversation_summary: str) -> str:
    """Inject conversation summary into the system prompt."""
    if not conversation_summary:
        return system
    return (
        f"{system}\n\n"
        "## Previous Conversation Summary\n"
        "The following is a summary of earlier turns in this conversation "
        "(the recent messages are provided verbatim):\n\n"
        f"{conversation_summary}"
    )


def _save_chat_history(
    project_path: Path,
    project_name: str,
    history: list[dict[str, str]],
    conversation_summary: str = "",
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

    if conversation_summary:
        lines.append("> [!note] Conversation Summary (earlier turns)\n")
        for para in conversation_summary.split("\n"):
            lines.append(f"> {para}\n")
        lines.append("\n---\n\n")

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
def vault():
    """Obsidian vault operations (move, backlinks, orphans, stats)."""
    pass


@vault.command("setup")
@click.pass_context
def vault_setup(ctx):
    """Detect and save vault name for obsidian-cli integration."""
    cfg = _get_config(ctx.obj.get("config_path"))
    ocli = _get_obsidian_cli(cfg)

    if not ocli.cli_available:
        console.print("[yellow]obsidian-cli not found.[/yellow]")
        console.print("Install: [cyan]brew install Yakitrak/yakitrak/obsidian-cli[/cyan]")
        console.print("Vault commands will still work with Python fallbacks.")

    # Try to detect vault name from the vault path
    vault_path = Path(cfg.vault_path)
    suggested_name = vault_path.name

    vault_name = click.prompt(
        "Vault name (as registered in Obsidian)",
        default=suggested_name,
    )

    cfg.vault_name = vault_name
    config_path = Path(ctx.obj.get("config_path")) if ctx.obj.get("config_path") else None
    save_config(cfg, config_path)
    console.print(f"[green]Vault name saved:[/green] {vault_name}")


@vault.command("move")
@click.argument("source")
@click.argument("dest")
@click.pass_context
def vault_move(ctx, source, dest):
    """Move a note and update all wikilinks vault-wide."""
    cfg = _get_config(ctx.obj.get("config_path"))
    ocli = _get_obsidian_cli(cfg)

    src_path = Path(cfg.vault_path) / source
    if not src_path.exists():
        console.print(f"[red]Source not found:[/red] {source}")
        return

    result = ocli.safe_move(source, dest)
    if ocli.cli_available:
        console.print(f"[green]Moved with wikilink updates:[/green] {source} -> {dest}")
    else:
        console.print(f"[yellow]Moved (no wikilink update — install obsidian-cli):[/yellow] {source} -> {dest}")


@vault.command("batch-move")
@click.argument("pattern")
@click.argument("dest_folder")
@click.option("--dry-run", is_flag=True, help="Preview moves without executing")
@click.pass_context
def vault_batch_move(ctx, pattern, dest_folder, dry_run):
    """Bulk move notes matching a glob pattern."""
    cfg = _get_config(ctx.obj.get("config_path"))
    ocli = _get_obsidian_cli(cfg)

    moves = ocli.batch_move(pattern, dest_folder, dry_run=dry_run)

    if not moves:
        console.print("[yellow]No files matched the pattern.[/yellow]")
        return

    table = Table(title="Batch Move" + (" (dry run)" if dry_run else ""))
    table.add_column("Source", style="cyan")
    table.add_column("Destination", style="green")
    for src, dest in moves:
        table.add_row(
            str(src.relative_to(Path(cfg.vault_path))),
            str(dest.relative_to(Path(cfg.vault_path))) if not dry_run else str(dest),
        )
    console.print(table)

    if dry_run:
        console.print(f"\n[dim]{len(moves)} files would be moved. Remove --dry-run to execute.[/dim]")
    else:
        console.print(f"\n[green]{len(moves)} files moved.[/green]")


@vault.command("backlinks")
@click.argument("note")
@click.pass_context
def vault_backlinks(ctx, note):
    """Find all notes that link to a given note."""
    cfg = _get_config(ctx.obj.get("config_path"))
    ocli = _get_obsidian_cli(cfg)

    backlinks = ocli.find_backlinks(note)

    if not backlinks:
        console.print(f"[yellow]No backlinks found for:[/yellow] {note}")
        return

    console.print(f"[bold]Backlinks to [[{note}]]:[/bold] ({len(backlinks)} notes)\n")
    for bl in backlinks:
        console.print(f"  {bl}")


@vault.command("orphans")
@click.option("-p", "--project", "project_name", default=None, help="Scope to a project")
@click.option("--folder", default=None, help="Scope to a specific folder path")
@click.pass_context
def vault_orphans(ctx, project_name, folder):
    """Find orphan notes (not linked from anywhere)."""
    cfg = _get_config(ctx.obj.get("config_path"))
    ocli = _get_obsidian_cli(cfg)

    scope = None
    if project_name:
        scope = Path("Project") / project_name
    elif folder:
        scope = Path(folder)

    orphans = ocli.find_orphans(scope)

    if not orphans:
        scope_label = str(scope) if scope else "vault"
        console.print(f"[green]No orphan notes found in {scope_label}.[/green]")
        return

    console.print(f"[bold]Orphan notes[/bold] ({len(orphans)}):\n")
    for o in orphans:
        console.print(f"  {o}")


@vault.command("stats")
@click.pass_context
def vault_stats(ctx):
    """Show note counts per top-level folder."""
    cfg = _get_config(ctx.obj.get("config_path"))
    ocli = _get_obsidian_cli(cfg)

    stats = ocli.vault_stats()

    table = Table(title="Vault Statistics")
    table.add_column("Folder", style="cyan")
    table.add_column("Notes", style="white", justify="right")

    total = stats.pop("_total", 0)
    for folder, count in sorted(stats.items()):
        table.add_row(folder, str(count))
    table.add_row("[bold]Total[/bold]", f"[bold]{total}[/bold]")

    console.print(table)
    if not _get_obsidian_cli(cfg).cli_available:
        console.print("[dim]Tip: install obsidian-cli for move/open features: brew install Yakitrak/yakitrak/obsidian-cli[/dim]")


@vault.command("open")
@click.argument("note")
@click.option("-s", "--section", default=None, help="Jump to a specific section heading")
@click.pass_context
def vault_open(ctx, note, section):
    """Open a note in the Obsidian app."""
    cfg = _get_config(ctx.obj.get("config_path"))
    ocli = _get_obsidian_cli(cfg)

    success = ocli.open_note(note, section)
    if success:
        console.print(f"[green]Opening:[/green] {note}" + (f" #{section}" if section else ""))
    else:
        console.print("[red]Failed to open note. Is Obsidian running?[/red]")


@vault.command("index")
@click.option("--force", is_flag=True, help="Force re-embed all files")
@click.pass_context
def vault_index(ctx, force):
    """Index vault with qmd for semantic search."""
    cfg = _get_config(ctx.obj.get("config_path"))
    ocli = _get_obsidian_cli(cfg)

    if not ocli.qmd_available:
        console.print("[yellow]qmd not found.[/yellow]")
        console.print("Install: [cyan]bun install -g https://github.com/tobi/qmd[/cyan]")
        return

    collection_name = cfg.vault_name or Path(cfg.vault_path).name
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
        transient=True,
    ) as progress:
        progress.add_task(f"Indexing vault as '{collection_name}'...", total=None)
        success = ocli.qmd_index(force=force)

    if success:
        console.print(f"[green]Vault indexed successfully.[/green] Collection: {collection_name}")
        if force:
            console.print("[dim]All embeddings regenerated (--force).[/dim]")
    else:
        console.print("[red]Indexing failed. Check logs for details.[/red]")


@vault.command("search")
@click.argument("query")
@click.option("--mode", type=click.Choice(["keyword", "semantic", "hybrid"]), default="hybrid", help="Search mode")
@click.option("-n", "--num-results", default=10, type=int, help="Number of results")
@click.option("-c", "--collection", default=None, help="Collection name override")
@click.pass_context
def vault_search(ctx, query, mode, num_results, collection):
    """Semantic search across vault notes using qmd."""
    cfg = _get_config(ctx.obj.get("config_path"))
    ocli = _get_obsidian_cli(cfg)

    if ocli.qmd_available:
        results = ocli.semantic_search(query, mode=mode, n=num_results, collection=collection)

        if not results:
            console.print(f"[yellow]No results for:[/yellow] {query}")
            console.print("[dim]Try 'vault index' first if you haven't indexed yet.[/dim]")
            return

        table = Table(title=f"Search: '{query}' ({mode} mode)")
        table.add_column("Path", style="cyan", max_width=50)
        table.add_column("Score", style="white", justify="right", width=8)
        table.add_column("Snippet", style="dim", max_width=60)

        for item in results:
            path = item.get("path", "")
            try:
                path = str(Path(path).relative_to(Path(cfg.vault_path)))
            except ValueError:
                pass
            score = item.get("score", item.get("rank", ""))
            snippet = item.get("snippet", item.get("content", ""))
            if isinstance(snippet, str):
                snippet = snippet[:100].replace("\n", " ").strip()
            else:
                snippet = ""
            table.add_row(path, str(score), snippet)

        console.print(table)
    else:
        # Fallback to grep search
        console.print("[dim]qmd not available, using text search. Install qmd for semantic search:[/dim]")
        console.print("[dim]  bun install -g https://github.com/tobi/qmd[/dim]\n")

        results = ocli.search_notes(query)
        if not results:
            console.print(f"[yellow]No results for:[/yellow] {query}")
            return

        for path, line in results[:num_results]:
            console.print(f"  [cyan]{path}[/cyan]")
            console.print(f"    {line[:100]}")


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
            path = pctx.update_context_file(
                router,
                tracker_file=cfg.output.tracker_file,
                vault_path=Path(cfg.vault_path),
                reference_file=cfg.output.reference_file,
            )

        console.print(f"  [green]Updated:[/green] {path}")

    if len(projects) > 1:
        global_path = update_global_context(
            vault_path=Path(cfg.vault_path),
            projects=projects,
            router=router,
        )
        console.print(f"\n[green]Global context updated:[/green] {global_path}")

    _print_usage(router)


@cli.group()
def questions():
    """Research question tracking."""
    pass


@questions.command("show")
@click.option("-p", "--project", "project_name", default=None, help="Project name (or all)")
@click.pass_context
def questions_show(ctx, project_name):
    """Show all research questions with status."""
    cfg = _get_config(ctx.obj.get("config_path"))
    vault_path = Path(cfg.vault_path)
    reader = _get_vault_reader(cfg)

    from ai_secretary.analysis.questions import parse_questions_file

    if project_name:
        projects = [project_name]
    else:
        projects = reader.discover_projects()

    found_any = False
    for pname in projects:
        project_path = vault_path / "Project" / pname
        questions_path = project_path / cfg.output.questions_file
        if not questions_path.exists():
            continue

        qs = parse_questions_file(questions_path)
        if not qs:
            continue

        found_any = True
        table = Table(title=f"Questions — {pname}", show_lines=True)
        table.add_column("Status", width=8)
        table.add_column("Question")
        table.add_column("Source", width=20)
        table.add_column("Tags", width=15)

        for q in qs:
            status_icon = {"open": "[ ]", "partial": "[~]", "answered": "[x]"}.get(q.status, "?")
            style = {"open": "", "partial": "yellow", "answered": "green"}.get(q.status, "")
            table.add_row(
                f"[{style}]{status_icon}[/{style}]" if style else status_icon,
                q.text[:80] + ("..." if len(q.text) > 80 else ""),
                q.source or "-",
                ", ".join(q.tags) if q.tags else "-",
            )
        console.print(table)

    if not found_any:
        console.print("[dim]No questions found. Run 'ai-secretary questions extract' first.[/dim]")


@questions.command("extract")
@click.option("-p", "--project", "project_name", default=None, help="Project name (or all)")
@click.pass_context
def questions_extract(ctx, project_name):
    """Auto-extract research questions from Idea.md and AI_Analysis."""
    cfg = _get_config(ctx.obj.get("config_path"))
    vault_path = Path(cfg.vault_path)
    reader = _get_vault_reader(cfg)

    from ai_secretary.analysis.questions import (
        extract_questions_from_project,
        parse_questions_file,
        write_questions_file,
    )

    if project_name:
        projects = [project_name]
    else:
        projects = reader.discover_projects()

    for pname in projects:
        project_path = vault_path / "Project" / pname
        if not project_path.exists():
            console.print(f"[red]Project not found: {pname}[/red]")
            continue

        # Extract new questions
        new_qs = extract_questions_from_project(project_path, cfg.output.analysis_folder, cfg.output.idea_file)

        # Load existing questions
        questions_path = project_path / cfg.output.questions_file
        existing_qs = parse_questions_file(questions_path) if questions_path.exists() else []
        existing_texts = {q.text.lower()[:60] for q in existing_qs}

        # Filter truly new questions
        added = []
        for q in new_qs:
            if q.text.lower()[:60] not in existing_texts:
                added.append(q)

        if added:
            merged = existing_qs + added
            write_questions_file(project_path, merged, pname, cfg.output.questions_file)
            console.print(f"[green]{pname}:[/green] Extracted {len(added)} new questions (total: {len(merged)})")
            for q in added:
                console.print(f"  [dim]+ {q.text[:80]}[/dim]")
        else:
            console.print(f"[dim]{pname}: No new questions found.[/dim]")


@questions.command("add")
@click.option("-p", "--project", "project_name", required=True, help="Project name")
@click.argument("question_text")
@click.pass_context
def questions_add(ctx, project_name, question_text):
    """Manually add a research question."""
    cfg = _get_config(ctx.obj.get("config_path"))
    vault_path = Path(cfg.vault_path)

    from ai_secretary.analysis.questions import (
        parse_questions_file,
        write_questions_file,
    )
    from ai_secretary.vault.models import ResearchQuestion

    project_path = vault_path / "Project" / project_name
    if not project_path.exists():
        console.print(f"[red]Project not found: {project_name}[/red]")
        return

    questions_path = project_path / cfg.output.questions_file
    existing = parse_questions_file(questions_path) if questions_path.exists() else []

    new_q = ResearchQuestion(
        text=question_text,
        source="manual",
        source_date=datetime.now().strftime("%Y-%m-%d"),
    )
    existing.append(new_q)
    write_questions_file(project_path, existing, project_name, cfg.output.questions_file)
    console.print(f"[green]Added question to {project_name}:[/green] {question_text}")


@questions.command("check")
@click.option("-p", "--project", "project_name", default=None, help="Project name (or all)")
@click.pass_context
def questions_check(ctx, project_name):
    """Check open questions against recent papers."""
    cfg = _get_config(ctx.obj.get("config_path"))
    vault_path = Path(cfg.vault_path)
    reader = _get_vault_reader(cfg)
    router = _get_router(cfg)

    from ai_secretary.analysis.questions import (
        parse_questions_file,
        check_questions_against_papers,
    )
    from ai_secretary.analysis.prompts import QUESTION_CHECK_PROMPT

    if project_name:
        projects = [project_name]
    else:
        projects = reader.discover_projects()

    for pname in projects:
        project_path = vault_path / "Project" / pname
        questions_path = project_path / cfg.output.questions_file
        if not questions_path.exists():
            continue

        qs = parse_questions_file(questions_path)
        open_qs = [q for q in qs if q.status == "open"]
        if not open_qs:
            continue

        # Load recent digests
        digest_text = _load_recent_digests(project_path, cfg.output.arxiv_digest_folder, max_files=5)
        if not digest_text or "no digests" in digest_text.lower():
            console.print(f"[dim]{pname}: No recent digests to check against.[/dim]")
            continue

        console.print(f"\n[bold]{pname}:[/bold] Checking {len(open_qs)} open questions...")
        matches = check_questions_against_papers(
            open_qs, digest_text, router, QUESTION_CHECK_PROMPT
        )

        if matches:
            console.print(f"  [bold yellow]Papers may address your questions:[/bold yellow]")
            for q, evidence in matches:
                console.print(f"    Q: {q.text[:70]}...")
                console.print(f"    [green]→ {evidence}[/green]")
        else:
            console.print(f"  [dim]No matches found in recent papers.[/dim]")

    _print_usage(router)


def _update_idea_status(idea_path: Path, new_status: str) -> None:
    """Update the status field in an idea note's frontmatter."""
    text = idea_path.read_text(encoding="utf-8")
    # Simple regex replacement in frontmatter
    import re
    new_text = re.sub(
        r"^(status:\s*)(\S+)",
        rf"\g<1>{new_status}",
        text,
        count=1,
        flags=re.MULTILINE,
    )
    idea_path.write_text(new_text, encoding="utf-8")


def _parse_keyword_response(response_text: str) -> tuple[list[str], list[str]]:
    """Parse LLM keyword extraction response into main and extra keyword lists."""
    main_keywords = []
    extra_keywords = []
    current_section = None

    for line in response_text.strip().splitlines():
        line = line.strip()
        if not line:
            continue
        if line.upper().startswith("MAIN"):
            current_section = "main"
            continue
        if line.upper().startswith("EXTRA"):
            current_section = "extra"
            continue
        # Skip header-like lines
        if line.startswith("#") or line.startswith("**"):
            continue

        # Clean the keyword
        keyword = line.lstrip("- •*").strip()
        if not keyword or len(keyword) > 60:
            continue

        if current_section == "main":
            main_keywords.append(keyword)
        elif current_section == "extra":
            extra_keywords.append(keyword)

    # Ensure reasonable limits
    main_keywords = main_keywords[:4]
    extra_keywords = extra_keywords[:8]

    return main_keywords, extra_keywords


def _run_post_promote_automation(
    cfg: Config,
    project_name: str,
    idea_content: str,
    config_path: str | None = None,
    skip_search: bool = False,
):
    """Run automated post-promotion steps: keywords, papers reference, memory update."""
    from ai_secretary.analysis.prompts import KEYWORD_EXTRACTION_PROMPT
    from ai_secretary.memory.context import ProjectContext

    vault_path = Path(cfg.vault_path)
    router = _get_router(cfg)
    reader = _get_vault_reader(cfg)

    # ── Step 1: Extract keywords via LLM and update config ──────────
    console.print(f"\n[bold cyan]Step 1/3:[/bold cyan] Extracting keywords from idea...")

    try:
        keyword_response = router.generate(
            prompt=KEYWORD_EXTRACTION_PROMPT.format(idea_content=idea_content),
            role="searcher",
            max_tokens=512,
        )
        main_keywords, extra_keywords = _parse_keyword_response(keyword_response.content)
    except Exception as e:
        console.print(f"  [yellow]LLM keyword extraction failed ({e}), falling back to text extraction[/yellow]")
        # Fallback: use existing keyword extraction from vault reader
        try:
            project = reader.read_project(project_name)
            extra_keywords = project.keywords[:10]
        except FileNotFoundError:
            extra_keywords = []
        main_keywords = []

    # Update config.yaml
    cfg.projects[project_name] = ProjectConfig(
        main_keywords=main_keywords,
        extra_keywords=extra_keywords,
        categories=None,
    )
    save_config(cfg, Path(config_path) if config_path else None)

    # Display keywords for user review
    console.print(f"  [green]Keywords saved to config.yaml:[/green]")
    if main_keywords:
        console.print(f"    [bold]main_keywords:[/bold] {', '.join(main_keywords)}")
    if extra_keywords:
        console.print(f"    [bold]extra_keywords:[/bold] {', '.join(extra_keywords)}")
    console.print(f"  [dim]Edit ~/.ai-secretary/config.yaml to refine these keywords[/dim]")

    # ── Step 2: Run papers reference ────────────────────────────────
    if not skip_search:
        console.print(f"\n[bold cyan]Step 2/3:[/bold cyan] Searching for related papers (3-year window)...")

        try:
            project = reader.read_project(project_name)
            # Merge keywords from config
            proj_cfg = cfg.projects.get(project_name)
            if proj_cfg and proj_cfg.extra_keywords:
                project.keywords = list(dict.fromkeys(project.keywords + proj_cfg.extra_keywords))

            categories = proj_cfg.categories if proj_cfg and proj_cfg.categories else None
            main_kw = proj_cfg.main_keywords if proj_cfg else []
            extra_kw = proj_cfg.extra_keywords if proj_cfg else []
            search_keywords = main_kw + extra_kw if (main_kw or extra_kw) else project.keywords[:15]
            sources = cfg.arxiv.search_sources
            known_titles = reader.get_all_known_paper_titles()

            from ai_secretary.analysis.summarizer import summarize_papers
            from ai_secretary.arxiv.search import search_arxiv_deep, score_relevance
            from ai_secretary.vault.writer import write_paper_reference, write_reference_md
            from ai_secretary.analysis.prompts import REFERENCE_ORGANIZER_PROMPT

            papers = []
            years = 3

            with Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                console=console,
            ) as progress:
                # ArXiv deep search
                if "arxiv" in sources:
                    task = progress.add_task("Searching ArXiv...", total=None)
                    arxiv_papers = search_arxiv_deep(
                        project, cfg.arxiv, categories,
                        main_keywords=main_kw, extra_keywords=extra_kw,
                        years=years, max_results=50,
                    )
                    papers.extend(arxiv_papers)
                    progress.update(task, description=f"ArXiv: {len(arxiv_papers)} papers found")

                # Google Scholar search
                if "scholar" in sources:
                    from ai_secretary.scholar.search import search_scholar
                    task_s = progress.add_task("Searching Google Scholar...", total=None)
                    year_from = datetime.now().year - years
                    scholar_papers = search_scholar(
                        main_keywords=main_kw,
                        extra_keywords=extra_kw,
                        project_name=project_name,
                        max_results=min(50, 30),
                        year_from=year_from,
                    )
                    arxiv_titles = {p.title.lower().strip() for p in papers}
                    for sp in scholar_papers:
                        if sp.title.lower().strip() not in known_titles and sp.title.lower().strip() not in arxiv_titles:
                            papers.append(sp)
                    progress.update(task_s, description=f"Scholar: {len([p for p in papers if p.source == 'scholar'])} papers")

                if papers:
                    progress.add_task("Scoring relevance...", total=None)
                    papers = score_relevance(papers, project, router)
                    papers = [p for p in papers if p.relevance_score >= cfg.arxiv.relevance_threshold]
                    papers.sort(key=lambda p: -p.relevance_score)

                    if papers:
                        console.print(f"  [dim]{len(papers)} relevant papers, summarizing...[/dim]")
                        progress.add_task("Summarizing papers...", total=None)
                        papers = summarize_papers(papers, project, router, cfg.arxiv.relevance_threshold)

            # Write individual Reference pages
            ref_count = 0
            for p in papers:
                if p.summary:
                    write_paper_reference(
                        project_path=project.path,
                        paper=p,
                        project_name=project_name,
                    )
                    ref_count += 1

            if ref_count:
                console.print(f"  [green]{ref_count} reference pages created[/green]")

            # Build entries and organize Reference.md
            if papers:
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

                paper_list_text = "\n".join(new_paper_entries)
                project_context = (
                    f"Keywords: {', '.join(search_keywords)}\n"
                    f"Ideas: {'; '.join(project.ideas[:5])}\n"
                )

                console.print(f"  [dim]Organizing {len(papers)} papers into reference file...[/dim]")

                organize_prompt = REFERENCE_ORGANIZER_PROMPT.format(
                    project_name=project_name,
                    project_context=project_context,
                    existing_reference="(new project — no existing reference)",
                    paper_list=paper_list_text,
                )

                with Progress(
                    SpinnerColumn(),
                    TextColumn("[progress.description]{task.description}"),
                    console=console,
                    transient=True,
                ) as progress:
                    progress.add_task("Generating organized reference file...", total=None)
                    organized = router.generate(
                        prompt=organize_prompt,
                        role="thinker",
                        max_tokens=8192,
                    ).content

                output_path = write_reference_md(
                    project_path=project.path,
                    organized_content=organized,
                    project_name=project_name,
                    reference_file=cfg.output.reference_file,
                )
                console.print(f"  [green]Reference file written:[/green] {output_path}")
            else:
                console.print(f"  [yellow]No relevant papers found[/yellow]")
        except Exception as e:
            console.print(f"  [red]Paper search failed: {e}[/red]")
            console.print(f"  [dim]You can run manually: ai-secretary papers reference -p '{project_name}'[/dim]")
    else:
        console.print(f"\n[dim]Step 2/3: Paper search skipped (--no-search)[/dim]")

    # ── Step 3: Run memory update ───────────────────────────────────
    console.print(f"\n[bold cyan]Step 3/3:[/bold cyan] Generating AI context...")

    try:
        project = reader.read_project(project_name)
        pctx = ProjectContext(project, cfg.output.context_file)

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task(f"Updating context for {project_name}...", total=None)
            path = pctx.update_context_file(
                router,
                tracker_file=cfg.output.tracker_file,
                vault_path=vault_path,
                reference_file=cfg.output.reference_file,
            )

        console.print(f"  [green]AI context written:[/green] {path}")
    except Exception as e:
        console.print(f"  [red]Memory update failed: {e}[/red]")
        console.print(f"  [dim]You can run manually: ai-secretary memory update -p '{project_name}'[/dim]")

    _print_usage(router)


@cli.group()
def idea():
    """Idea management — create, develop, and promote research ideas."""
    pass


@idea.command("list")
@click.pass_context
def idea_list(ctx):
    """List all ideas in potential/ with status."""
    cfg = _get_config(ctx.obj.get("config_path"))
    reader = _get_vault_reader(cfg)
    idea_names = reader.discover_ideas(cfg.output.idea_potential_folder)

    if not idea_names:
        console.print("[dim]No ideas found. Use 'ai-secretary idea new <name>' to create one.[/dim]")
        return

    table = Table(title="Research Ideas", show_lines=True)
    table.add_column("Name", style="bold")
    table.add_column("Status")
    table.add_column("Date")
    table.add_column("Tags")
    table.add_column("Related Interests")

    for name in idea_names:
        try:
            note = reader.read_idea_note(name, cfg.output.idea_potential_folder)
            status_style = {
                "raw": "dim",
                "developing": "yellow",
                "ready": "green",
                "promoted": "blue",
            }.get(note.status, "")
            table.add_row(
                name,
                f"[{status_style}]{note.status}[/{status_style}]",
                note.date or "-",
                ", ".join(note.tags) if note.tags else "-",
                ", ".join(note.related_interests) if note.related_interests else "-",
            )
        except Exception as e:
            table.add_row(name, f"[red]error: {e}[/red]", "-", "-", "-")

    console.print(table)


@idea.command("new")
@click.argument("name")
@click.pass_context
def idea_new(ctx, name):
    """Create a new idea note from template."""
    cfg = _get_config(ctx.obj.get("config_path"))
    vault_path = Path(cfg.vault_path)

    try:
        from ai_secretary.vault.writer import write_idea_template, write_idea_note
        write_idea_template(vault_path, cfg.output.template_folder)
        path = write_idea_note(vault_path, name, cfg.output.idea_potential_folder)
        console.print(f"[green]Created idea note:[/green] {path}")
        console.print(f"[dim]Template also saved to: {vault_path / cfg.output.template_folder / 'Idea Note.md'}[/dim]")
    except FileExistsError:
        console.print(f"[red]Idea '{name}' already exists.[/red]")
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")


@idea.command("develop")
@click.argument("name")
@click.option("--role", default="thinker", help="LLM role to use")
@click.option(
    "--backend",
    type=click.Choice(["api", "gemini", "claude"], case_sensitive=False),
    default=None,
    help="Chat backend (default: from config)",
)
@click.pass_context
def idea_develop(ctx, name, role, backend):
    """Launch an adversarial chat session to develop an idea."""
    from rich.markdown import Markdown

    cfg = _get_config(ctx.obj.get("config_path"))
    vault_path = Path(cfg.vault_path)
    reader = _get_vault_reader(cfg)
    backend_type = backend or cfg.chat.default_backend
    router = _get_router(cfg) if backend_type == "api" else None

    # Read idea note
    try:
        idea_note = reader.read_idea_note(name, cfg.output.idea_potential_folder)
    except FileNotFoundError:
        console.print(f"[red]Idea '{name}' not found in potential/[/red]")
        return

    # Update status to developing
    if idea_note.status == "raw":
        _update_idea_status(idea_note.path, "developing")

    # Gather context from ALL interest folders
    idea_base = vault_path / "Project" / "idea"
    all_digests = []
    if idea_base.exists():
        for interest_dir in sorted(idea_base.iterdir()):
            if interest_dir.is_dir() and interest_dir.name != "potential":
                digest_dir = interest_dir / cfg.output.arxiv_digest_folder
                if digest_dir.exists():
                    digest_text = _load_recent_digests(interest_dir, cfg.output.arxiv_digest_folder, max_files=3)
                    if digest_text and "no digests" not in digest_text.lower():
                        all_digests.append(f"### {interest_dir.name}\n{digest_text}")

    interest_digests = "\n\n".join(all_digests) if all_digests else "(no interest digests available)"

    # Gather annotations matched by idea keywords
    keywords = list(set((idea_note.tags or []) + (idea_note.related_interests or [])))
    annotation_text = ""
    if keywords:
        anns = _find_relevant_annotations(vault_path, keywords, name)
        if anns:
            ann_lines = []
            for a in anns[:15]:
                ann_lines.append(f"- **{a['title']}** ({a.get('year', '?')})")
                if a.get('summary'):
                    ann_lines.append(f"  {a['summary'][:200]}")
            annotation_text = "\n".join(ann_lines)

    if not annotation_text:
        annotation_text = "(no matching annotations)"

    # Extract research questions from the idea note itself
    idea_questions_text = ""
    try:
        from ai_secretary.analysis.questions import extract_questions_from_text
        idea_qs = extract_questions_from_text(idea_note.raw_content, source=name)
        if idea_qs:
            idea_questions_text = "\n".join(f"- {q.text}" for q in idea_qs[:10])
    except Exception:
        pass
    if not idea_questions_text:
        idea_questions_text = "(no questions extracted yet — discuss to surface them)"

    # Build system prompt
    system = IDEA_DEVELOP_SYSTEM_PROMPT.format(
        idea_content=idea_note.raw_content,
        interest_digests=interest_digests,
        annotations=annotation_text,
        open_questions=idea_questions_text,
    )

    console.print(f"\n[bold cyan]Idea Development Session: {name}[/bold cyan]")
    console.print(f"[dim]Status: {idea_note.status} | Tags: {', '.join(idea_note.tags) if idea_note.tags else 'none'}[/dim]")

    # Route to CLI backend if not API
    if backend_type != "api":
        from ai_secretary.chat.backend import create_backend
        from ai_secretary.chat.context import prepare_context_file, strip_vault_access_tags
        from ai_secretary.chat.passthrough import run_passthrough_mode

        cli_backend = create_backend(backend_type, cfg)
        if not cli_backend.is_available():
            console.print(f"[red]Error: {backend_type} CLI not found. Use --backend api[/red]")
            return

        persona_text = ""
        if role in cfg.roles:
            persona_path = cfg.personas_dir / cfg.roles[role].persona
            if persona_path.exists():
                persona_text = persona_path.read_text(encoding="utf-8")

        context_path = prepare_context_file(
            system_prompt=strip_vault_access_tags(system),
            persona_text=persona_text,
            vault_path=cfg.vault_path,
            project_name=name,
            digest_folder=cfg.output.arxiv_digest_folder,
            include_custom_commands=True,
        )

        console.print(f"[dim]Backend: {cli_backend.name} CLI (passthrough)[/dim]")
        console.print("[dim]Commands: /save /exit (others handled by CLI)[/dim]\n")

        run_passthrough_mode(
            backend=cli_backend,
            system_prompt_path=context_path,
            working_dir=vault_path,
            project_name=name,
            project_path=vault_path / "Project" / "idea",
            vault_path=vault_path,
            discussion_folder=cfg.output.discussion_folder,
            console=console,
        )
        return

    # API mode (existing behavior)
    if router is None:
        router = _get_router(cfg)
    console.print("[dim]Commands: /promote, /save, /refresh, /clear, /help, /exit[/dim]\n")

    history = []
    conversation_summary: str = ""

    while True:
        try:
            user_input = console.input("[bold green]You:[/bold green] ").strip()
        except (EOFError, KeyboardInterrupt):
            console.print("\n[dim]Session ended.[/dim]")
            _print_usage(router)
            break

        if not user_input:
            continue

        cmd = user_input.split()[0].lower() if user_input.startswith("/") else ""
        cmd_arg = user_input[len(cmd):].strip() if cmd else ""

        if cmd == "/exit":
            _print_usage(router)
            console.print("[dim]Session ended.[/dim]")
            break
        elif cmd == "/clear":
            history.clear()
            conversation_summary = ""
            console.print("[dim]Conversation cleared.[/dim]")
            continue
        elif cmd == "/help":
            console.print("  [dim]/promote  — promote this idea to a full project[/dim]")
            console.print("  [dim]/save     — save conversation[/dim]")
            console.print("  [dim]/refresh  — reload idea context[/dim]")
            console.print("  [dim]/clear    — clear conversation[/dim]")
            console.print("  [dim]/exit     — end session[/dim]")
            continue
        elif cmd == "/promote":
            project_name = cmd_arg or console.input("[bold]Project name: [/bold]").strip()
            if not project_name:
                console.print("[red]Project name required.[/red]")
                continue
            try:
                from ai_secretary.vault.writer import write_promoted_project
                # Gather discussion content
                disc = "\n\n".join(
                    f"**{m['role'].title()}**: {m['content']}" for m in history
                )
                project_dir = write_promoted_project(
                    vault_path, project_name,
                    idea_content=idea_note.raw_content,
                    discussion_content=disc,
                    idea_file=cfg.output.idea_file,
                    reference_file=cfg.output.reference_file,
                    todo_file=cfg.output.todo_file,
                    tracker_file=cfg.output.tracker_file,
                    progression_folder=cfg.output.progression_folder,
                    info_folder=cfg.output.info_folder,
                )
                _update_idea_status(idea_note.path, "promoted")
                console.print(f"[green]Project created at: {project_dir}[/green]")

                # Run automated post-promotion steps
                combined_content = idea_note.raw_content
                if disc:
                    combined_content += f"\n\n{disc}"
                _run_post_promote_automation(
                    cfg=cfg,
                    project_name=project_name,
                    idea_content=combined_content,
                    config_path=None,  # use default config path
                    skip_search=False,
                )
            except FileExistsError:
                console.print(f"[red]Project '{project_name}' already exists.[/red]")
            continue
        elif cmd == "/save":
            # Save discussion
            disc_dir = vault_path / "Project" / "idea" / "potential" / cfg.output.discussion_folder
            disc_dir.mkdir(parents=True, exist_ok=True)
            from datetime import datetime
            timestamp = datetime.now().strftime("%Y-%m-%d_%H%M")
            save_path = disc_dir / f"{name}_{timestamp}.md"
            lines_out = [f"# Idea Discussion: {name}\n\n"]
            for m in history:
                role_label = "You" if m["role"] == "user" else "AI"
                lines_out.append(f"**{role_label}**: {m['content']}\n\n")
            save_path.write_text("".join(lines_out), encoding="utf-8")
            console.print(f"[green]Saved to: {save_path}[/green]")
            continue
        elif cmd == "/refresh":
            try:
                idea_note = reader.read_idea_note(name, cfg.output.idea_potential_folder)
                # Re-extract questions
                idea_questions_text = ""
                try:
                    from ai_secretary.analysis.questions import extract_questions_from_text
                    idea_qs = extract_questions_from_text(idea_note.raw_content, source=name)
                    if idea_qs:
                        idea_questions_text = "\n".join(f"- {q.text}" for q in idea_qs[:10])
                except Exception:
                    pass
                if not idea_questions_text:
                    idea_questions_text = "(no questions extracted yet — discuss to surface them)"
                system = IDEA_DEVELOP_SYSTEM_PROMPT.format(
                    idea_content=idea_note.raw_content,
                    interest_digests=interest_digests,
                    annotations=annotation_text,
                    open_questions=idea_questions_text,
                )
                console.print("[dim]Context refreshed.[/dim]")
            except Exception as e:
                console.print(f"[red]Refresh failed: {e}[/red]")
            continue

        # Regular message
        history.append({"role": "user", "content": user_input})

        try:
            effective_system = _build_system_with_summary(system, conversation_summary)
            response = router.generate_chat(
                messages=history,
                role=role,
                system_prompt=effective_system,
                max_tokens=4096,
            )
            history.append({"role": "assistant", "content": response.content})
            # Process AI lookup/search requests
            _process_ai_lookup_requests(
                response.content, vault_path / "Project" / "idea", vault_path, history, console,
                arxiv_categories=cfg.arxiv.default_categories,
            )
            # Summarize old turns if history is getting long
            conversation_summary, _ = _maybe_summarize_history(
                history, conversation_summary, router, console,
            )
            console.print(f"\n[bold blue]AI:[/bold blue]")
            console.print(Markdown(_latex_to_unicode(response.content)))
            console.print()
        except Exception as e:
            console.print(f"[red]Error: {e}[/red]")
            history.pop()  # Remove failed user message


@idea.command("promote")
@click.argument("name")
@click.option("-n", "--project-name", required=True, help="Name for the new project")
@click.option("--no-search", is_flag=True, help="Skip automated paper search")
@click.option("--no-auto", is_flag=True, help="Skip all automation (keywords, search, context)")
@click.pass_context
def idea_promote(ctx, name, project_name, no_search, no_auto):
    """Graduate an idea to a full project folder."""
    cfg = _get_config(ctx.obj.get("config_path"))
    vault_path = Path(cfg.vault_path)
    reader = _get_vault_reader(cfg)

    try:
        idea_note = reader.read_idea_note(name, cfg.output.idea_potential_folder)
    except FileNotFoundError:
        console.print(f"[red]Idea '{name}' not found.[/red]")
        return

    try:
        from ai_secretary.vault.writer import write_promoted_project
        project_dir = write_promoted_project(
            vault_path, project_name,
            idea_content=idea_note.raw_content,
            idea_file=cfg.output.idea_file,
            reference_file=cfg.output.reference_file,
            todo_file=cfg.output.todo_file,
            tracker_file=cfg.output.tracker_file,
            progression_folder=cfg.output.progression_folder,
            info_folder=cfg.output.info_folder,
        )
        _update_idea_status(idea_note.path, "promoted")
        console.print(f"[green]Project created at: {project_dir}[/green]")
        console.print(f"[dim]Files: {cfg.output.idea_file}, {cfg.output.reference_file}, {cfg.output.todo_file}, {cfg.output.tracker_file}[/dim]")
        console.print(f"[dim]Folders: Reference/, ArXiv_Digest/, AI_Analysis/, {cfg.output.progression_folder}/, {cfg.output.info_folder}/[/dim]")

        if not no_auto:
            _run_post_promote_automation(
                cfg=cfg,
                project_name=project_name,
                idea_content=idea_note.raw_content,
                config_path=ctx.obj.get("config_path"),
                skip_search=no_search,
            )
        else:
            console.print(f"\n[yellow]Next steps (automation skipped):[/yellow]")
            console.print(f"  1. Add keywords: edit ~/.ai-secretary/config.yaml")
            console.print(f"  2. Or run: ai-secretary config sync")
            console.print(f"  3. Search papers: ai-secretary papers search -p '{project_name}'")

    except FileExistsError:
        console.print(f"[red]Project '{project_name}' already exists.[/red]")
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")



if __name__ == "__main__":
    cli()
