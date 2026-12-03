// Detail panel and full workstream page. Pure HTML builders plus render glue.
import { md, mdInline } from './md.js';
import { scoreButton, scoreSection, scoreOpen } from './roa.js';
import { nextStepHtml, findDates, datesHtml } from './dates.js';
import { CFG, S, $, esc, icon, AP_KINDS, fileEntry, wsById, HEALTH_LABEL, pill, healthGlyph, prioGlyph, relDue, absDate, relTs, fullTs, clock, dayLabel, fmtTok, fmtUsd, relAge, diffDays, emptyState, isOverdue, onMe, waitChips, shortDay } from './state.js';

export function keepFocus(root, fn) {
  const ae = document.activeElement; let keep = null;
  if (root.contains(ae) && ae.dataset && ae.dataset.enter) keep = { k: ae.dataset.enter, id: ae.dataset.id, v: ae.value, s: ae.selectionStart, e: ae.selectionEnd };
  fn();
  if (keep) { const n = root.querySelector(`[data-enter="${keep.k}"]` + (keep.id ? `[data-id="${keep.id}"]` : '')); if (n) { n.value = keep.v; n.focus(); try { n.setSelectionRange(keep.s, keep.e); } catch { /* not selectable */ } } }
}
export const blockingEdit = (root) => { const ae = document.activeElement; return root.contains(ae) && ae.matches('input,textarea') && !(ae.dataset && ae.dataset.enter); };

export const TABS = ['Overview', 'Items', 'Drafts', 'People', 'Decisions', 'Risks', 'Deploys', 'Log'];
const TAB_TITLES = ['Overview', 'Items', 'Drafts', 'People', 'Approvals and decisions', 'Dependencies and risks', 'Deploys', 'Log'];

function prop(label, field, valueHtml, editable = true) {
  return `<dt>${esc(label)}</dt><dd>${editable ? `<button class="pv" data-act="pick" data-field="${field}" aria-label="Change ${esc(label.toLowerCase())}">${valueHtml}</button>` : `<span class="pv">${valueHtml}</span>`}</dd>`;
}
const none = '<span class="dim3 t">None</span>';

export function propsHtml(w, d) {
  const last = d?.events?.[0];
  const cost = `${fmtTok(w.tokens ?? w.tokens_used)} tokens, ${fmtUsd(w.cost_usd ?? w.ai_cost_usd)}${w.actual_days != null ? ', ' + w.actual_days + 'd' : ''}`;
  return `<dl class="props">
    ${prop('Status', 'status', pill(w.parked ? 'parked' : w.status))}
    ${prop('Health', 'health', `${healthGlyph(w.health)}<span class="t">${esc(HEALTH_LABEL[w.health] || 'Not set')}</span>`)}
    ${prop('Priority', 'priority', `${prioGlyph(w.priority)}<span class="t">${esc(w.priority || 'P3')}</span>`)}
    ${prop('Owner', 'owner', `<span class="t">${esc(w.owner || CFG.me)}</span>`)}
    ${prop('Waiting on', 'waiting_on', w.waiting_on ? waitChips(w) : none)}
    ${prop('Waiting for', 'waiting_reason', w.waiting_reason ? `<span class="t wrapt">${esc(w.waiting_reason)}</span>` : none)}
    ${prop('Due', 'target_date', w.target_date ? `<span class="t" title="${esc(absDate(w.target_date))}">${esc(absDate(w.target_date))}, ${esc(relDue(w.target_date))}</span>` : none)}
    ${prop('Snoozed until', 'next_review', w.next_review ? `<span class="t">${esc(absDate(w.next_review))}</span>` : none)}
    ${prop('Category', 'category', `<span class="t">${esc(w.category || 'None')}</span>`)}
    ${prop('Cost', 'cost', `<span class="t num">${esc(cost)}</span>`, false)}
    ${prop('Last event', 'last', last ? `<span class="t" title="${esc(fullTs(last.ts))}">${esc(relTs(last.ts))}: ${esc(last.text)}</span>` : `<span class="dim3 t">${w.last_activity ? esc(absDate(w.last_activity)) : 'None'}</span>`, false)}
  </dl>`;
}

