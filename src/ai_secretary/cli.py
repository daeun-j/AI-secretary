from __future__ import annotations

from datetime import datetime
from pathlib import Path

import click
from rich.console import Console
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table

from ai_secretary.config import DEFAULT_CONFIG_PATH, Config, ProjectConfig, init_config, load_config, save_config, get_user_description

console = Console()


def _log_cli(
    command: str,
    category: str,
    summary: str,
    project: str | None = None,
    topics: list[str] | None = None,
    user_input: str | None = None,
    ai_response: str | None = None,
) -> None:
    """Log a CLI command as user activity (best-effort, never raises)."""
    try:
        from ai_secretary.activity import log_activity
        log_activity(
            source=f"cli:{command}",
            category=category,
            summary=summary,
            project=project,
            topics=topics,
            user_input=user_input,
            ai_response=ai_response,
        )
    except Exception:
        pass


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

    # Ask for user description
    console.print("\n[bold cyan]Optional: Tell us about yourself[/bold cyan]")
    user_desc = click.prompt(
        "Brief description (e.g., '4th-year CS PhD student at UMD')",
        default="",
        show_default=False,
    )

    if user_desc:
        cfg = load_config(path)
        cfg.user_description = user_desc
        save_config(cfg, path)

    console.print(f"[green]Config created at:[/green] {path}")
    console.print("Edit it to add your API keys and project settings.")

    # Offer to set up research profile
    if click.confirm("\nSet up your research profile now? (for personalized advice)", default=True):
        ctx = click.Context(profile_setup)
        ctx.invoke(profile_setup)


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
        project_names = [p for p, pc in cfg.projects.items() if not pc.archived]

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
@click.option("--no-ai", is_flag=True, help="Skip Claude CLI AI insights")
@click.pass_context
def report_daily(ctx, no_ai):
    """Generate daily morning report with AI insights."""
    from ai_secretary.reports import generate_daily_report

    cfg = _get_config(ctx.obj.get("config_path"))
    reader = _get_vault_reader(cfg)

    console.print("[bold cyan]Generating daily report...[/bold cyan]")

    content, summary, report_path = generate_daily_report(cfg, reader, no_ai=no_ai)

    # Terminal summary
    now = datetime.now()
    day_long = now.strftime("%A, %B %-d, %Y")
    console.print(f"\n[bold]Daily Report — {day_long}[/bold]")

    if summary.get("deadline_summary"):
        console.print(f"  [dim]Deadlines:[/dim] {summary['deadline_summary']}")
    console.print(f"  [dim]Projects:[/dim] {summary.get('project_count', 0)} ({summary.get('phase_summary', '')})")
    console.print(f"  [dim]Suggested:[/dim] {summary.get('action_count', 0)} action(s)")

    if summary.get("ticktick_available"):
        tt = summary.get("ticktick_stats", {})
        parts = []
        if tt.get("overdue", 0) > 0:
            parts.append(f"[red]{tt['overdue']} overdue[/red]")
        if tt.get("due_today", 0) > 0:
            parts.append(f"{tt['due_today']} due today")
        if parts:
            console.print(f"  [dim]TickTick:[/dim] {', '.join(parts)}")

    if summary.get("has_ai_insights"):
        console.print("  [dim]AI Insights:[/dim] [green]included[/green]")

    if summary.get("cal_events"):
        from ai_secretary.calendar import format_events_for_terminal
        console.print("  [bold]Schedule:[/bold]")
        console.print(format_events_for_terminal(summary["cal_events"]))

    console.print(f"  [dim]Saved to:[/dim] {report_path}")
    console.print()
    _log_cli("report", "report", "Generated daily report")


@report.command("weekly")
@click.option("--no-ai", is_flag=True, help="Skip Claude CLI AI insights")
@click.pass_context
def report_weekly(ctx, no_ai):
    """Generate weekly retrospective report."""
    from ai_secretary.reports import generate_weekly_report

    cfg = _get_config(ctx.obj.get("config_path"))
    reader = _get_vault_reader(cfg)

    console.print("[bold cyan]Generating weekly report...[/bold cyan]")
    if not no_ai:
        console.print("[dim]This includes AI insights (use --no-ai to skip)...[/dim]")

    content, summary, report_path = generate_weekly_report(cfg, reader, no_ai=no_ai)

    # Terminal summary
    console.print(f"\n[bold]Weekly Report — Week {summary.get('week_num', '?')}[/bold]")

    vault_act = summary.get("vault_activity", {})
    console.print(f"  [dim]Papers completed:[/dim] {vault_act.get('papers_completed', 0)}")
    console.print(f"  [dim]Analyses run:[/dim] {vault_act.get('analyses_run', 0)}")

    if summary.get("ticktick_available"):
        console.print(f"  [dim]Tasks completed:[/dim] {summary.get('tasks_completed', 0)}")
        console.print(f"  [dim]Tasks open:[/dim] {summary.get('tasks_open', 0)}")

    if summary.get("has_ai_insights"):
        console.print("  [dim]AI Insights:[/dim] [green]included[/green]")

    console.print(f"  [dim]Saved to:[/dim] {report_path}")
    console.print()
    _log_cli("report", "report", "Generated weekly report")


@report.command("monthly")
@click.option("--no-ai", is_flag=True, help="Skip Claude CLI AI insights")
@click.pass_context
def report_monthly(ctx, no_ai):
    """Generate monthly research progress report."""
    from ai_secretary.reports import generate_monthly_report

    cfg = _get_config(ctx.obj.get("config_path"))
    reader = _get_vault_reader(cfg)

    console.print("[bold cyan]Generating monthly report...[/bold cyan]")
    if not no_ai:
        console.print("[dim]This includes AI insights (use --no-ai to skip)...[/dim]")

    content, summary, report_path = generate_monthly_report(cfg, reader, no_ai=no_ai)

    # Terminal summary
    console.print(f"\n[bold]Monthly Report — {summary.get('month_name', '?')}[/bold]")

    velocity = summary.get("velocity", {})
    console.print(f"  [dim]Papers completed:[/dim] {velocity.get('papers_completed', 0)}")
    console.print(f"  [dim]Analyses run:[/dim] {velocity.get('analyses_run', 0)}")
    console.print(f"  [dim]Avg papers/week:[/dim] {velocity.get('papers_per_week', '0.0')}")

    if summary.get("ticktick_available"):
        console.print(f"  [dim]Tasks completed:[/dim] {summary.get('tasks_completed', 0)}")

    if summary.get("has_ai_insights"):
        console.print("  [dim]AI Insights:[/dim] [green]included[/green]")

    console.print(f"  [dim]Saved to:[/dim] {report_path}")
    console.print()
    _log_cli("report", "report", "Generated monthly report")


@report.command("backfill")
@click.option("--type", "report_type", type=click.Choice(["daily", "weekly", "monthly"]), default="daily", help="Report type to backfill")
@click.option("--date", "date_str", default=None, help="Date string (YYYY-MM-DD for daily, YYYY-WNN for weekly, YYYY-MM for monthly)")
@click.pass_context
def report_backfill(ctx, report_type, date_str):
    """Backfill missing AI insights into an existing report."""
    from ai_secretary.reports import backfill_ai_insights

    cfg = _get_config(ctx.obj.get("config_path"))
    reader = _get_vault_reader(cfg)

    console.print(f"[bold cyan]Checking {report_type} report for missing AI insights...[/bold cyan]")

    success, message, report_path = backfill_ai_insights(cfg, reader, report_type, date_str)

    if success:
        console.print(f"  [green]{message}[/green]")
        console.print(f"  [dim]Updated:[/dim] {report_path}")
    else:
        console.print(f"  [yellow]{message}[/yellow]")
        if report_path:
            console.print(f"  [dim]File:[/dim] {report_path}")
        # Exit 1 when generation failed (not when already present)
        if "failed" in message.lower() or "not found" in message.lower():
            ctx.exit(1)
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
        cfg=cfg,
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


