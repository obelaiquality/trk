// P113: the Notes sidebar must not grow with the number of parts. Run: node trk/ui/notes-growth-test.mjs
import assert from 'node:assert/strict';
globalThis.location = new URL('http://127.0.0.1:1/');
globalThis.localStorage = { getItem: () => null, setItem: () => {} };
const { sidebarHtml } = await import('./js/notes.js');
const lines = (h) => (h.match(/class="sb-item/g) || []).length;
const parts = (k) => Array.from({ length: k }, (_, i) => ({ name: 'Part ' + i, count: 1, newest: null, words: [] }));
for (const k of [0, 1, 8, 9, 17, 60, 200]) {
  const h = sidebarHtml(parts(k), '');
  assert.ok(lines(h) <= 8, `${k} parts gave ${lines(h)} sidebar lines`);
}
// grouped: one closed line for each group, so the sidebar grows with the groups, never with the parts
const ps = parts(200); const g = [{ name: 'A', parts: ps.slice(0, 100).map((p) => p.name), count: 100 }, { name: 'B', parts: ps.slice(100).map((p) => p.name), count: 100 }];
assert.equal(lines(sidebarHtml(ps, '', { groups: g, open: new Set() })), 2);
console.log('notes-growth-test: ok');