function bodyHtml(path) {
  const f = fileEntry(path);
  const pathLine = `<div class="mono dim3" style="font-size:12px">${esc(path)} <button class="btn sm" data-act="copy" data-text="${esc(path)}" aria-label="Copy draft path">${icon('copy')}Copy path</button></div>`;
  if (f.st === 'ok') return `<div class="draftbody" tabindex="0" role="region" aria-label="Draft text">${md(f.text)}</div><div class="mono dim3" style="font-size:12px">${esc(path)}</div>`;
  if (f.st === 'loading') return `<div class="skeleton" style="height:48px"></div>${pathLine}`;
  return pathLine;
}
export function draftCard(m, showWs) {
  const w = wsById(m.ws_id);
  const age = m.sent_at ? Math.max(0, -diffDays(m.sent_at)) : null;
  const ageCls = age == null ? '' : age >= 7 ? 'bad' : age >= 3 ? 'warn' : '';
  const stCls = m.status === 'approved' ? 'accent' : m.status === 'sent' ? 'fill' : m.status === 'replied' ? 'ok' : '';
  const ed = S.draftEdit && S.draftEdit.id === m.id ? S.draftEdit : null;
  let acts = '';
  if (ed) {
    const ph = ed.kind === 'approve' ? 'Type the exact words you approved with' : 'Summarise the reply';
    acts = `<div class="addline" style="flex:1"><input class="field-input" data-enter="draft-save" data-id="${m.id}" data-kind="${ed.kind}" placeholder="${ph}" aria-label="${ph}" autocomplete="off"><button class="btn primary" data-act="draft-save" data-id="${m.id}" data-kind="${ed.kind}">Save</button><button class="btn" data-act="draft-cancel">Cancel</button></div>`;
  } else if (m.status === 'draft') acts = `<button class="btn primary" data-act="draft-approve" data-id="${m.id}">Mark approved</button>`;
  else if (m.status === 'approved') acts = `<button class="btn primary" data-act="draft-sent" data-id="${m.id}">Mark sent</button>`;
  else if (m.status === 'sent') acts = `<button class="btn" data-act="draft-reply" data-id="${m.id}">Log reply</button>`;
  return `<div class="card" data-msg="${m.id}"><div class="h"><span class="chipt ${stCls}">${esc(m.status)}</span><strong>${esc(m.subject || 'No subject')}</strong>${age != null && m.status === 'sent' ? `<span class="chipt ${ageCls}">sent ${age}d</span>` : ''}</div>
    <div class="dim" style="font-size:13px">To ${esc(m.to_person || 'someone')}${m.channel ? ' by ' + esc(m.channel) : ''}${showWs && w ? ` about <a href="#/view/all?peek=${w.id}">${esc(w.title)}</a>` : ''}</div>
    ${m.body_path ? bodyHtml(m.body_path) : ''}
    ${m.approved_by_quote ? `<div class="dim" style="font-size:13px">Approved with: ${esc(m.approved_by_quote)}</div>` : ''}
    ${m.reply_summary ? `<div class="dim" style="font-size:13px">Reply: ${esc(m.reply_summary)}</div>` : ''}
    ${['draft', 'approved', 'sent'].includes(m.status) ? '<div class="note-quiet">Approved is not sent. You send the message yourself, then mark it sent.</div>' : ''}<div class="acts">${acts}</div></div>`;
}
const AP_TYPE = { dpo: 'Privacy', security: 'Security', legal: 'Legal', finance: 'Finance', owner: 'Owner sign-off' };
// the type tag shows only when it says something the approver name does not
export function apTypeLabel(a) {
  const lab = AP_TYPE[String(a.type || '').toLowerCase()];
  if (!lab) return '';
  const who = String(a.approver || '').trim().toLowerCase();
  return who === lab.toLowerCase() || who === String(a.type).toLowerCase() ? '' : lab;
}
const apDates = (a) => `asked ${shortDay(a.asked_on) || '<span class="dim3">\u2014</span>'}${a.decided_on ? `, ${esc(a.status)} ${esc(shortDay(a.decided_on))}` : ''}`;
const apChip = (s) => `<span class="chipt${s === 'pending' ? ' warn' : s === 'approved' ? ' quiet' : ''}">${esc(s)}</span>`;
export function approvalRow(a) {
  const tag = apTypeLabel(a);
  return `<div class="apr"><div class="apr-item">${esc(a.item)}</div><div class="apr-who">${esc(a.approver || '')}${tag ? `<span class="aptag">${esc(tag)}</span>` : ''}</div><div class="apr-dates">${apDates(a)}</div><div class="apr-st">${apChip(a.status)}</div></div>`;
}
// approvals grouped by workstream: pending groups first, then the latest date
export function approvalGroups(rows, linkFor) {
  const groups = new Map();
  for (const a of rows) { const k = a.ws_id ?? 0; if (!groups.has(k)) groups.set(k, []); groups.get(k).push(a); }
  const latest = (g) => g.reduce((m, a) => [m, a.asked_on || '', a.decided_on || ''].sort().pop(), '');
  const list = [...groups.entries()].map(([id, g]) => ({ id, g: g.slice().sort((x, y) => (x.status === 'pending' ? 0 : 1) - (y.status === 'pending' ? 0 : 1) || String(y.asked_on || '').localeCompare(String(x.asked_on || '')) || y.id - x.id), pend: g.some((a) => a.status === 'pending'), last: latest(g) }));
  list.sort((a, b) => (b.pend ? 1 : 0) - (a.pend ? 1 : 0) || b.last.localeCompare(a.last) || a.id - b.id);
  return `<div class="apgs">${list.map((x) => `<section class="apg"><h3 class="apg-h">${linkFor(x.id, x.g[0].ws_title)}</h3>${x.g.map(approvalRow).join('')}</section>`).join('')}</div>`;
}

