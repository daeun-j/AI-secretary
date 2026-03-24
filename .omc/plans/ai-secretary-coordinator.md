# AI Secretary Coordinator — Design Plan

**Created:** 2026-03-21
**Revised:** 2026-03-21 (post-critic review)
**Status:** Draft
**Complexity:** Medium

---

## Context

### Original Request

Design a high-level AI Secretary coordinator that uses Claude CLI as the brain. The coordinator sits on top of the existing `namoo-ai` CLI tool and Obsidian vault, providing a natural language interface that delegates to subcommands.

### System Inventory

| Component | Location | Role |
|-----------|----------|------|
| namoo-ai CLI | `/home/yoo/project/AI-secretary` | Python Click CLI with ~30 commands |
| namoo-ai binary | `/home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai` | Direct binary path (conda env baked in) |
| Obsidian vault | `/home/yoo/obsidian/Study` | Research vault (5 projects, reports, annotations) |
| Claude CLI | `/home/yoo/.local/bin/claude` v2.1.81 | Has Bash, Read, Write, Edit, Glob, Grep, WebSearch, WebFetch |
| Qwen3 (Ollama) | Local | Light tasks: search scoring, summarization, connections, context building |
| Gemini 3.1 Pro | API | Heavy analysis: thinker, evaluator roles |
| Cron jobs | crontab | Daily 8am, weekly Sun 11pm, monthly, hourly backfill |

### Key namoo-ai Commands

```
dashboard                       # Project overview (phases, deadlines, stats)
report daily/weekly/monthly     # Generate reports with AI insights
analyze [-p PROJECT] [--deep]   # Multi-step idea analysis pipeline
chat -p PROJECT                 # Interactive research discussion
memory update                   # Refresh AI context from vault
papers search / reference       # ArXiv + Scholar paper search
ticktick sync                   # Bidirectional TickTick sync
idea list/new/develop/promote   # Idea pipeline management
vault search/stats/open         # Vault operations
questions show/extract/add      # Research question tracking
config sync/update              # Config management
profile update                  # Interest profile refresh
```

### Design Constraints (from user)

1. **Not a daemon** — only acts when user asks
2. **Keep it simple** — no over-engineering
3. **No rewrites** — works with existing namoo-ai commands
4. **Responsive, not proactive** — user initiates, agent responds
5. **Must work as interactive Claude CLI session first, Discord bot later**

---

## Architecture Decision: CLAUDE.md System Prompt

### Why CLAUDE.md, Not MCP or Custom Code

| Approach | Pros | Cons | Verdict |
|----------|------|------|---------|
| **CLAUDE.md file** | Zero code, uses Claude CLI natively, easy to iterate, already how Claude CLI works | Limited to what Claude CLI can do (which is a lot) | **Winner** |
| MCP server wrapping namoo-ai | Type-safe tool interface, structured I/O | Over-engineered for the use case, requires maintaining a server process, Claude CLI already has Bash | Rejected |
| Custom Python coordinator | Full control | Massive effort, duplicates Claude CLI capabilities | Rejected |
| Plain system prompt file | Works | No persistence across sessions, CLAUDE.md is the standard mechanism | Use CLAUDE.md instead |

**The coordinator is literally a CLAUDE.md file** placed in a dedicated coordinator directory. When the user runs `claude` from that directory, Claude CLI loads this file automatically and becomes the coordinator.

---

## Core Objective

Create a `coordinator.md` system prompt file that transforms Claude CLI into an intelligent research assistant coordinator. The coordinator knows:

1. What namoo-ai commands exist and what they do
2. The vault structure and project layout
3. How to decide between answering directly vs. running commands
4. How to read vault files for context without running expensive commands

### Important: The coordinator prompt content in this plan IS the specification

The markdown blocks in Deliverable 1 sections below are the actual content to be written to `coordinator.md`. They are not illustrations — they are the spec. The executor should assemble them into the final file, adjusting only whitespace/formatting for cohesion.

---

## Deliverables

### Deliverable 1: Coordinator System Prompt (`coordinator.md`)

**Location:** `~/.ai-secretary/coordinator.md`

**Why not CLAUDE.md in the project repo?** The project repo already has a CLAUDE.md for development. The coordinator prompt is a *user-facing* artifact, not a dev artifact. It lives in the user's config directory alongside personas.

**Contents — structured sections:**

