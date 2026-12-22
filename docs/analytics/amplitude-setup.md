# Amplitude setup (free Starter plan) and how to rebuild the charts

Everything here works on Amplitude's free **Starter** plan with no credit card. Two projects are recommended:

| Project | What goes in it | Key used by |
|---|---|---|
| `MicroLearn - SIMULATED` | the 600 synthetic learners from `analysis/simulator.py` | `analysis/send_to_amplitude.py` |
| `MicroLearn` | real traffic from the live app | the Render service (`AMPLITUDE_API_KEY` env var) |

Keeping simulated data in its own project means it can never pollute real numbers. In addition, every simulated event and user has `data_source = "simulated"` and a `sim_user_` user id.

## 1. One-time setup (manual: needs your account)

1. Sign up at amplitude.com (free Starter plan) and create the two projects above.
2. In each project, open **Settings → Projects → (project) → General**: copy the **API Key** and set the **time zone to UTC**. The SQL uses UTC calendar days, so Amplitude must use UTC too for the numbers to match.
3. Live app: in the Render dashboard, add `AMPLITUDE_API_KEY=<MicroLearn key>` to the service's environment and redeploy. Nothing else changes; without the variable the app sends nothing.
4. Simulated data, from the repo root:

   ```bash
   pip install -r analysis/requirements.txt
   python -m analysis.send_to_amplitude                       # dry run, sends nothing
   AMPLITUDE_API_KEY=<SIMULATED project key> python -m analysis.send_to_amplitude --send
   ```

   PowerShell: `$env:AMPLITUDE_API_KEY="<key>"; python -m analysis.send_to_amplitude --send`

   That's 23,430 events in 24 batches. Re-running it is safe because `insert_id` de-duplicates.

## 2. Charts to build (settings that match `analysis/sql/`)

Date range for every chart: **Oct 19, 2026 to Dec 20, 2026**, unless a chart says otherwise.

| Chart | Amplitude settings | Must match |
|---|---|---|
| **Funnel** | Funnel Analysis; steps `Signed Up` → `Lesson Started` → `Lesson Completed` where `is_first_completion = true` → `Streak Extended` where `streak_length ≥ 3`; *this order*; conversion window **14 days**; counting *unique users*; date range **Oct 19 to Dec 6, 2026** (only users with a full 14-day window) | `01_funnel.sql`, `results.json → funnel` |
| **Funnel by cohort** | same, grouped by user property `signup_week` | `funnel_by_cohort` |
| **N-day retention** | Retention Analysis; start `Signed Up`, return `Lesson Completed`; *N-day*; calendar days (24-hour windows **off**) | `02_nday_retention.sql` |
| **Weekly cohort retention** | Retention Analysis; same events, *N-week* view, by signup week | `03_weekly_cohort_retention.sql` (definitions differ slightly, see below) |
| **Time to answer** | Event Segmentation; `Question Answered`, measured as *property distribution* of `time_to_answer_ms`, grouped by `lesson_difficulty` | `04_time_to_answer.sql` medians |
| **Lesson drop-off** | Event Segmentation; `Lesson Abandoned` ÷ `Lesson Started` (formula `A/B`, uniques off), grouped by `lesson_id` | `05_lesson_dropoff.sql` |
| **Power users** | Stickiness (or the *Power users* view) on `Lesson Completed`, days 0-13 after signup | `06_power_users.sql` |
| **Experiment** | Event Segmentation / Retention grouped by user property `exp_xp_rule`; or Starter's Experiment Results if available | `07_experiment.sql` |

Put them on one dashboard named **"MicroLearn - SIMULATED data"**, and write "SIMULATED" in every chart title too.

### Known definitional differences (not bugs)

- Amplitude's *N-week* retention counts weeks from the start event using its own week boundaries; the SQL counts days `[7k, 7k+6]` after the signup *day*. Small differences in weekly retention are expected. N-day retention should match exactly once the project time zone is UTC.
- The funnel's 14-day window is measured from the `Signed Up` timestamp in both, so it should match exactly.

## 3. Screenshots

Save exports of the real charts (⋯ → *Download PNG*) into `docs/analytics/amplitude/` with these names: `funnel.png`, `retention.png`, `time_to_answer.png`, `lesson_dropoff.png`, `experiment.png`, `dashboard.png`. **None are committed yet**: they have to come from your Amplitude account. The charts in `docs/analytics/charts/` are matplotlib renders from the notebook, not Amplitude screenshots.
