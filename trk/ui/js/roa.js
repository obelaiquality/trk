// Return on attention: the Portfolio page and the Score section of an item. Pure HTML builders over S.roa (GET /api/roa).
import { S, esc, emptyState } from './state.js';

const MINUS = '−';
export const fmt1 = (x) => { const s = (Number(x) || 0).toFixed(1); return s === '-0.0' ? '0.0' : s.replace('-', MINUS); };
const hrs = (x) => { const n = Number(x) || 0; return Number.isInteger(n) ? String(n) : n.toFixed(1); };
const CHANCE = { unlikely: 'unlikely to work', maybe: 'might work', likely: 'likely to work' };
const CHIP = { Fund: 'chipt ok', Later: 'chipt', Cut: 'chipt bad' };
const rowOf = (id) => (S.roa?.rows || []).find((r) => r.id === id);

function learnNote(p) {
  return `<div class="roa-note" role="group" aria-label="Estimate note for ${esc(p.category)}"><p>${esc(p.text)}</p><p>${esc(p.ask)}</p>
    <div class="roa-btns"><button class="btn primary" data-act="roa-learn" data-cat="${esc(p.category)}" data-do="accept">Accept</button><button class="btn" data-act="roa-learn" data-cat="${esc(p.category)}" data-do="dismiss">Dismiss</button></div></div>`;
}

const unscoredLine = (d) => (d.unscored ? `<p class="note-quiet">${d.unscored} open item${d.unscored === 1 ? ' is' : 's are'} not scored yet.</p>` : '');

export function portfolioHtml() {
  const d = S.roa;
  if (!d) return emptyState('Loading the portfolio', 'Reading the tracker.', 'coin');
  const b = d.budget; const notes = (d.learn || []).map(learnNote).join('');
  const head = `<div class="roa-head"><span class="num">${esc(fmt1(b.used))} of ${esc(hrs(b.limit))} h used</span></div>`;
  if (!d.rows.length) {
    return notes + head + emptyState('No scored items yet', 'Open an item, answer the three questions, and it appears here ranked by score.', 'coin') + unscoredLine(d);
  }
  const max = Math.max(...d.rows.map((r) => r.score), 0.1);
  const lastFund = d.rows.reduce((n, r, i) => (r.call === 'Fund' ? i : n), -1);
  const first = lastFund < 0 ? `<tr class="roa-line"><td colspan="5"><div class="cutline">${esc(hrs(b.limit))} h this week</div></td></tr>` : '';
  const body = first + d.rows.map((r, i) => {
    const w = Math.max(2, Math.round((Math.max(r.score, 0) / max) * 100));
    const line = i === lastFund && i + 1 < d.rows.length ? `<tr class="roa-line"><td colspan="5"><div class="cutline">${esc(hrs(b.limit))} h this week</div></td></tr>` : '';
    const ws = r.ws_id != null && r.ws_title ? `<span><a class="lk" href="#/view/all?peek=${Number(r.ws_id)}">${esc(r.ws_title)}</a></span>` : '';
    return `<tr><td class="t"><b>${esc(r.title)}</b>${ws}</td><td class="num">${esc(fmt1(r.score))}</td><td class="roa-barcell"><div class="roa-bar ${r.call === 'Cut' ? 'cut' : r.call === 'Later' ? 'later' : ''}"><i style="width:${w}%"></i></div></td>
      <td><span class="${CHIP[r.call] || 'chipt'}">${esc(r.call)}</span></td><td class="r num">${esc(fmt1(r.hours))} h</td></tr>${line}`;
  }).join('');
  return `${notes}${head}<table class="tbl roa-tbl"><thead><tr><th>Item</th><th>Score</th><th class="roa-barcell"><span class="sr">Bar</span></th><th>Call</th><th class="r">Hours</th></tr></thead><tbody>${body}</tbody></table>
    <p class="note-quiet">A score above ${esc(hrs(b.hurdle))} means the item is worth your hour. Cut is advice only: trk never closes an item by itself.</p>${unscoredLine(d)}`;
}

