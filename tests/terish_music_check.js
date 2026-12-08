// Runs the 🧺 terish panel's background music (the `Music` module of
// webapp/terish.html) against a fake DOM, <audio> element and clock, drives it
// through a scenario and prints what it did as JSON. Driven by
// tests/test_terish_bolim.py. Nothing makes a sound.
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'webapp', 'terish.html'), 'utf8');
const start = html.indexOf('const Music=(()=>{');
const close = html.indexOf('\n})();', start);
if (start < 0 || close < 0) throw new Error('Music module not found');
const code = html.slice(start, close + '\n})();'.length) + '\nthis.Music=Music;';

const PLAYLIST = [
  { id: 'tritsch-tratsch', src: '/music/tritsch-tratsch.mp3', remote: 'https://upload.wikimedia.org/x/tt.mp3', uz: 'Shtraus — «Trich-trach» polkasi', ru: 'Штраус' },
  { id: 'radetzky', src: '/music/radetzky.mp3', remote: 'https://upload.wikimedia.org/x/radetzky.mp3', uz: 'Shtraus (otasi) — Radetskiy marshi', ru: 'Штраус-отец' },
  { id: 'mozart-allegro', src: '/music/mozart-allegro.mp3', remote: 'https://upload.wikimedia.org/x/ma.mp3', uz: 'Motsart — Allegro', ru: 'Моцарт' },
];
const flush = () => new Promise(r => setImmediate(r));

function phone({ autoplay, playlistText, saved = {} }) {
  let gestured = false, visible = true;
  const timers = [];
  const store = { ...saved };
  const toasts = [];
  const docListeners = {};
  const elListeners = {};
  let audio = null;
  const button = {
    hidden: true, textContent: '🎶', title: '', classes: new Set(), listeners: {},
    classList: { toggle(c, on) { on ? button.classes.add(c) : button.classes.delete(c); } },
    addEventListener(t, fn) { (this.listeners[t] = this.listeners[t] || []).push(fn); },
  };
  const document = {
    createElement() {
      audio = {
        paused: true, srcAttr: null, plays: 0, attrs: {}, volume: 1,
        set src(v) { this.srcAttr = v; }, get src() { return this.srcAttr || ''; },
        getAttribute(k) { return k === 'src' ? this.srcAttr : this.attrs[k]; },
        setAttribute(k, v) { this.attrs[k] = v; },
        addEventListener(t, fn) { (elListeners[t] = elListeners[t] || []).push(fn); },
        play() {
          if (!autoplay && !gestured) return Promise.reject(new Error('NotAllowedError'));
          this.paused = false; this.plays++;
          (elListeners.playing || []).forEach(fn => fn());
          return Promise.resolve();
        },
        pause() { this.paused = true; },
      };
      return audio;
    },
    addEventListener(t, fn) { (docListeners[t] = docListeners[t] || []).push(fn); },
  };
  const ctx = {
    document,
    $: s => (s === '#music' ? button : s === '#music-playlist' ? { textContent: playlistText } : null),
    shown: () => visible,
    toast: t => toasts.push(t),
    localStorage: { getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } },
    setInterval: (fn) => { timers.push(fn); return timers.length; },
    setTimeout: (fn) => { fn(); return 0; },
    JSON, Array, parseInt, String, Promise,
  };
  vm.createContext(ctx);
  vm.runInContext(code, ctx);
  const target = { closest: s => null };
  return {
    M: ctx.Music, button, store, toasts,
    get audio() { return audio; },
    tick: async () => { timers.forEach(fn => fn()); await flush(); },
    touch: async () => { gestured = true; (docListeners.touchend || []).forEach(fn => fn({ target })); await flush(); },
    press: async () => { button.listeners.click.forEach(fn => fn()); await flush(); },
    end: async () => { (elListeners.ended || []).forEach(fn => fn()); await flush(); },
    fail: async () => { (elListeners.error || []).forEach(fn => fn()); await flush(); },
    hide: async () => { visible = false; timers.forEach(fn => fn()); await flush(); },
    show: async () => { visible = true; timers.forEach(fn => fn()); await flush(); },
  };
}

(async () => {
  const out = {};
  const json = JSON.stringify(PLAYLIST);

  // A phone that lets sound play at once.
  let p = phone({ autoplay: true, playlistText: json });
  await flush();
  out.buttonShown = !p.button.hidden && p.button.textContent === '🎶';
  out.firstSrc = p.audio && p.audio.src;
  out.playsAtOnce = !!p.audio && !p.audio.paused;
  out.backgroundLevel = p.audio.volume < 1;
  await p.end();
  out.srcAfterEnd = p.audio.src;
  await p.fail();
  out.srcAfterError = p.audio.src;
  await p.hide();
  out.silentWhenHidden = p.audio.paused;
  await p.show();
  out.backWhenShown = !p.audio.paused;
  await p.press();                                     // off
  out.silentWhenOff = p.audio.paused;
  out.offButton = p.button.textContent;
  out.offStored = p.store.ketoshop_terish_music;
  out.offToast = p.toasts[p.toasts.length - 1];
  await p.tick();
  out.staysOff = p.audio.paused;
  await p.press();                                     // on again
  out.srcAfterToggle = p.audio.src;                    // the next piece
  out.playingAfterToggle = !p.audio.paused;
  out.onToast = p.toasts[p.toasts.length - 1];
  out.savedPiece = p.store.ketoshop_terish_piece;

  // Reopened: remembers the piece and the "off" choice.
  const q = phone({ autoplay: true, playlistText: json, saved: { ketoshop_terish_piece: '2' } });
  await q.tick();
  out.reopenSrc = q.audio && q.audio.src;
  const r = phone({ autoplay: true, playlistText: json, saved: { ketoshop_terish_music: 'off' } });
  await r.tick();
  out.reopenedOffSilent = !r.audio || r.audio.paused;

  // A phone that wants a touch first.
  const t = phone({ autoplay: false, playlistText: json });
  await t.tick();
  out.waitsForTouch = t.audio.paused;
  await t.touch();
  out.playsAfterTouch = !t.audio.paused;

  // Opened without the server (placeholder not filled): no button, no sound.
  const e = phone({ autoplay: true, playlistText: '{{MUSIC_PLAYLIST}}' });
  await e.tick();
  out.noPlaylistHidden = e.button.hidden && !e.audio;

  console.log(JSON.stringify(out));
})().catch(err => { console.error(err); process.exit(1); });
