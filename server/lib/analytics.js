// Server-side product analytics: sends events to Amplitude's HTTP API v2.
//
// Design rules (see docs/analytics/tracking-plan.md):
//   * Off unless AMPLITUDE_API_KEY is set. No key -> every call is a no-op,
//     so local dev, CI and the test suite never send anything anywhere.
//   * Fire-and-forget: a slow or failing Amplitude request must never slow
//     down or fail a user's request. Errors are logged, never thrown.
//   * No PII: user_id is a pseudonymous id derived from the DB primary key,
//     and every event/user property goes through sanitizeProperties(), which
//     drops anything that looks like an email, username, password or token.
//   * Respects the user's choice: requests carrying the opt-out header the
//     frontend sends (or the browser's Global Privacy Control signal) are
//     never tracked.

const DEFAULT_ENDPOINT = 'https://api2.amplitude.com/2/httpapi';
const EU_ENDPOINT = 'https://api.eu.amplitude.com/2/httpapi';

// Property names that must never leave the server, whatever their value.
const BLOCKED_KEY = /(e-?mail|user_?name|password|passwd|token|secret|cookie|phone|address|ip_?addr|full_?name|first_?name|last_?name)/i;
const EMAIL_LIKE = /[^\s@]+@[^\s@]+\.[^\s@]+/;
const DEVICE_ID_SHAPE = /^[A-Za-z0-9._:-]{5,128}$/;

/** Pseudonymous, stable Amplitude user_id for a DB user id (Amplitude needs >= 5 chars). */
function toAmplitudeUserId(dbUserId) {
  return `ml_user_${dbUserId}`;
}

/** Returns a copy of props with PII-shaped keys and email-shaped values removed. */
function sanitizeProperties(props) {
  if (!props || typeof props !== 'object') return {};
  const out = {};
  for (const [key, value] of Object.entries(props)) {
    if (BLOCKED_KEY.test(key)) continue;
    if (typeof value === 'string' && EMAIL_LIKE.test(value)) continue;
    if (value === undefined) continue;
    out[key] = value;
  }
  return out;
}

/**
 * Reads tracking context from a request: consent, device id and session id
 * forwarded by the browser SDK so client- and server-side events stitch to
 * the same Amplitude device and session.
 * @param {import('express').Request} req
 */
function requestContext(req) {
  const consentHeader = String(req.get('x-analytics-consent') || '').toLowerCase();
  const gpc = req.get('sec-gpc') === '1';
  const deviceId = req.get('x-amplitude-device-id');
  const sessionId = Number(req.get('x-amplitude-session-id'));
  return {
    consent: consentHeader !== 'denied' && !gpc,
    deviceId: deviceId && DEVICE_ID_SHAPE.test(deviceId) ? deviceId : undefined,
    sessionId: Number.isFinite(sessionId) && sessionId > 0 ? sessionId : undefined,
    platform: 'Web',
  };
}

/**
 * Builds an Amplitude HTTP API v2 event object.
 * @param {{eventType: string, userId: number, props?: object, userProps?: object, ctx?: object, time?: number, insertId?: string}} e
 */
function buildEvent({ eventType, userId, props, userProps, ctx = {}, time, insertId }) {
  const event = {
    event_type: eventType,
    user_id: toAmplitudeUserId(userId),
    time: time ?? Date.now(),
    event_properties: sanitizeProperties(props),
    platform: ctx.platform || 'Web',
    library: 'microlearn-server/1.0',
  };
  if (ctx.deviceId) event.device_id = ctx.deviceId;
  if (ctx.sessionId) event.session_id = ctx.sessionId;
  if (insertId) event.insert_id = insertId;
  const cleanUserProps = sanitizeProperties(userProps);
  if (Object.keys(cleanUserProps).length) event.user_properties = { $set: cleanUserProps };
  return event;
}

/**
 * @param {{apiKey?: string, serverZone?: 'US'|'EU', endpoint?: string, fetchImpl?: typeof fetch, logger?: Console}} [opts]
 */
function createAnalytics(opts = {}) {
  const apiKey = opts.apiKey ?? process.env.AMPLITUDE_API_KEY;
  const serverZone = (opts.serverZone ?? process.env.AMPLITUDE_SERVER_ZONE ?? 'US').toUpperCase();
  const endpoint = opts.endpoint ?? (serverZone === 'EU' ? EU_ENDPOINT : DEFAULT_ENDPOINT);
  const fetchImpl = opts.fetchImpl ?? globalThis.fetch;
  const logger = opts.logger ?? console;
  const enabled = Boolean(apiKey) && typeof fetchImpl === 'function';

  /**
   * Sends events. Returns a promise that always resolves (to true on a 2xx),
   * so callers may await it in tests but never need to in request handlers.
   * @param {object[]} events - built with buildEvent()
   * @param {{consent?: boolean}} [ctx]
   */
  async function send(events, ctx = {}) {
    if (!enabled || ctx.consent === false || !events.length) return false;
    try {
      const res = await fetchImpl(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: '*/*' },
        body: JSON.stringify({ api_key: apiKey, events }),
      });
      if (!res.ok) {
        logger.warn(`[analytics] Amplitude responded ${res.status}`);
        return false;
      }
      return true;
    } catch (err) {
      logger.warn(`[analytics] send failed: ${err.message}`);
      return false;
    }
  }

  return {
    enabled,
    serverZone,
    /** Public, browser-safe config (Amplitude browser keys are public by design). */
    publicConfig() {
      return enabled ? { enabled: true, apiKey, serverZone } : { enabled: false };
    },
    send,
  };
}

/** Test double: records what would have been sent, respecting consent like the real one. */
function createRecordingAnalytics() {
  const sent = [];
  return {
    enabled: true,
    serverZone: 'US',
    sent,
    publicConfig() {
      return { enabled: true, apiKey: 'test-key', serverZone: 'US' };
    },
    async send(events, ctx = {}) {
      if (ctx.consent === false || !events.length) return false;
      sent.push(...events);
      return true;
    },
  };
}

module.exports = {
  createAnalytics,
  createRecordingAnalytics,
  buildEvent,
  sanitizeProperties,
  requestContext,
  toAmplitudeUserId,
  DEFAULT_ENDPOINT,
  EU_ENDPOINT,
};
