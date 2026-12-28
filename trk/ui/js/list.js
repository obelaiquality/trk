import { STAGES } from './state.js';
// Sidebar, list header, list body (keyed rows) and the non-list pages.
import { CFG, isHidden, S, $, $$, esc, icon, slug, VIEWS, OTHER, AUTOPILOT, PORTFOLIO, AP_KINDS, apCount, CATS, STATUSES, STATUS_LABEL, wsById, isLive, onMe, waitChips, waitPeople, isMe, shortDay, wkdays, plural, dueLabel, wsOfKey, keyDom, catIcon, catMarkId, isSnoozed, isOverdue, sortWs, initials,
  statusGlyph, healthGlyph, prioGlyph, relDue, relAge, absDate, relTs, clock, dayLabel, fmtTok, fmtUsd, emptyState, listRows, diffDays } from './state.js';
import { mdInline, withoutEmbeds } from './md.js';
import { foldEvents, recordText, shortRecord, refLink } from './timeline.js';
import { coverHtml } from './story.js';
import { playing } from './media.js';
import { portfolioHtml } from './roa.js';
import { rowInner } from './rows.js';
import { foldPlan, planHtml, groupHolding } from './fold.js';
import { listHtml as playList, cardHtml as playCard, sidebarLine as playLine } from './play.js';
import { sidebarHtml as notesSidebar, pageHtml as notesHtml, overviewHtml, groupOf, notesEmpty } from './notes.js';
import { draftCard, approvalGroups, wsPageHtml, keepFocus, blockingEdit, tabFade, decorate } from './panel.js';

// ------------------------------------------------------------ list models
// Each view answers its own question, so rows differ per view (see rows.js). Generic rows: category lists, All, Waiting on others.
const CAPTION = {
  needs_me: 'Sorted: reason, then due date', my_backlog: 'Sorted: priority, then oldest first', due_soon: 'Sorted: due date',
  stale: 'Sorted: longest quiet first, in working days', waiting_on_others: 'Sorted: longest wait first', sent_no_reply: 'Sorted: oldest send first', drafts_pending: 'Sorted: oldest first', parked: 'Sorted: most recently parked', unclear: 'What a reader did not follow. Newest first',
};
const DEFAULT_GROUP = { waiting_on_others: 'none', my_backlog: 'none', due_soon: 'none', stale: 'none', sent_no_reply: 'none', drafts_pending: 'none', unclear: 'none' };
export const captionFor = (r) => (r.name === 'view' && CAPTION[r.arg]) || 'Sorted: blocked on you, red health, overdue, priority';
const PRI = { P1: 0, P2: 1, P3: 2 };
const byDue = (a, b) => (a.due || '9').localeCompare(b.due || '9') || (PRI[a.w.priority] ?? 2) - (PRI[b.w.priority] ?? 2) || a.w.id - b.w.id;
const age = (iso) => (iso ? Math.max(0, -diffDays(iso)) : 0);
const msgRow = (m, sent) => ({ v: 'msg', w: wsById(m.ws_id), key: `ws:${m.ws_id}:m${m.id}`, m, sent, sortKey: sent ? m.sent_at || '' : m.created_at || '' });
const NO_WS0 = { id: 0, title: '', priority: 'P3', status: '', category: 'Messages' };
const parkedMsgRow = (r) => { const w = (r.ws_id != null && wsById(r.ws_id)) || NO_WS0; return { v: 'msg', parked: true, w, key: `ws:${w.id}:m${r.id}`, m: { id: r.id, ws_id: w.id, subject: r.title, to_person: r.reason, status: 'parked', parked_on: r.parked_on }, sortKey: r.parked_on || '' }; };
const SORTS = {
  sent_no_reply: (a, b) => a.sortKey.localeCompare(b.sortKey), drafts_pending: (a, b) => a.sortKey.localeCompare(b.sortKey),
  due_soon: byDue, stale: (a, b) => (a.last || '').localeCompare(b.last || '') || a.w.id - b.w.id,
  my_backlog: (a, b) => (PRI[a.w.priority] ?? 2) - (PRI[b.w.priority] ?? 2) || b.days - a.days || a.w.id - b.w.id,
  parked: (a, b) => ((b.m ? b.m.parked_on : b.w.parked_on) || '').localeCompare((a.m ? a.m.parked_on : a.w.parked_on) || '') || a.w.id - b.w.id,
  waiting_on_others: (a, b) => (a.last || '9').localeCompare(b.last || '9') || a.w.id - b.w.id,
};
function viewRows(name) {
  const rows = [];
  for (const r of S.viewRows[name] || []) {
    if (name === 'parked' && r.kind === 'msg') { rows.push(parkedMsgRow(r)); continue; }
    const w = wsById(r.ws_id ?? r.id); if (!w) continue;
    if (name === 'sent_no_reply') rows.push(msgRow(r, true));
    else if (name === 'drafts_pending') rows.push(msgRow(r, false));
    else if (name === 'due_soon') rows.push({ v: 'due', w, key: `ws:${w.id}:${r.kind === 'item' ? 'i' + r.id : 'w'}`, due: r.due, text: r.kind === 'item' ? r.title : w.title });
    else if (name === 'stale') { const n = wkdays(r.last_activity); rows.push({ v: 'stale', w, key: `ws:${w.id}:${r.kind === 'item' ? 'i' + r.id : 'w'}`, item: r.kind === 'item', last: r.last_activity, n, text: r.kind === 'item' ? r.title : w.title, lead: r.last_activity ? plural(n, 'day') : 'no activity' }); }
    else if (name === 'my_backlog') { const days = age(w.started_on || (w.created_at || '').slice(0, 10)); rows.push({ v: 'act', w, key: `ws:${w.id}:w`, text: w.title, days, prio: false, leadHtml: `<span class="c-age">open ${plural(days, 'day')}</span>`, people: [] }); }
    else if (name === 'parked') { if (r.kind === 'ws') rows.push({ v: 'ws', w, key: 'ws:' + w.id }); }
    else if (name === 'unclear') rows.push({ v: 'act', w, key: `ws:${w.id}:e${r.id}`, text: w.title, say: r.text, prio: false, leadHtml: `<span>${esc(shortDay(r.date))}</span>`, people: [] });
    else if (name === 'waiting_on_others') rows.push({ v: 'ws', w, key: 'ws:' + w.id, last: r.last_activity || w.last_activity });
    else rows.push({ v: 'ws', w, key: 'ws:' + w.id });
  }
  return rows;
}
function matchQ(e) {
  if (!S.q) return true;
  const t = S.q.toLowerCase(); const w = e.w;
  return [w.id, w.title, w.next_step, w.waiting_on, w.category, w.priority, w.status, e.text, e.m && e.m.subject, e.m && e.m.to_person].join(' ').toLowerCase().includes(t);
}
// done and closed work, no longer live: it steps back to the closed Earlier part of a list
export const isEarlier = (w) => !w.parked && (w.status === 'done' || w.status === 'closed');
const NO_SECTION = 'No section';
export const groupings = () => [['category', 'Category'], ['status', 'Status'], ...([...S.ws.values()].some((w) => w.stage) ? [['stage', 'Stage']] : []), ['priority', 'Priority'], ...([...S.ws.values()].some((w) => w.section) ? [['section', 'Section']] : []), ['none', 'None']];
function bucket(rows, g, cmp) {
  const buckets = new Map();
  for (const e of rows) {
    const k = g === 'stage' ? (e.w.stage || 'none') : g === 'category' ? (e.w.category || 'Uncategorised') : g === 'status' ? (e.w.parked ? 'parked' : e.w.status) : g === 'priority' ? (e.w.priority || 'P3') : g === 'section' ? (e.w.section || NO_SECTION) : 'all';
    if (!buckets.has(k)) buckets.set(k, []);
    buckets.get(k).push(e);
  }
  const order = g === 'stage' ? [...Object.keys(STAGES), 'none'] : g === 'category' ? [...CATS, 'Uncategorised'] : g === 'status' ? STATUSES : g === 'priority' ? ['P1', 'P2', 'P3'] : g === 'section' ? [...buckets.keys()].sort((a, b) => (a === NO_SECTION) - (b === NO_SECTION) || a.localeCompare(b, undefined, { numeric: true })) : ['all'];
  const groups = [];
  for (const k of [...buckets.keys()].sort((a, b) => ((order.indexOf(a) + 1) || 998) - ((order.indexOf(b) + 1) || 998))) {
    let list = buckets.get(k);
    if (cmp) list = list.slice().sort(cmp);
    else { const seen = new Set(); list = sortWs(list.map((e) => e.w)).map((w) => list.find((x) => x.w === w)).filter((e) => !seen.has(e.w.id) && seen.add(e.w.id)); }
    groups.push({ id: g + ':' + k, label: g === 'stage' ? (STAGES[k] || 'No stage') : g === 'status' ? STATUS_LABEL[k] : g === 'none' || (k === 'all' && g !== 'section') ? '' : k, cat: g === 'category' ? k : null, rows: list });
  }
  return groups;
}
const cap = (t) => { t = String(t || '').trim(); return t.charAt(0).toUpperCase() + t.slice(1); };
const NO_WS = { id: 0, title: '', priority: 'P3', status: '', category: '' };
const REASONS = ['Approve', 'Reply or send', 'Decide', 'Due soon', 'Blocked on you'];
// the reason a row is in Needs me comes from the view's own kind fields
function reasonOf(r, w) {
  if (r.kind === 'ws' && w.question) return 'Decide';
  if (r.kind === 'approval' || r.kind === 'msg' || (r.kind === 'item' && r.detail === 'approval')) return 'Approve';
  if (r.kind === 'item' && (r.detail === 'ask' || r.detail === 'followup')) return 'Reply or send';
  if (r.kind === 'item' && (r.detail === 'decision' || r.detail === 'review')) return 'Decide';
  if (r.kind === 'item' && r.due) return 'Due soon';
  return 'Blocked on you';
}
function needsGroups(ignoreQ) {
  const groups = []; let snoozed = 0;
  const others = (w) => waitPeople(w).filter((n) => !isMe(n));
  const NN = S.viewRows.needs_me || [];
  const itemWs = new Set(NN.filter((r) => r.kind === 'item').map((r) => r.ws_id));  // a workstream row shows only when it has no item of mine in the view, or when it asks a question
  const by = new Map(REASONS.map((x) => [x, []]));
  for (const r of NN) {
    const w = r.ws_id != null ? wsById(r.ws_id) : (r.kind === 'msg' ? NO_WS : null); if (!w) continue;
    if (r.kind === 'ws' && itemWs.has(r.ws_id) && !w.question) continue;
    const tag = r.kind === 'ws' ? 'w' : r.kind[0] + r.id;
    const text = cap(r.kind === 'item' ? r.title : r.kind === 'approval' ? 'Approve: ' + r.title : r.kind === 'msg' ? 'Approve and send: ' + (r.title || 'draft') : w.title);
    const row = { v: 'act', w, key: `ws:${w.id}:${tag}`, text, due: r.kind === 'msg' || r.kind === 'approval' ? null : r.due, people: others(w) };
    if (w.id && isSnoozed(w) && !S.showSnoozed) { snoozed++; continue; }
    if (!ignoreQ && !matchQ(row)) continue;
    by.get(reasonOf(r, w)).push(row);
  }
  for (const label of REASONS) if (by.get(label).length) groups.push({ id: 'r:' + label, label, rows: by.get(label).sort(byDue), bad: label === 'Blocked on you' });
  return { groups, snoozed };
}
// Split only explicit task waits, never ordinary names. Keep the source row
// intact for search, editing, detail panels and other layouts.
function groupTaskWaits(group) {
  const waits = new Map(), matches = new Map();
  for (const row of group.rows) {
    if (!isLive(row.w)) continue;
    const m = /^([^,;()]+?)\s+\(task (\d+)\)(?:[,;]\s*(?:then\s+)?(.*))?$/i.exec(row.w.waiting_on || '');
    if (!m) continue;
    const key = m[1] + ' (#' + m[2] + ')';
    if (!waits.has(key)) waits.set(key, []);
    waits.get(key).push({ ...row, remainingWait: m[3] || '' });
    matches.set(row, key);
  }
  for (const [key, rows] of waits) if (rows.length < 3) waits.delete(key);
  if (!waits.size) return [group];
  const rest = group.rows.filter(row => !waits.has(matches.get(row)));
  const result = rest.length ? [{ ...group, rows: rest }] : [];
  for (const [key, rows] of waits) result.push({
    id: group.id + ':wait:' + key, label: group.label + ' · Waiting for ' + key, rows
  });
  return result;
}

