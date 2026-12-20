// Token audit: no hex outside the token block, no transition: all, no gradient, no emoji, no backdrop blur, no row shadow. Run: node trk/ui/token-audit.mjs
import fs from 'node:fs'; import path from 'node:path';
import { fileURLToPath } from 'node:url';
const root = path.dirname(fileURLToPath(import.meta.url));
const files = ['index.html','app.css','app.js','icons.js','js/state.js','js/ui.js','js/list.js','js/panel.js','js/md.js','js/drag.js','js/sidebar.js','js/rows.js','js/roa.js','js/media.js','js/play.js','js/story.js','contrast-check.mjs'];
let bad = 0;
// Mouse-first: only Escape, Enter, Tab and the arrows inside an open popover may be read from a key event; no modifier shortcuts, no keymap, no key chips.
const ALLOWED_KEYS = new Set(['Escape', 'Enter', 'ArrowDown', 'ArrowUp', 'Tab', 'ArrowLeft', 'ArrowRight' /* only the focused sidebar resize handle, js/sidebar.js */]);
function shortcutHits(t) {
  const hits = [];
  for (const m of t.matchAll(/\b(?:e|ev|event)\.key\s*[!=]==?\s*'([^']*)'/g)) if (!ALLOWED_KEYS.has(m[1])) hits.push('key ' + m[1]);
  for (const m of t.matchAll(/\.(metaKey|ctrlKey|altKey)\b/g)) hits.push(m[1]);
  for (const m of t.matchAll(/\b(KEYMAP|LOOKUP|combo\(|showChip|openSheet|keyChips)/g)) hits.push(m[1]);
  return hits;
}
for (const f of files) {
  let t = fs.readFileSync(path.join(root, f), 'utf8');
  if (f === 'index.html') t = t.replace(/<style id="tokens">[\s\S]*?<\/style>/, '');
  if (f === 'contrast-check.mjs') { /* parses tokens, holds no colours */ }
  const hex = t.match(/#[0-9a-fA-F]{3,8}\b/g)?.filter((h) => /^#([0-9a-f]{3}|[0-9a-f]{4}|[0-9a-f]{6}|[0-9a-f]{8})$/i.test(h)) || [];
  // ignore href fragments like #/view and element ids in selectors: only flag if inside css values or svg attrs
  const hexBad = hex.filter((h) => !/^#(list|app|main|panel|tabbar|chip|toasts|layer|scrim|sidebar|listpane|theme-color|favicon|pbody|next-input|filter-input|filterbar|hints)$/.test(h));
  const flagged = [];
  for (const h of hexBad) { const i = t.indexOf(h); const ctx = t.slice(Math.max(0, i - 40), i + 12).replace(/\n/g, ' '); if (/[:=(,\s]["']?#/.test(ctx) && !/getElementById|querySelector|\$\(|href|#\/|\.hash/.test(ctx)) flagged.push(ctx); }
  const checks = {
    hex: flagged,
    transitionAll: t.match(/transition:\s*all/g) || [],
    gradient: t.match(/gradient\(/g) || [],
    backdropBlur: /css|html/.test(f) ? (t.match(/backdrop-filter|filter:\s*blur/g) || []) : [],
    emoji: t.match(/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}\u{1F000}-\u{1F2FF}]/gu) || [],
    kbdChip: (t.match(/<kbd|\bkbd\b/g) || []),
    shortcutHandler: f.endsWith('.js') ? shortcutHits(t) : [],
    rowShadow: f === 'app.css' ? (t.match(/\.row[^{]*\{[^}]*box-shadow/g) || []) : [],
  };
  for (const [k, v] of Object.entries(checks)) if (v.length) { bad++; console.log('FAIL', f, k, v.slice(0, 3)); }
}
console.log(bad ? `${bad} audit failures` : 'token audit passed: no hex outside the token block, no transition: all, no gradient, no emoji, no backdrop blur, no row shadow');
process.exit(bad ? 1 : 0);
