// Drag and drop with Pointer Events, plus the long press that opens the row menu on touch.
// A move under 4px is a click. Touch scrolls natively, so touch uses the long press menu instead of dragging.
import { S, $, esc, wsOfKey } from './state.js';

const THRESHOLD = 4;
const GROUPABLE = ['status', 'priority', 'category'];

function targetAt(x, y) {
  const el = document.elementFromPoint(x, y); if (!el) return null;
  let t;
  if ((t = el.closest('[data-drop-cat]'))) return { el: t, kind: 'category', value: t.dataset.dropCat };
  if ((t = el.closest('[data-drop-park]'))) return { el: t, kind: 'park' };
  if ((t = el.closest('[data-drop-status]'))) return { el: t, kind: 'field', field: 'status', value: t.dataset.dropStatus };
  if (el.closest('#list[data-mode="list"]')) {
    let g = el.closest('.grp');
    if (!g) { g = el.closest('.row'); while (g && !g.classList.contains('grp')) g = g.previousElementSibling; }
    if (g) {
      const [f, ...rest] = String(g.dataset.grp || '').split(':'); const v = rest.join(':');
      if (GROUPABLE.includes(f) && v && v !== 'Uncategorised') return { el: g, kind: 'field', field: f, value: v };
    }
  }
  return null;
}

// a drop that would change nothing is not a target
function isNoop(tg, ids) {
  const ws = ids.map((i) => S.ws.get(i)).filter(Boolean);
  if (!ws.length) return true;
  if (tg.kind === 'category') return ws.every((w) => w.category === tg.value);
  if (tg.kind === 'park') return ws.every((w) => w.parked || w.status === 'parked');
  if (tg.field === 'status' && tg.value === 'parked') return ws.every((w) => w.parked);
  return ws.every((w) => (tg.field === 'status' ? !w.parked && w.status === tg.value : w[tg.field] === tg.value));
}

export function initDrag() {
  let st = null, press = null, over = null;
  const idsOf = (key) => (S.picked.has(key) ? [...S.picked] : [key]).map(wsOfKey);
  const clearOver = () => { if (over) { over.classList.remove('drop-over'); over = null; } };
  const finish = () => {
    clearOver(); document.body.classList.remove('dragging');
    if (st?.ghost) st.ghost.remove();
    if (st?.src) st.src.classList.remove('drag-src');
    st = null;
  };
  const controls = (t) => t.closest('a,button,input,textarea,select,[data-act="sel"],.sel,.menu,.pop');

  document.addEventListener('pointerdown', (e) => {
    const src = e.target.closest('[data-drag]');
    if (!src || e.button !== 0 || controls(e.target)) return;
    if (e.pointerType === 'touch') {
      clearTimeout(press?.t);
      press = { x: e.clientX, y: e.clientY, t: setTimeout(() => { const key = src.dataset.key; press = null; S.dragEnded = true; setTimeout(() => { S.dragEnded = false; }, 700); S.fn.rowMenu(key, { x: e.clientX, y: e.clientY }, src); }, 500) };
      return;
    }
    st = { src, key: src.dataset.key, x0: e.clientX, y0: e.clientY, active: false };
  });

  document.addEventListener('pointermove', (e) => {
    if (press && Math.hypot(e.clientX - press.x, e.clientY - press.y) > 8) { clearTimeout(press.t); press = null; }
    if (!st) return;
    if (!st.active) {
      if (Math.hypot(e.clientX - st.x0, e.clientY - st.y0) < THRESHOLD) return;
      st.active = true; st.ids = idsOf(st.key);
      const w = S.ws.get(st.ids[0]);
      const g = document.createElement('div'); g.className = 'ghost';
      g.innerHTML = `<span class="gt">${esc(w ? w.title : '')}</span>${st.ids.length > 1 ? `<span class="gn num">+${st.ids.length - 1}</span>` : ''}`;
      document.body.appendChild(g); st.ghost = g;
      st.src.classList.add('drag-src'); document.body.classList.add('dragging');
    }
    st.ghost.style.transform = `translate(${e.clientX + 12}px, ${e.clientY + 8}px)`;
    const tg = targetAt(e.clientX, e.clientY);
    const ok = tg && !isNoop(tg, st.ids) ? tg : null;
    st.tg = ok;
    if ((ok ? ok.el : null) !== over) { clearOver(); if (ok) { over = ok.el; over.classList.add('drop-over'); } }
  });

  const end = (e, cancel) => {
    clearTimeout(press?.t); press = null;
    if (!st) return;
    if (st.active) {
      const { ids, tg } = st; const pt = { x: e.clientX, y: e.clientY };
      S.dragEnded = true; setTimeout(() => { S.dragEnded = false; }, 60);
      finish();
      if (!cancel && tg) S.fn.drop(ids, tg, pt);
    } else st = null;
  };
  document.addEventListener('pointerup', (e) => end(e, false));
  document.addEventListener('pointercancel', (e) => end(e, true));
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && st?.active) { e.stopPropagation(); end({ clientX: 0, clientY: 0 }, true); } }, true);
}