export function viewModel(name, { ignoreQ = false } = {}) {
  let groups = [], snoozed = 0;
  if (name === 'needs_me') {
    ({ groups, snoozed } = needsGroups(ignoreQ));
    if (S.group && S.group !== 'reason') groups = bucket(groups.flatMap((g) => g.rows), S.group, byDue);
  } else {
    // All and a category: done and closed rows are not in the list but in a closed "Earlier" part after it (still searched, one click away).
    // The board keeps its Done column.
    const isAll = name === 'all'; const isCat = name.startsWith('cat:'); const fold = (isAll || isCat) && S.mode !== 'board';
    const inList = (w) => (isAll || slug(w.category || 'uncategorised') === name.slice(4)) && (fold ? isLive(w) || (S.showParked && !isEarlier(w)) : S.showParked || isLive(w) || boardDone(w));
    let rows = isAll || isCat ? [...S.ws.values()].filter(inList).map((w) => ({ v: 'ws', w, key: 'ws:' + w.id })) : viewRows(name);
    if (!ignoreQ) rows = rows.filter(matchQ);
    const g = S.group && S.group !== 'reason' ? S.group : (DEFAULT_GROUP[name] || (name.startsWith('cat:') ? 'status' : 'category'));
    groups = bucket(rows, g, SORTS[name] || null);
    if (fold && (g === 'category' || g === 'status')) groups = groups.flatMap(groupTaskWaits);
    if (fold) {
      const old = [...S.ws.values()].filter((w) => isEarlier(w) && (isAll || slug(w.category || 'uncategorised') === name.slice(4))).map((w) => ({ v: 'ws', w, key: 'ws:' + w.id })).filter((e) => ignoreQ || matchQ(e))
        .sort((a, b) => (b.w.closed_on || '').localeCompare(a.w.closed_on || '') || b.w.id - a.w.id);
      if (old.length) groups.push({ id: 'earlier', label: 'Earlier', cat: null, early: true, rows: old });
    }
  }
  const total = groups.reduce((n, g) => n + (g.early ? 0 : g.rows.length), 0);
  return { groups, total, snoozed };
}
// the pages of the lists; Not clear shows when it has something
export const shownViews = () => VIEWS.filter((v) => !isHidden(v.title) && (v.id !== 'unclear' || (S.route.name === 'view' && S.route.arg === 'unclear') || viewCount('unclear')));
export const viewCount = (id) => viewModel(id, { ignoreQ: true }).total;

