// Row variants for the list views. Each view shows what answers its own question; the generic workstream row (list.js) is kept
// for category lists, All workstreams and Waiting on others. A row is {v, w, key, ...data}; rowInner() returns its markup.
import { S, esc, icon, prioGlyph, healthGlyph, waitPeople, isMe, meName, personChips, shortDay, dueLabel, wkdays, plural, absDate, fileEntry } from './state.js';

export const CHANNEL = { teams: 'Teams', outlook: 'Outlook', notion: 'Notion', linear: 'Linear', ado: 'Azure DevOps' };
const wsLink = (w) => !w.id ? '' : `<a class="lk" href="#/ws/${w.id}">${esc(w.title)}</a>`;
const dueChip = (iso) => { if (!iso) return ''; const d = dueLabel(iso); return `<span class="c-due ${d.cls}" title="${esc(absDate(iso))}">${esc(d.text)}</span>`; };
const others = (w) => waitPeople(w).filter((n) => !isMe(n));
const tail = (t) => `<span class="sel" role="checkbox" tabindex="0" aria-checked="false" aria-label="Select ${esc(t)}" data-act="sel"></span><button class="row-more" data-act="rowmenu" aria-label="More actions for ${esc(t)}" aria-haspopup="menu">${icon('more')}</button>`;

// my own action on a workstream: the part of waiting_reason that names me, else its next step
export function myAction(w) {
  const me = meName(); const parts = String(w.waiting_reason || '').split(';').map((x) => x.trim()).filter(Boolean);
  const mine = parts.find((p) => new RegExp('^' + me.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '\\s*:', 'i').test(p));
  if (mine) return mine.replace(/^[^:]*:\s*/, '');
  if (w.waiting_reason && waitPeople(w).length <= 1 && parts.length === 1) return w.waiting_reason;
  return w.next_step || w.waiting_reason || w.title;
}
export const ageClass = (n) => (n >= 5 ? 'bad' : n >= 2 ? 'warn' : '');
const firstSentence = (text) => {
  for (const ln of String(text || '').split(/\r?\n/)) {
    const t = ln.trim().replace(/[`*_]+/g, ''); if (!t || /^(#|[-*>|]|\d+[.)]\s|---|```)/.test(t) || /^[A-Z][a-z]+$/.test(t)) continue;
    const m = t.match(/^(.{20,}?[.!?])(\s|$)/); return (m ? m[1] : t).slice(0, 180);
  }
  return '';
};

export function rowInner(r) {
  const w = r.w;
  switch (r.v) {
    case 'act': {  // Needs me / My backlog: my action, a due chip or an age, the other people involved
      const red = w.health === 'red' ? healthGlyph('red') : '';
      return `<span class="c-pri">${prioGlyph(w.priority, false)}</span><span class="c-main"><span class="m-title">${esc(r.text)}</span><span class="m-sub">${wsLink(w)}${r.prio === false ? '' : ' · ' + esc(w.priority || 'P3')}${red}</span></span>
  <span class="c-lead">${r.leadHtml || dueChip(r.due)}</span><span class="c-wait">${personChips(r.people || [], { accentMe: false })}</span>${tail(r.text)}`;
    }
    case 'due': {
      return `<span class="c-pri">${prioGlyph(w.priority, false)}</span><span class="c-lead lead-due">${dueChip(r.due)}</span><span class="c-main"><span class="m-title">${esc(r.text)}</span><span class="m-sub">${wsLink(w)} · ${esc(w.priority || 'P3')}</span></span><span class="c-wait">${personChips(others(w))}</span>${tail(r.text)}`;
    }
    case 'stale': {
      return `<span class="c-pri">${prioGlyph(w.priority, false)}</span><span class="c-lead"><span class="${r.n >= 15 ? 'bad' : 'warn'}" title="${esc(r.last ? 'Last activity ' + absDate(r.last) : '')}">${esc(r.lead)}</span></span><span class="c-main"><span class="m-title">${esc(r.text)}</span><span class="m-sub">${r.item ? wsLink(w) : esc(w.next_step || '')}</span></span><span class="c-wait">${personChips(others(w))}</span>${tail(r.text)}`;
    }
    case 'msg': {
      const m = r.m; const sent = r.sent; const n = sent ? wkdays(String(m.sent_at).slice(0, 10)) : 0;
      let lead; let sub = wsLink(w);
      if (r.parked) {
        lead = `<span>on hold since ${esc(shortDay(m.parked_on) || '—')}</span>`;
        sub = ['Message to ' + esc(m.to_person || 'someone'), sub].filter(Boolean).join(' · ');
      } else if (sent) {
        lead = `<span class="${ageClass(n)}">sent ${esc(shortDay(m.sent_at))} · ${esc(plural(n, 'working day'))}</span>${m.nudge_count > 0 ? `<span class="m-nudge">nudged ${m.nudge_count}×</span>` : ''}`;
      } else {
        lead = `<span>drafted ${esc(shortDay(m.created_at) || '—')}</span>${m.status === 'approved' ? '<span class="m-nudge">approved, not sent</span>' : ''}`;
        if (m.approved_in && m.status === 'draft') sub += ` · approve in ${esc(/^local_/.test(m.approved_in) ? 'a session' : m.approved_in.replace(/\s*\(local_\w+\)/, ''))}`;
      }
      let prev = '';
      if (!sent && !r.parked && m.body_path) { const f = fileEntry(m.body_path); if (f.st === 'ok') { const s = firstSentence(f.text); if (s) prev = `<span class="m-prev">${esc(s)}</span>`; } }
      const ch = CHANNEL[m.channel] || '';
      return `<span class="c-pri">${icon(r.parked ? 'parked' : sent ? 'send' : 'mail')}</span><span class="c-main"><span class="m-title">${esc(m.subject || 'Message to ' + (m.to_person || 'someone'))}</span><span class="m-sub">${sub}</span>${prev}</span>
  <span class="c-lead">${lead}</span><span class="c-wait">${personChips(m.to_person ? [m.to_person] : [], { accentMe: false })}${ch ? `<span class="aptag">${esc(ch)}</span>` : ''}</span>${tail(m.subject || 'message')}`;
    }
    default: return '';
  }
}
export const draggable = (r) => r.v !== 'msg';
