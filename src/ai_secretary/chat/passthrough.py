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
    console.print("[dim]Commands: /add, /save, /clear, /exit[/dim]")
    console.print()

    history: list[dict[str, str]] = []
    conversation_summary: str = ""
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
            conversation_summary = ""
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
                discussion_folder, conversation_summary, backend.name,
            )
            last_saved_index = len(history)
            console.print(f"  [green]Saved to: {save_path}[/green]")
            continue

        if stripped.startswith("/add"):
            cmd_arg = user_input[4:].strip()
            if not cmd_arg:
                console.print("  [dim]Usage: /add <url> or /add <filename> or /add [[Paper Name]][/dim]")
                continue
            if vault_path:
                from ai_secretary.cli import _add_external_context
                added = _add_external_context(cmd_arg, vault_path, history, console)
                if not added:
                    console.print("  [yellow]Could not load content.[/yellow]")
            else:
                console.print("  [yellow]Vault path not configured — cannot load files.[/yellow]")
            continue

        if stripped == "/help":
            console.print("  [dim]/add URL — fetch web page and add to conversation[/dim]")
            console.print("  [dim]/add [[Paper]] — load a paper from vault Annotations[/dim]")
            console.print("  [dim]/add filename.md — load a markdown file from vault[/dim]")
            console.print("  [dim]/save    — save conversation[/dim]")
            console.print("  [dim]/clear   — clear conversation history[/dim]")
            console.print("  [dim]/exit    — quit chat[/dim]")
            continue

        # Build prompt with conversation context
        if conversation_summary:
            full_prompt = (
                f"[Previous conversation summary: {conversation_summary}]\n\n"
            )
        else:
            full_prompt = ""

        # Include recent history for context
        for msg in history:
            role_label = "User" if msg["role"] == "user" else "AI"
            full_prompt += f"{role_label}: {msg['content']}\n\n"

        full_prompt += f"User: {user_input}"

        # Send to CLI backend
        with Progress(
            SpinnerColumn(), TextColumn("{task.description}"),
            console=console, transient=True,
        ) as progress:
            progress.add_task(f"{backend.name} thinking...", total=None)
            try:
                resp = backend.send_message(
                    prompt=full_prompt,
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

        # Track history
        history.append({"role": "user", "content": user_input})
        history.append({"role": "assistant", "content": resp.content})

        # Summarize old turns if history is getting long (>10 messages = 5 turns)
        if len(history) > 10:
            conversation_summary, removed = _maybe_summarize(
                history, conversation_summary, backend,
                system_prompt_path, working_dir, console,
            )
            last_saved_index = max(0, last_saved_index - removed)

    # Cleanup temp file
    try:
        system_prompt_path.unlink(missing_ok=True)
    except OSError:
        pass

    console.print("[dim]Session ended.[/dim]")


def _maybe_summarize(
    history: list[dict[str, str]],
    conversation_summary: str,
    backend: ChatBackend,
    system_prompt_path: Path,
    working_dir: Path,
    console: Console,
    keep_recent: int = 10,
) -> tuple[str, int]:
    """Summarize old turns when history grows too long."""
    if len(history) <= keep_recent:
        return conversation_summary, 0

    num_to_remove = len(history) - keep_recent
    # Round to pairs (user + assistant)
    num_to_remove = (num_to_remove // 2) * 2
    if num_to_remove <= 0:
        return conversation_summary, 0

    old_messages = history[:num_to_remove]
    old_text = "\n".join(
        f"{'User' if m['role'] == 'user' else 'AI'}: {m['content']}"
        for m in old_messages
    )

    previous = (
        f"Previous summary:\n{conversation_summary}\n\n"
        if conversation_summary else ""
    )

    prompt = (
        f"{previous}"
        "Summarize this conversation concisely, preserving:\n"
        "- Key topics and conclusions\n"
        "- Papers, methods, or ideas mentioned (keep [[wikilinks]])\n"
        "- Open questions\n\n"
        f"Conversation:\n{old_text}\n\n"
        "Write a concise summary (3-5 paragraphs). Flowing prose."
    )

    try:
        resp = backend.send_message(
            prompt=prompt,
            system_prompt_path=system_prompt_path,
            working_dir=working_dir,
        )
        del history[:num_to_remove]
        turns = num_to_remove // 2
        console.print(f"  [dim](Summarized {turns} older turns)[/dim]")
        return resp.content, num_to_remove
    except Exception as e:
        console.print(f"  [dim yellow]Summary skipped: {e}[/dim yellow]")
        return conversation_summary, 0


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
