-- Loads the SIMULATED event log into a typed `events` view (DuckDB).
-- {csv} is replaced with the CSV path by analysis/metrics.py.
CREATE OR REPLACE VIEW events AS
SELECT
    user_id, device_id, session_id, event_type, data_source,
    CAST(event_time AS TIMESTAMP)              AS event_ts,
    CAST(CAST(event_time AS TIMESTAMP) AS DATE) AS event_date,
    CAST(signup_week AS DATE)                  AS signup_week,
    exp_xp_rule, sim_difficulty_variant,
    TRY_CAST(lesson_id AS INTEGER)             AS lesson_id,
    lesson_category, lesson_difficulty,
    TRY_CAST(lesson_xp_reward AS INTEGER)      AS lesson_xp_reward,
    TRY_CAST(question_id AS INTEGER)           AS question_id,
    TRY_CAST(correct AS BOOLEAN)               AS correct,
    TRY_CAST(time_to_answer_ms AS INTEGER)     AS time_to_answer_ms,
    TRY_CAST(score AS INTEGER)                 AS score,
    TRY_CAST(xp_earned AS INTEGER)             AS xp_earned,
    TRY_CAST(is_first_completion AS BOOLEAN)   AS is_first_completion,
    TRY_CAST(streak_length AS INTEGER)         AS streak_length,
    TRY_CAST(questions_answered AS INTEGER)    AS questions_answered
FROM read_csv('{csv}', header = true, all_varchar = true);

-- One row per user: signup time/day and observation horizon.
CREATE OR REPLACE VIEW users AS
SELECT
    user_id,
    MIN(event_ts)   AS signup_ts,
    MIN(event_date) AS signup_date,
    ANY_VALUE(signup_week) AS signup_week,
    ANY_VALUE(exp_xp_rule) AS exp_xp_rule,
    ANY_VALUE(sim_difficulty_variant) AS sim_difficulty_variant,
    DATE_DIFF('day', MIN(event_date), DATE '{end}') AS days_observed
FROM events
WHERE event_type = 'Signed Up'
GROUP BY user_id;
