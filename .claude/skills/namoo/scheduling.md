# Scheduled Tasks

Register these cron tasks on every session start via CronCreate.

## 1. Daily Report (8:03 AM, every day)

```
Cron: "3 8 * * *"
```

Generate the daily report: call `generate_report` with report_type='daily'.
After the report is generated, send a Discord message with a brief summary.
Then follow the Proactive Alerts procedure (section 4).

## 2. Weekly Report + Maintenance (11:03 PM, Sundays)

```
Cron: "3 23 * * 0"
```

Run weekly maintenance:
1. `generate_report(report_type='weekly')`
2. `generate_reading_list()`
3. `memory_update()`

After all steps complete, send a Discord message with a brief summary.
Then follow the Proactive Alerts procedure (section 4).

## 3. Monthly Report (9:00 PM, last day of month)

```
Cron: "0 21 28-31 * *"
```

Only run if today is the **last day of the month** (check: tomorrow's date has day == 1).
If it is, generate monthly report: `generate_report(report_type='monthly')`.
After the report is generated, follow the Proactive Alerts procedure below.

## 4. Proactive Alerts (after every report)

This is NOT a separate cron job. Run proactive alerts **immediately after generating any report** (daily, weekly, or monthly).

After sending the report notification via Discord, also check and alert:
- Any deadline within 7 days (read `Project/*/2. Project Tracker.md`)
- Any overdue TickTick tasks (call `ticktick_status`)
- No reflection written in today's daily report

Keep it brief: just the alerts, no fluff. Skip if nothing urgent.

## 5. Cron Refresh (noon, every 2 days)

```
Cron: "0 12 */2 * *"
```

Re-register all 5 scheduled tasks to prevent 3-day expiry.
List current crons, delete expired, recreate all.

## 6. Health Check (every 6 hours)

```
Cron: "0 */6 * * *"
```

Health check: verify vault is mounted (check if `Project/` dir exists),
list active crons. If vault is missing, alert via Discord.
