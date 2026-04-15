# CLI Reference

Entry point: `namoo-ai` (or `ai-secretary`)

## Setup & Config

| Command | Description |
|---------|-------------|
| `namoo-ai init` | Interactive setup wizard |
| `namoo-ai config show` | Show current configuration |
| `namoo-ai config chat [--backend B] [--evaluate-primary B] [--evaluate-secondary B]` | Show or update chat backend settings |
| `namoo-ai config sync` | Auto-discover vault projects and update config |

## Reports

| Command | Options | Description |
|---------|---------|-------------|
| `namoo-ai report daily` | `--no-ai` | Daily morning report (deadlines, tasks, AI insights) |
| `namoo-ai report weekly` | `--no-ai` | Weekly retrospective (activity, AI insights, next-week plan) |
| `namoo-ai report monthly` | `--no-ai` | Monthly progress (velocity, strategic recommendations) |
| `namoo-ai report reading-list` | | Weekly curated reading list via Claude CLI web search |
| `namoo-ai report backfill` | `--type TYPE --date DATE` | Backfill missing AI insights into existing report |

## Interest Profile

| Command | Options | Description |
|---------|---------|-------------|
| `namoo-ai profile update` | `--full` | Update interest profile (--full for first time) |
| `namoo-ai profile show` | | Show current interest profile |

## Behavioral Profile

| Command | Options | Description |
|---------|---------|-------------|
| `namoo-ai behavior update` | `--full` | Update behavioral profile (--full for full rebuild via Claude CLI) |
| `namoo-ai behavior show` | | Show current behavioral profile |

## TickTick

| Command | Options | Description |
|---------|---------|-------------|
| `namoo-ai ticktick setup` | | TickTick OAuth2 setup |
| `namoo-ai ticktick reading` | | Show tasks tagged "Reading" |
| `namoo-ai ticktick sync` | `--reading-list / --completions / --from-ticktick / --all` | Bidirectional sync |

## Papers

| Command | Options | Description |
|---------|---------|-------------|
| `namoo-ai papers search` | `-p PROJECT` | Search for papers via Claude CLI web search |
| `namoo-ai papers interests` | | Search papers for personal interests |
| `namoo-ai papers reference` | `-p PROJECT [--backend B]` | Deep foundational literature survey |

## Analysis

| Command | Options | Description |
|---------|---------|-------------|
| `namoo-ai analyze` | `-p PROJECT --deep` | Run multi-step analysis pipeline (8-12 steps) |

## Chat

| Command | Options | Description |
|---------|---------|-------------|
| `namoo-ai chat` | `-p PROJECT --role ROLE --backend B --evaluate --deep` | Interactive research discussion with context |

Backends: `gemini` (default), `claude`, `api`

**In-session commands (passthrough mode):**

| Command | Description |
|---------|-------------|
| `/add URL` or `/add [[Paper]]` or `/add file.md` | Load external context into conversation |
| `/save` | Save conversation to `<project>/AI_Discussion/` and refresh the rolling summary (Gemma distills saved chunk + previous summary into ~400-word narrative stored at `_rolling_summary.md`) |
| `/summary` | View the current rolling summary for this project. Loaded automatically at chat start so sessions pick up where the last `/save` left off. |
| `/clear` | Clear in-session history (does not reset rolling summary) |
| `/help` | Show command list |
| `/exit` | Quit chat |

The rolling summary is per-project and preserves the last 3 revisions in a
`<details>` block for drift auditing. It is complementary to
`search_interactions` (FTS5 keyword recall) and the behavioral profile
(cross-source work-pattern analysis).

## Dashboard

| Command | Description |
|---------|-------------|
| `namoo-ai dashboard` | Project overview with status, deadlines, papers |

## Memory

| Command | Options | Description |
|---------|---------|-------------|
| `namoo-ai memory show` | `-p PROJECT` | Show AI context |
| `namoo-ai memory update` | `-p PROJECT` | Refresh AI_Context.md from vault |

## Ideas

| Command | Options | Description |
|---------|---------|-------------|
| `namoo-ai idea list` | | List all ideas |
| `namoo-ai idea new "name"` | | Create new idea note |
| `namoo-ai idea develop "name"` | `--backend B` | Adversarial chat to develop idea |
| `namoo-ai idea promote "name"` | `-n PROJECT --no-search --no-auto` | Promote idea to project |

## Vault Management

| Command | Options | Description |
|---------|---------|-------------|
| `namoo-ai vault setup` | | Detect and save vault name for obsidian-cli |
| `namoo-ai vault move SOURCE DEST` | | Move note and update all wikilinks |
| `namoo-ai vault batch-move PATTERN DEST` | `--dry-run` | Bulk move notes by glob pattern |
| `namoo-ai vault backlinks NOTE` | | Find all notes linking to a note |
| `namoo-ai vault orphans` | `-p PROJECT --folder PATH` | Find orphan notes |
| `namoo-ai vault stats` | | File counts per folder |
| `namoo-ai vault open NOTE` | `-s SECTION` | Open note in Obsidian app |
| `namoo-ai vault index` | `--force` | Index vault with qmd for semantic search |
| `namoo-ai vault search QUERY` | `--mode M -n NUM -c COLLECTION` | Semantic search (hybrid/semantic/keyword) |

## Wiki

| Command | Options | Description |
|---------|---------|-------------|
| `namoo-ai wiki generate` | `--force --max-topics N --model claude\|gemma` | Generate wiki from vault content |
| `namoo-ai wiki lint` | | Health check: orphans, stale, broken links |
| `namoo-ai wiki list` | `-c CATEGORY` | List all wiki pages |
| `namoo-ai wiki status` | | Show wiki stats and pending changes |

First run: `namoo-ai wiki generate` (uses Claude CLI, ~20 min)
Incremental: `namoo-ai wiki generate` (only processes changed files)
Fast mode: `namoo-ai wiki generate --model gemma` (uses local Gemma 4)

## Research Questions

| Command | Options | Description |
|---------|---------|-------------|
| `namoo-ai questions show` | `-p PROJECT` | Show all questions (open/partial/answered) |
| `namoo-ai questions extract` | `-p PROJECT` | Auto-extract questions from Idea.md and analyses |
| `namoo-ai questions add` | `-p PROJECT QUESTION_TEXT` | Add a research question manually |
| `namoo-ai questions check` | `-p PROJECT` | Check open questions against recent papers |

## Analysis (extended)

| Command | Options | Description |
|---------|---------|-------------|
| `namoo-ai analyze` | `-p PROJECT --deep --tough --mode MODE --focus AREA --reviews PATH` | Multi-step pipeline |

Modes: `explore`, `formulate`, `stress-test`, `pre-submit`, `post-review`
