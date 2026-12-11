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

// ---- sidebar. Few parts, no groups: one line for each part. Groups (config part_groups): one line for each group with its count,
// closed unless `open` holds it; its parts show under it. Many parts and no groups: one line, "Notes", that leads to the overview.
// The round letter (n-ini) shows only in the narrow rail, where the names are hidden; the stylesheet decides.
export const FLAT_MAX = 8;
const ARTICLES = new Set(['the', 'a', 'an']);
export const initial = (name) => {
  const words = String(name ?? '').trim().split(/\s+/).filter(Boolean);
  const w = words.find((x) => !ARTICLES.has(x.toLowerCase())) || words[0] || '';
  return [...w.replace(/^[^\p{L}\p{N}]+/u, '')][0] || [...w][0] || '';
};
const total = (parts) => parts.reduce((n, p) => n + (Number(p.count) || 0), 0);
const noteWord = (n) => (n === 1 ? 'note' : 'notes');
export const groupOf = (groups, part) => ((groups || []).find((g) => g.parts.some((p) => String(p).toLowerCase() === String(part ?? '').toLowerCase())) || {}).name || null;
function partLine(p, cur, sub) {
  const here = p.name.toLowerCase() === cur ? ' aria-current="page"' : '';
  return `<a class="sb-item${sub ? ' sb-sub-item' : ''}${p.count ? '' : ' is-dim'}" href="${esc(noteHref(p.name))}" title="${esc(p.name)}" aria-label="${esc(p.name)}, ${Number(p.count) || 0} ${noteWord(p.count)}"${here}><span class="n-ini" aria-hidden="true">${esc(initial(p.name))}</span><span class="t">${esc(p.name)}</span><span class="n num">${Number(p.count) || 0}</span></a>`;
}
export function sidebarHtml(parts, current, o = {}) {
  if (!parts || !parts.length) return '';
  const cur = String(current ?? '').toLowerCase();
  const groups = o.groups && o.groups.length ? o.groups : null; const open = o.open || new Set();
  if (!groups && parts.length > FLAT_MAX) {
    const n = total(parts);
    return `<div class="sb-label">Notes</div><a class="sb-item" href="#/notes" title="Notes" aria-label="Notes, ${n} ${noteWord(n)}"${o.overview ? ' aria-current="page"' : ''}><span class="n-ini" aria-hidden="true">N</span><span class="t">Notes</span><span class="n num">${n}</span></a>`;
  }
  const label = `<a class="sb-label sb-label-link" href="#/notes" title="All notes">Notes</a>`;
  if (!groups) return label + parts.map((p) => partLine(p, cur, false)).join('');
  const byName = new Map(parts.map((p) => [p.name, p]));
  const lines = groups.map((g) => {
    const isOpen = open.has(g.name);
    const kids = g.parts.map((n) => byName.get(n)).filter(Boolean);
    return `<button type="button" class="sb-item sb-grp" data-act="note-group" data-ngroup="${esc(g.name)}" aria-expanded="${isOpen}" title="${esc(g.name)}" aria-label="${esc(g.name)}, ${Number(g.count) || 0} ${noteWord(g.count)}"><span class="n-chev" aria-hidden="true"></span><span class="n-ini" aria-hidden="true">${esc(initial(g.name))}</span><span class="t">${esc(g.name)}</span><span class="n num">${Number(g.count) || 0}</span></button>`
      + (isOpen ? `<div class="sb-sub">${kids.map((p) => partLine(p, cur, true)).join('')}</div>` : '');
  });
  return label + lines.join('');
}

// ---- the overview page (#/notes): each group a small section, each part a row with its count and its newest fact
const MAX_SNIP = 70;
export function partMatches(p, q) {
  const words = String(q ?? '').toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return true;
  const hay = [p.name, ...(p.words || [])].join(' ').toLowerCase();
  return words.every((w) => hay.includes(w));
}
function overviewRow(p) {
  const nw = p.newest;
  const snip = nw ? `<span class="n-pday num">${esc(shortDay(String(nw.ts || '').slice(0, 10)) || '')}</span>${esc(cut(nw.text, MAX_SNIP))}` : 'No notes yet';
  return `<li><a class="n-prow${p.count ? '' : ' is-dim'}" href="${esc(noteHref(p.name))}"><span class="n-pname">${esc(p.name)}</span><span class="n-psnip">${snip}</span><span class="n-pn num" title="${Number(p.count) || 0} current ${noteWord(p.count)}">${Number(p.count) || 0}</span></a></li>`;
}
export function overviewResultsHtml(parts, groups, q = '') {
  const shown = (parts || []).filter((p) => partMatches(p, q));
  if (!shown.length) return `<p class="n-none">${(parts || []).length ? `No part matches “${esc(String(q).trim())}”.` : 'No parts are set.'}</p>`;
  const byName = new Map(shown.map((p) => [p.name, p]));
  const sect = (title, list, id) => `<section class="n-sect" aria-labelledby="${id}">${title == null ? `<h3 id="${id}" class="n-sr">All parts</h3>` : `<h3 id="${id}">${esc(title)}<span class="n-n num">${list.length}</span></h3>`}<ul class="n-parts">${list.map(overviewRow).join('')}</ul></section>`;
  if (!groups || !groups.length) return sect(null, shown, 'n-g-all');
  return groups.map((g, i) => ({ g, list: g.parts.map((n) => byName.get(n)).filter(Boolean), i })).filter((x) => x.list.length).map((x) => sect(x.g.name, x.list, 'n-g-' + x.i)).join('');
}
export function overviewHtml(parts, groups, q = '') {
  const n = total(parts || []);
  return `<div class="notes n-over"><header class="n-ohead"><h2 class="n-title">Notes</h2><span class="n-total num">${(parts || []).length} parts, ${n} ${noteWord(n)}</span></header>`
    + `<input id="n-filter" class="n-filter" type="search" data-enter="notes-filter" placeholder="Filter parts" aria-label="Filter parts by name" autocomplete="off" spellcheck="false" value="${esc(q)}">`
    + `<div id="n-results">${overviewResultsHtml(parts, groups, q)}</div></div>`;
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
