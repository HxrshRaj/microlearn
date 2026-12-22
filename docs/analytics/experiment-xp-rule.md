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

---

## Results (added after the analysis was run; SIMULATED data)

Source: [`analysis/microlearn_analytics.ipynb`](../../analysis/microlearn_analytics.ipynb), numbers in [`results.json`](results.json). SQL and pandas agree exactly.

| Arm | Users (≥7 days observed) | Returned days 1–7 | 7-day return rate |
|---|---:|---:|---:|
| partial_credit (control) | 300 | 227 | 75.7% |
| all_or_nothing (treatment) | 300 | 232 | 77.3% |

- **Sample-ratio check:** 300 / 300, χ² = 0.00, p = 1.00. The split is fine.
- **Primary result:** treatment − control = **+1.7 pp** (95% CI **−5.1 to +8.5 pp**), z = 0.48, **p = 0.63**. Not significant.
- **Guardrail:** abandonment was 16.2% in treatment vs 15.5% in control (+0.7 pp, within the 3 pp limit).
- **Secondary (descriptive only):** lessons completed per user in the first 14 days: 5.36 in treatment vs 6.21 in control; XP per completion: 9.2 vs 13.5.

**Decision, per the rule fixed in advance:** not significant, so **no change; keep partial credit.**

**What we learn, honestly:**

1. **The planning assumption was wrong.** I assumed a 40% control return rate; the observed rate was 75.7%. At that baseline the minimum detectable effect with 300 per arm is about 10.4 pp.
2. **We know the true answer here, because the data is simulated.** A separate 20,000-learner run of the same simulator ([`ground_truth.json`](../../analysis/data/ground_truth.json)) puts the true effect at **−1.93 pp** (95% CI −3.09 to −0.77): all-or-nothing *does* hurt return, slightly. This test's power to detect an effect that size was about 9%, and its point estimate even has the wrong sign. The true effect is inside its CI, so the CI is honest; the test just has nowhere near enough data.
3. **Detecting a 2 pp effect at this baseline needs about 7,960 users per arm** (α = 0.05, power 0.8). A real test would need either that much traffic or a more sensitive metric. The secondary metric (completions per user) moved in the expected direction and could be pre-registered as the primary next time, with a variance-reduction method such as CUPED.
