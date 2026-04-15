# Scheduled Tasks

Register ALL tasks below on session start using CronCreate with `durable: true`.

## Key Rules for Report Tasks

- Call `generate_report` with `no_ai=false` (the default). The Python code
  generates all AI sections (via Claude CLI subprocess and Ollama) automatically.
- After generating a report: read the file, then send a brief Discord notification.
- Include proactive alerts in the Discord notification (see section 4).

## 1. Daily Report (8:03 AM, every day)

**Cron**: `3 8 * * *`

**CronCreate prompt**:

```
Namoo daily report task.
1. Call generate_report MCP tool with report_type='daily'. Parse result JSON for the report path.
2. Read the generated report file.
3. Send a brief Discord summary (5-10 lines): today's schedule highlights, approaching deadlines, top priority, key tasks, and any urgent alerts.
4. Proactive alerts: check for deadlines within 7 days (read Project/*/2. Project Tracker.md), overdue TickTick tasks (call ticktick_status), missing yesterday's reflection. Include in the Discord message if any.
```

## 2. Weekly Report + Maintenance (11:00 PM, Sundays)

**Cron**: `0 23 * * 0`

**CronCreate prompt**:

```
Namoo weekly report + maintenance task.
1. Call generate_report MCP tool with report_type='weekly'. Parse result JSON for the report path.
2. Read the generated report file.
3. Call generate_reading_list MCP tool.
4. Call memory_update MCP tool.
5. Refresh behavioral profile: call behavioral_profile MCP tool with action='update'. Then copy the updated profile into the skill directory so it's in context: run `cp config/behavioral_profile.md .claude/skills/namoo/behavioral_profile.md` via Bash.
6. Send a brief Discord summary: week highlights, key progress, next week priorities.
7. Proactive alerts: deadlines within 7 days, overdue TickTick tasks.
```

## 3. Monthly Report (11:00 PM, last day of month)

**Cron**: `0 23 28-31 * *`

**CronCreate prompt**:

```
Namoo monthly report task. First: check if tomorrow's day == 1 (last day of month). If not, skip entirely and do nothing.
1. Call generate_report MCP tool with report_type='monthly'. Parse result JSON for the report path.
2. Read the generated report file.
3. Rebuild behavioral profile: call behavioral_profile MCP tool with action='regenerate'. Then copy the updated profile into the skill directory: run `cp config/behavioral_profile.md .claude/skills/namoo/behavioral_profile.md` via Bash.
4. Send a brief Discord summary: month highlights, strategic direction, key metrics.
5. Proactive alerts: deadlines within 7 days, overdue tasks.
```

## 4. Proactive Alerts

NOT a separate cron job — included in each report task above.

After sending the report notification via Discord, check and alert:
- Deadlines within 7 days (read `Project/*/2. Project Tracker.md`)
- Overdue TickTick tasks (call `ticktick_status`)
- Missing reflection in yesterday's daily report

Keep brief. Skip if nothing urgent.

## 5. Cron Refresh (noon, every 2 days)

**Cron**: `7 12 */2 * *`

**CronCreate prompt**:

```
Namoo cron refresh. List current crons (CronList). Re-register all 7 scheduled tasks from .claude/skills/namoo/scheduling.md using CronCreate with durable=true. Use the exact cron expressions and prompts from that file.
```

## 6. Wiki Refresh (11:30 PM, every day)

**Cron**: `30 23 * * *`

**CronCreate prompt**:

```
Namoo nightly wiki refresh.
0. Call config_sync MCP tool first. If the result shows non-empty new_projects, newly_archived, or unarchived lists, include a one-line summary in the Discord notification at step 4 (e.g. "config: +1 new (GuidedHOI), +0 archived, +0 unarchived"). If all three are empty, do not mention it.
1. Call wiki_refresh_candidates MCP tool with days=2. Parse the candidates list.
2. If candidates is empty: done. Log "No fresh annotations; wiki up to date." to the daily raw log via log_interaction and exit.
3. For each candidate (cap at 5 newest; skip the rest this pass):
   a. Read the annotation file to understand its concepts/methods/entities.
   b. For each distinct concept/method/entity it introduces or extends:
      - wiki_search to see if a page already exists.
      - If yes: wiki_read the page, decide if the new material changes or extends it, and wiki_write the updated content (append to Connections / Timeline / body as appropriate).
      - If no and the concept is wiki-worthy (not just a paper-specific detail): wiki_write a new page with a short stub that cites this paper in linked_papers.
   c. Call persist_connections with the paper to refresh linked_papers frontmatter.
4. Send a brief Discord summary: N annotations reviewed, M wiki pages updated, K new pages created. Skip Discord if nothing changed.
```

## 7. Health Check (every 6 hours)

**Cron**: `17 */6 * * *`

**CronCreate prompt**:

```
Namoo health check — diagnose, fix, then report.
1. Call the health_check MCP tool. Parse the JSON result.
2. For each FAILED or WARNED check, attempt to fix:
   - "Daily Report" missing → call generate_report MCP tool with report_type='daily'
   - "Weekly Report" missing → call generate_report MCP tool with report_type='weekly'
   - "Monthly Report" missing → call generate_report MCP tool with report_type='monthly'
   - "Reading List" stale → call generate_reading_list MCP tool
   - "Log Compilation" missing → run via Bash: conda run -n ai-secretary python -c "from ai_secretary.activity import compile_daily_log; from datetime import datetime, timedelta; compile_daily_log((datetime.now() - timedelta(days=1)).strftime('%Y-%m-%d'))"
   - "Profiles" stale → call behavioral_profile MCP tool with action='update'
   - "Vault Mount" fail → cannot self-heal, just alert
   - "Ollama" fail → cannot self-heal, just alert
3. Call wiki_maintain MCP tool (free lint, no LLM). If actions_count > 0, fix medium/high priority issues using wiki_read + wiki_write. Skip low priority.
4. After fix attempts, run health_check again to verify.
5. List active crons (CronList) and verify all 7 scheduled tasks are registered. If any missing, re-register from .claude/skills/namoo/scheduling.md.
6. Send Discord message:
   - If all healthy (before or after fixes): brief "All systems healthy" (one line, no noise)
   - If fixes were applied: report what was broken and what was fixed (include wiki fixes)
   - If issues remain unfixed: alert with details and ask user to investigate
```
