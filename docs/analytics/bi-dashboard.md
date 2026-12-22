# BI dashboard (Looker Studio, free) on the SIMULATED data

**Status: not published yet.** Publishing needs your Google account, so it's a manual step. When it's live, put the public link here and in the InsightFlow AI README.

Data: [`analysis/data/bi/`](../../analysis/data/bi) (regenerate with `python -m analysis.bi_export`). Every table has `data_source = simulated`, and the numbers are the same as [`results.json`](results.json).

| File | Grain | Use it for |
|---|---|---|
| `daily_activity.csv` | one row per day | signups, active learners, completions, XP, abandons over time |
| `funnel_by_cohort.csv` | signup week × funnel step | funnel bar chart, filtered by cohort |
| `retention_nday.csv` | day N | N-day retention line |
| `retention_weekly_cohorts.csv` | signup week × week k | cohort heatmap (pivot table with heatmap) |
| `lesson_stats.csv` | lesson | abandonment rate by lesson, coloured by difficulty |
| `learners.csv` | learner | segments (active days in first 14), experiment arm, difficulty variant |

## Build it (about 15 minutes)

1. Go to lookerstudio.google.com → **Create → Data source → File Upload**, and upload the six CSVs (or put them in a Google Sheet and use the Sheets connector).
2. **Create → Report** and add the data sources. Title: **"MicroLearn, SIMULATED data (synthetic learners, not real users)"**. Also put the word *SIMULATED* in a text box at the top of every page.
3. Charts:
   - Scorecards: total signups, lessons completed, % reaching a 3-day streak (`funnel_by_cohort`: SUM(users) where step = streak_3_day ÷ SUM(users) where step = signed_up).
   - Time series: `daily_activity` (active_learners, lessons_completed).
   - Bar chart: `funnel_by_cohort`, dimension `step` sorted by `step_order`, metric SUM(`users`), plus a filter control on `signup_week`.
   - Line chart: `retention_nday`, x = `day_n`, y = `retention`.
   - Pivot table with heatmap: `retention_weekly_cohorts`, rows = `signup_week`, columns = `week_k`, value = AVG(`retention`).
   - Bar chart: `lesson_stats`, dimension `title`, metric `abandon_rate`, breakdown `difficulty`.
   - Table: `learners` grouped by `exp_xp_rule`, showing record count and AVG(`completions_first_14`).
4. **Share → Manage access → "Anyone with the link can view"**, then copy the link.
5. Check: the funnel's overall numbers must read 500 / 493 / 476 / 98, and day-1 retention 31.8%. If they don't, a filter or aggregation is wrong.

Tableau Public (also free) works the same way: *Connect → Text file*, one data source per CSV, then *Publish to Tableau Public*.
