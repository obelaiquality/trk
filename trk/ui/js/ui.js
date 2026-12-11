// Floating UI: toasts, undo stack, pickers (popovers), context menus, search and quick-capture palette.
import { S, $, esc, icon, trySet, loadList, listRows, CATEGORY_MARKS, markLabel } from './state.js';

// ---- auto-growing text fields: wrap, grow with the content up to 8 lines (CSS max-height), shrink back, scroll inside after that
export function autoGrow(el) {
  if (!el || el.tagName !== 'TEXTAREA') return;
  if (!el.hasAttribute('data-multiline') && /\n/.test(el.value)) el.value = el.value.replace(/\s*\n\s*/g, ' ');
  el.style.height = 'auto';
  el.style.height = (el.scrollHeight + el.offsetHeight - el.clientHeight) + 'px';
}
export const growAll = (root = document) => root.querySelectorAll('textarea.grow').forEach(autoGrow);

// ---- toasts and undo
export function toast(text, { undo = false, error = false, retry = null } = {}) {
  const host = $('#toasts');
  while (host.children.length >= 3) host.firstChild.remove();
  const el = document.createElement('div');
  el.className = 'toast' + (error ? ' err' : '');
  el.setAttribute('role', error ? 'alert' : 'status');
  el.innerHTML = `<span>${esc(text)}</span>`;
  if (undo) el.insertAdjacentHTML('beforeend', `<button type="button" data-u="undo">Undo</button>`);
  if (retry) el.insertAdjacentHTML('beforeend', `<button type="button" data-u="retry">Retry</button>`);
  if (error) el.insertAdjacentHTML('beforeend', `<button type="button" data-u="x" aria-label="Dismiss">${icon('close')}</button>`);
  host.appendChild(el);
  let left = error ? Infinity : undo ? 8000 : 4000, t0 = Date.now(), timer = null, paused = false;
  const tick = () => { if (!paused && !document.hidden && document.hasFocus()) { left -= Date.now() - t0; } t0 = Date.now(); if (left <= 0) el.remove(); else if (left !== Infinity) timer = setTimeout(tick, 250); };
  if (left !== Infinity) timer = setTimeout(tick, 250);
  el.addEventListener('mouseenter', () => { paused = true; });
  el.addEventListener('mouseleave', () => { paused = false; t0 = Date.now(); });
  el.addEventListener('click', (e) => {
    const b = e.target.closest('button'); if (!b) return;
    clearTimeout(timer); el.remove();
    if (b.dataset.u === 'undo') S.fn.undo();
    if (b.dataset.u === 'retry' && retry) retry();
  });
  return el;
}
export function pushUndo(entry) { S.undo.push(entry); if (S.undo.length > 50) S.undo.shift(); S.redo.length = 0; }

// ---- layers (only one at a time)
function openLayer(kind, el, restore) {
  closeLayer(true);
  S.layer = { kind, el, restore: restore || document.activeElement };
  $('#layer').appendChild(el);
}
export function closeLayer(silent) {
  const L = S.layer; if (!L) return;
  S.layer = null; L.el.remove(); $('#layer .backdrop')?.remove();
  if (!silent && L.restore && L.restore.focus && document.contains(L.restore)) L.restore.focus();
  else if (!silent) $('#list')?.focus();
}
export const layerOpen = () => !!S.layer;

