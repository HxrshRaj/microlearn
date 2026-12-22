# MicroLearn: what the learner data says, and what to change

*For product and content leads. About 5 minutes to read.*

> **Read this first: the data is SIMULATED.** MicroLearn does not have enough real learners yet, so this report runs the full analytics setup on **600 synthetic learners** produced by a seeded simulator (`analysis/simulator.py`), spread over 8 weekly signup cohorts from 19 Oct to 13 Dec 2026. The simulator uses the real lesson catalog, the real event tracking and the real streak and XP rules, but **the learners' behaviour is a set of assumptions I wrote.** So the findings show what this analysis would tell you and how to act on it, not facts about real users. Each recommendation should be re-checked on real data once the live app has been sending Amplitude events for a few weeks.
>
> Every number below comes from [`analysis/microlearn_analytics.ipynb`](../../analysis/microlearn_analytics.ipynb) (all of them in [`results.json`](results.json)) and was computed twice, in SQL and in Python, with identical results. The Amplitude version of these charts is described in [`amplitude-setup.md`](amplitude-setup.md); its screenshots are not here yet (see the end of this report).

## The short version

| # | Finding | Number | Recommendation |
|---|---|---|---|
| 1 | People try MicroLearn, but few build a habit | **95%** complete a first lesson, only **20%** reach a 3-day streak | Make day 2 and day 3 the product's focus |
| 2 | The very first lesson card is one of the hardest | Lesson 1 is abandoned **29%** of the time, and is the most common last lesson before people leave (**61 of 393** churned learners) | Put an easy lesson first |
| 3 | Hard lessons, not long ones, make people quit | hard lessons abandoned **28.6%** vs **7.1%** for easy | Split hard lessons, add hints |
| 4 | A small group does a lot of the learning | **7%** of learners make **21%** of all completions | Help "regular" learners become daily learners |
| 5 | The XP-rule test was inconclusive, as predicted | **+1.7 pp**, 95% CI **−5.1 to +8.5**, p = 0.63 | Keep partial credit; don't re-run this test at this size |

---

## 1. Activation is fine; the habit isn't

![Funnel](charts/funnel.png)

Of the 500 learners with a full two weeks of data, **493 (99%) started a lesson** and **476 (95%) completed one**. Then the funnel collapses: only **98 (20%) reached a 3-day streak** within 14 days. **378 learners, 79% of those who finished a lesson, never strung three days together.**

Retention tells the same story: **65%** complete a lesson on signup day, **32%** come back the next day, **17.5%** on day 7 and **3.4%** on day 28 ([N-day chart](charts/retention_nday.png)). Weekly cohorts look alike (for example, week-1 retention is between 50% and 65% for every cohort), so this is a steady pattern, not one bad week.

![Weekly cohorts](charts/retention_weekly_cohorts.png)

**Recommendation:** treat "come back tomorrow" as the main goal. For example: an end-of-lesson prompt to set a reminder, and a lighter "1-question" lesson for day 2. **Success metric:** day-1 retention from 32% to 40% and 3-day-streak rate from 20% to 25%.

## 2. The first lesson people see is one of the hardest

The dashboard lists lessons in catalog order, and the first card, **"Reading a Wiring Diagram"**, is one of the three hardest (25 XP). In the simulation it gets the most starts (**853**), is abandoned **29%** of the time, and is the lesson most often seen last by learners who then left: **61 of 393 churned learners (16%)**, more than any other lesson.

![Drop-off by lesson](charts/lesson_dropoff.png)

**Recommendation:** reorder the catalog so a new learner's first card is an easy, high-success lesson (e.g. "Reading a Repair Order", abandoned 4%), and move Wiring Diagrams to day 3 or later. It's a one-line change to `sort_order` and can be A/B tested on first-lesson completion. *Caveat: "people click the first card" is a simulator assumption (65% of picks); check it in Amplitude with `Lesson Started` broken down by `lesson_id` for first sessions.*

