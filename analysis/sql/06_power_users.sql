-- Stickiness / power users: distinct active days (any Lesson Completed) in the
-- first 14 days after signup, for users with a full 14 days observed.
-- Power user = active on >= 7 of those 14 days.
WITH base AS (SELECT * FROM users WHERE days_observed >= 14),
act AS (
    SELECT b.user_id, COUNT(DISTINCT e.event_date) AS active_days,
           COUNT(*) AS completions
    FROM base b LEFT JOIN events e
      ON e.user_id = b.user_id AND e.event_type = 'Lesson Completed'
     AND DATE_DIFF('day', b.signup_date, e.event_date) BETWEEN 0 AND 13
    GROUP BY b.user_id
)
SELECT CASE WHEN active_days >= 7 THEN 'power (7+ days)'
            WHEN active_days >= 3 THEN 'regular (3-6 days)'
            WHEN active_days >= 1 THEN 'casual (1-2 days)'
            ELSE 'inactive (0 days)' END                      AS segment,
       COUNT(*)                                               AS users,
       SUM(CASE WHEN active_days = 0 THEN 0 ELSE completions END) AS completions
FROM act
GROUP BY segment
ORDER BY MIN(active_days) DESC
