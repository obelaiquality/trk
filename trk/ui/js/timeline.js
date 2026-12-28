// Timeline: the events of one workstream as a dated list, and references to events (e588, also with a leading hash) anywhere in the text.
// Pure functions: no DOM, no app state, so `node trk/ui/timeline-test.mjs` tests them. Every piece of text is escaped.
import { findDates, chip, datedEntries, fmtDay } from './dates.js';

const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ESC[c]);

// field changes are bookkeeping ("next_step: a -> b"): hidden unless the person asks for them (as `trk timeline --all`)
export const HIDDEN_KINDS = ['field'];

// Only the native event kind gives these fields meaning. A note can contain identical JSON.
export function recordText({ kind, text }) {
  if (!['lesson', 'wait_for', 'delivery'].includes(kind)) return null;
  let r;
  try { r = JSON.parse(text); } catch { /* preserve the original behind the summary */ }
  const line = (s) => typeof s === 'string' && s.trim();
  const id = (n) => Number.isSafeInteger(n) && n > 0;
  if (kind === 'lesson' && id(r?.fact) && line(r.proof)) {
    if (r.outcome === 'applied') return `Applied f${r.fact}. ${r.proof}`;
    if (r.outcome === 'contradicted') return `Evidence contradicted f${r.fact}. ${r.proof}`;
    if (r.outcome === 'unclear') return `The result was unclear for f${r.fact}. ${r.proof}`;
  }
  if (kind === 'wait_for' && id(r?.source) && line(r.key) && line(r.ref)) {
    const wait = `Waiting for #${r.source} to deliver ${r.key} (${r.ref}).`;
    if (r.then === 'ready') return wait + ' Then the task is ready.';
    if (r.then === 'playtest' && line(r.on)) return wait + ` Next is a playtest by ${r.on}.`;
    if (r.then === 'decision' && line(r.on)) return wait + ` Next is a decision by ${r.on}.`;
  }
  if (kind === 'delivery' && line(r?.key) && line(r.proof) && Array.isArray(r.refs) && r.refs.every(line)) {
    const revisions = !r.refs.length ? 'no revisions listed' : r.refs.length === 1 ? r.refs[0] : `${r.refs.length} revisions`;
    return `Delivered ${r.key} (${revisions}). ${r.proof}`;
  }
  return `Unreadable ${kind === 'wait_for' ? 'wait' : kind} record`;
}

export const shortRecord = (text) => text.length > 110 ? text.slice(0, 106).trimEnd() + '…' : text;