function li(left, main, sub, cls = '', attrs = '') { return `<div class="li ${cls}"${attrs}>${left}<div class="grow"><div class="tt">${main}</div>${sub ? `<div class="sub">${sub}</div>` : ''}</div></div>`; }
const sessLine = (s) => `${esc(s.title || String(s.session_id).slice(0, 8))} · ${esc(s.state || 'session')} · ${s.last_active ? esc(relAge(s.last_active)) + ' ago' : 'no activity'}${s.tokens ? ' · ' + esc(fmtTok(s.tokens)) + ' tokens' : ''}`;
// unlinked sessions whose evidence (a key in the branch, or the repo folder) points at this workstream; a person links each with one click
function unlinkedFor(w) {
  return (S.unlinked || []).map((s) => ({ s, c: (s.candidates || []).find((x) => x.ws_id === w.id && (x.item_id != null || s.ws_id !== w.id)) })).filter((x) => x.c);
}
const quiet = (t) => `<p class="dim" style="font-size:13px;margin:0">${t}</p>`;
function tabBody(w, d, tab, mode) {
  if (!d) return `<div class="skeleton"></div><div class="skeleton"></div><div class="skeleton"></div>`;
  switch (tab) {
    case 1: {
      const edit = (f, t) => `<button class="btn sm" data-act="pick" data-field="${f}" aria-label="Edit ${esc(t.toLowerCase())}">${t === 'Problem' || t === 'Outcome' ? (w[f] ? 'Edit' : 'Add') : 'Edit'}</button>`;
      const blocks = [['Problem', w.problem, 'problem'], ['Outcome', w.outcome, 'outcome'], ['Why parked', w.status === 'parked' ? w.parked_reason : null], ['Status note', w.status_text || w.status_reason, 'status_text']].filter((b) => b[1] || b[2] === 'problem' || b[2] === 'outcome');
      const aps = (S.viewRows.autopilot || []).filter((r) => r.ws_id === w.id);
      const apHtml = aps.length ? `<div class="sect"><h3>Autopilot</h3>${aps.map((r) => `<div class="prose"><p><strong>${esc((AP_KINDS[r.kind] || {}).label || r.kind)}.</strong> ${esc(r.detail || '')}${r.action ? ' ' + esc(r.action) + '.' : ''}</p>${r.route_model ? `<p class="dim">Autopilot will use ${esc(r.route_model)}.</p>` : ''}</div>`).join('')}</div>` : '';
      const un = unlinkedFor(w);
      const unHtml = un.length ? `<div class="sect"><h3>Unlinked sessions</h3>${un.map(({ s, c }) => li('', `${esc(s.title || String(s.session_id).slice(0, 8))} <button class="btn sm" data-act="session-link" data-session="${esc(s.session_id)}" data-item="${c.item_id ?? ''}" data-ws="${w.id}">${c.item_id != null ? 'Link to item ' + esc(c.item_id) : 'Link to this workstream'}</button>`, esc(c.why))).join('')}</div>` : '';
      const sp = d.spec ? `<div class="sect"><h3>Spec</h3>${(d.spec.changes || []).length ? d.spec.changes.map((c) => li('', esc(c.name), `${esc(c.title)} · ${esc(c.tasks_done)}/${esc(c.tasks_total)} tasks · ${esc(c.status)}`)).join('') : quiet('No open changes.')}${quiet(`${esc(d.spec.specs)} specs · ${esc(d.spec.archived)} archived`)}</div>` : '';
      return apHtml + unHtml + sp + (mode === 'panel' ? `<div class="sect">${propsHtml(w, d)}</div>` : '') + blocks.map(([h, t, f]) => `<div class="sect"><h3>${h}${f ? ' ' + edit(f, h === 'Status note' ? 'Status text' : h) : ''}</h3>${t ? `<div class="prose">${md(t)}</div>` : '<div class="dim3">None</div>'}</div>`).join('') + (w.details ? `<div class="sect"><h3>History</h3><div class="prose">${md(String(w.details).replace(/^\s*#{1,6}\s*History\s*\n/i, '').slice(0, 20000))}</div></div>` : '');
    }
    case 2: {
      const closed = (i) => i.status === 'done' || i.status === 'dropped';
      const items = (d.items || []).slice().sort((a, b) => (closed(a) ? 1 : 0) - (closed(b) ? 1 : 0));
      const sessOf = (i) => (d.sessions || []).filter((s) => s.item_id === i.id);
      const start = (i) => closed(i) ? '' : ` <span class="mono dim3" data-selectable>trk work ${i.id}</span> <button class="btn sm" data-act="copy" data-text="trk work ${i.id}" aria-label="Copy start command for this item">${icon('copy')}Copy start command</button>`;
      return `<div class="addline"><input data-enter="add-item" aria-label="Add an item" placeholder="Add an item, then press Enter" autocomplete="off"></div><div class="sect">${items.length ? items.map((i) => li(`<button class="chk" data-act="item-toggle" data-id="${i.id}" aria-label="${closed(i) ? 'Reopen' : 'Mark done'}: ${esc(i.title)}">${icon('check')}</button>`, esc(i.title) + start(i) + (closed(i) ? '' : ' ' + scoreButton(i)), [i.kind, i.owner, i.due ? 'due ' + relDue(i.due) : '', i.status !== 'open' ? i.status : ''].filter(Boolean).map(esc).join(' · ') + sessOf(i).map((s) => `<div class="dim3">${sessLine(s)}</div>`).join(''), closed(i) ? 'done' : '', ` data-item="${i.id}"`) + (!closed(i) && scoreOpen(i) ? scoreSection(i) : '')).join('') : quiet('No items yet. Type one above.')}</div>`;
    }
    case 3: return (d.messages || []).length ? d.messages.map((m) => draftCard(m, false)).join('') : quiet('No drafts or messages for this workstream.');
    case 4: return `<div class="sect"><h3>People</h3>${(d.stakeholders || []).length ? d.stakeholders.map((s) => li('', esc(s.person), `${esc(s.role)}${s.last_contact ? ' · last contact ' + esc(relAge(s.last_contact)) + ' ago' : ''}${s.contact_channel ? ' by ' + esc(s.contact_channel) : ''}`)).join('') : quiet('No people recorded.')}</div><div class="sect"><h3>Commitments</h3>${(d.commitments || []).length ? d.commitments.map((c) => li('', esc(c.what), `${esc(c.who)} to ${esc(c.to_whom || '')}${c.by_date ? ' by ' + esc(c.by_date) : ''} · ${esc(c.status)}`)).join('') : quiet('No commitments recorded.')}</div>`;
    case 5: return `<div class="sect"><h3>Approvals</h3>${(d.approvals || []).length ? d.approvals.map((a) => li('', esc(a.item), `${esc(a.approver || '')}${apTypeLabel(a) ? ' (' + esc(apTypeLabel(a)) + ')' : ''} · ${apDates(a)} · ${esc(a.status)}`)).join('') : quiet('No approvals needed.')}</div><div class="sect"><h3>Decisions</h3>${(d.decisions || []).length ? d.decisions.map((x) => li('', esc(x.question), `${x.recommendation ? 'Recommend: ' + esc(x.recommendation) + ' · ' : ''}${esc(x.status)}${x.quote ? ' · "' + esc(x.quote) + '"' : ''}`)).join('') : quiet('No decisions recorded.')}</div>`;
    case 6: return `<div class="sect"><h3>Dependencies</h3>${(d.dependencies || []).length ? d.dependencies.map((x) => li('', esc(x.blocked_by_text || x.blocked_by_person || 'Blocked'), `${x.blocked_by_person ? esc(x.blocked_by_person) + ' · ' : ''}${x.since ? 'since ' + esc(relAge(x.since)) + ' ago' : ''}${x.resolved_on ? ' · resolved' : ''}`)).join('') : quiet('No dependencies.')}</div><div class="sect"><h3>Risks</h3>${(d.risks || []).length ? d.risks.map((x) => li('', esc(x.risk), `likelihood ${esc(x.likelihood || '?')} · impact ${esc(x.impact || '?')}${x.mitigation ? ' · ' + esc(x.mitigation) : ''}`)).join('') : quiet('No risks recorded.')}</div>`;
    case 7: return (d.deploys || []).length ? `<div class="sect">${d.deploys.map((x) => li('', `${esc(x.app || '')} to ${esc(x.env || '')}`, `${esc(x.method || '')} · ${esc((x.sha || '').slice(0, 7))} · ${esc(relTs(x.at))} ago · ${x.verified ? 'verified' : 'not verified'}${x.check_text ? ' · ' + esc(x.check_text) : ''}`)).join('')}</div>` : quiet('No deploys recorded.');
    case 8: {
      let day = ''; const evs = d.events || [];
      return `<div class="addline"><input data-enter="add-note" aria-label="Add a note" placeholder="Add a note, then press Enter" autocomplete="off"></div><div>${evs.length ? evs.map((e) => { const dd = String(e.ts).slice(0, 10); let h = ''; if (dd !== day) { day = dd; h = `<div class="daysep" style="padding:8px 0 4px;height:auto">${esc(dayLabel(e.ts))}</div>`; } return h + `<div class="li"><time class="dim3 num" style="width:44px;flex:none;font-size:12px" datetime="${esc(e.ts)}" title="${esc(fullTs(e.ts))}">${esc(clock(e.ts))}</time><div class="grow"><div class="evtext">${mdInline(e.text)}</div><div class="sub">${esc(e.actor || '')} · ${esc(e.kind || '')}</div></div></div>`; }).join('') : quiet('No events yet.')}</div>`;
    }
  }
  return '';
}