// ------------------------------------------------------------ sidebar
function worstHealth(list) { return list.some((w) => w.health === 'red') ? 'red' : list.some((w) => w.health === 'amber') ? 'amber' : 'green'; }
export function renderSidebar() {
  const sb = $('#sidebar'); const r = S.route;
  const cur = (kind, id) => (r.name === kind && String(r.arg ?? '') === String(id ?? '')) ? ' aria-current="page"' : '';
  const link = (href, ic, label, n, extra = '', c = '', attrs = '') => `<a class="sb-item" href="${href}" title="${esc(label)}" aria-label="${esc(label)}${n ? ', ' + n : ''}"${c}${attrs}>${icon(ic)}<span class="t">${esc(label)}</span>${extra}${n != null ? `<span class="n num">${n}</span>` : ''}</a>`;
  let html = `<div class="sb-head"><div class="sb-name"><span class="nm">${esc(CFG.product_name)}</span><button class="ibtn" data-act="sb" aria-label="Toggle sidebar" title="Toggle sidebar">${icon('sidebar')}</button></div>
    <button class="sb-search" data-act="palette" aria-label="Search workstreams and add things" title="Search">${icon('search')}<span>Search or add</span></button></div><div class="sb-scroll">`;
  // each section is at most MAX_LINES lines (js/fold.js): a longer one keeps its first lines and folds the rest under one closed "More" line
  const here0 = r.name === 'view' || r.name === 'cat' ? `${r.name}:${r.arg}` : r.name === 'autopilot' ? 'autopilot' : '';
  const remember = () => { try { localStorage.setItem('trk.noteGroups', JSON.stringify([...S.noteGroups])); } catch { /* storage unavailable */ } };
  const section = (title, items, pin) => {
    const plan = foldPlan(items, { pin }); const g = S.sbSeen !== here0 && here0 ? groupHolding(plan, here0) : null;
    if (g && !S.noteGroups.has(title + ':' + g)) { S.noteGroups.add(title + ':' + g); remember(); }  // arriving at a folded line opens its group once; a click can close it again
    return `<div class="sb-label">${title}</div>` + planHtml(plan, { open: S.noteGroups, lineHtml: (x, sub) => (sub ? x.html.replace('class="sb-item"', 'class="sb-item sb-sub-item"') : x.html), groupKey: (n) => title + ':' + n,
      lead: () => icon('more'), count: (grp) => grp.items.reduce((n, x) => n + (Number(x.n) || 0), 0) });
  };
  const views = shownViews().map((v) => ({ key: 'view:' + v.id, n: viewCount(v.id), html: link(`#/view/${v.id}`, v.icon, v.title, viewCount(v.id), '', cur('view', v.id), v.id === 'parked' ? ' data-drop-park="1"' : '') }));
  if (!isHidden(AUTOPILOT.title)) views.push({ key: 'autopilot', n: apCount(), html: link('#/autopilot', AUTOPILOT.icon, AUTOPILOT.title, apCount(), '', cur('autopilot', '')) });
  if (!isHidden(PORTFOLIO.title)) views.push({ key: 'view:portfolio', n: 0, html: link('#/view/portfolio', PORTFOLIO.icon, PORTFOLIO.title, null, '', cur('view', 'portfolio')) });
  if (!isHidden('All workstreams')) { const n = [...S.ws.values()].filter(isLive).length; views.push({ key: 'view:all', n, html: link('#/view/all', 'all', 'All workstreams', n, '', cur('view', 'all')) }); }
  const pl = playLine(S.play.list, r.name === 'play');
  if (pl) views.push({ key: 'play', n: pl.n, html: link('#/play', 'check', pl.label, pl.n, '', pl.current ? ' aria-current="page"' : '') });
  html += section('Views', views, ['view:needs_me', 'view:all', 'autopilot', 'play']);  // the lines people open first stay in view
  const cats = [...new Set([...CATS, ...[...S.ws.values()].map((w) => w.category).filter(Boolean)])].map((c) => {
    const list = [...S.ws.values()].filter((w) => w.category === c && isLive(w));
    return { key: 'cat:' + slug(c), n: list.length, html: link(`#/cat/${slug(c)}`, 'cat_' + catMarkId(c), c, list.length, `<span class="hd health ${worstHealth(list)}" role="img" aria-label="Worst health: ${worstHealth(list)}" title="Worst health: ${worstHealth(list)}">${icon('h_' + worstHealth(list))}</span>`, cur('cat', slug(c)), ` data-drop-cat="${esc(c)}" data-cat="${esc(c)}"`) };
  });
  html += section('Categories', cats);
  S.sbSeen = here0;
  const here = r.name === 'notes' ? r.arg : '';
  if (here && S.noteSeen !== here) {  // arriving at a part opens its group once; a click can close it again
    S.noteSeen = here; const g = groupOf(S.notes.groups, here);
    if (g && !S.noteGroups.has(g)) { S.noteGroups.add(g); try { localStorage.setItem('trk.noteGroups', JSON.stringify([...S.noteGroups])); } catch { /* storage unavailable */ } }
  }
  html += notesSidebar(S.notes.parts, here, { groups: S.notes.groups, open: S.noteGroups, overview: r.name === 'notes' && !r.arg });
  const other = OTHER.filter((o) => !isHidden(o.title));
  if (other.length) html += `<div class="sb-label">Other</div><div class="sb-sep"></div>`;
  const apN = S.board?.views?.approvals_pending;
  for (const o of other) html += link(`#/${o.id}`, o.icon, o.title, o.id === 'approvals' && apN != null ? apN : null, '', cur(o.id, ''));
  html += `</div>`;
  const stale = S.lastSync && Date.now() - S.lastSync > 10 * 60000;
  const t = S.board?.generated_at ? clock(S.board.generated_at) : '--:--';
  html += `<div class="sb-foot${stale ? ' stale' : ''}"><span class="tx">Last synced ${esc(t)}</span><div class="ic"><button data-act="theme" aria-label="Toggle theme" title="Toggle theme">${icon('sun')}</button><button data-act="palette" aria-label="Search and quick add" title="Search and quick add">${icon('cmd')}</button></div></div>`;
  if (sb._sig !== html) { sb._sig = html; sb.innerHTML = html; }
  // mobile tab bar
  const tb = $('#tabbar');
  const tbh = `<button data-go="#/view/needs_me"${r.name === 'view' && r.arg === 'needs_me' ? ' aria-current="page"' : ''}>${icon('inbox')}<span>Needs me</span></button><button data-act="nav"${S.navOpen ? ' aria-current="page"' : ''}>${icon('all')}<span>Views</span></button><button data-act="palette">${icon('search')}<span>Search</span></button>`;
  if (tb._sig !== tbh) { tb._sig = tbh; tb.innerHTML = tbh; }
}

// ------------------------------------------------------------ list skeleton (built once)
export function buildListSkeleton() {
  $('#listpane').innerHTML = `<header class="lh"><div class="lh-top" id="lh-top"></div><div class="tabswrap"><div class="tabs" id="lh-tabs" role="tablist" aria-label="Views"></div></div>
    <div class="filterbar" id="filterbar" hidden><label class="dim3" for="filter-input">Filter</label><input id="filter-input" type="search" placeholder="Filter by text" autocomplete="off" spellcheck="false"><span id="filter-chips"></span></div></header>
    <div class="lbody" id="list" tabindex="0" role="listbox" aria-label="Workstreams"></div><div class="bulkbar" id="bulkbar" hidden role="toolbar" aria-label="Selected rows"></div>`;
}

