# Obsidian Vault Structure

Root: configured in `~/.ai-secretary/config.yaml` as `vault_path`
Currently: `/home/yoo/obsidian/Study` (rclone mount from Google Drive)

## Directory Layout

```
Study/
  Project/
    <ProjectName>/
      0. Idea.md               # Research ideas, bullet points
      1. AI_Context.md          # AI-generated project summary (~1500 words)
      2. Project Tracker.md     # Researcher-maintained status (YAML frontmatter)
      3. Reference.md           # Organized paper list with [[wikilinks]]
      4. Questions.md           # Tracked research questions (checkbox syntax)
      5. TODO.md                # Task tracking
      Progression/              # Daily progression notes
      Info/                     # Experiments, misc files
      Reference/                # AI-generated paper summary pages
      ArXiv_Digest/             # Weekly digest files (YYYY-MM-DD.md)
      AI_Analysis/              # Analysis output (YYYY-MM-DD.md)
      AI_Discussion/            # Saved chat discussions
    idea/
      <InterestName>/           # Personal interests output
  1. Report/
    1.Daily/                    # Daily reports (YYYY-MM-DD.md)
    2.Weekly/                   # Weekly reports (YYYY-WNN.md)
    3.Monthly/                  # Monthly reports (YYYY-MM.md)
    Reading_List/               # Weekly curated reading lists (YYYY-WNN.md)
  Annotations/
    <TopicFolder>/              # e.g., Motion/, Diffusion/, 3D CV/
      <PaperName>.md            # Paper annotations with frontmatter
  Zotero.bib                    # Bibliography for deduplication
```

## Frontmatter Formats

### Project Tracker (2. Project Tracker.md)
```yaml
phase: Exploring | Developing | Writing | Under Review | Published
target_conference: "CVPR 2026"
deadline: 2026-06-15
deadline_type: submission | rebuttal | camera-ready
notification_date: 2026-07-20
```

### Paper Reference (Reference/*.md)
```yaml
year: 2024
authors: [Author One, Author Two]
link: https://arxiv.org/abs/2401.12345
code URL: ""
supplemental: ""
data set: []
field: [cs.CV, diffusion]
status: AI-Summarized | to read | Reading | Complete | Skipped
relevance: 7
context: Full_Paper | Abstract_Only
tags: [diffusion, motion, generation]
```

### Annotation (Annotations/<Topic>/<Paper>.md)
```yaml
field: [3D CV]
tags: [3d, pointcloud]
year: 2017
authors: [Author Name]
supplemental: https://...
code URL: check
status: Complete
link: http://arxiv.org/abs/...
data set: []
```

## Obsidian Conventions

- `[[wikilinks]]` for cross-referencing papers and notes
- Callouts: `> [!note]`, `> [!info]`, `> [!idea]`
- LaTeX math: `$inline$` and `$$block$$`
- YAML frontmatter at top of every generated file
