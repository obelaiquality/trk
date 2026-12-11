// Tests for ui/js/timeline.js: the event reference parser, the timeline filter, day groups and the next-step history split.
// Synthetic data only. Run: node trk/ui/timeline-test.mjs
process.env.TZ = 'UTC';  // day groups use the local day: fix the zone so the test reads the same everywhere
const { findRefs, decorateHtml, filterTimeline, timelineFacets, dayGroups, historySplit, HIDDEN_KINDS, localDay, foldEvents, fieldNames } = await import('./js/timeline.js');
import assert from 'node:assert/strict';
let n = 0;
const t = (name, fn) => { try { fn(); n++; } catch (e) { console.error('FAIL', name); throw e; } };
const T = '2026-12-03';
const ids = (s) => findRefs(s).map((r) => r.id);

// ---- reference parser
t('e588 and #e588 are references', () => { assert.deepEqual(ids('see e588'), [588]); assert.deepEqual(ids('see #e588.'), [588]); assert.equal(findRefs('see #e588.')[0].raw, '#e588'); });
t('at the start, in brackets, after punctuation, several in a row', () => { assert.deepEqual(ids('e1 (e22), e333; [e4444] "e5"'), [1, 22, 333, 4444, 5]); });
t('not a reference: inside a word, a colour, a path, an address, an entity, a version', () => {
  for (const s of ['e2e tests', 'type588e', 'abc-e588', 'colour #e588ff', 'x/e588', 'a.e588', 'me@e588', '&#e588;', 'e588x', 'e', 'E588', 'e588-b']) assert.deepEqual(ids(s), [], s);
});
t('a reference keeps its offsets', () => { const r = findRefs('ok #e12 then'); assert.equal(r[0].start, 3); assert.equal(r[0].end, 7); });
t('decorateHtml: references become links, the rest is escaped', () => {
  const h = decorateHtml('<b> see e12 & #e7', {}, T);
  assert.ok(h.startsWith('&lt;b&gt; see <button type="button" class="evref" data-act="evref" data-ev="12"'));
  assert.ok(h.includes('data-ev="7"')); assert.ok(h.includes(' &amp; ')); assert.ok(!h.includes('<b>'));
});
t('decorateHtml: dates and references together, in order', () => {
  const h = decorateHtml('30 Nov: done, see e12', { dates: true }, T);
  assert.ok(h.indexOf('class="dchip"') < h.indexOf('class="evref"'));
  assert.ok(!decorateHtml('30 Nov', { dates: false }, T).includes('dchip'));
});
t('the parser is linear on long hostile input', () => { for (const s of ['e1'.repeat(50000), '#e'.repeat(50000), 'e' + '9'.repeat(100000)]) { const t0 = Date.now(); findRefs(s); assert.ok(Date.now() - t0 < 1500); } });

// ---- the timeline filter
const rows = [
  { id: 1, ts: '2026-12-01T09:00:00Z', actor: 'orchestrator', kind: 'created', text: 'created' },
  { id: 2, ts: '2026-12-01T10:00:00Z', actor: 'ui', kind: 'field', text: 'next_step: a -> b' },
  { id: 3, ts: '2026-12-02T23:30:00Z', actor: 'sample-person', kind: 'note', text: 'called the sample vendor' },
  { id: 4, ts: '2026-12-03T08:00:00Z', actor: 'orchestrator', kind: 'decision', text: 'keep the dry run' },
  { id: 5, ts: '2026-12-03T08:00:00Z', actor: 'ui', kind: 'field', text: 'priority: P3 -> P2' },
  { id: 6, ts: '2026-12-03T09:00:00Z', actor: 'orchestrator', kind: 'sent', text: 'sent the sample summary' },
];
t('facts only by default, newest first; field changes hidden', () => { assert.deepEqual(filterTimeline(rows).map((r) => r.id), [6, 4, 3, 1]); assert.deepEqual(HIDDEN_KINDS, ['field']); });
t('all: field changes too; same time sorts by id, newest first', () => { assert.deepEqual(filterTimeline(rows, { all: true }).map((r) => r.id), [6, 5, 4, 3, 2, 1]); });
t('filter by actor', () => { assert.deepEqual(filterTimeline(rows, { actor: 'orchestrator' }).map((r) => r.id), [6, 4, 1]); assert.deepEqual(filterTimeline(rows, { actor: 'nobody' }), []); });
t('filter by kind: a hidden kind shows when it is asked for', () => { assert.deepEqual(filterTimeline(rows, { kind: 'field' }).map((r) => r.id), [5, 2]); assert.deepEqual(filterTimeline(rows, { kind: 'note' }).map((r) => r.id), [3]); });
t('actor and kind together; the input is not changed', () => { const copy = JSON.stringify(rows); assert.deepEqual(filterTimeline(rows, { actor: 'ui', all: true }).map((r) => r.id), [5, 2]); assert.equal(JSON.stringify(rows), copy); });
t('facets: actors, kinds, hidden count', () => { assert.deepEqual(timelineFacets(rows), { actors: ['orchestrator', 'sample-person', 'ui'], kinds: ['created', 'decision', 'field', 'note', 'sent'], hidden: 2 }); assert.deepEqual(timelineFacets(null), { actors: [], kinds: [], hidden: 0 }); });

