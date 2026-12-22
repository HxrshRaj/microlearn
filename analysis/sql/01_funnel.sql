-- Funnel: Signed Up -> Lesson Started -> First Lesson Completed -> 3-day Streak.
-- Ordered steps, 14-day conversion window from signup, unique users.
-- Only users with a full 14-day window observed (Amplitude: date range
-- 2026-10-19..2026-12-06, conversion window 14 days, "this order").
WITH base AS (
    SELECT * FROM users WHERE days_observed >= 14
),
s2 AS (
    SELECT b.user_id, MIN(e.event_ts) AS t2
    FROM base b JOIN events e USING (user_id)
    WHERE e.event_type = 'Lesson Started'
      AND e.event_ts >= b.signup_ts AND e.event_ts <= b.signup_ts + INTERVAL 14 DAY
    GROUP BY b.user_id
),
s3 AS (
    SELECT s2.user_id, MIN(e.event_ts) AS t3
    FROM s2 JOIN base b USING (user_id) JOIN events e USING (user_id)
    WHERE e.event_type = 'Lesson Completed' AND e.is_first_completion
      AND e.event_ts >= s2.t2 AND e.event_ts <= b.signup_ts + INTERVAL 14 DAY
    GROUP BY s2.user_id
),
s4 AS (
    SELECT s3.user_id, MIN(e.event_ts) AS t4
    FROM s3 JOIN base b USING (user_id) JOIN events e USING (user_id)
    WHERE e.event_type = 'Streak Extended' AND e.streak_length >= 3
      AND e.event_ts >= s3.t3 AND e.event_ts <= b.signup_ts + INTERVAL 14 DAY
    GROUP BY s3.user_id
),
per_user AS (
    SELECT b.user_id, b.signup_week,
           s2.user_id IS NOT NULL AS started,
           s3.user_id IS NOT NULL AS completed_first,
           s4.user_id IS NOT NULL AS streak3
    FROM base b
    LEFT JOIN s2 USING (user_id) LEFT JOIN s3 USING (user_id) LEFT JOIN s4 USING (user_id)
)
SELECT {group_cols}
       COUNT(*)                              AS signed_up,
       SUM(started::INT)                     AS lesson_started,
       SUM(completed_first::INT)             AS first_lesson_completed,
       SUM(streak3::INT)                     AS streak_3_day
FROM per_user
{group_by}
