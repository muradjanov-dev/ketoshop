// «Sevimlilar» shows today's price, not the one kept when ❤️ was tapped
// (owner, 2026-12-06). Runs the page's own functions against stubs.
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const assert = require('node:assert/strict');
const html = fs.readFileSync(process.argv[2] || path.join(__dirname, '../webapp/index.html'), 'utf8');
const start = html.indexOf('// What a ❤️ keeps of a product.');
const end = html.indexOf('function drawFavPage()');
assert.ok(start > 0 && end > start, 'favorites block not found');
const source = html.slice(start, end);

async function run(kept, products, sets, failing) {
  const saved = [];
  const ctx = {
    favorites: JSON.parse(JSON.stringify(kept)),
    localStorage: { setItem: (k, v) => saved.push([k, v]) },
    console, showToast() {}, t: {}, trk() {},
    fetchCatalogList: async key => {
      if (failing) throw new Error('offline');
      return { products: key === 'sets' ? sets : products };
    },
  };
  vm.createContext(ctx);
  vm.runInContext(source, ctx);
  const changed = await ctx.refreshFavorites();
  return { changed, favorites: ctx.favorites, saved };
}

(async () => {
  const old = { id: 20, name: 'kokos uni 1000gr', price: 85000, original_price: 85000, discount_percent: 0,
                unit: 'dona', photo_url: '/p/20' };
  const fresh = { id: 20, name: 'kokos uni 1000gr', price: 89000, discount_percent: 0, unit: 'dona',
                  photo_url: '/p/20', out_of_stock: false };

  // A product's new price comes in and is kept.
  let r = await run({ 20: old }, [fresh], []);
  assert.equal(r.changed, true);
  assert.equal(r.favorites[20].price, 89000);
  assert.equal(r.favorites[20].is_set, false);
  assert.equal(r.saved.length, 1);

  // Nothing new — nothing written.
  r = await run({ 20: { ...r.favorites[20] } }, [fresh], []);
  assert.equal(r.changed, false);
  assert.equal(r.saved.length, 0);

  // A set and a product with the same id: an old copy goes by its name.
  const set = { id: 20, name: 'Keto nonushta seti', price: 199000, unit: 'dona', is_set: true };
  r = await run({ 20: { ...old, name: 'Keto nonushta seti', price: 210000 } }, [fresh], [set]);
  assert.equal(r.favorites[20].price, 199000);
  assert.equal(r.favorites[20].is_set, true);

  // A kept set is only matched against sets.
  r = await run({ 20: { ...old, is_set: true } }, [fresh], []);
  assert.equal(r.changed, false);

  // Offline or the product is gone: the kept copy stays.
  r = await run({ 20: old }, [fresh], [], true);
  assert.equal(r.changed, false);
  assert.equal(r.favorites[20].price, 85000);
  r = await run({ 99: { ...old, id: 99 } }, [fresh], []);
  assert.equal(r.favorites[99].price, 85000);

  console.log('PASS: favorites refresh price, sets and offline');
})().catch(e => { console.error(e); process.exit(1); });