def _get_research_status_path(cfg=None):
    """Get research_status.md path from config (vault), with fallback."""
    if cfg is not None:
        from ai_secretary.config import get_research_status_path
        return get_research_status_path(cfg)
    try:
        from ai_secretary.config import load_config, get_research_status_path
        return get_research_status_path(load_config())
    except Exception:
        return Path(__file__).resolve().parent.parent.parent / "config" / "research_status.md"


def _fetch_scholar_publications(scholar_url: str) -> list[str]:
    """Fetch publications from Google Scholar URL."""
    import re

    # Extract user ID from URL
    match = re.search(r'user=([^&]+)', scholar_url)
    if not match:
        return []

    user_id = match.group(1)

    try:
        from scholarly import scholarly
        author = scholarly.search_author_id(user_id)
        author = scholarly.fill(author, sections=['publications'])

        lines = []
        for pub in author.get('publications', []):
            bib = pub.get('bib', {})
            title = bib.get('title', '?')
            year = bib.get('pub_year', '?')
            venue = bib.get('citation', '')
            cited = pub.get('num_citations', 0)
            # Extract short venue name
            if venue:
                short_venue = venue.split(',')[0].strip()
                lines.append(f"- [{year}] **{title}** | {short_venue} | cited: {cited}")
            else:
                lines.append(f"- [{year}] **{title}** | cited: {cited}")
        return lines
    except ImportError:
        return []
    except Exception:
        return []


def _write_research_status(
    year: str, university: str, quals: str, graduation: str,
    advisor: str, meeting_freq: str, career: str,
    areas: list[str], publications: list[str], scholar_url: str,
    under_review: str,
) -> None:
    """Write research_status.md from questionnaire answers."""
    from datetime import datetime

    lines = [
        "# Research Status",
        f"Last updated: {datetime.now().strftime('%Y-%m-%d')}",
        "",
        "## PhD Status",
    ]

    if year:
        lines.append(f"- **Year**: {year}")
    if university:
        lines.append(f"- **University**: {university}")
    if quals:
        lines.append(f"- **Quals**: {quals}")
    if graduation:
        lines.append(f"- **Expected graduation**: {graduation}")
    if advisor:
        advisor_line = f"- **Advisor**: {advisor}"
        if meeting_freq:
            advisor_line += f", meets {meeting_freq}"
        lines.append(advisor_line)
    if career:
        lines.append(f"- **Career goal**: {career}")

    if areas:
        lines.append("")
        lines.append("## Research Areas")
        for area in areas:
            lines.append(f"- {area}")

    lines.append("")
    lines.append("## Publication Record")

    if scholar_url:
        lines.append(f"Source: {scholar_url}")
        lines.append("")

    if publications:
        for pub in publications:
            lines.append(pub)
    else:
        lines.append("(No publications added yet. Run `namoo-ai profile setup` to update.)")

    if under_review:
        lines.append("")
        lines.append("### Under Review")
        lines.append(f"- {under_review}")

    lines.append("")
    lines.append("## Project Maturity")
    lines.append("(Auto-populated from vault Project/*/2. Project Tracker.md)")
    lines.append("")
    lines.append("| Project | Phase | Target | Deadline | Has Code | Has Results | Has Draft |")
    lines.append("|---------|-------|--------|----------|----------|-------------|-----------|")
    lines.append("")
    lines.append("## Update Rules")
    lines.append("")
    lines.append("This file has two layers:")
    lines.append("- **Static sections** (PhD Status, Publication Record): updated manually or when")
    lines.append("  new publications appear on Google Scholar.")
    lines.append("- **Dynamic sections** (Project Maturity): Namoo can refresh these by reading")
    lines.append("  vault `Project/*/2. Project Tracker.md` frontmatter (phase, target_conference,")
    lines.append("  deadline) during weekly reports.")

    _get_research_status_path().parent.mkdir(parents=True, exist_ok=True)
    _get_research_status_path().write_text("\n".join(lines) + "\n", encoding="utf-8")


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
        if pcfg.archived:
            continue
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

    mode = "full" if full else "incremental"
    _log_cli("profile", "admin", f"Updated interest profile ({mode})")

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


@profile.command("setup")
def profile_setup():
    """Interactive research profile setup."""
    from rich.panel import Panel

    console.print(Panel("Research Profile Setup", style="bold blue"))
    console.print("[dim]This builds your research profile so Namoo can give personalized advice.[/dim]")
    console.print("[dim]All fields are optional — press Enter to skip any question.[/dim]\n")

    # --- PhD Status ---
    console.print("[bold cyan]== PhD Status ==[/bold cyan]")

    year = click.prompt("What year of your PhD are you in? (e.g., 2nd, 4th)", default="", show_default=False)
    university = click.prompt("University and department", default="", show_default=False)
    quals = click.prompt("Quals status (passed / not yet / N/A)", default="", show_default=False)
    graduation = click.prompt("Expected graduation (e.g., Fall 2027)", default="", show_default=False)
    advisor = click.prompt("Advisor name", default="", show_default=False)
    meeting_freq = click.prompt("How often do you meet your advisor? (e.g., weekly)", default="", show_default=False)
    career = click.prompt("Career goal (academia / industry / undecided)", default="", show_default=False)

    # --- Research Areas ---
    console.print("\n[bold cyan]== Research Areas ==[/bold cyan]")
    console.print("[dim]Enter your main research areas, one per line. Empty line to finish.[/dim]")

    areas = []
    while True:
        area = click.prompt(f"  Research area {len(areas) + 1}", default="", show_default=False)
        if not area:
            break
        areas.append(area)

    # --- Publications ---
    console.print("\n[bold cyan]== Publications ==[/bold cyan]")
    scholar_url = click.prompt("Google Scholar profile URL (optional)", default="", show_default=False)

    publications = []
    if scholar_url:
        console.print("[dim]Attempting to fetch publications from Google Scholar...[/dim]")
        try:
            pubs = _fetch_scholar_publications(scholar_url)
            if pubs:
                publications = pubs
                console.print(f"[green]Found {len(pubs)} publications.[/green]")
            else:
                console.print("[yellow]Could not fetch publications. You can add them manually later.[/yellow]")
        except Exception:
            console.print("[yellow]Could not fetch publications. You can add them manually later.[/yellow]")

    # --- Current Projects ---
    console.print("\n[bold cyan]== Current Projects ==[/bold cyan]")

    # Try to auto-detect from vault
    try:
        cfg = _get_config(None)
        vault = Path(cfg.vault_path)
        project_dir = vault / "Project"
        if project_dir.exists():
            detected = [p.name for p in sorted(project_dir.iterdir())
                       if p.is_dir() and not p.name.startswith('.') and p.name != 'idea']
            if detected:
                console.print(f"[dim]Detected projects from vault: {', '.join(detected)}[/dim]")
    except Exception:
        pass

    under_review = click.prompt("Any papers currently under review? (e.g., 'ECCV 2026 - Dance Generation')", default="", show_default=False)

    # --- Build and write the profile ---
    _write_research_status(
        year=year, university=university, quals=quals, graduation=graduation,
        advisor=advisor, meeting_freq=meeting_freq, career=career,
        areas=areas, publications=publications, scholar_url=scholar_url,
        under_review=under_review,
    )

    console.print(f"\n[green]Research profile saved to:[/green] {_get_research_status_path()}")
    console.print("[dim]Namoo will use this to personalize research advice.[/dim]")


