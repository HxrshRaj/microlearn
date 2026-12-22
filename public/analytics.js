// Browser-side product analytics wrapper around the Amplitude Browser SDK.
//
// Why a wrapper: app.js calls MLAnalytics.track('Lesson Started', ...) and
// never touches the SDK directly, so (a) consent is enforced in one place,
// (b) the SDK script is only downloaded once the user has consented and a key
// is configured, and (c) the logic is unit-testable in Node with a mocked SDK
// (tests/analytics/browser-analytics.test.js).
//
// Consent model: opt-out, with privacy signals honoured. Tracking is ON by
// default, OFF if the browser sends Global Privacy Control or Do-Not-Track,
// and the learner can switch it off/on from the Profile page at any time.
// The choice is stored in localStorage under CONSENT_KEY.
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.MLAnalytics = factory();
}(typeof self !== 'undefined' ? self : this, function () {
  var CONSENT_KEY = 'ml_analytics_consent';
  var SDK_SRC = '/vendor/amplitude-analytics-browser-2.55.2.min.js';
  var BLOCKED_KEY = /(e-?mail|user_?name|password|token|secret|phone|address|full_?name)/i;

  function sanitize(props) {
    var out = {};
    if (!props) return out;
    Object.keys(props).forEach(function (k) {
      var v = props[k];
      if (BLOCKED_KEY.test(k)) return;
      if (typeof v === 'string' && /[^\s@]+@[^\s@]+\.[^\s@]+/.test(v)) return;
      if (v === undefined) return;
      out[k] = v;
    });
    return out;
  }

  /**
   * @param {{storage?: Storage, nav?: Navigator, loadSdk?: () => Promise<any>}} deps
   */
  function createClient(deps) {
    deps = deps || {};
    var storage = deps.storage;
    var nav = deps.nav || {};
    var loadSdk = deps.loadSdk;
    var sdk = null;
    var config = { enabled: false };
    var pendingUserId = null;

    function privacySignal() {
      return nav.globalPrivacyControl === true || nav.doNotTrack === '1';
    }

    function hasConsent() {
      var stored = storage && storage.getItem(CONSENT_KEY);
      if (stored === 'granted') return true;
      if (stored === 'denied') return false;
      return !privacySignal();
    }

    function active() {
      return Boolean(sdk) && config.enabled && hasConsent();
    }

    function startSdk() {
      if (sdk || !config.enabled || !hasConsent() || !loadSdk) return Promise.resolve(false);
      return Promise.resolve(loadSdk()).then(function (loaded) {
        if (!loaded) return false;
        sdk = loaded;
        sdk.init(config.apiKey, pendingUserId || undefined, {
          serverZone: config.serverZone || 'US',
          // Only the events in docs/analytics/tracking-plan.md: no autocapture
          // of clicks/forms/page text, which could sweep up PII.
          autocapture: false,
          defaultTracking: false,
          trackingOptions: { ipAddress: false },
        });
        return true;
      }).catch(function () { return false; });
    }

    return {
      CONSENT_KEY: CONSENT_KEY,
      /** @param {{enabled: boolean, apiKey?: string, serverZone?: string}} cfg */
      init: function (cfg) {
        config = cfg || { enabled: false };
        return startSdk();
      },
      hasConsent: hasConsent,
      isActive: active,
      setConsent: function (granted) {
        if (storage) storage.setItem(CONSENT_KEY, granted ? 'granted' : 'denied');
        if (!granted && sdk) {
          sdk.setOptOut(true);
          return Promise.resolve(false);
        }
        if (granted && sdk) {
          sdk.setOptOut(false);
          return Promise.resolve(true);
        }
        return startSdk();
      },
      /** @param {number|string} dbUserId - pseudonymised to the same id the server uses */
      identify: function (dbUserId) {
        pendingUserId = dbUserId == null ? null : 'ml_user_' + dbUserId;
        if (active() && pendingUserId) sdk.setUserId(pendingUserId);
      },
      reset: function () {
        pendingUserId = null;
        if (sdk) sdk.reset();
      },
      track: function (eventType, props) {
        if (!active()) return false;
        sdk.track(eventType, sanitize(props));
        return true;
      },
      /** Headers that let server-side events join the same device + session. */
      headers: function () {
        if (!config.enabled || !hasConsent()) return { 'X-Analytics-Consent': 'denied' };
        var h = { 'X-Analytics-Consent': 'granted' };
        if (sdk) {
          var deviceId = sdk.getDeviceId && sdk.getDeviceId();
          var sessionId = sdk.getSessionId && sdk.getSessionId();
          if (deviceId) h['X-Amplitude-Device-Id'] = deviceId;
          if (sessionId) h['X-Amplitude-Session-Id'] = String(sessionId);
        }
        return h;
      },
    };
  }

  function loadSdkFromScript() {
    return new Promise(function (resolve) {
      if (window.amplitude) return resolve(window.amplitude);
      var s = document.createElement('script');
      s.src = SDK_SRC;
      s.async = true;
      s.onload = function () { resolve(window.amplitude || null); };
      s.onerror = function () { resolve(null); };
      document.head.appendChild(s);
    });
  }

  var api = { createClient: createClient, sanitize: sanitize, CONSENT_KEY: CONSENT_KEY };
  if (typeof window !== 'undefined' && typeof document !== 'undefined') {
    var storage = null;
    try { storage = window.localStorage; } catch (e) { storage = null; }
    api.client = createClient({ storage: storage, nav: window.navigator, loadSdk: loadSdkFromScript });
  }
  return api;
}));
