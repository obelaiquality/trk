// Shared state, API client and small helpers.
import { icon, CATEGORY_MARKS, markLabel } from '../icons.js';
export { icon, CATEGORY_MARKS, markLabel };
import { fmtDay, fmtLong, relDay } from './dates.js';

export const STATUSES = ['in_progress', 'blocked', 'waiting', 'stale', 'parked', 'done', 'closed'];
export const STATUS_LABEL = { in_progress: 'In progress', blocked: 'Blocked', waiting: 'Waiting', stale: 'Stale', parked: 'Parked', done: 'Done', closed: 'Closed' };
export const HEALTH_LABEL = { green: 'Green', amber: 'Amber', red: 'Red' };
export const PRIORITIES = ['P1', 'P2', 'P3'];
export const DEFAULT_CATS = ['Product', 'Engineering', 'Operations', 'People', 'Admin'];
// CATS is mutated in place by applyConfig() so every importer sees the configured list.
export const CATS = DEFAULT_CATS.slice();
export const CFG = { me: 'me', product_name: 'Orchestrator', hide: new Set() };
// config "hide": a page of the sidebar or a tab of a row that this project does not use, by its title in lower case
export const isHidden = (title) => CFG.hide.has(title.toLowerCase().replace(/[^a-z ]/g, ''));
export function applyConfig(c) {
  c = c || {};
  CFG.me = (c.me && String(c.me)) || 'me';
  CFG.product_name = (c.product_name && String(c.product_name)) || 'Orchestrator';
  for (const [key, label] of Object.entries(DEFAULT_STAGES)) {
    STAGES[key] = c.stage_labels?.[key] || label;
  }
  CFG.hide = new Set(Array.isArray(c.hide) ? c.hide.map(String) : []);
  CATS.splice(0, CATS.length, ...(Array.isArray(c.categories) && c.categories.length ? c.categories.map(String) : DEFAULT_CATS));
}
export const VIEWS = [
  { id: 'needs_me', title: 'Needs me', icon: 'inbox' },
  { id: 'my_backlog', title: 'My backlog', icon: 'all' },
  { id: 'due_soon', title: 'Due soon', icon: 'calendar' },
  { id: 'stale', title: 'Stale', icon: 'stale' },
  { id: 'waiting_on_others', title: 'Waiting on others', icon: 'hourglass' },
  { id: 'drafts_pending', title: 'Drafts pending', icon: 'mail' },
  { id: 'sent_no_reply', title: 'Sent, no reply', icon: 'send' },
  { id: 'parked', title: 'Parked', icon: 'parked' },
  { id: 'unclear', title: 'Not clear', icon: 'unclear' },
];
// Autopilot suggestions (GET /api/views/autopilot): a page of their own, not a workstream list.
export const PORTFOLIO = { id: 'portfolio', title: 'Portfolio', icon: 'coin' };
export const AUTOPILOT = { id: 'autopilot', title: 'Autopilot', icon: 'autopilot' };
// Hidden pages can still be opened by a saved link.
export function refreshViews(route) {
  const active = route.name === 'view' ? route.arg : route.name;
  return [...VIEWS, AUTOPILOT].filter(v => !isHidden(v.title) || v.id === active).map(v => v.id);
}
export const AP_KINDS = {
  stale: { label: 'Stale', icon: 'stale' }, due_soon: { label: 'Due soon', icon: 'calendar' }, overdue: { label: 'Overdue', icon: 'alert', bad: true },
  blocker: { label: 'Blocked', icon: 'blocked', bad: true }, waiting_too_long: { label: 'Waiting too long', icon: 'hourglass' },
  nudge_due: { label: 'Nudge due', icon: 'send' }, no_reply: { label: 'No reply', icon: 'send' },
  approved_not_sent: { label: 'Approved, not sent', icon: 'mail' }, approval_stuck: { label: 'Approval stuck', icon: 'shield' },
  spec_ready: { label: 'Ready to archive', icon: 'check' },
  over_limit: { label: 'Over the limit', icon: 'alert', bad: true, btn: 'Got it' },
};
export const apCount = () => (S.viewRows.autopilot ? S.viewRows.autopilot.length : (S.board?.views?.autopilot ?? 0));
export const OTHER = [
  { id: 'drafts', title: 'Drafts', icon: 'mail' },
  { id: 'approvals', title: 'Approvals', icon: 'shield' },
  { id: 'decisions', title: 'Decisions', icon: 'scale' },
  { id: 'risks', title: 'Risks', icon: 'alert' },
  { id: 'log', title: 'Log', icon: 'log' },
  { id: 'cost', title: 'Cost', icon: 'coin' },
];