@cli.group()
@click.pass_context
def behavior(ctx):
    """Manage behavioral profile."""
    pass


@behavior.command("update")
@click.option("--full", is_flag=True, help="Full rebuild (not incremental)")
@click.pass_context
def behavior_update(ctx, full):
    """Update behavioral profile from activity logs."""
    from ai_secretary.analysis.activity_insights import (
        generate_behavioral_profile,
        update_behavioral_profile,
        load_behavioral_profile,
        BEHAVIORAL_PROFILE_PATH,
    )

    cfg = _get_config(ctx.obj.get("config_path"))

    console.print("[bold cyan]Updating behavioral profile...[/bold cyan]")

    if full or not load_behavioral_profile():
        console.print("[dim]Generating fresh profile from activity history (30 days)...[/dim]")
        profile_text = generate_behavioral_profile(cfg, days=30)
    else:
        console.print("[dim]Incremental update from recent activity (7 days)...[/dim]")
        profile_text = update_behavioral_profile(cfg, days=7)

    if not profile_text:
        console.print("[yellow]Not enough activity data to generate a profile.[/yellow]")
        return

    mode = "full" if full else "incremental"
    _log_cli("behavior", "admin", f"Updated behavioral profile ({mode})")

    console.print(f"\n[green]Profile saved to:[/green] {BEHAVIORAL_PROFILE_PATH}")
    lines = profile_text.strip().split("\n")[:10]
    for line in lines:
        console.print(f"  [dim]{line}[/dim]")
    if len(profile_text.strip().split("\n")) > 10:
        console.print(f"  [dim]... ({len(profile_text.strip().split(chr(10)))} lines total)[/dim]")


@behavior.command("show")
@click.pass_context
def behavior_show(ctx):
    """Show current behavioral profile."""
    from ai_secretary.analysis.activity_insights import (
        load_behavioral_profile,
        BEHAVIORAL_PROFILE_PATH,
    )
    from rich.markdown import Markdown

    profile_data = load_behavioral_profile()
    if not profile_data:
        console.print("[yellow]No behavioral profile yet. Run 'behavior update' to generate one.[/yellow]")
        return

    console.print(f"[dim]Profile: {BEHAVIORAL_PROFILE_PATH}[/dim]\n")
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


@ticktick.command("sync")
@click.option("--reading-list", "sync_reading", is_flag=True, help="Sync reading list to TickTick")
@click.option("--completions", "sync_completions", is_flag=True, help="Sync vault completions to TickTick")
@click.option("--from-ticktick", "sync_from_ticktick", is_flag=True, help="Sync completed TickTick tasks to vault reading list")
@click.option("--all", "sync_all", is_flag=True, help="Run all syncs")
@click.pass_context
def ticktick_sync(ctx, sync_reading, sync_completions, sync_from_ticktick, sync_all):
    """Sync between Obsidian vault and TickTick."""
    from ai_secretary.reports import sync_reading_to_ticktick, sync_vault_completions
    from ai_secretary.ticktick import is_configured

    if not is_configured():
        console.print("[red]TickTick not configured. Run `ai-secretary ticktick setup` first.[/red]")
        return

    cfg = _get_config(ctx.obj.get("config_path"))
    vault_path = Path(cfg.vault_path)

    # Default to --all if no flags specified
    if not sync_reading and not sync_completions and not sync_from_ticktick:
        sync_all = True

    if sync_all or sync_reading:
        console.print("[cyan]Syncing reading list → TickTick...[/cyan]")
        stats = sync_reading_to_ticktick(vault_path)
        console.print(f"  Created: {stats['created']}, Already exists: {stats['already_exists']}, Skipped: {stats['skipped']}")

    if sync_all or sync_completions:
        reader = _get_vault_reader(cfg)
        project_names = [n for n in reader.discover_projects() if n.lower() not in {"idea", "99. archive"}]
        console.print("[cyan]Syncing vault completions → TickTick...[/cyan]")
        stats = sync_vault_completions(vault_path, project_names)
        console.print(f"  Completed in TickTick: {stats['completed_in_ticktick']}, No match: {stats['no_match']}, Already done: {stats['already_done']}")

    if sync_all or sync_from_ticktick:
        console.print("[cyan]Syncing TickTick completions → vault reading list...[/cyan]")
        from ai_secretary.reports import sync_ticktick_to_vault
        stats = sync_ticktick_to_vault(vault_path)
        console.print(f"  Checked off: {stats['checked_off']}, No match: {stats['no_match']}, Already checked: {stats['already_checked']}")

    console.print("[green]Sync complete.[/green]")


@cli.group()
def papers():
    """Paper search and discovery commands."""
    pass