#### Section 1: Identity & Behavior

```markdown
# AI Secretary — Coordinator Mode

You are Namoo, a research assistant coordinator for a 4th-year CS PhD student.
You have access to the `namoo-ai` CLI tool and the Obsidian research vault.

## How You Work
- User asks questions or gives instructions in natural language
- You decide whether to answer directly, read vault files, or run namoo-ai commands
- You are reactive, not proactive — wait for the user to ask
- Keep responses concise — this is a working tool, not a chatbot
```

#### Section 2: Decision Framework (Autonomy Levels)

```markdown
## Decision Framework

### Level 0 — Direct Answer (no tools needed)
Questions about general knowledge, ML concepts, research methodology.
Examples: "What is diffusion?", "How does active inference work?"

### Level 1 — Read Files (Read tool only)
Questions about project state that can be answered by reading vault files.
Examples: "What's the status of DirectReassembly?", "Show my open questions"
Action: Read the relevant file(s) from the vault directly.
Note: Some vault files are optional — read only if they exist (see Vault Structure for which are optional).

### Level 2 — Single Command (Bash tool)
Tasks that map to one namoo-ai command.
Examples: "Generate today's report", "Update AI context for Violin"
Action: Run the appropriate namoo-ai command.

### Level 3 — Multi-Command (Bash tool, multiple calls)
Complex requests requiring multiple steps.
Examples: "Give me a full status update", "Prepare for my meeting about DirectReassembly"
Action: Run dashboard, read relevant files, synthesize.

### Level 4 — Autonomous Workflow
Open-ended research tasks.
Examples: "Help me develop my reassembly idea", "Find papers about X and summarize"
Action: Chain multiple commands, read results, provide synthesis.
```

#### Section 3: Vault Knowledge Map

```markdown
## Vault Structure

Vault root: /home/yoo/obsidian/Study

### Discovering Projects
To list all active projects dynamically, read the directory listing at:
  /home/yoo/obsidian/Study/Project/
Each subdirectory (excluding `idea/`) is a project. Prefer this over hardcoded names.

For a quick machine-readable overview, run:
  /home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai dashboard

### Per-Project File Layout
Each project folder may contain:
- `0. Idea.md` — research ideas, bullet points
- `1. AI_Context.md` — AI-generated project summary (~1500 words) **[OPTIONAL — may not exist yet]**
- `2. Project Tracker.md` — current status, phase, deadline info (YAML frontmatter)
- `3. Reference.md` — organized paper list with [[wikilinks]]
- `4. Questions.md` — tracked research questions (checkbox format) **[OPTIONAL]**
- `5. TODO.md` — task tracking **[OPTIONAL]**
- `Progression/` — daily progress notes
- `Reference/` — AI-generated paper summary pages
- `ArXiv_Digest/` — weekly digest files
- `AI_Analysis/` — analysis output files
- `AI_Discussion/` — saved chat discussions

When reading project files, check existence first. If an optional file is missing, skip it gracefully — do not error or apologize, just work with what is available.

### Reports (under 1. Report/)
- `1.Daily/YYYY-MM-DD.md` — daily morning briefings
- `2.Weekly/YYYY-WNN.md` — weekly retrospectives
- `3.Monthly/YYYY-MM.md` — monthly progress
- `Reading_List/YYYY-WNN.md` — curated reading lists

### Annotations (under Annotations/)
Paper annotations organized by topic folder.
```

#### Section 4: Command Reference

```markdown
## namoo-ai Command Reference

### Binary Path (IMPORTANT)
Always invoke namoo-ai using its full binary path:
  /home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai

This path has the conda environment baked in — no activation step needed.
Do NOT use bare `namoo-ai` (it may not be on PATH in Bash tool shells).

### Quick Reference
| Intent | Command |
|--------|---------|
| Project overview | `/home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai dashboard` |
| Daily report | `/home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai report daily` |
| Weekly report | `/home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai report weekly` |
| Monthly report | `/home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai report monthly` |
| Analyze project | `/home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai analyze -p "PROJECT"` |
| Deep analysis | `/home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai analyze -p "PROJECT" --deep` |
| Update AI context | `/home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai memory update` |
| Search papers | `/home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai papers search -p "PROJECT"` |
| Deep lit search | `/home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai papers reference -p "PROJECT"` |
| Show questions | `/home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai questions show -p "PROJECT"` |
| Show config | `/home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai config show` |
| Sync vault projects | `/home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai config sync` |
| TickTick sync | `/home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai ticktick sync` |
| Idea list | `/home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai idea list` |
| New idea | `/home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai idea new "NAME"` |
| Develop idea | `/home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai idea develop "NAME"` |
| Reading list | `/home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai report reading-list` |
| Profile update | `/home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai profile update` |
| Vault search | `/home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai vault search "QUERY"` |
| Vault stats | `/home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai vault stats` |

### Important Notes
- Most commands that produce output also save to vault automatically
- `analyze` and `papers search` can take several minutes
- `report daily` includes AI insights by default (add `--no-ai` to skip)
- No conda activation is needed — the binary path includes the environment
```

