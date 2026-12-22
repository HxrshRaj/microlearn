const { assignXpRule, bucket, XP_RULE_EXPERIMENT_KEY, XP_RULES } = require('../../server/lib/experiments');
const { computeXp } = require('../../server/lib/scoring');
const { applyActivity, classifyStreakChange } = require('../../server/lib/streak');

describe('XP-rule experiment assignment', () => {
  test('off by default: everyone keeps the existing partial-credit behaviour', () => {
    for (let id = 1; id <= 50; id += 1) {
      expect(assignXpRule(id, {})).toEqual({ rule: XP_RULES.PARTIAL, experimentActive: false });
    }
  });

  test('deterministic: the same user always gets the same arm', () => {
    const env = { XP_RULE_EXPERIMENT: 'on' };
    for (let id = 1; id <= 50; id += 1) {
      expect(assignXpRule(id, env)).toEqual(assignXpRule(id, env));
    }
  });

  test('splits roughly 50/50 over 2,000 users', () => {
    const env = { XP_RULE_EXPERIMENT: 'on' };
    let treatment = 0;
    for (let id = 1; id <= 2000; id += 1) {
      if (assignXpRule(id, env).rule === XP_RULES.ALL_OR_NOTHING) treatment += 1;
    }
    // 2,000 fair coin flips: +/- 4 SD is roughly +/- 90.
    expect(Math.abs(treatment - 1000)).toBeLessThan(90);
  });

  test('buckets are in [0, 100)', () => {
    for (let id = 1; id <= 200; id += 1) {
      const b = bucket(XP_RULE_EXPERIMENT_KEY, id);
      expect(b).toBeGreaterThanOrEqual(0);
      expect(b).toBeLessThan(100);
    }
  });
});

describe('computeXp with an XP rule', () => {
  test('partial credit (default) is unchanged', () => {
    expect(computeXp(50, 20)).toBe(10);
    expect(computeXp(50, 20, 'partial_credit')).toBe(10);
  });

  test('all-or-nothing pays only on a perfect score', () => {
    expect(computeXp(100, 20, 'all_or_nothing')).toBe(20);
    expect(computeXp(50, 20, 'all_or_nothing')).toBe(0);
    expect(computeXp(0, 20, 'all_or_nothing')).toBe(0);
  });
});

describe('classifyStreakChange', () => {
  const run = (before, today) => classifyStreakChange(before, applyActivity(before, today), today);

  test('first ever activity extends (starts) a streak', () => {
    expect(run({ currentStreak: 0, longestStreak: 0, lastActivityDate: null }, '2026-01-10').kind).toBe('extended');
  });

  test('activity the next day extends', () => {
    expect(run({ currentStreak: 2, longestStreak: 2, lastActivityDate: '2026-01-09' }, '2026-01-10')).toMatchObject({
      kind: 'extended', previousStreak: 2, daysInactive: 1,
    });
  });

  test('same-day activity is unchanged', () => {
    expect(run({ currentStreak: 2, longestStreak: 2, lastActivityDate: '2026-01-10' }, '2026-01-10').kind).toBe('unchanged');
  });

  test('a gap of more than one day after a running streak is broken', () => {
    expect(run({ currentStreak: 4, longestStreak: 4, lastActivityDate: '2026-01-06' }, '2026-01-10')).toMatchObject({
      kind: 'broken', previousStreak: 4, daysInactive: 4,
    });
  });
});
