// The playtest card: pure HTML builders (tested by ui/play-test.mjs). Nothing here reads the DOM or the network.
// A card is the answer of /api/play/<id>. `want` is in it only when the card is done. Every stored word goes through esc().
import { esc, icon, plural } from './state.js';
import { thumb, mediaSrc } from './md.js';

export const DEFAULT_WORD = 'Acceptance check';
const NOT_SURE = 'Not sure';
const MAX_ASK_LINE = 110;
const cut = (s, n) => { s = String(s ?? '').replace(/\s+/g, ' ').trim(); return s.length > n ? s.slice(0, n - 1).trimEnd() + '…' : s; };
export const playHref = (id) => (id ? `#/play/${Number(id)}` : '#/play');
export const rowHref = (id) => `#/view/all?peek=${Number(id)}`;
const STATUS_WORD = { draft: 'Draft', ready: 'Ready', done: 'Done' };

// the answer of the person at the page ('me'); a relayed answer of another player counts when there is no answer of 'me'
export const mine = (q) => (q.answers || []).find((a) => a.player === 'me') || null;
export const answered = (q) => (q.answers || []).length > 0;
const shownAnswer = (q) => mine(q) || (q.answers || [])[0] || null;

// ---- the list (#/play)
export function listHtml(list) {
  const word = (list && list.word) || DEFAULT_WORD;
  const cards = (list && list.playtests) || [];
  if (!cards.length) {
    return `<div class="empty">${icon('check')}<h2>No ${esc(word.toLowerCase())} yet</h2><p>A card asks a few questions about one build.</p><p class="mono pc-cmd">trk play new "build 1"</p></div>`;
  }
  const rows = cards.map((c) => `<li><a class="pc-lrow" href="${playHref(c.id)}"><span class="pc-lbuild">${esc(c.build)}</span><span class="pc-lstat">${esc(STATUS_WORD[c.status] || c.status)}</span><span class="pc-lnum num">${Number(c.answered)} of ${Number(c.questions)}</span></a></li>`);
  return `<div class="pc"><header class="pc-head"><h2 class="pc-build">${esc(word)}</h2><p class="pc-intro">One card asks a few questions about one build.</p></header><ul class="pc-list">${rows.join('')}</ul></div>`;
}

// ---- progress: one thin bar of one segment for each question
export function progressHtml(card) {
  const segs = card.questions.map((q) => `<span class="pc-seg${answered(q) ? ' is-on' : ''}"></span>`).join('');
  const t = `${card.answered} of ${card.total}`;
  return `<div class="pc-progress"><div class="pc-bar" role="img" aria-label="${esc(t)} questions answered">${segs}</div><span class="pc-count num" aria-live="polite">${esc(t)}</span></div>`;
}

const counts = (q) => {
  if ((q.players || 0) < 2) return '';
  const all = [...q.options, NOT_SURE].map((o) => [o, (q.counts || {})[o] || 0]).filter(([, n]) => n);
  return `<p class="pc-counts num">${all.map(([o, n]) => `${esc(o)} ${n}`).join(' · ')}</p>`;
};
const mark = (on) => `<span class="pc-mark${on ? ' is-on' : ''}" aria-hidden="true">${on ? icon('check') : ''}</span>`;
const pictureHtml = (q) => (q.picture && mediaSrc(q.picture)
  ? `<button type="button" class="pc-pic media-open" data-act="lightbox" data-media="${esc(q.picture)}" data-caption="${esc(cut(q.ask, 90))}" aria-label="Open the picture: ${esc(cut(q.ask, 90))}">${thumb(q.picture, cut(q.ask, 90))}</button>` : '');
const where = (q) => (q.place ? `<p class="pc-where">${esc(q.place)}</p>` : '');

function closedLine(q, i, total, canOpen) {
  const a = shownAnswer(q);
  const ans = a ? esc(q.players > 1 ? Object.entries(q.counts || {}).map(([k, n]) => `${k} ${n}`).join(', ') : a.answer) : '';
  const tag = canOpen ? `button type="button" data-act="play-open" data-q="${Number(q.id)}" aria-label="Question ${i + 1} of ${total}: ${esc(q.ask)}${a ? '. Answered' : ''}"` : 'div';
  return `<${tag} class="pc-q is-closed">${mark(!!a)}<span class="pc-qask">${esc(cut(q.ask, MAX_ASK_LINE))}</span><span class="pc-qans">${ans}</span></${tag.split(' ')[0]}>`;
}

function optionsHtml(q, current) {
  const all = [...q.options, NOT_SURE];
  return `<div class="pc-opts" role="group" aria-label="Your answer">${all.map((o) => `<button type="button" class="pc-opt" data-act="play-opt" data-q="${Number(q.id)}" data-v="${esc(o)}" aria-pressed="${current === o ? 'true' : 'false'}">${esc(o)}</button>`).join('')}</div>`;
}

function openQuestion(q, i, total, o) {
  const current = o.pending.has(q.id) ? o.pending.get(q.id) : (mine(q) || {}).answer;
  const words = o.draft.has(q.id) ? o.draft.get(q.id) : (mine(q) || {}).words || '';
  const last = i === total - 1;
  const relayed = (q.answers || []).filter((a) => a.via === 'relay');
  return `<article class="pc-q is-open" aria-label="Question ${i + 1} of ${total}">${where(q)}<h3 class="pc-ask">${esc(q.ask)}</h3>${q.look ? `<p class="pc-look">${esc(q.look)}</p>` : ''}${pictureHtml(q)}`
    + `${optionsHtml(q, current)}${counts(q)}${relayed.length ? `<p class="pc-relay">${relayed.map((a) => esc(`${a.player} relayed: ${a.words || ''}`)).join(' · ')}</p>` : ''}`
    + `<label class="pc-wl" for="pc-w-${Number(q.id)}">What did you see?</label><textarea id="pc-w-${Number(q.id)}" class="pc-words grow" rows="2" data-play-words data-q="${Number(q.id)}" maxlength="1000" autocomplete="off">${esc(words)}</textarea>`
    + `<div class="pc-nav"><span class="pc-saved" role="status">${o.saved === q.id ? 'Saved' : ''}</span><button type="button" class="btn" data-act="play-next" data-q="${Number(q.id)}">Next</button></div></article>`;
}