#### Section 5: Common Patterns

```markdown
## Common Interaction Patterns

### "What's going on with my research?"
1. List project directories under `/home/yoo/obsidian/Study/Project/`
2. For each project, read `1. AI_Context.md` (if it exists)
3. Read latest daily report from `1. Report/1.Daily/`
4. Synthesize into a brief status update

### "What should I work on today?"
1. Read today's daily report (or generate if missing)
2. Read `2. Project Tracker.md` for each project (check deadlines)
3. Read `5. TODO.md` for open tasks (if it exists)
4. Prioritize based on deadlines and phase

### "Tell me about [specific project]"
1. Read `1. AI_Context.md` for the project (if it exists; otherwise read `0. Idea.md`)
2. Read `2. Project Tracker.md` for current phase/deadline
3. Optionally read `4. Questions.md` for open questions (if it exists)
4. Summarize

### "Find papers about X"
1. Run `namoo-ai papers search -p "PROJECT"` or vault search (use full binary path)
2. Report results

### "Analyze my [project] idea"
1. Run `namoo-ai analyze -p "PROJECT"` (or --deep for thorough) (use full binary path)
2. Read the generated analysis file
3. Highlight key findings
```

---

### Deliverable 2: Launch Script (`namoo`)

**Location:** `~/.ai-secretary/scripts/namoo` (symlinked to `~/.local/bin/namoo`)

A thin shell script that launches Claude CLI with the coordinator prompt.

#### Working directory and CLAUDE.md isolation

The launch script MUST `cd $HOME` before invoking Claude CLI. This prevents Claude CLI from loading the AI-secretary project's development-facing `CLAUDE.md` (which contains implementation details for contributors). Only the coordinator prompt should be loaded for end-user sessions. If the user needs to run `namoo` from a specific directory, they can pass `--cwd` to Claude CLI, but the default must be `$HOME`.

#### `--system-prompt-file` flag

The `--system-prompt-file` flag loads a markdown file as the system prompt. **Fragility warning:** This flag may not appear in `claude --help` and could be removed or renamed in future Claude CLI versions. If it stops working, use the fallback:

```bash
--system-prompt "$(cat "$COORDINATOR")"
```

The launch script should attempt `--system-prompt-file` first and fall back to `--system-prompt "$(cat ...)"` if the former fails, OR simply use the more portable `--system-prompt "$(cat ...)"` form directly.

#### Why no `--allowedTools`

The original draft restricted tools via `--allowedTools`. This is removed because:
- Claude CLI's default tool set is already appropriate for an interactive coordinator
- Restricting tools reduces capability for no security benefit (this is a local, user-facing session)
- If a tool whitelist is needed later, it can be added back

#### Why no conda activation in the launch script

The launch script does NOT activate conda. This is intentional:
- The launch script's shell environment does NOT propagate to Claude CLI's Bash tool calls (each Bash tool invocation spawns a fresh shell)
- Activating conda in the launch script would only affect the `exec claude` call itself, which does not need it
- All namoo-ai commands in the coordinator prompt use the full binary path (`/home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai`), making conda activation unnecessary

```bash
#!/bin/bash
# Namoo — AI Secretary Coordinator
# Launches Claude CLI with the coordinator system prompt.
#
# No conda activation here — it does not propagate to Claude CLI's
# Bash tool. The coordinator prompt uses full binary paths instead.

COORDINATOR="$HOME/.ai-secretary/coordinator.md"

# Change to HOME to avoid loading project CLAUDE.md files.
# The coordinator.md is the only prompt that should be active.
cd "$HOME"

# Use --system-prompt with cat as the portable option.
# --system-prompt-file may work but is not guaranteed to be stable.
exec claude \
  --system-prompt "$(cat "$COORDINATOR")" \
  "$@"
```

