// The notes of one part: pure HTML builders for the sidebar group and the page (tested by ui/notes-test.mjs).
// A fact is {id, ts, part, kind, text, proof, picture, ws_id, replaced_by, retired_why}. Every stored word goes through esc().
import { esc, shortDay, STATUS_LABEL } from './state.js';
import { thumb, mediaSrc } from './md.js';

export const KINDS = [['decided', 'Decided'], ['learned', 'Learned'], ['dropped', 'Tried and dropped']];
const KIND_ONE = { decided: 'Decided', learned: 'Learned', dropped: 'Tried and dropped' };
const MAX_CAPTION = 90;                                   // a caption is cut to one line; the stylesheet cuts it to the width
export const noteHref = (part, fact, peek) => {
  const q = [fact ? 'fact=' + Number(fact) : '', peek ? 'peek=' + Number(peek) : ''].filter(Boolean).join('&');
  return `#/notes/${encodeURIComponent(part)}${q ? '?' + q : ''}`;
};
const day = (f) => shortDay(String(f.ts || '').slice(0, 10)) || '';
const fullDay = (f) => String(f.ts || '').slice(0, 10);
const cut = (s, n) => { s = String(s ?? '').replace(/\s+/g, ' ').trim(); return s.length > n ? s.slice(0, n - 1).trimEnd() + '…' : s; };
const withPicture = (f) => !!f.picture && !!mediaSrc(f.picture);

// ---- sidebar: one line for each part with its count of current facts; a part with no facts shows dimmed
export function sidebarHtml(parts, current) {
  if (!parts || !parts.length) return '';
  const cur = String(current ?? '').toLowerCase();
  const items = parts.map((p) => {
    const here = p.name.toLowerCase() === cur ? ' aria-current="page"' : '';
    const dim = p.count ? '' : ' is-dim';
    return `<a class="sb-item${dim}" href="${esc(noteHref(p.name))}" title="${esc(p.name)}" aria-label="${esc(p.name)}, ${p.count} ${p.count === 1 ? 'note' : 'notes'}"${here}><span class="n-ini" aria-hidden="true">${esc([...p.name][0] || '')}</span><span class="t">${esc(p.name)}</span><span class="n num">${Number(p.count) || 0}</span></a>`;
  });
  return `<div class="sb-label">Notes</div>${items.join('')}`;
}

// ---- one row: the full text, a small picture, the date; the proof and the id show when it is opened
function replacedLine(f, byId) {
  if (f.replaced_by != null) {
    const n = byId.get(f.replaced_by);
    return `<span class="n-by">Replaced by f${Number(f.replaced_by)}${n ? ': ' + esc(cut(n.text, MAX_CAPTION)) : ''}</span>`;
  }
  return f.retired_why ? `<span class="n-by">Retired: ${esc(f.retired_why)}</span>` : '';
}
function rowHtml(f, o, byId) {
  const open = o.open.has('f' + f.id) || o.hit === f.id;
  const pic = withPicture(f);
  const body = `<div class="n-proof"><p><span class="n-k">Proof</span> ${esc(f.proof)}</p><p class="n-meta"><span class="num">f${Number(f.id)}</span> · ${esc(KIND_ONE[f.kind] || f.kind)} · <span class="num">${esc(fullDay(f))}</span>${pic ? ` · <button type="button" class="n-see" data-act="lightbox" data-media="${esc(f.picture)}" data-caption="${esc(day(f) + ', ' + cut(f.text, MAX_CAPTION))}">See the picture</button>` : ''}</p></div>`;
  return `<li class="nrow${o.hit === f.id ? ' is-hit' : ''}" id="n-f${Number(f.id)}"><details data-note="f${Number(f.id)}"${open ? ' open' : ''}><summary><span class="n-text">${esc(f.text)}${o.older ? replacedLine(f, byId) : ''}</span>${pic ? `<span class="n-pic" aria-hidden="true">${thumb(f.picture)}</span>` : ''}<span class="n-date num" title="${esc(fullDay(f))}">${esc(day(f))}</span></summary>${body}</details></li>`;
}
const rows = (list, o, byId) => `<ul class="nrows">${list.map((f) => rowHtml(f, o, byId)).join('')}</ul>`;
const section = (title, list, o, byId, id) => (list.length ? `<section class="n-sect" aria-labelledby="${id}"><h3 id="${id}">${esc(title)}</h3>${rows(list, o, byId)}</section>` : '');

