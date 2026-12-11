// The story of a row: its long text, its pictures, its properties in short. Pure HTML builders (tested by ui/story-test.mjs).
import { S, esc, icon } from './state.js';
import { md, mdInline, embeds, thumb, withoutEmbeds } from './md.js';

// the long text (column details): its first line gives the title of the section when it is a markdown heading, else "History"
export function detailsParts(text) {
  const lines = String(text ?? '').replace(/^\s*\n/, '').split(/\r?\n/);
  const m = /^\s{0,3}#{1,6}[ \t]+(\S.*)$/.exec(lines[0].slice(0, 300));
  const title = m ? m[1].trim().replace(/[ \t]#+$/, '').trim() : '';
  return title ? { title, body: lines.slice(1).join('\n') } : { title: 'History', body: String(text ?? '') };
}
export function detailsHtml(text) {
  if (!String(text ?? '').trim()) return '';
  const p = detailsParts(text);
  return `<div class="sect"><h3>${mdInline(p.title)}</h3><div class="prose">${md(p.body)}</div></div>`;
}

// every picture and video of a row, newest first: its notes, then its decisions, then its own text. One path shows once.
export function rowPictures(w, d, events) {
  const notes = (events || []).filter((e) => e.kind === 'note').sort((a, b) => b.id - a.id).map((e) => e.text);
  const asks = (d?.decisions || []).slice().sort((a, b) => b.id - a.id).flatMap((x) => [x.question, x.options, x.recommendation]);
  const seen = new Set();
  return [...notes, ...asks, w.details, w.outcome, w.problem].flatMap(embeds).filter((m) => !seen.has(m.path) && seen.add(m.path));
}
export function stripHtml(pics) {
  if (!pics.length) return '';
  return `<div class="sect"><h3>Pictures and videos</h3><div class="strip">${pics.map((m) => `<figure class="strip-i"><button type="button" class="media-open" data-act="lightbox" data-media="${esc(m.path)}" data-caption="${esc(m.caption)}" aria-label="Open the picture${m.caption ? ': ' + esc(m.caption) : ''}">${thumb(m.path, m.caption)}</button>${m.caption ? `<figcaption>${esc(m.caption)}</figcaption>` : ''}</figure>`).join('')}</div></div>`;
}

// the first picture of a row (the server finds it), as the cover of its card or a small picture in its list row
export const coverHtml = (w, cls) => { const h = w.cover ? thumb(w.cover) : ''; return h ? `<span class="${cls}" aria-hidden="true">${h}</span>` : ''; };

// the first sentence of a text: markdown marks, headings, lists and pictures are left out
export function firstSentence(text) {
  for (const ln of withoutEmbeds(text).split(/\r?\n/)) {
    const t = ln.trim().replace(/[`*_]+/g, ''); if (!t || /^(#|[-*>|]|\d+[.)]\s|---|```)/.test(t) || /^[A-Z][a-z]+$/.test(t)) continue;
    const m = t.slice(0, 400).match(/^(.{20,}?[.!?])(\s|$)/); return (m ? m[1] : t).slice(0, 180);
  }
  return '';
}
// the line under a row's title: the open question, else the next step, else the problem; never the title again
export function sayOf(w) {
  const same = (t) => String(t).trim().toLowerCase() === String(w.title || '').trim().toLowerCase();
  return [w.question && withoutEmbeds(w.question), w.next_step, firstSentence(w.problem), w.waiting_reason].map((t) => String(t || '').replace(/\s+/g, ' ').trim()).find((t) => t && !same(t)) || '';
}

// ---- a question to answer (a row of the table decisions). Its options: one on each line, else split at ";". An embed in an
// option is its picture. Returns [{text, pics}]; an option that is only a picture is named by its caption.
export function splitOptions(text) {
  const lines = String(text ?? '').split(/\r?\n/).map((x) => x.trim()).filter(Boolean);
  let parts = lines;
  if (lines.length === 1) {
    const held = []; const s = lines[0].replace(/\u0000/g, '').replace(/!\[[^\]\n]{0,300}\]\([^()\s]{1,300}\)/g, (x) => `\u0000${held.push(x) - 1}\u0000`);  // a caption may hold a ";"
    parts = s.split(';').map((x) => x.replace(/\u0000(\d+)\u0000/g, (_, i) => held[i]).trim());
  } else parts = lines.map((x) => x.replace(/^(?:[-*+]|\d{1,2}[.)])\s+/, ''));
  return parts.map((x) => { const pics = embeds(x); const words = withoutEmbeds(x).replace(/\s+/g, ' ').trim(); return { text: words || pics.map((p) => p.caption).find(Boolean) || '', pics }; }).filter((o) => o.text);
}
const pick = (p) => `<button type="button" class="media-open" data-act="lightbox" data-media="${esc(p.path)}" data-caption="${esc(p.caption)}" aria-label="Open the picture${p.caption ? ': ' + esc(p.caption) : ''}">${thumb(p.path, p.caption)}</button>`;
export function questionCard(x) {
  const id = Number(x.id); const done = S.answered.has(id);
  const q = `<div class="q-text">${md(x.question)}</div>`;
  if (done) return `<section class="q-card q-done" aria-label="Answered question">${q}<p class="q-say">${icon('check')}<span>You decided: <strong>${esc(x.quote || 'done')}</strong></span><button type="button" class="btn sm" data-act="answer-undo" data-id="${id}">Undo</button></p></section>`;
  const opts = splitOptions(x.options);
  const rec = String(x.recommendation ?? '').trim();
  const opt = (o, i) => `<div class="q-opt">${o.pics.map(pick).join('')}<button type="button" class="q-btn" data-act="answer" data-id="${id}" data-i="${i}">${esc(o.text)}</button></div>`;
  return `<section class="q-card" aria-label="Question for you">${q}${opts.length ? `<div class="q-opts${opts.some((o) => o.pics.length) ? ' with-pics' : ''}">${opts.map(opt).join('')}</div>` : ''}${rec ? `<div class="q-rec"><span>My pick:</span> ${mdInline(rec)}</div>` : ''}
    <div class="q-other"><input class="field-input" data-enter="answer" data-id="${id}" value="${esc(S.answerText.get(id) || '')}" placeholder="Other, or add a word" aria-label="Other, or add a word" autocomplete="off"><button type="button" class="btn" data-act="answer" data-id="${id}">Save</button></div></section>`;
}
// what the answer is: the option that was clicked, plus the typed words
export const answerText = (option, words) => [option, String(words ?? '').trim()].filter(Boolean).map((t, i, all) => (i < all.length - 1 && !/[.!?]$/.test(t) ? t + '.' : t)).join(' ');
// open questions, and those answered in this page view (S.answered), on top of the overview
export const questionsHtml = (d) => (d?.decisions || []).filter((x) => x.status === 'open' || S.answered.has(Number(x.id))).map(questionCard).join('');

// ---- "Not clear": the notes of a reader that are newer than the row's last note "cleared: ..." (as the view unclear)
export function unclearNotes(events) {
  const notes = (events || []).filter((e) => e.kind === 'note').sort((a, b) => b.id - a.id);
  const end = notes.findIndex((e) => /^cleared:/i.test(e.text));
  return (end < 0 ? notes : notes.slice(0, end)).filter((e) => /^not clear: /i.test(e.text));
}
export function unclearHtml(events) {
  const list = unclearNotes(events); if (!list.length) return '';
  return `<div class="unclear" role="note">${icon('unclear')}<div>${list.map((e) => `<p>${mdInline(e.text)}</p>`).join('')}</div><button type="button" class="btn sm" data-act="cleared" data-text="answered on the page" title="Say that this is clear now">Clear now</button></div>`;
}
