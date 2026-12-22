// Tests the browser wrapper (public/analytics.js) with a mocked Amplitude SDK
// and in-memory storage -- no real network, no real SDK.
const { createClient, sanitize, CONSENT_KEY } = require('../../public/analytics');

function memoryStorage(initial = {}) {
  const data = { ...initial };
  return {
    getItem: (k) => (k in data ? data[k] : null),
    setItem: (k, v) => { data[k] = String(v); },
    data,
  };
}

function mockSdk() {
  return {
    init: jest.fn(),
    track: jest.fn(),
    setUserId: jest.fn(),
    setOptOut: jest.fn(),
    reset: jest.fn(),
    getDeviceId: jest.fn(() => 'device-abc-123'),
    getSessionId: jest.fn(() => 1700000000000),
  };
}

const CONFIG = { enabled: true, apiKey: 'public-key', serverZone: 'US' };

describe('browser analytics wrapper', () => {
  test('does not even load the SDK when analytics is not configured', async () => {
    const loadSdk = jest.fn();
    const c = createClient({ storage: memoryStorage(), loadSdk });
    await c.init({ enabled: false });
    expect(loadSdk).not.toHaveBeenCalled();
    expect(c.track('Lesson Started', {})).toBe(false);
    expect(c.headers()).toEqual({ 'X-Analytics-Consent': 'denied' });
  });

  test('initialises the SDK with autocapture off and IP tracking off', async () => {
    const sdk = mockSdk();
    const c = createClient({ storage: memoryStorage(), loadSdk: async () => sdk });
    await c.init(CONFIG);
    expect(sdk.init).toHaveBeenCalledWith('public-key', undefined, expect.objectContaining({
      autocapture: false,
      defaultTracking: false,
      trackingOptions: { ipAddress: false },
    }));
  });

  test('tracks plan events with the given properties, minus PII', async () => {
    const sdk = mockSdk();
    const c = createClient({ storage: memoryStorage(), loadSdk: async () => sdk });
    await c.init(CONFIG);
    c.track('Lesson Started', { lesson_id: 3, question_count: 2, email: 'a@b.co', username: 'al' });
    expect(sdk.track).toHaveBeenCalledWith('Lesson Started', { lesson_id: 3, question_count: 2 });
  });

  test('identify uses the same pseudonymous id as the server', async () => {
    const sdk = mockSdk();
    const c = createClient({ storage: memoryStorage(), loadSdk: async () => sdk });
    await c.init(CONFIG);
    c.identify(42);
    expect(sdk.setUserId).toHaveBeenCalledWith('ml_user_42');
  });

  test('forwards device + session ids so server events stitch to the same device', async () => {
    const sdk = mockSdk();
    const c = createClient({ storage: memoryStorage(), loadSdk: async () => sdk });
    await c.init(CONFIG);
    expect(c.headers()).toEqual({
      'X-Analytics-Consent': 'granted',
      'X-Amplitude-Device-Id': 'device-abc-123',
      'X-Amplitude-Session-Id': '1700000000000',
    });
  });

  test('Global Privacy Control / Do-Not-Track default to no tracking and no SDK download', async () => {
    for (const nav of [{ globalPrivacyControl: true }, { doNotTrack: '1' }]) {
      const loadSdk = jest.fn(async () => mockSdk());
      const c = createClient({ storage: memoryStorage(), nav, loadSdk });
      await c.init(CONFIG);
      expect(c.hasConsent()).toBe(false);
      expect(loadSdk).not.toHaveBeenCalled();
      expect(c.headers()['X-Analytics-Consent']).toBe('denied');
    }
  });

  test('opting out stops tracking immediately and is remembered', async () => {
    const sdk = mockSdk();
    const storage = memoryStorage();
    const c = createClient({ storage, loadSdk: async () => sdk });
    await c.init(CONFIG);
    await c.setConsent(false);
    expect(storage.data[CONSENT_KEY]).toBe('denied');
    expect(sdk.setOptOut).toHaveBeenCalledWith(true);
    expect(c.track('Leaderboard Viewed', {})).toBe(false);
    expect(sdk.track).not.toHaveBeenCalled();
    expect(c.headers()).toEqual({ 'X-Analytics-Consent': 'denied' });
  });

  test('an explicit opt-in overrides a privacy signal and loads the SDK then', async () => {
    const sdk = mockSdk();
    const loadSdk = jest.fn(async () => sdk);
    const c = createClient({ storage: memoryStorage(), nav: { globalPrivacyControl: true }, loadSdk });
    await c.init(CONFIG);
    expect(loadSdk).not.toHaveBeenCalled();
    await c.setConsent(true);
    expect(loadSdk).toHaveBeenCalledTimes(1);
    expect(c.track('Leaderboard Viewed', { entries_shown: 3 })).toBe(true);
  });

  test('a failed SDK download leaves the app working with analytics off', async () => {
    const c = createClient({ storage: memoryStorage(), loadSdk: async () => { throw new Error('blocked'); } });
    await expect(c.init(CONFIG)).resolves.toBe(false);
    expect(c.track('Lesson Started', {})).toBe(false);
  });

  test('sanitize drops PII keys and email-like values', () => {
    expect(sanitize({ full_name: 'A B', note: 'x@y.io', ok: 1 })).toEqual({ ok: 1 });
  });
});