// ---- day groups
t('local day of a timestamp', () => { assert.equal(localDay('2026-12-02T23:30:00Z'), '2026-12-02'); assert.equal(localDay('bad'), 'bad'); });
t('grouped by day with Today and Yesterday labels', () => {
  const g = dayGroups(filterTimeline(rows), T);
  assert.deepEqual(g.map((x) => [x.label, x.rows.map((r) => r.id)]), [['Today · Thu 3 Dec', [6, 4]], ['Yesterday · Wed 2 Dec', [3]], ['Tue 1 Dec', [1]]]);
});
t('a day in another year shows the year', () => { assert.equal(dayGroups([{ id: 9, ts: '2025-11-30T10:00:00Z' }], T)[0].label, 'Sun 30 Nov 2025'); });

// ---- next step: history split
t('several dated clauses: the newest stays, the older ones move, oldest first', () => {
  const sp = historySplit('30 Nov: kickoff done. 1 Dec: runbook drafted. 3 Dec: confirm the window with the sample owner', T);
  assert.equal(sp.keep, '3 Dec: confirm the window with the sample owner');
  assert.deepEqual(sp.move, ['30 Nov: kickoff done.', '1 Dec: runbook drafted.']);
});
t('text before the first date stays with the newest clause; undated clauses move with their dated clause', () => {
  const sp = historySplit('Cut-over plan. 30 Nov: scope agreed. Two open points. 2 Dec: book the dry run', T);
  assert.equal(sp.keep, 'Cut-over plan. 2 Dec: book the dry run');
  assert.deepEqual(sp.move, ['30 Nov: scope agreed. Two open points.']);
});
t('one action, or no dates: nothing to move', () => { assert.equal(historySplit('Book the dry run by 3 Dec', T), null); assert.equal(historySplit('Book the dry run', T), null); });

// ---- one line for a run of field changes (same fixture and same words as tests/test_timeline.py, class Fold)
const ev = (id, ts, ws_id, kind, text, actor = 'a') => ({ id, ts: `2026-12-0${ts}Z`, ws_id, kind, text, actor });
const FIXTURE = [
  ev(9, '3T10:00:00', 1, 'field', 'status: waiting -> in_progress'), ev(8, '3T09:00:00', 1, 'field', 'next_step: Call; then wait -> Book the call; priority: P3 -> P2'),
  ev(7, '3T08:00:00', 1, 'field', 'items 4: due: 2026-12-01 -> 2026-12-05'), ev(6, '3T07:00:00', 1, 'field', 'owner: x -> y'),
  ev(5, '3T06:00:00', 1, 'note', 'called'), ev(4, '3T05:00:00', 1, 'field', 'status: a -> b'),
  ev(3, '3T04:00:00', 2, 'field', 'status: a -> b', 'b'), ev(2, '3T03:00:00', 2, 'field', 'priority: P1 -> P2', 'c'), ev(1, '2T23:00:00', 2, 'field', 'owner: a -> b'),
];
t('the field names of an event text: a value with "; " does not hide a name or make one', () => {
  assert.deepEqual(fieldNames('next_step: Call; then wait -> Book the call; priority: P3 -> P2'), ['next_step', 'priority']);
  assert.deepEqual(fieldNames('items 4: due: 2026-12-01 -> 2026-12-05'), ['due']);
  assert.deepEqual(fieldNames('session ab12cd34 linked'), []);
  assert.deepEqual(fieldNames('last_activity: a -> b; status: c -> d'), ['status']);
});
t('a run of field changes of one workstream on one day is one line; the rest stays', () => {
  const out = foldEvents(FIXTURE);
  assert.deepEqual(out.map((e) => [e.fold ? e.ids : e.id, e.fold ? e.text : e.kind]), [
    [[9, 8, 7, 6], 'changed status, next step and 3 more'], [5, 'note'], [4, 'field'], [[3, 2], 'changed status and priority'], [1, 'field']]);
  assert.equal(out[0].actor, 'a'); assert.equal(out[3].actor, ''); assert.equal(out[0].ts, FIXTURE[0].ts);
  assert.equal(foldEvents(FIXTURE).length, 5); assert.equal(FIXTURE.length, 9, 'the input is not changed');
  assert.deepEqual(foldEvents([]), []);
  assert.equal(foldEvents([ev(1, '3T01:00:00', 1, 'field', 'session x'), ev(2, '3T00:00:00', 1, 'field', 'session y')])[0].text, 'made 2 changes');
});

console.log(`timeline-test: ${n} tests passed`);
