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
1. Call `ingest_arxiv_paper(url, project=..., destination=...)` if it's arxiv
2. Or: use WebFetch to read the page, summarize it yourself, then call
   `save_paper(title, url, summary, destination, subfolder, ...)` for non-arxiv
3. Tell the user what was saved and where
4. Ask if they want to save it somewhere else too (e.g. both annotations and project)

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
1. Run `analyze_project(project)` (or deep=true for thorough analysis)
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