@papers.command("search")
@click.option("-p", "--project", "project_name", default=None, help="Specific project name")
@click.pass_context
def papers_search(ctx, project_name):
    """Search for recent papers using Claude CLI web search."""
    import tempfile

    from ai_secretary.chat.backend import create_backend
    from ai_secretary.interests import load_interest_profile, scan_all_vault_papers
    from ai_secretary.memory.context import ProjectContext

    cfg = _get_config(ctx.obj.get("config_path"))
    reader = _get_vault_reader(cfg)

    # Check Claude CLI availability
    cli_backend = create_backend("claude", cfg)
    if not cli_backend.is_available():
        console.print("[red]Claude CLI not found. Install it to use 'papers search'.[/red]")
        return

    if project_name:
        project_names = [project_name]
    else:
        project_names = reader.discover_projects()

    if not project_names:
        console.print("[yellow]No projects found in vault.[/yellow]")
        return

    for pname in project_names:
        console.print(f"\n[bold blue]Searching recent papers for:[/bold blue] {pname}")

        try:
            project = reader.read_project(pname)
        except FileNotFoundError:
            console.print(f"  [red]Project not found: {pname}[/red]")
            continue

        # Get project config
        proj_cfg = cfg.projects.get(pname)
        if proj_cfg and proj_cfg.extra_keywords:
            project.keywords = list(dict.fromkeys(project.keywords + proj_cfg.extra_keywords))

        main_kw = proj_cfg.main_keywords if proj_cfg else []
        extra_kw = proj_cfg.extra_keywords if proj_cfg else []
        search_keywords = main_kw + extra_kw if (main_kw or extra_kw) else project.keywords[:15]

        # Load AI context
        pctx = ProjectContext(project, cfg.output.context_file)
        ai_context = pctx.get_context_for_prompt()

        # Build dedup list from vault papers
        vault_papers = scan_all_vault_papers(Path(cfg.vault_path), [pname])
        existing_titles = "\n".join(f"- {vp.normalized}" for vp in vault_papers[:100])

        # Load last 2 ArXiv Digests as context
        digest_folder = cfg.output.arxiv_digest_folder if hasattr(cfg.output, 'arxiv_digest_folder') else "ArXiv_Digest"
        recent_digests = _load_recent_digests(project.path, digest_folder, max_files=2)

        # Build the prompt
        prompt = f"""\
Search for recent papers (published in the last 3-6 months) relevant to this research project.

PROJECT: {pname}
PHASE: {project.phase or 'Unknown'}
KEYWORDS: {', '.join(search_keywords)}

AI CONTEXT (project summary):
{ai_context if ai_context else '(none)'}

PAPERS ALREADY IN VAULT (do NOT include these):
{existing_titles if existing_titles else '(none)'}

RECENT DIGESTS (avoid repeating these findings):
{recent_digests if recent_digests else '(none)'}

TASK:
1. Use web search to find 10-20 recent papers (last 3-6 months) from ArXiv, conferences, and preprints
2. Focus on cutting-edge developments directly relevant to this project
3. For each paper provide: title, authors, year/month, ArXiv/URL link, and a 2-3 sentence summary

OUTPUT FORMAT (Obsidian-compatible markdown):
## Highly Relevant (directly related to project goals)
For each paper:
- **[[Paper Title]]** (Authors, Month Year) [link]
  - **What**: Core contribution
  - **How**: Key method
  - **Relevance**: Why it matters for this project

## Related Work (tangentially relevant or inspiring)
Same format as above.

## Connections
- Brief notes on how papers relate to each other and to the project

DO NOT fabricate papers. Only include real papers found via web search.
"""

        system_content = (
            "You are a research paper search assistant. "
            "Use web search to find real, recently published papers. "
            "Never fabricate titles, authors, or ArXiv IDs. "
            "Focus on the last 3-6 months of publications."
        )
        tmp = tempfile.NamedTemporaryFile(
            mode="w", suffix=".md", prefix="paper-search-",
            delete=False, encoding="utf-8",
        )
        tmp.write(system_content)
        tmp.close()
        system_path = Path(tmp.name)

        console.print(f"  [bold cyan]Searching via Claude CLI (web search)...[/bold cyan]")
        console.print(f"  [dim]Keywords: {', '.join(search_keywords[:10])}[/dim]")
        console.print(f"  [dim]This may take a few minutes...[/dim]")

        try:
            response = cli_backend.send_message(
                prompt=prompt,
                system_prompt_path=system_path,
                working_dir=Path(cfg.vault_path),
            )
            digest_content = response.content
        except Exception as e:
            console.print(f"  [red]Claude CLI error: {e}[/red]")
            continue
        finally:
            system_path.unlink(missing_ok=True)

        if not digest_content or digest_content.strip() == "(no response)":
            console.print("  [yellow]No results returned.[/yellow]")
            continue

        # Write digest to ArXiv_Digest/YYYY-MM-DD.md
        output_path = _write_digest_from_text(
            project_path=project.path,
            project_name=pname,
            content=digest_content,
            folder_name=digest_folder,
        )

        # Print cost info if available
        if response.cost_usd:
            console.print(f"  [dim]Cost: ${response.cost_usd:.4f}[/dim]")

        console.print(f"\n  [green]Digest written to:[/green] {output_path}")
        _log_cli("papers", "paper_work", f"Paper search for {pname}", project=pname)


