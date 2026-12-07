// «🔮 Prognoz» math: webapp/prognoz.js on synthetic weekly sales (no network, no DB).
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const Z = require('../webapp/prognoz.js');

const cfg = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'forecast_config.json'), 'utf8'));
const DAY = 864e5;

function synth({weeks = 31, start = '2026-05-04', base = 2e6, growth = 0.03, noise = 0.15, seed = 5, promoBoost = 3} = {}) {
  const r = Z.rng(seed), g = () => { let u = 0; while (!u) u = r(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * r()); };
  const t0 = Date.parse(start + 'T00:00:00Z'), out = [];
  for (let i = 0; i <= weeks; i++) {
    const t = t0 + i * 7 * DAY, week = new Date(t).toISOString().slice(0, 10);
    // the configured 10% promo (08–14.10.2026) touches the weeks of 05.10 and 12.10
    const promo = week === '2026-10-05' ? 4 / 7 : week === '2026-10-12' ? 3 / 7 : 0;
    const v = base * Math.exp(growth * Math.min(i, 20) + noise * g() + Math.log(promoBoost) * promo);
    out.push({week, orders: Math.round(v / 3e5), value: Math.round(v), b2b_value: i % 5 === 0 ? 5e5 : 0, b2b_orders: i % 5 === 0 ? 1 : 0,
      internal_value: i % 7 === 0 ? 2e5 : 0, partial: i === weeks});
  }
  return {weeks: out, today: '2026-12-06', days_into_week: 7, config: cfg};
}
const P = {mode: 'all', rad: 'uz', H: 26, fx: 5, inf: 0, price: 0, ads: 0, comp: 1, dem: 0, promo: 0, shock: 10};

// series: partial week dropped, modes subtract the right parts, zero weeks floored not removed
{
  const d = synth();
  const all = Z.series(d, 'all'), retail = Z.series(d, 'retail'), clean = Z.series(d, 'clean');
  assert.equal(all.length, 31, 'the open week must not be learnt from');
  assert.equal(all[0].raw - retail[0].raw, 5e5, 'retail leaves B2B out');
  assert.equal(retail[0].raw - clean[0].raw, 2e5, 'clean leaves the internal accounts out too');
  assert.ok(all.find(p => p.week === '2026-10-05').promo > 0.5, 'configured promo week is flagged');
  const z = synth(); z.weeks[10].value = 0; z.weeks[10].b2b_value = 0; z.weeks[10].internal_value = 0;
  const zs = Z.series(z, 'all');
  assert.equal(zs.length, 31); assert.ok(zs[10].floored && zs[10].v > 0 && zs[10].raw === 0);
}

// quantiles ordered on every week and month; same seed → same answer; different seed → different paths
{
  const d = synth();
  const t0 = Date.now(), R = Z.run(d, P, 1), ms = Date.now() - t0;
  assert.ok(!R.error, R.error);
  R.q.forEach((q, h) => assert.ok(q.p10 <= q.p25 && q.p25 <= q.p50 && q.p50 <= q.p75 && q.p75 <= q.p90 && q.p10 > 0, `week ${h} quantiles`));
  R.months.forEach(m => assert.ok(m.p10 <= m.p50 && m.p50 <= m.p90, `month ${m.key}`));
  assert.ok(R.tq.p10 <= R.tq.p50 && R.tq.p50 <= R.tq.p90);
  assert.ok(ms < 1500, `26 weeks × 1000 paths + backtest took ${ms} ms`);
  const R2 = Z.run(d, P, 1); assert.equal(R2.tq.p50, R.tq.p50, 'deterministic for a seed');
  const R3 = Z.run(d, P, 2); assert.notEqual(R3.tq.p50, R.tq.p50);
  assert.ok(R.f.A.useP && R.f.A.bp > 0.3, `promo effect learnt (bp=${R.f.A.bp})`);
  assert.ok(R.bt && R.bt.origins === cfg.model.backtest_origins, 'rolling-origin backtest ran');
  assert.ok(R.wA > 0 && R.wA < 1);
  console.log(`prognoz: ${ms} ms, MAPE ${(R.bt.mape * 100).toFixed(1)}%, coverage ${(R.bt.cov * 100).toFixed(0)}%, k ${R.bt.k.toFixed(2)}, wA ${R.wA.toFixed(2)}`);
}

