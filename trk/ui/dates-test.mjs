// Tests for ui/js/dates.js: the date parser, the one date format, and the dated-list split. Synthetic text only.
// Run: node trk/ui/dates-test.mjs
import { findDates, tokenLabel, tokenTitle, fmtDay, relDay, pickYear, datesHtml, datedEntries, nextStepHtml, splitClauses } from './js/dates.js';
import assert from 'node:assert/strict';
let n = 0;
const t = (name, fn) => { try { fn(); n++; } catch (e) { console.error('FAIL', name); throw e; } };
const T = '2026-12-03';                       // a Thursday
const one = (s, today = T) => { const r = findDates(s, today); assert.equal(r.length, 1, `one token in ${JSON.stringify(s)}: ${JSON.stringify(r)}`); return r[0]; };
const label = (s, today = T) => tokenLabel(one(s, today), today);

// ---- each format
t('day month: 30 Nov', () => { const k = one('30 Nov'); assert.equal(k.iso, '2026-11-30'); assert.equal(k.time, null); assert.equal(label('30 Nov'), 'Mon 30 Nov'); });
t('day month year: 3 Dec 2026', () => { assert.equal(one('3 Dec 2026').iso, '2026-12-03'); assert.equal(label('3 Dec 2026'), 'Thu 3 Dec'); });
t('ISO: 2026-12-03', () => { assert.equal(one('2026-12-03').iso, '2026-12-03'); assert.equal(label('2026-12-03'), 'Thu 3 Dec'); });
t('ISO with time: 2026-12-03T11:14 and 2026-12-03 11:14', () => { assert.equal(label('2026-12-03T11:14'), 'Thu 3 Dec · 11:14'); assert.equal(label('2026-12-03 11:14'), 'Thu 3 Dec · 11:14'); });
t('weekday day month time: Mon 30 Nov 11:14 is one token', () => { const k = one('Mon 30 Nov 11:14'); assert.equal(k.raw, 'Mon 30 Nov 11:14'); assert.equal(label('Mon 30 Nov 11:14'), 'Mon 30 Nov · 11:14'); });
t('time with zone: 18:51 UTC', () => { const k = one('done at 18:51 UTC'); assert.equal(k.iso, null); assert.equal(label('18:51 UTC'), '18:51 UTC'); });
t('time with zone: 11:14 SAST', () => { assert.equal(label('11:14 SAST'), '11:14 SAST'); });
t('date, time and zone together: 30 Nov 11:14 SAST', () => { assert.equal(label('30 Nov 11:14 SAST'), 'Mon 30 Nov · 11:14 SAST'); });
t('month day: Dec 3 and December 3, 2026', () => { assert.equal(one('Dec 3').iso, '2026-12-03'); assert.equal(one('December 3, 2026').iso, '2026-12-03'); });
t('long names, ordinals and "at": Thursday 3rd December at 9:30 EAT', () => { assert.equal(label('Thursday 3rd December at 9:30 EAT'), 'Thu 3 Dec · 09:30 EAT'); });
t('several tokens in one text, in order', () => { const r = findDates('30 Nov: sync. 2026-12-02 review, then 11:14 SAST call', T); assert.deepEqual(r.map((x) => x.raw), ['30 Nov', '2026-12-02', '11:14 SAST']); });

// ---- the year when none is given
t('year roll-over: 30 Dec seen on 3 Jan is last year', () => { const k = one('30 Dec', '2027-01-03'); assert.equal(k.iso, '2026-12-30'); assert.equal(tokenLabel(k, '2027-01-03'), 'Wed 30 Dec 2026'); });
t('year roll-over: 2 Jan seen on 30 Dec is next year', () => { assert.equal(one('2 Jan', '2026-12-30').iso, '2027-01-02'); });
t('a weekday picks the year: Sun 30 Nov is 2025', () => { assert.equal(one('Sun 30 Nov').iso, '2025-11-30'); assert.equal(label('Sun 30 Nov'), 'Sun 30 Nov 2025'); });
t('29 Feb takes the nearest leap year only', () => { assert.equal(pickYear(1, 29, '2028-01-10'), 2028); assert.equal(pickYear(1, 29, T), null); });

// ---- text that is not a date stays plain
t('unparsable: 31 Feb, 2026-13-01, 2026-02-30, 25:10, 11:75', () => { for (const s of ['31 Feb', '2026-13-01', '2026-02-30', '25:10', '11:75']) assert.equal(findDates(s, T).length, 0, s); });
t('unparsable: lower-case month, a month with no day, numbers and versions', () => { for (const s of ['dec 3', 'Nov 2026', 'item 130 Nov', 'v1.2.3', 'ratio 1:2:3 and 12345']) assert.equal(findDates(s, T).filter((x) => x.iso).length, 0, s); });
t('plain text in, same text out (escaped), no chip', () => { assert.equal(datesHtml('Call the vendor & agree <scope>', T), 'Call the vendor &amp; agree &lt;scope&gt;'); });