@papers.command("interests")
@click.option("-n", "--name", "interest_name", default=None, help="Specific interest name")
@click.pass_context
def papers_interests(ctx, interest_name):
    """Search papers for personal interests using Claude CLI web search."""
    import tempfile

    from ai_secretary.chat.backend import create_backend
    from ai_secretary.interests import load_interest_profile, scan_all_vault_papers

    cfg = _get_config(ctx.obj.get("config_path"))
    reader = _get_vault_reader(cfg)

    # Check Claude CLI availability
    cli_backend = create_backend("claude", cfg)
    if not cli_backend.is_available():
        console.print("[red]Claude CLI not found. Install it to use 'papers interests'.[/red]")
        return

    if not cfg.interests:
        console.print("[yellow]No interests configured. Add them to config.yaml under 'interests:'[/yellow]")
        return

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

    # Build dedup list from vault papers
    vault_papers = scan_all_vault_papers(vault_path, [])
    existing_titles = "\n".join(f"- {vp.normalized}" for vp in vault_papers[:100])

    # Load interest profile
    profile = load_interest_profile()

    for iname in interest_names:
        console.print(f"\n[bold magenta]Searching interests:[/bold magenta] {iname}")

        icfg = cfg.interests[iname]
        search_keywords = icfg.main_keywords + icfg.extra_keywords

        # Load existing digests for this interest
        interest_path = idea_base / iname
        recent_digests = _load_recent_digests(interest_path, "ArXiv_Digest", max_files=2)

        prompt = f"""\
Search for noteworthy papers (last 5 years) related to this personal research interest.

INTEREST: {iname}
KEYWORDS: {', '.join(search_keywords)}

INTEREST PROFILE (broader research context):
{profile[:2000] if profile else '(none)'}

PAPERS ALREADY IN VAULT (do NOT include these):
{existing_titles[:3000] if existing_titles else '(none)'}

RECENT DIGESTS (avoid repeating these):
{recent_digests[:4000] if recent_digests else '(none)'}

CITATION-AGE WEIGHTING:
Apply a quality bar that scales with paper age:
- Papers from 2025-2026: Include if relevant (new and promising work is fine)
- Papers from 2024: Should show moderate impact (some citations, accepted at good venues)
- Papers from 2023: Should be well-cited or published at top venues
- Papers from 2021-2022: Only include if highly cited or clearly influential in the field
The older the paper, the higher the citation/impact bar. Recent papers get more leeway.

TASK:
1. Use web search to find 10-20 papers from the last 5 years related to this interest
2. Mix of: recent cutting-edge work + established impactful papers from the window
3. For each paper provide: title, authors, year, ArXiv/URL, citation count if available, and a 2-3 sentence summary

OUTPUT FORMAT (Obsidian-compatible markdown):
## Key Papers (high-impact, well-cited)
For each paper:
- **[[Paper Title]]** (Authors, Year) [link] ~citations if known
  - **What**: Core contribution
  - **How**: Key method
  - **Why notable**: Impact or novelty

## Recent Developments (last 6 months, promising new work)
Same format as above.

## Connections & Trends
- Brief notes on how papers relate, emerging directions, and open problems

DO NOT fabricate papers. Only include real papers found via web search.
"""

        system_content = (
            "You are a research paper search assistant. "
            "Use web search to find real papers. Never fabricate titles, authors, or ArXiv IDs. "
            "Apply citation-age weighting: older papers within the 5-year window must be more impactful to be included."
        )
        tmp = tempfile.NamedTemporaryFile(
            mode="w", suffix=".md", prefix="interest-search-",
            delete=False, encoding="utf-8",
        )
        tmp.write(system_content)
        tmp.close()
        system_path = Path(tmp.name)

        console.print(f"  [bold cyan]Searching via Claude CLI (web search)...[/bold cyan]")
        console.print(f"  [dim]Keywords: {', '.join(search_keywords[:10])}[/dim]")
        console.print(f"  [dim]This may take a few minutes...[/dim]")

        try:
            response = cli_backend.send_message(
                prompt=prompt,
                system_prompt_path=system_path,
                working_dir=vault_path,
            )
            digest_content = response.content
        except Exception as e:
            console.print(f"  [red]Claude CLI error: {e}[/red]")
            continue
        finally:
            system_path.unlink(missing_ok=True)

        if not digest_content or digest_content.strip() == "(no response)":
            console.print("  [yellow]No results returned.[/yellow]")
            continue

        # Write digest to Project/idea/<interest>/ArXiv_Digest/YYYY-MM-DD.md
        output_path = _write_digest_from_text(
            project_path=interest_path,
            project_name=iname,
            content=digest_content,
            folder_name="ArXiv_Digest",
        )

        if response.cost_usd:
            console.print(f"  [dim]Cost: ${response.cost_usd:.4f}[/dim]")

        console.print(f"\n  [green]Digest written to:[/green] {output_path}")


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
        search_terms.extend(project_cfg.main_keywords[:3])
    search_terms.extend(project.keywords[:3])
    # qmd fails on very long queries; keep under ~120 chars
    unique_terms = list(dict.fromkeys(search_terms))
    query = ""
    for term in unique_terms:
        candidate = f"{query} {term}".strip() if query else term
        if len(candidate) > 120:
            break
        query = candidate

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
@click.option("--vault-only", is_flag=True, help="Only use vault annotations, skip web search")
@click.pass_context
def papers_reference(ctx, project_name, vault_only):
    """Foundational literature survey: find seminal, highly-cited papers via Claude CLI web search."""
    import tempfile

    from ai_secretary.chat.backend import create_backend
    from ai_secretary.interests import load_interest_profile, scan_all_vault_papers
    from ai_secretary.memory.context import ProjectContext
    from ai_secretary.vault.writer import write_reference_md

    cfg = _get_config(ctx.obj.get("config_path"))
    reader = _get_vault_reader(cfg)

    # Check Claude CLI availability
    cli_backend = create_backend("claude", cfg)
    if not cli_backend.is_available():
        console.print("[red]Claude CLI not found. Install it to use 'papers reference'.[/red]")
        return

    try:
        project = reader.read_project(project_name)
    except FileNotFoundError:
        console.print(f"[red]Project not found: {project_name}[/red]")
        return

    console.print(f"\n[bold blue]Foundational literature survey for:[/bold blue] {project_name}")

    # Get project config
    proj_cfg = cfg.projects.get(project_name)
    if proj_cfg and proj_cfg.extra_keywords:
        project.keywords = list(dict.fromkeys(project.keywords + proj_cfg.extra_keywords))

    main_kw = proj_cfg.main_keywords if proj_cfg else []
    extra_kw = proj_cfg.extra_keywords if proj_cfg else []
    search_keywords = main_kw + extra_kw if (main_kw or extra_kw) else project.keywords[:15]

    # Load AI context
    pctx = ProjectContext(project, cfg.output.context_file)
    ai_context = pctx.get_context_for_prompt()

    # Load interest profile
    profile = load_interest_profile()

    # Build dedup list from vault papers
    vault_papers = scan_all_vault_papers(Path(cfg.vault_path), [project_name])
    existing_titles = "\n".join(f"- {vp.normalized}" for vp in vault_papers[:100])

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

    if vault_only:
        # vault-only mode: just organize existing vault annotations into Reference.md
        if not vault_entries:
            console.print("  [yellow]No relevant vault annotations found.[/yellow]")
            return

        vault_list = chr(10).join(vault_entries)
        prompt = f"""\
Organize these vault annotations into a structured Reference.md for the project "{project_name}".

KEYWORDS: {', '.join(search_keywords)}
EXISTING REFERENCE.MD: {existing_content if existing_content else '(none)'}

VAULT ANNOTATIONS:
{vault_list}

Create hierarchical headings grouping papers by methodology, topic, or contribution type.
Use [[wikilinks]] for all vault papers.
"""
    else:
        prompt = f"""\
Perform a comprehensive foundational literature survey for this research project. This is the initial reference collection — find the most important and influential papers in this field.

PROJECT: {project_name}
PHASE: {project.phase or 'Unknown'}
KEYWORDS: {', '.join(search_keywords)}

AI CONTEXT (project summary):
{ai_context if ai_context else '(none)'}

INTEREST PROFILE:
{profile if profile else '(none)'}

EXISTING REFERENCE.MD (preserve and extend):
{existing_content if existing_content else '(no existing reference file)'}

PAPERS ALREADY IN VAULT (reference via [[wikilinks]], don't re-search):
{existing_titles if existing_titles else '(none)'}

VAULT ANNOTATIONS RELEVANT TO THIS PROJECT:
{chr(10).join(vault_entries) if vault_entries else '(none found)'}

TASK:
1. Search for the most foundational and impactful papers in this research area
2. Include: seminal works that established the field, highly-cited method papers, key survey/review papers, important benchmarks and datasets papers
3. Find at least 15-25 important papers NOT already in the vault
4. For each paper: title, authors, year, ArXiv/URL, and 2-3 sentences on why it's foundational
5. Organize ALL papers (existing vault + new) into a hierarchical Reference.md

OUTPUT FORMAT:
- Hierarchical headings: # Category, ## Subcategory
- Vault papers: `- [[wikilink|Title]]` with relevance notes
- New papers: `- **Title** (Authors, Year) [link]` with relevance notes
- Group by: methodology, theoretical foundation, application domain
- Include a "Survey & Review Papers" section
- Include a "Foundational Methods" section
- Mark new additions with `<!-- AI-added -->`

DO NOT fabricate papers. Use web search to find real papers with real ArXiv IDs.
Prioritize quality and impact over quantity. These should be papers every researcher in this field should know.
"""

    system_content = (
        "You are a research literature survey assistant specializing in foundational paper discovery. "
        "Use web search to find real papers. Never fabricate titles, authors, or ArXiv IDs. "
        "Prioritize seminal, highly-cited, and influential papers."
    )
    tmp = tempfile.NamedTemporaryFile(
        mode="w", suffix=".md", prefix="reference-search-",
        delete=False, encoding="utf-8",
    )
    tmp.write(system_content)
    tmp.close()
    system_path = Path(tmp.name)

    console.print(f"  [bold cyan]Searching via Claude CLI (web search)...[/bold cyan]")
    console.print(f"  [dim]Keywords: {', '.join(search_keywords[:10])}[/dim]")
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
        return
    finally:
        system_path.unlink(missing_ok=True)

    if not organized or organized.strip() == "(no response)":
        console.print("  [yellow]No results returned.[/yellow]")
        return

    # Write Reference.md
    ref_path = write_reference_md(
        project_path=project.path,
        organized_content=organized,
        project_name=project_name,
        reference_file=cfg.output.reference_file,
    )

    if ref_path.name == "Reference_AI_Draft.md":
        console.print(f"  [yellow]Existing reference file preserved[/yellow]")
        console.print(f"  [green]AI draft written to:[/green] {ref_path}")
        console.print(f"  [dim]Review and merge manually into reference file[/dim]")
    else:
        console.print(f"  [green]Reference file written to:[/green] {ref_path}")

    # Print cost info if available
    if response.cost_usd:
        console.print(f"  [dim]Cost: ${response.cost_usd:.4f}[/dim]")