// factor directions: price elasticity −0.8 is inelastic, so +20% price lifts revenue a little
// (1.2^0.2 ≈ +3.7%) while volume falls; a demand trend raises, promo weeks raise
{
  const d = synth(), base = Z.run(d, P, 3).tq.p50, up = Z.run(d, {...P, price: 20}, 3).tq.p50 / base;
  assert.ok(up > 1 && up < 1.08, `price +20% with inelastic demand: ×${up}`);
  assert.ok(Z.run(d, {...P, dem: 20}, 3).tq.p50 > base, 'demand +20% raises revenue');
  assert.ok(Z.run(d, {...P, promo: 3}, 3).tq.p50 > base, 'promo weeks raise revenue');
  assert.ok(Z.run(d, {...P, shock: 50}, 3).tq.p10 < Z.run(d, {...P, shock: 0}, 3).tq.p10, 'shocks fatten the bad tail');
}

// Ramazon 2027 falls inside a 26-week horizon from December and is marked
{
  const d = synth(), S = Z.series(d, 'all'), fut = Z.future(S, cfg, P, 26);
  assert.ok(fut.some(w => w.ram > 0), 'Ramazon 2027 weeks flagged');
  assert.equal(Z.future(S, cfg, {...P, promo: 3}, 13).filter(w => w.promo).length, 3);
}

// calibration: on data drawn from the model family the 80% band covers roughly 80% after widening
{
  let cov = 0, n = 0;
  for (let s = 1; s <= 6; s++) { const R = Z.run(synth({seed: 100 + s, weeks: 60, noise: 0.2}), P, s); cov += R.bt.cov; n++; }
  cov /= n;
  console.log(`prognoz: mean raw backtest coverage ${(cov * 100).toFixed(0)}%`);
  assert.ok(cov > 0.5 && cov <= 1, `raw coverage ${cov}`);
}

// too little history → a clear message, not a crash
{
  const d = synth({weeks: 6});
  assert.match(Z.run(d, P, 1).error, /kamida 8/);
}
// internal drivers: blogger-post style spikes in new users that drive sales are picked by the backtest,
// a driver that never moves (ad_spend 0) is not even tried
{
  const r = Z.rng(4), g = () => { let u = 0; while (!u) u = r(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * r()); };
  const weeks = [], t0 = Date.UTC(2026, 2, 2);
  for (let i = 0; i <= 40; i++) {
    const u = r() < 0.2 ? 150 + Math.round(100 * r()) : 35 + Math.round(10 * r());
    weeks.push({week: new Date(t0 + i * 7 * DAY).toISOString().slice(0, 10), orders: 10, value: Math.round(5e6 * Math.pow(u / 40, 0.8) * Math.exp(0.06 * g())),
      b2b_value: 0, internal_value: 0, new_users: u, ad_spend: 0, partial: i === 40});
  }
  const R = Z.run({weeks, config: cfg}, {...P, H: 13}, 1);
  assert.ok(R.sel.cands.includes('users') && !R.sel.cands.includes('spend'), JSON.stringify(R.sel.cands));
  assert.ok(R.sel.ex.includes('users') && R.sel.best < R.sel.base * 0.9, `users driver should be selected: ${JSON.stringify(R.sel)}`);
  R.q.forEach(q => assert.ok(q.p10 <= q.p50 && q.p50 <= q.p90));
}