## 3. Difficulty drives quitting, and slow answers flag it

| Lesson difficulty | Starts | Abandoned | Abandon rate |
|---|---:|---:|---:|
| Easy (15 XP) | 1,260 | 90 | 7.1% |
| Medium (20 XP) | 2,190 | 265 | 12.1% |
| Hard (25 XP) | 1,482 | 424 | **28.6%** |

Learners on the harder content variant abandoned **19.5%** of lessons vs **12.5%** on the standard one.

Time to answer is an early warning sign: on hard lessons, the median *wrong* answer took **20.1 s** vs **16.2 s** for a right one, and 1 in 10 wrong answers took longer than **39 s**. The overall median is **12.0 s**.

![Time to answer](charts/time_to_answer.png)

**Recommendation:** split each hard lesson into two shorter ones, and offer a hint once a learner has spent 20 s on a hard question. **Success metric:** hard-lesson abandonment from 28.6% to below 20%.

## 4. A few power learners, and many who could become one

Looking at how many of their first 14 days learners were active:

| Segment | Learners | Share of learners | Share of completions |
|---|---:|---:|---:|
| Power (7+ days) | 37 | 7.4% | **21.2%** |
| Regular (3–6 days) | 264 | 52.8% | 63.9% |
| Casual (1–2 days) | 174 | 34.8% | 14.9% |
| Inactive | 25 | 5.0% | 0% |

**Recommendation:** the big group to move is the 53% of "regular" learners. Streak-saver features (a weekly "freeze", a reminder on day 2 of a streak) are aimed exactly at them. **Success metric:** power-segment share from 7.4% to 10%.

## 5. The XP experiment: an honest "we can't tell"

We tested whether giving XP only for a perfect quiz (all-or-nothing) changes how many learners come back within 7 days, versus today's partial credit. The hypothesis, metric, sample size and decision rule were [written down before looking](experiment-xp-rule.md).

![Experiment](charts/experiment_xp_rule.png)

- Partial credit: **75.7%** returned (227 of 300). All-or-nothing: **77.3%** (232 of 300).
- Difference **+1.7 pp**, 95% confidence interval **−5.1 to +8.5 pp**, p = 0.63: **not significant**.
- Because this is a simulation, we know the true effect: **−1.9 pp** (all-or-nothing is slightly worse). With 300 learners per arm the test had only about a **9%** chance of detecting an effect that small, and its estimate even came out with the wrong sign.

**Decision:** keep partial credit (the pre-agreed rule for a non-significant result). **Lesson for the team:** a 2-point effect at this baseline needs about **8,000 learners per arm**. Until there's that much traffic, test bigger changes (like findings 2 and 3) or use more sensitive metrics.

---

## What's verified and what isn't

| Item | Status |
|---|---|
| Event tracking in the app (server + browser), opt-out, no PII | **Verified** by 42 automated tests and a manual click-through on a local build (no data sent anywhere) |
| SQL and Python numbers agree | **Verified** by automated tests and assertions in the notebook |
| Simulated events accepted by Amplitude | **Verified**: all 23,430 events sent on 2026-12-22, every batch HTTP 200 |
| Amplitude charts match these numbers | **Verified** for the funnel, N-day retention (days 0 to 4), experiment, lesson drop-off and time to answer: all exact. See [`amplitude/`](amplitude/README.md) |
| Amplitude screenshots | **Captured**: [`amplitude/`](amplitude/README.md); every chart is titled SIMULATED |
| BI dashboard on the simulated data | **Published** (view-only): [Data Studio](https://datastudio.google.com/reporting/84d631ef-d9de-42a6-86a0-391ad86893ba); funnel, retention, cohort and A/B values checked against the CSVs. See [`bi-dashboard.md`](bi-dashboard.md) |
| Findings hold for real learners | **Unknown**: the data is simulated |