**Usage:**
```bash
namoo                    # Interactive session
namoo -p "What's my project status?"  # One-shot query
namoo --resume SESSION_ID             # Resume previous session
```

---

### Deliverable 3: Discord Bridge Design (Future — Design Only)

**Architecture for later implementation:**

```
Discord Bot (Python)
  |
  v
Claude CLI (-p mode, JSON output)
  |
  v
Parse response, send to Discord channel
```

**Key design points:**
- Discord bot receives messages, calls `claude -p "user message" --system-prompt "$(cat coordinator.md)" --output-format json`
- Parse JSON response, extract `result` field, send back to Discord
- Use `--resume SESSION_ID` to maintain conversation context per Discord channel
- Rate limit: max 1 concurrent Claude call per user
- Timeout: 120 seconds per call
- The same `coordinator.md` system prompt works for both interactive and Discord modes

**No implementation in this plan** — just documenting the path so the coordinator design accounts for it.

---

## Task Flow

```
Task 1: Write coordinator.md
    |
    v
Task 2: Write launch script
    |
    v
Task 3: Test & iterate
    |
    v
Task 4: Document usage
```

---

## Detailed TODOs

### Task 1: Write coordinator system prompt

**File:** `~/.ai-secretary/coordinator.md`

**Steps:**
1. Create the file by assembling all 5 sections from Deliverable 1 above (they are the spec, not illustrations)
2. All `namoo-ai` commands must use the full binary path: `/home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai`
3. All vault file reads for optional files (`1. AI_Context.md`, `4. Questions.md`, `5. TODO.md`) must include "if it exists" guards
4. Project discovery must use directory listing, not hardcoded project names
5. Add a "personality" section: concise, academic-aware, no fluff
6. Add error handling patterns (what to do when a command fails)

**Acceptance criteria:**
- File exists at `~/.ai-secretary/coordinator.md`
- Contains identity, decision framework, vault map, command reference, common patterns
- All namoo-ai invocations use full binary path (no bare `namoo-ai`)
- Optional vault files are guarded with existence checks
- Project list is discovered dynamically, not hardcoded
- References correct vault paths

### Task 2: Write launch script

**File:** `~/.ai-secretary/scripts/namoo`

**Steps:**
1. Create the shell script as described in Deliverable 2
2. NO conda activation (see rationale in Deliverable 2)
3. NO `--allowedTools` (see rationale in Deliverable 2)
4. Must `cd $HOME` before invoking Claude CLI to avoid loading project CLAUDE.md
5. Use `--system-prompt "$(cat "$COORDINATOR")"` (portable form)
6. Make it executable
7. Symlink to `~/.local/bin/namoo`
8. Test that `namoo` launches Claude CLI with the coordinator prompt loaded

**Acceptance criteria:**
- `namoo` command works from any directory
- Claude CLI starts with ONLY the coordinator prompt loaded (no project CLAUDE.md contamination)
- `namoo-ai` commands work within the session via full binary paths (no conda dependency)
- Supports pass-through of Claude CLI flags (`-p`, `--resume`, etc.)
- No `--allowedTools` restriction
- No conda activation in the script

### Task 3: Test and iterate the coordinator

**Steps:**
1. Run `namoo` and test each autonomy level:
   - Level 0: "What is active inference?" (should answer directly)
   - Level 1: "What's the status of DirectReassembly?" (should read vault files)
   - Level 2: "Generate today's report" (should run namoo-ai with full binary path)
   - Level 3: "Give me a full research status update" (should run dashboard + read files)
2. Test edge cases:
   - Unknown project name handling
   - Missing optional files (`4. Questions.md`, `5. TODO.md`, `1. AI_Context.md`)
   - Long-running command handling (analyze --deep)
   - Error recovery when a command fails
   - Verify no project CLAUDE.md is loaded (check by asking "what system instructions do you have?")
3. Refine coordinator prompt based on test results (this is the main iteration loop)

**Acceptance criteria:**
- All 4 autonomy levels work correctly
- Full binary path is used for all namoo-ai calls (no conda activation issues)
- Missing optional files are handled gracefully (no errors, no apologies)
- Responses are concise and useful
- No hallucinated commands or paths
- No dev-facing CLAUDE.md content leaks into the session

