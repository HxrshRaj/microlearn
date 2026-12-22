-- Secondary + guardrail metrics per arm (descriptive only, per pre-registration).
WITH base14 AS (SELECT * FROM users WHERE days_observed >= 14),
lc AS (
    SELECT b.user_id, COUNT(e.user_id) AS completions_14d
    FROM base14 b LEFT JOIN events e
      ON e.user_id = b.user_id AND e.event_type = 'Lesson Completed'
     AND DATE_DIFF('day', b.signup_date, e.event_date) BETWEEN 0 AND 13
    GROUP BY b.user_id
),
per_arm_lc AS (
    SELECT b.exp_xp_rule, AVG(lc.completions_14d) AS completions_per_user_14d, COUNT(*) AS users_14d
    FROM base14 b JOIN lc USING (user_id) GROUP BY b.exp_xp_rule
),
per_arm_events AS (
    SELECT exp_xp_rule,
           COUNT(*) FILTER (WHERE event_type = 'Lesson Abandoned') * 1.0
             / COUNT(*) FILTER (WHERE event_type = 'Lesson Started')            AS abandon_rate,
           AVG(CASE WHEN score = 100 THEN 1.0 ELSE 0.0 END)
             FILTER (WHERE event_type = 'Lesson Completed')                     AS perfect_share,
           AVG(xp_earned) FILTER (WHERE event_type = 'Lesson Completed')        AS xp_per_completion
    FROM events GROUP BY exp_xp_rule
)
SELECT a.exp_xp_rule, a.users_14d,
       ROUND(a.completions_per_user_14d, 4) AS completions_per_user_14d,
       ROUND(e.abandon_rate, 4)             AS abandon_rate,
       ROUND(e.perfect_share, 4)            AS perfect_share,
       ROUND(e.xp_per_completion, 4)        AS xp_per_completion
FROM per_arm_lc a JOIN per_arm_events e USING (exp_xp_rule)
ORDER BY a.exp_xp_rule DESC
