// Tests for js/notes.js: the HTML builders of the notes page and its sidebar group. Run: node trk/ui/notes-test.mjs
import assert from 'node:assert/strict';
globalThis.location = new URL('http://127.0.0.1:1/');
globalThis.localStorage = { getItem: () => null, setItem: () => {} };
const { pageHtml, sidebarHtml, noteHref, coverOf, picturesOf } = await import('./js/notes.js');
const { S } = await import('./js/state.js');
S.today = '2026-12-12';
let n = 0;
const t = (name, fn) => { fn(); n++; };
const X = '<img src=x onerror=alert(1)>';
const f = (id, kind, day, extra = {}) => ({ id, ts: `2026-12-${day}T09:00:00Z`, part: 'Cart', kind, text: `Text ${id}`, proof: `Proof ${id}`, picture: null, ws_id: null, replaced_by: null, retired_why: null, ...extra });
const order = (h, list) => { let at = -1; for (const x of list) { const i = h.indexOf(x, at + 1); assert.ok(i > at, `${x} is missing or out of order`); at = i; } };

t('every stored word is escaped', () => {
  const d = { part: X, facts: [f(1, 'decided', '10', { text: X, proof: X, picture: 'media/a.png' })], older: [f(2, 'learned', '09', { text: X, replaced_by: 1, retired_why: X })], tasks: [{ id: 3, title: X, status: X }] };
  const h = pageHtml(d, { hit: 2 });
  assert.ok(!h.includes(X) && !/<img src=x/.test(h), h);
  // every '<' opens a tag the code wrote, and no tag carries an on* attribute
  const TAG = /<\/?([a-zA-Z][\w-]*)((?:\s+[^\s="'<>\/]+(?:="[^"]*")?)*)\s*\/?>/g; let tags = 0;
  for (const m of h.matchAll(TAG)) { tags++; for (const a of m[2].matchAll(/([^\s="'<>\/]+)(?:="[^"]*")?/g)) assert.ok(!/^on/i.test(a[1]), m[0]); }
  assert.equal(tags, (h.match(/</g) || []).length, 'a "<" that is not a well-formed tag');
  assert.ok(sidebarHtml([{ name: X, count: 1 }], '').indexOf(X) < 0);
});
t('an empty part says so and keeps its name', () => {
  const h = pageHtml({ part: 'Cart', facts: [], older: [], tasks: [] });
  assert.ok(h.includes('<h2 class="n-title">Cart</h2>') && h.includes('Nothing is saved'), h);
  assert.ok(!h.includes('n-cover') && !h.includes('<h3'), 'no cover, no section');
});
t('no pictures: no cover and no strip', () => {
  const h = pageHtml({ part: 'Cart', facts: [f(1, 'decided', '10'), f(2, 'learned', '11')], older: [], tasks: [] });
  assert.ok(!h.includes('n-cover') && !h.includes('How it looked') && !h.includes('has-cover'));
  order(h, ['Decided', 'Text 1', 'Learned', 'Text 2']);
});
t('one picture is the cover, not a strip; two make the strip, oldest first', () => {
  const one = { part: 'Cart', facts: [f(1, 'decided', '10', { picture: 'media/a.png' })], older: [], tasks: [] };
  assert.ok(pageHtml(one).includes('n-cover') && !pageHtml(one).includes('How it looked'));
  const two = { part: 'Cart', facts: [f(3, 'decided', '11', { picture: 'media/c.png' }), f(1, 'learned', '08', { picture: 'media/a.png' })], older: [f(2, 'decided', '05', { picture: 'media/b.png' })], tasks: [] };
  assert.equal(coverOf(two).id, 3);
  assert.deepEqual(picturesOf(two).map((x) => x.id), [2, 1, 3]);
  const h = pageHtml(two); const strip = h.slice(h.indexOf('class="n-strip"'));
  order(strip, ['media%2Fb.png', 'media%2Fa.png', 'media%2Fc.png']);
  assert.ok(strip.includes('5 Dec') && strip.includes('Text 2'));
});
t('a picture path that is not valid is never shown', () => {
  const h = pageHtml({ part: 'Cart', facts: [f(1, 'decided', '10', { picture: 'http://x.test/a.png' }), f(2, 'decided', '09', { picture: '../a.png' })], older: [], tasks: [] });
  assert.ok(!h.includes('n-cover') && !h.includes('<img') && !h.includes('x.test'), h);
});
t('older is closed by default, shows what replaced it, opens for a hit', () => {
  const d = { part: 'Cart', facts: [f(5, 'decided', '11')], older: [f(2, 'decided', '05', { replaced_by: 5 }), f(3, 'learned', '04', { retired_why: 'No longer true' })], tasks: [] };
  const h = pageHtml(d);
  assert.ok(/<details class="n-older" data-note="older">/.test(h), 'closed');
  assert.ok(h.includes('Replaced by f5: Text 5') && h.includes('Retired: No longer true'));
  assert.ok(/<details class="n-older" data-note="older" open>/.test(pageHtml(d, { hit: 3 })), 'a hit opens it');
  assert.ok(/data-note="older" open>/.test(pageHtml(d, { open: new Set(['older']) })));
});
t('a closed row shows the text and the date only; the proof sits in the opened part', () => {
  const h = pageHtml({ part: 'Cart', facts: [f(12, 'dropped', '10')], older: [], tasks: [] });
  const sum = h.slice(h.indexOf('<summary>'), h.indexOf('</summary>'));
  assert.ok(sum.includes('Text 12') && sum.includes('10 Dec') && !sum.includes('Proof') && !sum.includes('f12'), sum);
  assert.ok(h.includes('Proof</span> Proof 12') && h.includes('>f12<'));
  assert.ok(!/<details data-note="f12" open>/.test(h) && /data-note="f12" open>/.test(pageHtml({ part: 'Cart', facts: [f(12, 'dropped', '10')], older: [] }, { open: new Set(['f12']) })));
  assert.ok(/class="nrow is-hit"/.test(pageHtml({ part: 'Cart', facts: [f(12, 'dropped', '10')], older: [] }, { hit: 12 })));
});
t('kinds go in their own sections and the tasks come last', () => {
  const d = { part: 'Cart', facts: [f(1, 'dropped', '10'), f(2, 'learned', '10'), f(3, 'decided', '10')], older: [f(4, 'learned', '01', { replaced_by: 2 })], tasks: [{ id: 7, title: 'Fix it', status: 'blocked' }] };
  order(pageHtml(d), ['>Decided<', '>Learned<', '>Tried and dropped<', '>Older<', '>Tasks<', 'peek=7']);
});
t('the sidebar group: counts, dimmed empty part, current page, nothing without parts', () => {
  assert.equal(sidebarHtml([], ''), '');
  const h = sidebarHtml([{ name: 'Cart', count: 3 }, { name: 'Sync', count: 0 }], 'cart');
  assert.ok(h.includes('>Notes<') && h.includes('aria-current="page"') && h.includes('is-dim') && h.includes('>3<'));
  assert.equal((h.match(/is-dim/g) || []).length, 1);
  assert.equal(noteHref('Big part', 4), '#/notes/Big%20part?fact=4');
});
console.log(`notes-test: ${n} tests passed`);
