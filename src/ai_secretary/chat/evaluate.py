"""Evaluate mode — dual-CLI chat where one AI answers and another critiques.

Primary backend answers the user's question, then the secondary backend
evaluates/critiques the answer. Both responses are shown to the user.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import yaml
from rich.console import Console
from rich.markdown import Markdown
from rich.progress import Progress, SpinnerColumn, TextColumn

from ai_secretary.chat.backend import ChatBackend, CLIResponse


# ---------------------------------------------------------------------------
# Evaluate system prompt
# ---------------------------------------------------------------------------

EVALUATE_SYSTEM_PROMPT = """\
You are a critical research evaluator. You will receive a researcher's question \
and another AI's answer. Your job is to provide a thorough evaluation.

EVALUATE ON THESE CRITERIA:
1. **Accuracy** — Are the claims factually correct? Are papers/methods cited correctly?
2. **Gaps** — What did the answer miss? What important perspectives or papers were left out?
3. **Assumptions** — What implicit assumptions does the answer make? Are they justified?
4. **Quality** — Rate 1-5: how useful is this answer for the researcher?
5. **Next Steps** — What should the researcher ask or investigate next?

GUIDELINES:
- Be constructive but genuinely critical — don't just agree
- Use your web search to verify claims or find papers the answer missed
- Reference specific papers using [[wikilinks]] when relevant
- Use $inline$ LaTeX when mathematical precision helps
- Keep evaluation focused and actionable (not longer than the original answer)
- If the answer is excellent, say so briefly and focus on what to explore next