const q = new URLSearchParams(location.search);
export const S = {
  board: null, ws: new Map(), viewRows: {}, details: new Map(), allDetailsAt: null,
  route: { name: 'view', arg: 'needs_me' }, peek: null, q: '', group: null,
  cursor: null, picked: new Set(), collapsed: new Set(['earlier']), showParked: false, showSnoozed: false,
  rowsOrder: [], tab: 1, undo: [], redo: [], layer: null, lastSync: 0, loaded: false, first: true,
  today: q.get('today') || localToday(),
  theme: q.get('theme') || tryGet('theme') || '', density: tryGet('density') || '36', collapsedSb: sbStored(),
  draftEdit: null, nextEdit: null, answered: new Set(), answerText: new Map(), tl: new Map(), tlAll: false, tlActor: '', tlKind: '', tlFocus: null, tlHl: null, panelDirty: false, fn: {}, mode: q.get('mode') || tryGet('mode') || 'list',
  play: { list: null, card: null, err: null, open: null, openFor: null, draft: new Map(), pending: new Map(), saved: null, chain: Promise.resolve() },
  notes: { parts: [], groups: null, data: null, err: null }, noteOpen: new Set(), noteGroups: new Set(storedGroups()), noteFilter: '', noteSeen: null, sbSeen: null, fact: null, lists: {}, unlinked: [], events: { rows: [], more: false, loading: false, loaded: false }, logOpen: new Set(), logAll: false, files: new Map(),
};
function storedGroups() { try { const v = JSON.parse(localStorage.getItem('trk.noteGroups') || '[]'); return Array.isArray(v) ? v.filter((x) => typeof x === 'string') : []; } catch { return []; } }
function sbStored() { try { const v = localStorage.getItem('trk.sidebarCollapsed'); return v == null ? localStorage.getItem('orch.sb') === '1' : v === '1'; } catch { return false; } }
function tryGet(k) { try { return localStorage.getItem('orch.' + k); } catch { return null; } }
export function trySet(k, v) { try { localStorage.setItem('orch.' + k, v); } catch { /* storage unavailable */ } }
function localToday() { const d = new Date(); return fmtDate(d); }
function fmtDate(d) { const p = (n) => String(n).padStart(2, '0'); return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`; }

export const $ = (s, r = document) => r.querySelector(s);
export const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
export const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
export const slug = (s) => String(s).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
export const isMac = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);
export const MOD = isMac ? 'Cmd' : 'Ctrl';

// ---- API
export class ApiError extends Error {}
export async function get(path) {
  const r = await fetch(path, { headers: { Accept: 'application/json' } });
  if (!r.ok) throw Object.assign(new ApiError(await errText(r)), { status: r.status });
  return r.json();
}
export async function send(method, path, body) {
  const r = await fetch(path, { method, headers: { 'Content-Type': 'application/json', 'X-Trk': '1' }, body: JSON.stringify(body || {}) });
  if (!r.ok) throw new ApiError(await errText(r));
  return r.json();
}
async function errText(r) {
  try { const j = await r.json(); return j.error || `Request failed (${r.status})`; } catch { return `Request failed (${r.status})`; }
}

// ---- dates
export function addDays(iso, n) { const d = new Date(iso + 'T12:00:00'); d.setDate(d.getDate() + n); return fmtDate(d); }
export function diffDays(iso, base = S.today) { return Math.round((new Date(iso.slice(0, 10) + 'T12:00:00') - new Date(base + 'T12:00:00')) / 86400000); }
export function nextMonday(base = S.today) { const d = new Date(base + 'T12:00:00'); const add = ((8 - d.getDay()) % 7) || 7; d.setDate(d.getDate() + add); return fmtDate(d); }
export function relDue(iso) {
  if (!iso) return '';
  const d = diffDays(iso);
  return d === 0 ? 'today' : d > 0 ? `in ${d}d` : `overdue ${-d}d`;
}
export function relAge(iso) {
  if (!iso) return '';
  const d = Math.max(0, diffDays(iso) * -1);
  return d === 0 ? 'today' : `${d}d`;
}
// the one date format of the UI (js/dates.js): "Mon 30 Nov", plus the year when it is not this year; a timestamp shows its local day
export function absDate(iso) {
  if (!iso) return '';
  const day = String(iso).length > 10 ? (() => { const d = new Date(iso); return isNaN(d) ? '' : fmtDate(d); })() : String(iso);
  return fmtDay(day, S.today) || String(iso);
}
// hover text for a timestamp: "Thursday 3 December 2026, 11:14 · today"
export function fullTs(ts) {
  const d = new Date(ts); if (isNaN(d)) return String(ts || '');
  const day = fmtDate(d);
  return `${fmtLong(day)}, ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')} · ${relDay(day, S.today)}`;
}
export function shortDay(iso) {
  if (!iso || !/^\d{4}-\d{2}-\d{2}/.test(iso)) return '';
  return `${Number(iso.slice(8, 10))} ${['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][Number(iso.slice(5, 7)) - 1]}`;
}
export const wsOfKey = (k) => parseInt(String(k).slice(3), 10);          // 'ws:47', 'ws:47:m12' -> 47
export const keyDom = (k) => 'r-' + String(k).slice(3).replace(/\W+/g, '-');
export function wkdays(from, to = S.today) {                               // weekdays between two ISO dates (from exclusive, to inclusive)
  if (!from || from.slice(0, 10) >= to) return 0;
  const d = new Date(from.slice(0, 10) + 'T12:00:00'); const end = new Date(to + 'T12:00:00'); let n = 0;
  while (d < end) { d.setDate(d.getDate() + 1); const wd = d.getDay(); if (wd !== 0 && wd !== 6) n++; }
  return n;
}
export const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;
export function dueLabel(iso) {
  const d = diffDays(iso); const wd = new Date(iso.slice(0, 10) + 'T12:00:00').toLocaleDateString('en-GB', { weekday: 'short' });
  return { text: d === 0 ? 'Today' : d === 1 ? 'Tomorrow' : d === -1 ? 'Yesterday' : `${wd} ${shortDay(iso)}`, cls: d < 0 ? 'over' : d <= 2 ? 'soon' : '' };
}
// category marks: a stored choice (db notes 'category_icons') wins; otherwise the mark follows the category's position in the configured order
export function catOrder() { return [...new Set([...CATS, ...[...S.ws.values()].map((w) => w.category).filter(Boolean).sort()])]; }
export function catMarkId(cat) {
  const saved = S.board?.category_icons?.[cat]; if (saved && CATEGORY_MARKS.includes(saved)) return saved;
  const i = catOrder().indexOf(cat); return CATEGORY_MARKS[(i < 0 ? 0 : i) % CATEGORY_MARKS.length];
}
export const catIcon = (cat) => icon('cat_' + catMarkId(cat));
// a short display name: an address shows local@domain (no TLD) when that fits in 16 characters, else the local part; text in brackets moves to the title
export function shortName(n) {
  n = String(n);
  if (n.includes('@')) { const [l, d] = n.split('@'); const dom = String(d || '').split('.')[0]; return dom && (l + '@' + dom).length <= 16 ? l + '@' + dom : l; }
  return n.split(/[(\[]/)[0].trim() || n;  // split, not /\s*[(\[].*$/: that regex is quadratic on long runs of spaces
}
// people chips: at most 2 in full, then +n; an address shows the part before @; the title holds the whole value
export function personChips(names, { hot = false, accentMe = true, max = 2 } = {}) {
  names = (names || []).filter(Boolean); if (!names.length) return '';
  const show = shortName;
  const first = (n) => show(n).split(/[\s/]+/)[0].length;
  const cls = (n) => (hot ? ' bad' : accentMe && isMe(n) ? ' accent' : '');
  const rest = names.slice(max);
  const more = rest.length ? `<span class="chipt more${hot ? ' bad' : ''}" title="${esc(rest.join(', '))}">+${rest.length}</span>` : '';
  return `<span class="chips">${names.slice(0, max).map((n) => `<span class="chipt${cls(n)}" title="${esc(n)}" style="min-width:calc(${first(n)}ch + 14px)">${esc(show(n))}</span>`).join('')}${more}</span>`;
}
export function relTs(ts) {
  const ms = Date.now() - new Date(ts).getTime();
  if (isNaN(ms)) return '';
  const m = Math.floor(ms / 60000);
  if (m < 1) return 'just now';
  if (m < 60) return `${m}m`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h}h`;
  return `${Math.floor(h / 24)}d`;
}
export const clock = (ts) => { try { return new Date(ts).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit', hour12: false }); } catch { return ''; } };
export function dayLabel(ts) {
  const iso = String(ts).slice(0, 10); const d = diffDays(iso);
  const base = d === 0 ? 'Today' : d === -1 ? 'Yesterday' : '';
  const abs = absDate(iso);
  return base ? `${base} \u00b7 ${abs}` : abs;
}
export const fmtNum = (n) => (n == null ? '' : Number(n).toLocaleString());
export const fmtTok = (n) => { n = Number(n) || 0; return n >= 1e6 ? (n / 1e6).toFixed(1) + 'M' : n >= 1e3 ? Math.round(n / 1e3) + 'k' : String(n); };
export const fmtUsd = (n) => '$' + (Number(n) || 0).toFixed(2);

// ---- workstream helpers
export const wsById = (id) => S.ws.get(Number(id));
export const isLive = (w) => !w.parked && w.status !== 'parked' && w.status !== 'done' && w.status !== 'closed';
export const meName = () => CFG.me || 'me';
// waiting_on holds people only ("Priya, Sam"); the reason lives in waiting_reason. Older values with a bracket still split cleanly.
export function waitPeople(w) {
  const s = String(w.waiting_on || ''); const out = []; let depth = 0; let cur = '';
  for (const ch of s) {
    if (ch === '(') depth++; else if (ch === ')' && depth) depth--;
    if (!depth && (ch === ',' || ch === ';')) { out.push(cur); cur = ''; } else cur += ch;
  }
  out.push(cur);
  return out.map((x) => x.trim().replace(/\([^()]*\)$/, '').trim().replace(/^then\s+/i, '').trim()).filter(Boolean);  // trim first: an unanchored \s* is quadratic
}
export const isMe = (n) => { const me = meName().toLowerCase(); const l = String(n).toLowerCase(); return l === 'me' || l === 'you' || l === me || l.startsWith(me + ' ') || l.split(/[\s/]+/).includes(me); };
export const onMe = (w) => waitPeople(w).some(isMe);
export const waitHot = (w) => w.status === 'blocked' || isOverdue(w);
export const waitTitle = (w) => `Waiting on ${w.waiting_on}${w.waiting_reason ? ': ' + w.waiting_reason : ''}`;
// People chips: one small chip per name (up to 3, then +n). The configured me uses the accent; others stay neutral; red only when blocked or overdue.
export function waitChips(w, max = 2) {
  const ppl = waitPeople(w); if (!ppl.length) return '';
  const hot = waitHot(w);
  const cls = (n) => (hot ? ' bad' : isMe(n) ? ' accent' : '');
  const show = shortName;  // an address shows the part before @; the title holds the whole
  const first = (n) => show(n).split(/[\s/]+/)[0].length;
  const rest = ppl.slice(max);
  const more = rest.length ? `<span class="chipt more${hot ? ' bad' : ''}" title="${esc(rest.join(', '))}">+${rest.length}</span>` : '';
  return `<span class="chips" title="${esc(waitTitle(w))}">${ppl.slice(0, max).map((n) => `<span class="chipt${cls(n)}" title="${esc(n)}" style="min-width:calc(${first(n)}ch + 14px)">${esc(show(n))}</span>`).join('')}${more}</span>`;
}
// one window with trk q needs_me: a review date past the server's cut (two working days ahead) is snoozed, one inside it is not
export const isSnoozed = (w) => !!w.next_review && w.next_review > (S.board?.needs_cut || S.today);
export const isOverdue = (w) => !!w.target_date && w.target_date < S.today && isLive(w);
export function urgency(w) {
  return (onMe(w) ? 0 : 8) + (w.health === 'red' ? 0 : 4) + (isOverdue(w) ? 0 : 2) + (w.priority === 'P1' ? 0 : w.priority === 'P2' ? 0.5 : 1);
}
export function sortWs(list) {
  if (list.some(w => w.queue_rank != null || w.queue_position != null)) {
    const rank = v => v ?? Number.MAX_SAFE_INTEGER;
    return list.slice().sort((a, b) => rank(a.queue_position) - rank(b.queue_position)
      || (a.priority || 'P3').localeCompare(b.priority || 'P3') || rank(a.queue_rank) - rank(b.queue_rank)
      || (a.target_date || '9').localeCompare(b.target_date || '9') || a.id - b.id);
  }
  return list.slice().sort((a, b) => urgency(a) - urgency(b) || (a.target_date || '9').localeCompare(b.target_date || '9') || a.id - b.id);
}
export const initials = (n) => (n || '?').split(/\s+/).map((x) => x[0]).slice(0, 2).join('').toUpperCase();

export function statusGlyph(s) { return `<span class="stat ${esc(s)}" role="img" aria-label="Status: ${esc(STATUS_LABEL[s] || s)}" title="Status: ${esc(STATUS_LABEL[s] || s)}">${icon(s)}</span>`; }
export function healthGlyph(h) { h = h || 'green'; return `<span class="health ${esc(h)}" role="img" aria-label="Health: ${esc(h)}" title="Health: ${esc(h)}">${icon('h_' + h)}</span>`; }
export function prioGlyph(p, hot) { p = p || 'P3'; return `<span class="pri${hot ? ' hot' : ''}" role="img" aria-label="Priority: ${esc(p)}" title="Priority: ${esc(p)}">${icon(p.toLowerCase())}</span>`; }
export function pill(s) { return `<span class="pill ${esc(s)}">${icon(s)}${esc(STATUS_LABEL[s] || s)}</span>`; }

export function emptyState(title, hint, ic = 'inbox') {
  return `<div class="empty">${icon(ic)}<h2>${esc(title)}</h2><p>${hint}</p></div>`;
}

// distinct values
export function distinct(field) {
  const set = new Set();
  for (const w of S.ws.values()) if (w[field]) set.add(w[field]);
  return [...set].sort();
}

// ---- aggregate pages: one request per table (GET /api/list/<table>) and the paginated log (GET /api/events)
const LIST_OF = { drafts: 'messages', approvals: 'approvals', decisions: 'decisions', risks: 'risks' };
export const PAGE_SIZE = 200;
export async function loadList(table) {
  S.lists[table] = { ...(S.lists[table] || {}), rows: (await get('/api/list/' + table)), loaded: true };
}
export async function loadEvents({ more = false } = {}) {
  const E = S.events; if (E.loading) return; E.loading = true;
  try {
    if (more && E.rows.length) {
      const older = await get(`/api/events?limit=${PAGE_SIZE}&before=${E.rows[E.rows.length - 1].id}`);
      E.rows = E.rows.concat(older); E.more = older.length === PAGE_SIZE;
    } else {
      const fresh = await get(`/api/events?limit=${PAGE_SIZE}`);
      const minNew = fresh.length ? fresh[fresh.length - 1].id : 0;
      const keep = fresh.length === PAGE_SIZE ? E.rows.filter((e) => e.id < minNew) : [];
      E.rows = fresh.concat(keep); E.more = keep.length ? E.more : fresh.length === PAGE_SIZE;
    }
    E.loaded = true; E.err = null;
  } catch (e) { E.err = e.message; } finally { E.loading = false; }
}
export async function loadAggregate(route) {
  if (route === 'log') return loadEvents();
  if (LIST_OF[route]) return loadList(LIST_OF[route]);
}
export const isAggregate = (route) => route === 'log' || route in LIST_OF;
export const listRows = (table) => (S.lists[table]?.loaded ? S.lists[table].rows : null);

// ---- draft bodies: GET /api/file?path=. 'err' covers 403/404; the card then shows the path and a copy button.
export function fileEntry(path) {
  let e = S.files.get(path);
  if (e) return e;
  e = { st: 'loading' }; S.files.set(path, e);
  get('/api/file?path=' + encodeURIComponent(path)).then((r) => { e.st = 'ok'; e.text = r.text; }, (x) => { e.st = 'err'; e.code = x.status; }).then(() => S.fn.render?.());
  return e;
}

export function refreshFiles() {
  for (const [path, e] of S.files) {
    if (e.st === 'loading') continue;
    get('/api/file?path=' + encodeURIComponent(path)).then((r) => { if (e.st !== 'ok' || e.text !== r.text) { e.st = 'ok'; e.text = r.text; S.fn.render?.(); } }, (x) => { if (e.st !== 'err') { e.st = 'err'; e.code = x.status; S.fn.render?.(); } });
  }
}

const DEFAULT_STAGES = {
  ready: 'Ready', developing: 'Developing', integration: 'Awaiting integration',
  playtest: 'Awaiting validation', decision: 'Awaiting decision', verified: 'Verified'
};
export const STAGES = { ...DEFAULT_STAGES };
