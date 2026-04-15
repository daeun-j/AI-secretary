# AI Secretary -- System Overview

A Python CLI research assistant for a CS PhD student. Integrates Obsidian vault, TickTick, Google Calendar, and LLM pipelines into a unified research workflow with daily/weekly/monthly reporting cycles.

## The Research Workflow Cycle

```
┌─────────────────────────────────────────────────────────┐
│                    DAILY (morning)                        │
│  Scheduled: every day at 8:00 AM                         │
│  ai-secretary report daily                               │
│  -> Calendar + deadlines + TickTick tasks + AI priority  │
│  -> Available hours computed from calendar (9am-10pm)    │
│  -> "What should I focus on today?"                      │
│  -> End of day: write Reflection in the report           │
└────────────────────┬────────────────────────────────────┘
                     │ feeds into
┌────────────────────┴────────────────────────────────────┐
│                 DURING THE DAY                            │
│                                                          │
│  Research work:                                          │
│    ai-secretary chat -p "Project"    -> discuss ideas    │
│    ai-secretary analyze -p "Project" -> 8-12 step LLM   │
│    ai-secretary idea develop "name"  -> adversarial dev  │
│                                                          │
│  Literature:                                             │
│    ai-secretary papers reference     -> deep lit search  │
│    ai-secretary report reading-list  -> curated papers   │
│                                                          │
│  Tracking (TickTick pomo timer running):                 │
│    Focus time accumulates by tag/project/task            │
│    Tasks completed/created in TickTick                   │
│                                                          │
│  Vault grows:                                            │
│    Progression/ notes, Reference/ pages, AI_Analysis/    │
└────────────────────┬────────────────────────────────────┘
                     │ accumulates over week
┌────────────────────┴────────────────────────────────────┐
│                  WEEKLY (end of week)                     │
│  Scheduled: every Sunday at 11:00 PM (covers Mon-Sun)    │
│  ai-secretary report weekly                              │
│  -> Focus Distribution tables (daily bars, by project/   │
│     tag/task with hours, %, visual bars)                 │
│  -> TickTick Summary (deadline/open/completed sections)  │
│  -> AI: Productivity Analysis (focus time patterns)      │
│  -> AI: Project Insights (what changed, trajectory)      │
│  -> AI: Notable Events next week (filtered calendar)     │
│  -> AI: Advisor's Feedback (PhD advisor perspective)     │
│  -> "What did I accomplish? Where should I steer?"       │
│  -> Write Reflection -> feeds into next week             │
│                                                          │
│  Maintenance:                                            │
│    ai-secretary ticktick sync        -> bidirectional    │
│    ai-secretary memory update        -> refresh context  │
│    ai-secretary profile update       -> evolve interests │
└────────────────────┬────────────────────────────────────┘
                     │ accumulates over month
┌────────────────────┴────────────────────────────────────┐
│                 MONTHLY (end of month)                    │
│  Scheduled: last day of month at 8:00 AM (1st-last day)  │
│  ai-secretary report monthly                             │
│  -> Focus Distribution (weekly heatmap, 30-day stats)    │
│  -> Task Summary (completed/open/overdue counts)         │
│  -> AI: Research Progress per project (vault changes)    │
│  -> AI: Productivity Trends (focus patterns, allocation) │
│  -> AI: Strategic Assessment (risks, bottlenecks)        │
│  -> AI: Advisor's Feedback (monthly check-in)            │
│  -> AI: Goals for Next Month (concrete checkboxes)       │
│  -> "Am I on track for my PhD?"                          │
└─────────────────────────────────────────────────────────┘
```

## Data Flow

```
TickTick Pomo Timer ──> Focus Data (V2 API) ──> Focus Distribution tables
                                              ──> AI productivity analysis
TickTick Tasks      ──> Deadline/Open/Done   ──> Daily tasks + Weekly/Monthly summaries
Google Calendar     ──> Today's events       ──> Daily schedule + available hours
                    ──> Next week's events   ──> Weekly notable events (AI-filtered)
Obsidian Vault      ──> Project file changes ──> Weekly/Monthly project insights
                        Progression/ notes       (what changed, not paper counts)
                        Reference/ papers
                        AI_Analysis/ outputs
Daily Reflections   ──> Yesterday's          ──> Today's AI priority
                    ──> This week's          ──> Weekly AI retrospective
Claude CLI          ──> AI insights          ──> All 3 report types
```

## Report Details