// ---- generic filterable picker
// opts: {anchor: Element|{x,y}, title, options:[{value,label,icon,cls,hint}], current, free:(text)=>option|null, text:bool, placeholder, onPick}
export function openPicker(o) {
  const el = document.createElement('div');
  el.className = 'pop'; el.setAttribute('role', 'dialog'); el.setAttribute('aria-label', o.title || 'Choose');
  const ctl = o.text ? `<textarea class="grow" rows="1"${o.multiline ? ' data-multiline' : ''}` : '<input type="text"';
  el.innerHTML = `${ctl} aria-label="${esc(o.title || 'Filter')}" placeholder="${esc(o.placeholder || 'Type to filter')}" autocomplete="off" spellcheck="${o.text ? 'true' : 'false'}">${o.text ? '</textarea>' : ''}<div class="opts" role="listbox"></div>`;
  openLayer('pick', el);
  const input = $(o.text ? 'textarea' : 'input', el), list = $('.opts', el);
  if (o.value != null) input.value = o.value;
  let shown = [], idx = 0;
  const render = () => {
    const t = input.value.trim().toLowerCase();
    shown = o.text ? [] : o.options.filter((x) => !t || x.label.toLowerCase().includes(t));
    if (o.free) { const f = o.free(input.value.trim()); if (f) shown = [...shown, f]; }
    if (o.text) { shown = input.value.trim() ? [{ value: input.value.trim(), label: o.confirmLabel || 'Save' }] : []; }
    if (idx >= shown.length) idx = Math.max(0, shown.length - 1);
    list.innerHTML = shown.length ? shown.map((x, i) => `<div class="opt" role="option" data-i="${i}" aria-selected="${i === idx}">${x.icon ? icon(x.icon) : ''}<span class="t">${esc(x.label)}</span>${x.value === o.current ? `<span class="cur">${icon('check')}</span>` : ''}</div>`).join('') : `<div class="opt dim3">${o.text ? 'Type the text, then press Enter to save' : 'No match. Press Esc to close.'}</div>`;
    $(`[data-i="${idx}"]`, list)?.scrollIntoView({ block: 'nearest' });
  };
  const commit = (i) => { const x = shown[i]; if (!x) return; closeLayer(); o.onPick(x.value, x); };
  input.addEventListener('input', () => { idx = 0; autoGrow(input); render(); });
  input.addEventListener('keydown', (e) => {
    e.stopPropagation();
    if (e.key === 'Escape') { e.preventDefault(); closeLayer(); }
    else if (e.key === 'ArrowDown') { e.preventDefault(); idx = Math.min(shown.length - 1, idx + 1); render(); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); idx = Math.max(0, idx - 1); render(); }
    else if (e.key === 'Enter') { if (e.shiftKey && o.multiline) return; e.preventDefault(); if (!e.shiftKey) commit(idx); }
    else if (e.key === 'Tab') { e.preventDefault(); }
  });
  list.addEventListener('mousedown', (e) => e.preventDefault());
  list.addEventListener('click', (e) => { const r = e.target.closest('.opt[data-i]'); if (r) commit(+r.dataset.i); });
  // backdrop to catch outside clicks (transparent)
  const bd = document.createElement('div'); bd.className = 'backdrop'; bd.style.background = 'transparent'; bd.style.zIndex = '59';
  bd.addEventListener('mousedown', () => closeLayer());
  $('#layer').appendChild(bd);
  // position
  const a = o.anchor; let x = 24, y = 80;
  if (a && a.getBoundingClientRect) { const r = a.getBoundingClientRect(); x = r.left + 24; y = r.bottom + 4; if (a.closest('.panel')) { x = r.left; } }
  else if (a) { x = a.x; y = a.y; }
  x = Math.max(8, Math.min(x, window.innerWidth - 248)); y = Math.max(8, Math.min(y, window.innerHeight - (o.text ? 150 : 330)));  // one text field needs less room than a list
  el.style.left = x + 'px'; el.style.top = y + 'px';
  render(); input.focus(); input.select(); autoGrow(input);
}