// Next step: view mode shows the text with date chips (a dated list, newest first, when it has several dated clauses);
// a click, or Enter on the focused block, opens the raw text in the growing textarea. An empty next step opens as the textarea.
function nextLine(w) {
  const t = w.next_step || '';
  if (t && S.nextEdit !== w.id) {
    const off = -new Date().getTimezoneOffset();
    return `<div class="nextline"><span class="nl-label" id="next-label">Next step</span><div class="nextview" role="button" tabindex="0" data-act="next-edit" aria-labelledby="next-label" title="Click to edit">${nextStepHtml(t, S.today, off)}</div></div>`;
  }
  return `<div class="nextline"><label for="next-input">Next step</label><textarea id="next-input" class="grow" rows="1" data-enter="next" data-multiline title="Enter saves. Shift+Enter starts a new line. Esc cancels." data-orig="${esc(t)}" placeholder="What happens next" autocomplete="off">${esc(t)}</textarea></div>`;
}

function mainCol(w, d, mode) {
  const warn = [w.status === 'parked' || w.parked ? 'Parked' + (w.parked_reason ? ': ' + w.parked_reason : '') : '', w.comms_rules ? 'Comms rule: ' + w.comms_rules : ''].filter(Boolean);
  const counts = { 2: (d?.items || []).filter((i) => i.status === 'open' || i.status === 'waiting').length, 3: (d?.messages || []).length };
  return `<button class="ptitle" data-act="title" aria-label="Edit title">${esc(w.title)}</button>${warn.map((x) => `<div class="warnline">${esc(x)}</div>`).join('')}
    ${nextLine(w)}
    <div class="tabswrap"><div class="tabs" role="tablist" aria-label="Sections">${TABS.map((t, i) => `<button role="tab" data-act="tab" data-i="${i + 1}" aria-selected="${S.tab === i + 1}" title="${TAB_TITLES[i]} (${i + 1})">${esc(t)}${counts[i + 1] ? `<span class="n num">${counts[i + 1]}</span>` : ''}</button>`).join('')}</div></div>
    <div class="tabbody" style="display:flex;flex-direction:column;gap:16px">${tabBody(w, d, S.tab, mode)}</div>`;
}