export function pageTitle() {
  const r = S.route;
  if (r.name === 'view' && r.arg === 'portfolio') return PORTFOLIO.title;
  if (r.name === 'view') return r.arg === 'all' ? 'All workstreams' : VIEWS.find((v) => v.id === r.arg)?.title || 'View';
  if (r.name === 'cat') return [...CATS, ...new Set([...S.ws.values()].map((w) => w.category))].find((c) => slug(c || '') === r.arg) || 'Category';
  if (r.name === 'ws') return wsById(r.arg)?.title || 'Workstream';
  if (r.name === 'notes') return r.arg ? `Notes: ${r.arg}` : 'Notes';
  if (r.name === 'play') return (S.play.list && S.play.list.word) || 'Acceptance check';
  if (r.name === 'autopilot') return AUTOPILOT.title;
  return OTHER.find((o) => o.id === r.name)?.title || CFG.product_name;
}
const isListRoute = () => (S.route.name === 'view' && S.route.arg !== 'portfolio') || S.route.name === 'cat';
const listName = () => (S.route.name === 'cat' ? 'cat:' + S.route.arg : S.route.arg);

export function renderHeader(model) {
  const r = S.route; const top = $('#lh-top'); const tabs = $('#lh-tabs');
  const lst = isListRoute();
  const g = S.mode === 'board' ? boardGroup() : S.group || (r.name === 'view' && r.arg === 'needs_me' ? 'reason' : r.name === 'view' && DEFAULT_GROUP[r.arg] ? DEFAULT_GROUP[r.arg] : r.name === 'cat' ? 'status' : 'category');
  const segs = (r.arg === 'needs_me' && r.name === 'view' ? [['reason', 'Reason']] : []).concat(groupings()).filter(([k]) => S.mode !== 'board' || BOARD_GROUPS.includes(k));
  const cap = lst && S.mode !== 'board' ? captionFor(r) : '';
  let html = S.collapsedSb ? `<button class="ibtn lh-showsb" data-act="sb" aria-label="Show sidebar" aria-expanded="false" title="Show sidebar">${icon('sidebar')}</button>` : '';
  const onWs = r.name === 'ws' && wsById(r.arg);  // the page itself shows the title, so the header says only where it is
  html += `<h1 class="lh-title">${r.name === 'notes' ? 'Notes' : r.name === 'play' ? esc(pageTitle()) : onWs ? `<a class="crumb" href="#/view/all">All workstreams</a> / <span class="mono">#${onWs.id}</span>` : esc(pageTitle())}</h1><span class="lh-count num">${lst ? model.total : ''}</span>`;
  if (S.picked.size) html += `<span class="lh-count">${S.picked.size} selected</span>`;
  html += `<span class="lh-caption lh-gap">${esc(cap)}</span>`;
  if (lst) {
    html += `<div class="seg" role="group" aria-label="Group by">${segs.map(([k, l]) => `<button data-group="${k}" aria-pressed="${g === k}">${l}</button>`).join('')}</div>`;
    if (r.name !== 'view' || r.arg === 'all') html += `<button class="btn" data-act="showparked" aria-pressed="${S.showParked}">Show parked</button>`;
    html += `<div class="seg" role="group" aria-label="Layout"><button data-mode="list" aria-pressed="${S.mode !== 'board'}">List</button><button data-mode="board" aria-pressed="${S.mode === 'board'}">Board</button></div>`;
    html += `<button class="btn" data-act="filter" aria-label="Filter the list" title="Filter">${icon('filter')}<span class="bl">Filter</span></button>`;
  }
  if (onWs) html += `<button class="btn" data-act="unclear" title="Say what you do not follow on this page">Not clear</button>`;
  html += `<button class="btn primary" data-act="newmenu" aria-haspopup="menu" aria-label="New" title="New">${icon('plus')}<span class="bl">New</span></button>`;
  if (top._sig !== html) { top._sig = html; top.innerHTML = html; }
  let th = '';
  if (r.name === 'view' && r.arg !== 'portfolio') th = shownViews().map((v) => `<button role="tab" data-go="#/view/${v.id}" aria-selected="${r.arg === v.id}" title="${v.title}">${esc(v.title)}<span class="n num">${viewCount(v.id)}</span></button>`).join('');
  tabs.hidden = !th;
  if (tabs._sig !== th) { tabs._sig = th; tabs.innerHTML = th; }
  tabFade($('#listpane .lh'));
  const fb = $('#filterbar'); const inp = $('#filter-input');
  fb.hidden = !(S.q || S.filterOpen);
  if (inp.value !== S.q && document.activeElement !== inp) inp.value = S.q;
}

// ------------------------------------------------------------ keyed rows
const cleanReason = (t) => String(t || '').replace(/^\s*parked\b(\s+by\s+\S+)?(\s+\d{1,2}\s+\w{3,9}(\s+\d{4})?)?\s*[:·,-]?\s*/i, '').trim();
const parkedLine = (w) => ['Parked' + (w.parked_on ? ' ' + shortDay(w.parked_on) : ''), w.parked_by ? 'by ' + w.parked_by : ''].filter(Boolean).join(' ') + (cleanReason(w.parked_reason) ? ' · ' + cleanReason(w.parked_reason) : '');
function rowHtml(w, remainingWait = w.waiting_on) {
  const parked = !!w.parked || w.status === 'parked';
  const hot = !parked && w.priority === 'P1' && (w.status === 'blocked' || isOverdue(w));
  const due = !parked && w.target_date ? relDue(w.target_date) : '';
  const dd = w.target_date ? diffDays(w.target_date) : null;
  const dcls = !parked && dd != null && isLive(w) ? (dd < 0 ? ' over' : dd <= 2 ? ' soon' : '') : '';
  const line = parked ? parkedLine(w) : w.waiting_reason || '';
  const next = parked ? (w.next_review ? 'Review ' + shortDay(w.next_review) : '') : w.next_step || '';
  const meta = [STATUS_LABEL[parked ? 'parked' : w.status], due, next].filter(Boolean).join(' · ');
  return `<span class="c-pri">${prioGlyph(w.priority, hot)}</span><span class="c-st">${statusGlyph(parked ? 'parked' : w.status)}</span><span class="c-id" title="${w.queue_position ? 'Ready #' + esc(w.queue_position) : 'Ticket number'}">${w.id}</span>
  <span class="c-title">${coverHtml(w, 'c-cover')}<span class="ct">${esc(w.title)}</span>${line ? `<span class="c-reason" title="${esc(line)}">${esc(line)}</span>` : ''}</span><span class="c-wait">${parked ? '' : waitChips({ ...w, waiting_on: remainingWait })}</span><span class="c-next" title="${esc(next)}">${esc(next)}</span>
  <span class="c-hd">${parked ? '' : healthGlyph(w.health)}</span><span class="c-due${dcls}" title="${esc(absDate(w.target_date))}">${esc(due)}</span><span class="c-av avatar" title="Owner: ${esc(w.owner || CFG.me)}">${esc(initials(w.owner || CFG.me))}</span><span class="c-meta">${esc(meta)}</span>
  <span class="sel" role="checkbox" tabindex="0" aria-checked="false" aria-label="Select ${esc(w.title)}" data-act="sel"></span><button class="row-more" data-act="rowmenu" aria-label="More actions for ${esc(w.title)}" aria-haspopup="menu">${icon('more')}</button>`;
}
function reconcile(container, items) {
  const dom = container._dom || (container._dom = new Map());
  const seen = new Set(); let ref = container.firstChild;
  for (const it of items) {
    seen.add(it.key);
    let el = dom.get(it.key);
    if (!el) { el = document.createElement(it.tag || 'div'); dom.set(it.key, el); }
    if (el._sig !== it.sig) { el._sig = it.sig; it.fill(el); }
    it.attrs?.(el);
    if (el !== ref) container.insertBefore(el, ref); else ref = ref.nextSibling;
  }
  for (const [k, el] of dom) if (!seen.has(k)) { el.remove(); dom.delete(k); }
}

