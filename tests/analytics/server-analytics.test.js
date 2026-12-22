const {
  createAnalytics,
  buildEvent,
  sanitizeProperties,
  requestContext,
  toAmplitudeUserId,
  DEFAULT_ENDPOINT,
  EU_ENDPOINT,
} = require('../../server/lib/analytics');

function fakeReq(headers = {}) {
  const lower = Object.fromEntries(Object.entries(headers).map(([k, v]) => [k.toLowerCase(), v]));
  return { get: (name) => lower[name.toLowerCase()] };
}

const silentLogger = { warn: jest.fn() };

describe('sanitizeProperties (no PII leaves the server)', () => {
  test('drops PII-named keys and email-shaped values, keeps the rest', () => {
    const out = sanitizeProperties({
      email: 'a@b.com',
      username: 'alice',
      user_name: 'alice',
      password: 'x',
      session_token: 'abc',
      note: 'contact me at alice@example.com',
      lesson_id: 3,
      correct: false,
      score: 0,
      time_to_answer_ms: null,
    });
    expect(out).toEqual({ lesson_id: 3, correct: false, score: 0, time_to_answer_ms: null });
  });

  test('tolerates null / non-objects', () => {
    expect(sanitizeProperties(null)).toEqual({});
    expect(sanitizeProperties('x')).toEqual({});
  });
});

describe('buildEvent', () => {
  test('uses a pseudonymous user_id, forwards device/session, wraps user props in $set', () => {
    const e = buildEvent({
      eventType: 'Lesson Completed',
      userId: 42,
      props: { score: 50, email: 'x@y.z' },
      userProps: { total_xp: 10, username: 'bob' },
      ctx: { deviceId: 'dev-12345', sessionId: 1700000000000 },
      time: 123,
      insertId: 'abc',
    });
    expect(e).toMatchObject({
      event_type: 'Lesson Completed',
      user_id: 'ml_user_42',
      device_id: 'dev-12345',
      session_id: 1700000000000,
      time: 123,
      insert_id: 'abc',
      event_properties: { score: 50 },
      user_properties: { $set: { total_xp: 10 } },
    });
    expect(JSON.stringify(e)).not.toMatch(/bob|x@y\.z/);
  });

  test('user ids satisfy Amplitude\'s 5-character minimum', () => {
    expect(toAmplitudeUserId(1).length).toBeGreaterThanOrEqual(5);
  });
});

describe('requestContext', () => {
  test('reads consent, device id and session id from headers', () => {
    const ctx = requestContext(fakeReq({
      'X-Analytics-Consent': 'granted',
      'X-Amplitude-Device-Id': 'abc-123-def',
      'X-Amplitude-Session-Id': '1700000000000',
    }));
    expect(ctx).toMatchObject({ consent: true, deviceId: 'abc-123-def', sessionId: 1700000000000 });
  });

  test('opt-out header and Global Privacy Control both mean no consent', () => {
    expect(requestContext(fakeReq({ 'X-Analytics-Consent': 'denied' })).consent).toBe(false);
    expect(requestContext(fakeReq({ 'Sec-GPC': '1' })).consent).toBe(false);
  });

  test('rejects malformed device / session ids', () => {
    const ctx = requestContext(fakeReq({ 'X-Amplitude-Device-Id': '<script>', 'X-Amplitude-Session-Id': 'nope' }));
    expect(ctx.deviceId).toBeUndefined();
    expect(ctx.sessionId).toBeUndefined();
  });
});

describe('createAnalytics (HTTP API v2 transport, fetch mocked)', () => {
  test('is a no-op without an API key', async () => {
    const fetchImpl = jest.fn();
    const a = createAnalytics({ apiKey: '', fetchImpl, logger: silentLogger });
    expect(a.enabled).toBe(false);
    expect(a.publicConfig()).toEqual({ enabled: false });
    expect(await a.send([buildEvent({ eventType: 'X', userId: 1 })])).toBe(false);
    expect(fetchImpl).not.toHaveBeenCalled();
  });

  test('POSTs {api_key, events} to the US endpoint by default', async () => {
    const fetchImpl = jest.fn().mockResolvedValue({ ok: true, status: 200 });
    const a = createAnalytics({ apiKey: 'k123', fetchImpl, logger: silentLogger });
    const ev = buildEvent({ eventType: 'Logged In', userId: 7 });
    expect(await a.send([ev], { consent: true })).toBe(true);
    const [url, init] = fetchImpl.mock.calls[0];
    expect(url).toBe(DEFAULT_ENDPOINT);
    expect(init.method).toBe('POST');
    expect(JSON.parse(init.body)).toEqual({ api_key: 'k123', events: [ev] });
  });

  test('EU server zone uses the EU endpoint', async () => {
    const fetchImpl = jest.fn().mockResolvedValue({ ok: true });
    const a = createAnalytics({ apiKey: 'k', serverZone: 'eu', fetchImpl, logger: silentLogger });
    await a.send([buildEvent({ eventType: 'X', userId: 1 })]);
    expect(fetchImpl.mock.calls[0][0]).toBe(EU_ENDPOINT);
  });

  test('never sends when consent is false', async () => {
    const fetchImpl = jest.fn().mockResolvedValue({ ok: true });
    const a = createAnalytics({ apiKey: 'k', fetchImpl, logger: silentLogger });
    expect(await a.send([buildEvent({ eventType: 'X', userId: 1 })], { consent: false })).toBe(false);
    expect(fetchImpl).not.toHaveBeenCalled();
  });

  test('network errors and non-2xx responses are swallowed, never thrown', async () => {
    const logger = { warn: jest.fn() };
    const failing = createAnalytics({ apiKey: 'k', fetchImpl: jest.fn().mockRejectedValue(new Error('down')), logger });
    await expect(failing.send([buildEvent({ eventType: 'X', userId: 1 })])).resolves.toBe(false);
    const rejecting = createAnalytics({ apiKey: 'k', fetchImpl: jest.fn().mockResolvedValue({ ok: false, status: 400 }), logger });
    await expect(rejecting.send([buildEvent({ eventType: 'X', userId: 1 })])).resolves.toBe(false);
    expect(logger.warn).toHaveBeenCalledTimes(2);
  });
});