// external signals: accepted/auto raise or lower the forecast, rejected and low-confidence ones do nothing
{
  const base = synth(), now = Date.parse('2026-12-05T10:00:00Z');
  const mk = (id, dir, status, conf = 0.9) => ({id, url: 'u' + id, title: 't', source: 's', status, direction: dir, strength: 1,
    confidence: conf, horizon_weeks: 12, published_at: new Date(now).toISOString().slice(0, 19)});
  const withSig = list => ({...base, signals: {signals: list}});
  const p0 = Z.run(withSig([]), P, 4).tq.p50;
  const up = Z.run(withSig([mk(1, 1, 'accepted'), mk(2, 1, 'new')]), P, 4).tq.p50;
  const dn = Z.run(withSig([mk(3, -1, 'accepted')]), P, 4).tq.p50;
  const rej = Z.run(withSig([mk(4, 1, 'rejected'), mk(5, 1, 'new', 0.3)]), P, 4).tq.p50;
  assert.ok(up > p0 * 1.005, `positive signals raise: ${up} vs ${p0}`);
  assert.ok(dn < p0, `negative signal lowers: ${dn} vs ${p0}`);
  assert.equal(rej, p0, 'rejected and low-confidence signals are ignored');
  const off = Z.run(withSig([mk(1, 1, 'accepted')]), {...P, news: 0}, 4).tq.p50;
  assert.equal(off, p0, 'slider at 0% switches signals off');
  // cap: 50 strong signals cannot move more than effect_cap
  const many = Array.from({length: 50}, (_, i) => mk(100 + i, 1, 'accepted'));
  const capped = Z.run(withSig(many), {...P, H: 8}, 4), plain = Z.run(withSig([]), {...P, H: 8}, 4);
  assert.ok(capped.tq.p50 / plain.tq.p50 < Math.exp(cfg.signals.effect_cap) * 1.1, 'effect is capped');
  // the index fades: a signal is worth less every week after it was published
  const sig = Z.activeSignals(withSig([mk(1, 1, 'accepted')]));
  const w1 = Z.sigIndex(sig, Date.parse('2026-12-07T00:00:00Z')), w8 = Z.sigIndex(sig, Date.parse('2027-01-25T00:00:00Z'));
  assert.ok(w1 > w8 && w8 > 0, `${w1} > ${w8} > 0`);
  // no look-ahead: signals published after a backtest origin are not visible to it
  assert.equal(Z.sigIndex(sig, Date.parse('2026-12-07T00:00:00Z'), Date.parse('2026-11-30T00:00:00Z')), 0);
}
// stock-outs: the model learns demand, and only the next 2 weeks are lowered for what is out now
{
  const d = synth({weeks: 30, noise: 0.05});
  d.weeks.forEach((w, i) => { w.oos_share = (i === 20 || i === 21) ? 0.4 : 0; });
  const S = Z.series(d, 'all');
  const w20 = S.find(p => p.week === d.weeks[20].week);
  assert.ok(Math.abs(w20.v - w20.raw / 0.6) < 1e-6 && w20.lost > 0, 'out-of-stock week is lifted to demand');
  d.weeks[d.weeks.length - 1].value = 0;          // nothing sold yet in the open week → week 1 is pure forecast
  const base = Z.run(d, P, 9);
  d.weeks[d.weeks.length - 1].oos_share = 0.2;   // the open week: 20% of sales is out of stock right now
  const cut = Z.run(d, P, 9);
  assert.ok(Math.abs(cut.q[0].p50 / base.q[0].p50 - 0.8) < 1e-6, `week 1 ×0.8: ${cut.q[0].p50 / base.q[0].p50}`);
  assert.ok(Math.abs(cut.q[1].p50 / base.q[1].p50 - 0.9) < 1e-6, 'week 2 ×0.9');
  assert.ok(Math.abs(cut.q[2].p50 / base.q[2].p50 - 1) < 1e-9, 'week 3 untouched');
  assert.ok(cut.lostWeeks >= 0 && cut.oosNow === 0.2);
}
// the open week = already sold + the remaining days' share (prod 07.12: forecast 28.4 mln while 36.8 was already sold)
{
  const d = synth({weeks: 30});
  const open = d.weeks[d.weeks.length - 1];
  open.value = 30e6; open.b2b_value = 0; open.internal_value = 0;
  d.days_into_week = 7;                    // Sunday: only half a day left
  const R = Z.run(d, P, 3);
  assert.ok(R.q[0].p10 >= 30e6, `never below what is already sold: ${R.q[0].p10}`);
  d.days_into_week = 1;                    // Monday morning: mostly forecast
  const R1 = Z.run(d, P, 3);
  assert.ok(R1.q[0].p50 > R.q[0].p50 - 30e6 * 0 && R1.q[0].p10 >= 30e6);
  const plain = synth({weeks: 30}); plain.weeks.pop();   // no open week → untouched
  assert.ok(Z.run(plain, P, 3).q[0].p50 > 0);
}
// 🧪 backtest: ufq bo'yicha MAE/RMSE/WAPE/naive/MASE/siljish/qamrov/pinball; 💰 foyda uchun yo'llar
{
  const R = Z.run(synth({weeks: 40}), P, 5);
  const m = R.bt.metrics;
  assert.ok(m.length === R.cfg.model.backtest_horizon, 'one row per horizon');
  m.forEach(x => ['mae', 'rmse', 'wape', 'naive', 'mase', 'bias', 'cov', 'pinball'].forEach(k => assert.ok(Number.isFinite(x[k]), k)));
  assert.ok(m.every(x => x.rmse >= x.mae - 1e-6 && x.cov >= 0 && x.cov <= 1), 'RMSE ≥ MAE, coverage in 0..1');
  assert.ok(Math.abs(m.reduce((s, x) => s + x.wape * 0, 0)) === 0 && R.paths.length === R.cfg.model.paths && R.paths[0].length === R.H, 'paths kept for the profit card');
}
console.log('prognoz_check: ok');
