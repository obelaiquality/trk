// Tests for js/story.js and the parts of the panel and the lists that tell a row's story. Run: node trk/ui/story-test.mjs
import assert from 'node:assert/strict';
globalThis.location = new URL('http://127.0.0.1:1/');
globalThis.localStorage = { getItem: () => null, setItem: () => {} };
const { detailsParts, detailsHtml, rowPictures, stripHtml, firstSentence, sayOf, coverHtml, splitOptions, unclearNotes, unclearHtml, questionsHtml, answerText } = await import('./js/story.js');
const { propsHtml, wsPageHtml } = await import('./js/panel.js');
const { rowInner } = await import('./js/rows.js');
const { viewModel, groupings, shownViews, boardCols, boardGroup, viewCount, decisionsHtml } = await import('./js/list.js');
const { S, applyConfig } = await import('./js/state.js');
let n = 0;
const t = (name, fn) => { fn(); n++; };
const order = (h, list) => { let at = -1; for (const x of list) { const i = h.indexOf(x, at + 1); assert.ok(i > at, `${x} is missing or out of order in ${h}`); at = i; } };

t('the long text: a heading on its first line is the title', () => {
  assert.deepEqual(detailsParts('# What we tried ##\nOne\nTwo'), { title: 'What we tried', body: 'One\nTwo' });
  assert.deepEqual(detailsParts('\n\n### History\nOne'), { title: 'History', body: 'One' });
  assert.deepEqual(detailsParts('One\n# Two'), { title: 'History', body: 'One\n# Two' });
  assert.equal(detailsParts('#nospace').title, 'History');
  assert.equal(detailsHtml('  \n'), ''); assert.equal(detailsHtml(null), '');
  assert.ok(detailsHtml('# <b>x</b>\ny').startsWith('<div class="sect"><h3>&lt;b&gt;x&lt;/b&gt;</h3>'));
  assert.ok(detailsHtml('One ' + 'x'.repeat(30000) + ' end').includes(' end'), 'a long text is not cut');
});
t('the first sentence of a text', () => {
  assert.equal(firstSentence('# Head\n![x](media/a.png)\n- a\nThe **door** swells when it rains. Two people open it.'), 'The door swells when it rains.');
  assert.equal(firstSentence(null), '');
});
t('a row never says its title twice', () => {
  const w = { title: 'Paint the hall', next_step: 'Paint the hall', problem: 'The hall is grey and dark all day. Yes.', question: null };
  assert.equal(sayOf(w), 'The hall is grey and dark all day.');
  assert.equal(sayOf({ ...w, question: 'Which white? ![x](media/a.png)' }), 'Which white?');
  assert.equal(sayOf({ ...w, next_step: 'Buy\nbrushes' }), 'Buy brushes');
  assert.equal(sayOf({ title: 'A' }), '');
  for (const v of ['act', 'due', 'stale']) {
    const h = rowInner({ v, w: { id: 3, ...w }, text: 'Paint the hall', people: [], lead: '', n: 1 });
    assert.equal(h.replace(/aria-label="[^"]*"/g, '').split('Paint the hall').length - 1, 1, h);
    assert.ok(h.includes('The hall is grey'), h);
    assert.ok(rowInner({ v, w: { id: 3, ...w }, text: 'Buy a brush', people: [], lead: '', n: 1 }).includes('href="#/ws/3"'));
  }
});
t('pictures of a row: newest first, each once', () => {
  const ev = [{ id: 1, kind: 'note', text: '![one](media/1.png)' }, { id: 5, kind: 'note', text: 'x ![two](media/2.mp4)' }, { id: 9, kind: 'field', text: '![no](media/9.png)' }];
  const w = { problem: '![p](media/p.png)\n![again](media/1.png)', outcome: '![o](media/o.png)', details: '![d](media/d.png)' };
  const d = { decisions: [{ id: 2, question: 'q', options: 'A ![a](media/a.png)', recommendation: null }] };
  assert.deepEqual(rowPictures(w, d, ev).map((x) => x.path), ['media/2.mp4', 'media/1.png', 'media/a.png', 'media/d.png', 'media/o.png', 'media/p.png']);
  assert.equal(stripHtml([]), ''); assert.equal(stripHtml(rowPictures({}, null, null)), '');
  const h = stripHtml([{ path: 'media/a.png', caption: '"><img src=x onerror=1>' }]);
  assert.equal(h.split('<img').length - 1, 1, h); assert.ok(!/ onerror="/.test(h));
});
t('the side panel folds the empty properties', () => {
  const w = { id: 1, title: 'A', status: 'waiting', priority: 'P2', owner: 'Alex', health: null, waiting_on: 'Sam', tokens: 0, cost_usd: 0 };
  const h = propsHtml(w, null, true);
  order(h, ['Status', 'Waiting on', 'Last event', '6 more fields']); assert.ok(!h.includes('Snoozed until'));
  S.moreFields = true; order(propsHtml(w, null, true), ['Last event', 'aria-expanded="true"', 'Snoozed until']); S.moreFields = false;
  assert.ok(propsHtml(w, null).includes('Snoozed until'), 'the full page shows every property');
});
t('the overview tells the story first', () => {
  S.ws.set(1, { id: 1, title: 'A', status: 'waiting', problem: 'PROB', outcome: 'OUTC', status_text: 'STAT' });
  S.details.set(1, { workstream: { details: '# Long\nDETL' }, decisions: [], events: [{ id: 1, kind: 'note', ts: '2026-12-01T10:00:00Z', text: '![c](media/a.png)' }] });
  S.today = '2026-12-02';
  order(wsPageHtml(1).split('<aside')[0], ['PROB', 'class="strip"', '<h3>Long</h3>', 'DETL', 'OUTC', 'STAT']);
});
t('the options of a question', () => {
  const names = (s) => splitOptions(s).map((o) => o.text);
  assert.deepEqual(names('Daily; monthly ;none'), ['Daily', 'monthly', 'none']);
  assert.deepEqual(names('- Daily; by day\n\n2. Monthly\nNone'), ['Daily; by day', 'Monthly', 'None']);
  assert.deepEqual(names(null), []); assert.deepEqual(names(' ; '), []);
  const o = splitOptions('Green ![the; green](media/a.png); ![Grey](media/b.png)');
  assert.deepEqual(o.map((x) => [x.text, x.pics.map((p) => p.path).join()]), [['Green', 'media/a.png'], ['Grey', 'media/b.png']]);
});
t('a question card', () => {
  const X = '<img src=x onerror=alert(1)>';
  const d = { decisions: [{ id: 4, status: 'open', question: 'Which tiles? ' + X, options: `Green ![g](media/a.png)\nGrey ${X}`, recommendation: 'Green ' + X }, { id: 5, status: 'decided', question: 'Old', quote: 'x' }] };
  const h = questionsHtml(d);
  order(h, ['Which tiles?', 'src="/api/media?path=media%2Fa.png"', 'data-i="0">Green</button>', 'data-i="1">Grey', 'My pick:', 'Other, or add a word', '>Save<']);
  assert.ok(!h.includes(X) && !h.includes('Old')); assert.equal(h.split('<img').length - 1, 1, h);
  S.answered.add(5); S.answerText.set(4, '"><b>');
  const h2 = questionsHtml(d); order(h2, ['You decided: <strong>x</strong>', 'data-act="answer-undo" data-id="5"']); assert.ok(h2.includes('value="&quot;&gt;&lt;b&gt;"'));
  S.answered.clear(); S.answerText.clear();
});
t('the words of an answer', () => {
  assert.equal(answerText('Green', ''), 'Green'); assert.equal(answerText('', ' matt '), 'matt'); assert.equal(answerText('Green', 'but matt'), 'Green. but matt'); assert.equal(answerText(undefined, ''), '');
});
t('the first picture of a row is its cover', () => {
  assert.equal(coverHtml({ cover: 'media/a.png' }, 'x'), '<span class="x" aria-hidden="true"><img src="/api/media?path=media%2Fa.png" alt="" loading="lazy" draggable="false"></span>');
  assert.ok(coverHtml({ cover: 'media/a.mp4' }, 'x').includes('<video src="/api/media?path=media%2Fa.mp4#t=0.1" preload="metadata"'));
  assert.equal(coverHtml({ cover: '../a.png' }, 'x') + coverHtml({ cover: null }, 'x') + coverHtml({}, 'x'), '');
  assert.ok(rowInner({ v: 'act', w: { id: 3, title: 'A', cover: 'media/a.png' }, text: 'A' }).includes('c-cover'));
  assert.ok(!rowInner({ v: 'act', w: { id: 3, title: 'A', cover: 'media/a.png' }, text: 'An item of A' }).includes('c-cover'));
});
t('rows group by section when one has a section', () => {
  S.ws.clear(); S.group = 'section';
  const put = (id, section) => S.ws.set(id, { id, title: 'R' + id, status: 'in_progress', section });
  put(1, null); put(2, null); assert.ok(!groupings().some(([k]) => k === 'section'));
  put(3, 'Round 10'); put(4, 'Round 2'); assert.deepEqual(groupings().map(([k]) => k), ['category', 'status', 'priority', 'section', 'none']);
  assert.deepEqual(viewModel('all').groups.map((g) => [g.label, g.rows.map((r) => r.w.id)]), [['Round 2', [4]], ['Round 10', [3]], ['No section', [1, 2]]]);
  S.group = null;
});

t('the board has columns by status, or by what the group buttons say', () => {
  S.ws.clear(); S.mode = 'board';
  const put = (id, more) => S.ws.set(id, { id, title: 'R' + id, status: 'in_progress', priority: 'P2', category: 'paint', ...more });
  put(1, { section: 'Round 2' }); put(2, { status: 'waiting', priority: 'P1' });
  const cols = (g) => { S.group = g; return boardCols(viewModel('all')).filter((c) => c.list.length).map((c) => [c.label, c.list.map((w) => w.id), c.drop.trim()]); };
  for (const g of [null, 'none', 'reason']) { S.group = g; assert.equal(boardGroup(), 'status'); }
  assert.deepEqual(cols(null), [['In progress', [1], 'data-drop-status="in_progress"'], ['Waiting', [2], 'data-drop-status="waiting"']]);
  assert.deepEqual(cols('category'), [['paint', [2, 1], 'data-drop-cat="paint"']]);
  assert.deepEqual(cols('priority'), [['P1', [2], 'data-drop-priority="P1"'], ['P2', [1], 'data-drop-priority="P2"']]);
  assert.deepEqual(cols('section'), [['Round 2', [1], ''], ['No section', [2], '']]);
  S.group = null; S.mode = 'list';
});
t('an open question puts its row under Decide, also when an item of the row is in the view', () => {
  S.ws.clear(); S.ws.set(1, { id: 1, title: 'Wall', status: 'waiting', waiting_on: 'Alex', question: 'Which tiles?' }); S.ws.set(2, { id: 2, title: 'Door', status: 'waiting', waiting_on: 'Alex' });
  S.viewRows.needs_me = [{ kind: 'item', id: 7, ws_id: 1, title: 'Call the shop', detail: 'todo', due: '2026-12-03' }, { kind: 'ws', id: 1, ws_id: 1 }, { kind: 'ws', id: 2, ws_id: 2 }];
  assert.deepEqual(viewModel('needs_me').groups.map((g) => [g.label, g.rows.map((r) => r.text)]), [['Decide', ['Wall']], ['Due soon', ['Call the shop']], ['Blocked on you', ['Door']]]);
  S.viewRows.needs_me = [];
});
t('Needs me counts a row the server lists when its review date is tomorrow (one window, the server\'s)', () => {
  const day = (n) => { const d = new Date(S.today + 'T12:00:00'); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10); };
  S.ws.clear(); S.ws.set(1, { id: 1, title: 'Wall', status: 'waiting', waiting_on: 'Alex', question: 'Which tiles?', next_review: day(1) });
  S.viewRows.needs_me = [{ kind: 'ws', id: 1, ws_id: 1 }];
  S.board = { needs_cut: day(2) };
  assert.equal(viewCount('needs_me'), 1); assert.equal(viewModel('needs_me').snoozed, 0);
  S.ws.get(1).next_review = day(3);  // past the server's window: the server would not list it, and the page agrees
  assert.equal(viewCount('needs_me'), 0);
  S.board = null; S.viewRows.needs_me = [];
});
t('done and closed rows step back into a closed Earlier part of All and of a category; the board keeps its Done column', () => {
  S.ws.clear();
  S.ws.set(1, { id: 1, title: 'Live', status: 'in_progress', category: 'paint' }); S.ws.set(2, { id: 2, title: 'Finished', status: 'done', category: 'paint', closed_on: '2026-12-01' });
  S.ws.set(3, { id: 3, title: 'Dropped', status: 'closed', category: 'paint', closed_on: '2026-12-02' }); S.ws.set(4, { id: 4, title: 'Other', status: 'done', category: 'tiles', closed_on: '2026-11-01' });
  for (const name of ['all', 'cat:paint']) {
    const m = viewModel(name); const last = m.groups[m.groups.length - 1];
    assert.equal(m.total, 1, name); assert.deepEqual([last.id, last.early, last.rows.map((r) => r.w.id)], ['earlier', true, name === 'all' ? [3, 2, 4] : [3, 2]]);
    assert.ok(S.collapsed.has('earlier'), 'closed by default');
    S.showParked = true; assert.equal(viewModel(name).total, 1, 'Show parked does not bring done rows back into the list'); S.showParked = false;
    S.q = 'finished'; assert.deepEqual(viewModel(name).groups.filter((g) => g.early).map((g) => g.rows.map((r) => r.w.id)), [[2]], 'a search still finds an earlier row'); S.q = '';
  }
  S.mode = 'board'; assert.ok(viewModel('all').groups.every((g) => !g.early) && viewModel('all').groups.flatMap((g) => g.rows).length === 3); S.mode = 'list';  // the board shows live and done rows, as before
  S.ws.clear();
});
t('decisions: the open ones first, the answered ones under a closed Earlier part', () => {
  const d = (id, status) => ({ id, ws_id: 1, ws_title: 'Wall', question: 'Q' + id, status });
  const h = decisionsHtml([d(1, 'decided'), d(2, 'open'), d(3, 'reversed')]);
  assert.ok(h.indexOf('Q2') < h.indexOf('Earlier') && h.indexOf('Earlier') < h.indexOf('Q1') && !/<details[^>]* open/.test(h), h);
  assert.ok(/<details[^>]* open/.test(decisionsHtml([d(1, 'decided')], new Set(['decisions-earlier']))));
  assert.ok(decisionsHtml([d(1, 'decided')]).includes('No decision is open'));
  assert.ok(!decisionsHtml([d(2, 'open')]).includes('Earlier'));
  assert.ok(!decisionsHtml([{ ...d(1, 'open'), question: '<img src=x onerror=a>' }]).includes('<img'));
});
t('not clear, until it is cleared', () => {
  const ev = [{ id: 3, kind: 'note', text: 'Not clear: <b>three</b>' }, { id: 1, kind: 'note', text: 'Not clear: one' }, { id: 2, kind: 'note', text: 'Cleared: one' }, { id: 4, kind: 'status', text: 'Not clear: no' }];
  assert.deepEqual(unclearNotes(ev).map((e) => e.id), [3]); assert.ok(unclearHtml(ev).includes('&lt;b&gt;three'));
  assert.equal(unclearHtml([]), ''); assert.equal(unclearHtml(null), '');
  S.ws.set(1, { id: 1, title: 'Wall', status: 'waiting' }); S.route = { name: 'view', arg: 'all' }; S.viewRows.unclear = [];
  assert.ok(!shownViews().some((v) => v.id === 'unclear'));
  S.viewRows.unclear = [{ id: 3, ws_id: 1, title: 'Wall', text: 'three', date: '2026-12-01' }];
  assert.ok(shownViews().some((v) => v.id === 'unclear')); assert.ok(rowInner(viewModel('unclear').groups[0].rows[0]).includes('m-say">three<'));
});
t('what a project hides does not show', () => {
  S.ws.set(1, { id: 1, title: 'A', status: 'waiting' }); S.tab = 4;
  order(wsPageHtml(1), ['data-i="3"', 'data-i="4" aria-selected="true"']);
  applyConfig({ me: 'Alex', hide: ['people', 'drafts', 'stale', 'sent no reply'] });
  const h = wsPageHtml(1); order(h, ['data-i="1" aria-selected="true"', 'data-i="2"', 'data-i="5"']); assert.ok(!h.includes('data-i="3"') && !h.includes('data-i="4"'));
  assert.deepEqual(shownViews().filter((v) => ['stale', 'sent_no_reply', 'due_soon'].includes(v.id)).map((v) => v.id), ['due_soon']);
  applyConfig({ me: 'Alex' }); S.tab = 1; assert.ok(shownViews().some((v) => v.id === 'stale'));
});
console.log(`story-test: ${n} tests passed`);
