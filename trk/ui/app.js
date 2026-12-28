import { STAGES } from './js/state.js';
// Orchestrator app: boot, routing, data, actions, keyboard. One ES module plus helpers in ./js/.
import { CFG, isHidden, applyConfig, S, $, $$, esc, icon, get, send, slug, AP_KINDS, refreshViews, OTHER, AUTOPILOT, CATS, STATUSES, STATUS_LABEL, HEALTH_LABEL, PRIORITIES, wsById, isLive, isOverdue, onMe, waitPeople, wsOfKey, addDays, nextMonday, distinct, loadAggregate, isAggregate, loadEvents, refreshFiles, trySet, relDue, ApiError } from './js/state.js';
import { autoGrow, growAll, openIconGrid, toast, pushUndo, openPicker, openPalette, openMenu, closeLayer } from './js/ui.js';
import { initDrag } from './js/drag.js';
import { initSidebarResize, applySidebarW } from './js/sidebar.js';
import { buildListSkeleton, AP_GROUPS, renderSidebar, renderHeader, renderBody, currentModel, shownViews, listName, isListRoute, applyCursorAttrs, pageTitle, viewCount, toggleBoardFold } from './js/list.js';
import { renderPanel, nextHintHtml } from './js/panel.js';
import { answerText, splitOptions } from './js/story.js';
import { initMedia, openPicture } from './js/media.js';
import { noteHref, overviewResultsHtml } from './js/notes.js';
const notesResults = () => overviewResultsHtml(S.notes.parts, S.notes.groups, S.noteFilter);
import { mine, finishLine } from './js/play.js';
import { createRenew } from './js/renew.js';
import { HIDDEN_KINDS, historySplit } from './js/timeline.js';


// ------------------------------------------------------------------ theme and density
function applyTheme() {
  const r = document.documentElement;
  if (S.theme === 'light' || S.theme === 'dark') r.setAttribute('data-theme', S.theme); else r.removeAttribute('data-theme');
  requestAnimationFrame(() => { $('#theme-color').content = getComputedStyle(document.body).backgroundColor; });
}
const effectiveTheme = () => document.documentElement.getAttribute('data-theme') || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
function toggleTheme() { S.theme = effectiveTheme() === 'dark' ? 'light' : 'dark'; trySet('theme', S.theme); applyTheme(); }
function setDensity(d) { S.density = d; trySet('density', d); document.documentElement.setAttribute('data-density', d); toast(`Row height set to ${d}px`); }
function toggleNoteGroup(name) {
  if (S.noteGroups.has(name)) S.noteGroups.delete(name); else S.noteGroups.add(name);
  try { localStorage.setItem('trk.noteGroups', JSON.stringify([...S.noteGroups])); } catch { /* storage unavailable */ }
  renderSidebar();
}
function toggleSidebar() { S.collapsedSb = !S.collapsedSb; try { localStorage.setItem('trk.sidebarCollapsed', S.collapsedSb ? '1' : '0'); } catch { /* storage unavailable */ } $('#app').dataset.collapsed = S.collapsedSb ? '1' : '0'; applySidebarW(); renderHeader(currentModel()); }
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', applyTheme);