// ---- icon grid picker (category marks): search, arrow keys, Enter, Esc
export function openIconGrid(o) {
  const el = document.createElement('div');
  el.className = 'pop icongrid'; el.setAttribute('role', 'dialog'); el.setAttribute('aria-label', o.title || 'Choose an icon');
  el.innerHTML = `<input type="text" aria-label="Search icons" placeholder="Search icons" autocomplete="off" spellcheck="false"><div class="igrid" role="listbox" aria-label="Icons"></div>`;
  openLayer('pick', el);
  const input = $('input', el), grid = $('.igrid', el);
  let shown = [], idx = 0;
  const render = () => {
    const t = input.value.trim().toLowerCase();
    shown = CATEGORY_MARKS.filter((id) => !t || markLabel(id).toLowerCase().includes(t) || id.includes(t));
    idx = Math.min(idx, Math.max(0, shown.length - 1));
    grid.innerHTML = shown.length ? shown.map((id, i) => `<button type="button" class="ig" role="option" tabindex="-1" data-i="${i}" aria-selected="${i === idx}" aria-label="${esc(markLabel(id))}" title="${esc(markLabel(id))}">${icon('cat_' + id)}</button>`).join('') : '<div class="none">No match</div>';
  };
  const cols = () => Math.max(1, Math.round(grid.clientWidth / 36));
  const commit = (i) => { const id = shown[i]; if (!id) return; closeLayer(); o.onPick(id); };
  input.addEventListener('input', () => { idx = 0; render(); });
  input.addEventListener('keydown', (e) => {
    e.stopPropagation(); const n = shown.length; if (!n && e.key !== 'Escape') return;
    const mv = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: cols(), ArrowUp: -cols() }[e.key];
    if (e.key === 'Escape') { e.preventDefault(); closeLayer(); }
    else if (mv) { e.preventDefault(); idx = Math.max(0, Math.min(n - 1, idx + mv)); render(); }
    else if (e.key === 'Enter') { e.preventDefault(); commit(idx); }
    else if (e.key === 'Tab') e.preventDefault();
  });
  grid.addEventListener('mousedown', (e) => e.preventDefault());
  grid.addEventListener('click', (e) => { const b = e.target.closest('.ig'); if (b) commit(+b.dataset.i); });
  const bd = document.createElement('div'); bd.className = 'backdrop'; bd.style.background = 'transparent'; bd.style.zIndex = '59';
  bd.addEventListener('mousedown', () => closeLayer()); $('#layer').appendChild(bd);
  const a = o.anchor || { x: 24, y: 80 };
  const x = Math.max(8, Math.min(a.x, window.innerWidth - 296)), y = Math.max(8, Math.min(a.y, window.innerHeight - 260));
  el.style.left = x + 'px'; el.style.top = y + 'px';
  render(); input.focus();
}

