// Tests for the non-markdown HTML sinks: row markup built from stored text must escape every field. Run: node trk/ui/sinks-test.mjs
// state.js reads location and localStorage when it loads, so both are stubbed; nothing touches the DOM.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

globalThis.location = new URL('http://127.0.0.1:1/');
globalThis.localStorage = { getItem: () => null, setItem: () => {} };
const here = dirname(fileURLToPath(import.meta.url));
const { rowInner } = await import('./js/rows.js');
const { approvalGroups } = await import('./js/panel.js');
const { portfolioHtml, scoreSection, scoreButton } = await import('./js/roa.js');
const { S } = await import('./js/state.js');
let n = 0;
const t = (name, fn) => { fn(); n++; };

// every '<' in the markup must open a tag the code wrote; no event-handler attribute may appear
const X = '<img src=x onerror=alert(1)>';
const clean = (h, ctx) => {
  assert.ok(!h.includes(X) && !/<img|<script|<iframe/i.test(h), `${ctx}: raw tag in ${h}`);
  // parse each tag's attributes (values are double-quoted): no on* attribute, and every '<' opens a well-formed tag
  const TAG = /<\/?([a-zA-Z][\w-]*)((?:\s+[^\s="'<>\/]+(?:="[^"]*")?)*)\s*\/?>/g;
  let tags = 0;
  for (const m of h.matchAll(TAG)) {
    tags++;
    for (const a of m[2].matchAll(/([^\s="'<>\/]+)(?:="[^"]*")?/g)) assert.ok(!/^on/i.test(a[1]), `${ctx}: event handler ${a[1]} in ${m[0]}`);
  }
  assert.equal(tags, (h.match(/</g) || []).length, `${ctx}: a '<' that is not a well-formed tag in ${h}`);
};

t('every row variant escapes every text field', () => {
  const w = { id: 1, title: X, priority: 'P1', health: 'red', next_step: X, waiting_on: X, waiting_reason: X, status_text: X };
  const m = { id: 3, ws_id: 1, subject: X, to_person: X, channel: X, status: 'draft', approved_in: X, created_at: '2026-12-01', sent_at: '2026-12-01', parked_on: '2026-12-01', nudge_count: 1 };
  for (const v of ['act', 'due', 'stale', 'msg']) {
    for (const extra of [{}, { parked: true }, { sent: true }, { item: true }]) {
      const h = rowInner({ v, w, m, text: X, due: '2026-12-01', people: [X], lead: X, last: '2026-11-01', n: 3, ...extra });
      clean(h, v + JSON.stringify(extra));
    }
  }
});

t('a parked message shows its recipient as text (review ui-1)', () => {
  const h = rowInner({ v: 'msg', parked: true, w: { id: 0 }, m: { id: 9, subject: 'x', to_person: X, status: 'parked', parked_on: '2026-12-01' } });
  clean(h, 'parked msg');
  assert.ok(h.includes('Message to &lt;img src=x onerror=alert(1)&gt;'), h);
});

t('approval groups escape titles', () => {
  const rows = [{ id: 1, ws_id: 1, ws_title: X, item: X, approver: X, type: X, status: 'pending', asked_on: '2026-12-01', notes: X, evidence_link: X }];
  clean(approvalGroups(rows, (id, title) => `<a href="#/ws/${Number(id)}">${title ? '' : ''}</a>`), 'approvals');
});

t('portfolio and score section escape stored text', () => {
  const row = { id: 1, title: X, ws_id: 2, ws_title: X, category: X, score: 5.3, call: 'Fund', hours: 1.2, worth: 10, chance: X, hours_est: 1, factor: 1, tokens_usd: 20, actual_hours: 2, over_limit: true };
  S.roa = { rows: [row, { ...row, id: 2, call: 'Cut', score: -0.6 }], budget: { used: 1.2, limit: 20, hurdle: 1 }, unscored: 2, learn: [{ category: X, text: X, ask: X, factor: 1.4, n: 5 }] };
  clean(portfolioHtml(), 'portfolio');
  S.roaMore = true;
  clean(scoreSection({ id: 1, title: X, roa_worth: 10, roa_chance: 'likely', roa_hours: 3 }), 'score');
  clean(scoreButton({ id: 1, title: X }), 'score button');
  assert.ok(portfolioHtml().includes('\u22120.6'), 'true minus sign for a negative score');
});

// a crafted database can hold text in an INTEGER column (no STRICT tables): a foreign id in an href must go through Number()
t('no raw id in an href (review ui-3)', () => {
  const allowed = new Set(['w.id', 'href', 'Number(id)', 'Number(r.ws_id)', 'Number(e.ws_id)', 'escape(url)']);
  for (const f of ['js/list.js', 'js/rows.js', 'js/panel.js', 'js/roa.js', 'js/md.js', 'js/media.js', 'js/story.js', 'js/ui.js', 'js/sidebar.js', 'js/notes.js', 'app.js']) {
    let src = '';
    try { src = readFileSync(join(here, f), 'utf8'); } catch { continue; }
    for (const mm of src.matchAll(/href="[^"]*\$\{([^}]*)\}/g)) {
      const e = mm[1].trim();
      assert.ok(allowed.has(e) || /^Number\(/.test(e) || /^esc\(/.test(e), `${f}: href built from ${e}`);
    }
  }
});

console.log(`sinks-test: ${n} tests passed`);