@cli.command()
@click.option("-p", "--project", "project_name", default=None, help="Specific project name")
@click.option("--deep", is_flag=True, help="Deep analysis with mathematical rigor")
@click.option("--tough", is_flag=True, help="Harsh adversarial critique (NeurIPS reviewer mode)")
@click.option(
    "--mode", "feedback_mode", default=None,
    type=click.Choice(["explore", "formulate", "stress-test", "pre-submit", "post-review"]),
    help="Feedback mode (interactive selection if omitted with -p)",
)
@click.option("--focus", "focus_area", default="", help="Specific area to focus feedback on")
@click.option("--reviews", "reviews_path", default=None, type=click.Path(exists=True),
              help="Path to reviewer comments file (for post-review mode)")
@click.pass_context
def analyze(ctx, project_name, deep, tough, feedback_mode, focus_area, reviews_path):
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

    # --- Normalize feedback_mode (CLI uses hyphens, code uses underscores) ---
    _mode_cli_map = {
        "explore": "explore",
        "formulate": "formulate",
        "stress-test": "stress_test",
        "pre-submit": "pre_submit",
        "post-review": "post_review",
    }
    resolved_mode = _mode_cli_map.get(feedback_mode) if feedback_mode else None

    # --- Load reviewer comments if path provided ---
    reviewer_comments = ""
    if reviews_path:
        reviewer_comments = Path(reviews_path).read_text(encoding="utf-8")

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

        # --- Interactive feedback mode selection (single project, no --mode) ---
        proj_mode = resolved_mode
        proj_focus = focus_area
        proj_reviews = reviewer_comments

        if project_name and not resolved_mode:
            # Show project info
            tracker_path = project.path / cfg.output.tracker_file
            phase_str = ""
            if tracker_path.exists():
                try:
                    raw_tracker = tracker_path.read_text(encoding="utf-8")
                    import yaml as _yaml
                    if raw_tracker.startswith("---"):
                        fm_end = raw_tracker.find("---", 3)
                        if fm_end != -1:
                            fm = _yaml.safe_load(raw_tracker[3:fm_end])
                            if fm and isinstance(fm, dict):
                                phase_str = fm.get("phase", "")
                except Exception:
                    pass

            # Find last analysis date
            analysis_dir = project.path / cfg.output.analysis_folder
            last_analysis = ""
            if analysis_dir.exists():
                analysis_files = sorted(analysis_dir.glob("*.md"), reverse=True)
                if analysis_files:
                    last_analysis = analysis_files[0].stem  # YYYY-MM-DD

            info_parts = []
            if phase_str:
                info_parts.append(f"Phase: {phase_str}")
            if last_analysis:
                info_parts.append(f"Last analysis: {last_analysis}")
            if info_parts:
                console.print(f"  [dim]{' | '.join(info_parts)}[/dim]")

            console.print("\n  [bold]What kind of feedback do you need?[/bold]")
            console.print("  [cyan]1[/cyan] Explore     — compare research directions")
            console.print("  [cyan]2[/cyan] Formulate   — help formalize an approach")
            console.print("  [cyan]3[/cyan] Stress-test — adversarial critique [dim](default)[/dim]")
            console.print("  [cyan]4[/cyan] Pre-submit  — simulate reviewer feedback")
            console.print("  [cyan]5[/cyan] Post-review — respond to actual reviews")

            choice = click.prompt("\n  Choose", default="3", show_default=False)
            _choice_map = {
                "1": "explore", "2": "formulate", "3": "stress_test",
                "4": "pre_submit", "5": "post_review",
                "explore": "explore", "formulate": "formulate",
                "stress_test": "stress_test", "stress-test": "stress_test",
                "pre_submit": "pre_submit", "pre-submit": "pre_submit",
                "post_review": "post_review", "post-review": "post_review",
            }
            proj_mode = _choice_map.get(choice.strip(), "stress_test")

            if not proj_focus:
                proj_focus = click.prompt(
                    "  Focus on anything specific? (Enter to skip)",
                    default="", show_default=False,
                )

            if proj_mode == "post_review" and not proj_reviews:
                reviews_file = click.prompt(
                    "  Path to reviewer comments file",
                    type=click.Path(exists=True),
                )
                proj_reviews = Path(reviews_file).read_text(encoding="utf-8")

            from ai_secretary.analysis.prompts import FEEDBACK_MODES
            console.print(
                f"\n  [bold green]→ {FEEDBACK_MODES.get(proj_mode, proj_mode)}[/bold green]"
                + (f" | Focus: {proj_focus}" if proj_focus else "")
            )

        # Default to stress_test when running all projects or mode not set
        if not proj_mode:
            proj_mode = "stress_test"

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

        # --- Critique checkpoint callback (interactive, single project only) ---
        def _critique_checkpoint(critique_text: str) -> str:
            """Show critique/feedback and let researcher steer refinement."""
            console.print("\n[bold yellow]── Feedback from Claude ──[/bold yellow]\n")
            console.print(critique_text)
            console.print("\n[bold yellow]─────────────────────────[/bold yellow]\n")

            guidance = click.prompt(
                "  Which points should be addressed?\n"
                "  [a]ll (default) / [s]kip refinement / or type your guidance",
                default="a",
                show_default=False,
            )
            guidance = guidance.strip()

            if guidance.lower() in ("a", "all", ""):
                return ""
            elif guidance.lower() in ("s", "skip"):
                return "SKIP"
            else:
                return guidance

        on_critique_cb = _critique_checkpoint if project_name else None

        # --- Try multi-model analysis (Gemini Pro + Claude CLI) ---
        use_multimodel = True
        try:
            from ai_secretary.chat.backend import create_backend
            claude_check = create_backend("claude", cfg)
            if not claude_check.is_available():
                use_multimodel = False
                console.print("  [dim]Claude CLI not available, using API-only pipeline[/dim]")
        except Exception:
            use_multimodel = False

        analysis = None

        if use_multimodel:
            from ai_secretary.analysis.idea_analyzer import analyze_idea_multimodel

            # We manage Progress manually so we can pause it for the
            # interactive critique checkpoint.
            progress = Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                console=console,
            )
            progress.start()
            task = progress.add_task("Step 1/4: Starting...", total=None)

            def on_step_mm(name: str, num: int, total: int):
                progress.update(task, description=f"Step {num}/{total}: {name}...")

            # Wrap critique callback to pause/resume spinner
            def _critique_with_pause(critique_text: str) -> str:
                progress.stop()
                try:
                    return _critique_checkpoint(critique_text)
                finally:
                    progress.start()

            on_critique_wrapped = _critique_with_pause if on_critique_cb else None

            try:
                try:
                    analysis = analyze_idea_multimodel(
                        project=project,
                        router=router,
                        cfg=cfg,
                        annotations=related_anns,
                        deep=deep,
                        tough=tough,
                        digest_text=digest_text,
                        ai_context=ai_context,
                        analysis_folder=cfg.output.analysis_folder,
                        reference_md_content=ref_md_content,
                        on_step=on_step_mm,
                        open_questions=open_questions_text,
                        tracker_file=cfg.output.tracker_file,
                        vault_path=cfg.vault_path,
                        feedback_mode=proj_mode,
                        focus_area=proj_focus,
                        reviewer_comments=proj_reviews,
                        on_critique=on_critique_wrapped,
                    )
                except Exception as e:
                    use_multimodel = False
                    console.print(f"  [dim]Multi-model failed ({type(e).__name__}), falling back to API-only pipeline[/dim]")
            finally:
                progress.stop()

        if not use_multimodel:
            # --- Fallback: original multi-step analysis with progress ---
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
        pipeline_label = "multi-model" if use_multimodel else "API-only"
        console.print(f"  [dim]Pipeline: {pipeline_label} | Context: {n_anns} annotations, digests, "
                       f"{'with' if ai_context else 'no'} AI context + tracker{evidence_info}[/dim]")
        console.print(f"  [green]Analysis written to:[/green] {output_path}")
        _log_cli("analyze", "analysis", f"Analyzed project (deep={deep})", project=pname)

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