// ------------------------------------------------------------------ routing
function parseHash() {
  const h = location.hash.replace(/^#/, '') || '/view/needs_me';
  const [path, qs] = h.split('?'); const segs = path.split('/').filter(Boolean);
  const p = new URLSearchParams(qs || '');
  let name = segs[0] || 'view', arg = segs[1] ?? null;
  if (name === 'view' && !arg) arg = 'needs_me';
  if (name === 'ws') arg = Number(arg);
  if (name === 'play' && arg) arg = Number(arg) || null;
  if (name === 'notes' && arg) { try { arg = decodeURIComponent(arg); } catch { /* keep the raw text */ } }
  S.fact = Number(p.get('fact')) || null;
  S.route = { name, arg }; if (p.get('mode') === 'board' || p.get('mode') === 'list') S.mode = p.get('mode'); S.peek = Number(p.get('peek')) || null; S.q = p.get('q') || ''; S.group = p.get('group') || null;
}
function hashFor(route, { peek, q, group, mode, fact } = {}) {
  let h = `#/${route.name}${route.arg != null ? '/' + (route.name === 'notes' ? encodeURIComponent(route.arg) : route.arg) : ''}`; const p = new URLSearchParams();
  if (peek) p.set('peek', peek); if (q) p.set('q', q); if (group) p.set('group', group); if (fact) p.set('fact', fact); if (mode === 'board') p.set('mode', 'board');
  const s = p.toString(); return s ? h + '?' + s : h;
}
const go = (h) => { if (location.hash === h) applyRoute(); else location.hash = h; };
function setParams(patch) {
  const next = { peek: S.peek, q: S.q, group: S.group, mode: S.mode, fact: S.fact, ...patch };
  const h = hashFor(S.route, next);
  history.replaceState(null, '', h); parseHash(); afterRoute();
}
window.addEventListener('hashchange', () => applyRoute());
function applyRoute() { const prev = S.peek; parseHash(); S._ci = 0; S.picked.clear(); if (S.route.name !== 'view' && S.route.name !== 'cat') S.cursor = null; afterRoute(prev); S.layer && closeLayer(true); }
async function afterRoute() {
  if (S.loaded && refreshViews(S.route).some(name => !(name in S.viewRows))) refresh();
  if (S.peek && !S.ws.has(S.peek) && S.loaded) { S.peek = null; }
  if (S.peek && S.loaded) { const w = wsById(S.peek); if (w) S.cursor = 'ws:' + w.id; }
  renderAll();
  const id = S.route.name === 'ws' ? S.route.arg : S.peek;
  if (id && S.loaded) loadDetail(id);
  if (S.loaded && isAggregate(S.route.name)) { await loadAggregate(S.route.name); renderAll(); }
  if (S.loaded && S.route.name === 'cost') loadCost();
  if (S.loaded && S.route.name === 'notes') await loadNotes();
  if (S.loaded && S.route.name === 'play') await loadPlay();
}
async function loadUnlinked() { try { S.unlinked = await get('/api/sessions?unlinked=1'); } catch { /* the note is optional */ } }
async function loadTimeline(id) { try { S.tl.set(id, await get(`/api/events?ws=${Number(id)}&limit=1000`)); } catch { /* the timeline shows a skeleton until the next refresh */ } }
async function loadDetail(id) {
  loadTimeline(id).then(() => { if (S.peek === id || (S.route.name === 'ws' && S.route.arg === id)) renderAll(); });
  loadUnlinked().then(() => { if (S.peek === id || (S.route.name === 'ws' && S.route.arg === id)) renderAll(); });
  try { const d = await get('/api/ws/' + id); S.details.set(id, d); if (d.workstream && S.ws.has(id)) S.ws.set(id, { ...S.ws.get(id), ...d.workstream }); } catch { return; }
  if (S.peek === id || (S.route.name === 'ws' && S.route.arg === id)) renderAll();
}
// the notes of the part on the page; a bare #/notes is the overview of all parts
async function loadNotes() {
  const N = S.notes;
  if (S.route.name !== 'notes') return;
  const part = S.route.arg; if (!part) { renderAll(); return; }
  try { N.data = await get('/api/facts?part=' + encodeURIComponent(part)); N.err = null; } catch (e) { N.data = null; N.err = e.message; }
  renderAll();
}
// the playtest card on the page. The open question and the typed words live in S.play, so a refresh never closes or empties them.
async function loadPlay() {
  const P = S.play; const id = S.route.name === 'play' ? S.route.arg : null;
  if (!id) { renderAll(); return; }
  try { P.card = await get('/api/play/' + id); P.err = null; } catch (e) { P.card = null; P.err = e.message; }
  if (P.card && P.openFor !== P.card.id) { P.openFor = P.card.id; P.open = (P.card.questions.find((q) => !q.answers.length) || {}).id ?? null; P.draft.clear(); P.pending.clear(); P.saved = null; }
  renderAll();
}
async function loadCost() { try { S.costRows = await get('/api/views/cost_by_ws'); renderAll(); } catch { S.costRows = null; } }

// ------------------------------------------------------------------ data
let refreshing = false, again = false, inflight = 0;
async function refresh() {
  if (inflight > 0) { S.pendingRefresh = true; return; }
  if (refreshing) { again = true; return; }
  refreshing = true;
  try {
    const [board, roa, notes, play] = await Promise.all([get('/api/board'), get('/api/roa').catch(() => null), get('/api/facts').catch(() => null), get('/api/play').catch(() => null)]);
    if (play) S.play.list = play;
    applyConfig(board.config);
    const names = refreshViews(S.route);
    const rows = await Promise.all(names.map(n => get('/api/views/' + n).catch(() => S.viewRows[n] || [])));
    S.viewRows = Object.fromEntries(names.map((n, i) => [n, rows[i]]));
    if (refreshViews(S.route).some(n => !(n in S.viewRows))) again = true;
    S.board = board; if (roa) S.roa = roa; if (notes) { S.notes.parts = notes.parts; S.notes.groups = notes.groups || null; } S.ws = new Map(board.workstreams.map((w) => [w.id, w]));
    S.lastSync = Date.now(); S.loaded = true; S.offline = false;
    const id = S.route.name === 'ws' ? S.route.arg : S.peek;
    const jobs = [];
    if (id && S.ws.has(id)) jobs.push(get('/api/ws/' + id).then((d) => S.details.set(id, d)).catch(() => {}), loadUnlinked(), loadTimeline(id));
    if (isAggregate(S.route.name)) jobs.push(loadAggregate(S.route.name));
    if (S.route.name === 'notes') jobs.push(loadNotes());
    if (S.route.name === 'play') jobs.push(loadPlay());
    refreshFiles();
    if (S.route.name === 'cost') jobs.push(get('/api/views/cost_by_ws').then((r) => { S.costRows = r; }).catch(() => {}));
    await Promise.all(jobs);
    if (S.peek && !S.ws.has(S.peek)) S.peek = null;
    renderAll();
  } catch (e) {
    if (!S.loaded) { $('#list').innerHTML = `<div class="empty"><h2>The app could not read the tracker</h2><p>${esc(e.message)}. Check that <span class="mono">trk ui</span> is running, then reload the page.</p></div>`; }
    else if (!S.offline) { S.offline = true; toast('Lost contact with the tracker server. Retrying.', { error: true }); }
  } finally { refreshing = false; if (again) { again = false; refresh(); } }
}
// A page left open keeps its old files after the server restarts. The stream names the version of the files first on every
// connection; when it changes the page reloads (the route and the open panel are in the address), but never over the user's work.
function renewBusy() {
  if (inflight > 0 || S.layer || S.nextEdit) return true;                       // a write, a dialog or menu, the next-step editor
  const on = document.activeElement; if (isTyping(on) && on.id !== 'filter-input') return true;
  return [...document.querySelectorAll('#app textarea, #app input[type=text], #app input:not([type]), #app input[type=number], #app [contenteditable=true]')]
    .some((f) => f.id !== 'filter-input' && (f.isContentEditable ? f.textContent : f.value || '').trim() !== '');  // unsaved text in a field
}
function renewNote(on) {
  let el = document.getElementById('renew-note');
  if (!on) { if (el) el.remove(); return; }
  if (el) return;
  el = document.createElement('div'); el.id = 'renew-note'; el.className = 'renew-note'; el.setAttribute('role', 'status');
  el.innerHTML = '<span>This page has a new version</span><button type="button">Reload</button>';
  el.querySelector('button').addEventListener('click', () => renew.reloadNow());
  document.body.appendChild(el);
}
const renew = createRenew({ busy: renewBusy, reload: () => location.reload(), storage: sessionStorage, note: renewNote });
function connectStream() {
  const es = new EventSource('/api/stream');
  es.addEventListener('version', (e) => { try { renew.onVersion(JSON.parse(e.data).version); } catch { /* an event that is not ours */ } });
  setInterval(() => renew.tick(), 2000);
  let t = null; es.addEventListener('change', () => { clearTimeout(t); t = setTimeout(refresh, 40); });
  es.onerror = () => { /* the browser reconnects on its own */ };
  setInterval(() => { if (!document.hidden) refresh(); }, 60000);
}

// ------------------------------------------------------------------ render
function renderAll() {
  if (!S.loaded) return;
  const model = currentModel();
  renderSidebar(); renderHeader(model); renderBody(model); renderPanel(); applyCursorAttrs(); focusEvent();
  $('#app').dataset.collapsed = S.collapsedSb ? '1' : '0';
  const n = viewCount('needs_me');
  document.title = `${n ? `(${n}) ` : ''}${pageTitle()} · ${CFG.product_name}`;
  setFavicon();
  const sf = $('.sb-foot'); if (sf) sf.classList.toggle('stale', Date.now() - S.lastSync > 10 * 60000);
}
function setFavicon() {
  const hot = [...S.ws.values()].some((w) => w.priority === 'P1' && isOverdue(w));
  if (setFavicon._hot === hot) return; setFavicon._hot = hot;
  const cs = getComputedStyle(document.documentElement);
  const c = hot ? cs.getPropertyValue('--bad').trim() : cs.getPropertyValue('--text-3').trim();
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><circle cx="8" cy="8" r="5" fill="${c}"/></svg>`;
  $('#favicon').href = 'data:image/svg+xml,' + encodeURIComponent(svg);
}

// ------------------------------------------------------------------ writes
async function write(method, path, body) {
  inflight++;
  try { return await send(method, path, body); }
  finally { inflight--; if (inflight === 0 && S.pendingRefresh) { S.pendingRefresh = false; refresh(); } }
}
const plural = (n, w) => (n === 1 ? `"${w}"` : `${n} workstreams`);
async function applyPatches(entries, label, record = true) {
  const olds = entries.map(([id, patch]) => { const w = wsById(id); const o = {}; for (const k of Object.keys(patch)) o[k] = w[k] ?? null; return [id, o]; });
  for (const [id, patch] of entries) S.ws.set(id, { ...wsById(id), ...patch });
  renderAll();
  try { await Promise.all(entries.map(([id, patch]) => write('PATCH', '/api/ws/' + id, patch))); }
  catch (e) {
    for (const [id, o] of olds) S.ws.set(id, { ...wsById(id), ...o });
    renderAll(); toast(`${label} did not save. ${e.message}. Try again.`, { error: true, retry: () => applyPatches(entries, label, record) }); return false;
  }
  if (record) { pushUndo({ label, back: () => applyPatches(olds, label, false), forward: () => applyPatches(entries, label, false) }); toast(label, { undo: true }); }
  return true;
}
async function undo() { const e = S.undo.pop(); if (!e) { toast('Nothing to undo'); return; } if (await e.back()) { S.redo.push(e); toast(`Undid: ${e.label}`); } }
async function redo() { const e = S.redo.pop(); if (!e) { toast('Nothing to redo'); return; } if (await e.forward()) { S.undo.push(e); toast(`Redid: ${e.label}`); } }

const ctxWs = () => (S.route.name === 'ws' ? S.route.arg : S.peek || (S.cursor ? wsOfKey(S.cursor) : null));
function targets() { if (S.picked.size) return [...new Set([...S.picked].map(wsOfKey))]; const c = ctxWs(); return c ? [c] : []; }
const titleOf = (ids) => (ids.length === 1 ? wsById(ids[0])?.title : '');

const FIELDS = {
  status: { title: 'Set status', label: 'status', options: () => STATUSES.map((s) => ({ value: s, label: STATUS_LABEL[s], icon: s })), patch: (v, w) => (v === 'parked' ? { status: v, parked: 1, parked_reason: w.parked_reason || 'Parked from the app' } : w.parked ? { status: v, parked: 0 } : { status: v }), show: (v) => STATUS_LABEL[v] },
  priority: { title: 'Set priority', label: 'priority', options: () => PRIORITIES.map((p) => ({ value: p, label: p, icon: p.toLowerCase() })), patch: (v) => ({ priority: v }), show: (v) => v },
  health: { title: 'Set health', label: 'health', options: () => ['green', 'amber', 'red'].map((h) => ({ value: h, label: HEALTH_LABEL[h], icon: 'h_' + h })), patch: (v) => ({ health: v }), show: (v) => v },
  waiting_on: { title: 'Set waiting on', label: 'waiting on', options: () => [{ value: '', label: 'Nobody' }, ...[...new Set([...S.ws.values()].flatMap((w) => waitPeople(w)))].sort().map((x) => ({ value: x, label: x }))], free: (t) => (t ? { value: t, label: `Use "${t}"` } : null), patch: (v) => ({ waiting_on: v || null }), show: (v) => v || 'nobody' },
  queue_rank: { title: 'Order within priority', label: 'queue rank', placeholder: 'Lower goes first, e.g. 15 between 10 and 20', options: () => [{ value: '', label: 'Automatic order' }], free: (t) => (/^[1-9]\d{0,8}$/.test(t) ? { value: t, label: 'Rank ' + t } : null), patch: (v) => ({ queue_rank: v ? Number(v) : null }), show: (v) => v || 'automatic' },
  target_date: { title: 'Set due date', label: 'due date', placeholder: 'Pick, or type YYYY-MM-DD', options: () => [{ value: S.today, label: 'Today' }, { value: addDays(S.today, 1), label: 'Tomorrow' }, { value: addDays(S.today, 3), label: 'In 3 days' }, { value: addDays(S.today, 7), label: 'In a week' }, { value: nextMonday(), label: 'Next Monday' }, { value: '', label: 'No due date' }], free: (t) => (/^\d{4}-\d{2}-\d{2}$/.test(t) ? { value: t, label: `Use ${t}` } : null), patch: (v) => ({ target_date: v || null }), show: (v) => v || 'no date' },
  next_review: { title: 'Snooze until', label: 'snooze', placeholder: 'Pick, or type YYYY-MM-DD', options: () => [{ value: addDays(S.today, 1), label: 'Tomorrow' }, { value: addDays(S.today, 3), label: 'In 3 days' }, { value: nextMonday(), label: 'Next Monday' }, { value: '', label: 'Clear snooze' }], free: (t) => (/^\d{4}-\d{2}-\d{2}$/.test(t) ? { value: t, label: `Use ${t}` } : null), patch: (v) => ({ next_review: v || null }), show: (v) => v || 'not snoozed' },
  owner: { title: 'Assign owner', label: 'owner', options: () => distinct('owner').map((x) => ({ value: x, label: x })), free: (t) => (t ? { value: t, label: `Use "${t}"` } : null), patch: (v) => ({ owner: v }), show: (v) => v },
  category: { title: 'Change category', label: 'category', options: () => CATS.map((c) => ({ value: c, label: c })), patch: (v) => ({ category: v }), show: (v) => v },
  waiting_reason: { title: 'Edit waiting reason', label: 'waiting reason', text: true, confirmLabel: 'Save reason', placeholder: 'What are you waiting for', patch: (v) => ({ waiting_reason: v || null }), show: (v) => v || 'no reason' },
  status_text: { title: 'Edit status text', label: 'status text', text: true, confirmLabel: 'Save status text', placeholder: 'Status in words', patch: (v) => ({ status_text: v }), show: (v) => v },
  problem: { title: 'Edit problem', label: 'problem', text: true, multiline: true, confirmLabel: 'Save problem', placeholder: 'What problem does this solve', patch: (v) => ({ problem: v }), show: (v) => v },
  outcome: { title: 'Edit outcome', label: 'outcome', text: true, multiline: true, confirmLabel: 'Save outcome', placeholder: 'What done looks like', patch: (v) => ({ outcome: v }), show: (v) => v },
  next_step: { title: 'Edit next step', label: 'next step', text: true, multiline: true, confirmLabel: 'Save next step', placeholder: 'What happens next', patch: (v) => ({ next_step: v }), show: (v) => v },
  title: { title: 'Edit title', label: 'title', text: true, confirmLabel: 'Save title', patch: (v) => ({ title: v }), show: (v) => v },
};
function editStage(w, anchor) {
  const options = Object.entries(STAGES).map(([value, label]) => ({value, label}));
  openPicker({ anchor, title: 'Set stage', options, current: w.stage, onPick: (stage) => {
    const save = (status, waiting_on, extra = {}) => applyPatches(
      [[w.id, { stage, status, waiting_on, ...extra }]], 'Set stage to ' + STAGES[stage]);
    if (stage === 'verified') {
      if (!w.outcome?.trim()) return toast('Add a definition of done in the ticket first.', {error: true});
      return openPicker({ anchor, text: true, title: 'Verification evidence', placeholder: 'Revision, checks and acceptance evidence',
        confirmLabel: 'Mark verified', onPick: (status_reason) => save('done', null, {status_reason}) });
    }
    if (stage === 'ready' || stage === 'developing') return save('in_progress', null);
    openPicker({ anchor, text: true, title: STAGES[stage], placeholder: 'What or who is needed next?',
      confirmLabel: 'Save dependency', value: w.waiting_on || '', onPick: (value) => save('waiting', value) });
  }});
}
function editField(field, anchor, idsIn) {
  const ids = idsIn || targets(); if (!ids.length) { toast('Select a workstream first'); return; }
  const F = FIELDS[field]; const first = wsById(ids[0]);
  const a = anchor || ($('.row[data-cursor="1"] .c-title') ?? $('#list'));
  if (field === 'stage') return editStage(first, a);
  openPicker({ anchor: a, title: F.title, options: F.options ? F.options() : [], free: F.free, text: F.text, multiline: F.multiline, confirmLabel: F.confirmLabel, placeholder: F.placeholder, value: F.text ? first[field] || '' : undefined, current: first[field] ?? '',
    onPick: (v) => applyPatches(ids.map((id) => [id, F.patch(v, wsById(id))]), `Set ${F.label} of ${plural(ids.length, titleOf(ids))} to ${F.show(v)}`) });
}
const doneNow = () => { const ids = targets(); if (ids.length) applyPatches(ids.map((id) => [id, FIELDS.status.patch('done', wsById(id))]), `Marked ${plural(ids.length, titleOf(ids))} as done`); };

async function addItem(wsId, title) {
  if (!wsId || !title) return;
  try { const it = await write('POST', '/api/items', { ws_id: wsId, title, kind: 'todo', owner: CFG.me });
    await afterWrite(wsId);
    pushUndo({ label: `Added item "${title}"`, back: async () => { await write('PATCH', '/api/items/' + it.id, { status: 'dropped' }); await afterWrite(wsId); return true; }, forward: async () => { await write('PATCH', '/api/items/' + it.id, { status: 'open' }); await afterWrite(wsId); return true; } });
    toast(`Added item "${title}" to #${wsId}`, { undo: true });
  } catch (e) { toast(`The item was not added. ${e.message}.`, { error: true, retry: () => addItem(wsId, title) }); }
}
async function addNote(wsId, text) {
  if (!wsId || !text) return;
  try { await write('POST', '/api/events', { ws_id: wsId, text, kind: 'note' }); await afterWrite(wsId); toast(`Added a note to #${wsId}`); }
  catch (e) { toast(`The note was not saved. ${e.message}.`, { error: true, retry: () => addNote(wsId, text) }); }
}
async function newWs(title, catIn) {
  const cat = catIn || (S.route.name === 'cat' ? [...CATS].find((c) => slug(c) === S.route.arg) : null);
  try { const w = await write('POST', '/api/ws', cat ? { title, category: cat } : { title }); await refresh(); toast(`Created #${w.id} "${title}"`); go(`#/view/all?peek=${w.id}`); }
  catch (e) { toast(`The workstream was not created. ${e.message}.`, { error: true, retry: () => newWs(title, catIn) }); }
}
async function afterWrite(id) { try { S.details.set(id, await get('/api/ws/' + id)); } catch { /* ignore */ } await loadTimeline(id); await refresh(); }
// a question: a click on an option, or Save with typed words, stores the answer; Undo takes it back for this page view
async function patchDecision(id, patch) {
  const ws = ctxWs(); const x = S.details.get(ws)?.decisions?.find((r) => r.id === id);
  try { const row = await write('PATCH', '/api/decisions/' + id, patch); if (x) Object.assign(x, row); await afterWrite(ws); return true; }
  catch (e) { toast(`The answer did not save. ${e.message}.`, { error: true }); return false; }
}
async function answer(id, option) {
  const x = S.details.get(ctxWs())?.decisions?.find((r) => r.id === id); if (!x) return;
  const quote = answerText(option == null ? '' : splitOptions(x.options)[option]?.text, S.answerText.get(id));
  if (S.answered.has(id)) return;  // a double click
  if (!quote) { toast('Click an answer, or type one first', { error: true }); return; }
  S.answered.add(id); S.answerText.delete(id);
  if (!await patchDecision(id, { status: 'decided', decided_by: CFG.me, decided_on: S.today, quote })) { S.answered.delete(id); renderAll(); }
}
async function answerUndo(id) {
  S.answered.delete(id);
  if (!await patchDecision(id, { status: 'open', decided_by: null, decided_on: null, quote: null })) { S.answered.add(id); renderAll(); }
}
// return on attention: one field of an item, or the answer to the weekly estimate note
async function roaSet(itemId, field, value) {
  try { await write('PATCH', '/api/items/' + itemId, { [field]: value }); await afterWrite(ctxWs()); }
  catch (e) { toast(`The answer did not save. ${e.message}.`, { error: true }); }
}
async function roaLearn(category, action) {
  try { S.roa = await write('POST', '/api/roa/learn', { category, action }); renderAll(); toast(action === 'accept' ? `Planning with the new factor for ${category}` : 'Dismissed'); }
  catch (e) { toast(`That did not save. ${e.message}.`, { error: true }); }
}
async function toggleItem(itemId, at) {
  const id = ctxWs(); const d = S.details.get(id); const it = d?.items?.find((x) => x.id === itemId); if (!it) return;
  const was = it.status; const now = was === 'done' || was === 'dropped' ? 'open' : 'done';
  it.status = now; renderAll();
  try { await write('PATCH', '/api/items/' + itemId, { status: now }); }
  catch (e) { it.status = was; renderAll(); toast(`The item did not save. ${e.message}.`, { error: true }); return; }
  pushUndo({ label: `${now === 'done' ? 'Marked done' : 'Reopened'}: ${it.title}`, back: async () => { await write('PATCH', '/api/items/' + itemId, { status: was }); await afterWrite(id); return true; }, forward: async () => { await write('PATCH', '/api/items/' + itemId, { status: now }); await afterWrite(id); return true; } });
  toast(`${now === 'done' ? 'Marked done' : 'Reopened'}: ${it.title}`, { undo: true }); refresh();
  if (now === 'done') askText(at || { x: 240, y: 160 }, 'About how many hours did it take?', 'Hours, for example 1.5 (optional)', (v) => {
    const h = Number(v); if (!Number.isFinite(h) || h < 0) { toast('Type hours as a number, for example 1.5', { error: true }); return; }
    roaSet(itemId, 'actual_hours', String(h));
  });
}
async function patchMsg(id, patch, label) {
  try { await write('PATCH', '/api/messages/' + id, patch); S.draftEdit = null; await refresh(); if (S.route.name === 'ws' || S.peek) { const c = ctxWs(); if (c) await afterWrite(c); } toast(label); }
  catch (e) { toast(`${label} did not save. ${e.message}.`, { error: true }); }
}
const nowIso = () => new Date().toISOString().replace(/\.\d+Z$/, 'Z');
function draftAction(act, id, text) {
  if (act === 'draft-approve') { S.draftEdit = { id, kind: 'approve' }; renderAll(); focusDraftInput(); }
  else if (act === 'draft-reply') { S.draftEdit = { id, kind: 'reply' }; renderAll(); focusDraftInput(); }
  else if (act === 'draft-cancel') { S.draftEdit = null; renderAll(); }
  else if (act === 'draft-sent') patchMsg(id, { status: 'sent', sent_at: nowIso() }, 'Marked as sent');
  else if (act === 'draft-save') {
    if (!text) { toast(S.draftEdit?.kind === 'approve' ? 'Type the exact approval words first' : 'Type a short summary of the reply first', { error: true }); return; }
    if (S.draftEdit?.kind === 'approve') patchMsg(id, { status: 'approved', approved_by_quote: text, approved_in: 'ui' }, 'Marked as approved. It has not been sent');
    else patchMsg(id, { status: 'replied', reply_at: nowIso(), reply_summary: text }, 'Logged the reply');
  }
}
function focusDraftInput() { requestAnimationFrame(() => { const i = $('[data-enter="draft-save"]'); if (i) i.focus(); }); }

