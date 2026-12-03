// Resizable sidebar: a drag handle on its right edge. Width is kept in localStorage ('trk.sidebarW').
// The handle is a focused control: Left and Right change the width by 16px only while it has focus.
const KEY = 'trk.sidebarW'; const DEF = 232; const MIN = 200; const STEP = 16; const WIDE = 1280;
const maxW = () => Math.max(MIN, Math.min(420, Math.floor(window.innerWidth * 0.4)));
const clamp = (w) => Math.max(MIN, Math.min(maxW(), Math.round(w)));
const stored = () => { try { const v = Number(localStorage.getItem(KEY)); return v > 0 ? v : null; } catch { return null; } };
const store = (w) => { try { if (w == null) localStorage.removeItem(KEY); else localStorage.setItem(KEY, String(w)); } catch { /* storage unavailable */ } };
let width = DEF;

function paint() {
  const app = document.getElementById('app'); const h = document.getElementById('sb-handle'); if (!app || !h) return;
  const active = window.innerWidth >= WIDE && app.dataset.collapsed !== '1';
  h.hidden = !active;
  if (active) app.style.setProperty('--sidebar-w', clamp(width) + 'px'); else app.style.removeProperty('--sidebar-w');
  h.setAttribute('aria-valuenow', String(clamp(width))); h.setAttribute('aria-valuemin', String(MIN)); h.setAttribute('aria-valuemax', String(maxW()));
}
export const applySidebarW = paint;

export function initSidebarResize() {
  const h = document.getElementById('sb-handle'); if (!h) return;
  width = stored() ?? DEF;
  const set = (w, save) => { width = clamp(w); paint(); if (save) store(width === DEF ? null : width); };
  h.addEventListener('pointerdown', (e) => {
    if (e.button !== 0) return;
    e.preventDefault(); h.setPointerCapture(e.pointerId); h.dataset.drag = '1'; document.body.classList.add('sb-dragging');
  });
  h.addEventListener('pointermove', (e) => { if (h.dataset.drag) set(e.clientX - document.getElementById('app').getBoundingClientRect().left, false); });
  const end = (e) => { if (!h.dataset.drag) return; delete h.dataset.drag; document.body.classList.remove('sb-dragging'); try { h.releasePointerCapture(e.pointerId); } catch { /* already released */ } set(width, true); };
  h.addEventListener('pointerup', end); h.addEventListener('pointercancel', end);
  h.addEventListener('dblclick', () => { set(DEF, false); store(null); });
  h.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { e.preventDefault(); e.stopPropagation(); set(width + (e.key === 'ArrowRight' ? STEP : -STEP), true); }
  });
  window.addEventListener('resize', paint);
  paint();
}
