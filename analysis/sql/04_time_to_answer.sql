-- Time-to-answer distribution (seconds) by lesson difficulty and correctness.
SELECT lesson_difficulty, correct,
       COUNT(*)                                                  AS answers,
       ROUND(QUANTILE_CONT(time_to_answer_ms, 0.25) / 1000.0, 2) AS p25_s,
       ROUND(QUANTILE_CONT(time_to_answer_ms, 0.50) / 1000.0, 2) AS median_s,
       ROUND(QUANTILE_CONT(time_to_answer_ms, 0.90) / 1000.0, 2) AS p90_s
FROM events
WHERE event_type = 'Question Answered' AND time_to_answer_ms IS NOT NULL
GROUP BY lesson_difficulty, correct
ORDER BY lesson_difficulty, correct
