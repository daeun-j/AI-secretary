# Vault Structure

Vault root: `/home/yoo/obsidian/Study`

## Discovering Projects

List directory at `/home/yoo/obsidian/Study/Project/`.
Each subdirectory (excluding `idea/` and `99. Archive`) is a project.
Prefer dynamic discovery over hardcoded names.

For a quick machine-readable overview, run:
`/home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai dashboard`

## Per-Project File Layout

Each project folder may contain:

| File | Description | Optional? |
|------|-------------|-----------|
| `0. Idea.md` | Research ideas, bullet points | No |
| `1. AI_Context.md` | AI-generated project summary (~1500 words) | **Yes** |
| `2. Project Tracker.md` | Status, phase, deadline (YAML frontmatter) | No |
| `3. Reference.md` | Organized paper list with [[wikilinks]] | No |
| `4. Questions.md` | Research questions (checkbox format) | **Yes** |
| `5. TODO.md` | Task tracking | **Yes** |
| `Progression/` | Daily progress notes | — |
| `Reference/` | AI-generated paper summaries | — |
| `ArXiv_Digest/` | Weekly digest files | — |
| `AI_Analysis/` | Analysis output files | — |
| `AI_Discussion/` | Saved chat discussions | — |

When reading project files, check existence first. If an optional file is
missing, skip it gracefully — do not error or apologize, just work with
what is available.

## Reports (under 1. Report/)

| Path | Content |
|------|---------|
| `1.Daily/YYYY-MM-DD.md` | Daily morning briefings |
| `2.Weekly/YYYY-WNN.md` | Weekly retrospectives |
| `3.Monthly/YYYY-MM.md` | Monthly progress |
| `Reading_List/YYYY-WNN.md` | Curated reading lists |

## Annotations (under Annotations/)

Paper annotations organized by topic folder (e.g., Motion/, Diffusion/, 3D CV/).

## Ideas (under Project/idea/)

Early-stage interest topics, not yet full projects.
- `Project/idea/potential/` — raw idea notes
- `Project/idea/<InterestName>/` — interest paper searches
