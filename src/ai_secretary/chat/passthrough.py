"""Passthrough mode — managed conversation loop using CLI backends.

We keep control of the terminal and conversation UI. The CLI backend is
called in non-interactive ``-p`` mode for each turn, so the user experience
stays consistent with ai-secretary's own chat interface.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import yaml
from rich.console import Console
from rich.markdown import Markdown
from rich.progress import Progress, SpinnerColumn, TextColumn

from ai_secretary.chat.backend import ChatBackend


def run_passthrough_mode(
    *,
    backend: ChatBackend,
    system_prompt_path: Path,
    working_dir: Path,
    project_name: str,
    project_path: Path,
    vault_path: Path | None = None,
    discussion_folder: str = "AI_Discussion",
    console: Console,
) -> None:
    """Run a managed chat session using a CLI backend.

    The conversation loop stays in ai-secretary. Each turn is sent to the
    CLI backend via ``-p`` (non-interactive) mode. This keeps the UI
    consistent and supports /save, /clear, /add, /exit.
    """
    console.print(f"\n[bold cyan]Chat — {backend.name} CLI[/bold cyan]")
    console.print("[dim]Commands: /add, /save, /summary, /clear, /exit[/dim]")
    console.print()

    history: list[dict[str, str]] = []
    pending_context: list[str] = []
    last_saved_index: int = 0
    session_id: str | None = None

    while True:
        try:
            user_input = console.input("[bold green]You >[/bold green] ").strip()
        except (EOFError, KeyboardInterrupt):
            console.print("\n[dim]Goodbye![/dim]")
            break

        if not user_input:
            continue

        # Handle commands
        stripped = user_input.lower()
        if stripped in ("/exit", "/quit"):
            break

        if stripped == "/clear":
            history.clear()
            session_id = None
            last_saved_index = 0
            console.print("  [dim]Conversation cleared.[/dim]")
            continue

        if stripped == "/save":
            new_messages = history[last_saved_index:]
            if not new_messages:
                console.print("  [dim]No new messages to save.[/dim]")
                continue
            save_path = _save_cli_history(
                new_messages, project_path, project_name,
                discussion_folder, "", backend.name,
            )
            last_saved_index = len(history)
            console.print(f"  [green]Saved to: {save_path}[/green]")

            # Update rolling per-project summary so the next chat session
            # starts with conversational continuity. Runs locally via Gemma;
            # never blocks or clobbers on failure.
            try:
                from ai_secretary.chat.summary import update_rolling_summary
                with Progress(
                    SpinnerColumn(), TextColumn("{task.description}"),
                    console=console, transient=True,
                ) as progress:
                    progress.add_task("Refreshing rolling summary (Gemma)...", total=None)
                    summary_path, _body, wc = update_rolling_summary(
                        project_path=project_path,
                        project_name=project_name,
                        new_messages=new_messages,
                        discussion_folder=discussion_folder,
                    )
                if summary_path:
                    console.print(
                        f"  [dim]Summary refreshed ({wc} words) — "
                        f"[[_rolling_summary]]. Use /summary to view.[/dim]"
                    )
            except Exception as exc:
                console.print(f"  [yellow]Summary refresh failed: {exc}[/yellow]")
            continue

        if stripped == "/summary":
            try:
                from ai_secretary.chat.summary import load_rolling_summary
                body = load_rolling_summary(project_path, discussion_folder)
                if not body:
                    console.print(
                        "  [dim]No rolling summary yet. Save a conversation "
                        "with /save to create one.[/dim]"
                    )
                else:
                    console.print()
                    console.print(Markdown(body))
                    console.print()
            except Exception as exc:
                console.print(f"  [yellow]Could not load summary: {exc}[/yellow]")
            continue

        if stripped.startswith("/add"):
            cmd_arg = user_input[4:].strip()
            if not cmd_arg:
                console.print("  [dim]Usage: /add <url> or /add <filename> or /add [[Paper Name]][/dim]")
                continue
            if vault_path:
                # Use a temporary list to capture what _add_external_context loads
                tmp_history: list[dict[str, str]] = []
                from ai_secretary.cli import _add_external_context
                added = _add_external_context(cmd_arg, vault_path, tmp_history, console)
                if added:
                    for msg in tmp_history:
                        # Queue full content for CLI backend
                        pending_context.append(msg["content"])
                        # Save only the label in history (for /save)
                        history.append({"role": "user", "content": f"/add {cmd_arg}"})
                else:
                    console.print("  [yellow]Could not load content.[/yellow]")
            else:
                console.print("  [yellow]Vault path not configured — cannot load files.[/yellow]")
            continue

        if stripped == "/help":
            console.print("  [dim]/add URL — fetch web page and add to conversation[/dim]")
            console.print("  [dim]/add [[Paper]] — load a paper from vault Annotations[/dim]")
            console.print("  [dim]/add filename.md — load a markdown file from vault[/dim]")
            console.print("  [dim]/save    — save conversation + refresh rolling summary[/dim]")
            console.print("  [dim]/summary — view current rolling summary (cross-session)[/dim]")
            console.print("  [dim]/clear   — clear conversation history[/dim]")
            console.print("  [dim]/exit    — quit chat[/dim]")
            continue

        # Prepend any pending /add context to this message
        prompt = user_input
        if pending_context:
            context_block = "\n\n".join(pending_context)
            prompt = f"{context_block}\n\n---\n\n{user_input}"
            pending_context.clear()

        # Send to CLI backend
        with Progress(
            SpinnerColumn(), TextColumn("{task.description}"),
            console=console, transient=True,
        ) as progress:
            progress.add_task(f"{backend.name} thinking...", total=None)
            try:
                resp = backend.send_message(
                    prompt=prompt,
                    system_prompt_path=system_prompt_path,
                    working_dir=working_dir,
                    session_id=session_id,
                )
            except Exception as e:
                console.print(f"  [red]Error: {e}[/red]")
                continue

        session_id = resp.session_id or session_id

        # Display response
        console.print()
        console.print(Markdown(resp.content))
        console.print()

        # Track history locally (for /save and activity logging only —
        # Claude CLI manages its own conversation memory via --resume)
        history.append({"role": "user", "content": user_input})
        history.append({"role": "assistant", "content": resp.content})

        # Log activity
        try:
            from ai_secretary.activity import log_activity, summarize_response
            log_activity(
                source="cli:chat",
                category="chat",
                summary=f"Chat turn in {project_name}",
                project=project_name,
                user_input=user_input,
                ai_response=summarize_response(resp.content),
            )
        except Exception:
            pass

    # Cleanup temp file
    try:
        system_prompt_path.unlink(missing_ok=True)
    except OSError:
        pass

    console.print("[dim]Session ended.[/dim]")



def _save_cli_history(
    history: list[dict[str, str]],
    project_path: Path,
    project_name: str,
    discussion_folder: str,
    conversation_summary: str,
    backend_name: str,
) -> Path:
    """Save CLI-mode conversation as markdown."""
    output_dir = project_path / discussion_folder
    output_dir.mkdir(parents=True, exist_ok=True)

    now = datetime.now()
    filename = f"{now.strftime('%Y-%m-%d_%H%M')}.md"
    output_path = output_dir / filename

    user_turns = sum(1 for m in history if m["role"] == "user")
    meta = {
        "date": now.strftime("%Y-%m-%d %H:%M"),
        "type": "ai-discussion",
        "project": project_name,
        "mode": f"cli-{backend_name.lower()}",
        "turns": user_turns,
        "tags": ["ai-generated", "discussion"],
    }

    lines = [
        f"---\n{yaml.dump(meta, default_flow_style=False, sort_keys=False)}---\n\n",
        f"# Research Discussion - {project_name}\n\n",
    ]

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