// ---- the pictures: the newest current one is the cover; all of them, oldest first, are the strip
export const coverOf = (data) => (data.facts || []).find(withPicture) || null;
export function picturesOf(data) {
  return [...(data.facts || []), ...(data.older || [])].filter(withPicture).sort((a, b) => String(a.ts).localeCompare(String(b.ts)) || a.id - b.id);
}
function coverHtml(f) {
  if (!f) return '';
  const cap = cut(f.text, MAX_CAPTION);
  return `<div class="n-cover"><button type="button" class="media-open" data-act="lightbox" data-media="${esc(f.picture)}" data-caption="${esc(cap)}" aria-label="Open the picture: ${esc(cap)}">${thumb(f.picture, cap)}</button></div>`;
}
function stripHtml(pics) {
  if (pics.length < 2) return '';
  const items = pics.map((f) => {
    const cap = cut(f.text, MAX_CAPTION);
    return `<figure class="n-shot"><button type="button" class="media-open" data-act="lightbox" data-media="${esc(f.picture)}" data-caption="${esc(day(f) + ', ' + cap)}" aria-label="Open the picture from ${esc(day(f))}: ${esc(cap)}">${thumb(f.picture, cap)}</button><figcaption><span class="n-sd num">${esc(day(f))}</span><span class="n-sc">${esc(cap)}</span></figcaption></figure>`;
  });
  return `<section class="n-sect" aria-labelledby="n-h-looked"><h3 id="n-h-looked">How it looked</h3><div class="n-strip">${items.join('')}</div></section>`;
}
function tasksHtml(part, tasks) {
  if (!tasks || !tasks.length) return '';
  const li = tasks.map((t) => `<li><a class="lk" href="${esc(noteHref(part, null, t.id))}">${esc(t.title)}</a><span class="dim3">${esc(STATUS_LABEL[t.status] || t.status || '')}</span></li>`);
  return `<section class="n-sect n-tasks" aria-labelledby="n-h-tasks"><h3 id="n-h-tasks">Tasks</h3><ul>${li.join('')}</ul></section>`;
}

// ---- the page. data: the answer of /api/facts?part=. o: {open: Set of 'f12' and 'older', hit: id}. Nothing here reads the DOM.
export function pageHtml(data, o = {}) {
  o = { open: o.open || new Set(), hit: o.hit != null ? Number(o.hit) : null };
  const facts = data.facts || []; const older = data.older || [];
  const byId = new Map([...facts, ...older].map((f) => [f.id, f]));
  const cover = coverOf(data);
  const head = `<header class="n-head${cover ? ' has-cover' : ''}">${coverHtml(cover)}<h2 class="n-title">${esc(data.part)}</h2></header>`;
  if (!facts.length && !older.length) {
    return `<div class="notes">${head}<p class="n-none">Nothing is saved for this part yet. A note appears here once someone saves a fact for it.</p>${tasksHtml(data.part, data.tasks)}</div>`;
  }
  const by = (k) => facts.filter((f) => f.kind === k);
  const olderOpen = o.open.has('older') || (o.hit != null && older.some((f) => f.id === o.hit));
  const oldHtml = older.length
    ? `<details class="n-older" data-note="older"${olderOpen ? ' open' : ''}><summary><h3 id="n-h-older">Older</h3><span class="n-n num">${older.length}</span></summary>${rows(older, { ...o, older: true }, byId)}</details>` : '';
  return `<div class="notes">${head}${section('Decided', by('decided'), o, byId, 'n-h-decided')}${stripHtml(picturesOf(data))}${section('Learned', by('learned'), o, byId, 'n-h-learned')}${section('Tried and dropped', by('dropped'), o, byId, 'n-h-dropped')}${oldHtml}${tasksHtml(data.part, data.tasks)}</div>`;
}
export const notesEmpty = { none: 'No notes yet', noneHint: 'Add the parts of your project in the config, then notes saved for a part show here.' };
