# MicroLearn tracking plan (Amplitude)

Status: **implemented** in the Express + vanilla-JS edition (the one deployed to Render).
Code: [`server/lib/analytics.js`](../../server/lib/analytics.js) (server, HTTP API v2),
[`public/analytics.js`](../../public/analytics.js) (browser, Amplitude Browser SDK 2.55.2, vendored),
tests in [`tests/analytics/`](../../tests/analytics).

## Conventions

These follow Amplitude's naming guidance (consistent casing, object + past-tense verb, one name per action, no dynamic names):

| Thing | Convention | Example |
|---|---|---|
| Event name | `Object Verb-ed`, Title Case, past tense | `Lesson Completed` |
| Property name | `snake_case` | `time_to_answer_ms` |
| Units | in the name | `_ms`, `_length`, `days_` |
| Booleans | `is_` / plain adjective, real JSON booleans | `is_first_completion`, `correct` |
| Experiment user property | `exp_<experiment>` | `exp_xp_rule` |

Rules:

- **No PII, ever.** No email, username, password, IP or free text in any event or user property. `user_id` is pseudonymous (`ml_user_<db id>`), and both the server and browser wrappers strip PII-shaped keys and email-shaped values before sending (tested). The SDK runs with `autocapture: false` and `trackingOptions.ipAddress: false`.
- **One identity across client and server.** The browser SDK owns `device_id` and `session_id`; every API request forwards them (`X-Amplitude-Device-Id`, `X-Amplitude-Session-Id`), and server events reuse them. Both sides use the same `user_id`.
- **Consent.** Opt-out model that honours privacy signals: on by default, **off** if the browser sends Global Privacy Control (`Sec-GPC: 1` / `navigator.globalPrivacyControl`) or Do-Not-Track; the learner can switch it on/off on the Profile page (stored in `localStorage.ml_analytics_consent`). When off, the SDK script isn't even downloaded and every API request carries `X-Analytics-Consent: denied`, which makes the server skip its events too.
- **Off without a key.** No `AMPLITUDE_API_KEY` means nothing is sent anywhere (local dev, CI, tests).
- **Server-side for anything that changes state.** Completions, XP and streaks are only known for certain on the server, so they are sent from there and ad blockers can't drop them. Pure UI interactions are sent from the browser.

## Events

| Event | Source | Fires when | Event properties |
|---|---|---|---|
| `Signed Up` | server | account created (201 from `POST /api/auth/signup`) | `signup_method` (`"email"`) |
| `Logged In` | server | successful `POST /api/auth/login` (not on failed attempts) | `login_method` (`"email"`) |
| `Lesson Started` | browser | a lesson's quiz is opened | `lesson_id`, `lesson_category`, `lesson_xp_reward`, `question_count`, `is_retry` |
| `Lesson Abandoned` | browser | learner leaves a quiz with "Back" without submitting | `lesson_id`, `lesson_category`, `questions_answered`, `question_count`, `seconds_in_lesson` |
| `Question Answered` | server | once per question, on quiz submit | `lesson_id`, `lesson_category`, `lesson_xp_reward`, `question_id`, `question_position`, `correct` (bool), `answered` (bool), `time_to_answer_ms` (int or null) |
| `Lesson Completed` | server | quiz submitted and scored (every attempt, including retries and 0% scores) | `lesson_id`, `lesson_category`, `lesson_xp_reward`, `score` (0-100), `xp_earned`, `questions_correct`, `questions_total`, `attempt_number`, `is_first_completion`, `xp_rule`, `exp_xp_rule_active` |
| `Streak Extended` | server | the day's first completion grows the streak, or starts a new one at 1 | `streak_length`, `is_new_record` |
| `Streak Broken` | server | the learner returns after more than one idle day with a running streak (fires just before the new `Streak Extended` at 1) | `previous_streak_length`, `days_inactive` |
| `Leaderboard Viewed` | browser | leaderboard loaded | `entries_shown`, `viewer_rank` (int or null), `viewer_on_board` |

`time_to_answer_ms`: all of a lesson's questions are on screen at once, so this is the time from opening the lesson (for the first pick) or from the previous first-pick (for later ones) to the **first** time the learner picks an option for that question. The client sends it with the submit, and the server keeps only finite values ≥ 0, capped at 30 minutes; anything else becomes `null`.

`Streak Broken` limitation: the server has no scheduled job, so a broken streak is only *observed* when the learner comes back. Learners who never return produce no `Streak Broken`; use retention charts for them, not this event.

## User properties (`$set` on the events above)

| Property | Set on | Meaning |
|---|---|---|
| `signup_date` | `Signed Up` | `YYYY-MM-DD`; use for signup-week cohorts |
| `exp_xp_rule` | `Signed Up` | `partial_credit` / `all_or_nothing` arm |
| `exp_xp_rule_active` | `Signed Up` | whether the experiment flag was on |
| `total_xp`, `current_streak`, `longest_streak` | `Signed Up` (0), `Lesson Completed` | latest values |
| `lessons_completed` | `Lesson Completed` | distinct lessons completed so far |

## Derived definitions used in the analyses

| Name | Definition (Amplitude and SQL agree on this) |
|---|---|
| Activated | has `Lesson Completed` with `is_first_completion = true` |
| 3-day streak | has `Streak Extended` with `streak_length >= 3` |
| Active on day N | any `Lesson Completed` on calendar day N after signup (day 0 = signup day, UTC) |
| Power user | top segment, see [`analysis/sql/06_power_users.sql`](../../analysis/sql/06_power_users.sql) |

## Experiment flag

`XP_RULE_EXPERIMENT=on` turns on the XP-rule A/B test ([pre-registration](experiment-xp-rule.md)). It is **off by default**, so production keeps today's partial-credit XP. Assignment is a deterministic hash of the user id (`server/lib/experiments.js`), 50/50.

## Environment variables

| Var | Default | Purpose |
|---|---|---|
| `AMPLITUDE_API_KEY` | unset (off) | project API key; never commit it |
| `AMPLITUDE_SERVER_ZONE` | `US` | `EU` for an EU-residency project |
| `XP_RULE_EXPERIMENT` | unset (off) | `on` to run the XP-rule experiment |
