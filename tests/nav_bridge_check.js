// Runs webapp/nav.html's script (the courier panel's bridge into the Yandex
// apps) with a fake browser for Android, iOS and a computer, and prints where
// it sent the page as JSON. Driven by tests/test_nav_bridge.py.
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'webapp', 'nav.html'), 'utf8');
const script = html.slice(html.lastIndexOf('<script>') + 8, html.lastIndexOf('</script>'));

function run(ua, search, { hide = false, comeBack = false, storage = null, now = null } = {}) {
  const els = {};
  const el = id => els[id] || (els[id] = { id, hidden: false, href: '#', textContent: '', className: '', clicks: [],
                                           addEventListener(t, fn) { this.clicks.push(fn); } });
  ['ic', 'ttl', 'msg', 'maps', 'navi', 'inst', 'web', 'back', 'backHint'].forEach(el);
  els.inst.hidden = true;
  const nav = { replaced: null, assigned: [] };
  const timers = [];
  const listeners = {};
  const on = (t, fn) => { (listeners[t] = listeners[t] || []).push(fn); };
  const fire = t => (listeners[t] || []).forEach(fn => fn());
  const location = {
    origin: 'https://keto.test', pathname: '/nav', search,
    replace(u) { nav.replaced = u; },
  };
  Object.defineProperty(location, 'href', { set(u) { nav.assigned.push(u); }, get() { return ''; } });
  const document = {
    hidden: false,
    getElementById: el,
    addEventListener: on,
  };
  const store = storage && {
    getItem: k => (k in storage ? storage[k] : null),
    setItem: (k, v) => { storage[k] = String(v); },
  };
  const ctx = {
    URLSearchParams, location, document, navigator: { userAgent: ua },
    setTimeout: (fn, ms) => timers.push([ms, fn]), window: { localStorage: store, addEventListener: () => {} },
    encodeURIComponent, parseInt, isFinite, Math, JSON,
    Date: { now: () => (now == null ? 1_000_000_000 : now) },
  };
  vm.createContext(ctx);
  vm.runInContext(script, ctx);
  if (hide || comeBack) { document.hidden = true; fire('visibilitychange'); }
  timers.sort((a, b) => a[0] - b[0]).forEach(([, fn]) => fn());
  if (comeBack) { document.hidden = false; fire('visibilitychange'); }
  const view = {};
  for (const [id, e] of Object.entries(els)) view[id] = { hidden: e.hidden, href: e.href, text: e.textContent, cls: e.className };
  return { nav, view, state: ctx.window.__nav || null };
}

const ANDROID = 'Mozilla/5.0 (Linux; Android 14; SM-A546E) AppleWebKit/537.36 Chrome/129.0 Mobile Safari/537.36';
const IOS = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148';
const PC = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/129.0 Safari/537.36';
const P = '?p=41.311,69.279~41.3264,69.2347~41.299,69.24';

process.stdout.write(JSON.stringify({
  android1: run(ANDROID, P),
  android2: run(ANDROID, P + '&s=2'),
  android3: run(ANDROID, P + '&s=3'),
  iosStay: run(IOS, P),
  iosLeft: run(IOS, P, { hide: true }),
  pc: run(PC, P),
  empty: run(ANDROID, '?p=abc~1000,5'),
  single: run(ANDROID, '?p=41.311,69.279'),
  origin: run(ANDROID, P + '&from=41.35,69.3'),
  originFallback: run(ANDROID, P + '&from=41.35,69.3&s=2'),
  many: run(ANDROID, '?p=' + Array.from({length: 30}, (_, i) => (41 + i / 1000) + ',69.2').join('~')),
  ...(() => {
    // One phone, one browser tab: the same storage across reloads.
    const s = {};
    const first = run(ANDROID, P, { storage: s });
    const reload = run(ANDROID, P, { storage: s, now: 1_000_000_000 + 60_000 });
    const other = run(ANDROID, '?p=41.2,69.1', { storage: s, now: 1_000_000_000 + 120_000 });
    const later = run(ANDROID, P, { storage: { ketoshop_nav_launch: s.ketoshop_nav_launch },
                                    now: 1_000_000_000 + 31 * 60_000 });
    const iosS = {};
    run(IOS, P, { storage: iosS, hide: true });
    const iosReload = run(IOS, P, { storage: iosS });
    return {
      onceFirst: first, onceReload: reload, onceOtherRoute: other, onceLater: later, iosReload,
      backFromApp: run(ANDROID, P, { storage: {}, comeBack: true }),
      iosBackFromApp: run(IOS, P, { storage: {}, comeBack: true }),
    };
  })(),
}));