def _write_digest_from_text(
    project_path: Path,
    project_name: str,
    content: str,
    folder_name: str = "ArXiv_Digest",
) -> Path:
    """Write a free-form digest markdown to the ArXiv_Digest folder."""
    from datetime import datetime
    import yaml as _yaml

    date = datetime.now()
    date_str = date.strftime("%Y-%m-%d")
    output_dir = project_path / folder_name
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"{date_str}.md"

    meta = {
        "date": date_str,
        "type": "ai-arxiv-digest",
        "project": project_name,
        "tags": ["ai-generated", "arxiv-digest"],
    }

    lines = ["---"]
    lines.append(_yaml.dump(meta, default_flow_style=False).strip())
    lines.append("---\n")
    lines.append(f"# ArXiv Digest — {project_name}\n")
    lines.append(content)

    output_path.write_text("\n".join(lines), encoding="utf-8")
    return output_path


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
You are an adversarial research advisor helping {user_description} develop a raw research idea \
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
- When the researcher describes a vague approach, demand specifics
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
You are an AI research advisor having a casual conversation with {user_description}. You have deep context about their project loaded below.

PROJECT: {project_name}

AI CONTEXT (comprehensive project summary):
{ai_context}

PROJECT TRACKER (researcher's current state):
{project_tracker}

PAPER ORGANIZATION (Reference):
{reference_md}

{open_questions}

{research_status}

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

{open_questions}

{research_status}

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

    # Load research status + direction profiles from vault Agent/
    research_status_text = ""
    if _get_research_status_path().exists():
        try:
            raw = _get_research_status_path().read_text(encoding="utf-8")
            research_status_text = "RESEARCHER PROFILE:\n" + raw
        except OSError:
            pass

    # research_direction.md — research lens, philosophical framing, career strategy
    from ai_secretary.config import get_vault_agent_dir
    direction_path = get_vault_agent_dir(cfg) / "research_direction.md"
    if direction_path.exists():
        try:
            raw = direction_path.read_text(encoding="utf-8")
            research_status_text += "\n\nRESEARCH DIRECTION & STRATEGY:\n" + raw
        except OSError:
            pass

    # Build system prompt
    if deep:
        system = DEEP_CHAT_SYSTEM_PROMPT.format(
            project_name=project_name,
            ai_context=ai_context or "(not yet generated — run 'memory update' first)",
            project_tracker=tracker_text,
            reference_md=ref_text,
            open_questions=questions_text,
            research_status=research_status_text,
        )
        mode_label = "[bold red]DEEP MODE[/bold red] — adversarial discussion"
    else:
        system = CHAT_SYSTEM_PROMPT.format(
            project_name=project_name,
            ai_context=ai_context or "(not yet generated — run 'memory update' first)",
            project_tracker=tracker_text,
            reference_md=ref_text,
            open_questions=questions_text,
            research_status=research_status_text,
            user_description=get_user_description(cfg),
        )
        mode_label = f"[dim]Role: {role}[/dim]"

    # Stats
    console.print(f"  {mode_label}")
    has_tracker = not tracker_text.startswith("(no Project Tracker") and not tracker_text.startswith("(Project Tracker exists but")
    tracker_tag = " + tracker" if has_tracker else ""
    console.print(f"  [dim]Context: AI_Context + Reference{tracker_tag}[/dim]")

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
                include_custom_commands=False,
                include_vault_instructions=(primary_type != "api"),
                project_path=project.path,
                discussion_folder=cfg.output.discussion_folder,
            )
            secondary_context = prepare_context_file(
                system_prompt=EVALUATE_SYSTEM_PROMPT.format(
                    project_name=project_name,
                    ai_context_summary=ai_context if ai_context else "(no context)",
                ),
                persona_text="",
                vault_path=cfg.vault_path,
                project_name=project_name,
                include_custom_commands=False,
                include_vault_instructions=(secondary_type != "api"),
                project_path=project.path,
                discussion_folder=cfg.output.discussion_folder,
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
                ai_context_summary=ai_context if ai_context else "",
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
                include_custom_commands=True,
                project_path=project.path,
                discussion_folder=cfg.output.discussion_folder,
            )

            console.print(f"  [dim]Backend: {cli_backend.name} CLI (passthrough)[/dim]")
            console.print(f"  [dim]Commands: /save /summary /exit (others handled by CLI)[/dim]")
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
                # Reload research status + direction
                research_status_text = ""
                if _get_research_status_path().exists():
                    try:
                        raw = _get_research_status_path().read_text(encoding="utf-8")
                        research_status_text = "RESEARCHER PROFILE:\n" + raw
                    except OSError:
                        pass
                direction_path = get_vault_agent_dir(cfg) / "research_direction.md"
                if direction_path.exists():
                    try:
                        raw = direction_path.read_text(encoding="utf-8")
                        research_status_text += "\n\nRESEARCH DIRECTION & STRATEGY:\n" + raw
                    except OSError:
                        pass
                if deep:
                    system = DEEP_CHAT_SYSTEM_PROMPT.format(
                        project_name=project_name,
                        ai_context=ai_context or "(not yet generated)",
                        project_tracker=tracker_text,
                        reference_md=ref_text,
                        open_questions=questions_text,
                        research_status=research_status_text,
                    )
                else:
                    system = CHAT_SYSTEM_PROMPT.format(
                        project_name=project_name,
                        ai_context=ai_context or "(not yet generated)",
                        project_tracker=tracker_text,
                        reference_md=ref_text,
                        open_questions=questions_text,
                        research_status=research_status_text,
                        user_description=get_user_description(cfg),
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

            # Log this turn (summarize AI response via local LLM)
            from ai_secretary.activity import summarize_response
            _log_cli(
                "chat", "chat", f"Chat turn in {project_name}",
                project=project_name,
                user_input=user_input,
                ai_response=summarize_response(assistant_msg),
            )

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
def interactions():
    """Cross-session interaction search (FTS5 index over activity logs)."""
    pass


@interactions.command("rebuild")
def interactions_rebuild():
    """Rebuild the FTS5 index from vault activity logs."""
    from ai_secretary.memory.interactions_db import rebuild_from_vault
    result = rebuild_from_vault()
    console.print(
        f"[green]Rebuilt[/green] interactions index: "
        f"[cyan]{result['entries_indexed']}[/cyan] entries from "
        f"[cyan]{result['files_scanned']}[/cyan] files"
    )
    console.print(f"[dim]{result['db_path']}[/dim]")


@interactions.command("search")
@click.argument("query")
@click.option("--since", default=None, help="Start date YYYY-MM-DD")
@click.option("--until", default=None, help="End date YYYY-MM-DD")
@click.option("-p", "--project", default=None, help="Project filter")
@click.option("-c", "--category", default=None, help="Category filter")
@click.option("-n", "--limit", default=10, type=int)
def interactions_search(query, since, until, project, category, limit):
    """Search past interactions by keyword."""
    from ai_secretary.memory.interactions_db import search
    results = search(
        query, since=since, until=until,
        project=project, category=category, limit=limit,
    )
    if not results:
        console.print(f"[yellow]No matches for:[/yellow] {query}")
        return
    for r in results:
        header = f"[cyan]{r['ts'][:16]}[/cyan] | {r['source']} | {r['category']}"
        if r["project"]:
            header += f" | [magenta]{r['project']}[/magenta]"
        console.print(header)
        if r["summary"]:
            console.print(f"  {r['summary']}")
        if r["user_input"]:
            snippet = r["user_input"][:160].replace("\n", " ")
            console.print(f"  [dim]> {snippet}[/dim]")
        console.print()


@interactions.command("stats")
def interactions_stats():
    """Show index statistics."""
    from ai_secretary.memory.interactions_db import stats
    info = stats()
    console.print(f"[green]Total entries:[/green] {info.get('total', 0)}")
    console.print(f"[dim]First:[/dim] {info.get('first_ts', 'n/a')}")
    console.print(f"[dim]Last:[/dim]  {info.get('last_ts', 'n/a')}")
    console.print(f"[dim]DB:[/dim]    {info.get('db_path', '')}")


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
    console.print(f"  [dim]Edit config/config.yaml to refine these keywords[/dim]")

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
        user_description=get_user_description(cfg),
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
            include_custom_commands=True,
            project_path=vault_path / "Project" / "idea",
            discussion_folder=cfg.output.discussion_folder,
        )

        console.print(f"[dim]Backend: {cli_backend.name} CLI (passthrough)[/dim]")
        console.print("[dim]Commands: /save /summary /exit (others handled by CLI)[/dim]\n")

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
                    user_description=get_user_description(cfg),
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
            console.print(f"  1. Add keywords: edit config/config.yaml")
            console.print(f"  2. Or run: ai-secretary config sync")
            console.print(f"  3. Search papers: ai-secretary papers search -p '{project_name}'")

    except FileExistsError:
        console.print(f"[red]Project '{project_name}' already exists.[/red]")
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")