PROJECT CONTEXT:
{project_name}
{ai_context_summary}
"""


def run_evaluate_mode(
    *,
    primary: ChatBackend,
    secondary: ChatBackend,
    primary_context_path: Path,
    secondary_context_path: Path,
    working_dir: Path,
    project_name: str,
    project_path: Path,
    vault_path: Path | None = None,
    ai_context_summary: str = "",
    discussion_folder: str = "AI_Discussion",
    console: Console,
) -> None:
    """Run the dual-CLI evaluate conversation loop.

    Each turn:
    1. User provides input
    2. Primary backend answers (via -p mode)
    3. Secondary backend evaluates the answer (via -p mode)
    4. Both shown to user
    """
    console.print(f"\n[bold cyan]Chat — Evaluate Mode[/bold cyan]")
    console.print(
        f"[dim]Answer: {primary.name} | Evaluation: {secondary.name}[/dim]"
    )
    console.print("[dim]Commands: /add, /save, /clear, /exit[/dim]\n")

    # State
    history: list[dict[str, str]] = []
    pending_context: list[str] = []
    conversation_summary: str = ""
    primary_session: str | None = None
    secondary_session: str | None = None
    last_saved_index: int = 0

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
            primary_session = None
            secondary_session = None
            last_saved_index = 0
            console.print("  [dim]Conversation cleared.[/dim]")
            continue

        if stripped == "/save":
            new_messages = history[last_saved_index:]
            if not new_messages:
                console.print("  [dim]No new messages to save.[/dim]")
                continue
            save_path = _save_evaluate_history(
                new_messages, project_path, project_name,
                discussion_folder, conversation_summary,
                primary.name, secondary.name,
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
                tmp_history: list[dict[str, str]] = []
                from ai_secretary.cli import _add_external_context
                added = _add_external_context(cmd_arg, vault_path, tmp_history, console)
                if added:
                    for msg in tmp_history:
                        pending_context.append(msg["content"])
                        history.append({"role": "user", "content": f"/add {cmd_arg}"})
                else:
                    console.print("  [yellow]Could not load content.[/yellow]")
            else:
                console.print("  [yellow]Vault path not configured.[/yellow]")
            continue

        if stripped == "/help":
            console.print("  [dim]/add URL — fetch web page and add to conversation[/dim]")
            console.print("  [dim]/add [[Paper]] — load a paper from vault[/dim]")
            console.print("  [dim]/save    — save conversation[/dim]")
            console.print("  [dim]/clear   — clear conversation history[/dim]")
            console.print("  [dim]/exit    — quit chat[/dim]")
            continue

        # Prepend any pending /add context to this message
        prompt_input = user_input
        if pending_context:
            context_block = "\n\n".join(pending_context)
            prompt_input = f"{context_block}\n\n---\n\n{user_input}"
            pending_context.clear()

        # Build prompt with conversation summary for context
        if conversation_summary:
            full_prompt = (
                f"[Previous conversation summary: {conversation_summary}]\n\n"
                f"User: {prompt_input}"
            )
        else:
            full_prompt = prompt_input

        # Step 1: Primary answers
        console.print()
        with Progress(
            SpinnerColumn(), TextColumn("{task.description}"),
            console=console, transient=True,
        ) as progress:
            progress.add_task(f"{primary.name} thinking...", total=None)
            primary_resp = primary.send_message(
                prompt=full_prompt,
                system_prompt_path=primary_context_path,
                working_dir=working_dir,
                session_id=primary_session,
            )
        primary_session = primary_resp.session_id or primary_session

        console.print(f"[bold blue]━━━ Answer ({primary.name}) ━━━[/bold blue]")
        console.print(Markdown(primary_resp.content))
        console.print()

        # Step 2: Secondary evaluates
        eval_prompt = (
            f"USER QUESTION:\n{user_input}\n\n"
            f"AI ANSWER ({primary.name}):\n{primary_resp.content}\n\n"
            "Evaluate this answer."
        )
        if conversation_summary:
            eval_prompt = (
                f"[Previous conversation summary: {conversation_summary}]\n\n"
                + eval_prompt
            )

        with Progress(
            SpinnerColumn(), TextColumn("{task.description}"),
            console=console, transient=True,
        ) as progress:
            progress.add_task(f"{secondary.name} evaluating...", total=None)
            eval_resp = secondary.send_message(
                prompt=eval_prompt,
                system_prompt_path=secondary_context_path,
                working_dir=working_dir,
                session_id=secondary_session,
            )
        secondary_session = eval_resp.session_id or secondary_session

        console.print(f"[bold red]━━━ Evaluation ({secondary.name}) ━━━[/bold red]")
        console.print(Markdown(eval_resp.content))
        console.print()

        # Track history (3-part: user, primary, evaluator)
        history.append({"role": "user", "content": user_input})
        history.append({"role": "primary", "content": primary_resp.content})
        history.append({"role": "evaluator", "content": eval_resp.content})

        # Summarize old turns if history is getting long (>15 messages = 5 turns)
        conversation_summary, removed = _maybe_summarize_evaluate(
            history, conversation_summary, primary,
            primary_context_path, working_dir, console,
        )
        last_saved_index = max(0, last_saved_index - removed)

    # Cleanup temp files
    for path in (primary_context_path, secondary_context_path):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def _maybe_summarize_evaluate(
    history: list[dict[str, str]],
    conversation_summary: str,
    backend: ChatBackend,
    system_prompt_path: Path,
    working_dir: Path,
    console: Console,
    keep_recent: int = 15,
) -> tuple[str, int]:
    """Summarize old turns in evaluate mode (3 messages per turn).

    Returns (updated_summary, num_messages_removed).
    """
    if len(history) <= keep_recent:
        return conversation_summary, 0

    num_to_remove = len(history) - keep_recent
    # Round down to multiple of 3 (each turn = user + primary + evaluator)
    num_to_remove = (num_to_remove // 3) * 3
    if num_to_remove <= 0:
        return conversation_summary, 0

    old_messages = history[:num_to_remove]

    old_text_parts = []
    for msg in old_messages:
        role_label = {"user": "User", "primary": "Answer", "evaluator": "Evaluation"}.get(
            msg["role"], msg["role"].title()
        )
        old_text_parts.append(f"{role_label}: {msg['content']}")
    old_text = "\n\n".join(old_text_parts)

    previous = (
        f"Previous summary:\n{conversation_summary}\n\n"
        if conversation_summary else ""
    )

    prompt = (
        f"{previous}"
        "Summarize this research discussion concisely, preserving:\n"
        "- Key topics, conclusions, and decisions\n"
        "- Important papers, methods, or ideas mentioned (keep [[wikilinks]])\n"
        "- Critical points raised by the evaluator\n"
        "- Open questions or unresolved disagreements\n\n"
        f"Discussion:\n{old_text}\n\n"
        "Write a concise summary (3-5 paragraphs). Use flowing prose."
    )

    try:
        resp = backend.send_message(
            prompt=prompt,
            system_prompt_path=system_prompt_path,
            working_dir=working_dir,
        )
        del history[:num_to_remove]
        turns = num_to_remove // 3
        console.print(f"  [dim](Summarized {turns} older turns to save tokens)[/dim]")
        return resp.content, num_to_remove
    except Exception as e:
        console.print(f"  [dim yellow]Summary skipped: {e}[/dim yellow]")
        return conversation_summary, 0


def _save_evaluate_history(
    history: list[dict[str, str]],
    project_path: Path,
    project_name: str,
    discussion_folder: str,
    conversation_summary: str,
    primary_name: str,
    secondary_name: str,
) -> Path:
    """Save evaluate mode conversation as markdown."""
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
        "mode": "evaluate",
        "primary": primary_name,
        "evaluator": secondary_name,
        "turns": user_turns,
        "tags": ["ai-generated", "discussion", "evaluate"],
    }

    lines = [
        f"---\n{yaml.dump(meta, default_flow_style=False, sort_keys=False)}---\n\n",
        f"# Research Discussion - {project_name} (Evaluate Mode)\n\n",
        f"> Primary: **{primary_name}** | Evaluator: **{secondary_name}**\n\n",
    ]

    if conversation_summary:
        lines.append("> [!note] Conversation Summary (earlier turns)\n")
        for para in conversation_summary.split("\n"):
            lines.append(f"> {para}\n")
        lines.append("\n---\n\n")

    for msg in history:
        if msg["role"] == "user":
            lines.append(f"## Q: {msg['content']}\n\n")
        elif msg["role"] == "primary":
            lines.append(f"### Answer ({primary_name})\n\n{msg['content']}\n\n")
        elif msg["role"] == "evaluator":
            lines.append(f"### Evaluation ({secondary_name})\n\n{msg['content']}\n\n---\n\n")

    output_path.write_text("".join(lines), encoding="utf-8")
    return output_path