export function renderBody(model) {
  const body = $('#list'); const r = S.route;
  const mode = isListRoute() ? (S.mode === 'board' ? 'board' : 'list') : (r.name === 'view' && r.arg === 'portfolio' ? 'portfolio' : r.name);
  if (body._mode !== mode) { body._mode = mode; body.dataset.mode = mode; body.setAttribute('role', mode === 'board' || mode === 'notes' || mode === 'play' ? 'group' : 'listbox'); body.setAttribute('aria-label', mode === 'notes' ? 'Notes' : 'Workstreams'); body.innerHTML = ''; body._dom = null; body._sig = null; body.onscroll = null; }
  if (mode === 'list') return renderRows(body, model);
  if (mode === 'board') return renderBoard(body, model);
  if (mode === 'log') return renderLog(body);
  if (mode === 'ws' && body._sig && (blockingEdit(body) || (body._ws === r.arg && playing(body)))) { S.panelDirty = true; return; }
  if (mode === 'play' && body._sig && playEditing(body)) { S.panelDirty = true; return; }  // typed words are never replaced by a refresh
  const html = mode === 'ws' ? wsPageHtml(Number(r.arg)) + '|' + (S.draftEdit ? S.draftEdit.id : '') : pageHtml(mode);
  body._ws = r.arg;
  if (body._sig !== html) { body._sig = html; const st = body.scrollTop; keepFocus(body, () => { body.innerHTML = mode === 'ws' ? html.slice(0, html.lastIndexOf('|')) : `<div class="page">${html}</div>`; }); body.scrollTop = st; if (mode === 'ws') { tabFade(body); decorate(body); } }
  if (mode === 'notes') showHit(body);
}

// a hit from search: bring the marked row into view once for each address
function showHit(body) {
  const key = hitKey(); if (!S.fact || body._hit === key) return;
  const el = body.querySelector('.nrow.is-hit'); if (!el) return;
  body._hit = key; el.scrollIntoView({ block: 'center' });
}
const hitKey = () => `${S.route.arg}|${S.fact}`;
const boardDone = (w) => S.mode === 'board' && w.status === 'done' && !w.parked;  // the board's Done column shows finished work
// ------------------------------------------------------------ board: one column per status (or category, priority, section), drag a card to change it
export const BOARD_COLS = ['in_progress', 'waiting', 'blocked', 'stale', 'done'];
function cardHtml(w, withStatus = false) {
  const dd = w.target_date ? diffDays(w.target_date) : null;
  const dcls = dd != null && isLive(w) ? (dd < 0 ? ' over' : dd <= 2 ? ' soon' : '') : '';
  const hot = w.priority === 'P1' && (w.status === 'blocked' || isOverdue(w));
  return `<div class="bcard" role="button" tabindex="0" data-key="ws:${w.id}" data-id="${w.id}" data-drag="ws" aria-label="${esc(w.title)}"><span class="sel" role="checkbox" tabindex="0" aria-checked="false" aria-label="Select ${esc(w.title)}" data-act="sel"></span><button class="row-more" data-act="rowmenu" aria-label="More actions for ${esc(w.title)}" aria-haspopup="menu">${icon('more')}</button>
    ${coverHtml(w, 'bc-cover')}<div class="bc-title">${esc(w.title)}</div>${w.waiting_reason ? `<div class="bc-reason" title="${esc(w.waiting_reason)}">${esc(w.waiting_reason)}</div>` : ''}
    <div class="bc-meta">${withStatus ? statusGlyph(w.status) : ''}${prioGlyph(w.priority, hot)}${healthGlyph(w.health)}<span class="bc-id">#${w.id}</span>${waitChips(w, 1)}<span class="bc-gap"></span>${w.target_date ? `<span class="c-due${dcls}" title="${esc(absDate(w.target_date))}">${esc(relDue(w.target_date))}</span>` : ''}</div></div>`;
}
// stacked board (narrow pane): a section header folds its section; the choice is kept per browser
export function boardFolds() { try { return new Set(JSON.parse(localStorage.getItem('trk.boardFold') || '[]')); } catch { return new Set(); } }
export function toggleBoardFold(st, sec) {
  const f = boardFolds(); f.has(st) ? f.delete(st) : f.add(st);
  try { localStorage.setItem('trk.boardFold', JSON.stringify([...f])); } catch {}
  if (sec) sec.dataset.fold = f.has(st) ? '1' : '0';
}
// the kind of the board's columns: the status, or what the header's group buttons say
export const BOARD_GROUPS = ['status', 'stage', 'category', 'priority', 'section'];
export const boardGroup = () => (BOARD_GROUPS.includes(S.group) ? S.group : 'status');
export function boardCols(model) {
  const by = boardGroup();
  if (by !== 'status') {
    const got = new Map(model.groups.map((g) => [g.id, g]));
    const all = by === 'category' && S.route.name !== 'cat' ? CATS.map((c) => got.get('category:' + c) || { id: 'category:' + c, label: c, cat: c, rows: [] }) : [];
    return [...all, ...model.groups.filter((g) => !all.includes(g))].map((g) => ({ id: g.id, label: g.label, mark: g.cat ? catIcon(g.cat) : '', list: g.rows.map((r) => r.w).filter((w) => w.id),
      drop: by === 'category' && g.cat && g.cat !== 'Uncategorised' ? ` data-drop-cat="${esc(g.cat)}"` : by === 'priority' ? ` data-drop-priority="${esc(g.id.slice(9))}"` : '' }));
  }
  const cols = new Map(BOARD_COLS.map((c) => [c, []]));
  for (const g of model.groups) for (const r of g.rows) { const st = r.w.parked ? 'parked' : r.w.status; if (cols.has(st)) cols.get(st).push(r.w); }
  return [...cols].map(([st, list]) => ({ id: st, label: STATUS_LABEL[st], mark: statusGlyph(st), list, drop: ` data-drop-status="${st}"` }));
}
function renderBoard(body, model) {
  const by = boardGroup(); const order = [];
  let html = '';
  for (const c of boardCols(model)) {
    const ws = sortWs([...new Set(c.list)]); const id = esc(c.id); ws.forEach((w) => order.push('ws:' + w.id));
    html += `<section class="bcol"${c.drop} data-fold="${boardFolds().has(c.id) ? 1 : 0}" aria-label="${esc(c.label)}"><header class="bch" data-fold-col="${id}">${c.mark}<span class="bt">${esc(c.label)}</span><span class="n num">${ws.length}</span></header><div class="bcards" data-col="${id}">${ws.map((w) => cardHtml(w, by !== 'status')).join('') || '<div class="bempty">Nothing here</div>'}</div></section>`;
  }
  S.rowsOrder = order;
  const sig = html + '|' + S.today;
  if (body._sig !== sig) {
    const keep = {}; for (const c of $$('.bcards', body)) keep[c.dataset.col] = c.scrollTop; const sx = $('.board', body)?.scrollLeft || 0;
    body._sig = sig; body.innerHTML = `<div class="board">${html}</div>`;
    for (const c of $$('.bcards', body)) c.scrollTop = keep[c.dataset.col] || 0;
    const b = $('.board', body); if (b) b.scrollLeft = sx;
  }
}

function renderBulk() {
  const bar = $('#bulkbar'); if (!bar) return; const n = S.picked.size;
  bar.hidden = !n;
  const html = n ? `<span class="bn num">${n} selected</span><button class="btn" data-act="bulk-status">Status</button><button class="btn" data-act="bulk-priority">Priority</button><button class="btn" data-act="bulk-waiting">Waiting on</button><button class="btn" data-act="bulk-snooze">Snooze</button><button class="btn" data-act="bulk-park">Park</button><span class="bgap"></span><button class="btn" data-act="bulk-clear">Clear</button>` : '';
  if (bar._sig !== html) { bar._sig = html; bar.innerHTML = html; }
}