### Daily Report
- Google Calendar schedule with computed **available hours** (9am-10pm, events subtracted, free slots listed)
- Deadlines from project tracker frontmatter
- TickTick tasks filtered to **deadline tasks only** (no deadline = not shown)
- Project priorities sorted by deadline urgency then phase
- Papers overview table
- Reading list (top 5 unchecked)
- AI insights: Today's Priority, Suggested Tasks, Warnings
- Reflection section (feeds into next day's AI)

### Weekly Report
- **Focus Distribution** with detailed tables:
  - Day-by-day hours with visual bar chart (`███░░░`)
  - Time by Project table (hours, %, distribution bar)
  - Time by Tag table
  - Time by Task table
- TickTick Summary: Deadline Tasks (sorted by due date), Open Tasks (no deadline), Completed This Week
- AI sections (one Claude CLI call):
  - **Productivity Analysis** -- focus hours, daily patterns, category distribution
  - **Project Insights** -- per-project what changed (file activity, progression notes), trajectory, struggles
  - **Notable Events Next Week** -- filtered calendar (skip routine, highlight deadlines/talks/visitors)
  - **Advisor's Feedback** -- PhD advisor perspective, praise + concerns + recommendation
- Action Items
- Reflection section (feeds into next week)

### Monthly Report
- **Focus Distribution** with weekly heatmap table:
  - Weekly aggregated grid (Mon-Sun columns, hours per cell)
  - Time by Project/Tag/Task tables with percentages and bars
- Task Summary (completed, open with/without deadlines, overdue)
- AI sections (one Claude CLI call):
  - **Research Progress** -- per-project what happened, pace assessment, milestones
  - **Productivity Trends** -- focus time analysis, active vs inactive days, allocation alignment
  - **Strategic Assessment** -- what's working, what's at risk, bottlenecks
  - **Advisor's Feedback** -- monthly PhD advisor check-in, strategic advice
  - **Goals for Next Month** -- 5-8 concrete checkbox items tied to projects
- Reflection section

## Key Phase Meanings (used by AI)

| Phase | Meaning |
|-------|---------|
| Under Review | Paper SUBMITTED, waiting for reviewer feedback |
| Revising | Addressing reviewer feedback |
| Writing | Drafting the paper |
| Experimenting | Running experiments |
| Implementing | Implementing the method |
| Formulating | Formulating the research idea |
| Exploring | Early exploration stage |
| Paused | Work paused |
| Done | Project completed |

## Supporting Tools

| Tool | When | Purpose |
|------|------|---------|
| `report daily` | Every morning | Morning briefing with AI priorities |
| `report weekly` | End of week | Retrospective with focus analysis |
| `report monthly` | End of month | Strategic assessment with advisor feedback |
| `report reading-list` | Weekly | Curated papers via Claude CLI web search |
| `chat -p "Project"` | During work | Interactive discussion with project context |
| `analyze -p "Project"` | As needed | 8-12 step LLM idea analysis pipeline |
| `idea develop "name"` | As needed | Adversarial chat to develop ideas |
| `idea promote "name"` | When idea matures | Promote to full project with automation |
| `papers reference` | As needed | Deep literature search |
| `memory update` | Weekly / after changes | Refresh per-project AI context from vault |
| `ticktick sync` | Weekly | Bidirectional reading list <-> TickTick sync |
| `profile update` | Monthly | Evolve interest profile for reading lists |
| `config sync` | When adding projects | Auto-discover vault projects -> config |
| `schedule` | Manage | Turn on/off automated report scheduling |
| `dashboard` | Anytime | Terminal overview of all projects |

## The Feedback Loop

Reflections feed forward through the system:
- Yesterday's reflection -> today's AI task priority and warnings
- This week's daily reflections -> weekly retrospective and next-week planning
- Focus time data shows where time actually went vs. where planned
- Advisor feedback catches drift before it compounds over months

## Technical Architecture

### Focus Time Data Pipeline
TickTick's V2 API provides pomo/focus statistics at three granularities:
- **Heatmap**: minutes per day (daily breakdown)
- **Distribution by tag**: minutes per tag (e.g., Motion, Paper, Reading)
- **Distribution by project/task**: minutes per TickTick project and task

The data is fetched via direct HTTP to `api.ticktick.com/api/v2/pomodoros/statistics/` with session-based auth (username/password -> cookie). Results are cached at `~/.ai-secretary/focus_cache/` with 6-hour TTL to avoid rate limits.

### AI Generation
All AI-powered sections use Claude CLI (`claude -p` in non-interactive mode):
- Pre-gathered data (focus, tasks, vault changes, calendar) is assembled into a plain-text context
- One Claude CLI call per report generates all AI sections
- System prompt includes PhD-student-specific guidance and phase meanings
- No tools enabled for AI calls (data is pre-fetched for speed and reliability)

### Report Output
All reports are written as Obsidian-compatible markdown:
- YAML frontmatter (date, type, tags)
- Stored in `Study/1. Report/{1.Daily,2.Weekly,3.Monthly}/`
- Callouts, wikilinks, LaTeX math supported
- Reflection sections for manual journaling

### Calendar Boundaries
- Weekly reports cover Monday 00:00 to Sunday 23:59 (ISO week)
- Monthly reports cover 1st day 00:00 to last day 23:59 of the calendar month
- All data gathering (vault activity, TickTick completed, project changes, focus time) uses these exact boundaries, not relative "last N days"

## Automated Scheduling

Reports run automatically via macOS launchd:

| Report | Schedule | Coverage |
|--------|----------|----------|
| Daily | Every day at 8:00 AM | Today |
| Weekly | Every Sunday at 11:00 PM | Monday - Sunday |
| Monthly | Last day of month at 8:00 AM | 1st - last day of month |

Weekly also runs: reading-list, memory update, profile update.
Monthly also runs: full profile rebuild.

### Managing Schedules

```bash
schedule status              # Show all schedule statuses
schedule on                  # Enable all
schedule off                 # Disable all
schedule on daily            # Enable daily only
schedule off weekly          # Disable weekly only
schedule run daily           # Run a report right now
schedule logs weekly         # Show recent logs
```

Scripts: `~/.ai-secretary/scripts/{daily,weekly,monthly,schedule}.sh`
Logs: `~/.ai-secretary/logs/`
Plists: `~/Library/LaunchAgents/com.ai-secretary.{daily,weekly,monthly}.plist`

### Shell Aliases

```bash
day    # Run daily report manually
week   # Run weekly report + reading list + memory update + profile update
month  # Run monthly report + full profile rebuild
```

## Future Work
- Cross-project analysis (connections between projects)
- Zotero auto-add integration