async function copyText(t, msg, from) {
  try { await navigator.clipboard.writeText(t); toast(msg); }
  catch { const n = from?.parentElement?.querySelector('[data-selectable]'); if (n) getSelection().selectAllChildren(n); toast('Copy failed. Select the text and copy it by hand.', { error: true }); }
}
async function linkSession(sid, itemId, wsId) {
  try { await write('PATCH', '/api/sessions/' + encodeURIComponent(sid), itemId != null ? { item_id: itemId } : { ws_id: wsId }); await loadUnlinked(); await afterWrite(wsId); toast(itemId != null ? `Linked the session to item ${itemId}` : 'Linked the session to this workstream'); }
  catch (e) { toast(`The session was not linked. ${e.message}.`, { error: true }); }
}
// ------------------------------------------------------------------ the playtest card
// Writes run one after another, so words saved on blur and an option clicked at once cannot overtake each other.
const playQueue = (fn) => { const P = S.play; P.chain = P.chain.then(fn, fn); return P.chain; };
const playQ = (qid) => S.play.card && S.play.card.questions.find((q) => q.id === qid);
function playAnswer(qid, value, wordsIn) {
  const P = S.play; P.pending.set(qid, value); P.saved = null; renderAll();
  return playQueue(async () => {
    const words = wordsIn ?? (P.draft.has(qid) ? P.draft.get(qid) : (mine(playQ(qid) || { answers: [] }) || {}).words || '');
    try {
      P.card = await write('POST', '/api/play/answers', { question_id: qid, answer: value, words });
      P.pending.delete(qid); if (P.draft.get(qid) === words) P.draft.delete(qid); P.saved = qid;
      get('/api/play').then((l) => { S.play.list = l; renderSidebar(); }).catch(() => {});
    } catch (e) {
      P.pending.delete(qid); toast(`The answer did not save. ${e.message}. Your words are kept. Try again.`, { error: true });
    }
    renderAll();
  });
}
function playWords(ta) {
  const P = S.play; const qid = Number(ta.dataset.q); const q = playQ(qid); if (!q) return Promise.resolve();
  P.draft.set(qid, ta.value);
  const value = P.pending.get(qid) ?? (mine(q) || {}).answer;
  if (!value) return Promise.resolve();  // no option yet: the words wait in the box until one is chosen
  if (ta.value === ((mine(q) || {}).words || '')) { P.draft.delete(qid); return Promise.resolve(); }
  return playAnswer(qid, value, ta.value);
}
async function playNext(qid) {
  const P = S.play; const ta = document.getElementById('pc-w-' + qid);
  if (ta) { if (ta.value.trim() && !P.pending.get(qid) && !(mine(playQ(qid)) || {}).answer) { toast('Choose an answer to save these words.', { error: true }); return; } await playWords(ta); }
  await P.chain;
  const qs = P.card.questions; const i = qs.findIndex((q) => q.id === qid);
  P.open = i + 1 < qs.length ? qs[i + 1].id : null; P.saved = null; renderAll();
  if (P.open == null) document.querySelector('.pc-fin')?.focus(); else document.getElementById('pc-w-' + P.open)?.closest('.pc-q')?.scrollIntoView({ block: 'nearest' });
}
async function playFinish() {
  const P = S.play; const ta = document.activeElement; if (ta && ta.matches && ta.matches('textarea[data-play-words]')) await playWords(ta);
  await P.chain;
  try { const d = await write('PATCH', '/api/play/' + P.card.id, { status: 'done' }); P.card = d; P.open = null; const r = d.finished || {}; toast(`${r.moved.length} moved on, ${r.event_only.length} with a note only, ${r.unanswered} questions had no answer`); get('/api/play').then((l) => { S.play.list = l; }).catch(() => {}); refresh(); }
  catch (e) { toast(`The card did not finish. ${e.message}.`, { error: true }); }
  renderAll();
}
async function playReopen() {
  const P = S.play;
  try { P.card = await write('PATCH', '/api/play/' + P.card.id, { status: 'ready' }); P.openFor = null; await loadPlay(); toast('The card is open again'); refresh(); }
  catch (e) { toast(`The card did not open. ${e.message}.`, { error: true }); }
}
const copyLink = () => { const id = ctxWs(); if (id) copyText(`${location.origin}/#/ws/${id}`, `Copied the link to #${id}`); };