// ---- a question of a done card: read only, with what the team hoped for
function doneQuestion(q) {
  const as = (a) => (a.as_hoped === true ? 'as hoped' : a.as_hoped === false ? 'not as hoped' : '');
  const lines = (q.answers || []).map((a) => `<li><span class="pc-who">${a.player === 'me' ? '' : esc(a.player) + ' '}</span><strong>${esc(a.answer)}</strong>${as(a) ? `<span class="pc-hoped${a.as_hoped ? ' is-ok' : ''}">${as(a)}</span>` : ''}${a.via === 'relay' ? '<span class="pc-via">relayed</span>' : ''}${a.words ? `<span class="pc-said">${esc(a.words)}</span>` : ''}</li>`);
  return `<article class="pc-q is-read">${where(q)}<h3 class="pc-ask">${esc(q.ask)}</h3>${pictureHtml(q)}${lines.length ? `<ul class="pc-answers">${lines.join('')}</ul>` : '<p class="pc-look">No answer.</p>'}${counts(q)}</article>`;
}

export function movedHtml(card) {
  const list = card.moved || [];
  if (!list.length) return '';
  const li = list.map((r) => `<li><a class="lk" href="${rowHref(r.id)}">${esc(r.title)}</a><span class="dim3">${r.moved ? 'moved on' : 'note only'}</span></li>`);
  return `<section class="pc-moved" aria-labelledby="pc-moved-h"><h3 id="pc-moved-h">What moved</h3><ul>${li.join('')}</ul></section>`;
}

export function finishLine(plan) {
  const m = plan.moves || 0; const n = plan.open_questions || 0;
  return `${plural(m, 'task')} move${m === 1 ? 's' : ''} on. ${plural(n, 'question')} stay${n === 1 ? 's' : ''} open.`;
}

// ---- one card. o: { open: question id or null, draft: Map(id -> words), pending: Map(id -> option), saved: id }
export function cardHtml(card, o = {}) {
  o = { many: !!o.many, open: o.open ?? null, draft: o.draft || new Map(), pending: o.pending || new Map(), saved: o.saved ?? null };
  const qs = card.questions || []; const total = qs.length;
  const live = card.status === 'ready'; const done = card.status === 'done';
  const start = card.start ? `<div class="pc-start"><span class="pc-k">How to start</span><code class="pc-cmd mono">${esc(card.start)}</code><button type="button" class="ibtn" data-act="copy" data-text="${esc(card.start)}" aria-label="Copy the start command" title="Copy">${icon('copy')}</button></div>` : '';
  const head = `<header class="pc-head">${o.many ? `<a class="pc-back" href="#/play">All ${esc((card.word || DEFAULT_WORD).toLowerCase())}s</a>` : ''}<h2 class="pc-build">${esc(card.build)}</h2>${card.intro ? `<p class="pc-intro">${esc(card.intro)}</p>` : ''}${start}</header>`;
  const note = card.status === 'draft' ? '<p class="pc-note">This card is a draft. It opens for answers when it is ready.</p>' : '';
  let body = ''; let lastPlace = null;
  qs.forEach((q, i) => {
    if (q.place && q.place !== lastPlace && !(live && o.open === q.id) && !done) body += `<p class="pc-where pc-between">${esc(q.place)}</p>`;
    lastPlace = q.place || lastPlace;
    body += done ? doneQuestion(q) : live && o.open === q.id ? openQuestion(q, i, total, o) : closedLine(q, i, total, live);
  });
  let tail = '';
  if (live) {
    tail = `<div class="pc-finish"><button type="button" class="btn primary pc-fin" data-act="play-finish"${card.answered ? '' : ' disabled'}>Finish</button><p class="pc-note" aria-live="polite">${esc(finishLine(card.plan || {}))}</p></div>`;
  } else if (done) {
    tail = movedHtml(card) + `<p class="pc-note"><button type="button" class="btn sm" data-act="play-reopen">Open the card again</button></p>`;
  }
  return `<div class="pc">${head}${done || card.status === 'draft' ? '' : progressHtml(card)}${note}<div class="pc-qs">${body}</div>${tail}</div>`;
}

// ---- the row panel: the questions that name a row, each a link to its card
export function rowSectionHtml(items, word = DEFAULT_WORD) {
  if (!items || !items.length) return '';
  const li = items.map((x) => `<li><a class="lk" href="${playHref(x.play_id)}">${esc(cut(x.ask, 90))}</a><span class="dim3">${x.answer ? esc(x.answer) + (x.words ? ': ' + esc(cut(x.words, 60)) : '') : 'No answer yet'}</span></li>`);
  return `<div class="sect pc-rowsect"><h3>${esc(word)}</h3><ul>${li.join('')}</ul></div>`;
}

// ---- the sidebar line: shown only when a card exists; the number is the open questions on ready cards
export function sidebarLine(list, current) {
  if (!list || !(list.playtests || []).length) return null;
  return { label: list.word || DEFAULT_WORD, n: Number(list.open_questions) || 0, current: !!current };
}
