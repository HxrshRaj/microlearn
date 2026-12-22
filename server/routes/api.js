const express = require('express');
const { scoreQuiz, computeXp } = require('../lib/scoring');
const { todayISO, applyActivity, classifyStreakChange } = require('../lib/streak');
const { buildEvent, requestContext } = require('../lib/analytics');
const { assignXpRule } = require('../lib/experiments');

const MAX_ANSWER_MS = 30 * 60 * 1000;

// Client-reported per-question answer times ({questionId: ms}). Untrusted
// input: keep only finite, non-negative numbers, capped at 30 minutes.
function parseTimings(raw) {
  const out = {};
  if (!raw || typeof raw !== 'object') return out;
  for (const [qid, ms] of Object.entries(raw)) {
    const n = Number(ms);
    if (Number.isFinite(n) && n >= 0) out[qid] = Math.min(Math.round(n), MAX_ANSWER_MS);
  }
  return out;
}

// The `questions.options` column is jsonb. The real `pg` driver parses jsonb
// columns into JS values automatically, but not every Postgres-compatible
// engine does the same (the in-memory one used in tests hands back the raw
// JSON text) — parse defensively here so this route behaves identically
// everywhere rather than depending on driver behavior.
function parseOptions(value) {
  return typeof value === 'string' ? JSON.parse(value) : value;
}

const noopAnalytics = { send: async () => false };

/**
 * @param {import('knex').Knex} knex
 * @param {{analytics?: {send: Function}}} [options]
 */