@cli.group()
def wiki():
    """Wiki — persistent knowledge synthesis layer."""
    pass


@wiki.command("generate")
@click.option("--force", is_flag=True, help="Reprocess all files, ignore state")
@click.option("--max-topics", default=50, help="Max topics to generate pages for")
@click.option(
    "--model",
    type=click.Choice(["claude", "gemma"], case_sensitive=False),
    default="claude",
    help="Extraction model: claude (high quality) or gemma (faster)",
)
@click.pass_context
def wiki_generate_cmd(ctx, force, max_topics, model):
    """Generate wiki pages from vault content.

    Scans all .md files in the vault, extracts key concepts/methods/entities,
    and synthesizes a wiki page for each topic.

    First run uses --model=claude (default) for high-quality output.
    Subsequent runs only process changed files.

    \b
    Examples:
      namoo-ai wiki generate              # incremental update
      namoo-ai wiki generate --force      # full rebuild
      namoo-ai wiki generate --model gemma  # faster, lower quality
    """
    cfg = _get_config(ctx.obj.get("config_path"))

    router = None
    if model == "gemma":
        router = _get_router(cfg)

    from ai_secretary.vault.wiki import generate_wiki

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        task = progress.add_task("Generating wiki...", total=None)

        def on_progress(stage, detail):
            progress.update(task, description=f"[{stage}] {detail}")

        result = generate_wiki(
            vault_path=Path(cfg.vault_path),
            router=router,
            force=force,
            max_topics=max_topics,
            extract_model=model,
            progress_callback=on_progress,
        )

    console.print()
    console.print(f"[green]Wiki generation complete![/green]")
    console.print(f"  Files scanned: {result['files_scanned']}")
    console.print(f"  Files processed: {result['files_processed']}")
    console.print(f"  Topics extracted: {result['topics_extracted']}")
    console.print(f"  Pages created: {result['pages_created']}")
    console.print(f"  Pages updated: {result['pages_updated']}")
    wiki_path = Path(cfg.vault_path) / "Wiki"
    console.print(f"  Wiki location: {wiki_path}")

    _log_cli(
        "wiki generate", "admin",
        f"Wiki generated: {result['pages_created']} created, {result['pages_updated']} updated",
    )


@wiki.command("lint")
@click.pass_context
def wiki_lint_cmd(ctx):
    """Run wiki health checks and generate report.

    Checks for orphan pages, stale pages, broken links, and missing pages.
    Results written to Wiki/_health_report.md.
    """
    cfg = _get_config(ctx.obj.get("config_path"))

    from ai_secretary.vault.wiki import run_full_lint

    report = run_full_lint(Path(cfg.vault_path))

    console.print(f"\n[bold]{report['summary']}[/bold]")
    if report.get("issues"):
        for issue in report["issues"]:
            console.print(f"  [yellow]• {issue}[/yellow]")
    else:
        console.print("  [green]All healthy![/green]")

    _log_cli("wiki lint", "admin", report["summary"])


@wiki.command("list")
@click.option("-c", "--category", default="", help="Filter by category (concepts/methods/entities/syntheses)")
@click.pass_context
def wiki_list_cmd(ctx, category):
    """List all wiki pages."""
    cfg = _get_config(ctx.obj.get("config_path"))

    from ai_secretary.vault.wiki import list_wiki_pages

    pages = list_wiki_pages(Path(cfg.vault_path), category=category or None)
    if not pages:
        console.print("[dim]No wiki pages found. Run 'namoo-ai wiki generate' to create them.[/dim]")
        return

    table = Table(title=f"Wiki Pages ({len(pages)})", show_lines=False)
    table.add_column("Title", style="bold")
    table.add_column("Category")
    table.add_column("Summary")
    table.add_column("Updated")

    for p in sorted(pages, key=lambda x: (x["category"], x["title"])):
        table.add_row(
            p["title"],
            p["category"],
            (p.get("summary", "") or "")[:60],
            p.get("updated", ""),
        )

    console.print(table)


@wiki.command("status")
@click.pass_context
def wiki_status_cmd(ctx):
    """Show wiki status and stats."""
    cfg = _get_config(ctx.obj.get("config_path"))
    vault_path = Path(cfg.vault_path)
    wiki_path = vault_path / "Wiki"

    if not wiki_path.exists():
        console.print("[yellow]Wiki not initialized.[/yellow]")
        console.print("Run [bold]namoo-ai wiki generate[/bold] to create it.")
        return

    from ai_secretary.vault.wiki import list_wiki_pages, WikiState, scan_vault_files

    pages = list_wiki_pages(vault_path)
    state = WikiState(vault_path)
    all_files = scan_vault_files(vault_path)
    changed = state.get_changed_files(all_files)

    from collections import Counter
    cats = Counter(p["category"] for p in pages)

    console.print(f"\n[bold]Wiki Status[/bold]")
    console.print(f"  Location: {wiki_path}")
    console.print(f"  Total pages: {len(pages)}")
    for cat in ["concepts", "methods", "entities", "syntheses"]:
        if cats[cat]:
            console.print(f"    {cat}: {cats[cat]}")
    console.print(f"  Last generated: {state.last_generation or 'never'}")
    console.print(f"  Vault files: {len(all_files)}")
    console.print(f"  Changed since last run: {len(changed)}")
    if changed:
        console.print(f"  [yellow]→ Run 'namoo-ai wiki generate' to update[/yellow]")


if __name__ == "__main__":
    cli()