function renderRows(body, model) {
  const items = []; let idx = 0; const order = [];
  const showHdr = model.groups.some((g) => g.label);
  for (const g of model.groups) {
    const col = S.collapsed.has(g.id) && !(g.early && S.q);  // Earlier is closed by default; a filter opens it, so a match inside it is seen
    if (g.label) items.push({ key: 'g:' + g.id, sig: g.label + g.rows.length + col + (g.bad ? 1 : 0) + (g.cat ? catMarkId(g.cat) : ''), fill: (el) => { el.className = 'grp' + (g.bad ? ' reason-bad' : ''); el.setAttribute('role', 'button'); el.tabIndex = -1; el.dataset.grp = g.id; el.innerHTML = `<span class="cv">${icon('chev')}</span>${g.cat ? `<span class="gmark">${catIcon(g.cat)}</span>` : ''}<span>${esc(g.label)}</span><span class="c num">${g.rows.length}</span>`; el.setAttribute('aria-expanded', String(!col)); } });
    if (col) continue;
    for (const row of g.rows) {
      const i = idx++; order.push(row.key);
      const w = row.w;
      const html = row.v === 'ws' ? rowHtml(w, row.remainingWait) : rowInner(row);
      const closedOld = w.status === 'closed' && w.closed_on && S.today > new Date(new Date(w.closed_on).getTime() + 7 * 86400000).toISOString().slice(0, 10);
      items.push({ key: row.key, sig: html + '|' + row.v + (closedOld ? 1 : 0) + (w.waiting_reason || w.parked ? 'r' : ''),
        fill: (el) => { el.className = row.v === 'ws' ? 'row' + ((w.waiting_reason || w.parked || w.status === 'parked') ? ' has-reason' : '') + (closedOld ? ' closed-old' : '') : `row v v-${row.v}`;
          el.setAttribute('role', 'option'); el.id = keyDom(row.key); el.dataset.id = w.id; el.dataset.key = row.key; if (row.v === 'msg') delete el.dataset.drag; else el.dataset.drag = 'ws'; el.innerHTML = html;
          if (S.first && i < 8 && !matchMedia('(prefers-reduced-motion: reduce)').matches) { el.classList.add('in'); el.style.setProperty('--i', i); } },
        attrs: (el) => rowAttrs(el, row.key) });
    }
  }
  S.rowsOrder = order;
  const empty = $('.empty', body);
  if (!items.length && !model.snoozed) {
    if (!empty) { body.replaceChildren(); body._dom = null; body.insertAdjacentHTML('beforeend', emptyFor()); }
    else empty.outerHTML = emptyFor();
  } else {
    if (empty) empty.remove();
    // snoozed link item
    if (model.snoozed || S.showSnoozed) items.push({ key: 'snz', sig: 'snz' + model.snoozed + S.showSnoozed, tag: 'button', fill: (el) => { el.className = 'snoozed-link'; el.dataset.act = 'snoozed'; el.textContent = S.showSnoozed ? 'Hide snoozed rows' : `Snoozed (${model.snoozed})`; } });
    reconcile(body, items);
  }
  if (S.first && S.loaded) setTimeout(() => { S.first = false; }, 400);
  const cur = S.cursor && order.includes(S.cursor) ? S.cursor : null;
  if (!cur) S.cursor = null;
}
function emptyFor() {
  const r = S.route;
  if (S.q) return emptyState('No rows match this filter', `Clear the filter with the x in the filter bar, or press Esc.`, 'search');
  if (r.name === 'view' && r.arg === 'needs_me') return emptyState('Nothing needs you right now', `Last synced ${S.board?.generated_at ? clock(S.board.generated_at) : 'just now'}. Check Waiting on others in the sidebar.`, 'check');
  return emptyState('No workstreams here', `Open All workstreams in the sidebar, or use New at the top right to add one.`, 'folder');
}

export function scrollToCursor() {
  const body = $('#list'); const el = body.querySelector('.row[data-cursor="1"]'); if (!el) return;
  const top = el.offsetTop, bot = top + el.offsetHeight, hdr = 28 + 8;
  if (top - hdr < body.scrollTop) body.scrollTop = Math.max(0, top - hdr);
  else if (bot + 8 > body.scrollTop + body.clientHeight) body.scrollTop = bot + 8 - body.clientHeight;
}
function rowAttrs(el, k) {
  el.dataset.cursor = (S.cursor === k || (S.cursor === 'ws:' + wsOfKey(k) && !/:m\d+$/.test(k))) && S.peek ? '1' : '0'; el.dataset.sel = S.picked.has(k) ? '1' : '0';
  el.setAttribute('aria-selected', S.picked.has(k) ? 'true' : 'false');
  const c = el.querySelector('.sel'); if (c) c.setAttribute('aria-checked', S.picked.has(k) ? 'true' : 'false');
}
export function applyCursorAttrs() {
  const body = $('#list'); body.dataset.anysel = S.picked.size ? '1' : '0'; renderBulk();
  for (const el of $$('.row, .bcard', body)) rowAttrs(el, el.dataset.key);
  $('#list').setAttribute('aria-activedescendant', S.cursor ? keyDom(S.cursor) : '');
}

