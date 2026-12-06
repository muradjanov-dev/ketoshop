/* «🔮 Prognoz» — Ketoshop sotuvining haftalik simulyatori (owner, 2026-12-06).
 *
 * Biznes kelajagi simulyatori MVP'sining matematikasi, haftalik qadamga
 * ko'chirilgan (tarix 2026-may'dan: oylik 7 nuqta yetmaydi):
 *  - A model: log-sotuv regressiyasi (trend + o'tgan aksiya haftalari),
 *    yaqin haftalar og'irroq (yarim umr), trend kelajakda so'nib boradi;
 *    qoldiq AR(1), daraja random walk, trend qiyaligi noaniqligi.
 *  - B model: log-sotuvni eksponensial tekislash (oddiy daraja).
 *  - Ansambl: har bir yo'l A yoki B'dan, og'irlik backtest xatosiga teskari.
 *  - Kalibrlash: rolling-origin backtest'da 80% oraliq necha marta to'g'ri
 *    chiqqaniga qarab oraliq kengaytiriladi yoki toraytiriladi.
 *  - Omillar (kurs, inflyatsiya, narx, reklama, raqobat, talab, shok) MVP eff()
 *    kabi, haftaga o'tkazilgan.
 * Ma'lumot GET /admin/api/forecast-history dan; bu fayl hech narsa yozmaydi.
 * Math qismi Node'da ham ishlaydi: tests/prognoz_check.js.
 */
