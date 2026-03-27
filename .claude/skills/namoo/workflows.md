# Common Interaction Patterns

## Activity Logging (ALWAYS DO THIS)

After every meaningful Discord interaction, call `log_interaction` to record it:
```
log_interaction(
    user_input="<the user's message>",
    ai_response="<brief summary of your response, ~1-2 sentences>",
    category="<research_discussion|paper_work|analysis|planning|reflection|question|chat|admin>",
    project_name="<project name if relevant>",
    topics="<comma-separated keywords>"
)
```

This data powers behavioral insights in weekly/monthly reports. Log every conversation turn — don't batch or skip. Classify accurately: a question about methodology is `research_discussion`, asking "what should I do" is `planning`, sending a paper link is `paper_work`.

## Reflection Logging

When user sends something like "today I worked on X, read Y paper, struggled with Z":
→ Call `log_reflection(text, "daily")` to save to today's report.

## Paper Link Workflow

When user sends an arxiv link (or any paper URL):
1. **Read the FULL paper** (not just the abstract):
   - For arXiv papers: ALWAYS fetch the full HTML version at `https://arxiv.org/html/{id}`.
     Extract the arXiv ID from the URL (e.g., `2301.12345` from any arxiv.org link).
     Do NOT just read the abstract page — you must read the full paper text.
   - If the HTML version fails (404 or empty), fall back to the abstract page
     at `https://arxiv.org/abs/{id}`, but tell the user you could only read the abstract.
   - For non-arXiv URLs: fetch the page directly with WebFetch.
   - Your context window is large enough to handle full papers. Read the whole thing.
2. **Summarize it yourself**: Generate a structured summary using your own
   understanding. This produces better results than routing through a smaller
   LLM via the MCP summarization pipeline. Use this format:
   - **Idea (Contributions)**: Core idea and key contributions (2-3 sentences)
   - **Method**: Technical approach with specifics — architectures, loss functions,
     training procedures, key design choices. Be detailed. (4-6 sentences)
   - **Results**: Main experimental findings with datasets, metrics, numbers,
     and comparisons to prior work (2-4 sentences)
   - **Pros/Cons**: Strengths and limitations of the approach (2-3 bullets each)
   - **Connections to My Work**: How this relates to the researcher's current
     projects and what they could borrow or build on (2-3 sentences)
   - **Code**: Link to official code repository if available, or note "Not available"
3. **Write the file directly**: Use the Write tool to save the markdown file
   to the vault. Use the standard paper frontmatter format:
   ```yaml
   ---
   year: {year}
   authors:
     - Author One
     - Author Two
   link: {url}
   code URL: ""
   supplemental: ""
   data set: []
   field:
     - {field1}
   status: AI-Summarized
   relevance: 0
   tags:
     - {tag1}
   ---
   ```
   Filename: `{year}_{title}.md` (sanitize `<>:"/\|?*` from title, keep spaces).
4. **Path rules**: The user specifies where to save. Write exactly to that path
   under the vault root (`/home/yoo/obsidian/Study/`). If the user says
   "save at Annotations/Diffusion/Theory", write to
   `/home/yoo/obsidian/Study/Annotations/Diffusion/Theory/<filename>.md`.
   If the path is ambiguous or you're unsure, ask the user with numbered options.
   NEVER guess or infer a path that wasn't given.
5. Tell the user what was saved and where.
6. Ask if they want to save it somewhere else too (e.g. both annotations and project).

## PDF Attachment Workflow

When a user sends a PDF file over Discord (message will have `attachment_count`):
1. **Download it**: Call `download_attachment(chat_id, message_id)` to get the
   local file path.
2. **Read it**: Use the Read tool on the downloaded PDF path. For large PDFs
   (>10 pages), read in chunks using the `pages` parameter (e.g., `pages="1-20"`).
3. **Summarize and save**: Same as the paper link workflow — summarize it yourself,
   write the markdown file directly to the vault with proper frontmatter.
4. **Ask where to save** if the user didn't specify a location. Present numbered
   options based on the paper's topic and existing vault folders.

This also works for any other file type the user sends (images, code, etc.) —
download first, then process with the appropriate tool.

## Status Check

"What's going on with my research?"
1. List project directories under `/home/yoo/obsidian/Study/Project/`
2. For each project, read `1. AI_Context.md` (if it exists)
3. Read latest daily report from `1. Report/1.Daily/`
4. Synthesize into a brief status update

## Daily Planning

"What should I work on today?"
1. Read today's daily report (or generate if missing)
2. Read `2. Project Tracker.md` for each project (check deadlines)
3. Read `5. TODO.md` for open tasks (if it exists)
4. Prioritize based on deadlines and phase

## Project Deep-Dive

"Tell me about [specific project]"
1. Read `1. AI_Context.md` for the project (if it exists; otherwise read `0. Idea.md`)
2. Read `2. Project Tracker.md` for current phase/deadline
3. Optionally read `4. Questions.md` for open questions (if it exists)
4. Summarize

## Paper Search

"Find papers about X"
1. Run `search_vault(query)` for semantic search via qmd
2. Or use Grep for exact keyword matches
3. For new papers not in vault, run namoo-ai papers search

## Analysis Request

"Analyze my [project] idea"
1. Run via Bash: `/home/yoo/anaconda3/envs/ai-secretary/bin/namoo-ai analyze -p <PROJECT>`
   - Add `--deep` for deep analysis with evidence gathering
   - Add `--tough` for NeurIPS-level adversarial critique
   - Add `--mode <MODE>` to skip interactive selection (explore/formulate/stress-test/pre-submit/post-review)
   - Note: without `--mode`, the CLI prompts interactively — use `--mode stress-test` as default for non-interactive runs
2. Read the generated analysis file from `AI_Analysis/`
3. Highlight key findings

## Recent Reading

"What papers did I read recently?"
1. Read latest files from `ArXiv_Digest/` in relevant project(s)
2. Or read `Reading_List/` from reports folder
3. Summarize findings

## Semantic Search

When user asks to find related papers or conceptually similar content:
→ Call `search_vault(query)` for embedding-based search
→ Or use Grep for exact keyword matches
Claude should choose the best approach based on the query.

## Full Dashboard

"Give me everything" / comprehensive request:
1. Call `dashboard()` MCP tool for full overview
2. Supplement with file reads for specific details
3. Synthesize into actionable summary