// ------------------------------------------------------------------ selection, panel, filter
function openPeekFor(id, key) { S.cursor = key || 'ws:' + id; S.zone = 'list'; if (S.peek === id) return; setParams({ peek: id }); loadDetail(id); }
function closePeek() { S.zone = 'list'; setParams({ peek: null }); }
function toggleGroup(gid, collapse) { const g = gid; const has = S.collapsed.has(g); if (collapse === undefined ? has : !collapse) S.collapsed.delete(g); else S.collapsed.add(g); renderAll(); }
function focusFilter() { S.filterOpen = true; renderHeader(currentModel()); const i = $('#filter-input'); i.focus(); i.select(); }
function setMode(m) { S.mode = m; trySet('mode', m); setParams({ mode: m }); }
function escape() {
  if (S.layer) { closeLayer(); return; }
  if (S.peek && S.route.name !== 'ws') { closePeek(); return; }
  if (S.q || S.filterOpen) { S.filterOpen = false; $('#filter-input').value = ''; setParams({ q: '' }); return; }
  if (S.picked.size) { S.picked.clear(); applyCursorAttrs(); renderHeader(currentModel()); return; }
  if (S.route.name === 'ws' || !isListRoute()) { history.length > 1 ? history.back() : go('#/view/needs_me'); }
}
const toggleSel = (key) => { S.picked.has(key) ? S.picked.delete(key) : S.picked.add(key); applyCursorAttrs(); renderHeader(currentModel()); };

// ------------------------------------------------------------------ menus (right click, "..." button, long press)
const wsLabel = (ids) => plural(ids.length, titleOf(ids));
function applyField(field, value, ids) {
  const F = FIELDS[field];
  applyPatches(ids.map((id) => [id, F.patch(value, wsById(id))]), `Set ${F.label} of ${wsLabel(ids)} to ${F.show(value)}`);
}
function askPark(ids, at) {
  openPicker({ anchor: at, title: 'Park', text: true, confirmLabel: 'Park', placeholder: 'Why park it?',
    onPick: (v) => applyPatches(ids.map((id) => [id, { parked: 1, parked_reason: v, parked_by: CFG.me, parked_on: S.today }]), `Parked ${wsLabel(ids)}: ${v}`) });
}
function askText(at, title, placeholder, run, value) { openPicker({ anchor: at, title, text: true, confirmLabel: title, placeholder, value, onPick: run }); }
function chooseWs(at, run) {
  const list = [...S.ws.values()].filter(isLive).sort((a, b) => a.title.localeCompare(b.title));
  openPicker({ anchor: at, title: 'Choose a workstream', placeholder: 'Type a title or number', options: list.map((w) => ({ value: w.id, label: `#${w.id} ${w.title}` })), onPick: (v) => run(Number(v)) });
}
function wsMenu(ids, at) {
  const one = ids.length === 1 ? wsById(ids[0]) : null; if (!ids.length || ids.some((i) => !wsById(i))) return [];
  const sub = (field) => FIELDS[field].options().filter((o) => o.value !== '').map((o) => ({ label: o.label, icon: o.icon, current: !!one && one[field] === o.value, run: () => applyField(field, o.value, ids) }));
  const snz = (label, v) => ({ label, run: () => applyField('next_review', v, ids) });
  const allParked = ids.every((i) => wsById(i).parked || wsById(i).status === 'parked');
  const allDone = ids.every((i) => ['done', 'closed'].includes(wsById(i).status));
  const items = [];
  if (one) items.push({ label: 'Open', icon: 'sidebar', run: () => openPeekFor(one.id) }, { label: 'Open full page', icon: 'expand', run: () => go('#/ws/' + one.id) }, { sep: true });
  items.push(
    { label: 'Status', icon: 'in_progress', children: sub('status') },
    { label: 'Priority', icon: 'p1', children: sub('priority') },
    { label: 'Waiting on…', icon: 'user', run: () => editField('waiting_on', at, ids) },
    { label: 'Due date…', icon: 'calendar', run: () => editField('target_date', at, ids) },
    { label: 'Snooze', icon: 'snooze', children: [snz('Tomorrow', addDays(S.today, 1)), snz('In 3 days', addDays(S.today, 3)), snz('Next Monday', nextMonday()), { label: 'Pick a date…', run: () => editField('next_review', at, ids) }, ...(one && one.next_review ? [snz('Clear snooze', '')] : [])] },
    { sep: true });
  if (one) items.push({ label: 'Add item…', icon: 'plus', run: () => askText(at, 'Add item', 'What needs doing', (v) => addItem(one.id, v)) }, { label: 'Add note…', icon: 'edit', run: () => askText(at, 'Add note', 'What happened', (v) => addNote(one.id, v)) }, { label: 'Copy link', icon: 'copy', run: () => copyText(`${location.origin}/#/ws/${one.id}`, `Copied the link to #${one.id}`) }, { sep: true });
  items.push(allParked ? { label: 'Unpark', icon: 'parked', run: () => reopenIds(ids) } : { label: 'Park…', icon: 'parked', run: () => askPark(ids, at) },
    allDone ? { label: 'Reopen', icon: 'undo', run: () => reopenIds(ids) } : { label: 'Mark done', icon: 'check', run: () => applyPatches(ids.map((id) => [id, FIELDS.status.patch('done', wsById(id))]), `Marked ${wsLabel(ids)} as done`) });
  return items;
}
function reopenIds(ids) { applyPatches(ids.map((id) => [id, { ...(['done', 'closed', 'parked'].includes(wsById(id).status) ? { status: 'in_progress' } : {}), parked: 0 }]), `Reopened ${wsLabel(ids)}`); }
function rowIds(key) { return S.picked.has(key) && S.picked.size > 1 ? [...new Set([...S.picked].map(wsOfKey))] : [wsOfKey(key)]; }
const msgOfKey = (key) => { const m = /:m(\d+)$/.exec(key); return m ? Number(m[1]) : null; };
function showRowMenu(key, at, restore) {
  const mid = msgOfKey(key);
  if (mid) { const items = draftMenu(mid, at); if (items.length) { if (wsOfKey(key)) items.push({ sep: true }, { label: 'Open workstream', icon: 'folder', run: () => openPeekFor(wsOfKey(key)) }); return openMenu(items, at, restore); } }
  const ids = rowIds(key); openMenu(wsMenu(ids, at), at, restore);
}
S.fn.rowMenu = showRowMenu;