// ------------------------------------------------------------ other pages
const wsLinkT = (id, title) => `<a class="lk" href="#/view/all?peek=${Number(id)}">${esc(title || (wsById(id)?.title) || '#' + id)}</a>`;
const playEditing = (body) => { const ae = document.activeElement; return body.contains(ae) && ae.matches('textarea[data-play-words]'); };
// the playtest page: the list of cards, or one card
function playPage() {
  const P = S.play; const arg = S.route.arg;
  if (!arg) return P.list ? playList(P.list) : emptyState('Loading', 'Reading the tracker.', 'check');
  if (P.card && P.card.id === Number(arg)) return playCard(P.card, { open: P.open, draft: P.draft, pending: P.pending, saved: P.saved, many: !!(P.list && P.list.playtests.length > 1) });
  if (P.err) return emptyState('No such card', `There is no card ${esc(arg)}. Open the list under Views.`, 'check');
  return emptyState('Loading', 'Reading the tracker.', 'check');
}
// the notes of one part: loading, a part that does not exist, or the page
function notesPage() {
  const N = S.notes; const arg = S.route.arg;
  if (!arg) return N.parts.length ? overviewHtml(N.parts, N.groups, S.noteFilter) : emptyState(notesEmpty.none, notesEmpty.noneHint, 'log');
  if (N.data && N.data.part.toLowerCase() === String(arg).toLowerCase()) return notesHtml(N.data, { open: S.noteOpen, hit: S.fact });
  if (N.err) return emptyState('No notes for this part', `There is no part called ${esc(arg)}. Choose one under Notes in the sidebar.`, 'log');
  return emptyState('Loading notes', 'Reading the tracker.', 'log');
}
// the decisions page: the open questions, then the answered ones under a closed "Earlier" part (still on the page, one click away)
const decisionRows = (list) => `<table class="tbl"><thead><tr><th>Workstream</th><th>Question</th><th>Recommendation</th><th>Status</th></tr></thead><tbody>${list.map((d) => `<tr><td>${wsLinkT(d.ws_id, d.ws_title)}</td><td>${esc(d.question)}</td><td class="dim">${esc(d.recommendation || '')}</td><td><span class="chipt${d.status === 'open' ? ' warn' : ''}">${esc(d.status)}</span></td></tr>`).join('')}</tbody></table>`;
export function decisionsHtml(rows, open = new Set()) {
  const now = rows.filter((d) => d.status === 'open'); const old = rows.filter((d) => d.status !== 'open');
  const earlier = old.length ? `<details class="n-older" data-note="decisions-earlier"${open.has('decisions-earlier') ? ' open' : ''}><summary><h3>Earlier</h3><span class="n-n num">${old.length}</span></summary>${decisionRows(old)}</details>` : '';
  return (now.length ? decisionRows(now) : '<p class="note-quiet" style="margin:8px 0">No decision is open.</p>') + earlier;
}
function pageHtml(name) {
  if (name === 'cost') return costHtml();
  if (name === 'autopilot') return autopilotHtml();
  if (name === 'portfolio') return portfolioHtml();
  if (name === 'notes') return notesPage();
  if (name === 'play') return playPage();
  const tbl = { drafts: 'messages', approvals: 'approvals', decisions: 'decisions', risks: 'risks' }[name];
  const rows = tbl ? listRows(tbl) : null;
  const loading = (what, ic) => emptyState(`Loading ${what}`, 'Reading the tracker.', ic);
  if (name === 'drafts') {
    if (!rows) return loading('drafts', 'mail');
    if (!rows.length) return emptyState('No drafts yet', 'Drafts appear here when a session adds one.', 'mail');
    const rank = { draft: 0, approved: 1, sent: 2, replied: 3, superseded: 4, parked: 5 };
    return `<p class="note-quiet" style="margin:8px 0 0">The app never sends anything. Approved is not sent. You send each message yourself, then mark it sent here.</p>` + rows.slice().sort((a, b) => (rank[a.status] ?? 9) - (rank[b.status] ?? 9) || b.id - a.id).map((m) => draftCard(m, true)).join('');
  }
  if (name === 'approvals') {
    if (!rows) return loading('approvals', 'shield');
    if (!rows.length) return emptyState('No approvals recorded', 'Approvals show here when a workstream needs one.', 'shield');
    return approvalGroups(rows, (id, t) => `<a class="lk" href="#/ws/${Number(id)}">${esc(t || wsById(id)?.title || '#' + id)}</a>`);
  }
  if (name === 'decisions') {
    if (!rows) return loading('decisions', 'scale');
    if (!rows.length) return emptyState('No decisions recorded', 'Open decisions show here.', 'scale');
    return decisionsHtml(rows, S.noteOpen);
  }
  if (name === 'risks') {
    if (!rows) return loading('risks', 'alert');
    if (!rows.length) return emptyState('No risks recorded', 'Risks show here when a workstream lists one.', 'alert');
    const lvl = { high: 0, medium: 1, low: 2 };
    return `<table class="tbl"><thead><tr><th>Workstream</th><th>Risk</th><th>Likelihood</th><th>Impact</th><th>Mitigation</th></tr></thead><tbody>${rows.slice().sort((a, b) => (lvl[a.impact] ?? 3) - (lvl[b.impact] ?? 3)).map((x) => `<tr><td>${wsLinkT(x.ws_id, x.ws_title)}</td><td>${esc(x.risk)}</td><td>${esc(x.likelihood || '')}</td><td>${esc(x.impact || '')}</td><td class="dim">${esc(x.mitigation || '')}</td></tr>`).join('')}</tbody></table>`;
  }
  return '';
}
// Autopilot: suggestions grouped by what they ask of you, one compact row each
export const AP_GROUPS = [
  { id: 'blocked', label: 'Blocked', kinds: ['blocker'], note: 'A blocker has no named ask yet. Add the ask and who answers it.', btn: 'Add ask…', bad: true },
  { id: 'ready', label: 'Ready to send', kinds: ['approved_not_sent'], note: 'Approved messages that have not gone out.', btn: 'Mark sent' },
  { id: 'nudge', label: 'Nudges due', kinds: ['nudge_due', 'waiting_too_long'], note: 'Someone has had it long enough. Autopilot can draft the nudge for you to send.', btn: 'Draft nudge' },
  { id: 'approval', label: 'Stuck approvals', kinds: ['approval_stuck'], note: 'An approval has been pending past the limit.', btn: 'Draft nudge' },
  { id: 'spec', label: 'Ready to archive', kinds: ['spec_ready'], note: 'Every task of an OpenSpec change is done. Check the evidence, then archive it.', btn: 'Accept' },
  { id: 'due', label: 'Due soon', kinds: ['due_soon', 'overdue', 'over_limit'], note: 'Dates inside the next two working days or already past, and items over their hours limit.', btn: 'Move date…' },
  { id: 'quiet', label: 'Gone quiet', kinds: ['stale'], note: 'No activity for longer than the stale limit.', btn: 'Park…' },
  { id: 'noreply', label: 'No reply yet', kinds: ['no_reply'], note: 'Sent messages with no answer and nudges used up.', btn: 'Draft nudge' },
];
const AP_PRI = { P1: 0, P2: 1, P3: 2 };
const apGroupOf = (r) => AP_GROUPS.find((g) => g.kinds.includes(r.kind));
const apDate = (r) => { const m = /\d{4}-\d\d-\d\d/.exec(r.detail || ''); return m ? m[0] : ''; };
const apAge = (r) => { const m = /(\d+) working day/.exec(r.detail || ''); return m ? +m[1] : null; };
const AP_QUIET_DETAIL = new Set(['stale', 'due_soon', 'overdue']);
function sugRow(r) {
  const g = apGroupOf(r); const k = AP_KINDS[r.kind] || { label: r.kind, icon: 'alert' };
  const wsT = r.ws_id != null && r.ws_title && r.ws_title !== r.title ? `<a class="lk" href="#/ws/${Number(r.ws_id)}">${esc(r.ws_title)}</a>` : '';
  const det = r.detail && !AP_QUIET_DETAIL.has(r.kind) ? `<span class="s-d" title="${esc(r.detail)}">${esc(r.detail)}</span>` : '';
  const sub = [wsT, det].filter(Boolean).join('<span class="sep"> · </span>');
  const d = apDate(r); const age = apAge(r);
  const chip = d ? (() => { const x = dueLabel(d); return `<span class="c-due ${x.cls}" title="${esc(absDate(d))}">${esc(x.text)}</span>`; })()
    : age != null ? `<span class="c-due ${age >= 15 ? 'over' : age >= 3 ? 'soon' : ''}" title="${esc(r.detail || '')}">${esc(plural(age, 'day'))}</span>` : '';
  return `<div class="sug2" role="listitem" tabindex="0" data-sid="${r.id}" data-kind="${esc(r.kind)}" aria-label="${esc(r.title)}"><span class="c-pri">${prioGlyph(r.priority, r.priority === 'P1')}</span>
    <span class="c-main"><span class="m-title" title="${esc(r.title)}">${esc(r.title)}</span>${sub ? `<span class="m-sub">${sub}</span>` : ''}</span>
    <span class="c-lead">${chip}</span>
    <span class="s-acts"><button class="btn sm s-primary" data-act="sug-primary" data-id="${r.id}" title="${esc(r.action || '')}">${esc(k.btn || (g ? g.btn : 'Accept'))}</button><button class="ibtn s-ib" data-act="sug-snooze" data-id="${r.id}" aria-label="Snooze" title="Snooze" aria-haspopup="menu">${icon('snooze')}</button><button class="ibtn s-ib" data-act="sug-dismiss" data-id="${r.id}" aria-label="Dismiss" title="Dismiss">${icon('close')}</button></span></div>`;
}
const apHead = () => {
  const lt = S.board?.last_tick; const clock = lt ? new Date(lt).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' }) : '';
  const parts = [lt ? 'Last tick ' + clock : 'No tick yet'];
  if (S.board?.tick_schedule) parts.push('next scheduled ' + S.board.tick_schedule);
  return `<div class="ap-bar"><span class="dim">${esc(parts.join(' · '))}</span><button class="btn sm" data-act="ap-tick"${S.apTicking ? ' disabled' : ''}>${S.apTicking ? 'Checking' : 'Run check'}</button></div>`;
};
function autopilotHtml() {
  const rows = S.viewRows.autopilot;
  if (!rows) return emptyState('Loading suggestions', 'Reading the tracker.', 'autopilot');
  if (!rows.length) return apHead() + emptyState('Nothing to chase', 'Autopilot has no open suggestions. A check adds one when a row goes quiet, a date is near or a message is unanswered.', 'check');
  let html = apHead() + '<div class="sugs2" role="list">';
  for (const g of AP_GROUPS) {
    const list = rows.filter((r) => g.kinds.includes(r.kind)).sort((a, b) => (AP_PRI[a.priority] ?? 2) - (AP_PRI[b.priority] ?? 2) || (apDate(a) || '9').localeCompare(apDate(b) || '9') || a.id - b.id);
    if (!list.length) continue;
    const open = !S.collapsed.has('ap:' + g.id);
    html += `<div class="grp apg${g.bad ? ' reason-bad' : ''}" role="button" tabindex="0" data-grp="ap:${g.id}" aria-expanded="${open}"><span class="cv">${icon('chev')}</span><span>${esc(g.label)}</span><span class="c num">${list.length}</span><span class="apg-note">${esc(g.note)}</span></div>`;
    if (open) html += list.map(sugRow).join('');
  }
  return html + '</div>';
}
function costHtml() {
  const rows = (S.costRows && S.costRows.length ? S.costRows : [...S.ws.values()].map((w) => ({ id: w.id, title: w.title, tokens: w.tokens ?? w.tokens_used, cost_usd: w.cost_usd ?? w.ai_cost_usd }))).map((r) => ({ ...r, days: r.days ?? wsById(r.ws_id ?? r.id)?.actual_days ?? 0 }));
  rows.sort((a, b) => (b.cost_usd || 0) - (a.cost_usd || 0) || (b.tokens || 0) - (a.tokens || 0));
  if (!rows.some((r) => r.tokens || r.cost_usd)) return emptyState('No cost recorded yet', 'Tokens and spend show here once sessions report them.', 'coin');
  const max = Math.max(...rows.map((r) => r.cost_usd || 0), 0.01);
  const tot = rows.reduce((a, r) => ({ t: a.t + (r.tokens || 0), c: a.c + (r.cost_usd || 0), d: a.d + (r.days || 0) }), { t: 0, c: 0, d: 0 });
  return `<p class="dim" style="margin:8px 0">${fmtTok(tot.t)} tokens, ${fmtUsd(tot.c)}, ${tot.d}d across ${rows.length} workstreams</p><table class="tbl"><thead><tr><th>Workstream</th><th class="r">Tokens</th><th class="r">Cost</th><th class="r">Days</th><th style="width:30%">Share of top spend</th></tr></thead><tbody>${rows.map((r) => `<tr><td>${wsLinkT(r.ws_id ?? r.id, r.title)}</td><td class="r num">${fmtTok(r.tokens)}</td><td class="r num">${fmtUsd(r.cost_usd)}</td><td class="r num">${r.days}</td><td><div class="bar" role="img" aria-label="${Math.round(((r.cost_usd || 0) / max) * 100)} percent of the top workstream"><i style="width:${Math.round(((r.cost_usd || 0) / max) * 100)}%"></i></div></td></tr>`).join('')}</tbody></table>`;
}