module.exports = function createApiRouter(knex, { analytics = noopAnalytics } = {}) {
  const router = express.Router();

  // GET /api/categories — distinct lesson categories, for dashboard filtering
  router.get('/categories', async (req, res) => {
    const rows = await knex('lessons').distinct('category').orderBy('category');
    res.json(rows.map((r) => r.category));
  });

  // GET /api/lessons — list all lessons, with per-user completion status
  router.get('/lessons', async (req, res) => {
    const { category } = req.query;

    let query = knex('lessons').select('id', 'title', 'category', 'summary', 'xp_reward').orderBy('sort_order');
    if (category) query = query.where({ category });
    const lessons = await query;

    const completedIds = new Set(
      (await knex('progress').where({ user_id: req.user.id }).distinct('lesson_id')).map((r) => r.lesson_id),
    );

    res.json(lessons.map((l) => ({ ...l, completed: completedIds.has(l.id) })));
  });

  // GET /api/lessons/:id — a single lesson with its questions (no answers leaked)
  router.get('/lessons/:id', async (req, res) => {
    const lesson = await knex('lessons').where({ id: req.params.id }).first();
    if (!lesson) return res.status(404).json({ error: 'Lesson not found.' });

    const questions = await knex('questions')
      .where({ lesson_id: lesson.id })
      .orderBy('sort_order')
      .select('id', 'prompt', 'options');

    res.json({ ...lesson, questions: questions.map((q) => ({ ...q, options: parseOptions(q.options) })) });
  });

  // POST /api/lessons/:id/submit — { answers: { questionId: selectedIndex } }
  router.post('/lessons/:id/submit', async (req, res) => {
    const lesson = await knex('lessons').where({ id: req.params.id }).first();
    if (!lesson) return res.status(404).json({ error: 'Lesson not found.' });

    const questions = await knex('questions').where({ lesson_id: lesson.id }).select('id', 'correct_index');
    const answers = req.body.answers || {};

    const { score, results, correct, total } = scoreQuiz(questions, answers);
    const userId = req.user.id;
    const { rule: xpRule, experimentActive } = assignXpRule(userId);
    const xpEarned = computeXp(score, lesson.xp_reward, xpRule);
    let analyticsFacts = null;

    const stats = await knex.transaction(async (trx) => {
      const [{ count: priorAttempts }] = await trx('progress')
        .where({ user_id: userId, lesson_id: lesson.id })
        .count('id as count');
      const [{ count: priorLessons }] = await trx('progress')
        .where({ user_id: userId })
        .countDistinct('lesson_id as count');

      await trx('progress').insert({
        user_id: userId,
        lesson_id: lesson.id,
        score,
        xp_earned: xpEarned,
      });

      // Row is guaranteed to exist — created at signup — but lock it for
      // update so two concurrent submits from the same user can't race on
      // the streak calculation.
      const current = await trx('user_stats').where({ user_id: userId }).forUpdate().first();

      const before = {
        currentStreak: current.current_streak,
        longestStreak: current.longest_streak,
        lastActivityDate: current.last_activity_date,
      };
      const today = todayISO();
      const updated = applyActivity(before, today);
      analyticsFacts = {
        streak: classifyStreakChange(before, updated, today),
        attemptNumber: Number(priorAttempts) + 1,
        lessonsCompleted: Number(priorLessons) + (Number(priorAttempts) === 0 ? 1 : 0),
      };

      // Coerce: some drivers (and pg-mem, used in tests) hand back integer
      // columns as strings, and `string + number` silently concatenates
      // instead of adding.
      const totalXp = Number(current.total_xp) + xpEarned;

      await trx('user_stats').where({ user_id: userId }).update({
        total_xp: totalXp,
        current_streak: updated.currentStreak,
        longest_streak: updated.longestStreak,
        last_activity_date: updated.lastActivityDate,
        updated_at: trx.fn.now(),
      });

      return {
        total_xp: totalXp,
        current_streak: updated.currentStreak,
        longest_streak: updated.longestStreak,
      };
    });

    res.json({ score, xpEarned, results, stats });

    // Analytics after the response: never on the user's critical path.
    const ctx = requestContext(req);
    const timings = parseTimings(req.body.timings);
    const now = Date.now();
    const lessonProps = {
      lesson_id: lesson.id,
      lesson_category: lesson.category,
      lesson_xp_reward: lesson.xp_reward,
    };
    const events = results.map((r, i) =>
      buildEvent({
        eventType: 'Question Answered',
        userId,
        ctx,
        time: now,
        props: {
          ...lessonProps,
          question_id: r.questionId,
          question_position: i + 1,
          correct: r.correct,
          answered: answers[r.questionId] !== undefined,
          time_to_answer_ms: timings[r.questionId] ?? null,
        },
      }),
    );
    events.push(
      buildEvent({
        eventType: 'Lesson Completed',
        userId,
        ctx,
        time: now + 1,
        props: {
          ...lessonProps,
          score,
          xp_earned: xpEarned,
          questions_correct: correct,
          questions_total: total,
          attempt_number: analyticsFacts.attemptNumber,
          is_first_completion: analyticsFacts.attemptNumber === 1,
          xp_rule: xpRule,
          exp_xp_rule_active: experimentActive,
        },
        userProps: {
          total_xp: stats.total_xp,
          current_streak: stats.current_streak,
          longest_streak: stats.longest_streak,
          lessons_completed: analyticsFacts.lessonsCompleted,
        },
      }),
    );
    const { streak } = analyticsFacts;
    if (streak.kind === 'broken') {
      events.push(
        buildEvent({
          eventType: 'Streak Broken',
          userId,
          ctx,
          time: now + 2,
          props: { previous_streak_length: streak.previousStreak, days_inactive: streak.daysInactive },
        }),
      );
    }
    if (streak.kind === 'extended' || streak.kind === 'broken') {
      events.push(
        buildEvent({
          eventType: 'Streak Extended',
          userId,
          ctx,
          time: now + 3,
          props: { streak_length: stats.current_streak, is_new_record: stats.current_streak === stats.longest_streak },
        }),
      );
    }
    analytics.send(events, ctx);
  });

  // GET /api/stats — dashboard summary for the logged-in user
  router.get('/stats', async (req, res) => {
    const userId = req.user.id;
    const stats = await knex('user_stats').where({ user_id: userId }).first();
    const [{ count: lessonsCompleted }] = await knex('progress')
      .where({ user_id: userId })
      .countDistinct('lesson_id as count');
    const [{ count: totalLessons }] = await knex('lessons').count('id as count');

    res.json({
      total_xp: Number(stats.total_xp),
      current_streak: Number(stats.current_streak),
      longest_streak: Number(stats.longest_streak),
      last_activity_date: stats.last_activity_date,
      lessonsCompleted: Number(lessonsCompleted),
      totalLessons: Number(totalLessons),
    });
  });

  // GET /api/history — every past attempt for the logged-in user, newest first.
  // Optional ?lessonId= to scope to one lesson (score-over-time for that lesson).
  router.get('/history', async (req, res) => {
    const userId = req.user.id;
    let query = knex('progress')
      .join('lessons', 'lessons.id', 'progress.lesson_id')
      .where('progress.user_id', userId)
      .select(
        'progress.id',
        'progress.lesson_id',
        'lessons.title as lesson_title',
        'lessons.category as lesson_category',
        'progress.score',
        'progress.xp_earned',
        'progress.completed_at',
      )
      .orderBy('progress.completed_at', 'desc');

    if (req.query.lessonId) {
      query = query.where('progress.lesson_id', req.query.lessonId);
    }

    res.json(await query);
  });

  // GET /api/profile — account info + lifetime stats for the logged-in user
  router.get('/profile', async (req, res) => {
    const userId = req.user.id;
    const stats = await knex('user_stats').where({ user_id: userId }).first();
    const [{ count: lessonsCompleted }] = await knex('progress')
      .where({ user_id: userId })
      .countDistinct('lesson_id as count');
    const [{ count: totalAttempts }] = await knex('progress').where({ user_id: userId }).count('id as count');

    res.json({
      username: req.user.username,
      email: req.user.email,
      joinDate: req.user.created_at,
      totalXp: Number(stats.total_xp),
      currentStreak: Number(stats.current_streak),
      longestStreak: Number(stats.longest_streak),
      lessonsCompleted: Number(lessonsCompleted),
      totalAttempts: Number(totalAttempts),
    });
  });

  // GET /api/leaderboard — top users by XP, ranked (ties share a rank).
  // The aggregation/sort (the interesting part of this query) happens in
  // SQL; rank numbers are assigned in JS afterwards rather than via a SQL
  // window function (`RANK() OVER (...)`) so the same code path works
  // identically against every SQL engine this project touches, including
  // the in-memory one the test suite runs against — cheap to do here since
  // the result set is already capped at 20 rows.
  router.get('/leaderboard', async (req, res) => {
    const rows = await knex('user_stats')
      .join('users', 'users.id', 'user_stats.user_id')
      .select('users.username', 'user_stats.total_xp', 'user_stats.longest_streak')
      .orderBy('user_stats.total_xp', 'desc')
      .orderBy('users.username', 'asc')
      .limit(20);

    let rank = 0;
    let lastXp = null;
    const leaderboard = rows.map((r, i) => {
      const totalXp = Number(r.total_xp);
      if (totalXp !== lastXp) {
        rank = i + 1;
        lastXp = totalXp;
      }
      return {
        rank,
        username: r.username,
        totalXp,
        longestStreak: Number(r.longest_streak),
        isYou: r.username === req.user.username,
      };
    });

    res.json(leaderboard);
  });

  return router;
};