const findMsg = (id) => { for (const k of ['drafts_pending', 'sent_no_reply']) { const m = (S.viewRows[k] || []).find((x) => x.id === id); if (m) return m; }
  const pm = (S.viewRows.parked || []).find((x) => x.kind === 'msg' && x.id === id); if (pm) return { id: pm.id, ws_id: pm.ws_id, subject: pm.title, to_person: pm.reason, status: 'parked' };
  return findMsg0(id); };
const findMsg0 = (id) => { for (const d of S.details.values()) { const m = (d.messages || []).find((x) => x.id === id); if (m) return m; } return S.lists.messages?.rows?.find((x) => x.id === id); };
function patchItem(itemId, patch, label) {
  const id = ctxWs();
  write('PATCH', '/api/items/' + itemId, patch).then(async () => { if (id) await afterWrite(id); else await refresh(); toast(label); }, (e) => toast(`${label} did not save. ${e.message}.`, { error: true }));
}
function itemMenu(itemId, at) {
  const d = S.details.get(ctxWs()); const it = d?.items?.find((x) => x.id === itemId); if (!it) return [];
  const closed = it.status === 'done' || it.status === 'dropped';
  const due = (label, v) => ({ label, run: () => patchItem(itemId, { due: v }, `Set due date to ${v || 'none'}`) });
  return [
    { label: closed ? 'Reopen' : 'Mark done', icon: 'check', run: () => toggleItem(itemId) },
    { label: 'Edit…', icon: 'edit', run: () => askText(at, 'Save title', 'Item title', (v) => patchItem(itemId, { title: v }, 'Renamed the item'), it.title) },
    { label: 'Set owner', icon: 'user', children: [...new Set([CFG.me, ...(d.items || []).map((x) => x.owner).filter(Boolean)])].map((o) => ({ label: o, current: it.owner === o, run: () => patchItem(itemId, { owner: o }, `Set owner to ${o}`) })) },
    { label: 'Set due', icon: 'calendar', children: [due('Today', S.today), due('Tomorrow', addDays(S.today, 1)), due('In a week', addDays(S.today, 7)), due('Next Monday', nextMonday()), due('No due date', null)] },
  ];
}
function draftMenu(id, at) {
  const m = findMsg(id); if (!m) return [];
  const text = () => { const f = m.body_path && S.files.get(m.body_path); return f?.st === 'ok' ? f.text : [m.subject, m.body_path].filter(Boolean).join('\n'); };
  if (m.status === 'parked') return [{ label: 'Unpark', icon: 'parked', run: () => patchMsg(id, { status: 'draft' }, 'Unparked the message') }];
  return [
    { label: 'Mark approved…', icon: 'check', disabled: m.status !== 'draft', run: () => draftAction('draft-approve', id) },
    { label: 'Mark sent', icon: 'send', disabled: m.status !== 'approved', run: () => draftAction('draft-sent', id) },
    { label: 'Log reply…', icon: 'mail', disabled: m.status !== 'sent', run: () => draftAction('draft-reply', id) },
    { sep: true },
    { label: 'Copy text', icon: 'copy', run: () => copyText(text(), 'Copied the draft text') },
  ];
}
function catMenu(cat, at) { return [{ label: 'Open', icon: 'folder', run: () => go('#/cat/' + slug(cat)) }, { label: 'Change icon…', icon: 'edit', run: () => openIconGrid({ title: 'Change icon for ' + cat, anchor: at || { x: 260, y: 140 }, onPick: (id) => setCatIcon(cat, id) }) }, { label: 'New workstream here', icon: 'plus', run: () => askText({ x: 260, y: 140 }, 'Create', `Title in ${cat}`, (v) => newWs(v, cat)) }]; }
async function setCatIcon(cat, id) {
  const next = { ...(S.board?.category_icons || {}), [cat]: id };
  try { await write('PATCH', '/api/category-icons', { category: cat, icon: id }); if (S.board) S.board.category_icons = next; renderAll(); toast('Changed the icon for ' + cat); }
  catch (e) { toast('The icon did not save. ' + e.message + '.', { error: true }); }
}
function newMenu(at) {
  const ctx = S.route.name === 'ws' ? S.route.arg : S.peek;
  const withWs = (title, ph, run) => () => (ctx ? askText(at, title, ph, (v) => run(ctx, v)) : chooseWs(at, (id) => askText(at, title, ph, (v) => run(id, v))));
  return [
    { label: 'New workstream', icon: 'plus', run: () => askText(at, 'Create', 'Workstream title', (v) => newWs(v)) },
    { label: 'Add item', icon: 'check', run: withWs('Add item', 'What needs doing', addItem) },
    { label: 'Add note', icon: 'edit', run: withWs('Add note', 'What happened', addNote) },
    { label: 'Add draft', icon: 'mail', run: withWs('Add draft', 'Subject of the message', addDraft) },
  ];
}
async function addDraft(wsId, subject) {
  try { await write('POST', '/api/messages', { ws_id: wsId, subject, status: 'draft' }); await afterWrite(wsId); if (S.route.name === 'drafts') await loadAggregate('drafts'); renderAll(); toast(`Added draft "${subject}" to #${wsId}`); }
  catch (e) { toast(`The draft was not added. ${e.message}.`, { error: true, retry: () => addDraft(wsId, subject) }); }
}
const atEl = (el) => { const r = el.getBoundingClientRect(); return { x: r.left, y: r.bottom + 4 }; };
function onContextMenu(e) {
  const t = e.target; if (t.closest('input,textarea,.menu,.pop,.palette')) return;
  const row = t.closest('.row, .bcard'); const at = { x: e.clientX, y: e.clientY };
  let items = null;
  if (row) { e.preventDefault(); return showRowMenu(row.dataset.key, at, row); }
  const sg = t.closest('.sug2[data-sid]'); if (sg) { e.preventDefault(); return openMenu(sugMenu(Number(sg.dataset.sid), at), at, sg); }
  const li = t.closest('.li[data-item]'); if (li) items = itemMenu(Number(li.dataset.item), at);
  const card = !items && t.closest('.card[data-msg]'); if (card) items = draftMenu(Number(card.dataset.msg), at);
  const cat = !items && t.closest('.sb-item[data-cat]'); if (cat) items = catMenu(cat.dataset.cat, at);
  if (items && items.length) { e.preventDefault(); openMenu(items, at); }
}

// ------------------------------------------------------------------ drop handling (drag.js calls this)
S.fn.drop = (ids, tg, pt) => {
  ids = ids.filter((i) => wsById(i)); if (!ids.length) return;
  if (tg.kind === 'category') return applyPatches(ids.map((id) => [id, { category: tg.value }]), `Moved ${wsLabel(ids)} to ${tg.value}`);
  if (tg.kind === 'park' || (tg.field === 'status' && tg.value === 'parked')) return askPark(ids, pt);
  if (tg.kind === 'field') return applyField(tg.field, tg.value, ids);
};

