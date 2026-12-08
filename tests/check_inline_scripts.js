const fs = require('node:fs');
const assert = require('node:assert/strict');
const vm = require('node:vm');

for (const file of ['webapp/index.html', 'webapp/admin.html', 'webapp/callcentre.html', 'webapp/terish.html']) {
  const html = fs.readFileSync(file, 'utf8');
  assert.doesNotMatch(html, /working_hours|pickupHours|Ish vaqti:|Часы работы/,
    `${file} must not expose pickup working hours`);
  const scripts = [...html.matchAll(/<script(?![^>]*\bsrc=)[^>]*>([\s\S]*?)<\/script>/gi)];
  scripts.forEach((match, index) => new vm.Script(match[1], {filename: `${file}#inline-${index + 1}`}));
  console.log(`${file}: ${scripts.length} inline script(s) parse`);
}

require('./test_promo_admin.js');
require('./test_admin_product_sale_type.js');
require('./test_expense_crud.js');
require('./test_admin_portraits.js');
require('./assistant_fab_check.js');
require('./games2_check.js');
require('./games_intro_check.js');
require('./prognoz_check.js');
