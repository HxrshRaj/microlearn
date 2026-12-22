# Experiment pre-registration: XP rule (`xp_rule_v1`)

> Written and committed **before** the analysis below was run on the data (check the git history: this file's first commit precedes the commit that adds the results). The data the experiment is evaluated on is **SIMULATED** (see [`analysis/simulator.py`](../../analysis/simulator.py)); the simulator contains a planted effect, and this test checks whether the analysis pipeline recovers it honestly, not anything about real learners.

## Question

Does all-or-nothing XP (XP only for a perfect quiz) change whether new learners come back, compared with today's partial-credit XP?

## Arms

| Arm | Rule | Who |
|---|---|---|
| Control | `partial_credit`: `round(score/100 * xp_reward)` (current product) | 50% of users |
| Treatment | `all_or_nothing`: full `xp_reward` only if `score == 100`, else 0 | 50% of users |

Assignment: deterministic FNV-1a hash of `xp_rule_v1:<user id>` mod 100 < 50, at signup (`server/lib/experiments.js`). Unit of randomisation and of analysis: the user. Behind `XP_RULE_EXPERIMENT=on`; **off in production**.

## Hypotheses

- H0: 7-day return rate is the same in both arms.
- H1 (two-sided): it differs. Direction expected beforehand: treatment lower, since half-right quizzes earn nothing.

## Metrics

- **Primary:** *7-day return rate*: share of users with at least one `Lesson Completed` on calendar days 1–7 after their signup day (UTC). Only users with at least 7 observed days after signup are counted.
- **Secondary:** lessons completed per user in the first 14 days (users observed ≥ 14 days); `Lesson Completed` share with `score = 100`.
- **Guardrail:** `Lesson Abandoned` / `Lesson Started` must not rise by more than 3 percentage points in treatment.

## Analysis plan

- Difference in proportions (treatment − control), 95% Wald CI, two-sided two-proportion z-test, α = 0.05.
- No peeking, no early stopping, one primary metric; secondary metrics are reported as descriptive and not used to make the call.
- Sample-ratio check: chi-square test of the 50/50 split; if p < 0.01 the result is not trusted.

## Power and sample size

Planning assumption (there is no historical data): control 7-day return rate of **40%**. α = 0.05 two-sided, power 0.80 (`statsmodels` `NormalIndPower`):

| Effect to detect (pp) | Users needed per arm |
|---|---|
| 10 | 355 |
| 5 | 1,470 |

The simulated dataset has 600 users, about 300 per arm, so the **minimum detectable effect is about 10.9 pp**. At 300 per arm, the power to detect a 5 pp effect is only about 24%. So if the true effect is small, the likely outcome is a non-significant result, and that would mean "not enough data", **not** "no effect".

## Decision rule (fixed in advance)

- Significant and treatment worse: keep partial credit.
- Significant and treatment better (with the guardrail OK): consider all-or-nothing.
- Not significant: no change; report the CI and the sample size a conclusive test would need.