// ------------------------------------------------------------------ keyboard: only Esc, Enter in fields and Tab (native) do anything
const isTyping = (t) => t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));
function onKey(e) {
  if (e.defaultPrevented || e.isComposing) return;
  const t = e.target;
  if (t && t.dataset && t.dataset.enter) return onEnterField(e, t);
  if (t && t.id === 'filter-input') {
    if (e.key === 'Escape') { e.preventDefault(); S.filterOpen = false; t.value = ''; setParams({ q: '' }); }
    else if (e.key === 'Enter') { e.preventDefault(); t.blur(); }
    return;
  }
  if (S.layer) { if (e.key === 'Escape') { e.preventDefault(); closeLayer(); } return; }
  if (t && t.matches && t.matches('.pc-opt') && ['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(e.key)) {
    const all = [...t.parentElement.querySelectorAll('.pc-opt')]; const at = all.indexOf(t);
    e.preventDefault(); all[(at + (e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? -1 : 1) + all.length) % all.length].focus(); return;
  }
  if (isTyping(t)) { if (e.key === 'Escape' && t.matches('.ptitle')) { renderAll(); } return; }
  if (e.key === 'Escape') { if (!S.peek && !S.q && !S.filterOpen && !S.picked.size && isListRoute()) return; e.preventDefault(); escape(); }
  else if (e.key === 'Enter' && t && t.matches) {
    if (t.matches('.grp')) toggleGroup(t.dataset.grp);
    else if (t.matches('.sug2')) { const f = apRow(Number(t.dataset.sid)); if (f && f.row.ws_id != null) openPeekFor(f.row.ws_id); }
    else if (t.matches('.bcard')) openPeekFor(Number(t.dataset.id));
    else if (t.matches('.nextview')) { e.preventDefault(); startNextEdit(); }
    else if (t.matches('.sel')) toggleSel(t.closest('[data-key]').dataset.key);
  }
}
function onEnterField(e, t) {
  const kind = t.dataset.enter;
  if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); if (kind === 'next') { t.value = t.dataset.orig || ''; S.nextEdit = null; t.blur(); renderAll(); return; } if (kind === 'draft-save') { S.draftEdit = null; renderAll(); } t.blur(); if (S.panelDirty) renderAll(); return; }
  if (e.key !== 'Enter' || e.isComposing) return;
  if (e.shiftKey) { if (t.hasAttribute('data-multiline')) return; e.preventDefault(); return; }  // a line break only where the field holds multi-line text
  e.preventDefault(); const v = t.value.trim(); const id = ctxWs();
  if (kind === 'next') { S.nextEdit = null; if (v !== (t.dataset.orig || '')) applyPatches([[id, { next_step: v || null }]], `Set next step of "${wsById(id).title}"`); t.blur(); renderAll(); }
  else if (kind === 'add-item') { t.value = ''; addItem(id, v); }
  else if (kind === 'add-note') { t.value = ''; addNote(id, v); }
  else if (kind === 'answer') answer(Number(t.dataset.id), null);
  else if (kind === 'roa-hours') { if (v) roaSet(Number(t.dataset.id), 'roa_hours', v); }
  else if (kind === 'draft-save') draftAction('draft-save', Number(t.dataset.id), v);
}

// search popover actions: row actions on the focused workstream, pages, density, theme
const rowAct = (label, field) => ({ label, ok: () => targets().length > 0, run: () => editField(field, { x: 240, y: 120 }) });
S.fn.commands = () => [
  rowAct('Set status', 'status'), rowAct('Set priority', 'priority'), rowAct('Set waiting on', 'waiting_on'), rowAct('Set due date', 'target_date'),
  rowAct('Snooze (hide from Needs me until a date)', 'next_review'), rowAct('Assign owner', 'owner'), rowAct('Change category', 'category'), rowAct('Set health', 'health'),
  rowAct('Edit next step', 'next_step'), rowAct('Edit title', 'title'),
  { label: 'Mark done', ok: () => targets().length > 0, run: doneNow },
  { label: 'Park', ok: () => targets().length > 0, run: () => askPark(targets(), { x: 240, y: 120 }) },
  { label: 'Copy link to the workstream', ok: () => !!ctxWs(), run: copyLink },
  { label: 'Undo the last change', run: undo }, { label: 'Redo', run: redo },
  ...shownViews().map((v) => ({ label: `Go to ${v.title}`, icon: v.icon, run: () => go('#/view/' + v.id) })),
  ...isHidden(AUTOPILOT.title) ? [] : [{ label: `Go to ${AUTOPILOT.title}`, icon: AUTOPILOT.icon, run: () => go('#/autopilot') }],
  ...isHidden('All workstreams') ? [] : [{ label: 'Go to All workstreams', icon: 'all', run: () => go('#/view/all') }],
  ...OTHER.filter((o) => !isHidden(o.title)).map((o) => ({ label: `Go to ${o.title}`, run: () => go('#/' + o.id), icon: o.icon })),
  ...[30, 36, 44].map((d) => ({ label: `Set row height to ${d}px`, run: () => setDensity(String(d)) })),
  { label: 'Show or hide parked rows', run: () => { S.showParked = !S.showParked; renderAll(); } },
  { label: 'Show the list', run: () => setMode('list') }, { label: 'Show the board', run: () => setMode('board') },
  { label: 'Switch to dark theme', run: () => { S.theme = 'dark'; trySet('theme', 'dark'); applyTheme(); } },
  { label: 'Switch to light theme', run: () => { S.theme = 'light'; trySet('theme', 'light'); applyTheme(); } },
  { label: 'Follow the system theme', run: () => { S.theme = ''; trySet('theme', ''); applyTheme(); } },
];
S.fn.render = () => renderAll();
S.fn.catCommands = () => [...new Set([...CATS, ...[...S.ws.values()].map((w) => w.category).filter(Boolean)])].map((c) => ({ label: `Open category: ${c}`, run: () => go('#/cat/' + slug(c)), icon: 'folder' }));
S.fn.go = go; S.fn.undo = undo; S.fn.ctxWs = ctxWs; S.fn.addItem = addItem; S.fn.addNote = addNote; S.fn.newWs = newWs;
S.fn.openWs = (id) => go(`#/view/all?peek=${id}`);
S.fn.search = async (q) => (await get('/api/search?q=' + encodeURIComponent(q))).map((r) => ({ ...r, ws_id: r.ws_id ?? (r.kind === 'ws' ? Number(r.ref) : undefined) })).filter((r) => r.ws_id || r.kind === 'fact');
S.fn.openFact = (part, id) => go(noteHref(part, id));
S.fn.noteCommands = () => [{ label: 'Notes: all parts', sub: `${S.notes.parts.length} parts`, run: () => go('#/notes'), icon: 'log' }].concat(S.notes.parts.map((p) => ({ label: `Notes: ${p.name}`, sub: `${p.count} current`, run: () => go(noteHref(p.name)), icon: 'log' })));

