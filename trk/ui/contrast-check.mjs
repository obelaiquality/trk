// Contrast check for every text/background and glyph token pair. Run: node trk/ui/contrast-check.mjs
// Reads the token block from trk/ui/index.html. Exit code 1 if any pair fails.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const html = fs.readFileSync(path.join(here, 'index.html'), 'utf8');
const style = html.match(/<style id="tokens">([\s\S]*?)<\/style>/)[1];

function block(re) {
  const m = style.match(re); if (!m) throw new Error('token block not found: ' + re);
  const out = {};
  for (const [, k, v] of m[1].matchAll(/--([a-z0-9-]+):\s*([^;]+);/g)) out[k] = v.trim();
  return out;
}
const light = block(/(?:^|\n):root\s*\{([\s\S]*?)\n\}/);
const dark = { ...light, ...block(/:root\[data-theme="dark"\]\s*\{([\s\S]*?)\n\}/) };

function parse(c) {
  c = c.trim();
  let m = c.match(/^#([0-9a-f]{6})$/i);
  if (m) return [0, 2, 4].map((i) => parseInt(m[1].slice(i, i + 2), 16)).concat(1);
  m = c.match(/^rgba?\(([^)]+)\)$/);
  if (m) { const p = m[1].split(',').map(Number); return [p[0], p[1], p[2], p[3] ?? 1]; }
  throw new Error('cannot parse colour ' + c);
}
const over = (fg, bg, a = fg[3]) => [0, 1, 2].map((i) => fg[i] * a + bg[i] * (1 - a));
const lum = ([r, g, b]) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };

let fail = 0, n = 0;
for (const [theme, T] of [['light', light], ['dark', dark]]) {
  const col = (k) => parse(T[k]);
  const surfaces = ['bg', 'surface', 'surface-2', 'selected'];
  const pairs = [];
  for (const t of ['text', 'text-2', 'text-3']) for (const s of surfaces) pairs.push([t, s, 4.5, 'text']);
  for (const t of ['accent']) for (const s of surfaces) pairs.push([t, s, 4.5, 'text']);
  for (const t of ['ok', 'warn', 'bad', 'info']) for (const s of surfaces) pairs.push([t, s, 4.5, 'text']);
  pairs.push(['accent-ink', 'accent', 4.5, 'text']);
  for (const t of ['muted', 'warn-fill', 'accent']) for (const s of ['bg', 'surface', 'selected']) pairs.push([t, s, 3, 'glyph']);
  for (const t of ['ok', 'bad', 'info', 'text-3']) for (const s of ['bg', 'surface', 'selected']) pairs.push([t, s, 3, 'glyph']);
  for (const [fg, bgk, min, kind] of pairs) {
    const bg = col(bgk); const r = ratio(col(fg), bg); n++;
    if (r < min) { fail++; console.log(`FAIL ${theme} ${kind} ${fg} on ${bgk}: ${r.toFixed(2)} < ${min}`); }
  }
  // status pills: coloured text on its own 12% tint over the surface (and over bg)
  for (const c of ['info', 'bad', 'warn', 'ok']) for (const s of ['surface', 'bg']) {
    const tint = over([...col(c).slice(0, 3)], col(s), 0.12); const r = ratio(col(c), tint); n++;
    if (r < 4.5) { fail++; console.log(`FAIL ${theme} pill ${c} on tint over ${s}: ${r.toFixed(2)} < 4.5`); }
  }
}
console.log(`${n} pairs checked, ${fail} failed`);
process.exit(fail ? 1 : 0);
