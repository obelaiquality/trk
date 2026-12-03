// Timeline: the events of one workstream as a dated list, and references to events (e588, also with a leading hash) anywhere in the text.
// Pure functions: no DOM, no app state, so `node trk/ui/timeline-test.mjs` tests them. Every piece of text is escaped.
import { findDates, chip, datedEntries, fmtDay } from './dates.js';

const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ESC[c]);

// field changes are bookkeeping ("next_step: a -> b"): hidden unless the person asks for them (as `trk timeline --all`)
export const HIDDEN_KINDS = ['field'];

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
