# Amplitude charts: SIMULATED data, checked against the SQL

These are screenshots of real charts in the Amplitude project **`MicroLearn - SIMULATED`** (free Starter plan, project time zone UTC). The project holds only the 23,430 **simulated** events from `analysis/simulator.py` (600 synthetic learners, seed 20261222), uploaded with `python -m analysis.send_to_amplitude --send` on 2026-12-22. Every batch returned HTTP 200. No real learner data is in this project. Real traffic from the live app goes to a separate project, `MicroLearn`.

Every chart title in Amplitude starts with "SIMULATED". The screenshots were taken in a browser at 1280×800, so they are small. The numbers below were read from Amplitude's own chart values and tooltips, not from the images.

| Chart | Amplitude settings | Amplitude says | SQL / pandas says | Match |
|---|---|---|---|---|
| [funnel.jpg](funnel.jpg) | Funnel; Signed Up → Lesson Started → Lesson Completed (`is_first_completion` = true) → Streak Extended (`streak_length` ≥ 3); this order; 14-day window; unique users; Oct 19 to Dec 6 2026 | 500 → 493 (98.6%) → 476 (95.2%) → 98 (19.6%) | `01_funnel.sql`: 500 → 493 → 476 → 98 | exact |
| [retention.jpg](retention.jpg) | Retention; start Signed Up, return Lesson Completed; *Return On* (exact day); strict calendar dates; Oct 19 to Dec 20 2026 | 600 users; day 0 64.8% (389), day 1 31.8% (191), day 2 31.2% (187), day 3 28.8% (173), day 4 28.2% (169) | `02_nday_retention.sql`: 389, 191, 187, 173, 169 of 600 | exact (days 0 to 4 read; the curve matches visually after that) |
| [experiment.jpg](experiment.jpg) | Retention; start Signed Up, return Lesson Completed; *Return On (Custom)* brackets [day 0], [days 1 to 7]; strict calendar dates; grouped by user property `exp_xp_rule` | partial_credit 227/300 (75.7%); all_or_nothing 232/300 (77.3%) | `07_experiment.sql`: 227/300, 232/300 | exact |
| [lesson_dropoff.jpg](lesson_dropoff.jpg) | Metric Explorer; event totals of Lesson Started and Lesson Abandoned, each grouped by `lesson_difficulty`; bar chart; Oct 19 to Dec 20 2026 | started: easy 1,260 / medium 2,190 / hard 1,482; abandoned: 90 / 265 / 424 | `05_lesson_dropoff.sql`: same six counts (abandon rate 7.1% / 12.1% / 28.6%) | exact |
| [time_to_answer.jpg](time_to_answer.jpg) | Metric Explorer; Question Answered, *Median of Property Value* `time_to_answer_ms`, grouped by `lesson_difficulty`; bar chart | easy 8,626 / medium 11,928 / hard 17,819 ms | pandas median over `simulated_events.csv`: 8,626 / 11,928 / 17,819 ms | exact |

Not built in Amplitude: weekly cohort retention (definitions differ slightly from the SQL, see `../amplitude-setup.md`) and power users. Those two are only computed in SQL and Python.
