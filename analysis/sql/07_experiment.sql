-- XP-rule experiment (pre-registered in docs/analytics/experiment-xp-rule.md).
-- Primary: 7-day return rate = any Lesson Completed on calendar days 1..7
-- after signup, among users with >= 7 observed days.
WITH base AS (SELECT * FROM users WHERE days_observed >= 7),
ret AS (
    SELECT DISTINCT e.user_id
    FROM events e JOIN base b USING (user_id)
    WHERE e.event_type = 'Lesson Completed'
      AND DATE_DIFF('day', b.signup_date, e.event_date) BETWEEN 1 AND 7
)
SELECT b.exp_xp_rule,
       COUNT(*)                AS users,
       COUNT(r.user_id)        AS returned_d1_7,
       ROUND(COUNT(r.user_id) * 1.0 / COUNT(*), 4) AS return_rate
FROM base b LEFT JOIN ret r USING (user_id)
GROUP BY b.exp_xp_rule
ORDER BY b.exp_xp_rule DESC
