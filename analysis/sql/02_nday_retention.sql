-- N-day retention: start = Signed Up, return = Lesson Completed on calendar
-- day N after the signup day (UTC). A user counts in the denominator for day N
-- only if day N has been observed (signup_date + N <= end of data).
WITH active AS (
    SELECT DISTINCT e.user_id, DATE_DIFF('day', u.signup_date, e.event_date) AS day_n
    FROM events e JOIN users u USING (user_id)
    WHERE e.event_type = 'Lesson Completed'
),
days AS (SELECT range AS day_n FROM range(0, {max_day} + 1))
SELECT d.day_n,
       COUNT(u.user_id)                                   AS eligible_users,
       COUNT(a.user_id)                                   AS retained_users,
       ROUND(COUNT(a.user_id) * 1.0 / COUNT(u.user_id), 4) AS retention
FROM days d
JOIN users u ON u.days_observed >= d.day_n
LEFT JOIN active a ON a.user_id = u.user_id AND a.day_n = d.day_n
GROUP BY d.day_n
ORDER BY d.day_n
