// Pictures on the page: the large view (a <dialog>), the box for a file that is gone, and no re-render under a playing video.
import { esc, icon } from './state.js';
import { mediaSrc, isVideo } from './md.js';

const GALLERY = '.media-row, .strip, .q-opts, .n-strip';  // left and right move through the pictures of one of these
let dlg = null, shown = [], at = 0;

function paint() {
  const { path, caption } = shown[at]; const src = mediaSrc(path); const many = shown.length > 1;
  dlg.querySelector('.lb-n').textContent = many ? `${at + 1} of ${shown.length}` : '';
  dlg.querySelector('.lb-view').innerHTML = isVideo(path) ? `<video src="${src}" controls autoplay playsinline muted aria-label="${esc(caption)}"></video>` : `<img src="${src}" alt="${esc(caption)}">`;
  dlg.querySelector('.lb-cap').textContent = caption;
  for (const b of dlg.querySelectorAll('[data-step]')) b.hidden = !many;
}
const step = (n) => { if (shown.length > 1) { at = (at + n + shown.length) % shown.length; paint(); } };
function build() {
  dlg = document.createElement('dialog'); dlg.className = 'lightbox'; dlg.setAttribute('aria-label', 'Picture');
  dlg.innerHTML = `<div class="lb-bar"><span class="lb-n num" aria-live="polite"></span><button type="button" class="ibtn" data-step="-1" aria-label="Previous picture" title="Previous">${icon('chev')}</button><button type="button" class="ibtn" data-step="1" aria-label="Next picture" title="Next">${icon('chev')}</button><button type="button" class="ibtn" data-x aria-label="Close" title="Close">${icon('close')}</button></div><div class="lb-view"></div><p class="lb-cap"></p>`;
  dlg.addEventListener('keydown', (e) => {
    e.stopPropagation();  // Esc closes the picture (the dialog does that itself), not the panel under it
    if (e.target.tagName === 'VIDEO') return;
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { e.preventDefault(); step(e.key === 'ArrowRight' ? 1 : -1); }
  });
  dlg.addEventListener('click', (e) => {
    e.stopPropagation();
    const b = e.target.closest('[data-step]');
    if (b) step(Number(b.dataset.step)); else if (e.target.closest('[data-x]') || !e.target.closest('img, video, .lb-cap, .lb-bar, .media-missing')) dlg.close();
  });
  dlg.addEventListener('close', () => {
    dlg.querySelector('.lb-view').replaceChildren();  // stops a video
    // the panel may have been drawn again meanwhile: focus goes back to the same picture in it
    const open = [...document.querySelectorAll('[data-media]')]; (open.includes(dlg._from) ? dlg._from : open.find((x) => x.dataset.media === dlg._path))?.focus();
  });
  document.body.appendChild(dlg);
}
export function openPicture(el) {
  const all = el.closest(GALLERY) ? [...el.closest(GALLERY).querySelectorAll('[data-media]')] : [el];
  shown = all.map((x) => ({ path: x.dataset.media, caption: x.dataset.caption || '' })).filter((x) => mediaSrc(x.path));
  at = Math.max(0, all.indexOf(el)); if (!shown.length) return;
  if (!dlg) build();
  dlg._from = el; dlg._path = el.dataset.media; paint(); dlg.showModal(); dlg.querySelector('[data-x]').focus();
}
// a file that is gone (or a video that this browser cannot play) says so in a small box
function missing(e) {
  const t = e.target; const src = t && t.getAttribute && /^(IMG|VIDEO)$/.test(t.tagName) ? t.getAttribute('src') || '' : '';
  if (!src.startsWith('/api/media?path=')) return;
  const cover = t.closest('.c-cover, .bc-cover, .n-cover'); if (cover) { cover.remove(); return; }  // a card without its picture is a plain card
  const box = document.createElement('span'); box.className = 'media-missing';
  box.textContent = `${t.tagName === 'VIDEO' ? 'Video' : 'Picture'} not found: ${decodeURIComponent(src.slice(16).split('#')[0])}`; box.title = box.textContent;
  (t.closest('.media-open') || t).replaceWith(box);
}
export const playing = (root) => [...root.querySelectorAll('video')].some((v) => !v.paused && !v.ended);
export function initMedia(onPause) {
  document.addEventListener('error', missing, true);
  for (const k of ['pause', 'ended']) document.addEventListener(k, onPause, true);
}