// ---- references: "e588", also with a leading hash, a whole word. Not part of a longer word (e2e, type588e), a colour, a path or
// an address (x/e588, a.e588, a-e588), or an HTML entity. Linear: one optional character, then a bounded run of digits.
const REF_RE = /(?<![\w#&/.:@-])#?e(\d{1,9})(?![\w-])/g;
export function findRefs(text) {
  const s = String(text ?? ''); const out = [];
  REF_RE.lastIndex = 0; let m;
  while ((m = REF_RE.exec(s))) out.push({ start: m.index, end: m.index + m[0].length, id: Number(m[1]), raw: m[0] });
  return out;
}
export const refLabel = (id) => 'e' + Number(id);
export function refLink(id) {
  const r = refLabel(id);
  return `<button type="button" class="evref" data-act="evref" data-ev="${Number(id)}" title="Open event ${r} in the timeline">${r}</button>`;
}

// the text as HTML: event references as links and (with dates) date tokens as chips; everything else escaped
export function decorateHtml(text, { dates = false, refs = true } = {}, today = '', offsetMin) {
  const s = String(text ?? '');
  const toks = [...(refs ? findRefs(s).map((t) => ({ ...t, ref: true })) : []), ...(dates ? findDates(s, today) : [])].sort((a, b) => a.start - b.start);
  let h = '', at = 0;
  for (const t of toks) {
    if (t.start < at) continue;  // overlapping tokens: the first one wins
    h += esc(s.slice(at, t.start)) + (t.ref ? refLink(t.id) : chip(t, today, offsetMin));
    at = t.end;
  }
  return h + esc(s.slice(at));
}

// ---- the list
const byNewest = (a, b) => (a.ts < b.ts ? 1 : a.ts > b.ts ? -1 : b.id - a.id);
// opts.all shows the hidden kinds too; opts.kind (one kind, hidden or not) and opts.actor narrow the list
export function filterTimeline(rows, { all = false, actor = '', kind = '' } = {}) {
  return (rows || []).filter((r) => (kind ? r.kind === kind : all || !HIDDEN_KINDS.includes(r.kind)) && (!actor || (r.actor || '') === actor)).sort(byNewest);
}
// what the filter bar offers: the actors and kinds present, and how many events the default view hides
export function timelineFacets(rows) {
  const rs = rows || [];
  return {
    actors: [...new Set(rs.map((r) => r.actor || '').filter(Boolean))].sort(),
    kinds: [...new Set(rs.map((r) => r.kind).filter(Boolean))].sort(),
    hidden: rs.filter((r) => HIDDEN_KINDS.includes(r.kind)).length,
  };
}
// ---- one line for a run of field changes (the same rule as `trk log`): consecutive `field` events of one workstream on one day.
// A value may hold "; ", so a name counts only where "; name: " (or the start, after an optional "items 4: ") is followed by an arrow before the next one.
const BOOKKEEPING = ['last_activity', 'updated_at'];  // set along with every change: not worth a word in the summary
export function fieldNames(text) {
  const s = String(text ?? ''); const re = /(?:^(?:[a-z_]+ \d+: )?|; )([a-z_]+): /g; const starts = []; let m;
  while ((m = re.exec(s))) starts.push({ name: m[1], from: m.index + m[0].length, at: m.index });
  const out = [];
  starts.forEach((x, i) => { if (s.slice(x.from, i + 1 < starts.length ? starts[i + 1].at : s.length).includes(' -> ') && !out.includes(x.name) && !BOOKKEEPING.includes(x.name)) out.push(x.name); });
  return out;
}
export function foldText(names, n) {
  const w = names.map((x) => x.replace(/_/g, ' '));
  if (!w.length) return `made ${n} changes`;
  if (w.length <= 3) return 'changed ' + (w.length > 1 ? w.slice(0, -1).join(', ') + ' and ' + w[w.length - 1] : w[0]);
  return `changed ${w[0]}, ${w[1]} and ${w.length - 2} more`;
}
// rows in display order -> entries; a run of 2 or more becomes {fold: true, rows, ids, ts, ws_id, actor, text}; other rows stay as they are.
// dayOf(ts) is the day the surface separates by (the log page: the UTC date), so a fold never crosses a day line.
export function foldEvents(rows, dayOf = (ts) => String(ts).slice(0, 10)) {
  const out = []; let run = [];
  const close = () => {
    if (run.length > 1) {
      const names = []; run.forEach((r) => fieldNames(r.text).forEach((x) => { if (!names.includes(x)) names.push(x); }));
      const actors = new Set(run.map((r) => r.actor || ''));
      out.push({ fold: true, rows: run, ids: run.map((r) => r.id), ts: run[0].ts, ws_id: run[0].ws_id, actor: actors.size === 1 ? [...actors][0] : '', text: foldText(names, run.length) });
    } else out.push(...run);
    run = [];
  };
  for (const r of rows || []) {
    const field = r.kind === 'field' && r.ws_id != null;
    if (run.length && !(field && r.ws_id === run[0].ws_id && dayOf(r.ts) === dayOf(run[0].ts))) close();
    if (field) run.push(r); else { close(); out.push(r); }
  }
  close();
  return out;
}
// the local day of a timestamp, YYYY-MM-DD
export function localDay(ts) {
  const d = new Date(ts); if (isNaN(d)) return String(ts || '').slice(0, 10);
  const p = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}
// rows (already in order) grouped by local day: [{day, label, rows}]; the label is "Today · Thu 3 Dec", "Yesterday · ...", or the day
export function dayGroups(rows, today) {
  const out = []; let g = null;
  const yesterday = (() => { const d = new Date(today + 'T12:00:00Z'); d.setUTCDate(d.getUTCDate() - 1); return d.toISOString().slice(0, 10); })();
  for (const r of rows || []) {
    const day = localDay(r.ts);
    if (!g || g.day !== day) {
      const pre = day === today ? 'Today · ' : day === yesterday ? 'Yesterday · ' : '';
      g = { day, label: pre + fmtDay(day, today), rows: [] }; out.push(g);
    }
    g.rows.push(r);
  }
  return out;
}

// ---- a strict next step: one action. When the text holds several dated clauses, the newest clause (with any text before
// the first date) stays as the next step and the older clauses can move to the timeline, oldest first. null: nothing to move.
export function historySplit(text, today) {
  const idx = datedEntries(text, today);
  if (!idx) return null;
  const [newest, ...older] = idx.entries;
  return { keep: [idx.lead, newest.src].filter(Boolean).join(' '), move: older.reverse().map((e) => e.src) };
}