const SEG = {
  roa_worth: ['Worth', [1, 3, 10, 30, 100].map((v) => [v, String(v)])],
  roa_chance: ['Will it work?', [['unlikely', 'Unlikely'], ['maybe', 'Maybe'], ['likely', 'Likely']]],
  roa_hours: ['Your hours', [0.5, 1, 2, 4, 8].map((v) => [v, String(v)])],
  roa_undo: ['Can we undo it?', [['easy', 'Easy'], ['costly', 'Costly'], ['one-way', 'One-way']]],
  roa_know: ['How soon we know', [['day', 'A day'], ['week', 'A week'], ['month', 'A month'], ['later', 'Later']]],
  roa_opens: ['What it opens up', [[0, 'Nothing'], [3, 'A little'], [10, 'A lot']]],
};
function seg(i, f) {
  const [label, opts] = SEG[f]; const cur = i[f] ?? (f === 'roa_undo' ? 'easy' : f === 'roa_know' ? 'week' : f === 'roa_opens' ? 0 : null);
  const btns = opts.map(([v, t]) => `<button data-act="roa-set" data-id="${Number(i.id)}" data-f="${f}" data-v="${esc(v)}" aria-pressed="${String(cur) === String(v)}">${esc(t)}</button>`).join('');
  const other = f === 'roa_hours' && i.roa_hours != null && !opts.some(([v]) => v === i.roa_hours) ? esc(i.roa_hours) : '';
  const free = f === 'roa_hours' ? `<input class="roa-free" type="number" min="0.1" step="0.5" data-enter="roa-hours" data-id="${Number(i.id)}" aria-label="Your hours, another number" placeholder="Other" value="${other}" autocomplete="off">` : '';
  return `<div class="q"><span>${esc(label)}</span><div class="roa-ctl"><div class="seg" role="group" aria-label="${esc(label)}">${btns}</div>${free}</div></div>`;
}

export const scoreOpen = (i) => S.roaOpen === i.id;
// the small button on an item row: shows the score once there is one, and opens the section under the row
export function scoreButton(i) {
  const r = rowOf(i.id);
  return `<button class="btn sm" data-act="roa-open" data-id="${Number(i.id)}" aria-expanded="${scoreOpen(i)}" aria-label="Score: ${esc(i.title)}">Score${r ? ' ' + esc(fmt1(r.score)) : ''}</button>`;
}

export function scoreSection(i) {
  const r = rowOf(i.id); const more = !!S.roaMore;
  let html = `<div class="roa" role="group" aria-label="Score for ${esc(i.title)}"><h4>Score</h4>${seg(i, 'roa_worth')}${seg(i, 'roa_chance')}${seg(i, 'roa_hours')}
    <button class="roa-more" data-act="roa-more" aria-expanded="${more}">More: can we undo it, how soon we know, what it opens up</button>`;
  if (more) html += seg(i, 'roa_undo') + seg(i, 'roa_know') + seg(i, 'roa_opens');
  if (r) {
    const mine = r.hours_est * (r.factor || 1);
    const why = `Worth ${r.worth}, ${CHANCE[r.chance] || r.chance}, about ${hrs(r.hours)} hours of you${r.tokens_usd ? ` (${hrs(mine)} h plus $${hrs(r.tokens_usd)} of tokens)` : ''}.`;
    html += `<div class="roa-result"><span class="big num">${esc(fmt1(r.score))}</span><span class="${CHIP[r.call] || 'chipt'}">${esc(r.call)}</span></div><p class="roa-why">${esc(why)}</p>`;
    const used = r.actual_hours;
    html += r.over_limit
      ? `<p class="roa-spend roa-over num"><b>Over the limit:</b> ${esc(hrs(used))} of ${esc(hrs(r.hours_est))} h. Stop, re-plan or carry on?</p>`
      : `<p class="roa-spend num">Used so far: ${esc(hrs(used ?? 0))} of ${esc(hrs(r.hours_est))} h · $${esc(hrs(r.tokens_usd))}</p>`;
  } else html += `<p class="roa-why">Answer the first three to see the score.</p>`;
  return html + '</div>';
}
