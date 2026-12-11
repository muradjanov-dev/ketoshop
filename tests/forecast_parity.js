// Used by tests/test_forecast_engine.py: runs webapp/prognoz.js on a JSON file and prints what
// forecast_engine.py must reproduce. Usage: node tests/forecast_parity.js <data.json> <paths>
const fs = require('node:fs');
const Z = require('../webapp/prognoz.js');
const data = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const paths = +process.argv[3] || 300;
data.config.model.paths = paths;
const P = {mode: 'all', rad: data.config.default_radius, H: 26, fx: 0, inf: 0, price: 0, ads: 0, comp: 0, dem: 0, promo: 0, news: 100, shock: 10};
const R = Z.run(data, P, 1);
const r = Z.rng(42), first = [r(), r(), r()];
process.stdout.write(JSON.stringify({
  rng: first, ex: R.sel.ex, base: R.sel.base, best: R.sel.best, k: R.k, wA: R.wA, shift: R.shift,
  bt: R.bt && {mape: R.bt.mape, cov: R.bt.cov, k: R.bt.k}, q: R.q.map(q => [q.p10, q.p50, q.p90]),
  sig: R.fut.map(w => w.sig), promo: R.fut.map(w => w.promo),
}));