// ---- command palette
export function openPalette(prefill = '') {
  const el = document.createElement('div');
  el.className = 'palette'; el.setAttribute('role', 'dialog'); el.setAttribute('aria-label', 'Search and quick add');
  el.innerHTML = `<input type="text" aria-label="Search or run a command" placeholder="Search workstreams, run an action, or type to add" autocomplete="off" spellcheck="false"><div class="opts" role="listbox"></div>`;
  const bd = document.createElement('div'); bd.className = 'backdrop';
  openLayer('palette', el);
  $('#layer').insertBefore(bd, el);
  bd.addEventListener('mousedown', () => closeLayer());
  const input = $('input', el), list = $('.opts', el);
  input.value = prefill;
  let shown = [], idx = 0, remote = [], rtimer = null;
  const fuzzy = (hay, needle) => { hay = hay.toLowerCase(); if (!needle) return 1; if (hay.includes(needle)) return hay.startsWith(needle) ? 4 : 3; const ws = needle.split(/\s+/).filter(Boolean); return ws.length > 1 && ws.every((w) => hay.includes(w)) ? 2 : 0; };
  const build = () => {
    let t = input.value.trim(); let scope = '';
    if (/^[>@#!]/.test(t)) { scope = t[0]; t = t.slice(1).trim(); }
    const tl = t.toLowerCase();
    const groups = [];
    const cmds = S.fn.commands().filter((c) => c.ok === undefined || c.ok());
    const cm = cmds.filter((c) => !tl || fuzzy(c.label, tl)).sort((a, b) => fuzzy(b.label, tl) - fuzzy(a.label, tl));
    if (scope === '>' || (!scope)) groups.push(['Commands', cm.slice(0, scope === '>' ? 40 : tl ? 8 : 12)]);
    if (!scope || scope === '#') {
      const cats = S.fn.catCommands().filter((c) => !tl || fuzzy(c.label, tl));
      if (scope === '#' || tl) groups.push(['Categories', cats]);
    }
    if (scope === '!') groups.push(['Priority', ['P1', 'P2', 'P3'].map((p) => ({ label: `Show ${p} workstreams`, run: () => S.fn.go(`#/view/all?q=${p}`) }))]);
    if (!scope && tl) {
      const ws = [...S.ws.values()].map((w) => ({ w, s: Math.max(fuzzy(w.title, tl), String(w.id) === tl ? 5 : 0, fuzzy(w.next_step || '', tl) ? 0.5 : 0, fuzzy(w.waiting_on || '', tl) ? 0.4 : 0) })).filter((x) => x.s > 0).sort((a, b) => b.s - a.s).slice(0, 8);
      groups.push(['Workstreams', ws.map(({ w }) => ({ label: w.title, sub: `#${w.id}`, run: () => S.fn.openWs(w.id), icon: w.status }))]);
      const notes = [...S.fn.noteCommands().filter((c) => fuzzy(c.label, tl)), ...remote.filter((r) => r.kind === 'fact').map((r) => ({ label: r.snippet.replace(/[\[\]]/g, ''), sub: `${r.title} \u00b7 f${r.ref}`, icon: 'log', run: () => S.fn.openFact(r.title, r.ref) }))];
      if (notes.length) groups.push(['Notes', notes.slice(0, 10)]);
      if (remote.some((r) => r.kind !== 'fact')) groups.push(['Items and messages', remote.filter((r) => r.kind !== 'fact').map((r) => ({ label: r.title, sub: r.kind, run: () => S.fn.openWs(r.ws_id ?? r.ref) }))]);
    }
    if (scope === '@') {
      const names = new Map();
      if (!S.lists.stakeholders) loadList('stakeholders').then(render, () => {});
      for (const s of listRows('stakeholders') || []) names.set(s.person, (names.get(s.person) || []).concat(s.ws_id));
      const rows = [...names].filter(([n]) => !tl || n.toLowerCase().includes(tl)).slice(0, 12);
      groups.push(['People', rows.length ? rows.map(([n, ids]) => ({ label: n, sub: `${ids.length} workstreams`, run: () => S.fn.openWs(ids[0]) })) : [{ label: 'Loading people', run: () => {} }]]);
    }
    if (!scope && t.length >= 2) {
      const ctx = S.fn.ctxWs();
      const pm = t.match(/^(add item|item|add note|note|new workstream|new)\s*:\s*(.*)$/i);
      const kind = pm ? (/note/i.test(pm[1]) ? 'note' : /item/i.test(pm[1]) ? 'item' : 'ws') : null;
      const txt = pm ? pm[2].trim() : t;
      const defs = [
        ['item', { label: `Add item: ${txt}`, icon: 'plus', ok: !!ctx, run: () => S.fn.addItem(ctx, txt), sub: ctx ? `to #${ctx}` : 'select a workstream first' }],
        ['note', { label: `Add note: ${txt}`, icon: 'edit', ok: !!ctx, run: () => S.fn.addNote(ctx, txt), sub: ctx ? `on #${ctx}` : 'select a workstream first' }],
        ['ws', { label: `New workstream: ${txt}`, icon: 'plus', ok: true, run: () => S.fn.newWs(txt) }],
      ].filter(([k]) => !kind || k === kind).map(([, d]) => d).filter((d) => d.ok && txt);
      if (kind) groups.unshift(['Quick capture', defs]); else groups.push(['Quick capture', defs]);
    }
    shown = []; let html = '';
    for (const [name, rows] of groups) {
      if (!rows.length) continue;
      html += `<div class="gl">${esc(name)}</div>`;
      for (const r of rows) { html += `<div class="opt" role="option" data-i="${shown.length}" aria-selected="${shown.length === idx}">${r.icon ? icon(r.icon) : ''}<span class="t">${esc(r.label)}${r.sub ? `<span class="sub">${esc(r.sub)}</span>` : ''}</span></div>`; shown.push(r); }
    }
    return html || `<div class="opt dim3">Nothing matches. Keep typing to add an item or note.</div>`;
  };
  const render = () => { if (idx >= shown.length) idx = 0; list.innerHTML = build(); if (idx >= shown.length) idx = 0; $(`[data-i="${idx}"]`, list)?.setAttribute('aria-selected', 'true'); $(`[data-i="${idx}"]`, list)?.scrollIntoView({ block: 'nearest' }); };
  const run = (i) => { const r = shown[i]; if (!r) return; closeLayer(true); r.run(); };
  input.addEventListener('input', () => {
    idx = 0; render(); clearTimeout(rtimer);
    const t = input.value.trim();
    if (t.length >= 2 && !/^[>@#!]/.test(t)) rtimer = setTimeout(async () => { try { remote = await S.fn.search(t); render(); } catch { remote = []; } }, 150);
  });
  input.addEventListener('keydown', (e) => {
    e.stopPropagation();
    if (e.key === 'Escape') { e.preventDefault(); closeLayer(); }
    else if (e.key === 'ArrowDown') { e.preventDefault(); idx = Math.min(shown.length - 1, idx + 1); render(); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); idx = Math.max(0, idx - 1); render(); }
    else if (e.key === 'Enter') { e.preventDefault(); run(idx); }
  });
  list.addEventListener('mousedown', (e) => e.preventDefault());
  list.addEventListener('click', (e) => { const r = e.target.closest('.opt[data-i]'); if (r) run(+r.dataset.i); });
  list.addEventListener('mousemove', (e) => { const r = e.target.closest('.opt[data-i]'); if (r && +r.dataset.i !== idx) { idx = +r.dataset.i; $$$(list, idx); } });
  render(); input.focus();
}
function $$$(list, idx) { list.querySelectorAll('.opt[data-i]').forEach((o) => o.setAttribute('aria-selected', String(+o.dataset.i === idx))); }

// ---- context menu: items [{label, icon, run, children, sep, danger, disabled, current}]
export function openMenu(items, at, restore) {
  const el = document.createElement('div');
  el.className = 'menu'; el.setAttribute('role', 'menu');
  const bd = document.createElement('div'); bd.className = 'backdrop'; bd.style.background = 'transparent'; bd.style.zIndex = '59';
  openLayer('menu', el, restore); $('#layer').insertBefore(bd, el);
  const kill = (e) => { e.preventDefault(); closeLayer(true); };
  bd.addEventListener('pointerdown', kill); bd.addEventListener('contextmenu', kill);
  const subs = [];
  const build = (list, host) => {
    host.innerHTML = list.map((it, i) => it.sep ? '<div class="msep" role="separator"></div>' : `<button type="button" role="menuitem" class="mi${it.danger ? ' bad' : ''}" data-i="${i}"${it.disabled ? ' disabled' : ''}>${it.icon ? icon(it.icon) : '<span class="mi-ic"></span>'}<span class="t">${esc(it.label)}</span>${it.current ? `<span class="cur">${icon('check')}</span>` : ''}${it.children ? `<span class="chv">${icon('chev')}</span>` : ''}</button>`).join('');
    let openSub = null;
    const closeSub = () => { if (openSub) { openSub.el.remove(); subs.splice(subs.indexOf(openSub), 1); openSub = null; } };
    const open = (btn, it) => {
      closeSub(); if (!it.children) return;
      const sub = document.createElement('div'); sub.className = 'menu sub'; sub.setAttribute('role', 'menu');
      el.parentNode.appendChild(sub); build(it.children, sub);
      const r = btn.getBoundingClientRect(); place(sub, r.right - 4, r.top - 4, r.left + 4);
      openSub = { el: sub }; subs.push(openSub);
    };
    host.addEventListener('pointerover', (e) => { const b = e.target.closest('.mi'); if (!b || b.parentNode !== host) return; const it = list[+b.dataset.i]; if (it.children) open(b, it); else closeSub(); });
    host.addEventListener('click', (e) => { const b = e.target.closest('.mi'); if (!b || b.disabled) return; const it = list[+b.dataset.i]; if (it.children) { open(b, it); return; } closeLayer(true); it.run && it.run(b); });
  };
  const place = (m, x, y, flipX) => {
    m.style.left = '0px'; m.style.top = '0px';
    const w = m.offsetWidth, h = m.offsetHeight;
    if (x + w > innerWidth - 8) x = Math.max(8, flipX != null ? flipX - w : innerWidth - w - 8);
    y = Math.max(8, Math.min(y, innerHeight - h - 8));
    m.style.left = x + 'px'; m.style.top = y + 'px';
  };
  build(items, el);
  const closeAll = () => { subs.forEach((x) => x.el.remove()); };
  const onScroll = (e) => { if (S.layer && S.layer.el === el && !el.contains(e.target) && !subs.some((x) => x.el.contains(e.target))) closeLayer(true); };
  const L = S.layer; const origRemove = L.el.remove.bind(L.el); L.el.remove = () => { closeAll(); window.removeEventListener('scroll', onScroll, true); origRemove(); };
  place(el, at.x, at.y);
  window.addEventListener('scroll', onScroll, true);
  $('.mi:not([disabled])', el)?.focus({ preventScroll: true });
}
export { trySet };
