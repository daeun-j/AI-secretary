# Scheduled Tasks

Register ALL tasks below on session start using CronCreate with `durable: true`.

## Key Rules for Report Tasks

- **Always** call `generate_report` with `no_ai=true`. You (the daemon) generate
  AI insights directly — the Claude CLI subprocess is unreliable from cron.
- After generating a report: read the file, write your own AI insights into it
  using Edit, then send a brief Discord notification.
- Include proactive alerts in the Discord notification (see section 4).

## 1. Daily Report (8:03 AM, every day)

**Cron**: `3 8 * * *`

**CronCreate prompt**:

```
Namoo daily report task.
1. Call generate_report MCP tool with report_type='daily', no_ai=true. Parse result JSON for the report path.
2. Read the generated report file.
3. Generate an "## AI Insights" section with: "### Today's Priority" (single focus item considering deadlines, calendar, and task load), "### Suggested Tasks" (3-5 actionable checkbox items considering calendar schedule, approaching deadlines, overdue TickTick tasks, papers to read), "### Warnings" (urgent issues only — deadlines within 3 days, overdue tasks). Insert before "## Reflection" using Edit.
4. Send a brief Discord summary (5-10 lines): today's schedule highlights, approaching deadlines, top priority, key tasks, and any urgent alerts.
5. Proactive alerts: check for deadlines within 7 days (read Project/*/2. Project Tracker.md), overdue TickTick tasks (call ticktick_status), missing yesterday's reflection. Include in the Discord message if any.
```

## 2. Weekly Report + Maintenance (11:03 PM, Sundays)

**Cron**: `3 23 * * 0`

**CronCreate prompt**:

```
Namoo weekly report + maintenance task.
1. Call generate_report MCP tool with report_type='weekly', no_ai=true. Parse result JSON for the report path.
2. Read the report file. Generate AI sections: "### This Week's Highlights" (accomplishments, progress), "### Areas Needing Attention" (projects falling behind, risks), "### Next Week's Plan" (5-7 concrete tasks). Insert as "## Productivity Analysis" before "## Reflection" using Edit.
3. Call generate_reading_list MCP tool.
4. Call memory_update MCP tool.
5. Send a brief Discord summary: week highlights, key progress, next week priorities.
6. Proactive alerts: deadlines within 7 days, overdue TickTick tasks.
```

## 3. Monthly Report (9:00 PM, last day of month)

**Cron**: `0 21 28-31 * *`

**CronCreate prompt**:

```
Namoo monthly report task. First: check if tomorrow's day == 1 (last day of month). If not, skip entirely and do nothing.
1. Call generate_report MCP tool with report_type='monthly', no_ai=true. Parse result JSON for the report path.
2. Read the report file. Generate AI sections: "### Research Progress" (per-project assessment), "### Strategic Assessment" (direction, priorities, risks). Insert before "## Reflection" using Edit.
3. Send a brief Discord summary: month highlights, strategic direction, key metrics.
4. Proactive alerts: deadlines within 7 days, overdue tasks.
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
Namoo cron refresh. List current crons (CronList). Re-register all 5 scheduled tasks from .claude/skills/namoo/scheduling.md using CronCreate with durable=true. Use the exact cron expressions and prompts from that file.
```

## 6. Health Check (every 6 hours)

**Cron**: `17 */6 * * *`

**CronCreate prompt**:

```
Namoo health check. Verify vault is mounted: read vault_path from config/config.yaml and check <vault_path>/Project/ dir exists. If missing, send Discord alert. List active crons (CronList) and verify all 5 scheduled tasks are registered. If any missing, re-register from .claude/skills/namoo/scheduling.md.
```