(function (root) {
'use strict';

const DAY = 864e5;
const MO = ['yan', 'fev', 'mar', 'apr', 'may', 'iyn', 'iyl', 'avg', 'sen', 'okt', 'noy', 'dek'];
const MOF = ['yanvar', 'fevral', 'mart', 'aprel', 'may', 'iyun', 'iyul', 'avgust', 'sentabr', 'oktabr', 'noyabr', 'dekabr'];
const NM = {fx: 'Valyuta kursi', inf: 'Inflyatsiya', price: "O'z narxingiz", ads: 'Reklama', comp: 'Raqobat', dem: 'Bozor talabi', promo: 'Aksiya haftalari', news: 'Tashqi signallar'};
// Ichki drayverlar va signal indeksi — modelga faqat backtest xatosini kamaytirsa kiradi (select()).
const DRV = {users: 'Yangi foydalanuvchilar', blog: 'Bloger orqali kelganlar', adu: 'Reklama havolasi orqali kelganlar', spend: "Reklama xarajati («Chiqimlar»)", news: 'Tashqi signal indeksi',
  compx: 'Raqobatchilar aksiya faolligi', gift: "Sovg'a/bonusli buyurtmalar ulushi", oos: "Tovar tugashi (sotuv ulushi bo'yicha)", meta: "Meta reklama ko'rishlari", mspend: 'Meta reklama sarfi',
  fxusd: "Dollar kursi (8 haftalik o'zgarish)", fxrub: "Rubl kursi (Rossiya bozori)", fxcny: "Yuan kursi (Xitoy xom ashyosi)", fxkzt: "Tenge kursi (Qozog'iston bozori)"};
// [key, label, min, max, step, default, unit, hint]
const SL = [
  ['fx', "So'm kursi o'zgarishi (USD/UZS)", -10, 40, 1, 0, '%', "«Agar…» uchun. Taxmin: ta'siri ma'lumot bilan isbotlanmagan, standart 0"],
  ['inf', 'Inflyatsiya, odatdagiga nisbatan', -5, 10, 0.5, 0, 'p.p.', 'Odatdagidan qancha yuqori yoki past'],
  ['price', "O'z narxlaringizni o'zgartirish", -20, 30, 1, 0, '%', 'Hamma mahsulotga birdan'],
  ['ads', "Reklama byudjeti o'zgarishi", -100, 200, 5, 0, '%', "To'liq ta'siri ~3 oyda"],
  ['comp', 'Yangi raqobatchilar', 0, 10, 1, 0, 'ta', "«Agar…» uchun. Haqiqiy raqobatchilar faolligi drayver sifatida alohida sinaladi"],
  ['dem', 'Bozor talabi trendi', -20, 30, 1, 0, '%', "Yillik. Keto/sog'lom ovqatga qiziqish"],
  ['promo', 'Aksiya haftalari', 0, 6, 1, 0, 'ta', "Prognoz davrida 10% chegirma haftasi kabi aksiyalar soni"],
  ['news', 'Tashqi signallar kuchi', 0, 200, 10, 100, '%', "Yangilik, qonun, Telegram, maqolalar: AI bahosi × shu foiz"],
  ['shock', 'Kutilmagan shok ehtimoli', 0, 50, 1, 10, '%', "Yillik: ta'minot uzilishi, qonun, bot to'xtashi"],
];
const MODES = {all: "Hammasi (dashboard bilan bir xil)", retail: 'Chakana (ulgurjisiz)', clean: "Chakana, ichki akkauntlarsiz"};

// ───────────────────────── yordamchilar ─────────────────────────
function rng(a) { return () => { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }
function gauss(r) { let u = 0; while (!u) u = r(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * r()); }
const toD = s => Date.parse(s + 'T00:00:00Z');
const isoD = t => new Date(t).toISOString().slice(0, 10);
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
function median(a) { const s = [...a].sort((x, y) => x - y), m = s.length >> 1; return s.length ? (s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2) : 0; }
function quant(sorted, p) { const i = (sorted.length - 1) * p, lo = Math.floor(i), hi = Math.min(lo + 1, sorted.length - 1); return sorted[lo] + (sorted[hi] - sorted[lo]) * (i - lo); }
function qset(arr) { const a = Float64Array.from(arr).sort(); return {p10: quant(a, .1), p25: quant(a, .25), p50: quant(a, .5), p75: quant(a, .75), p90: quant(a, .9)}; }
function ranges(list) { return (list || []).map(x => [toD(x.from), toD(x.to)]); }
// Haftaning (ws — dushanba) 7 kunidan nechtasi oraliqlarga tushadi, 0..1
function cover(ws, rs) { let d = 0; for (let i = 0; i < 7; i++) { const t = ws + i * DAY; if (rs.some(r => t >= r[0] && t <= r[1])) d++; } return d / 7; }
function invert(M) {
  const n = M.length, A = M.map((r, i) => [...r, ...r.map((_, j) => i === j ? 1 : 0)]);
  for (let c = 0; c < n; c++) {
    let p = c; for (let r = c + 1; r < n; r++) if (Math.abs(A[r][c]) > Math.abs(A[p][c])) p = r;
    [A[c], A[p]] = [A[p], A[c]]; const d = A[c][c] || 1e-12; for (let j = 0; j < 2 * n; j++) A[c][j] /= d;
    for (let r = 0; r < n; r++) if (r !== c) { const f = A[r][c]; if (f) for (let j = 0; j < 2 * n; j++) A[r][j] -= f * A[c][j]; }
  }
  return A.map(r => r.slice(n));
}
const monthKey = t => { const d = new Date(t + 3 * DAY); return d.getUTCFullYear() * 12 + d.getUTCMonth(); }; // haftaning payshanbasi qaysi oyda
function thursdaysIn(key) { const y = Math.floor(key / 12), m = key % 12; let n = 0; for (let d = 1; d <= 31; d++) { const t = Date.UTC(y, m, d); if (new Date(t).getUTCMonth() !== m) break; if (new Date(t).getUTCDay() === 4) n++; } return n; }

// ───────────────────────── tashqi signallar ─────────────────────────
// Hisobga olinadiganlar: admin ✅ bosgani yoki AI ishonchi ≥ auto_confidence bo'lgan, rad etilmagani.
function activeSignals(data) {
  const sc = (data.config && data.config.signals) || {}, ac = sc.auto_confidence != null ? sc.auto_confidence : .7;
  return (((data.signals || {}).signals) || [])
    .filter(x => x.status === 'accepted' || (x.status === 'new' && x.confidence != null && x.confidence >= ac))
    .map(x => ({id: x.id, t: Date.parse(String(x.published_at).slice(0, 19) + 'Z'),
      w: (x.direction || 0) * (x.strength || 0) * (x.confidence || 0), hz: Math.max(1, x.horizon_weeks || 4)}))
    .filter(x => isFinite(x.t));
}
// t haftasi o'rtasida faol signallar yig'indisi; har biri horizon_weeks davomida chiziqli so'nadi.
// before: shu vaqtdan keyin chiqqanlar hisobga olinmaydi (backtest kelajakni bilmasin).
function sigIndex(sig, t, before = Infinity) {
  let s = 0; const mid = t + 3.5 * DAY;
  for (const x of sig) { if (x.t >= before) continue; const age = (mid - x.t) / (7 * DAY); if (age < 0 || age > x.hz) continue; s += x.w * (1 - age / x.hz); }
  return s;
}

// ───────────────────────── ma'lumot ─────────────────────────
function series(data, mode, sig) {
  const cfg = data.config, ram = ranges(cfg.ramadan), pro = ranges(cfg.promos); sig = sig || activeSignals(data);
  // Kurs: 8 hafta oldingiga nisbatan log o'zgarish (Markaziy bank, forecast_data.fetch_fx)
  const fxc = (W, i, k) => { const c = W[i][k], p = W[Math.max(0, i - 8)][k]; return c > 0 && p > 0 ? Math.log(c / p) : 0; };
  const S = (data.weeks || []).filter(w => !w.partial).map((w, i, W) => {
    let v = w.value; if (mode !== 'all') v -= w.b2b_value; if (mode === 'clean') v -= w.internal_value;
    const t = toD(w.week); v = Math.max(0, v);
    // Tovar tugagan hafta prognozni buzmasin (egasi 06.12): model sotuvni emas, TALABNI o'rganadi —
    // sotuv ÷ (1 − tugagan mahsulotlarning sotuvdagi ulushi). raw — haqiqiy sotuv (grafik va taqqoslash uchun).
    const oos = clamp(w.oos_share || 0, 0, .5), dem = v / (1 - oos);
    // Aksiya tizimdan: buyurtmalardagi chegirma ulushi (tushumning discount_unit qismi = bitta to'liq aksiya haftasi).
    const du = cfg.model.discount_unit || .1, disc = clamp((w.disc_share || 0) / du, 0, 1.5);
    return {week: w.week, t, v: dem, raw: v, lost: dem - v, orders: w.orders, ram: cover(t, ram), promo: Math.max(cover(t, pro), disc),
      x: {users: Math.log1p(w.new_users || 0), blog: Math.log1p(w.blogger_users || 0), adu: Math.log1p(w.ad_users || 0),
        spend: Math.log1p((w.ad_spend || 0) / 1e5), news: sigIndex(sig, t), gift: w.gift_share || 0, oos: w.oos_share || 0,
        meta: Math.log1p((w.meta_impr || 0) / 1000), mspend: Math.log1p(w.meta_spend_usd || 0), compx: Math.log1p(w.comp_index || 0),
        fxusd: fxc(W, i, 'fx_usd'), fxrub: fxc(W, i, 'fx_rub'), fxcny: fxc(W, i, 'fx_cny'), fxkzt: fxc(W, i, 'fx_kzt')},
      drv: {users: w.new_users || 0, blog: w.blogger_users || 0, adu: w.ad_users || 0, spend: w.ad_spend || 0}};
  });
  while (S.length && S[0].v <= 0) S.shift();
  const pos = S.map(p => p.v).filter(v => v > 0), fl = .05 * median(pos);
  S.forEach(p => { p.floored = p.v < fl; if (p.v < fl) p.v = fl; }); // log(0) bo'lmasin; asl qiymat p.raw da
  return S;
}
// Kelajak haftalar uchun drayver qiymati: ichki drayverlar — oxirgi 8 haftaning medianasi (bloger posti kabi
// bir martalik sakrash kelajakka ko'chmasin); signal indeksi — o'sha paytgacha ma'lum signallardan.
function futX(tr, t, ex, sig, before) {
  const o = {}, tail = tr.slice(-8);
  // tovar tugashi qisqa muddatda davom etadi — oxirgi haftaning o'zi
  for (const k of ex) o[k] = k === 'news' ? sigIndex(sig, t, before) : k === 'oos' ? tr[tr.length - 1].x.oos : median(tail.map(p => p.x[k]));
  return o;
}
function future(S, cfg, P, H, ex, sig) {
  const ram = ranges(cfg.ramadan), last = S[S.length - 1].t, out = [];
  const promoAt = new Set(); const k = Math.min(P.promo || 0, H), base = median(S.slice(-8).map(p => p.promo)); // odatdagi chegirma darajasi
  for (let j = 0; j < k; j++) promoAt.add(Math.floor((j + .5) * H / k));
  for (let h = 0; h < H; h++) {
    const t = last + 7 * (h + 1) * DAY;
    // signal indeksi regressor bo'lib kirsa, omil sifatida ikkinchi marta qo'shilmaydi
    out.push({t, week: isoD(t), ram: cover(t, ram), promo: promoAt.has(h) ? Math.max(1, base) : base, x: futX(S, t, ex || [], sig || [], Infinity),
      sig: (ex || []).includes('news') ? 0 : sigIndex(sig || [], t)});
  }
  return out;
}

// ───────────────────────── modellar ─────────────────────────
function fitA(S, cfg, ex) {
  ex = ex || [];
  const M = cfg.model, n = S.length, useP = S.some(p => p.promo > 0), useR = S.some(p => p.ram > 0);
  const st = ex.map(k => { const v = S.map(p => p.x[k]), mu = v.reduce((a, b) => a + b, 0) / n; return {k, mu, sd: Math.sqrt(v.reduce((a, b) => a + (b - mu) ** 2, 0) / n) || 1}; });
  const X = S.map((p, i) => { const x = [1, i]; if (useP) x.push(p.promo); if (useR) x.push(p.ram); st.forEach(s => x.push((p.x[s.k] - s.mu) / s.sd)); return x; });
  const Y = S.map(p => Math.log(p.v)), k = X[0].length;
  const W = S.map((_, i) => Math.pow(.5, (n - 1 - i) / M.half_life_weeks));
  const A = X[0].map(() => new Array(k).fill(0)), b = new Array(k).fill(0);
  X.forEach((x, i) => { for (let a = 0; a < k; a++) { b[a] += W[i] * x[a] * Y[i]; for (let c = 0; c < k; c++) A[a][c] += W[i] * x[a] * x[c]; } });
  for (let a = 2; a < k; a++) A[a][a] += M.ridge;
  const inv = invert(A), beta = inv.map(r => r.reduce((s, v, j) => s + v * b[j], 0));
  const res = Y.map((y, i) => y - X[i].reduce((s, v, j) => s + v * beta[j], 0));
  const sw = W.reduce((s, w) => s + w, 0), s2 = res.reduce((s, r, i) => s + W[i] * r * r, 0) / sw * n / Math.max(1, n - k);
  let nu = 0, de = 0; for (let i = 1; i < n; i++) { nu += res[i] * res[i - 1]; de += res[i - 1] ** 2; }
  const pi = useP ? 2 : -1, ri = useR ? (useP ? 3 : 2) : -1, e0 = 2 + (useP ? 1 : 0) + (useR ? 1 : 0);
  return {beta, n, sig: Math.max(.02, Math.sqrt(s2)), rw: Math.max(.02, .5 * Math.sqrt(s2)),
    phi: clamp(de ? nu / de : 0, -.5, .8), se: Math.sqrt(Math.max(0, inv[1][1] * s2)), last: res[n - 1],
    bp: pi >= 0 ? beta[pi] : 0, bpSe: pi >= 0 ? Math.sqrt(Math.max(0, inv[pi][pi] * s2)) : 0, useP,
    br: ri >= 0 ? beta[ri] : null, ex: st.map((s, j) => ({...s, b: beta[e0 + j]}))};
}
function fitB(S, bp) {
  const y = S.map(p => Math.log(p.v) - bp * p.promo); let best = null;
  for (let a = .05; a < .96; a += .05) {
    let L = y[0], sse = 0; for (let i = 1; i < y.length; i++) { const e = y[i] - L; sse += e * e; L += a * e; }
    if (!best || sse < best.sse) best = {alpha: a, L, sse};
  }
  return {alpha: best.alpha, L: best.L, sig: Math.max(.02, Math.sqrt(best.sse / Math.max(1, y.length - 2)))};
}
function fits(S, cfg, ex) { const A = fitA(S, cfg, ex); return {A, B: fitB(S, A.bp), ramL: Math.log(1 + cfg.industry.ram), d: cfg.model.trend_damping}; }
const dsum = (d, h) => d === 1 ? h : d * (1 - Math.pow(d, h)) / (1 - d); // so'nuvchi trend: d + d² + … + dʰ
function ramTerm(f, w) { return f.A.br != null ? f.A.br * w.ram : f.ramL * w.ram; }
function exTerm(A, w) { let s = 0; for (const e of A.ex) { const v = w.x && w.x[e.k] != null ? w.x[e.k] : e.mu; s += e.b * (v - e.mu) / e.sd; } return s; }
// Omillarsiz, shovqinsiz markaz (log): backtest og'irliklari va tornado uchun
function centres(f, fut) {
  const {A, B} = f, b = A.beta;
  return fut.map((w, i) => {
    const h = i + 1, rt = ramTerm(f, w);
    return {a: b[0] + b[1] * (A.n - 1 + dsum(f.d, h)) + Math.pow(A.phi, h) * A.last + exTerm(A, w) + rt, b: B.L + rt, p: A.bp * w.promo};
  });
}
function eff(P, ef, h, w, cfg) {
  const yr = h / 52, sc = (cfg && cfg.signals) || {}, per = sc.effect_per_signal != null ? sc.effect_per_signal : .03, cap = sc.effect_cap != null ? sc.effect_cap : .25;
  return {fx: ef.fx * Math.log(1 + P.fx / 100) * yr, inf: ef.inf * P.inf / 100 * yr, price: Math.log(1 + P.price / 100) * (1 + ef.pe),
    ads: ef.ad * Math.log(Math.max(.05, 1 + P.ads / 100)) * Math.min(1, h / 13), comp: -ef.comp * P.comp * Math.min(1, h / 26),
    dem: ef.dem * Math.log(1 + P.dem / 100) * yr,
    news: (ef.nw != null ? ef.nw : 1) * ((P.news != null ? P.news : 100) / 100) * clamp(per * ((w && w.sig) || 0), -cap, cap)};
}
const sumE = E => E.fx + E.inf + E.price + E.ads + E.comp + E.dem + E.news;
function simulate(S, f, cfg, P, fut, N, seed, k, wA, shift) {
  shift = shift || 0;
  const r = rng(seed), g = () => gauss(r), ind = cfg.industry, rc = (cfg.radius[P.rad] || {c: .4}).c, H = fut.length;
  const {A, B} = f, b = A.beta, inn = A.sig * Math.sqrt(1 - A.phi ** 2), pm = P.shock / 5200, dec = Math.pow(.5, 1 / 13);
  const paths = new Array(N), from = new Uint8Array(N);
  for (let i = 0; i < N; i++) {
    const ef = {fx: ind.fx * (1 + .3 * g()), inf: ind.inf * (1 + .3 * g()), pe: ind.pe * (1 + .25 * g()), ad: ind.ad * (1 + .4 * g()),
      comp: .03 * rc * Math.max(0, 1 + .4 * g()), dem: 1 + .3 * g(), nw: Math.max(0, 1 + .5 * g())};
    const useA = r() < wA, bp = A.bp + A.bpSe * k * g(), ds = 1.5 * A.se * k * g(), path = new Float64Array(H);
    let e = A.last, lv = 0, lb = B.L, sh = 0; from[i] = useA ? 1 : 0;
    for (let h = 0; h < H; h++) {
      const w = fut[h], E = eff(P, ef, h + 1, w, cfg); let L;
      if (useA) { e = A.phi * e + inn * k * g(); lv += A.rw * k * g(); L = b[0] + b[1] * (A.n - 1 + dsum(f.d, h + 1)) + ds * dsum(f.d, h + 1) + lv + e + exTerm(A, w); }
      else { const eb = B.sig * k * g(); L = lb + eb; lb += B.alpha * eb; }
      sh *= dec; if (r() < pm) sh += Math.log(1 - (.1 + .25 * r()));
      path[h] = Math.exp(L + ramTerm(f, w) + bp * w.promo + sumE(E) + sh + shift + (w.zs || 0) + (w.oosl || 0));
    }
    paths[i] = path;
  }
  return {paths, from};
}
// Backtest faqat tarix bilan: slayderlar (shok ham) kalibrlashga ta'sir qilmaydi,
// aks holda shokni oshirish oraliqni toraytirib yuborardi.
const ZERO = {fx: 0, inf: 0, price: 0, ads: 0, comp: 0, dem: 0, promo: 0, news: 0, shock: 0};
function origins(S, cfg, ex, sig) {
  const M = cfg.model, hB = M.backtest_horizon, n = S.length, first = Math.max(M.min_train_weeks, n - hB - M.backtest_origins + 1), runs = [];
  for (let o = first; o <= n - hB; o++) {
    const tr = S.slice(0, o), te = S.slice(o, o + hB), f = fits(tr, cfg, ex), known = tr[tr.length - 1].t + 7 * DAY;
    const fut = te.map(p => ({t: p.t, week: p.week, ram: p.ram, promo: p.promo, x: futX(tr, p.t, ex, sig, known), sig: 0}));
    runs.push({o, tr, te, f, fut, c: centres(f, fut)});
  }
  return runs;
}
// Xato = WAPE: Σ|xato| / Σ haqiqiy sotuv. Haftalik foiz (MAPE) bitta juda past haftada yuzlab foizga sakrab,
// hamma modelni 60% xato qilib ko'rsatardi (prod, 2026-12-06). forecast_engine.py da aynan shunday.
function pointMape(S, cfg, ex, sig) {
  let e = 0, d = 0;
  origins(S, cfg, ex, sig).forEach(R => R.te.forEach((p, h) => { e += Math.abs(p.v - Math.exp(R.c[h].a + R.c[h].p)); d += p.v; }));
  return d ? e / d : null;
}
// Backtest nuqtalarining birinchi va ikkinchi yarmi alohida (WAPE) — barqarorlik tekshiruvi uchun.
function pointParts(S, cfg, ex, sig) {
  const R = origins(S, cfg, ex, sig), half = Math.floor(R.length / 2), acc = [[0, 0], [0, 0]];
  R.forEach((r, i) => r.te.forEach((p, h) => { const a = acc[i < half ? 0 : 1]; a[0] += Math.abs(p.v - Math.exp(r.c[h].a + r.c[h].p)); a[1] += p.v; }));
  const d = acc[0][1] + acc[1][1];
  return {tot: d ? (acc[0][0] + acc[1][0]) / d : null, parts: acc.map(a => a[1] ? a[0] / a[1] : null)};
}
// Drayverlarni tanlash: har biri qo'shib ko'riladi; jami xato kamida 3% kamaysa VA backtest'ning ikkala yarmida ham
// kamaysa — modelga kiradi (ko'pi bilan 2 ta). Tasodifiy moslik (masalan, tenge kursi) odatda faqat bir yarmida ishlaydi.
function select(S, cfg, sig) {
  const M = cfg.model, n = S.length;
  if (n - M.backtest_horizon < M.min_train_weeks) return {ex: [], base: null, best: null, tried: []};
  const cands = Object.keys(DRV).filter(k => {
    const v = S.map(p => p.x[k]), nz = v.filter(x => Math.abs(x) > 1e-9).length, mu = v.reduce((a, b) => a + b, 0) / n;
    return nz >= 8 && Math.sqrt(v.reduce((a, b) => a + (b - mu) ** 2, 0) / n) > 1e-6;
  });
  const ex = [], b0 = pointParts(S, cfg, [], sig), base = b0.tot, tried = []; let best = b0;
  for (let round = 0; round < 2; round++) {
    let pick = null;
    for (const k of cands) {
      if (ex.includes(k)) continue;
      const m = pointParts(S, cfg, [...ex, k], sig);
      const stable = m.parts.every((v, i) => v == null || best.parts[i] == null || v < best.parts[i]);
      if (round === 0) tried.push({k, mape: m.tot, stable});
      if (m.tot < best.tot * .97 && stable && (!pick || m.tot < pick.m.tot)) pick = {k, m};
    }
    if (!pick) break; ex.push(pick.k); best = pick.m;
  }
  return {ex, base, best: best.tot, tried, cands};
}
function backtest(S, cfg, P, ex, sig) {
  const hB = cfg.model.backtest_horizon, runs = origins(S, cfg, ex || [], sig || []);
  if (!runs.length) return null;
  let eA = 0, eB = 0, d = 0;
  runs.forEach(R => R.te.forEach((p, h) => { eA += Math.abs(p.v - Math.exp(R.c[h].a + R.c[h].p)); eB += Math.abs(p.v - Math.exp(R.c[h].b + R.c[h].p)); d += p.v; }));
  eA = Math.max(.01, eA / d); eB = Math.max(.01, eB / d);
  const wA = (1 / eA) / (1 / eA + 1 / eB), P0 = {...P, ...ZERO};
  const z = [], byH = new Array(hB).fill(0), byHd = new Array(hB).fill(0); let ape = 0, apeD = 0, cov = 0;
  runs.forEach(R => {
    const sm = simulate(R.tr, R.f, cfg, P0, R.fut, 400, 11 + R.o, 1, wA);
    R.q = R.fut.map((_, h) => qset(sm.paths.map(p => p[h])));
    R.te.forEach((p, h) => {
      const q = R.q[h], a = Math.log(p.v), c = Math.log(q.p50), half = a >= c ? Math.log(q.p90) - c : c - Math.log(q.p10);
      const zz = Math.abs(a - c) / Math.max(1e-6, half); z.push(zz); if (zz <= 1) cov++;
      const er = Math.abs(p.v - q.p50); ape += er; apeD += p.v; byH[h] += er; byHd[h] += p.v;
    });
  });
  const pts = z.length, zs = Float64Array.from(z).sort(), need = quant(zs, .8);
  const kk = pts >= 24 ? clamp(need, .7, 2.5) : clamp(need, 1, 2.5);
  const last = runs[runs.length - 1];
  return {wA, eA, eB, mape: ape / apeD, cov: cov / pts, pts, k: kk, origins: runs.length,
    byH: byH.map((v, i) => byHd[i] ? v / byHd[i] : 0), last: {tr: last.tr, te: last.te, q: last.q}};
}
function tornado(f, cfg, P, fut, wA) {
  const ind = cfg.industry, ef = {fx: ind.fx, inf: ind.inf, pe: ind.pe, ad: ind.ad, comp: .03 * (cfg.radius[P.rad] || {c: .4}).c, dem: 1, nw: 1};
  const c = centres(f, fut);
  const tot = skip => {
    let s = 0;
    fut.forEach((w, h) => { const E = eff(P, ef, h + 1, w, cfg); let x = skip === 'promo' ? 0 : c[h].p; for (const k in E) if (k !== skip) x += E[k]; s += wA * Math.exp(c[h].a + x) + (1 - wA) * Math.exp(c[h].b + x); });
    return s;
  };
  const all = tot(null);
  return Object.keys(NM).map(k => ({k, v: all / tot(k) - 1}));
}
// Kunlik o'zini sozlash (forecast_engine.py, har kuni 07:00): tanlangan model parametrlari, signal kuchi,
// o'tgan prognozlarning haqiqiy natijasidan olingan oraliq kengligi (k_live) va siljish tuzatmasi (bias).
function effCfg(data) {
  const t = data.tuning || {}, c = data.config;
  return {...c, model: {...c.model, ...(t.model || {})}, signals: {...(c.signals || {}), ...(t.signals || {})}};
}
function liveK(btK, tu) {
  if (!tu || tu.k_live == null || !tu.k_weight) return btK;
  return (1 - tu.k_weight) * btK + tu.k_weight * tu.k_live;
}
const BT = new WeakMap(); // data → {holat: tanlov + backtest}; slayder har surilganda qayta hisoblanmaydi
function run(data, P, seed) {
  const cfg = effCfg(data), sig = activeSignals(data), S = series(data, P.mode, sig), tu = data.tuning || {};
  if (S.length < 8) return {error: `Prognoz uchun kamida 8 to'liq hafta kerak (hozir ${S.length}).`, S};
  let memo = BT.get(data); if (!memo) BT.set(data, memo = {});
  const mk = P.mode + '|' + sig.map(x => x.id).join(',');
  if (!(mk in memo)) { const sel = select(S, cfg, sig); memo[mk] = {sel, bt: backtest(S, cfg, P, sel.ex, sig)}; }
  const {sel, bt} = memo[mk], ex = sel.ex, H = P.H, wA = bt ? bt.wA : .5, k = liveK(bt ? bt.k : 1, tu), shift = tu.bias || 0;
  const f = fits(S, cfg, ex), fut = future(S, cfg, P, H, ex, sig), zs = tu.zoo_shift || {};
  fut.forEach(w => { w.zs = zs[w.week] || 0; }); // 🏆 reyting tanlagan model markazi (forecast_zoo.py)
  // Hozir tugagan mahsulotlar: 1-hafta to'liq, 2-hafta yarmi kamaytiriladi, keyin tovar keladi deb olinadi.
  const curW = (data.weeks || []).find(w => w.partial), oosNow = clamp(curW && curW.oos_share != null ? curW.oos_share : S[S.length - 1].x.oos, 0, .5);
  fut.forEach((w, h) => { w.oosl = h < 2 ? Math.log(1 - oosNow * (h === 0 ? 1 : .5)) : 0; });
  const sim = simulate(S, f, cfg, P, fut, cfg.model.paths, seed, k, wA, shift);
  // Joriy hafta = shu haftada allaqachon sotilgan + qolgan kunlar ulushi (prod 07.12: 6-dekabrdagi prognoz haftani
  // 28.4 mln degan, holbuki 36.8 mln allaqachon sotilgan edi — model faqat tugagan haftalardan o'rganadi).
  const nowW = (data.weeks || []).find(w => w.partial && w.week === fut[0].week);
  if (nowW) {
    let sold = nowW.value; if (P.mode !== 'all') sold -= nowW.b2b_value || 0; if (P.mode === 'clean') sold -= nowW.internal_value || 0;
    sold = Math.max(0, sold);
    const rem = clamp((7 - Math.max(0, (data.days_into_week || 1) - .5)) / 7, 0, 1);
    sim.paths.forEach(p => { p[0] = sold + p[0] * rem; });
  }
  const q = fut.map((_, h) => qset(sim.paths.map(p => p[h])));
  const T = H, last = S.slice(-T), histT = last.reduce((s, p) => s + p.raw, 0) * T / last.length;
  const tots = sim.paths.map(p => { let s = 0; for (let h = 0; h < T; h++) s += p[h]; return s; }), tq = qset(tots);
  // Oylar: haftaning payshanbasi qaysi oyda bo'lsa, o'sha oyga. Tugagan haftalar haqiqiy.
  const keys = [...new Set(fut.map(w => monthKey(w.t)))], months = keys.map(key => {
    const act = S.filter(p => monthKey(p.t) === key), idx = fut.map((w, h) => monthKey(w.t) === key ? h : -1).filter(h => h >= 0);
    const base = act.reduce((s, p) => s + p.raw, 0), sums = sim.paths.map(p => idx.reduce((s, h) => s + p[h], base));
    return {key, y: Math.floor(key / 12), m: key % 12, actual: base, actualWeeks: act.length, weeks: idx.length,
      partial: act.length + idx.length < thursdaysIn(key), ...qset(sums)};
  });
  const lost12 = S.slice(-12).reduce((s, p) => s + p.lost, 0), lostWeeks = S.slice(-12).filter(p => p.lost > 0).length;
  return {P, S, cfg, f, fut, q, H, T, histT, tq, months, bt, sel, sig, wA, k, shift, tu, oosNow, lost12, lostWeeks,
    pG: tots.filter(v => v > histT).length / tots.length, pD: tots.filter(v => v < .9 * histT).length / tots.length,
    tor: tornado(f, cfg, P, fut, wA)};
}

// ───────────────────────── ko'rinish ─────────────────────────
const fmt = v => { const a = Math.abs(v); return a >= 1e9 ? (v / 1e9).toFixed(2) + ' mlrd' : a >= 1e6 ? (v / 1e6).toFixed(1) + ' mln' : a >= 1e3 ? (v / 1e3).toFixed(0) + ' ming' : v.toFixed(0); };
const pct = v => (v > 0 ? '+' : '') + (v * 100).toFixed(1) + '%';
const esc = s => String(s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'})[c]);
const wlab = t => { const d = new Date(t); return d.getUTCDate() + '-' + MO[d.getUTCMonth()]; };
const wlabY = t => { const d = new Date(t); return d.getUTCDate() + '-' + MO[d.getUTCMonth()] + ' ' + d.getUTCFullYear(); };
const KEY = 'ketoshop_prognoz_v1';
const CSS = `
.pz{--pz-b1:color-mix(in srgb,var(--accent) 16%,transparent);--pz-b2:color-mix(in srgb,var(--accent) 34%,transparent);--pz-ram:color-mix(in srgb,var(--green) 14%,transparent)}
.pz *{min-width:0}.pz h2{font-size:22px;line-height:1.15;margin:0 0 6px;text-wrap:balance}.pz h3{font-size:16px;margin:0 0 4px}
.pz .mut{color:var(--ink-2)}.pz .small{font-size:13px}.pz .num{font-variant-numeric:tabular-nums;white-space:nowrap}
.pz-card{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);padding:18px 20px;margin-bottom:18px;box-shadow:var(--shadow)}
.pz-head p{margin:4px 0 0;max-width:75ch}.pz-acts{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px;align-items:center}
.pz-grid{display:grid;gap:18px}@media(min-width:980px){.pz-grid{grid-template-columns:minmax(0,1fr) 320px}.pz-side{position:sticky;top:12px;align-self:start}}
.pz-kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:14px 20px;margin-bottom:16px}
.pz-kpi{border-top:2px solid var(--ink);padding-top:6px}.pz-kpi b{display:block;font-size:24px;line-height:1.2;margin:2px 0}
.pz-fig{position:relative;height:clamp(280px,38vw,420px)}.pz-fig svg{position:absolute;inset:0;width:100%;height:100%;touch-action:pan-y}
.pz-leg{display:flex;flex-wrap:wrap;gap:6px 16px;margin-top:8px}.pz-leg i{display:inline-block;width:16px;height:10px;margin-right:6px;vertical-align:middle;border-radius:2px}
.pz-f{margin-top:12px}.pz-f label{margin:0 0 4px}.pz-row{display:flex;justify-content:space-between;gap:8px;align-items:baseline}.pz-row label{margin:0}
.pz output{font-weight:800;font-size:13px;white-space:nowrap}.pz input[type=range]{padding:0;border:0;background:none;accent-color:var(--accent);height:28px}
.pz .hint{font-size:12px;color:var(--ink-3);margin:0}
.pz table{width:100%;border-collapse:collapse}.pz th,.pz td{text-align:left;padding:9px 8px;border-bottom:1px solid var(--line);vertical-align:top}.pz th{font-size:12.5px;color:var(--ink-2)}.pz .n{text-align:right}
.pz-two{display:grid;gap:18px}@media(min-width:860px){.pz-two{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}}
.pz-trow{display:grid;grid-template-columns:8.5em minmax(0,1fr) 4.6em;align-items:center;gap:10px;padding:6px 0;border-bottom:1px solid var(--line)}
.pz-tbar{position:relative;height:14px;background:linear-gradient(var(--ink-3),var(--ink-3)) center/1px 100% no-repeat}.pz-tbar i{position:absolute;top:2px;bottom:2px;border-radius:2px}
.pz-recs{list-style:none;padding:0;margin:0;display:grid;gap:2px 30px}@media(min-width:860px){.pz-recs{grid-template-columns:1fr 1fr}}.pz-recs li{padding:10px 0;border-top:1px solid var(--line)}.pz-recs p{margin:0}
.pz-tag{display:inline-block;padding:1px 8px;border-radius:6px;font-size:12.5px;font-weight:700;white-space:nowrap}
.pz-ok{background:var(--green-wash);color:var(--green)}.pz-bad{background:var(--red-wash);color:var(--red)}.pz-warn{background:var(--amber-wash);color:var(--amber)}
.pz-fin{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:8px 14px;margin-bottom:14px}
.pz-chk label{display:flex;gap:10px;align-items:center;min-height:40px;margin:0;font-weight:600;color:var(--ink)}.pz-chk input{width:20px;height:20px;accent-color:var(--accent)}
.pz-scroll{overflow-x:auto}
.pz-sig{list-style:none;margin:0;padding:0}.pz-sig li{display:grid;grid-template-columns:auto minmax(0,1fr) auto;gap:4px 12px;padding:10px 0;border-top:1px solid var(--line);align-items:start}
.pz-sig .dir{font-weight:800;font-size:15px;width:1.4em;text-align:center}.pz-sig .up{color:var(--green)}.pz-sig .dn{color:var(--red)}.pz-sig .zero{color:var(--ink-3)}
.pz-sig a{color:var(--ink);text-decoration:none;font-weight:600}.pz-sig a:hover{color:var(--accent)}.pz-sig .meta{font-size:12px;color:var(--ink-3)}
.pz-sig .acts{display:flex;gap:4px}.pz-sig .acts button{min-width:34px;padding:4px 8px}
.pz-chips{display:flex;flex-wrap:wrap;gap:6px;margin:10px 0}.pz-chips button{border:1.5px solid var(--line);background:var(--panel);color:var(--ink-2);border-radius:20px;padding:4px 12px;font-weight:700;font-size:12.5px}
.pz-chips button.on{border-color:var(--accent);color:var(--accent)}
.pz-add{display:grid;grid-template-columns:9em minmax(0,1fr) auto;gap:8px;margin-top:10px}@media(max-width:600px){.pz-add{grid-template-columns:1fr}}
.pz details summary{cursor:pointer;font-weight:700;margin-top:12px}
@media(max-width:600px){.pz table.pz-stack thead{display:none}.pz table.pz-stack tr{display:grid;padding-block:8px;border-bottom:1px solid var(--line)}.pz table.pz-stack td{display:flex;justify-content:space-between;gap:10px;border:0;padding:2px 0;text-align:right}.pz table.pz-stack td::before{content:attr(data-l);color:var(--ink-2);text-align:left}}
`;

function mount(el, data, opts) {
  opts = opts || {};
  if (!document.getElementById('pz-css')) { const s = document.createElement('style'); s.id = 'pz-css'; s.textContent = CSS; document.head.appendChild(s); }
  const cfg = effCfg(data);
  let st = {}; try { st = JSON.parse(localStorage.getItem(KEY) || '{}') || {}; } catch (e) { st = {}; }
  const opt = (o, v) => Object.entries(o).map(([k, t]) => `<option value="${k}"${k === v ? ' selected' : ''}>${esc(t)}</option>`).join('');
  const radNames = Object.fromEntries(Object.entries(cfg.radius).map(([k, v]) => [k, v.name]));
  const cur = (data.weeks || []).find(w => w.partial);
  el.innerHTML = `<div class="pz">
  <div class="pz-card pz-head"><p class="small mut" style="margin:0">🔮 Prognoz · haftalik simulyator · sinov versiyasi</p>
    <h2 id="pzFind">Hisoblanmoqda…</h2><p id="pzSub" class="mut"></p>
    <div class="pz-acts"><button class="btn btn-p btn-sm" id="pzRerun">Qayta simulyatsiya</button><button class="btn btn-o btn-sm" id="pzCopy">Hisobotni nusxalash</button><span id="pzCst" class="small mut"></span></div></div>
  <div class="pz-card" id="pzAiCard"><h2>🤖 AI xulosa</h2><div id="pzAi"></div></div>
  <div class="pz-card" id="pzGpCard"><h2>🎯 Nimaga e'tibor berish kerak</h2>
    <p class="small mut" style="margin:0 0 6px;max-width:80ch">Qaysi mahsulot va qaysi jihat biznesni o'stiradi yoki xavf tug'diradi. Har bandda fakt (oxirgi 4 hafta va oldingisi) va ehtimol bor. Ehtimol oxirgi 12 haftaning trendi va tebranishidan hisoblanadi: trend o'sish tomonga bo'lish ehtimoli (oxirgi 4 haftada 10% dan ko'p tushgan narsa «o'smoqda» deb ko'rsatilmaydi). Ro'yxat «kutilgan ta'sir × ehtimol» bo'yicha tartiblangan.</p>
    <ol class="pz-recs" id="pzGp"></ol></div>
  <div class="pz-two">
    <div class="pz-card" id="pzD3Card"><h2>⏱ Keyingi 3 kun</h2><div id="pzD3"></div></div>
    <div class="pz-card" id="pzSplitCard"><h2>🧩 Buyurtmalar soni × o'rtacha chek</h2><div id="pzSplit"></div></div>
  </div>
  <div class="pz-grid"><div>
    <div class="pz-card"><div class="pz-kpis" id="pzKpis"></div>
      <p class="small mut" style="margin:0 0 4px">Haftalik sotuv, mln so'm · tarix va prognoz</p>
      <div class="pz-fig" id="pzFigW"><svg id="pzFan" role="img" aria-label="Haftalik sotuv tarixi va 1000 ssenariyli prognoz oralig'i"></svg></div>
      <div class="pz-leg small"><span><i style="background:var(--ink);height:3px"></i>Haqiqiy sotuv</span><span><i style="background:var(--accent);height:3px"></i>Bazaviy prognoz (P50)</span><span><i style="background:var(--pz-b2)"></i>50% ehtimol</span><span><i style="background:var(--pz-b1)"></i>80% ehtimol</span><span><i style="background:var(--pz-ram)"></i>Ramazon</span><span>▲ aksiya haftasi</span></div>
      <p id="pzRead" class="small num" style="margin:8px 0 0;min-height:1.5em;white-space:normal">Grafik ustida yuring: har bir hafta raqami shu yerda chiqadi.</p>
      <p class="small mut" id="pzOos" style="margin:4px 0 0"></p>
      ${cur ? `<p class="small mut" style="margin:4px 0 0">Joriy hafta (${wlab(toD(cur.week))}dan, ${data.days_into_week} kun) hali tugamagan: hozircha ${fmt(cur.value)} so'm. Model uni o'rganmaydi, prognoz shu haftadan boshlanadi.</p>` : ''}
    </div>
    <div class="pz-card"><h2>Oyma-oy</h2><p class="small mut" style="margin:0 0 6px">Hafta payshanbasi qaysi oyda bo'lsa, o'sha oyga yoziladi. Tugagan haftalar haqiqiy sotuv bilan.</p>
      <div class="pz-scroll"><table class="pz-stack"><thead><tr><th>Oy</th><th class="n">Yomon (P10)</th><th class="n">Bazaviy (P50)</th><th class="n">Yaxshi (P90)</th><th>Izoh</th></tr></thead><tbody id="pzMonths"></tbody></table></div></div>
  </div>
  <aside class="pz-card pz-side"><h2 style="font-size:18px">Ta'sir omillari</h2>
    <div class="pz-f"><label for="pzMode">Qaysi sotuv</label><select id="pzMode">${opt(MODES, st.mode in MODES ? st.mode : 'all')}</select></div>
    <div class="pz-f"><label for="pzRad">Raqobat radiusi</label><select id="pzRad">${opt(radNames, st.rad in cfg.radius ? st.rad : cfg.default_radius)}</select></div>
    <div class="pz-f"><label for="pzH">Prognoz muddati</label><select id="pzH">${opt({8: '8 hafta (~2 oy)', 13: '13 hafta (~3 oy)', 26: '26 hafta (~6 oy)'}, String(st.H || 13))}</select></div>
    ${SL.map(([k, l, mn, mx, sp, dv, u, h]) => `<div class="pz-f"><div class="pz-row"><label for="pz_${k}">${esc(l)}</label><output id="pzo_${k}"></output></div><input type="range" id="pz_${k}" min="${mn}" max="${mx}" step="${sp}" value="${st[k] != null ? st[k] : dv}">${h ? `<p class="hint">${esc(h)}</p>` : ''}</div>`).join('')}
    <button class="btn btn-o btn-sm" id="pzReset" style="margin-top:14px;width:100%">Omillarni asl holatga qaytarish</button>
  </aside></div>
  <div class="pz-two">
    <div class="pz-card"><h2>Uch ssenariy</h2><table class="pz-stack"><thead><tr><th>Ssenariy</th><th class="n">Jami sotuv</th><th class="n">O'zgarish</th><th class="n">Haftasiga</th></tr></thead><tbody id="pzScen"></tbody></table><p id="pzScNote" class="small mut"></p></div>
    <div class="pz-card"><h2>Har bir omil qancha ta'sir qiladi</h2><p class="small mut" style="margin:0 0 6px">Shu omil bo'lmaganda bazaviy prognoz qanchaga o'zgarishi.</p><div id="pzTorn"></div></div>
  </div>
  <div class="pz-card"><h2>Nima qilish kerak</h2><ol class="pz-recs" id="pzRecs"></ol></div>
  <div class="pz-card" id="pzSigCard"><h2>🌍 Tashqi signallar</h2>
    <p class="small mut" style="margin:0 0 6px;max-width:80ch">Har kuni ertalab yangiliklar (kun.uz, gazeta, daryo, spot, UzA, podrobno), qonunlar (lex.uz), Telegram kanallar, Google News maqolalari va siz qo'shgan manbalar o'qiladi. AI har birini Ketoshop sotuviga ta'siri bo'yicha baholaydi. ✅ bosilgan yoki AI ishonchi yuqori (🤖) signallar prognozga kiradi, ❌ bosilgani kirmaydi.</p>
    <div id="pzSigHead"></div><div class="pz-chips" id="pzSigChips"></div><ul class="pz-sig" id="pzSigList"></ul><div id="pzSigMore"></div>
    <details><summary id="pzSrcSum">Manbalar</summary><div id="pzSrc"></div>
      <div class="pz-add"><select id="pzAddKind"><option value="telegram">Telegram kanal</option><option value="google">Google News so'rov</option><option value="rss">RSS manzil</option><option value="youtube">YouTube kanal</option></select><input id="pzAddVal" placeholder="@kanal_nomi, so'rov yoki https://…"><button class="btn btn-o btn-sm" id="pzAddBtn">Qo'shish</button></div>
      <p class="small mut" id="pzAddMsg" style="margin:6px 0 0"></p>
      <p class="small mut" style="margin:8px 0 0">Facebook, Instagram va TikTok'dagi begona sahifalar ochiq o'qilmaydi: login yoki Meta ruxsati kerak. Ular haqida maqola yoki Telegram post chiqsa, shu yerga keladi. Sizning Instagram/Facebook izohlaringiz botda alohida saqlanadi.</p>
    </details>
  </div>
  <div class="pz-card" id="pzEvCard"><h2>🧪 Nima isbotlangan, nima yo'q</h2>
    <p class="small mut" style="margin:0 0 6px;max-width:80ch">Har bir omil prognozni haqiqatan aniqroq qiladimi — backtest bilan tekshiriladi: oxirgi haftalarni yashirib, omil bilan va omilsiz bashorat qilinadi. Xato (jami adashish ÷ jami sotuv) kamida 3% kamaysa va backtest'ning ikkala yarmida ham kamaysa, omil «isbotlangan» va modelga kiradi. Qolganlari faqat «Agar…» slayderlari uchun, standart prognozga kirmaydi.</p>
    <div id="pzDrv"></div>
  </div>
  <div class="pz-card" id="pzChCard"><h2>🏪 Raqobatchilar va kanallar</h2>
    <p class="small mut" style="margin:0 0 6px;max-width:80ch">Tizim Telegram kanallarni o'zi topadi: ma'lum kanallar postlaridagi havolalar, @eslatmalar va «Forwarded from» orqali. AI ularni saralaydi, mosini ulaydi (${(effCfg(data).signals.discovery || {}).max_active || 1000} tagacha) va raqobatchi do'konlarni ajratadi. Raqobatchilarning har posti kuzatiladi: obunachilar o'sishi, aksiyalari. Ularning aksiya faolligi prognozda drayver sifatida sinaladi.</p>
    <div id="pzChHead"></div>
    <details id="pzTgBox"><summary id="pzTgSum">📡 Telegram akkaunt — kanal qidirish</summary><div id="pzTg"></div></details>
    <h3 style="margin-top:10px">Raqobatchilar</h3><div id="pzComp"></div>
    <details><summary id="pzChSum">Kuzatilayotgan kanallar</summary><div class="pz-chips" id="pzChChips"></div><div id="pzChList"></div></details>
  </div>
  <div class="pz-card" id="pzPostCard"><h2>📣 Postlar ta'siri</h2>
    <p class="small mut" style="margin:0 0 6px;max-width:80ch">Har bir post (kanal — keyingi 24 soat, Instagram — 48 soat) oldingi 4 haftaning aynan shu kuni va soati bilan solishtiriladi: yangi foydalanuvchilar, bot va saytdagi harakat, buyurtmalar, Instagram havolasidan kirish, kanal obunachilari. Hafta kuni va kun vaqti ta'siri shu bilan chiqib ketadi. Yaqin vaqtda boshqa post ham bo'lsa, ta'sirni ajratib bo'lmaydi — belgilanadi.</p>
    <div id="pzPostHead"></div><div class="pz-chips" id="pzPostTabs"></div><div id="pzPost"></div></div>
  <div class="pz-card" id="pzIaCard"><h2>🏭 Ichki tizimlar</h2>
    <p class="small mut" style="margin:0 0 6px;max-width:80ch">Distribyutsiya, kanallar, mijozlar va mahsulotlar — oxirgi 4 hafta va oldingi 4 hafta, tushumdagi ulushi va o'sish ehtimoli bilan. Bekor qilingan buyurtmalar faqat «bekor qilinish» ko'rsatkichida hisoblanadi.</p>
    <div class="pz-chips" id="pzIaTabs"></div><div id="pzIa"></div></div>
  <div class="pz-card" id="pzZooCard"><h2>🏆 Modellar reytingi</h2>
    <p class="small mut" style="margin:0 0 6px;max-width:80ch">Har kuni bir xil ma'lumotda 14 ta model va 2 ta ansambl prognoz qiladi. Har birining prognozi alohida saqlanadi. Hafta tugagach, haqiqiy sotuv bilan solishtiriladi. Reyting backtest va jonli xatodan tuziladi: jonli tekshiruv ko'paygan sari u ustunroq bo'ladi. Eng yaxshi model asosiy prognozdan kamida 3% aniqroq bo'lsa, asosiy prognoz markazi o'shanga suriladi.</p>
    <div id="pzZoo"></div>
  </div>
  <div class="pz-card" id="pzAccCard"><h2>🔁 Prognoz o'zini qanday tekshiryapti</h2>
    <p class="small mut" style="margin:0 0 6px;max-width:80ch">Har kuni 07:00 da server bazaviy prognozni (slayderlar standart holatda) suratga oladi. Har hafta tugaganda o'tgan suratlar haqiqiy sotuv bilan solishtiriladi. Keyin model o'zini sozlaydi: parametrlarni qayta tanlaydi, oraliqni haqiqiy qamrovga moslaydi va doim ko'p yoki kam aytsa, siljishni tuzatadi.</p>
    <div id="pzAccBody"></div>
    <div class="pz-fig" id="pzAccW" style="height:200px;margin-top:8px"><svg id="pzAccSvg" role="img" aria-label="Haftalik prognoz xatosi vaqt bo'yicha"></svg></div>
    <div class="pz-acts"><button class="btn btn-o btn-sm" id="pzAccRun">🔁 Hozir tekshirish va sozlash</button><span class="small mut" id="pzAccSt"></span></div>
    <details><summary>Kunlik sozlash tarixi</summary><div id="pzAccHist"></div></details>
  </div>
  <div class="pz-two">
    <div class="pz-card"><h2>Model qanchalik aniq</h2><p class="small mut" style="margin:0 0 6px" id="pzBtIntro"></p>
      <div class="pz-fig" id="pzBtW" style="height:230px"><svg id="pzBt" role="img" aria-label="Backtest: prognoz va haqiqiy sotuv"></svg></div><p id="pzBtNote" class="small"></p></div>
    <div class="pz-card"><h2>Model qanday ishlaydi</h2>
      <p style="margin:0 0 8px">Ikki model birga ishlaydi. <b>A</b>: haftalik sotuv logarifmi trend va o'tgan aksiya haftalari bilan regressiya qilinadi; yaqin haftalar og'irroq (${cfg.model.half_life_weeks} haftada og'irlik yarmiga tushadi), trend kelajakda asta so'nadi. Qoldiq xato AR(1). <b>B</b>: oddiy daraja, eksponensial tekislash.</p>
      <p style="margin:0 0 8px">Har bir ssenariyda model, soha elastikligi, trend qiyaligi, daraja siljishi, tasodifiy tebranish va kutilmagan shoklar (10–35% tushish, 3 oyda yarmiga tiklanish) qaytadan tanlanadi. ${cfg.model.paths} ta yo'ldan P10, P50 va P90 olinadi.</p>
      <p class="small mut" style="margin:0" id="pzMeth"></p></div>
  </div>
  <p class="small mut">Manba: buyurtmalar jadvali — bekor qilinmagan buyurtmalar, yaratilgan vaqti bo'yicha (dashboarddagi «Buyurtma qiymati» bilan bir xil), test buyurtmalarsiz, Toshkent vaqti, hafta dushanbadan. Omillar va kalendar: forecast_config.json.</p>
</div>`;

  const $ = id => el.querySelector('#' + id);
  let seed = 1, R = null;
  const getP = () => { const P = {mode: $('pzMode').value, rad: $('pzRad').value, H: +$('pzH').value}; SL.forEach(s => P[s[0]] = +$('pz_' + s[0]).value); return P; };
  const save = () => { try { const P = getP(); localStorage.setItem(KEY, JSON.stringify(P)); } catch (e) { /* brauzer saqlamasa ham ishlayveradi */ } };

  function go() {
    const P = getP();
    SL.forEach(s => { const v = +$('pz_' + s[0]).value; $('pzo_' + s[0]).textContent = (v > 0 && !['comp', 'shock', 'promo', 'news'].includes(s[0]) ? '+' : '') + v + ' ' + s[6]; });
    R = run(data, P, seed);
    if (R.error) { $('pzFind').textContent = R.error; $('pzSub').textContent = ''; ['pzKpis', 'pzScen', 'pzTorn', 'pzRecs', 'pzMonths'].forEach(i => $(i).innerHTML = ''); $('pzFan').innerHTML = ''; drawBt(); save(); return; }
    render(); save();
  }
  function render() {
    const {P, S, T, histT, tq, pG, pD, bt, tor, months, wA, k, f} = R;
    const dir = pG >= .5 ? `${Math.round(pG * 100)}% ehtimol bilan o'sadi` : `${Math.round((1 - pG) * 100)}% ehtimol bilan pasayadi`;
    $('pzFind').textContent = `Keyingi ${T} haftada sotuv ${dir}`;
    $('pzSub').textContent = `Bazaviy ssenariy ${fmt(tq.p50)} so'm (o'tgan ${T} haftaga nisbatan ${pct(tq.p50 / histT - 1)}). 80% ehtimol bilan ${fmt(tq.p10)} – ${fmt(tq.p90)} so'm oralig'ida. ${S.length} haftalik tarix, ${MODES[P.mode].toLowerCase()}, 1000 ssenariy.`;
    $('pzKpis').innerHTML = [[`Keyingi ${T} hafta, bazaviy`, fmt(tq.p50), pct(tq.p50 / histT - 1) + " o'tgan davrga nisbatan"],
      ["O'sish ehtimoli", Math.round(pG * 100) + '%', `1000 ssenariydan ${Math.round(pG * 1000)} tasida`],
      ['Yomon ssenariy, P10', fmt(tq.p10), pct(tq.p10 / histT - 1) + " o'tgan davrga nisbatan"],
      ['Model xatosi', bt ? (bt.mape * 100).toFixed(0) + '%' : '—', bt ? `1–${cfg.model.backtest_horizon} hafta oldinga, ${bt.origins} ta sinovda` : `Backtest uchun ${cfg.model.min_train_weeks + cfg.model.backtest_horizon}+ hafta kerak`]]
      .map(([a, b, c]) => `<div class="pz-kpi"><span class="small mut">${a}</span><b class="num">${b}</b><span class="small">${c}</span></div>`).join('');
    $('pzScen').innerHTML = [['Yomon (P10)', tq.p10], ['Bazaviy (P50)', tq.p50], ['Yaxshi (P90)', tq.p90]].map(([n, v]) => `<tr><td data-l="Ssenariy"><b>${n}</b></td><td class="n num" data-l="Jami sotuv">${fmt(v)} so'm</td><td class="n num" data-l="O'zgarish">${pct(v / histT - 1)}</td><td class="n num" data-l="Haftasiga">${fmt(v / T)} so'm</td></tr>`).join('');
    $('pzScNote').textContent = `Davr: keyingi ${T} hafta, o'tgan ${T} hafta ${fmt(histT)} so'm. 10% dan ko'p pasayish ehtimoli: ${Math.round(pD * 100)}%. Har 10 ssenariydan 8 tasi Yomon va Yaxshi oralig'ida.`;
    $('pzMonths').innerHTML = months.map(mo => `<tr><td data-l="Oy"><b>${MOF[mo.m]} ${mo.y}</b></td><td class="n num" data-l="Yomon">${fmt(mo.p10)}</td><td class="n num" data-l="Bazaviy">${fmt(mo.p50)}</td><td class="n num" data-l="Yaxshi">${fmt(mo.p90)}</td><td class="small mut" data-l="Izoh">${mo.actualWeeks ? `${mo.actualWeeks} hafta haqiqiy (${fmt(mo.actual)}) + ${mo.weeks} prognoz` : `${mo.weeks} hafta prognoz`}${mo.partial ? ', oy oxirigacha emas' : ''}</td></tr>`).join('');
    const mx = Math.max(.01, ...tor.map(t => Math.abs(t.v)));
    $('pzTorn').innerHTML = [...tor].sort((a, b) => Math.abs(b.v) - Math.abs(a.v)).map(t => { const w = Math.abs(t.v) / mx * 50; return `<div class="pz-trow"><span>${NM[t.k]}</span><div class="pz-tbar"><i style="${t.v >= 0 ? `left:50%;width:${w}%;background:var(--green)` : `right:50%;width:${w}%;background:var(--red)`}"></i></div><span class="num n">${pct(t.v)}</span></div>`; }).join('');
    $('pzRecs').innerHTML = recs().map(([h, p]) => `<li><h3>${esc(h)}</h3><p>${esc(p)}</p></li>`).join('');
    const promoTxt = f.A.useP ? `Aksiyalar tizimdan avtomatik olinadi: har haftaning chegirma ulushi buyurtmalardan hisoblanadi (tushumning ${Math.round((cfg.model.discount_unit || .1) * 100)}% i chegirma = bitta to'liq aksiya haftasi). Bunday hafta sotuvni ≈ ${Math.exp(f.A.bp).toFixed(1)} barobar oshirgan.${(data.campaigns || []).length ? ` Tizimdagi kampaniyalar: ${data.campaigns.length} ta (grafik ustida ko'rinadi).` : ''}` : "Tarixda belgilangan aksiya haftasi yo'q.";
    $('pzMeth').textContent = `Ansambl og'irligi: A ${Math.round(wA * 100)}%, B ${Math.round((1 - wA) * 100)}%${bt ? ` (backtest xatosi: A ${(bt.eA * 100).toFixed(0)}%, B ${(bt.eB * 100).toFixed(0)}%)` : ' (backtest yo\'q, teng)'}. Oraliq kengligi ×${k.toFixed(2)} (backtest'dagi qamrov bo'yicha kalibrlangan). ${promoTxt} Ramazon ta'siri hali tarixda yo'q, shuning uchun soha taxmini ishlatiladi: +${Math.round(cfg.industry.ram * 100)}%. ${cfg.ramadan_note || ''}`;
    const sel = R.sel || {ex: []};
    $('pzMeth').textContent += sel.ex.length ? ` Modelga kirgan drayverlar: ${sel.ex.map(k => DRV[k]).join(', ')} (backtest xatosi ${(sel.base * 100).toFixed(0)}% → ${(sel.best * 100).toFixed(0)}%).` : " Ichki drayverlar va signal indeksi sinaldi, hech biri backtest xatosini sezilarli kamaytirmadi — modelga kirmadi.";
    renderDrv(); renderSignals(); renderAcc(); renderChannels(); renderZoo(); renderGp(); renderIa(); renderD3(); renderSplit(); renderPosts();
    $('pzOos').textContent = `📦 Tovar tugashi prognozni buzmaydi: model sotuvni emas, talabni o'rganadi` +
      (R.lostWeeks ? ` (oxirgi 12 haftada ${R.lostWeeks} haftada tugagan mahsulotlar bor edi, ≈ ${fmt(R.lost12)} so'm yo'qotilgan sotuv talabga qaytarildi).` : '.') +
      (R.oosNow > .001 ? ` Hozir tugagan mahsulotlar sotuvning ${(R.oosNow * 100).toFixed(1)}% ini beradi — keyingi hafta prognozi shuncha, undan keyingisi yarmicha kamaytirilgan.` : '');
    renderAi(); drawFan(); drawBt();
  }
  let chFilter = 'active';
  function renderChannels() {
    const ch = data.channels || {}, c = ch.counts || {}, n = k => c[k] || 0;
    if (!$('pzTg').childElementCount || !(ch.tg_account || {}).connected === !!$('pzTg').querySelector('[data-tg=logout]')) renderTg();
    const fmtN = v => v == null ? '—' : v >= 1e6 ? (v / 1e6).toFixed(1) + 'M' : v >= 1e3 ? (v / 1e3).toFixed(1) + 'K' : String(v);
    $('pzChHead').innerHTML = ch.error ? `<p class="small" style="color:var(--red)">O'qilmadi: ${esc(ch.error)}</p>` :
      `<div class="pz-kpis" style="margin:6px 0 4px">
        <div class="pz-kpi"><span class="small mut">Kuzatilmoqda</span><b class="num">${n('active')}</b><span class="small">maqsad ${ch.max_active || 1000} tagacha</span></div>
        <div class="pz-kpi"><span class="small mut">Raqobatchilar</span><b class="num">${(ch.competitors || []).length}</b><span class="small">AI va siz belgilagan</span></div>
        <div class="pz-kpi"><span class="small mut">Tekshirish navbatida</span><b class="num">${ch.queue || 0}</b><span class="small">har 2 soatda 400 tagacha</span></div>
        <div class="pz-kpi"><span class="small mut">Ko'rib chiqilgan</span><b class="num">${Object.values(c).reduce((a, b) => a + b, 0) - (ch.queue || 0)}</b><span class="small">${n('rated') + n('irrelevant') + n('dead') + n('alias')} tasi mos emas yoki kanal emas</span></div></div>
       <div class="pz-acts"><button class="btn btn-o btn-sm" id="pzChRun"${opts.post ? '' : ' disabled'}>🔎 Hozir qidirish</button><span class="small mut" id="pzChSt">${ch.running ? 'Qidirilmoqda…' : ch.last_run ? "Oxirgi tekshiruv: " + esc(String(ch.last_run).slice(0, 16).replace('T', ' ')) : "Birinchi qidiruv bugun 05:30 da yoki «Hozir qidirish» bilan"}</span></div>`;
    const comp = ch.competitors || [];
    $('pzComp').innerHTML = comp.length ? `<div class="pz-scroll"><table class="pz-stack"><thead><tr><th>Kanal</th><th class="n">Obunachi</th><th class="n">30 kunda</th><th class="n">Post/hafta</th><th class="n">Aksiya, 4 hafta</th><th>Oxirgi aksiya</th><th></th></tr></thead><tbody>${comp.map(x => {
      const d = x.subs_30d && x.subscribers ? x.subscribers / x.subs_30d - 1 : null, lp = x.last_promo || null;
      return `<tr><td data-l="Kanal"><a href="https://t.me/${esc(x.username)}" target="_blank" rel="noopener noreferrer">${esc(x.title || x.username)}</a><div class="small mut">@${esc(x.username)}${x.reason ? ' · ' + esc(x.reason) : ''}</div></td>
        <td class="n num" data-l="Obunachi">${fmtN(x.subscribers)}</td><td class="n num" data-l="30 kunda">${d == null ? '—' : pct(d)}</td><td class="n num" data-l="Post/hafta">${x.posts_per_week != null ? x.posts_per_week : '—'}</td><td class="n num" data-l="Aksiya, 4 hafta">${x.promo_4w || 0}</td>
        <td data-l="Oxirgi aksiya" class="small">${lp ? `<a href="https://t.me/${esc(x.username)}/${esc(lp.id)}" target="_blank" rel="noopener noreferrer">${esc(String(lp.at || '').slice(0, 10))}</a> ${esc((lp.text || '').slice(0, 90))}` : '—'}</td>
        <td data-l="">${opts.post ? `<button class="btn btn-o btn-sm" data-ch="${esc(x.username)}" data-comp="0" title="Raqobatchi emas">❌</button>` : ''}</td></tr>`;
    }).join('')}</tbody></table></div>` : `<p class="small mut">Hali raqobatchi topilmadi. Kanallar tekshirilgan sari bu yerda keto/sog'lom ovqat sotadigan do'konlar paydo bo'ladi.</p>`;
    const list = (ch.channels || []).filter(x => chFilter === 'all' || x.status === chFilter);
    $('pzChSum').textContent = `Kuzatilayotgan kanallar (${n('active')}), AI baholagan, lekin ulanmagan (${n('rated')}), rad etilgan (${n('rejected')})`;
    $('pzChChips').innerHTML = Object.entries({active: 'Kuzatilmoqda', rated: 'Ulanmagan', rejected: 'Rad etilgan', all: 'Hammasi'}).map(([k, t]) => `<button data-chf="${k}" class="${k === chFilter ? 'on' : ''}">${t}</button>`).join('');
    $('pzChList').innerHTML = list.length ? `<div class="pz-scroll"><table class="pz-stack"><thead><tr><th>Kanal</th><th>Turi</th><th class="n">Obunachi</th><th class="n">Moslik</th><th>Qayerdan</th><th></th></tr></thead><tbody>${list.slice(0, 200).map(x =>
      `<tr><td data-l="Kanal"><a href="https://t.me/${esc(x.username)}" target="_blank" rel="noopener noreferrer">${esc(x.title || x.username)}</a><div class="small mut">@${esc(x.username)}${x.reason ? ' · ' + esc(x.reason) : ''}</div></td>
       <td data-l="Turi" class="small">${esc(x.category_uz || '')}${x.is_competitor ? ' · <b>raqobatchi</b>' : ''}</td><td class="n num" data-l="Obunachi">${fmtN(x.subscribers)}</td>
       <td class="n num" data-l="Moslik">${x.relevance != null ? Math.round(x.relevance * 100) + '%' : '—'}</td><td data-l="Qayerdan" class="small">${esc(x.discovered_from || '')}</td>
       <td data-l="">${opts.post ? `${x.status !== 'active' ? `<button class="btn btn-o btn-sm" data-ch="${esc(x.username)}" data-st="active" title="Kuzatish">✅</button>` : ''}${x.status !== 'rejected' ? `<button class="btn btn-o btn-sm" data-ch="${esc(x.username)}" data-st="rejected" title="Kuzatmaslik">❌</button>` : ''}${!x.is_competitor ? `<button class="btn btn-o btn-sm" data-ch="${esc(x.username)}" data-comp="1" title="Raqobatchi deb belgilash">🏪</button>` : ''}` : ''}</td></tr>`).join('')}</tbody></table></div>${list.length > 200 ? `<p class="small mut">Yana ${list.length - 200} ta…</p>` : ''}` : `<p class="small mut">Bu ro'yxat bo'sh.</p>`;
  }
  function renderTg() {
    const t = (data.channels || {}).tg_account || {};
    $('pzTgSum').textContent = t.connected ? `📡 Telegram akkaunt ulangan${t.me ? ': ' + t.me : ''}` : "📡 Telegram akkaunt — kanal qidirish (ulanmagan)";
    if (t.connected) {
      $('pzTg').innerHTML = `<p class="small" style="margin:8px 0">✅ Ulangan: <b>${esc(t.me || '')}</b> ${esc(t.phone || '')}. Har kuni 05:30 da Telegram qidiruvi (kalit so'zlar) va faol kanallarga «o'xshash kanallar» olinadi.
        ${t.last_run_at ? `Oxirgi ish: ${esc(String(t.last_run_at).slice(0, 16).replace('T', ' '))}.` : ''} ${t.last_error ? `<span style="color:var(--red)">Xato: ${esc(t.last_error)}</span>` : ''}</p>
        <button class="btn btn-o btn-sm" data-tg="logout">Uzish</button>`;
      return;
    }
    $('pzTg').innerHTML = `<div class="small" style="margin:8px 0;max-width:80ch">
        <p style="margin:0 0 6px">Telegram'ning o'z qidiruvi va «o'xshash kanallar» tavsiyasi faqat oddiy foydalanuvchi akkaunti orqali ishlaydi (bot qila olmaydi). Shuning uchun <b>alohida</b> akkaunt ulanadi — shaxsiy raqamingizni ishlatmang.</p>
        <ol style="margin:0 0 6px 18px;padding:0"><li>Alohida raqam bilan Telegram akkaunt oching.</li><li>Shu akkaunt bilan <a href="https://my.telegram.org" target="_blank" rel="noopener noreferrer">my.telegram.org</a> → «API development tools» → ilova yarating: <b>api_id</b> va <b>api_hash</b> ni oling.</li>
        <li>Pastga kiriting va «Kod yuborish» bosing — kod o'sha akkauntning Telegram ilovasiga keladi.</li><li>Kodni <b>faqat shu yerga</b> yozing (botga yoki birovga yuborsangiz, Telegram kodni bekor qiladi).</li></ol>
        <p class="mut" style="margin:0">Sessiya bazada shifrlangan saqlanadi va bu sahifaga qaytmaydi. Akkaunt hech kimga yozmaydi va hech qayerga a'zo bo'lmaydi — faqat qidiradi.</p></div>
      <div class="pz-fin" style="grid-template-columns:repeat(auto-fit,minmax(160px,1fr))">
        <div><label for="pzTgId">api_id</label><input id="pzTgId" inputmode="numeric" autocomplete="off"></div>
        <div><label for="pzTgHash">api_hash</label><input id="pzTgHash" autocomplete="off" spellcheck="false"></div>
        <div><label for="pzTgPhone">Telefon raqami</label><input id="pzTgPhone" placeholder="+998 90 123 45 67" autocomplete="off"></div>
      </div>
      <button class="btn btn-o btn-sm" data-tg="start">Kod yuborish</button>
      <div id="pzTgCode" style="margin-top:10px;${t.pending ? '' : 'display:none'}">
        <div class="pz-fin" style="grid-template-columns:repeat(auto-fit,minmax(160px,1fr))">
          <div><label for="pzTgC">Telegram kodi</label><input id="pzTgC" inputmode="numeric" autocomplete="one-time-code"></div>
          <div><label for="pzTgPw">2 bosqichli parol (bo'lsa)</label><input id="pzTgPw" type="password" autocomplete="off"></div>
        </div>
        <button class="btn btn-p btn-sm" data-tg="code">Ulash</button>
      </div>
      <p class="small" id="pzTgMsg" style="margin:8px 0 0"></p>`;
  }
  el.querySelector('#pzTgBox').addEventListener('click', async e => {
    const b = e.target.closest('button[data-tg]'); if (!b || !opts.post) return;
    const msg = t => { const m = $('pzTgMsg'); if (m) m.textContent = t; };
    b.disabled = true;
    try {
      if (b.dataset.tg === 'start') {
        const r = await opts.post('/admin/api/tg-account/start', {api_id: $('pzTgId').value, api_hash: $('pzTgHash').value, phone: $('pzTgPhone').value});
        $('pzTgCode').style.display = ''; msg(`Kod ${r.phone || ''} akkauntining Telegram ilovasiga yuborildi (10 daqiqa amal qiladi).`);
      } else if (b.dataset.tg === 'code') {
        const r = await opts.post('/admin/api/tg-account/code', {code: $('pzTgC').value, password: $('pzTgPw').value});
        if (r.need_password) msg("Bu akkauntda 2 bosqichli parol bor — uni ham kiriting va «Ulash» bosing.");
        else { ((data.channels = data.channels || {}).tg_account = {connected: true, me: r.me}); renderTg(); }
      } else if (b.dataset.tg === 'logout') {
        await opts.post('/admin/api/tg-account/logout', {}); (data.channels = data.channels || {}).tg_account = {connected: false}; renderTg();
      }
    } catch (err) { msg(err.message || String(err)); }
    b.disabled = false;
  });
  el.querySelector('#pzChCard').addEventListener('click', async e => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.chf) { chFilter = b.dataset.chf; renderChannels(); return; }
    if (!opts.post) return;
    try {
      if (b.id === 'pzChRun') {
        b.disabled = true; const r = await opts.post('/admin/api/channels/run', {});
        $('pzChSt').textContent = r && r.busy ? 'Allaqachon qidirilmoqda…' : "Qidirilmoqda (bir necha daqiqa). Sahifani keyinroq yangilang.";
      } else if (b.dataset.ch) {
        b.disabled = true;
        const body = b.dataset.st ? {status: b.dataset.st} : {competitor: b.dataset.comp === '1'};
        await opts.post('/admin/api/channels/' + b.dataset.ch, body);
        const ch = data.channels || {}, all = [...(ch.channels || []), ...(ch.competitors || [])];
        all.filter(x => x.username === b.dataset.ch).forEach(x => { if (body.status) x.status = body.status; if ('competitor' in body) x.is_competitor = body.competitor; });
        if ('competitor' in body && !body.competitor) ch.competitors = (ch.competitors || []).filter(x => x.username !== b.dataset.ch);
        renderChannels();
      }
    } catch (err) { b.disabled = false; $('pzChSt').textContent = err.message || String(err); }
  });
  const pctN = v => v == null ? '—' : (v > 0 ? '+' : '') + Math.round(v * 100) + '%';
  const probTag = p => p == null ? '<span class="small mut">—</span>' : `<span class="pz-tag ${p >= .65 ? 'pz-ok' : p <= .35 ? 'pz-bad' : 'pz-warn'}">${Math.round(p * 100)}%</span>`;
  function renderGp() {
    const ia = data.internal || {}, gp = ia.growth_points || [];
    $('pzGp').innerHTML = ia.error ? `<li><p class="small" style="color:var(--red)">O'qilmadi: ${esc(ia.error)}</p></li>` : gp.length ? gp.map(g =>
      `<li><h3>${esc(g.title)} <span class="pz-tag ${g.kind === 'stock' || /tushish|pasay|past|yuqori|sekin/.test(g.title) ? 'pz-warn' : 'pz-ok'}">${Math.round(g.p * 100)}% ehtimol</span></h3>
        <p class="small mut" style="margin:2px 0">${esc(g.fact)}</p><p>${esc(g.action)}${g.value ? ` <span class="small mut">(taxminiy ta'sir ≈ ${fmt(g.value)} so'm / 4 hafta)</span>` : ''}</p></li>`).join('')
      : `<li><p class="small mut">Hozircha aniq tavsiya yo'q — ma'lumot yig'ilmoqda.</p></li>`;
  }
  let iaTab = 'products';
  function renderIa() {
    const ia = data.internal || {};
    if (ia.error || ia.empty) { $('pzIa').innerHTML = `<p class="small mut">${esc(ia.error || "Hali buyurtma yo'q")}</p>`; $('pzIaTabs').innerHTML = ''; return; }
    const tabs = {products: 'Mahsulotlar', ...(ia.dims || {}), ops: 'Haftalik operatsiyalar'};
    $('pzIaTabs').innerHTML = Object.entries(tabs).map(([k, t]) => `<button data-ia="${k}" class="${k === iaTab ? 'on' : ''}">${esc(t)}</button>`).join('');
    const mln = v => v == null ? '—' : fmt(v);
    if (iaTab === 'products') {
      $('pzIa').innerHTML = `<div class="pz-scroll"><table class="pz-stack"><thead><tr><th>Mahsulot</th><th class="n">Oxirgi 4 hafta</th><th class="n">O'zgarish</th><th class="n">Ulushi</th><th class="n">O'sish ehtimoli</th><th class="n">Marja</th><th class="n">Qoldiq yetadi</th></tr></thead><tbody>${(ia.products || []).map(r =>
        `<tr><td data-l="Mahsulot">${esc(r.name)}</td><td class="n num" data-l="4 hafta">${mln(r.last4)}</td><td class="n num" data-l="O'zgarish">${pctN(r.change)}</td><td class="n num" data-l="Ulushi">${Math.round(r.share * 100)}%</td>
         <td class="n" data-l="O'sish ehtimoli">${probTag(r.p_up)}</td><td class="n num" data-l="Marja">${r.margin != null ? Math.round(r.margin * 100) + '%' : '—'}</td>
         <td class="n num" data-l="Qoldiq">${r.days_left != null ? (r.days_left < 10 ? `<b style="color:var(--red)">${Math.round(r.days_left)} kun</b>` : Math.round(r.days_left) + ' kun') : (r.stock === 0 ? '<b style="color:var(--red)">tugagan</b>' : '—')}</td></tr>`).join('')}</tbody></table></div>`;
    } else if (iaTab === 'ops') {
      $('pzIa').innerHTML = `<div class="pz-scroll"><table class="pz-stack"><thead><tr><th>Hafta</th><th class="n">Buyurtma</th><th class="n">Tushum</th><th class="n">O'rtacha chek</th><th class="n">Bekor qilingan</th><th class="n">Yetkazish (mediana)</th><th class="n">Qaytgan mijoz</th></tr></thead><tbody>${(ia.ops || []).slice().reverse().map(o =>
        `<tr><td data-l="Hafta">${esc(wlabY(toD(o.week)))}</td><td class="n num" data-l="Buyurtma">${o.orders}</td><td class="n num" data-l="Tushum">${fmt(o.revenue)}</td><td class="n num" data-l="O'rtacha chek">${o.aov != null ? fmt(o.aov) : '—'}</td>
         <td class="n num" data-l="Bekor">${o.cancel_rate != null ? Math.round(o.cancel_rate * 100) + '%' : '—'}</td><td class="n num" data-l="Yetkazish">${o.delivery_hours != null ? Math.round(o.delivery_hours) + ' soat' : '—'}</td>
         <td class="n num" data-l="Qaytgan">${o.repeat_share != null ? Math.round(o.repeat_share * 100) + '%' : '—'}</td></tr>`).join('')}</tbody></table></div>`;
    } else {
      const rows = (ia.segments || {})[iaTab] || [];
      $('pzIa').innerHTML = rows.length ? `<div class="pz-scroll"><table class="pz-stack"><thead><tr><th>${esc(tabs[iaTab])}</th><th class="n">Oxirgi 4 hafta</th><th class="n">O'zgarish</th><th class="n">Ulushi (8 hafta)</th><th class="n">O'sish ehtimoli</th><th class="n">Keyingi 4 hafta (80%)</th></tr></thead><tbody>${rows.map(r =>
        `<tr><td data-l="Nomi">${esc(r.name)}</td><td class="n num" data-l="4 hafta">${mln(r.last4)}</td><td class="n num" data-l="O'zgarish">${pctN(r.change)}</td><td class="n num" data-l="Ulushi">${Math.round(r.share * 100)}%</td>
         <td class="n" data-l="Ehtimol">${probTag(r.p_up)}</td><td class="n num small" data-l="Keyingi 4 hafta">${r.next4 != null ? `${fmt(r.next4)} <span class="mut">(${fmt(r.next4_p10)}–${fmt(r.next4_p90)})</span>` : '—'}</td></tr>`).join('')}</tbody></table></div>` : `<p class="small mut">Ma'lumot yo'q.</p>`;
    }
  }
  el.querySelector('#pzIaCard').addEventListener('click', e => { const b = e.target.closest('button[data-ia]'); if (b) { iaTab = b.dataset.ia; renderIa(); } });
  let postTab = 'kinds';
  function renderPosts() {
    const d = data.posts || {};
    if (d.error) { $('pzPost').innerHTML = `<p class="small" style="color:var(--red)">O'qilmadi: ${esc(d.error)}</p>`; return; }
    const lf = v => v == null ? '—' : `<span style="color:${v >= 0 ? 'var(--green)' : 'var(--red)'}">${v >= 0 ? '+' : ''}${Math.round(v * 100)}%</span>`;
    const mem = d.members_now != null ? `${d.members_now}${d.members_7d != null ? ` (7 kunda ${d.members_now - d.members_7d >= 0 ? '+' : ''}${d.members_now - d.members_7d})` : ''}` : "yozilmoqda";
    $('pzPostHead').innerHTML = `<div class="pz-kpis" style="margin:4px 0 4px"><div class="pz-kpi"><span class="small mut">Kanal obunachilari</span><b class="num">${esc(String(mem))}</b><span class="small">har soatda yoziladi</span></div>
      <div class="pz-kpi"><span class="small mut">Instagram obunachilari</span><b class="num">${d.ig_followers != null ? d.ig_followers : '—'}</b><span class="small">${d.ig_insights ? 'kunlik yangi obunachilar bor' : "kunlik yangi obunachi uchun Meta'da insights ruxsati kerak"}</span></div>
      <div class="pz-kpi"><span class="small mut">Tahlil qilingan postlar</span><b class="num">${(d.tg || []).length + (d.ig || []).length}</b><span class="small">kanal ${(d.tg || []).length} · Instagram ${(d.ig || []).length}</span></div></div>`;
    $('pzPostTabs').innerHTML = Object.entries({kinds: "Post turlari", tg: 'Telegram kanal', ig: 'Instagram'}).map(([k, t]) => `<button data-pt="${k}" class="${k === postTab ? 'on' : ''}">${t}</button>`).join('');
    if (postTab === 'kinds') {
      const block = (rows, title) => rows && rows.length ? `<h3 style="margin:8px 0 4px">${title}</h3><div class="pz-scroll"><table class="pz-stack"><thead><tr><th>Post turi</th><th class="n">Postlar</th><th class="n">Faollik (mediana)</th><th class="n">Faollik oshirish ehtimoli</th><th class="n">Ijobiy postlar</th></tr></thead><tbody>${rows.map(k =>
        `<tr><td data-l="Turi">${esc(k.name)}</td><td class="n num" data-l="Postlar">${k.posts}</td><td class="n num" data-l="Yangi">${lf(k.users_lift)}</td><td class="n" data-l="Ehtimol">${k.p_up == null ? `<span class="small mut">ma'lumot kam (${k.days || 0} kun)</span>` : probTag(k.p_up)}</td><td class="n num" data-l="Ijobiy">${Math.round(k.positive_share * 100)}%</td></tr>`).join('')}</tbody></table></div>` : '';
      $('pzPost').innerHTML = (block(d.tg_kinds, 'Telegram kanal') + block(d.ig_kinds, 'Instagram')) || `<p class="small mut">Postlar hali yig'ilmoqda (birinchi yig'ish bot ishga tushgandan ~3 daqiqa keyin, keyin har 6 soatda).</p>`;
      return;
    }
    const rows = postTab === 'tg' ? (d.tg || []) : (d.ig || []);
    const metr = postTab === 'tg' ? ['users', 'bot', 'site', 'orders', 'members'] : ['users', 'ig_opens', 'site', 'orders'];
    const M = d.metrics || {};
    $('pzPost').innerHTML = rows.length ? `<div class="pz-scroll"><table class="pz-stack"><thead><tr><th>Post</th>${metr.map(m => `<th class="n">${esc(M[m] || m)}</th>`).join('')}<th class="n">Ta'sir ehtimoli</th></tr></thead><tbody>${rows.slice(0, 60).map(r => {
      const e = r.effects || {};
      const stat = postTab === 'tg' ? (r.views != null ? `${fmt(r.views)} ko'rish` : '') : `❤️ ${r.likes ?? '—'} · 💬 ${r.comments ?? '—'}${r.ig_new_followers != null ? ` · +${r.ig_new_followers} obunachi` : ''}`;
      return `<tr><td data-l="Post"><a href="${esc(r.url || '#')}" target="_blank" rel="noopener noreferrer">${esc((r.text || '').slice(0, 80) || '(rasm/video)')}</a>
          <div class="small mut">${esc(wlabY(Date.parse(String(r.posted_at).slice(0, 19) + 'Z')))} · ${esc((({retsept: 'Retsept', aksiya: 'Aksiya', fakt: 'Fakt', savol: 'Savol', top: 'TOP-10', mijoz: 'Mijoz fikri', mahsulot: 'Mahsulot'})[r.kind]) || 'Boshqa')} · ${esc(stat)}${r.overlap ? ` · ⚠️ yaqinida yana ${r.overlap} ta post` : ''}</div></td>
        ${metr.map(m => `<td class="n num" data-l="${esc(M[m] || m)}">${e[m] ? (m === 'members' ? `${e[m].actual >= 0 ? '+' : ''}${Math.round(e[m].actual)}` : lf(e[m].lift)) : '—'}</td>`).join('')}
        <td class="n" data-l="Ehtimol">${probTag(r.p_up)}</td></tr>`;
    }).join('')}</tbody></table></div><p class="small mut" style="margin:6px 0 0">Foiz — odatdagidan farq; ehtimol — post faollikni oshirgan bo'lish ehtimoli (yashil ≥ 65%, qizil ≤ 35%).</p>` : `<p class="small mut">Postlar hali yig'ilmoqda.</p>`;
  }
  el.querySelector('#pzPostCard').addEventListener('click', e => { const b = e.target.closest('button[data-pt]'); if (b) { postTab = b.dataset.pt; renderPosts(); } });
  function renderD3() {
    const d = data.d3 || {};
    if (d.error || !d.ready) { $('pzD3').innerHTML = `<p class="small mut">${esc(d.error || `Kunlik tarix hali qisqa (${d.days || 0} kun, 35 kerak).`)}</p>`; return; }
    const pc = v => v == null ? '—' : (v * 100).toFixed(0) + '%', top = (d.leaderboard || [])[0] || {};
    const dd = s => wlab(toD(s));
    $('pzD3').innerHTML = `<div class="pz-kpis" style="margin:4px 0 6px"><div class="pz-kpi"><span class="small mut">${esc(dd(d.window_start))} – ${esc(dd(d.window_end))}, bazaviy</span><b class="num">${fmt(d.p50)}</b><span class="small">80%: ${fmt(d.p10)} – ${fmt(d.p90)}</span></div>
        <div class="pz-kpi"><span class="small mut">Oxirgi 3 kun (haqiqiy)</span><b class="num">${fmt(d.last3)}</b><span class="small">${d.last3 ? pct(d.p50 / d.last3 - 1) + ' farq' : ''}</span></div></div>
      <p class="small" style="margin:0 0 6px">Eng aniq model: <b>${esc(d.best_name)}</b> — xatosi ${pc(top.score)} (${d.backtest_points} ta backtest nuqtasi${top.live_n ? `, ${top.live_n} ta jonli tekshiruv` : ''}).</p>
      <details><summary>3 kunlik modellar reytingi</summary><div class="pz-scroll"><table class="pz-stack"><thead><tr><th class="n">#</th><th>Model</th><th class="n">Backtest xatosi</th><th class="n">Jonli</th></tr></thead><tbody>${(d.leaderboard || []).map(r =>
        `<tr><td class="n num" data-l="#">${r.rank}</td><td data-l="Model">${esc(r.name)}</td><td class="n num" data-l="Backtest">${pc(r.bt_wape)}</td><td class="n num" data-l="Jonli">${r.live_n ? `${pc(r.live_wape)} <span class="small mut">(${r.live_n})</span>` : '—'}</td></tr>`).join('')}</tbody></table></div></details>
      <p class="small mut" style="margin:6px 0 0">Har kuni ertalab har model «bugundan 3 kun» prognozini saqlaydi; oyna tugagach haqiqiy sotuv bilan solishtiriladi — haftalik tekshiruvdan ~2 barobar tez natija.</p>`;
  }
  function renderSplit() {
    const s = data.split || {};
    if (!s.ready) { $('pzSplit').innerHTML = `<p class="small mut">Kamida 8 tugagan hafta kerak.</p>`; return; }
    const k = v => v == null ? '—' : Math.round(v / 1000) + ' ming';
    const parts = [['Xaridor (buyurtma) soni', s.delta_from_orders], ["O'rtacha chek", s.delta_from_aov], ['Katta buyurtmalar (ulgurji, ≥1,5 mln)', s.delta_from_large]].filter(x => x[1] != null);
    $('pzSplit').innerHTML = `<p class="small" style="margin:0 0 6px">Oxirgi 4 hafta oldingi 4 haftaga nisbatan: chakana buyurtmalar <b>${s.orders_prev4} → ${s.orders_last4}</b>, o'rtacha chek <b>${k(s.aov_prev4)} → ${k(s.aov_last4)}</b>. Katta buyurtmalar tushumning ${Math.round(s.large_share * 100)}% i.</p>
      <div class="pz-scroll"><table class="pz-stack"><thead><tr><th>O'zgarish qayerdan</th><th class="n">So'm</th></tr></thead><tbody>${parts.map(([n, v]) => `<tr><td data-l="Manba">${esc(n)}</td><td class="n num" data-l="So'm" style="color:${v >= 0 ? 'var(--green)' : 'var(--red)'}">${v >= 0 ? '+' : ''}${fmt(v)}</td></tr>`).join('')}</tbody></table></div>
      <details><summary>Haftalar bo'yicha</summary><div class="pz-scroll"><table class="pz-stack"><thead><tr><th>Hafta</th><th class="n">Chakana buyurtma</th><th class="n">O'rtacha chek</th><th class="n">Chakana</th><th class="n">Katta</th></tr></thead><tbody>${(s.rows || []).slice().reverse().map(r =>
        `<tr><td data-l="Hafta">${esc(wlabY(toD(r.week)))}</td><td class="n num" data-l="Buyurtma">${r.orders}</td><td class="n num" data-l="Chek">${k(r.aov)}</td><td class="n num" data-l="Chakana">${fmt(r.retail)}</td><td class="n num" data-l="Katta">${fmt(r.large)} <span class="small mut">(${r.large_orders})</span></td></tr>`).join('')}</tbody></table></div></details>
      <p class="small mut" style="margin:6px 0 0">Tushum = buyurtmalar soni × o'rtacha chek. Bu bo'laklar alohida modellar sifatida «🏆 Modellar reytingi»da ham sinaladi.</p>`;
  }
  function renderZoo() {
    const z = (data.tuning || {}).zoo;
    if (!z || !z.leaderboard) { $('pzZoo').innerHTML = `<p class="small mut">Reyting har kuni 07:00 da yoki «🔁 Hozir tekshirish va sozlash» bosilganda tuziladi.</p>`; return; }
    const pc = v => v == null ? '—' : (v * 100).toFixed(1) + '%';
    const sum4 = m => { const v = (z.future || {})[m]; return v ? v.slice(0, 4).reduce((a, b) => a + b, 0) : null; };
    const chosen = z.chosen || 'production', sc = z.scores || {};
    $('pzZoo').innerHTML = `<p class="small" style="margin:0 0 8px">${chosen === 'production' ? `Hozircha asosiy prognoz (A+B) eng yaxshisi yoki boshqalar undan 3% dan ko'p yaxshi emas — markaz o'zgarmadi.` : `Asosiy prognoz markazi <b>${esc((z.leaderboard.find(r => r.model === chosen) || {}).name || chosen)}</b> modeliga surildi: xato ${pc(sc.production)} → ${pc(sc.best)}.`}</p>
      <div class="pz-scroll"><table class="pz-stack"><thead><tr><th class="n">#</th><th>Model</th><th class="n">Backtest xatosi</th><th class="n">Jonli xato</th><th class="n">Ansambldagi ulushi</th><th class="n">Keyingi 4 hafta</th></tr></thead><tbody>${z.leaderboard.map(r =>
        `<tr${r.model === chosen ? ' style="background:var(--green-wash)"' : ''}><td class="n num" data-l="#">${r.rank}</td><td data-l="Model">${esc(r.name)}${r.model === chosen ? ' <span class="pz-tag pz-ok">tanlangan</span>' : ''}</td>
         <td class="n num" data-l="Backtest">${pc(r.bt_mape)}</td><td class="n num" data-l="Jonli">${r.live_n ? `${pc(r.live_mape)} <span class="small mut">(${r.live_n})</span>` : '—'}</td>
         <td class="n num" data-l="Ulushi">${r.weight ? Math.round(r.weight * 100) + '%' : '—'}</td><td class="n num" data-l="4 hafta">${sum4(r.model) != null ? fmt(sum4(r.model)) : '—'}</td></tr>`).join('')}</tbody></table></div>
      <p class="small mut" style="margin:8px 0 0">Backtest: oxirgi 12 nuqtadan 1–4 hafta oldinga. Jonli: har kungi suratlar, hafta tugagach (1–4 hafta oldin aytilganlari).</p>`;
  }
  function renderAi() {
    const sm = (data.tuning || {}).summary;
    if (!sm || sm.error || !sm.text) {
      $('pzAi').innerHTML = `<p class="small mut">${sm && sm.error ? esc(sm.error) + '. ' : ''}Xulosa har kuni 07:00 da yoziladi yoki pastdagi «🔁 Hozir tekshirish va sozlash» bosilganda.</p>`;
      return;
    }
    const bad = sm.unverified || [];
    $('pzAi').innerHTML = `<p class="small mut" style="margin:0 0 8px">${esc(sm.made_on || '')} · bazaviy ssenariy (slayderlar standart holatda) · faqat tizimdagi raqamlar, har raqam kod bilan tekshirildi</p>
      <div style="white-space:pre-wrap;line-height:1.6;max-width:85ch">${esc(sm.text)}</div>
      ${bad.length ? `<p class="small" style="color:var(--amber);margin:8px 0 0">⚠️ Manbada topilmagan raqamlar: ${bad.map(esc).join(', ')} — bularga ishonmang.</p>` : ''}`;
  }
  function renderAcc() {
    const acc = data.accuracy || {}, tu = data.tuning || {}, live = acc.live || {}, by = live.by_horizon || {};
    const pc = v => v == null ? '—' : (v * 100).toFixed(0) + '%';
    const mdl = tu.model || {}, sigs = tu.signals || {}, t = tu.tune || {};
    const head = acc.error ? `<p class="small" style="color:var(--red)">O'qilmadi: ${esc(acc.error)}</p>` :
      `<div class="pz-kpis" style="margin:6px 0 4px">
        <div class="pz-kpi"><span class="small mut">Suratlar</span><b class="num">${acc.snapshot_days || 0} kun</b><span class="small">${acc.first_snapshot ? acc.first_snapshot + ' dan' : "birinchisi ertaga 07:00 da"}</span></div>
        <div class="pz-kpi"><span class="small mut">Tekshirilgan prognozlar</span><b class="num">${live.points || 0}</b><span class="small">tugagan haftalar bo'yicha</span></div>
        <div class="pz-kpi"><span class="small mut">Xato, 1 hafta oldin</span><b class="num">${pc(by['1'] && by['1'].mape)}</b><span class="small">2–4 hafta: ${pc(by['2–4'] && by['2–4'].mape)}</span></div>
        <div class="pz-kpi"><span class="small mut">80% oraliq qamrovi</span><b class="num">${pc(by['1'] && by['1'].coverage)}</b><span class="small">maqsad ≈ 80%</span></div></div>`;
    const rows = Object.entries(by).map(([k, v]) => `<tr><td data-l="Necha hafta oldin">${esc(k)} hafta</td><td class="n num" data-l="Tekshiruv">${v.n}</td><td class="n num" data-l="Xato">${pc(v.mape)}</td><td class="n num" data-l="Qamrov">${pc(v.coverage)}</td><td class="n num" data-l="Siljish">${pct(Math.exp(v.bias) - 1)}</td></tr>`).join('');
    const now = R && !R.error ? `Hozirgi oraliq kengligi ×${R.k.toFixed(2)}${tu.k_live != null ? ` (backtest + jonli qamrov, jonli ulushi ${Math.round((tu.k_weight || 0) * 100)}%)` : ' (faqat backtest; jonli tekshiruv 20+ nuqtadan keyin qo\'shiladi)'}` : '';
    const tuneTxt = tu.updated_on ? `Oxirgi sozlash: ${esc(tu.updated_on)}. Yaqin haftalar og'irligi ${mdl.half_life_weeks || cfg.model.half_life_weeks} hafta, trend so'nishi ${mdl.trend_damping || cfg.model.trend_damping}, bitta signal kuchi ${((sigs.effect_per_signal != null ? sigs.effect_per_signal : (cfg.signals || {}).effect_per_signal || 0) * 100).toFixed(1)}%.${t.mape_before != null ? ` Backtest xatosi ${pc(t.mape_before)} → ${pc(t.mape_after)} (${t.grid} ta variant sinaldi).` : ''} Siljish tuzatmasi: ${pct(Math.exp(tu.bias || 0) - 1)}${(tu.drivers || tu.selected_drivers || []).length ? `. Drayverlar: ${(tu.selected_drivers || []).map(k => DRV[k] || k).join(', ')}` : ''}.` : "Hali sozlanmagan — birinchi kunlik ish 07:00 da yoki «Hozir tekshirish va sozlash» bilan.";
    $('pzAccBody').innerHTML = head + (rows ? `<div class="pz-scroll"><table class="pz-stack"><thead><tr><th>Necha hafta oldin aytilgan</th><th class="n">Tekshiruv</th><th class="n">Xato (MAPE)</th><th class="n">80% qamrov</th><th class="n">Siljish</th></tr></thead><tbody>${rows}</tbody></table></div>` :
      `<p class="small mut">Tekshiruv birinchi surat olingan haftaning oxirida (dushanba) boshlanadi. Shundan keyin bu yerda har bir prognoz qanchalik to'g'ri chiqqani ko'rinadi.</p>`) +
      `<p class="small" style="margin:8px 0 0">${tuneTxt} ${esc(now)}</p>`;
    $('pzAccHist').innerHTML = (acc.history || []).length ? `<div class="pz-scroll"><table class="pz-stack"><thead><tr><th>Kun</th><th>Parametrlar</th><th class="n">Backtest xatosi</th><th class="n">Jonli nuqta</th><th class="n">k / siljish</th></tr></thead><tbody>${acc.history.slice(0, 30).map(h => `<tr><td data-l="Kun">${esc(h.day)}</td><td data-l="Parametrlar" class="small">og'irlik ${h.model && h.model.half_life_weeks || '—'} hf, so'nish ${h.model && h.model.trend_damping || '—'}, signal ${h.signals && h.signals.effect_per_signal != null ? (h.signals.effect_per_signal * 100).toFixed(1) + '%' : '—'}${(h.drivers || []).length ? ', ' + h.drivers.map(k => DRV[k] || k).join(', ') : ''}</td><td class="n num" data-l="Backtest">${pc(h.bt_mape)}</td><td class="n num" data-l="Jonli">${h.live_points || 0}</td><td class="n num" data-l="k / siljish">${h.k_live != null ? '×' + h.k_live.toFixed(2) : '—'} / ${pct(Math.exp(h.bias || 0) - 1)}</td></tr>`).join('')}</tbody></table></div>` : '<p class="small mut">Hali tarix yo\'q.</p>';
    drawAcc();
  }
  function drawAcc() {
    const s = $('pzAccSvg'), W = s.clientWidth, H = s.clientHeight, tr = ((data.accuracy || {}).trend || []).filter(x => x.h1 != null || x.h4 != null);
    if (!W || !H) return;
    if (tr.length < 2) { s.innerHTML = `<text x="8" y="24" fill="var(--ink-2)" font-size="13">Xato grafigi kamida 2 ta tekshirilgan haftadan keyin chiqadi</text>`; return; }
    const L = 34, Rr = 10, T = 10, B = 24, mx = Math.max(.1, ...tr.map(x => Math.max(x.h1 || 0, x.h4 || 0))) * 1.1;
    const X = i => L + i * (W - L - Rr) / Math.max(1, tr.length - 1), Y = v => T + (1 - v / mx) * (H - T - B);
    let g = '';
    for (let i = 0; i <= 3; i++) { const v = mx * i / 3; g += `<line x1="${L}" x2="${W - Rr}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--line)"/><text x="${L - 6}" y="${Y(v) + 4}" text-anchor="end" font-size="11" fill="var(--ink-3)">${Math.round(v * 100)}%</text>`; }
    const line = (k, c, dash) => { const pts = tr.map((x, i) => x[k] != null ? `${X(i)},${Y(x[k])}` : null).filter(Boolean); return pts.length ? `<polyline fill="none" stroke="${c}" stroke-width="2.2"${dash ? ' stroke-dasharray="5 4"' : ''} points="${pts.join(' ')}"/>` : ''; };
    g += line('h4', 'var(--ink-3)', true) + line('h1', 'var(--accent)', false);
    const stp = Math.max(1, Math.ceil(tr.length / 6));
    for (let i = 0; i < tr.length; i += stp) if (X(i) + 18 <= W) g += `<text x="${X(i)}" y="${H - 6}" text-anchor="middle" font-size="11" fill="var(--ink-3)">${wlab(toD(tr[i].week))}</text>`;
    g += `<text x="${W - Rr}" y="${T + 10}" text-anchor="end" font-size="11" fill="var(--accent)">— 1 hafta oldin</text><text x="${W - Rr}" y="${T + 24}" text-anchor="end" font-size="11" fill="var(--ink-3)">- - 4 hafta oldin</text>`;
    s.innerHTML = g;
  }
  el.querySelector('#pzAccCard').addEventListener('click', async e => {
    const b = e.target.closest('#pzAccRun'); if (!b || !opts.post) return;
    b.disabled = true; $('pzAccSt').textContent = "Tekshirilmoqda va sozlanmoqda (≈ 1 daqiqa)…";
    try {
      await opts.post('/admin/api/forecast/daily-run', {});
      setTimeout(async () => { try { const d = await opts.reload(); if (d) { data.tuning = d.tuning; data.accuracy = d.accuracy; BT.delete(data); go(); $('pzAccSt').textContent = 'Yangilandi'; } } catch (err) { $('pzAccSt').textContent = err.message; } b.disabled = false; }, 60000);
    } catch (err) { $('pzAccSt').textContent = err.message || String(err); b.disabled = false; }
  });
  function renderDrv() {
    const sel = (R && R.sel) || {tried: [], ex: [], cands: []}, f = R && R.f, tu = data.tuning || {};
    const pc = v => (v * 100).toFixed(1) + '%', rows = [];
    const tried = Object.fromEntries((sel.tried || []).map(t => [t.k, t.mape]));
    Object.keys(DRV).forEach(k => {
      if (sel.ex.includes(k)) rows.push([DRV[k], 'ok', "✅ isbotlangan, modelda", `Backtest xatosi ${pc(sel.base)} → ${pc(tried[k] != null ? tried[k] : sel.best)} (shu omil bilan)`]);
      else if (k in tried) { const st = (sel.tried.find(t => t.k === k) || {}).stable; rows.push([DRV[k], 'bad', "❌ isbotlanmagan", `Xato ${pc(sel.base)} → ${pc(tried[k])}: ${tried[k] >= sel.base ? "kamaymadi" : st === false ? "kamaydi, lekin barqaror emas (backtest'ning faqat bir yarmida) — tasodif bo'lishi mumkin" : 'kamaydi, lekin 3% dan kam'} — asosiy prognozga kirmadi, reytingda kuzatiladi`]); }
      else rows.push([DRV[k], 'warn', "⏳ ma'lumot yetarli emas", "Kamida 8 haftalik o'zgaruvchan ma'lumot kerak — yig'ilmoqda"]);
    });
    if (f && f.A.useP) rows.push(['Aksiya (chegirma ulushi)', 'ok', '✅ tarixdan o\'lchangan', `Chegirmali hafta sotuvni ≈ ${Math.exp(f.A.bp).toFixed(1)} barobar oshirgan (buyurtmalardan)`]);
    const per = (cfg.signals || {}).effect_per_signal;
    rows.push(['Tashqi signallar (yangiliklar)', per ? 'warn' : 'bad', per ? '🔎 AI bahosi, kuchi backtest bilan' : "❌ hozircha kuchi 0", per ? `Bitta signal kuchi ${pc(per)} — kunlik sozlash tarixdagi signallar bilan tanlagan` : "Kunlik sozlash tarixda signallar xatoni kamaytirmaganini ko'rdi"]);
    rows.push(['Ramazon', 'warn', '📘 soha taxmini', `+${Math.round((cfg.industry.ram || 0) * 100)}% — tarixda hali Ramazon yo'q, 2027 Ramazonidan keyin o'lchanadi`]);
    ['fx', 'inf', 'price', 'ads', 'comp', 'dem'].forEach(k => rows.push([NM[k], 'warn', "📘 taxmin, «Agar…» uchun", "Soha bo'yicha boshlang'ich elastiklik; standart prognozda 0. Haqiqiy kurslar yuqorida alohida sinaladi"]));
    const tag = {ok: 'pz-ok', bad: 'pz-bad', warn: 'pz-warn'};
    $('pzDrv').innerHTML = (sel.base ? '' : `<p class="small mut">Backtest uchun tarix hali qisqa.</p>`) +
      `<div class="pz-scroll"><table class="pz-stack"><thead><tr><th>Omil</th><th>Holat</th><th>Fakt</th></tr></thead><tbody>${rows.map(([n, c, st, fact]) =>
        `<tr><td data-l="Omil">${esc(n)}</td><td data-l="Holat"><span class="pz-tag ${tag[c]}">${esc(st)}</span></td><td data-l="Fakt" class="small">${esc(fact)}</td></tr>`).join('')}</tbody></table></div>
      <p class="small mut" style="margin:8px 0 0">Yig'ilmaydi va hisobga olinmaydi (mavzuga aloqasi yo'q): kommunal va isitish, benzin va yoqilg'i, sport, siyosat, ob-havo, mashhurlarning ovqatga aloqasi yo'q yangiliklari.${tu.updated_on ? ` Oxirgi kunlik tekshiruv: ${esc(tu.updated_on)}.` : ''}</p>`;
  }
  const SIGF = {all: 'Hammasi', used: 'Hisobga olingan', wait: 'Tasdiq kutmoqda', up: 'Ijobiy', down: 'Salbiy', no: 'Rad etilgan'};
  let sigFilter = 'all', sigShown = 40, polling = false;
  const sigAuto = () => { const sc = cfg.signals || {}; return sc.auto_confidence != null ? sc.auto_confidence : .7; };
  const sigState = x => x.status === 'accepted' ? 'used' : x.status === 'rejected' ? 'no' : (x.confidence != null && x.confidence >= sigAuto()) ? 'auto' : 'wait';
  function renderSignals() {
    const box = data.signals || {}, all = box.signals || [], ac = sigAuto();
    const st = all.map(sigState), used = st.filter(v => v === 'used' || v === 'auto').length;
    const effect = R && !R.error ? (R.tor.find(t => t.k === 'news') || {v: 0}).v : 0;
    const srcs = box.sources || [], bad = srcs.filter(x => x.error_at && (!x.ok_at || x.error_at > x.ok_at)).length;
    const lastOk = srcs.map(x => x.ok_at).filter(Boolean).sort().pop();
    const stale = !lastOk || Date.now() - Date.parse(String(lastOk).slice(0, 19) + 'Z') > 2 * DAY;
    $('pzSigHead').innerHTML = box.error ? `<p class="small" style="color:var(--red)">Signallar o'qilmadi: ${esc(box.error)}</p>` :
      `<div class="pz-kpis" style="margin:6px 0 4px"><div class="pz-kpi"><span class="small mut">Tegishli signallar</span><b class="num">${all.length}</b><span class="small">${box.pending || 0} tasi hali baholanmagan</span></div>
       <div class="pz-kpi"><span class="small mut">Prognozga kirgan</span><b class="num">${used}</b><span class="small">✅ ${st.filter(v => v === 'used').length} · 🤖 ${st.filter(v => v === 'auto').length} (ishonch ≥ ${Math.round(ac * 100)}%)</span></div>
       <div class="pz-kpi"><span class="small mut">Prognozga ta'siri</span><b class="num">${pct(effect)}</b><span class="small">keyingi ${R && R.T ? R.T : ''} hafta jamiga</span></div>
       <div class="pz-kpi"><span class="small mut">AI sarfi bugun</span><b class="num">$${(box.spent_today || 0).toFixed(2)}</b><span class="small">chegara $${(box.budget || 0).toFixed(2)}/kun</span></div></div>
       <div class="pz-acts" style="margin-top:4px"><button class="btn btn-o btn-sm" id="pzSigRun"${opts.post ? '' : ' disabled'}>🔄 Hozir yangilash</button>
       <span class="small ${stale ? '' : 'mut'}" id="pzSigSt" ${stale ? 'style="color:var(--amber)"' : ''}>${box.running ? 'Yangilanmoqda…' : lastOk ? `Oxirgi o'qish: ${new Date(Date.parse(String(lastOk).slice(0, 19) + 'Z')).toLocaleString('uz')}${stale ? ' — eskirgan' : ''}` : "Hali o'qilmagan — «Hozir yangilash» bosing yoki ertalabgacha kuting"}${bad ? ` · ${bad} ta manba xato bermoqda` : ''}</span></div>`;
    $('pzSigChips').innerHTML = Object.entries(SIGF).map(([k, t]) => `<button data-f="${k}" class="${k === sigFilter ? 'on' : ''}">${t}</button>`).join('');
    const pass = (x, s) => sigFilter === 'all' || (sigFilter === 'used' && (s === 'used' || s === 'auto')) || (sigFilter === 'wait' && s === 'wait') || (sigFilter === 'no' && s === 'no') || (sigFilter === 'up' && x.direction > 0) || (sigFilter === 'down' && x.direction < 0);
    const list = all.map((x, i) => [x, st[i]]).filter(([x, s]) => pass(x, s));
    const tag = {used: ['pz-ok', '✅ hisobga olingan'], auto: ['pz-ok', '🤖 avto'], wait: ['pz-warn', '⏳ tasdiq kutmoqda'], no: ['pz-bad', '❌ rad etilgan']};
    $('pzSigList').innerHTML = list.slice(0, sigShown).map(([x, s]) => {
      const d = x.direction || 0, cls = d > .05 ? 'up' : d < -.05 ? 'dn' : 'zero', arrow = d > .05 ? '▲' : d < -.05 ? '▼' : '•';
      const when = x.published_at ? wlabY(Date.parse(String(x.published_at).slice(0, 19) + 'Z')) : '';
      return `<li><span class="dir ${cls}" title="yo'nalish ${d.toFixed(2)}">${arrow}</span><div><a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.title)}</a>
        <div class="meta">${esc(when)} · ${esc(x.source)} · ${esc(x.topic_uz || '')} · kuch ${Math.round((x.strength || 0) * 100)}% · ishonch ${Math.round((x.confidence || 0) * 100)}% · ${x.horizon_weeks || '?'} hafta</div>
        ${x.note ? `<div class="small">${esc(x.note)}</div>` : ''}<span class="pz-tag ${tag[s][0]}" style="margin-top:4px">${tag[s][1]}</span></div>
        <div class="acts">${opts.post ? `<button class="btn btn-o btn-sm" data-sid="${x.id}" data-st="accepted" title="Prognozda hisobga ol">✅</button><button class="btn btn-o btn-sm" data-sid="${x.id}" data-st="rejected" title="Hisobga olma">❌</button>${x.status !== 'new' ? `<button class="btn btn-o btn-sm" data-sid="${x.id}" data-st="new" title="AI bahosiga qaytar">↺</button>` : ''}` : ''}</div></li>`;
    }).join('') || `<li><span></span><span class="small mut">${all.length ? "Bu filtrda signal yo'q." : "Hali signal yo'q. Birinchi o'qish ertalab bo'ladi yoki «Hozir yangilash» bosing."}</span><span></span></li>`;
    $('pzSigMore').innerHTML = list.length > sigShown ? `<button class="btn btn-o btn-sm" id="pzSigMoreBtn" style="margin-top:8px">Yana ${Math.min(40, list.length - sigShown)} ta (jami ${list.length})</button>` : '';
    const custom = box.custom || [];
    $('pzSrcSum').textContent = `Manbalar: ${srcs.length} ta${bad ? `, ${bad} tasi xato` : ''}${custom.length ? `, siz qo'shgan ${custom.length} ta` : ''}`;
    $('pzSrc').innerHTML = `<div class="pz-scroll"><table class="pz-stack"><thead><tr><th>Manba</th><th>Oxirgi o'qish</th><th class="n">Yozuv</th><th>Holat</th></tr></thead><tbody>${srcs.map(x => {
      const err = x.error_at && (!x.ok_at || x.error_at > x.ok_at), cu = custom.find(c => `${c.kind}:${c.value}` === x.key);
      return `<tr><td data-l="Manba">${esc(x.name || x.key)}${cu && opts.post ? ` <button class="btn btn-o btn-sm" data-del="${cu.id}" title="O'chirish">✕</button>` : ''}</td><td data-l="Oxirgi o'qish" class="small">${x.ok_at ? esc(String(x.ok_at).slice(0, 16).replace('T', ' ')) : '—'}</td><td class="n num" data-l="Yozuv">${x.items || 0}</td><td data-l="Holat">${err ? `<span class="pz-tag pz-bad">xato</span> <span class="small">${esc(x.error || '')}</span>` : '<span class="pz-tag pz-ok">ishlayapti</span>'}</td></tr>`;
    }).join('') || '<tr><td colspan="4" class="small mut">Hali o\'qilmagan</td></tr>'}</tbody></table></div>`;
  }
  async function reloadSignals() {
    if (!opts.reload) return;
    try { const d = await opts.reload(); if (d && d.signals) { data.signals = d.signals; go(); } } catch (e) { /* keyingi safar */ }
  }
  function pollSignals(n) {
    if (polling && n === 10) return; polling = true;
    setTimeout(async () => { await reloadSignals(); if (data.signals && data.signals.running && n > 0) pollSignals(n - 1); else polling = false; }, 20000);
  }
  el.querySelector('#pzSigCard').addEventListener('click', async e => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.f) { sigFilter = b.dataset.f; sigShown = 40; renderSignals(); return; }
    if (b.id === 'pzSigMoreBtn') { sigShown += 40; renderSignals(); return; }
    if (!opts.post) return;
    try {
      if (b.dataset.sid) {
        b.disabled = true; await opts.post('/admin/api/market-signals/' + b.dataset.sid, {status: b.dataset.st});
        const x = (data.signals.signals || []).find(v => String(v.id) === b.dataset.sid); if (x) x.status = b.dataset.st; go();
      } else if (b.id === 'pzSigRun') {
        b.disabled = true; const r = await opts.post('/admin/api/market-signals/run', {});
        $('pzSigSt').textContent = r && r.busy ? "Allaqachon yangilanmoqda…" : "Yangilanmoqda: manbalar o'qilib, AI baholayapti (1–3 daqiqa). Sahifa o'zi yangilanadi.";
        data.signals.running = true; pollSignals(10);
      } else if (b.dataset.del) {
        b.disabled = true; await opts.post(`/admin/api/market-signals/sources/${b.dataset.del}/delete`, {}); await reloadSignals();
      } else if (b.id === 'pzAddBtn') {
        b.disabled = true; $('pzAddMsg').textContent = '';
        try { await opts.post('/admin/api/market-signals/sources', {kind: $('pzAddKind').value, value: $('pzAddVal').value}); $('pzAddVal').value = ''; $('pzAddMsg').textContent = "Qo'shildi. Keyingi o'qishda (yoki «Hozir yangilash») hisobga olinadi."; await reloadSignals(); }
        catch (err) { $('pzAddMsg').textContent = err.message || String(err); }
        b.disabled = false;
      }
    } catch (err) { b.disabled = false; $('pzSigSt') && ($('pzSigSt').textContent = err.message || String(err)); }
  });
  function recs() {
    const {P, S, q, fut, tor, pD, f} = R, out = [];
    const MSG = {fx: ['Valyuta kursi eng katta bosim', "Import mahsulotlarni oldindan qat'iy narxli shartnoma bilan oling, mahalliy yetkazib beruvchilarni ko'paytiring, so'mdagi narxni tez yangilash tartibini joriy qiling."],
      inf: ['Inflyatsiya daromadni yeydi', "Xarid narxlarini har oy kuzating, sotuv narxini kichik qadamlar bilan moslang."],
      price: ["Narx o'zgarishi sotuvni kamaytiradi", "Talab narxga sezgir. Narxni bosqichma-bosqich, to'plam (set) va katta qadoq orqali oshiring."],
      ads: ['Reklamani qisqartirish sotuvni tushiradi', "Byudjetni to'liq kesmang: mijozni eng arzon olib kelayotgan kanalni (blogerlar, Instagram) saqlab qoling."],
      comp: ['Raqobat bosimi kuchli', "Doimiy mijozlar uchun Keto keshbek, tez yetkazish va maslahat sifatini kuchaytiring."],
      dem: ['Bozor talabi sekinlashmoqda', "Assortimentni yangilang, o'sayotgan segmentlarga (B2B, viloyatlarga pochta) o'ting."],
      promo: ['Aksiya kamaytirilsa sotuv tushadi', "Aksiyani butunlay to'xtatmang, chegirma o'rniga sovg'a yoki Keto bilan foydani saqlang."]};
    const s = [...tor].sort((a, b) => a.v - b.v), neg = s[0], pos = s[s.length - 1];
    if (neg.v < -.005) out.push([`${MSG[neg.k][0]} (${pct(neg.v)})`, MSG[neg.k][1]]);
    if (pos.v > .005) out.push([`Eng kuchli o'sish drayveri: ${NM[pos.k]} (${pct(pos.v)})`, pos.k === 'promo' ? "Aksiya sotuvni oshiradi, lekin chegirma marjani yeydi: aksiya haftasi foydasini alohida hisoblang." : "Resursni shu yo'nalishga ko'paytiring va natijani har hafta o'lchang."]);
    const act = (data.signals && data.signals.signals || []).filter(x => ['used', 'auto'].includes(sigState(x)));
    const score = x => (x.direction || 0) * (x.strength || 0) * (x.confidence || 0);
    const bestUp = act.filter(x => score(x) > 0).sort((a, b) => score(b) - score(a))[0], bestDn = act.filter(x => score(x) < 0).sort((a, b) => score(a) - score(b))[0];
    if (bestDn) out.push([`Tashqi xavf: ${bestDn.title.slice(0, 90)}`, (bestDn.note || '') + " Ta'sirini kamaytirish rejasini tuzing va signal o'zgarsa qayta ko'ring."]);
    if (bestUp) out.push([`Tashqi imkoniyat: ${bestUp.title.slice(0, 90)}`, (bestUp.note || '') + " Shu mavzuda kanal posti, bloger yoki reklama bilan foydalaning."]);
    const oos = (data.stock_now || []).filter(x => x.share > 0);
    if (oos.length) { const sh = oos.reduce((a, x) => a + x.share, 0); out.push([`Hozir tugagan: ${oos.slice(0, 4).map(x => x.name).join(', ')}${oos.length > 4 ? ` va yana ${oos.length - 4} ta` : ''}`, `Bu mahsulotlar sotuvning ≈ ${Math.round(sh * 100)}% ini beradi. Tezroq to'ldiring: tugagan haftalarda sotuv past bo'ladi va bu prognozga ham kiradi.`]); }
    const lastW = S[S.length - 1];
    if (lastW && lastW.promo > .05 && lastW.promo < .5) out.push([`O'tgan haftada chegirma tushumning ${Math.round(lastW.promo * (cfg.model.discount_unit || .1) * 100)}% i bo'ldi`, "Bu tizimdan avtomatik olinadi (mahsulot aksiyasi, bot chegirmasi, YANGI5). Prognoz shu odatdagi darajani kelajakka ham qo'yadi."]);
    if (f.A.useP && !P.promo) out.push([`Aksiya haftasi tarixda sotuvni ≈ ${Math.exp(f.A.bp).toFixed(1)} barobar oshirgan`, "«Aksiya haftalari» slayderini surib, kelgusi aksiyalarning ta'sirini ko'ring. Effekt tizimdagi barcha chegirmali haftalardan o'lchangan."]);
    if (pD > .2) out.push([`Pasayish xavfi: ${Math.round(pD * 100)}%`, "3 oylik qat'iy xarajatga teng zaxira yarating, ombor xaridini bosqichma-bosqich qiling."]);
    let iM = 0, im = 0; q.forEach((o, i) => { if (o.p50 > q[iM].p50) iM = i; if (o.p50 < q[im].p50) im = i; });
    out.push([`Eng yuqori hafta: ${wlabY(fut[iM].t)} (≈ ${fmt(q[iM].p50)} so'm)`, "Ombor, kuryer va reklamani 2–3 hafta oldin tayyorlang."]);
    out.push([`Eng past hafta: ${wlabY(fut[im].t)} (≈ ${fmt(q[im].p50)} so'm)`, "Shu haftaga aksiya yoki kanal posti rejalang, ortiqcha xaridni kechiktiring."]);
    const ram = fut.find(w => w.ram > 0);
    if (ram) out.push([`Ramazon: ${wlabY(ram.t)} haftasidan`, "Saharlik va iftorlik uchun keto to'plamlari, oldindan buyurtma va yetkazishni tayyorlang. Ta'sir hali taxmin: Ramazondan keyin haqiqiy raqam bilan aniqlashadi."]);
    if (S.length < 52) out.push([`Tarix hali ${S.length} hafta`, "Model yosh: oraliqlar keng. Har hafta yangi sotuv qo'shilgan sari aniqlik oshadi, bir yildan keyin yillik mavsumiylik ham o'rganiladi."]);
    return out;
  }
  function axisY(lo, hi, Y, L, W, Rr, n) {
    let g = ''; for (let i = 0; i <= n; i++) { const v = lo + (hi - lo) * i / n, y = Y(v); g += `<line x1="${L}" x2="${W - Rr}" y1="${y}" y2="${y}" stroke="var(--line)"/><text x="${L - 6}" y="${y + 4}" text-anchor="end" font-size="11" fill="var(--ink-3)">${(v / 1e6).toFixed(v < 1e7 ? 1 : 0)}</text>`; }
    return g;
  }
  function drawFan() {
    const s = $('pzFan'); if (!R || R.error) { s.innerHTML = ''; return; }
    const W = s.clientWidth, H = s.clientHeight; if (!W || !H) return;
    const sm = W < 520, hist = R.S.slice(sm ? -16 : -40), q = R.q, nh = hist.length, N = nh + q.length, L = sm ? 34 : 42, Rr = 10, T = 14, B = 28;
    const all = [...hist.map(p => p.raw), ...q.map(o => o.p90), ...q.map(o => o.p10)], lo = Math.max(0, Math.min(...all) * .85), hi = Math.max(...all) * 1.04;
    const X = i => L + i * (W - L - Rr) / (N - 1), Y = v => T + (hi - v) / (hi - lo) * (H - T - B), pts = [...hist, ...R.fut], cw = (W - L - Rr) / (N - 1);
    let g = '';
    pts.forEach((p, i) => { if (p.ram > 0) g += `<rect x="${X(i) - cw / 2}" y="${T}" width="${cw}" height="${H - T - B}" fill="var(--pz-ram)"/>`; });
    g += axisY(lo, hi, Y, L, W, Rr, 4);
    const i0 = nh - 1, v0 = hist[i0].raw, area = (a, b) => { let d = `M${X(i0)},${Y(v0)}`; q.forEach((o, h) => d += `L${X(nh + h)},${Y(o[a])}`); for (let h = q.length - 1; h >= 0; h--) d += `L${X(nh + h)},${Y(q[h][b])}`; return d + 'Z'; };
    g += `<path d="${area('p90', 'p10')}" fill="var(--pz-b1)"/><path d="${area('p75', 'p25')}" fill="var(--pz-b2)"/>`;
    g += `<line x1="${X(i0)}" x2="${X(i0)}" y1="${T}" y2="${H - B}" stroke="var(--ink-3)" stroke-dasharray="3 4"/><text x="${X(i0) + 6}" y="${T + 11}" font-size="11" fill="var(--ink-3)">Prognoz</text>`;
    g += `<polyline fill="none" stroke="var(--ink)" stroke-width="2" points="${hist.map((p, i) => X(i) + ',' + Y(p.raw)).join(' ')}"/>`;
    g += `<polyline fill="none" stroke="var(--accent)" stroke-width="2.6" points="${X(i0)},${Y(v0)} ${q.map((o, h) => X(nh + h) + ',' + Y(o.p50)).join(' ')}"/>`;
    pts.forEach((p, i) => { if (p.promo >= .5) g += `<text x="${X(i)}" y="${H - B - 3}" text-anchor="middle" font-size="10" fill="var(--accent)">▲</text>`; });
    const stp = Math.max(1, Math.ceil(N / (sm ? 5 : 10)));
    for (let i = 0; i < N; i += stp) { const x = X(i); if (x + 18 > W) continue; g += `<text x="${x}" y="${H - 8}" text-anchor="middle" font-size="11" fill="var(--ink-3)">${wlab(pts[i].t)}</text>`; }
    g += `<line id="pzHv" x1="0" x2="0" y1="${T}" y2="${H - B}" stroke="var(--red)" opacity="0"/><circle id="pzHc" r="4" fill="var(--red)" opacity="0"/>`;
    s.innerHTML = g;
    s.onpointermove = e => {
      const bx = s.getBoundingClientRect(), i = clamp(Math.round((e.clientX - bx.left - L) / cw), 0, N - 1), x = X(i), hv = $('pzHv'), hc = $('pzHc');
      hv.setAttribute('x1', x); hv.setAttribute('x2', x); hv.setAttribute('opacity', 1); hc.setAttribute('cx', x); hc.setAttribute('opacity', 1);
      const p = pts[i], camp = (data.campaigns || []).filter(c => toD(c.from) <= p.t + 6 * DAY && toD(c.to) >= p.t).map(c => c.kind + ': ' + c.name);
      const tags = (p.promo >= .5 ? ' · aksiya haftasi' : p.promo > .05 ? ` · chegirma ${Math.round(p.promo * (cfg.model.discount_unit || .1) * 100)}%` : '') + (p.ram > 0 ? ' · Ramazon' : '') + (camp.length ? ' · ' + camp.join(', ') : '');
      if (i < nh) { hc.setAttribute('cy', Y(p.raw)); $('pzRead').textContent = `${wlabY(p.t)} haftasi: haqiqiy sotuv ${fmt(p.raw)} so'm, ${p.orders} ta buyurtma${tags}`; }
      else { const o = q[i - nh]; hc.setAttribute('cy', Y(o.p50)); $('pzRead').textContent = `${wlabY(p.t)} haftasi: bazaviy ${fmt(o.p50)} so'm · 80% oraliq ${fmt(o.p10)} – ${fmt(o.p90)}${tags}`; }
    };
    s.onpointerleave = () => { $('pzHv').setAttribute('opacity', 0); $('pzHc').setAttribute('opacity', 0); };
  }
  function drawBt() {
    const s = $('pzBt'), W = s.clientWidth, H = s.clientHeight, b = R && !R.error && R.bt, hB = cfg.model.backtest_horizon;
    $('pzBtIntro').textContent = `Oxirgi haftalarni yashirib, model ularni faqat oldingi tarixdan ${hB} hafta oldinga bashorat qildi (${cfg.model.backtest_origins} ta boshlanish nuqtasi). Keyin haqiqiy sotuv bilan solishtirildi.`;
    if (!W || !H) return;
    if (!b) { s.innerHTML = `<text x="8" y="28" fill="var(--ink-2)" font-size="13">Backtest uchun kamida ${cfg.model.min_train_weeks + hB} to'liq hafta kerak</text>`; $('pzBtNote').textContent = ''; return; }
    const h = b.last.tr.slice(-12), act = [...h, ...b.last.te], N = act.length, nh = h.length, L = 34, Rr = 10, T = 10, B = 26;
    const all = [...act.map(p => p.raw), ...b.last.q.map(o => o.p90), ...b.last.q.map(o => o.p10)], lo = Math.max(0, Math.min(...all) * .9), hi = Math.max(...all) * 1.04;
    const X = i => L + i * (W - L - Rr) / (N - 1), Y = v => T + (hi - v) / (hi - lo) * (H - T - B), i0 = nh - 1, v0 = h[i0].raw;
    let d = `M${X(i0)},${Y(v0)}`; b.last.q.forEach((o, k) => d += `L${X(nh + k)},${Y(o.p90)}`); for (let k = hB - 1; k >= 0; k--) d += `L${X(nh + k)},${Y(b.last.q[k].p10)}`;
    let g = axisY(lo, hi, Y, L, W, Rr, 3) + `<path d="${d}Z" fill="var(--pz-b1)"/>`;
    g += `<polyline fill="none" stroke="var(--accent)" stroke-width="2.4" stroke-dasharray="6 4" points="${X(i0)},${Y(v0)} ${b.last.q.map((o, k) => X(nh + k) + ',' + Y(o.p50)).join(' ')}"/>`;
    g += `<polyline fill="none" stroke="var(--ink)" stroke-width="2" points="${act.map((p, i) => X(i) + ',' + Y(p.raw)).join(' ')}"/>`;
    for (let i = 0; i < N; i += 3) if (X(i) + 18 <= W) g += `<text x="${X(i)}" y="${H - 7}" text-anchor="middle" font-size="11" fill="var(--ink-3)">${wlab(act[i].t)}</text>`;
    s.innerHTML = g;
    $('pzBtNote').innerHTML = `<b>O'rtacha xato: ${(b.mape * 100).toFixed(1)}%</b> (1 hafta oldinga ${(b.byH[0] * 100).toFixed(0)}%, ${hB} hafta oldinga ${(b.byH[hB - 1] * 100).toFixed(0)}%). ${b.pts} ta tekshiruvning ${Math.round(b.cov * 100)}% ida haqiqiy sotuv 80% oraliq ichida bo'ldi${b.cov < .7 ? ': oraliq tor edi, shuning uchun kengaytirildi' : b.cov > .9 ? ': oraliq keng edi, shuning uchun toraytirildi' : ''}. Grafikda oxirgi sinov: qora chiziq haqiqiy, uzuq chiziq prognoz. Test tashqi omillarsiz, faqat tarix bilan.`;
  }

  const later = (() => { let tm = null; return (ms = 150) => { clearTimeout(tm); tm = setTimeout(go, ms); }; })();
  el.querySelector('.pz-side').addEventListener('input', () => later());
  el.querySelector('.pz-side').addEventListener('change', () => later());
  $('pzRerun').onclick = () => { seed++; go(); };
  $('pzReset').onclick = () => { SL.forEach(s => $('pz_' + s[0]).value = s[5]); go(); };
  $('pzCopy').onclick = () => {
    if (!R || R.error) return;
    const t = [$('pzFind').textContent, $('pzSub').textContent, '', 'Ssenariylar:', ...[...$('pzScen').rows].map(r => '- ' + [...r.cells].map(c => c.textContent).join(' | ')),
      '', 'Oyma-oy (P10 / P50 / P90):', ...R.months.map(m => `- ${MOF[m.m]} ${m.y}: ${fmt(m.p10)} / ${fmt(m.p50)} / ${fmt(m.p90)}`),
      '', "Omillar ta'siri:", ...R.tor.map(t => `- ${NM[t.k]}: ${pct(t.v)}`), '', 'Tavsiyalar:', ...recs().map(([a, b]) => `- ${a}. ${b}`)].join('\n');
    navigator.clipboard.writeText(t).then(() => $('pzCst').textContent = 'Nusxalandi', () => $('pzCst').textContent = "Nusxalab bo'lmadi");
  };
  if (root.ResizeObserver) { const ro = new ResizeObserver(() => { drawFan(); drawBt(); drawAcc(); }); ro.observe($('pzFigW')); ro.observe($('pzBtW')); ro.observe($('pzAccW')); }
  go();
}

const api = {mount, run, effCfg, liveK, series, fits, future, simulate, backtest, select, tornado, qset, rng, monthKey, activeSignals, sigIndex};
if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.Prognoz = api;
})(typeof window !== 'undefined' ? window : globalThis);
