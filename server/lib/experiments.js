// Deterministic A/B assignment for the XP-rule experiment
// (pre-registration: docs/analytics/experiment-xp-rule.md).
//
// The experiment is OFF by default: with XP_RULE_EXPERIMENT unset every user
// gets the existing behaviour (partial credit), so turning analytics on does
// not change what real learners experience. Assignment is a pure function of
// (experiment key, user id), so a user always lands in the same arm, on any
// server instance, without storing anything.

const XP_RULE_EXPERIMENT_KEY = 'xp_rule_v1';
const XP_RULES = Object.freeze({ PARTIAL: 'partial_credit', ALL_OR_NOTHING: 'all_or_nothing' });

/** 32-bit FNV-1a hash -> integer in [0, 2^32). */
function fnv1a(str) {
  let h = 0x811c9dc5;
  for (let i = 0; i < str.length; i += 1) {
    h ^= str.charCodeAt(i);
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return h >>> 0;
}

/** Bucket in [0, 100) for a user in an experiment. */
function bucket(experimentKey, userId) {
  return fnv1a(`${experimentKey}:${userId}`) % 100;
}

function isXpExperimentActive(env = process.env) {
  return String(env.XP_RULE_EXPERIMENT || '').toLowerCase() === 'on';
}

/**
 * @returns {{rule: string, experimentActive: boolean}}
 */
function assignXpRule(userId, env = process.env) {
  if (!isXpExperimentActive(env)) return { rule: XP_RULES.PARTIAL, experimentActive: false };
  const rule = bucket(XP_RULE_EXPERIMENT_KEY, userId) < 50 ? XP_RULES.PARTIAL : XP_RULES.ALL_OR_NOTHING;
  return { rule, experimentActive: true };
}

module.exports = { XP_RULE_EXPERIMENT_KEY, XP_RULES, fnv1a, bucket, isXpExperimentActive, assignXpRule };