// ------------------------------------------------------------------ pointer handling
function onClick(e) {
  const fh = e.target.closest('[data-fold-col]');
  if (fh && !e.target.closest('.bcard') && getComputedStyle(fh.closest('.board')).flexDirection === 'column') { toggleBoardFold(fh.dataset.foldCol, fh.closest('.bcol')); return; }
  const a = e.target.closest('[data-act],[data-go],[data-group],[data-mode],.row,.bcard,.grp,.sug2');
  if (!a) return;
  if (a.dataset.go) { go(a.dataset.go); S.navOpen = false; $('#app').removeAttribute('data-nav'); return; }
  if (a.dataset.group) { setParams({ group: a.dataset.group }); return; }
  if (a.dataset.mode) { setMode(a.dataset.mode); return; }
  if (a.classList.contains('grp')) { toggleGroup(a.dataset.grp); return; }
  if (a.classList.contains('sug2')) { if (e.target.closest('a, button')) return; const f = apRow(Number(a.dataset.sid)); if (f && f.row.ws_id != null) openPeekFor(f.row.ws_id); return; }
  if (a.classList.contains('row') || a.classList.contains('bcard')) {
    if (e.target.closest('a')) return;
    if (S.dragEnded) return;
    S.cursor = a.dataset.key; S.zone = 'list';
    if (S.picked.size) { toggleSel(S.cursor); return; }
    if (msgOfKey(a.dataset.key) && !Number(a.dataset.id)) return; if (msgOfKey(a.dataset.key)) S.tab = 3; openPeekFor(Number(a.dataset.id), a.dataset.key); return;
  }
  const act = a.dataset.act; const id = a.dataset.id ? Number(a.dataset.id) : null;
  switch (act) {
    case 'sb': toggleSidebar(); break;
    case 'note-group': toggleNoteGroup(a.dataset.ngroup); break;
    case 'filter': focusFilter(); break;
    case 'theme': toggleTheme(); break;
    case 'palette': openPalette(); break;
    case 'nav': S.navOpen = !S.navOpen; $('#app').dataset.nav = S.navOpen ? 'open' : ''; if (!S.navOpen) $('#app').removeAttribute('data-nav'); renderSidebar(); break;
    case 'showparked': S.showParked = !S.showParked; renderAll(); break;
    case 'snoozed': S.showSnoozed = !S.showSnoozed; renderAll(); break;
    case 'log-fold': { const id = Number(a.dataset.fold); if (S.logOpen.has(id)) S.logOpen.delete(id); else S.logOpen.add(id); renderAll(); break; }
    case 'log-all': S.logAll = !S.logAll; renderAll(); break;
    case 'log-more': loadEvents({ more: true }).then(renderAll); renderAll(); break;
    case 'tab': S.tab = Number(a.dataset.i); S.zone = 'panel'; renderAll(); break;
    case 'pick': S.zone = 'panel'; editField(a.dataset.field === 'last' ? 'status' : a.dataset.field, a); break;
    case 'title': startTitleEdit(a); break;
    case 'lightbox': openPicture(a); break;
    case 'play-open': S.play.open = Number(a.dataset.q); S.play.saved = null; renderAll(); document.getElementById('pc-w-' + S.play.open)?.closest('.pc-q')?.scrollIntoView({ block: 'nearest' }); break;
    case 'play-opt': playAnswer(Number(a.dataset.q), a.dataset.v); break;
    case 'play-next': playNext(Number(a.dataset.q)); break;
    case 'play-finish': playFinish(); break;
    case 'play-reopen': playReopen(); break;
    case 'unclear': { const ws = ctxWs(); askText(a, 'Not clear', 'What do you not follow?', (v) => addNote(ws, 'Not clear: ' + v)); break; }
    case 'cleared': addNote(ctxWs(), 'cleared: ' + a.dataset.text); break;
    case 'answer': answer(id, a.dataset.i == null ? null : Number(a.dataset.i)); break;
    case 'answer-undo': answerUndo(id); break;
    case 'more-fields': S.moreFields = !S.moreFields; renderAll(); break;
    case 'next-edit': startNextEdit(); break;
    case 'evref': goToEvent(Number(a.dataset.ev)); break;
    case 'tl-fields': S.tlAll = !S.tlAll; renderAll(); break;
    case 'next-move': moveHistory(); break;
    case 'close': closePeek(); break;
    case 'full': { const c = ctxWs(); if (c) go('#/ws/' + c); break; }
    case 'done': doneNow(); break;
    case 'reopen': reopenIds(targets()); break;
    case 'snooze': editField('next_review', atEl(a)); break;
    case 'sel': { const k = a.closest('[data-key]')?.dataset.key; if (k) toggleSel(k); break; }
    case 'rowmenu': { const k = a.closest('[data-key]')?.dataset.key; if (k) showRowMenu(k, atEl(a), a); break; }
    case 'newmenu': openMenu(newMenu(atEl(a)), atEl(a), a); break;
    case 'bulk-status': editField('status', atEl(a), targets()); break;
    case 'bulk-priority': editField('priority', atEl(a), targets()); break;
    case 'bulk-waiting': editField('waiting_on', atEl(a), targets()); break;
    case 'bulk-snooze': editField('next_review', atEl(a), targets()); break;
    case 'bulk-park': askPark(targets(), atEl(a)); break;
    case 'bulk-clear': S.picked.clear(); applyCursorAttrs(); renderHeader(currentModel()); break;
    case 'park': askPark(targets(), atEl(a)); break;
    case 'copy': copyText(a.dataset.text, 'Copied', a); break;
    case 'copylink': copyLink(); break;
    case 'session-link': linkSession(a.dataset.session, a.dataset.item ? Number(a.dataset.item) : null, Number(a.dataset.ws)); break;
    case 'item-toggle': toggleItem(id, atEl(a)); break;
    case 'roa-open': S.roaOpen = S.roaOpen === id ? null : id; renderAll(); break;
    case 'roa-more': S.roaMore = !S.roaMore; renderAll(); break;
    case 'roa-set': roaSet(id, a.dataset.f, a.dataset.v); break;
    case 'roa-learn': roaLearn(a.dataset.cat, a.dataset.do); break;
    case 'sug-primary': case 'sug-snooze': case 'sug-dismiss': sugAct(id, act.slice(4), atEl(a)); break;
    case 'ap-tick': runTick(); break;
    case 'draft-approve': case 'draft-sent': case 'draft-reply': case 'draft-cancel': draftAction(act, id); break;
    case 'draft-save': draftAction('draft-save', id, a.parentElement.querySelector('input').value.trim()); break;
    default: break;
  }
}
// Autopilot suggestions: optimistic, with an Undo toast. Accept and Dismiss set the status; Snooze hides it until tomorrow.
async function sugApply(row, idx, patch, hide, label, record = true) {
  const before = S.viewRows.autopilot || [];
  S.viewRows.autopilot = hide ? before.filter((r) => r.id !== row.id) : (before.some((r) => r.id === row.id) ? before : [...before.slice(0, idx), row, ...before.slice(idx)]);
  renderAll();
  try { await write('PATCH', '/api/suggestions/' + row.id, patch); }
  catch (e) { S.viewRows.autopilot = before; renderAll(); toast(`${label} did not save. ${e.message}. Try again.`, { error: true }); return false; }
  if (record) {
    const back = 'snooze_until' in patch ? { snooze_until: null } : { status: 'open' };
    pushUndo({ label, back: () => sugApply(row, idx, back, false, label, false), forward: () => sugApply(row, idx, patch, true, label, false) });
    toast(label, { undo: true });
  }
  return true;
}
const apRow = (id) => { const rows = S.viewRows.autopilot || []; const idx = rows.findIndex((r) => r.id === id); return idx < 0 ? null : { row: rows[idx], idx }; };
const apTitle = (row) => (row.title.length > 40 ? row.title.slice(0, 39) + '…' : row.title);
function snoozeMenu(id, at, restore) {
  const f = apRow(id); if (!f) return;
  const sn = (label, n) => ({ label, run: () => sugApply(f.row, f.idx, { snooze_until: n }, true, `Snoozed "${apTitle(f.row)}" until ${n}`) });
  openMenu([sn('Tomorrow', addDays(S.today, 1)), sn('In 3 days', addDays(S.today, 3)), sn('Next Monday', nextMonday())], at, restore);
}
function sugMenu(id, at) {
  const f = apRow(id); if (!f) return [];
  const g = AP_GROUPS.find((x) => x.kinds.includes(f.row.kind));
  return [{ label: AP_KINDS[f.row.kind]?.btn || (g ? g.btn : 'Accept'), icon: 'check', run: () => sugPrimary(id, at) },
    { label: 'Snooze', icon: 'snooze', children: [['Tomorrow', 1], ['In 3 days', 3]].map(([l, n]) => ({ label: l, run: () => sugApply(f.row, f.idx, { snooze_until: addDays(S.today, n) }, true, `Snoozed "${apTitle(f.row)}" until ${addDays(S.today, n)}`) })).concat([{ label: 'Next Monday', run: () => sugApply(f.row, f.idx, { snooze_until: nextMonday() }, true, `Snoozed "${apTitle(f.row)}" until ${nextMonday()}`) }]) },
    { label: 'Dismiss', icon: 'close', run: () => sugApply(f.row, f.idx, { status: 'dismissed' }, true, `Dismissed "${apTitle(f.row)}"`) },
    { sep: true }, { label: 'Open workstream', icon: 'folder', disabled: f.row.ws_id == null, run: () => openPeekFor(f.row.ws_id) }];
}
// one contextual action per suggestion; the ones that need input open a small prompt first
function sugPrimary(id, at) {
  const f = apRow(id); if (!f) return; const { row, idx } = f; const t = apTitle(row);
  const done = (label, status = 'accepted') => sugApply(row, idx, { status }, true, label);
  if (row.kind === 'blocker') return askText(at, 'Add ask', 'Who needs to do what to unblock this?', async (v) => {
    try { await write('POST', '/api/items', { ws_id: row.ws_id, title: v, kind: 'ask', owner: CFG.me }); await refresh(); done(`Added an ask to "${t}"`); } catch (e) { toast(`The ask did not save. ${e.message}.`, { error: true }); } });
  if (row.kind === 'approved_not_sent') {
    if (row.msg_id == null) return done(`Accepted "${t}"`);
    return patchMsg(row.msg_id, { status: 'sent', sent_at: nowIso() }, 'Marked as sent').then(() => done(`Marked "${t}" as sent`, 'done'));
  }
  if (['nudge_due', 'waiting_too_long', 'approval_stuck', 'no_reply'].includes(row.kind)) return done(`Accepted: the next check drafts the nudge for "${t}"`);
  if (row.kind === 'due_soon' || row.kind === 'overdue') {
    const set = (v) => (row.item_id != null
      ? write('PATCH', '/api/items/' + row.item_id, { due: v }).then(() => refresh())
      : write('PATCH', '/api/ws/' + row.ws_id, { target_date: v }).then(() => refresh())).then(() => done(`Moved the date for "${t}" to ${v}`, 'done'), (e) => toast(`The date did not save. ${e.message}.`, { error: true }));
    return openMenu([['Tomorrow', addDays(S.today, 1)], ['In a week', addDays(S.today, 7)], ['Next Monday', nextMonday()], ['In two weeks', addDays(S.today, 14)]].map(([l, v]) => ({ label: l, run: () => set(v) }))
      .concat([{ sep: true }, { label: 'Pick a date…', run: () => askText(at, 'Move date', 'YYYY-MM-DD', (v) => (/^\d{4}-\d\d-\d\d$/.test(v) ? set(v) : toast('Type the date as YYYY-MM-DD', { error: true }))) }]), at);
  }
  if (row.kind === 'stale' && row.ws_id != null) return askPark([row.ws_id], at);
  return done(`Accepted "${t}"`);
}
function sugAct(id, what, at) {
  const f = apRow(id); if (!f) return;
  if (what === 'dismiss') return sugApply(f.row, f.idx, { status: 'dismissed' }, true, `Dismissed "${apTitle(f.row)}"`);
  if (what === 'snooze') return snoozeMenu(id, at);
  return sugPrimary(id, at);
}
async function runTick() {
  if (S.apTicking) return; S.apTicking = true; renderAll();
  try {
    const r = await write('POST', '/api/tick', {});
    await refresh();
    const bits = [r.new + r.reopened ? `${r.new + r.reopened} new` : '', r.expired ? `${r.expired} cleared` : '', `${r.open} open`].filter(Boolean);
    toast('Check done: ' + bits.join(', '));
  } catch (e) { toast(`The check did not run. ${e.message}.`, { error: true }); }
  finally { S.apTicking = false; renderAll(); }
}
// event references: e12 (also with a leading hash) in any text opens the timeline of the event's row and scrolls to the event
async function goToEvent(eid) {
  let ws = null, ev = null;
  for (const [w, rows] of S.tl) { const r = rows.find((x) => x.id === eid); if (r) { ws = w; ev = r; break; } }
  if (!ev) { try { const r = await get(`/api/events?before=${eid + 1}&limit=1`); if (r[0] && r[0].id === eid) { ev = r[0]; ws = r[0].ws_id; } } catch { /* not found below */ } }
  if (!ev || ws == null || !S.ws.has(ws)) { toast(`Event e${eid} was not found on a workstream.`, { error: true }); return; }
  S.tab = 8; S.tlFocus = eid; S.zone = 'panel';
  if (HIDDEN_KINDS.includes(ev.kind)) S.tlAll = true;
  if (S.tlKind && S.tlKind !== ev.kind) S.tlKind = '';
  if (S.tlActor && S.tlActor !== (ev.actor || '')) S.tlActor = '';
  const cur = S.route.name === 'ws' ? S.route.arg : S.peek;
  if (cur === ws) { if (!S.tl.has(ws)) await loadTimeline(ws); renderAll(); }
  else if (S.route.name === 'ws') go('#/ws/' + ws);
  else openPeekFor(ws);
}
function focusEvent() {
  // Highlight the live row. Changing the panel markup would close a receipt as the highlight fades.
  const id = S.tlFocus || S.tlHl?.id;
  if (!id) return;
  const selector = `.tl-e[data-ev="${id}"]`;
  const el = $(selector); if (!el) return;
  if (S.tlFocus) $('.tl-e.ev-hl')?.classList.remove('ev-hl');
  el.classList.add('ev-hl');
  if (!S.tlFocus) return;
  S.tlFocus = null;
  const highlight = { id };
  S.tlHl = highlight;
  el.scrollIntoView({ block: 'center' });
  setTimeout(() => {
    if (S.tlHl !== highlight) return;  // a later jump, possibly to the same event
    $(selector)?.classList.remove('ev-hl');
    S.tlHl = null;
  }, 2500);
}
// the next-step hint: older dated clauses become notes on the timeline (oldest first), the newest action stays
async function moveHistory() {
  const t = $('#next-input'); const id = ctxWs(); if (!t || !id) return;
  const sp = historySplit(t.value, S.today); if (!sp || !sp.move.length) return;
  const refs = [];
  try {
    for (const text of sp.move) refs.push('e' + (await write('POST', '/api/events', { ws_id: id, kind: 'note', text: 'From the next step: ' + text })).id);
  } catch (e) { toast(`Moved ${refs.length} of ${sp.move.length} entries. ${e.message}.`, { error: true }); await afterWrite(id); return; }
  S.nextEdit = null;
  // one toast with Undo: Undo puts the old next step back; the notes stay on the timeline (events are append-only)
  await applyPatches([[id, { next_step: sp.keep }]], `Moved ${refs.length} ${refs.length === 1 ? 'entry' : 'entries'} to the timeline (${refs.join(', ')}) and kept one action in the next step`);
  await loadTimeline(id); renderAll();
}
// next step: the view block opens the raw text for editing; selecting text in the block to copy it does not
function startNextEdit() {
  if (String(window.getSelection() || '').length) return;
  const id = ctxWs(); if (!id) return;
  S.nextEdit = id; renderAll();
  requestAnimationFrame(() => { const t = $('#next-input'); if (t) { autoGrow(t); t.focus(); t.setSelectionRange(t.value.length, t.value.length); } });
}
function startTitleEdit(btn) {
  const id = ctxWs(); const w = wsById(id); if (!w) return;
  const input = document.createElement('textarea'); input.className = 'ptitle grow'; input.rows = 1; input.value = w.title; input.setAttribute('aria-label', 'Title');
  btn.replaceWith(input); autoGrow(input); input.focus(); input.select();
  input.addEventListener('input', () => autoGrow(input));
  let done = false;
  input.addEventListener('keydown', (e) => { e.stopPropagation(); if (e.key === 'Enter' && e.shiftKey) { e.preventDefault(); } else if (e.key === 'Enter') { e.preventDefault(); done = true; const v = input.value.trim(); if (v && v !== w.title) applyPatches([[id, { title: v }]], `Renamed "${w.title}"`); input.blur(); $('#list').focus(); renderAll(); } else if (e.key === 'Escape') { done = true; input.blur(); $('#list').focus(); renderAll(); } });
  input.addEventListener('blur', () => { if (!done) renderAll(); });
}