// ---- the one format, titles and escaping
t('fmtDay shows the year only when it is not this year', () => { assert.equal(fmtDay('2026-11-30', T), 'Mon 30 Nov'); assert.equal(fmtDay('2025-11-30', T), 'Sun 30 Nov 2025'); assert.equal(fmtDay('nope', T), ''); });
t('relative age', () => { assert.equal(relDay('2026-12-03', T), 'today'); assert.equal(relDay('2026-12-02', T), 'yesterday'); assert.equal(relDay('2026-12-04', T), 'tomorrow'); assert.equal(relDay('2026-11-30', T), '3 days ago'); assert.equal(relDay('2026-12-08', T), 'in 5 days'); assert.equal(relDay('2026-11-12', T), '3 weeks ago'); assert.equal(relDay('2026-09-01', T), 'about 3 months ago'); });
t('hover title: full date, time, relative age', () => { assert.equal(tokenTitle(one('Mon 30 Nov 11:14'), T), 'Monday 30 November 2026, 11:14 · 3 days ago'); });
t('hover title: a zoned time also shows the viewer\'s time', () => { assert.equal(tokenTitle(one('18:51 UTC'), T, 120), '18:51 UTC (20:51 your time), no date given'); assert.equal(tokenTitle(one('11:14 SAST'), T, 120), '11:14 SAST, no date given'); });
t('chip markup escapes and keeps the text around it', () => { const h = datesHtml('<b>30 Nov</b> & co', T); assert.ok(h.startsWith('&lt;b&gt;<time class="dchip" datetime="2026-11-30"')); assert.ok(h.endsWith('</time>&lt;/b&gt; &amp; co')); assert.ok(!h.includes('<b>')); });
t('line breaks are kept in the text', () => { assert.ok(datesHtml('one\ntwo', T).includes('one\ntwo')); });

// ---- dated list
t('clauses: split at line breaks and after . ; ! ?', () => { assert.deepEqual(splitClauses('a. b; c\nd! e? f'), ['a.', 'b;', 'c', 'd!', 'e?', 'f']); });
t('"30 Nov: X. 1 Dec: Y" makes a list, newest first, dates moved to the left column', () => {
  const r = datedEntries('30 Nov: met the sample team. 1 Dec: drafted the runbook', T);
  assert.deepEqual(r.entries.map((e) => [e.key, e.text]), [['2026-12-01', 'drafted the runbook'], ['2026-11-30', 'met the sample team.']]);
  assert.equal(r.lead, '');
});
t('dates in the middle of clauses: the clause keeps its words', () => {
  const r = datedEntries('Sent the draft on 30 Nov; the reply came 2 Dec after a reminder', T);
  assert.deepEqual(r.entries.map((e) => [e.key, e.text]), [['2026-12-02', 'the reply came 2 Dec after a reminder'], ['2026-11-30', 'Sent the draft on 30 Nov']]);
});
t('a mid-clause date shows once as a chip (left column) and once as plain text in the words', () => {
  const h = nextStepHtml('30 Nov: kickoff. Confirm the window by 3 Dec 2026 at 11:14 SAST.', T);
  const row = h.slice(h.indexOf('<li>'), h.indexOf('</li>') + 5);
  assert.equal(row.split('class="dchip"').length - 1, 1);
  assert.ok(row.includes('by <span class="dref" title="Thursday 3 December 2026, 11:14 SAST'));
  assert.ok(row.includes('>Thu 3 Dec \u00b7 11:14 SAST</span>.'));
});
t('a clause with no date joins the dated clause before it; text before the first date is the lead', () => {
  const r = datedEntries('Plan the cut-over. 30 Nov: scope agreed. Two open points. 2 Dec 14:00 SAST - dry run booked', T);
  assert.equal(r.lead, 'Plan the cut-over.');
  assert.deepEqual(r.entries.map((e) => [e.key, e.text]), [['2026-12-02T14:00', 'dry run booked'], ['2026-11-30', 'scope agreed. Two open points.']]);
});
t('a time on the same day sorts above the plain day; equal dates keep their order', () => {
  const r = datedEntries('3 Dec: a\n3 Dec 09:00: b\n3 Dec: c', T);
  assert.deepEqual(r.entries.map((e) => e.text), ['b', 'a', 'c']);
});
t('bullets and line breaks', () => { const r = datedEntries('- 30 Nov: first\n- 2 Dec: second', T); assert.deepEqual(r.entries.map((e) => e.text), ['second', 'first']); });
t('no date, or one dated clause: no list, one paragraph', () => {
  assert.equal(datedEntries('Write the plan. Book the room.', T), null);
  assert.equal(datedEntries('Write the plan by 30 Nov. Book the room.', T), null);
  assert.ok(!nextStepHtml('Write the plan by 30 Nov. Book the room.', T).includes('<ol'));
  assert.ok(nextStepHtml('Write the plan by 30 Nov. Book the room.', T).includes('class="dchip"'));
});
t('a time alone does not start a dated clause', () => { assert.equal(datedEntries('Call at 11:14 SAST. Then 18:51 UTC wrap-up.', T), null); });
t('the list markup: one row per clause, date chip then text, all escaped', () => {
  const h = nextStepHtml('Lead <x>. 30 Nov: a & b. 1 Dec: c', T);
  assert.ok(h.startsWith('<div class="nv-text">Lead &lt;x&gt;.</div><ol class="dlist"'));
  assert.equal(h.split('<li>').length - 1, 2);
  assert.ok(h.indexOf('2026-12-01') < h.indexOf('2026-11-30'));
  assert.ok(h.includes('<span class="dl-t">a &amp; b.</span>'));
});
t('the parser is linear on long hostile input', () => {
  for (const s of ['30 '.repeat(40000), 'Mon '.repeat(40000), '1:'.repeat(40000), 'Dec 1, '.repeat(20000)]) { const t0 = Date.now(); findDates(s, T); datedEntries(s, T); assert.ok(Date.now() - t0 < 1500, `slow on ${s.slice(0, 12)}`); }
});

console.log(`dates-test: ${n} tests passed`);