// log: windowed at fixed 32px rows over /api/events, with a "load more" row at the end
function renderLog(body) {
  const E = S.events;
  if (!E.loaded) { const h = E.err ? emptyState('The log did not load', esc(E.err) + '. Reload the page to try again.', 'log') : emptyState('Loading the log', 'Reading the latest events.', 'log'); if (body._sig !== h) { body._sig = h; body._inited = false; body.innerHTML = h; } return; }
  if (!E.rows.length) { body._inited = false; body.innerHTML = emptyState('No events yet', 'Events appear when anything changes.', 'log'); return; }
  const flat = [{ bar: true }]; let day = '';
  // a run of field changes of one workstream on one day is one line that opens (S.logAll shows every change); the database keeps them all
  for (const e of S.logAll ? E.rows : foldEvents(E.rows)) {
    const d = String(e.ts).slice(0, 10); if (d !== day) { day = d; flat.push({ day: d }); }
    flat.push(e);
    if (e.fold && S.logOpen.has(e.ids[0])) for (const r of e.rows) flat.push({ ...r, child: true });
  }
  if (E.more || E.err) flat.push({ more: true });
  body._flat = flat;
  if (!body._inited) {
    body._inited = true; body._sig = null; body.innerHTML = `<div class="logspacer" style="position:relative"><div class="logwin" style="position:absolute;left:0;right:0"></div></div>`;
    body.onscroll = () => paintLog(body);
  }
  $('.logspacer', body).style.height = flat.length * 32 + 'px';
  paintLog(body);
}
// A log row has a fixed height. Its reference opens the full receipt in the timeline.
function logText(e) {
  const record = recordText(e);
  if (record) return `<span class="tx" title="${esc(record)}">${refLink(e.id)} ${esc(shortRecord(record))}</span>`;
  return `<span class="tx" title="${esc(e.text)}">${mdInline(withoutEmbeds(e.text, true))}</span>`;
}
function paintLog(body) {
  const flat = body._flat || []; const win = $('.logwin', body); if (!win) return;
  const from = Math.max(0, Math.floor(body.scrollTop / 32) - 10), to = Math.min(flat.length, from + Math.ceil(body.clientHeight / 32) + 20);
  const E = S.events;
  const sig = from + ':' + to + ':' + flat.length + ':' + (flat[2] && flat[2].id) + (flat[2] && flat[2].text) + E.loading + (E.err || '') + S.logAll + [...S.logOpen].join(',');
  if (win._sig === sig) return; win._sig = sig;
  win.style.top = from * 32 + 'px';
  win.innerHTML = flat.slice(from, to).map((e) => e.bar ? `<div class="logbar"><button class="btn sm" data-act="log-all" aria-pressed="${S.logAll}">${S.logAll ? 'Group changes' : 'Show every change'}</button></div>` : e.day ? `<div class="daysep">${esc(dayLabel(e.day))}</div>`
    : e.more ? `<div class="logmore"><button class="btn" data-act="log-more"${E.loading ? ' disabled' : ''}>${E.loading ? 'Loading' : E.err ? 'Retry load more' : 'Load more'}</button>${E.err ? `<span class="dim3">${esc(E.err)}</span>` : `<span class="dim3 num">${E.rows.length} events loaded</span>`}</div>`
    : e.fold ? `<div class="logrow is-fold"><span class="ts num" title="${esc(e.ts)}">${esc(clock(e.ts))}</span><span class="who">${esc(e.actor || '')}</span><button type="button" class="tx fold" data-act="log-fold" data-fold="${Number(e.ids[0])}" aria-expanded="${S.logOpen.has(e.ids[0])}" title="${esc(e.ids.length + ' changes')}"><span class="n-chev" aria-hidden="true"></span><span class="ft">${esc(e.text)}</span><span class="dim3 num fn">${e.ids.length}</span></button>${e.ws_id ? `<a class="wl lk" href="#/view/all?peek=${Number(e.ws_id)}">${esc(e.ws_title || e.rows[0].ws_title || wsById(e.ws_id)?.title || '')}</a>` : ''}</div>`
    : `<div class="logrow${e.child ? ' is-child' : ''}"><span class="ts num" title="${esc(e.ts)}">${esc(clock(e.ts))}</span><span class="who">${esc(e.actor || '')}</span>${logText(e)}${e.ws_id ? `<a class="wl lk" href="#/view/all?peek=${Number(e.ws_id)}">${esc(e.ws_title || wsById(e.ws_id)?.title || '')}</a>` : ''}</div>`).join('');
  S.logRendered = to - from;
}

export function currentModel() { return isListRoute() ? viewModel(listName()) : { groups: [], total: 0, snoozed: 0 }; }
export { listName, isListRoute };