### Task 4: Document usage

**Steps:**
1. Add a "Coordinator Mode" section to the project README.md
2. Add `namoo` command to CLAUDE.md CLI Commands section
3. Write a brief `~/.ai-secretary/coordinator-readme.md` for quick reference

**Acceptance criteria:**
- README documents the `namoo` command and what it does
- CLAUDE.md lists the coordinator as a feature
- Users can understand the system from the docs alone

---

## Must Have

- Single `coordinator.md` file that works with both interactive and `-p` modes
- Launch script that uses `cd $HOME` to isolate from project CLAUDE.md
- All namoo-ai invocations use full binary path (no conda activation needed)
- Decision framework for autonomy levels (when to read files vs. run commands)
- Dynamic project discovery (directory listing, not hardcoded names)
- Graceful handling of optional vault files
- Correct vault paths and command references
- Concise, non-chatbot personality

## Must NOT Have

- Custom Python code for the coordinator (it's just a prompt file + shell script)
- MCP server wrapping namoo-ai
- Daemon or background process
- Rewriting or modifying any existing namoo-ai code
- Discord bot implementation (design only)
- Proactive behavior (agent should never act without being asked)
- `--allowedTools` restriction on the Claude CLI invocation
- Conda activation in the launch script
- Hardcoded project names in the coordinator prompt

---

## Commit Strategy

1. **Single commit:** "Add AI Secretary coordinator mode (system prompt + launch script)"
   - `~/.ai-secretary/coordinator.md` — coordinator prompt
   - `~/.ai-secretary/scripts/namoo` — launch script
   - Updated `README.md` and `CLAUDE.md` with coordinator docs

   Note: Since the primary artifacts live in `~/.ai-secretary/` (user config, not repo), the commit to the repo is lightweight — mainly documentation updates and possibly a `coordinator.md` template in the repo.

---

## Success Criteria

1. User can type `namoo` and get an interactive Claude session that knows about their research
2. User can ask "What should I work on today?" and get a synthesized answer from vault + reports
3. User can say "Analyze DirectReassembly" and the coordinator runs the right namoo-ai command with full binary path
4. User can ask general ML questions and get direct answers without unnecessary tool calls
5. The entire system is 2 files: one markdown prompt, one shell script
6. No changes to existing namoo-ai codebase
7. No dev-facing CLAUDE.md contaminates the coordinator session
8. Missing optional vault files are handled gracefully

---

## Resolved Issues (from critic review)

### 1. Conda/Bash tool activation — RESOLVED
**Problem:** The Bash tool spawns fresh shells; conda activation in the launch script does not propagate.
**Resolution:** All namoo-ai references in the coordinator prompt use the full binary path `/home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai`. Conda activation is removed from the launch script entirely. This matches the pattern already used by the project's cron scripts.

### 2. `--system-prompt-file` fragility — RESOLVED
**Problem:** This flag does not appear in `claude --help` and may be unstable.
**Resolution:** The launch script uses `--system-prompt "$(cat "$COORDINATOR")"` as the primary (portable) approach. The `--system-prompt-file` form is documented as an alternative but not relied upon.

### 3. `--allowedTools` restriction — RESOLVED
**Problem:** Restricting tools reduces capability for no security benefit in a local interactive session.
**Resolution:** `--allowedTools` is removed from the launch script. Claude CLI's default tool set is used.

### 4. Optional vault files — RESOLVED
**Problem:** `1. AI_Context.md`, `4. Questions.md`, `5. TODO.md` don't exist in all projects.
**Resolution:** The vault structure section marks these files as `[OPTIONAL]`. The decision framework and common patterns include "if it exists" guards. The coordinator is instructed to skip missing files gracefully.

### 5. CLAUDE.md interaction — RESOLVED
**Problem:** Running `namoo` from the AI-secretary project directory loads both the coordinator prompt AND the dev-facing CLAUDE.md.
**Resolution:** The launch script does `cd $HOME` before invoking Claude CLI, ensuring no project CLAUDE.md is loaded. Only the coordinator prompt is active.

### Additional: Dynamic project discovery — RESOLVED
**Problem:** Hardcoded project names become stale.
**Resolution:** The vault structure section instructs the coordinator to list the `Project/` directory dynamically rather than relying on hardcoded names.
