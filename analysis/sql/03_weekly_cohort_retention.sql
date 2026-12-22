-- Weekly cohort retention: cohort = signup week (Monday); week k retained =
-- any Lesson Completed on days [7k, 7k+6] after signup. A user is counted for
-- week k only if that whole week has been observed (days_observed >= 7k + 6).
WITH active AS (
    SELECT DISTINCT e.user_id,
           DATE_DIFF('day', u.signup_date, e.event_date) // 7 AS week_k
    FROM events e JOIN users u USING (user_id)
    WHERE e.event_type = 'Lesson Completed'
),
weeks AS (SELECT range AS week_k FROM range(0, {max_week} + 1))
SELECT u.signup_week, w.week_k,
       COUNT(u.user_id) AS eligible_users,
       COUNT(a.user_id) AS retained_users,
       ROUND(COUNT(a.user_id) * 1.0 / COUNT(u.user_id), 4) AS retention
FROM weeks w
JOIN users u ON u.days_observed >= 7 * w.week_k + 6
LEFT JOIN active a ON a.user_id = u.user_id AND a.week_k = w.week_k
GROUP BY u.signup_week, w.week_k
ORDER BY u.signup_week, w.week_k
