-- Which lessons cause drop-off: abandonment rate per lesson (Lesson Abandoned /
-- Lesson Started), mean score, and how often a lesson was a learner's LAST
-- lesson event ever (among users with >= 14 observed days and no activity in
-- the final 7 days of data, i.e. "churned").
WITH starts AS (
    SELECT lesson_id, ANY_VALUE(lesson_difficulty) AS difficulty,
           COUNT(*) FILTER (WHERE event_type = 'Lesson Started')   AS started,
           COUNT(*) FILTER (WHERE event_type = 'Lesson Abandoned') AS abandoned,
           COUNT(*) FILTER (WHERE event_type = 'Lesson Completed') AS completed,
           AVG(score) FILTER (WHERE event_type = 'Lesson Completed') AS mean_score
    FROM events WHERE lesson_id IS NOT NULL
    GROUP BY lesson_id
),
last_lesson AS (
    SELECT e.user_id, ARG_MAX(e.lesson_id, e.event_ts) AS last_lesson_id, MAX(e.event_date) AS last_date
    FROM events e WHERE e.lesson_id IS NOT NULL GROUP BY e.user_id
),
churned AS (
    SELECT l.last_lesson_id AS lesson_id, COUNT(*) AS churned_after
    FROM last_lesson l JOIN users u USING (user_id)
    WHERE u.days_observed >= 14 AND l.last_date <= DATE '{end}' - INTERVAL 7 DAY
    GROUP BY l.last_lesson_id
)
SELECT s.lesson_id, s.difficulty, s.started, s.abandoned, s.completed,
       ROUND(s.abandoned * 1.0 / s.started, 4) AS abandon_rate,
       ROUND(s.mean_score, 2)                  AS mean_score,
       COALESCE(c.churned_after, 0)            AS churned_after
FROM starts s LEFT JOIN churned c USING (lesson_id)
ORDER BY s.lesson_id
