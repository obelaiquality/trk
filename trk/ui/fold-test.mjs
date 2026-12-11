// Tests for js/fold.js: one rule for every sidebar section (at most 8 lines). Run: node trk/ui/fold-test.mjs
import assert from 'node:assert/strict';
globalThis.location = new URL('http://127.0.0.1:1/');
globalThis.localStorage = { getItem: () => null, setItem: () => {} };
const { foldPlan, planHtml, groupHolding, MAX_LINES } = await import('./js/fold.js');
let n = 0;
const t = (name, fn) => { fn(); n++; };
const items = (k) => Array.from({ length: k }, (_, i) => ({ key: 'k' + i, n: i, html: `<a class="sb-item">k${i}</a>` }));
const o = (open = new Set()) => ({ open, lineHtml: (x, sub) => (sub ? '<i>' : '<b>') + x.key + '</b>', groupKey: (g) => 'S:' + g, lead: () => '<svg></svg>', count: (g) => g.items.reduce((a, x) => a + x.n, 0) });
const lines = (h) => (h.match(/<b>|<i>|class="sb-item sb-grp"/g) || []).length;

t('8 lines or fewer stay flat', () => {
  const p = foldPlan(items(MAX_LINES)); assert.equal(p.head.length, 8); assert.deepEqual(p.groups, []); assert.equal(p.overview, false);
});
t('more than 8 lines: 7 stay, the rest sit under one closed More line, in their own order', () => {
  const p = foldPlan(items(12)); assert.equal(p.head.length, 7); assert.equal(p.groups.length, 1); assert.equal(p.groups[0].name, 'More');
  assert.deepEqual(p.groups[0].items.map((x) => x.key), ['k7', 'k8', 'k9', 'k10', 'k11']);
  const h = planHtml(p, o()); assert.equal(lines(h), 8); assert.ok(h.includes('aria-expanded="false"') && !h.includes('sb-sub') && h.includes('<span class="n num">45</span>'), h);
  const open = planHtml(p, o(new Set(['S:More']))); assert.equal(lines(open), 8 + 5); assert.ok(open.includes('<div class="sb-sub">') && open.includes('aria-expanded="true"'));
});
t('groups the owner made win, even for a few lines; one line to an overview page when asked', () => {
  const g = [{ name: 'A', items: items(3) }, { name: 'B', items: items(2) }];
  assert.equal(foldPlan(items(5), { groups: g }).groups.length, 2); assert.equal(lines(planHtml(foldPlan(items(40), { groups: g }), o())), 2);
  const p = foldPlan(items(30), { overview: true }); assert.equal(p.overview, true); assert.deepEqual(p.head, []);
  assert.equal(foldPlan(items(5), { overview: true }).overview, false);
});
t('pinned lines stay in view when the section folds, in their own order', () => {
  const p = foldPlan(items(12), { pin: ['k10', 'k11'] });
  assert.deepEqual(p.head.map((x) => x.key), ['k0', 'k1', 'k2', 'k3', 'k4', 'k10', 'k11']); assert.deepEqual(p.groups[0].items.map((x) => x.key), ['k5', 'k6', 'k7', 'k8', 'k9']);
  assert.equal(lines(planHtml(p, o())), 8);
  assert.equal(foldPlan(items(5), { pin: ['k4'] }).head.length, 5);
});
t('a 200-line section is still 8 lines', () => { assert.equal(lines(planHtml(foldPlan(items(200)), o())), 8); });
t('the group that holds the current page is found, so the caller can open it', () => {
  const p = foldPlan(items(12)); assert.equal(groupHolding(p, 'k9'), 'More'); assert.equal(groupHolding(p, 'k2'), null); assert.equal(groupHolding(p, 'zz'), null);
});
t('a group name is escaped', () => {
  const X = '<img src=x onerror=alert(1)>'; const h = planHtml(foldPlan(items(3), { groups: [{ name: X, items: items(3) }] }), { ...o(), groupKey: (g) => g });
  assert.ok(!h.includes(X) && !/<img/.test(h), h);
});
console.log(`fold-test: ${n} tests passed`);
