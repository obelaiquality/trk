// Tests for the grouped sidebar and the notes overview in js/notes.js. Run: node trk/ui/notes-groups-test.mjs
import assert from 'node:assert/strict';
globalThis.location = new URL('http://127.0.0.1:1/');
globalThis.localStorage = { getItem: () => null, setItem: () => {} };
const { sidebarHtml, overviewHtml, overviewResultsHtml, partMatches, initial, groupOf, FLAT_MAX } = await import('./js/notes.js');
const { S } = await import('./js/state.js');
S.today = '2026-12-12';
let n = 0;
const t = (name, fn) => { fn(); n++; };
const X = '<img src=x onerror=alert(1)>';
const mk = (i, extra = {}) => ({ name: 'Part ' + i, count: i % 3, newest: i % 3 ? { id: i, ts: `2026-12-${String(10 + (i % 2)).padStart(2, '0')}T09:00:00Z`, text: `Newest words of part ${i}` } : null, words: [], ...extra });
const parts = (k) => Array.from({ length: k }, (_, i) => mk(i + 1));
const groups = (ps) => [{ name: 'Alpha', parts: ps.slice(0, 5).map((p) => p.name), count: 7 }, { name: 'Other', parts: ps.slice(5).map((p) => p.name), count: 3 }];
const lines = (h) => (h.match(/class="sb-item/g) || []).length;

t('the letter skips the, a and an', () => {
  assert.equal(initial('The Upper Deck'), 'U'); assert.equal(initial('a quiet room'), 'q'); assert.equal(initial('An Idea'), 'I');
  assert.equal(initial('The'), 'T'); assert.equal(initial(''), ''); assert.equal(initial('Sync'), 'S'); assert.equal(initial('  (odd) name'), 'o');
});
t('8 parts or fewer, no groups: one line for each part, with a link to the overview', () => {
  const h = sidebarHtml(parts(FLAT_MAX), '');
  assert.equal(lines(h), FLAT_MAX); assert.ok(h.includes('href="#/notes"') && h.includes('sb-label-link'));
});
t('more than 8 parts, no groups: one line "Notes" with the total, nothing else', () => {
  const ps = parts(FLAT_MAX + 1); const total = ps.reduce((a, p) => a + p.count, 0);
  const h = sidebarHtml(ps, 'part 2');
  assert.equal(lines(h), 1); assert.ok(h.includes(`<span class="n num">${total}</span>`) && h.includes('href="#/notes"') && !h.includes('Part 2'), h);
  assert.ok(sidebarHtml(ps, '', { overview: true }).includes('aria-current="page"'));
});
t('groups: one closed line for each group with its count; open groups show their parts indented', () => {
  const ps = parts(12); const g = groups(ps);
  const closed = sidebarHtml(ps, '', { groups: g, open: new Set() });
  assert.equal(lines(closed), 2); assert.ok(closed.includes('aria-expanded="false"') && closed.includes('>7<') && closed.includes('>3<') && !closed.includes('sb-sub'));
  const one = sidebarHtml(ps, 'part 2', { groups: g, open: new Set(['Alpha']) });
  assert.equal(lines(one), 2 + 5); assert.equal((one.match(/sb-sub-item/g) || []).length, 5);
  assert.ok(one.includes('data-act="note-group" data-ngroup="Alpha" aria-expanded="true"') && !/ data-group=/.test(one), 'data-group belongs to the board grouping');
  assert.equal((one.match(/aria-current="page"/g) || []).length, 1);
  assert.ok(one.indexOf('Alpha') < one.indexOf('Part 1') && one.indexOf('Part 5') < one.indexOf('>Other<'));
});
t('groups show even when there are few parts', () => {
  const ps = parts(3); const h = sidebarHtml(ps, '', { groups: [{ name: 'All', parts: ps.map((p) => p.name), count: 3 }], open: new Set() });
  assert.equal(lines(h), 1);
});
t('the letter badge is in the markup for the rail only: the stylesheet hides it in the open sidebar', () => {
  const h = sidebarHtml(parts(3), ''); assert.ok(h.includes('class="n-ini"'));
});
t('groupOf finds the group of a part without case', () => {
  const g = groups(parts(12)); assert.equal(groupOf(g, 'part 3'), 'Alpha'); assert.equal(groupOf(g, 'Part 9'), 'Other'); assert.equal(groupOf(g, 'Nope'), null); assert.equal(groupOf(null, 'x'), null);
});
t('the filter matches every word against the name and the part words', () => {
  const p = { name: 'Checkout', words: ['till', 'basket'] };
  assert.ok(partMatches(p, '') && partMatches(p, 'check') && partMatches(p, 'TILL') && partMatches(p, 'out bas'));
  assert.ok(!partMatches(p, 'sync') && !partMatches(p, 'till sync'));
});
t('the overview: a section for each group, a row for each part with count, date and first words', () => {
  const ps = parts(12); const h = overviewHtml(ps, groups(ps), '');
  assert.equal((h.match(/<section class="n-sect"/g) || []).length, 2); assert.equal((h.match(/class="n-prow/g) || []).length, 12);
  assert.ok(h.includes('id="n-filter"') && h.includes('12 parts') && h.includes('Newest words of part 1') && h.includes('11 Dec'));
  assert.ok(h.includes('No notes yet') && h.includes('href="#/notes/Part%201"'));
});
t('the overview filter narrows parts and drops empty groups; nothing found says so', () => {
  const ps = parts(12); ps[7].words = ['harbour'];
  const h = overviewResultsHtml(ps, groups(ps), 'harbour');
  assert.equal((h.match(/class="n-prow/g) || []).length, 1); assert.equal((h.match(/<section/g) || []).length, 1); assert.ok(h.includes('Other') && !h.includes('Alpha'));
  assert.ok(overviewResultsHtml(ps, groups(ps), 'zzz').includes('No part matches'));
  assert.ok(overviewResultsHtml([], null, '').includes('No parts are set'));
});
t('the overview without groups is one list with a hidden heading', () => {
  const h = overviewResultsHtml(parts(10), null, '');
  assert.equal((h.match(/<section/g) || []).length, 1); assert.ok(h.includes('n-sr'));
});
t('60 parts in 6 groups stay one row each', () => {
  const ps = parts(60); const g = Array.from({ length: 6 }, (_, i) => ({ name: 'G' + i, parts: ps.slice(i * 10, i * 10 + 10).map((p) => p.name), count: 1 }));
  const h = overviewResultsHtml(ps, g, ''); assert.equal((h.match(/<li>/g) || []).length, 60);
  assert.equal(lines(sidebarHtml(ps, '', { groups: g, open: new Set() })), 6);
});
t('every stored word is escaped', () => {
  const ps = [mk(1, { name: X, newest: { id: 1, ts: '2026-12-01T00:00:00Z', text: X }, words: [X] })]; const g = [{ name: X, parts: [X], count: 1 }];
  const all = overviewHtml(ps, g, X) + sidebarHtml(ps, X, { groups: g, open: new Set([X]) }) + overviewResultsHtml(ps, g, X + 'q');
  assert.ok(!all.includes(X) && !/<img/.test(all), all);
});
console.log(`notes-groups-test: ${n} tests passed`);
