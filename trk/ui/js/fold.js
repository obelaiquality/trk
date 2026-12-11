// One rule for every sidebar section: at most MAX_LINES lines (pure, no DOM; tested by ui/fold-test.mjs).
// A longer section folds: its groups show as closed lines that open on a click, or it becomes one line to an overview page, or (no
// groups, no overview) its first lines stay and the rest go under one closed "More" line. Notes, Views and Categories use this one helper.
import { esc } from './state.js';

export const MAX_LINES = 8;
// items: [{key, ...}] in their own order (never re-sorted); o.pin: keys that stay in view when the section folds. o.groups: [{name, items}] when the owner of the section made groups.
// -> {head: items shown as lines, groups: [{name, items}] shown as closed lines, overview: true when the section is one line to its page}
export function foldPlan(items, { max = MAX_LINES, groups = null, overview = false, tail = 'More', pin = [] } = {}) {
  items = items || [];
  if (groups && groups.length) return { head: [], groups, overview: false };
  if (items.length <= max) return { head: items, groups: [], overview: false };
  if (overview) return { head: [], groups: [], overview: true };
  // the lines in `pin` always stay; the rest fill up to max - 1 lines in their own order, and the others go under the closed line
  const kept = new Set(items.filter((x) => pin.includes(x.key)).map((x) => x.key));
  for (const x of items) if (kept.size < max - 1) kept.add(x.key);
  return { head: items.filter((x) => kept.has(x.key)), groups: [{ name: tail, items: items.filter((x) => !kept.has(x.key)) }], overview: false };
}
// the group that holds the item `key`, or null; a group that holds the current page opens when the page is reached (the caller does that once)
export const groupHolding = (plan, key) => (plan.groups.find((g) => g.items.some((x) => x.key === key)) || {}).name || null;
// the lines of a plan as HTML. o.lineHtml(item, sub): one item; o.groupKey(name): the key kept in the open set; o.lead(name): the badge or icon of a group line;
// o.count(group): the number on the group line; o.unit(n): the noun for the screen reader; o.open: Set of group keys.
export function planHtml(plan, o) {
  let h = plan.head.map((x) => o.lineHtml(x, false)).join('');
  for (const g of plan.groups) {
    const key = o.groupKey(g.name); const open = o.open.has(key); const n = Number(o.count(g)) || 0;
    h += `<button type="button" class="sb-item sb-grp" data-act="note-group" data-ngroup="${esc(key)}" aria-expanded="${open}" title="${esc(g.name)}" aria-label="${esc(g.name)}, ${n}${o.unit ? ' ' + o.unit(n) : ''}"><span class="n-chev" aria-hidden="true"></span>${o.lead(g.name)}<span class="t">${esc(g.name)}</span><span class="n num">${n}</span></button>`
      + (open ? `<div class="sb-sub">${g.items.map((x) => o.lineHtml(x, true)).join('')}</div>` : '');
  }
  return h;
}