// event notes: after the markdown render, show each date in the text as a date chip (text nodes only; code and links stay as they are)
export function chipDates(root) {
  const off = -new Date().getTimezoneOffset();
  for (const el of root.querySelectorAll('.evtext')) {
    if (el._chipped) continue; el._chipped = true;
    const walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT); const nodes = [];
    for (let n = walk.nextNode(); n; n = walk.nextNode()) if (!n.parentElement.closest('code,a') && findDates(n.data, S.today).length) nodes.push(n);
    for (const n of nodes) { const tpl = document.createElement('template'); tpl.innerHTML = datesHtml(n.data, S.today, off); n.replaceWith(tpl.content); }
  }
}

export function renderPanel() {
  const el = $('#panel'); const id = S.peek;
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (!id || !wsById(id)) {
    if (!el.hidden && !el._leaving) {
      el._leaving = true; el.classList.remove('enter'); el.classList.add('leave');
      setTimeout(() => { if (!el._leaving) return; el.hidden = true; el._leaving = false; el.classList.remove('leave'); el._sig = null; el.innerHTML = ''; }, reduce ? 0 : 140);
    }
    $('#scrim').hidden = true; return;
  }
  const w = wsById(id); const d = S.details.get(id);
  const hasDraft = (d?.messages || []).some((m) => m.status === 'draft' || m.status === 'approved');
  const bar = w.status === 'done' || w.status === 'closed' ? `<button class="btn primary" data-act="reopen">Reopen</button>` : hasDraft ? `<button class="btn primary" data-act="tab" data-i="3">Review draft</button>` : `<button class="btn primary" data-act="done">Mark done</button>`;
  const html = `<div class="ph"><span class="id">#${w.id}</span><span class="gap"></span><button class="ibtn" data-act="copylink" aria-label="Copy link to this workstream" title="Copy link">${icon('copy')}</button><button class="ibtn" data-act="full" aria-label="Open full page" title="Open full page">${icon('expand')}</button><button class="ibtn" data-act="close" aria-label="Close panel" title="Close">${icon('close')}</button></div>
    <div class="pbody" id="pbody">${mainCol(w, d, 'panel')}</div>
    <div class="pbar">${bar}<button class="btn" data-act="snooze">Snooze</button><span class="gap"></span><button class="btn" data-act="park" aria-label="Park this workstream">Park</button></div>`;
  const wasHidden = el.hidden || el._leaving;
  if (wasHidden) { el._leaving = false; el.classList.remove('leave'); el.hidden = false; el.classList.add('enter'); setTimeout(() => el.classList.remove('enter'), 240); }
  if (blockingEdit(el) && !wasHidden) { S.panelDirty = true; return; }
  const sig = html + '|' + (S.draftEdit ? S.draftEdit.id : '');
  if (el._sig !== sig) {
    el._sig = sig;
    const pb = $('#pbody', el); const st = pb && el._id === id ? pb.scrollTop : 0;
    keepFocus(el, () => { el.innerHTML = html; }); chipDates(el);
    const nb = $('#pbody', el); if (nb) nb.scrollTop = st; el._id = id;
  }
  S.panelDirty = false;
  tabFade(el);
  $('#scrim').hidden = !matchMedia('(max-width: 1279px)').matches;
}

