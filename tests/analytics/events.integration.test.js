// End-to-end: drive the real Express app (pg-mem DB, real migrations + seed)
// and assert which analytics events it emits, with which properties. The
// Amplitude transport is replaced by a recording double, so nothing is sent.
const request = require('supertest');
const { buildTestApp } = require('../integration/setup');
const { createRecordingAnalytics } = require('../../server/lib/analytics');
const { assignXpRule } = require('../../server/lib/experiments');

const PII = /@example\.com|alice|bob|carol|dave|erin|frank|password1/i;

async function signup(app, username, headers = {}) {
  const agent = request.agent(app);
  const res = await agent
    .post('/api/auth/signup')
    .set(headers)
    .send({ username, email: `${username}@example.com`, password: 'password1' });
  return { agent, user: res.body.user };
}

async function answersFor(knex, lessonId, { correctCount }) {
  const questions = await knex('questions').where({ lesson_id: lessonId }).orderBy('sort_order');
  const answers = {};
  questions.forEach((q, i) => { answers[q.id] = i < correctCount ? q.correct_index : (q.correct_index + 1) % 4; });
  return { questions, answers };
}

const ofType = (events, type) => events.filter((e) => e.event_type === type);

describe('analytics events emitted by the app', () => {
  let app;
  let knex;
  let analytics;
  const savedEnv = process.env.XP_RULE_EXPERIMENT;

  beforeEach(async () => {
    analytics = createRecordingAnalytics();
    ({ app, knex } = await buildTestApp({ analytics }));
  });

  afterEach(async () => {
    await knex.destroy();
    if (savedEnv === undefined) delete process.env.XP_RULE_EXPERIMENT;
    else process.env.XP_RULE_EXPERIMENT = savedEnv;
  });

  test('GET /api/analytics/config is public and exposes only enabled/key/zone', async () => {
    const res = await request(app).get('/api/analytics/config');
    expect(res.status).toBe(200);
    expect(Object.keys(res.body).sort()).toEqual(['apiKey', 'enabled', 'serverZone']);
  });

  test('signup -> one "Signed Up" with pseudonymous id, user properties, and no PII', async () => {
    const { user } = await signup(app, 'alice', { 'X-Amplitude-Device-Id': 'device-a1b2c3' });
    const [ev] = ofType(analytics.sent, 'Signed Up');
    expect(analytics.sent).toHaveLength(1);
    expect(ev.user_id).toBe(`ml_user_${user.id}`);
    expect(ev.device_id).toBe('device-a1b2c3');
    expect(ev.event_properties).toEqual({ signup_method: 'email' });
    expect(ev.user_properties.$set).toMatchObject({ exp_xp_rule: 'partial_credit', exp_xp_rule_active: false });
    expect(ev.user_properties.$set.signup_date).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    expect(JSON.stringify(analytics.sent)).not.toMatch(PII);
  });

  test('login -> "Logged In"', async () => {
    await signup(app, 'bob');
    analytics.sent.length = 0;
    await request(app).post('/api/auth/login').send({ email: 'bob@example.com', password: 'password1' });
    expect(analytics.sent.map((e) => e.event_type)).toEqual(['Logged In']);
  });

  test('a failed login emits nothing', async () => {
    await signup(app, 'bob');
    analytics.sent.length = 0;
    await request(app).post('/api/auth/login').send({ email: 'bob@example.com', password: 'wrong-pass1' });
    expect(analytics.sent).toHaveLength(0);
  });

  test('quiz submit -> Question Answered per question, Lesson Completed, Streak Extended', async () => {
    const { agent, user } = await signup(app, 'carol');
    const lessonId = (await agent.get('/api/lessons')).body[0].id;
    const lesson = await knex('lessons').where({ id: lessonId }).first();
    const { questions, answers } = await answersFor(knex, lessonId, { correctCount: 1 });
    const timings = { [questions[0].id]: 4200, [questions[1].id]: 'junk' };
    analytics.sent.length = 0;

    const res = await agent.post(`/api/lessons/${lessonId}/submit`).send({ answers, timings });

    expect(analytics.sent.map((e) => e.event_type)).toEqual([
      'Question Answered', 'Question Answered', 'Lesson Completed', 'Streak Extended',
    ]);
    const [q1, q2] = ofType(analytics.sent, 'Question Answered');
    expect(q1.event_properties).toMatchObject({
      lesson_id: lessonId, question_id: questions[0].id, question_position: 1, correct: true, time_to_answer_ms: 4200,
    });
    // Non-numeric client timing is discarded, not forwarded.
    expect(q2.event_properties).toMatchObject({ question_position: 2, correct: false, time_to_answer_ms: null });

    const [done] = ofType(analytics.sent, 'Lesson Completed');
    expect(done.user_id).toBe(`ml_user_${user.id}`);
    expect(done.event_properties).toMatchObject({
      lesson_id: lessonId,
      lesson_category: lesson.category,
      score: 50,
      xp_earned: res.body.xpEarned,
      questions_correct: 1,
      questions_total: 2,
      attempt_number: 1,
      is_first_completion: true,
      xp_rule: 'partial_credit',
    });
    expect(done.user_properties.$set).toMatchObject({ total_xp: res.body.stats.total_xp, current_streak: 1, lessons_completed: 1 });

    const [streak] = ofType(analytics.sent, 'Streak Extended');
    expect(streak.event_properties).toEqual({ streak_length: 1, is_new_record: true });
    expect(JSON.stringify(analytics.sent)).not.toMatch(PII);
  });

  test('a second attempt the same day: attempt_number 2, no streak event', async () => {
    const { agent } = await signup(app, 'dave');
    const lessonId = (await agent.get('/api/lessons')).body[0].id;
    const { answers } = await answersFor(knex, lessonId, { correctCount: 2 });
    await agent.post(`/api/lessons/${lessonId}/submit`).send({ answers });
    analytics.sent.length = 0;
    await agent.post(`/api/lessons/${lessonId}/submit`).send({ answers });
    const [done] = ofType(analytics.sent, 'Lesson Completed');
    expect(done.event_properties).toMatchObject({ attempt_number: 2, is_first_completion: false, score: 100 });
    expect(ofType(analytics.sent, 'Streak Extended')).toHaveLength(0);
    expect(ofType(analytics.sent, 'Streak Broken')).toHaveLength(0);
  });

  test('returning after a multi-day gap -> Streak Broken (with previous length) then Streak Extended(1)', async () => {
    const { agent, user } = await signup(app, 'erin');
    const fourDaysAgo = new Date(Date.now() - 4 * 86400000).toISOString().slice(0, 10);
    await knex('user_stats').where({ user_id: user.id }).update({
      current_streak: 4, longest_streak: 6, last_activity_date: fourDaysAgo,
    });
    const lessonId = (await agent.get('/api/lessons')).body[0].id;
    const { answers } = await answersFor(knex, lessonId, { correctCount: 2 });
    analytics.sent.length = 0;
    await agent.post(`/api/lessons/${lessonId}/submit`).send({ answers });

    const [broken] = ofType(analytics.sent, 'Streak Broken');
    expect(broken.event_properties).toEqual({ previous_streak_length: 4, days_inactive: 4 });
    const [extended] = ofType(analytics.sent, 'Streak Extended');
    expect(extended.event_properties).toEqual({ streak_length: 1, is_new_record: false });
  });

  test('opt-out header -> the app works normally and nothing is tracked', async () => {
    const { agent } = await signup(app, 'frank', { 'X-Analytics-Consent': 'denied' });
    const lessonId = (await agent.get('/api/lessons')).body[0].id;
    const { answers } = await answersFor(knex, lessonId, { correctCount: 2 });
    const res = await agent.post(`/api/lessons/${lessonId}/submit`).set('X-Analytics-Consent', 'denied').send({ answers });
    expect(res.status).toBe(200);
    expect(res.body.score).toBe(100);
    expect(analytics.sent).toHaveLength(0);
  });

  test('Global Privacy Control header -> nothing is tracked', async () => {
    await signup(app, 'gpcuser', { 'Sec-GPC': '1' });
    expect(analytics.sent).toHaveLength(0);
  });

  test('with the experiment switched on, XP follows the assigned rule and is reported', async () => {
    process.env.XP_RULE_EXPERIMENT = 'on';
    const { agent, user } = await signup(app, 'expuser');
    const { rule } = assignXpRule(user.id, process.env);
    const lessonId = (await agent.get('/api/lessons')).body[0].id;
    const lesson = await knex('lessons').where({ id: lessonId }).first();
    const { answers } = await answersFor(knex, lessonId, { correctCount: 1 });
    const res = await agent.post(`/api/lessons/${lessonId}/submit`).send({ answers });

    const expectedXp = rule === 'all_or_nothing' ? 0 : Math.round(0.5 * lesson.xp_reward);
    expect(res.body.xpEarned).toBe(expectedXp);
    const [done] = ofType(analytics.sent, 'Lesson Completed');
    expect(done.event_properties).toMatchObject({ xp_rule: rule, exp_xp_rule_active: true, xp_earned: expectedXp });
    expect(ofType(analytics.sent, 'Signed Up')[0].user_properties.$set.exp_xp_rule).toBe(rule);
  });
});