// ------------------------------------------------------------------ boot
function boot() {
  document.documentElement.setAttribute('data-density', S.density);
  applyTheme();
  $('#app').dataset.collapsed = S.collapsedSb ? '1' : '0';
  buildListSkeleton();
  $('#list').innerHTML = Array.from({ length: 8 }, () => '<div class="skeleton"></div>').join('');
  parseHash();
  document.addEventListener('keydown', onKey);
  document.addEventListener('input', (e) => { if (e.target.matches && e.target.matches('textarea.grow')) autoGrow(e.target); if (e.target.dataset && e.target.dataset.enter === 'answer') S.answerText.set(Number(e.target.dataset.id), e.target.value); if (e.target.id === 'n-filter') { S.noteFilter = e.target.value; const r = $('#n-results'); if (r) r.innerHTML = notesResults(); } if (e.target.id === 'next-input') { const h = $('#next-hint'); if (h) h.innerHTML = nextHintHtml(e.target.value); } });
  document.addEventListener('input', (e) => { const t = e.target; if (t && t.matches && t.matches('textarea[data-play-words]')) S.play.draft.set(Number(t.dataset.q), t.value); });
  document.addEventListener('focusout', (e) => { const t = e.target; if (t && t.matches && t.matches('textarea[data-play-words]')) playWords(t); });
  document.addEventListener('change', (e) => { const f = e.target.dataset && e.target.dataset.tl; if (f === 'actor' || f === 'kind') { S[f === 'actor' ? 'tlActor' : 'tlKind'] = e.target.value; renderAll(); } });
  document.addEventListener('mousedown', (e) => { if (e.target.closest && e.target.closest('[data-keepfocus]')) e.preventDefault(); });
  new MutationObserver((ms) => { for (const m of ms) for (const n of m.addedNodes) if (n.nodeType === 1) { if (n.matches('textarea.grow')) autoGrow(n); else n.querySelectorAll?.('textarea.grow').forEach(autoGrow); } }).observe(document.body, { childList: true, subtree: true });
  new ResizeObserver(() => growAll()).observe(document.body);
  document.addEventListener('contextmenu', onContextMenu);
  initDrag();
  document.addEventListener('toggle', (e) => { const d = e.target; if (d.dataset && d.dataset.note) { if (d.open) S.noteOpen.add(d.dataset.note); else S.noteOpen.delete(d.dataset.note); } }, true);
  initMedia(() => { if (S.panelDirty) renderAll(); });
  initSidebarResize();
  document.addEventListener('click', onClick);
  document.addEventListener('pointerdown', (e) => { S.zone = e.target.closest('#panel') ? 'panel' : 'list'; });
  document.addEventListener('focusin', (e) => { if (e.target.closest('#panel')) S.zone = 'panel'; else if (e.target.closest('#list')) S.zone = 'list'; });
  document.addEventListener('focusout', () => setTimeout(() => { if (S.panelDirty && !isTyping(document.activeElement)) renderAll(); }, 0));
  // leaving the next-step editor with no change goes back to the view; a changed, unsaved text stays open so nothing is lost
  document.addEventListener('focusout', (e) => { const t = e.target; if (t && t.id === 'next-input' && S.nextEdit && t.value.trim() === (t.dataset.orig || '')) setTimeout(() => { if (document.activeElement !== t) { S.nextEdit = null; renderAll(); } }, 0); });
  $('#scrim').addEventListener('click', closePeek);
  const fi = $('#filter-input');
  fi.addEventListener('input', () => { S.q = fi.value; history.replaceState(null, '', hashFor(S.route, { peek: S.peek, q: S.q, group: S.group, mode: S.mode, fact: S.fact })); renderAll(); });
  fi.addEventListener('blur', () => { if (!S.q) { S.filterOpen = false; renderHeader(currentModel()); } });
  refresh().then(() => { if (S.loaded) afterRoute(); });
  connectStream();
  window.__orch = { S, refresh, go };
}
boot();