// one-row tab strip that scrolls sideways: keep the selected tab in view and show a fade on the clipped edges
export function tabFade(root) {
  for (const wrap of root.querySelectorAll('.tabswrap')) {
    const t = wrap.querySelector('.tabs'); if (!t) continue;
    if (!t._fade) { t._fade = () => { wrap.classList.toggle('fade-l', t.scrollLeft > 2); wrap.classList.toggle('fade-r', t.scrollLeft + t.clientWidth < t.scrollWidth - 2); }; t.addEventListener('scroll', t._fade, { passive: true }); }
    const sel = t.querySelector('[aria-selected="true"]');
    if (sel && t.scrollWidth > t.clientWidth) { const l = sel.offsetLeft, r = l + sel.offsetWidth; if (l < t.scrollLeft + 16) t.scrollLeft = Math.max(0, l - 16); else if (r > t.scrollLeft + t.clientWidth - 16) t.scrollLeft = r - t.clientWidth + 16; }
    t._fade();
  }
}

export function wsPageHtml(id) {
  const w = wsById(id);
  if (!w) return emptyState('Workstream not found', 'It may have been removed. Open All workstreams in the sidebar.', 'folder');
  const d = S.details.get(id);
  return `<div class="page-ws"><div class="main-col"><div class="dim3" style="font-size:12px"><a href="#/view/all" style="color:inherit">All workstreams</a> / <span class="mono">#${w.id}</span></div>${mainCol(w, d, 'page')}</div><aside class="side" aria-label="Properties">${propsHtml(w, d)}</aside></div>`;
}
