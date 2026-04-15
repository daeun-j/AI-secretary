"""Context file generation for CLI chat backends.

Prepares a temporary markdown file combining persona, project context,
system prompt, and CLI-specific instructions.
"""
from __future__ import annotations

import tempfile
from pathlib import Path


# ---------------------------------------------------------------------------
# CLI-specific vault access instructions (replaces <<LOOKUP>>/<<SEARCH>>)
# ---------------------------------------------------------------------------

CLI_VAULT_ACCESS_INSTRUCTIONS = """\
VAULT ACCESS — you have DIRECT filesystem access to the researcher's vault:
- Vault root: {vault_path}
- Paper summaries: {vault_path}/Project/{project_name}/Reference/
- Paper annotations: {vault_path}/Annotations/
- Project files: {vault_path}/Project/{project_name}/

Use your built-in file reading and search tools to access any vault file directly.
Use your built-in web search to find recent papers on ArXiv or Google Scholar.
Do NOT use <<LOOKUP>>, <<SEARCH>>, or <<ARXIV>> tags — those are for API mode only.
"""

# ---------------------------------------------------------------------------
# Custom command instructions (embedded in system prompt for passthrough mode)
# ---------------------------------------------------------------------------

CUSTOM_COMMAND_INSTRUCTIONS = """\
CUSTOM COMMANDS — when the user types these, respond accordingly:

/challenge — Critically challenge the user's last statement:
  1) Identify the weakest assumption
  2) Present the strongest counter-argument with specific evidence
  3) Ask a probing question to test or falsify their claim
  Reference papers using [[wikilinks]] where relevant.

/decompose [topic] — Break the topic into well-defined sub-problems:
  For each: (a) state precisely with formal notation, (b) identify known vs unknown,
  (c) suggest relevant papers, (d) estimate difficulty.
  Recommend which sub-problem to tackle first and why.

/evidence <claim> — Search for evidence about the given claim:
  Report supporting evidence, contradicting evidence, and gaps.
  Reference specific papers using [[wikilinks]].

/idea — Suggest 2-3 novel research ideas from the discussion:
  For each: core insight, why novel (cite papers), simplest validation, risk.
  Be specific and actionable.
"""


def prepare_context_file(
    *,
    system_prompt: str,
    persona_text: str,
    vault_path: str,
    project_name: str,
    include_custom_commands: bool = True,
    include_vault_instructions: bool = True,
    project_path: Path | None = None,
    discussion_folder: str = "AI_Discussion",
) -> Path:
    """Write combined system prompt + persona + CLI instructions to a temp file.

    Args:
        system_prompt: The formatted system prompt (with project context already filled in).
        persona_text: The persona markdown from config/personas/.
        vault_path: Absolute path to the Obsidian vault.
        project_name: Current project name.
        include_custom_commands: Whether to embed custom slash command instructions.
        include_vault_instructions: Whether to include CLI vault access instructions.
            Set False for API backends that don't have CLI tools.
        project_path: Filesystem path to the project directory. If provided,
            reads <project_path>/<discussion_folder>/_rolling_summary.md and
            injects it as CONVERSATION HISTORY so the chat picks up from where
            the last /save left off.
        discussion_folder: Name of the AI discussion subfolder (matches
            cfg.output.discussion_folder).

    Returns:
        Path to the temporary markdown file. Caller must clean up.
    """
    sections = []

    # System prompt (project context + style guidelines)
    sections.append(system_prompt)

    # Persona
    if persona_text:
        sections.append(f"\n\nPERSONA:\n{persona_text}")

    # Rolling conversation summary — cross-session continuity layer.
    # This is the narrative "where did we leave off?" context, distinct from
    # the behavioral profile (which captures user work patterns).
    if project_path is not None:
        try:
            from ai_secretary.chat.summary import load_rolling_summary
            summary_body = load_rolling_summary(project_path, discussion_folder)
            if summary_body:
                sections.append(
                    "\n\nCONVERSATION HISTORY (from prior chat sessions on "
                    f"this project — {project_name}):\n"
                    "> The following is an LLM-maintained rolling summary of "
                    "previous discussions the researcher saved. Use it to "
                    "preserve continuity — pick up where we left off, don't "
                    "re-introduce topics already decided, and reference the "
                    "open threads when relevant.\n\n"
                    f"{summary_body}\n"
                )
        except Exception:
            pass  # Never let summary loading break chat startup

    # CLI-specific vault access (skip for API backends)
    if include_vault_instructions:
        vault_access = CLI_VAULT_ACCESS_INSTRUCTIONS.format(
            vault_path=vault_path,
            project_name=project_name,
        )
        sections.append(f"\n\n{vault_access}")

    # Custom commands (for passthrough mode)
    if include_custom_commands:
        sections.append(f"\n\n{CUSTOM_COMMAND_INSTRUCTIONS}")

    content = "\n".join(sections)

    # Write to a temp file that persists until explicitly deleted
    tmp = tempfile.NamedTemporaryFile(
        mode="w",
        suffix=".md",
        prefix="ai-secretary-context-",
        delete=False,
        encoding="utf-8",
    )
    tmp.write(content)
    tmp.close()
    return Path(tmp.name)


def strip_vault_access_tags(system_prompt: str) -> str:
    """Remove <<LOOKUP>>/<<SEARCH>>/<<ARXIV>> instructions from a system prompt.

    These tags are only used in API mode. CLI backends have direct tool access.
    """
    lines = system_prompt.split("\n")
    filtered = []
    skip = False
    for line in lines:
        # Skip the VAULT ACCESS section entirely
        if "VAULT ACCESS" in line and ("<<LOOKUP>>" in system_prompt or "<<SEARCH>>" in system_prompt):
            skip = True
            continue
        if skip:
            # Stop skipping when we hit the next major section or empty line after tags
            if line.strip() and not line.strip().startswith("-") and not line.strip().startswith("<<") and not "Place these tags" in line and not "The researcher can also" in line and not "Only use these" in line:
                skip = False
                filtered.append(line)
            continue
        filtered.append(line)
    return "\n".join(filtered)
