# BI dashboard (Data Studio, free) on the SIMULATED data

**Live dashboard (view-only, SIMULATED data): https://datastudio.google.com/reporting/84d631ef-d9de-42a6-86a0-391ad86893ba**

Built in Google Data Studio (formerly Looker Studio, free tier) on 2026-12-22. The report title, a banner at the top of the page and every chart title say SIMULATED: the data is 600 synthetic learners from `analysis/simulator.py`, not real users.

Data: [`analysis/data/bi/`](../../analysis/data/bi) (regenerate with `python -m analysis.bi_export`). Every table has `data_source = simulated`, and the numbers are the same as [`results.json`](results.json).

| File | Grain | Use it for |
|---|---|---|
| `daily_activity.csv` | one row per day | signups, active learners, completions, XP, abandons over time |
| `funnel_by_cohort.csv` | signup week × funnel step | funnel bar chart, filtered by cohort |
| `retention_nday.csv` | day N | N-day retention line |
| `retention_weekly_cohorts.csv` | signup week × week k | cohort heatmap (pivot table with heatmap) |
| `lesson_stats.csv` | lesson | abandonment rate by lesson, coloured by difficulty |
| `learners.csv` | learner | segments (active days in first 14), experiment arm, difficulty variant |

## What's on it, checked against the CSVs

| Chart | Source table | Shown in the dashboard | Matches pandas/SQL |
|---|---|---|---|
| Activation funnel (bar) | `funnel_by_cohort` | 500 / 493 / 476 / 98 | yes |
| N-day retention (line) | `retention_nday` | day 1 = 0.32 | yes (0.3183) |
| Abandon rate by lesson, coloured by difficulty | `lesson_stats` | hard lessons on top (≈0.29–0.30) | yes |
| Weekly cohort retention (pivot heatmap) | `retention_weekly_cohorts` | e.g. Oct 19 cohort 0.92 / 0.56 / 0.36 / 0.20 / 0.16 | yes |
| Daily active learners and lessons completed (time series) | `daily_activity` | trend only | not checked number by number |
| XP rule A/B table | `learners` | partial_credit 6.21 vs all_or_nothing 5.36 avg completions in first 14 days | yes (means) |

In the A/B table the record count (300 per arm) counts all 600 learners; the averages use the 500 learners with a full 14-day window (253 / 247). Scorecards and a `signup_week` filter control from the plan below were not added.

How it was actually built: the CSV File Upload connector would not create a dataset, so the six CSVs are loaded into a private Google Sheet with `=IMPORTDATA("https://raw.githubusercontent.com/HxrshRaj/microlearn/main/analysis/data/bi/<name>.csv")` (one tab each), and the report uses the Google Sheets connector. Re-running `python -m analysis.bi_export` and pushing updates the dashboard.

## Build it yourself (about 15 minutes)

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
4. **Share → Link settings → Unlisted (Viewer)**, then copy the link.
5. Check: the funnel's overall numbers must read 500 / 493 / 476 / 98, and day-1 retention 31.8%. If they don't, a filter or aggregation is wrong.

Tableau Public (also free) works the same way: *Connect → Text file*, one data source per CSV, then *Publish to Tableau Public*.
