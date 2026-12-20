// Tests for js/play.js: the playtest card builders. Run: node trk/ui/play-test.mjs
// state.js reads location and localStorage when it loads, so both are stubbed; nothing touches the DOM.
import assert from 'node:assert/strict';

globalThis.location = new URL('http://127.0.0.1:1/');
globalThis.localStorage = { getItem: () => null, setItem: () => {} };
const { cardHtml, listHtml, rowSectionHtml, finishLine, sidebarLine, progressHtml } = await import('./js/play.js');
let n = 0;
const t = (name, fn) => { fn(); n++; };

const X = '<img src=x onerror=alert(1)>';
const clean = (h, ctx) => {
  assert.ok(!h.includes(X) && !/<img(?![^>]*class="?[^>]*\bsrc="\/api\/media)|<script|<iframe/i.test(h.replace(/<img src="\/api\/media[^>]*>/g, '')), `${ctx}: raw tag`);
  const TAG = /<\/?([a-zA-Z][\w-]*)((?:\s+[^\s="'<>\/]+(?:="[^"]*")?)*)\s*\/?>/g;
  let tags = 0;
  for (const m of h.matchAll(TAG)) {
    tags++;
    for (const a of m[2].matchAll(/([^\s="'<>\/]+)(?:="[^"]*")?/g)) assert.ok(!/^on/i.test(a[1]), `${ctx}: event handler ${a[1]}`);
  }
  assert.equal(tags, (h.match(/</g) || []).length, `${ctx}: a '<' that is not a well-formed tag`);
};
const text = (h) => h.replace(/<[^>]*>/g, ' ');
const q = (id, over = {}) => ({ id, pos: id, place: X, ask: X + '?', look: X, picture: null, options: [X, 'No'], rows: [{ id: 1, title: X, status: 'waiting', stage: 'playtest' }], answers: [], counts: {}, players: 0, ...over });
const card = (over = {}) => ({ id: 3, build: X, start: X, intro: X, status: 'ready', word: 'Playtest', ready_at: 'x', done_at: null, answered: 0, total: 2,
  questions: [q(1), q(2, { place: 'Level 2' })], plan: { moves: 9, event_only: 0, open_questions: 2 }, ...over });
const ans = (over) => ({ id: 1, ts: 't', player: 'me', answer: X, words: X, via: 'ui', ...over });

t('every stored text is escaped, in every state', () => {
  const open = { open: 1 };
  clean(cardHtml(card(), open), 'ready, first open');
  clean(cardHtml(card(), { open: 2, draft: new Map([[2, X]]) }), 'ready, typed words');
  clean(cardHtml(card({ status: 'draft' })), 'draft');
  const answered = card({ answered: 2, questions: [q(1, { answers: [ans(), ans({ id: 2, player: X, via: 'relay' })], counts: { [X]: 2 }, players: 2 }), q(2, { answers: [ans({ answer: 'No' })] })] });
  clean(cardHtml(answered, { open: 1 }), 'ready, answered and open');
  clean(cardHtml(answered, {}), 'ready, answered and closed');
  const done = card({ status: 'done', answered: 2, plan: undefined, moved: [{ id: 5, title: X, status: 'in_progress', stage: 'ready', moved: true }],
    questions: [q(1, { want: X, answers: [ans({ as_hoped: true })], counts: { [X]: 1 }, players: 1 }), q(2, { want: 'No', answers: [ans({ answer: 'No', as_hoped: true, via: 'relay' })] })] });
  clean(cardHtml(done), 'done');
  clean(listHtml({ word: X, playtests: [{ id: 1, build: X, status: 'ready', answered: 1, questions: 2, rows: 3 }] }), 'list');
  clean(listHtml({ word: X, playtests: [] }), 'empty list');
  clean(rowSectionHtml([{ play_id: 1, ask: X, answer: X, words: X }], X), 'row section');
});

t('want never shows on a card that is not done', () => {
  const secret = 'SECRETWANT';
  const h = cardHtml(card({ questions: [q(1, { want: secret, options: ['Yes', 'No'], answers: [ans({ answer: 'Yes', words: '', as_hoped: false })] })], total: 1, answered: 1 }), { open: 1 });
  assert.ok(!h.includes(secret) && !/as hoped/.test(h), 'a ready card shows no verdict');
  const done = cardHtml(card({ status: 'done', plan: undefined, questions: [q(1, { want: 'Yes', options: ['Yes', 'No'], answers: [ans({ answer: 'No', words: '', as_hoped: false }), ans({ id: 2, player: 'P2', answer: 'Yes', words: '', as_hoped: true })], players: 2, counts: { No: 1, Yes: 1 } })], total: 1, answered: 1 }));
  assert.ok(done.includes('not as hoped') && done.includes('as hoped'));
});

t('one question is open; the others are one line of 44 px with a mark', () => {
  const h = cardHtml(card(), { open: 2 });
  assert.equal((h.match(/is-open/g) || []).length, 1);
  assert.equal((h.match(/pc-q is-closed/g) || []).length, 1);
  assert.ok(h.includes('data-act="play-open" data-q="1"'));
  assert.ok(/aria-label="Question 2 of 2"/.test(h));
});

t('typed words and the chosen option survive a draw: they come from the state, not the page', () => {
  const draft = new Map([[1, 'half a sentence']]); const pending = new Map([[1, 'No']]);
  const h = cardHtml(card(), { open: 1, draft, pending });
  assert.ok(h.includes('>half a sentence</textarea>'));
  assert.ok(/data-v="No" aria-pressed="true"/.test(h));
  assert.ok(/data-v="Not sure" aria-pressed="false"/.test(h));
  const again = cardHtml(card({ answered: 1, questions: [q(1, { options: ['Yes', 'No'], answers: [ans({ answer: 'Yes', words: 'saved words' })] }), q(2)] }), { open: 1 });
  assert.ok(again.includes('>saved words</textarea>') && /data-v="Yes" aria-pressed="true"/.test(again), 'a saved answer fills the open question');
  assert.equal(cardHtml(card(), { open: 1, draft, pending }), cardHtml(card(), { open: 1, draft, pending }), 'the same state draws the same page');
});

t('progress has one segment for each question and says how many are answered', () => {
  const p = progressHtml(card({ answered: 1, questions: [q(1, { answers: [ans()] }), q(2), q(3)], total: 3 }));
  assert.equal((p.match(/pc-seg/g) || []).length, 3); assert.equal((p.match(/is-on/g) || []).length, 1);
  assert.ok(p.includes('1 of 3') && p.includes('aria-live="polite"'));
});

t('Finish is disabled with no answer and shows what moves', () => {
  assert.ok(/class="btn primary pc-fin" data-act="play-finish" disabled/.test(cardHtml(card())));
  assert.ok(!/pc-fin"[^>]*disabled/.test(cardHtml(card({ answered: 1 }))));
  assert.equal(finishLine({ moves: 9, open_questions: 2 }), '9 tasks move on. 2 questions stay open.');
  assert.equal(finishLine({ moves: 1, open_questions: 1 }), '1 task moves on. 1 question stays open.');
  assert.equal(finishLine({ moves: 0, open_questions: 0 }), '0 tasks move on. 0 questions stay open.');
});

t('options are buttons in a group with aria-pressed, and Not sure is always last', () => {
  const h = cardHtml(card(), { open: 1 });
  assert.ok(/role="group" aria-label="Your answer"/.test(h));
  const labels = [...h.matchAll(/class="pc-opt"[^>]*>([^<]*)</g)].map((m) => m[1]);
  assert.equal(labels.at(-1), 'Not sure'); assert.equal(labels.length, 3);
  assert.ok(/<label class="pc-wl" for="pc-w-1">What did you see\?<\/label>/.test(h));
});

t('a relayed answer says so on the done card; a page answer does not', () => {
  const done = (via) => cardHtml(card({ status: 'done', plan: undefined, questions: [q(1, { options: ['Yes', 'No'], answers: [ans({ answer: 'Yes', words: 'ok', via })] })], total: 1, answered: 1 }));
  assert.ok(done('relay').includes('<span class="pc-via">relayed</span>'));
  assert.ok(!done('ui').includes('relayed'));
});

t('several players: the counts of each option show', () => {
  const h = cardHtml(card({ questions: [q(1, { options: ['Yes', 'No'], answers: [ans({ answer: 'Yes', words: '' }), ans({ id: 2, player: 'P2', answer: 'No', words: '' })], counts: { Yes: 1, No: 1 }, players: 2 }), q(2)] }), { open: 1 });
  assert.ok(h.includes('Yes 1 · No 1'));
  assert.ok(!cardHtml(card(), { open: 1 }).includes('pc-counts'));
});

t('empty states say what the design says, and the sidebar line shows only with a card', () => {
  const h = listHtml({ word: 'Playtest', playtests: [] });
  assert.ok(h.includes('No playtest yet') && h.includes('A card asks a few questions about one build.') && h.includes('trk play new'));
  assert.equal(sidebarLine({ word: 'Playtest', playtests: [], open_questions: 0 }, false), null);
  assert.deepEqual(sidebarLine({ word: 'Playtest', playtests: [{}], open_questions: 4 }, true), { label: 'Playtest', n: 4, current: true });
  assert.equal(rowSectionHtml([]), '');
  assert.equal(rowSectionHtml(null), '');
});

t('the picture opens in the existing lightbox; a bad path draws nothing', () => {
  const good = cardHtml(card({ questions: [q(1, { picture: 'media/play/a.png' })], total: 1 }), { open: 1 });
  assert.ok(good.includes('data-act="lightbox" data-media="media/play/a.png"'));
  assert.ok(!cardHtml(card({ questions: [q(1, { picture: '../etc/passwd' })], total: 1 }), { open: 1 }).includes('pc-pic'));
});

t('the words of the page follow the house style: no em dash, emoji or exclamation mark', () => {
  const plain = { ...card(), build: 'Build 4', start: './go', intro: 'Ten minutes.', questions: [q(1, { place: 'Level 1', ask: 'Fine?', look: 'Jump.', options: ['Yes', 'No'], picture: 'media/play/a.png' })], total: 1 };
  for (const h of [cardHtml(plain, { open: 1 }), cardHtml({ ...plain, status: 'done', plan: undefined, moved: [{ id: 1, title: 'Row', moved: true }], questions: [q(1, { place: 'L', ask: 'Fine?', options: ['Yes', 'No'], answers: [ans({ answer: 'Yes', words: 'ok', as_hoped: true })] })] }), listHtml({ word: 'Playtest', playtests: [] }), cardHtml({ ...plain, status: 'draft' })]) {
    const s = text(h);
    assert.ok(!/[\u2014\u2013!]/.test(s) && !/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}]/u.test(s), s);
  }
});

console.log(`play tests passed: ${n}`);
