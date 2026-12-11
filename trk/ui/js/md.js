// Small, safe markdown renderer. No library, no network. Nothing from the source is ever emitted as HTML: every piece of text is
// escaped, and the only tags that appear are the ones this file writes. Links keep http, https and mailto targets only.
// Supports: headings (# to ####), paragraphs with single line breaks, **bold**, *italic*, `code`, fenced code, bullet and numbered
// lists (nested, any start number), blockquotes, horizontal rules, pipe tables, [text](url), bare http(s) URLs, and a picture or
// video alone on a line: ![caption](NAME/rel/path.png), NAME being a media folder of the tracker. A picture never has another source.
const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
const escape = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ESC[c]);
const SAFE_URL = /^(?:https?:\/\/|mailto:)[^\s<>"'`\u0000-\u001f]+$/i;
const link = (url, inner) => `<a href="${escape(url)}" target="_blank" rel="noopener noreferrer">${inner}</a>`;

// ---- inline
// Every scan below is linear in the input (hostile text arrives through connectors, and the UI re-renders it on each refresh):
// brackets and parentheses are matched in one pass each, and link text nests at most MAX_NEST deep.
const MAX_NEST = 8;
const TAIL = '.,;:!?)]';
function closers(s, a, b, ws) {  // index of the b that closes each a (or -1), in one pass; with ws, whitespace ends every open a
  const close = new Int32Array(s.length).fill(-1); const open = [];
  for (let i = 0; i < s.length; i++) {
    const c = s[i];
    if (c === a) open.push(i); else if (c === b) { if (open.length) close[open.pop()] = i; } else if (ws && open.length && /\s/.test(c)) open.length = 0;
  }
  return close;
}
// **x**: the same rule as /\*\*(?=\S)([\s\S]*?\S)\*\*/g, without its quadratic backtracking on many unclosed openers
function bold(s) {
  const n = s.length; const next = new Int32Array(n + 2).fill(-1);  // next[p]: first closing ** at or after p (non-space before it)
  for (let q = n - 2; q >= 0; q--) next[q] = s[q] === '*' && s[q + 1] === '*' && q > 0 && !/\s/.test(s[q - 1]) ? q : next[q + 1];
  let out = ''; let i = 0;
  while (i < n) {
    if (s[i] === '*' && s[i + 1] === '*' && i + 2 < n && !/\s/.test(s[i + 2])) {
      const q = i + 3 < n ? next[i + 3] : -1;
      if (q >= 0) { out += '<strong>' + s.slice(i + 2, q) + '</strong>'; i = q + 2; continue; }
    }
    out += s[i]; i++;
  }
  return out;
}
function inlineAt(raw, keep, nest) {
  const outer = !keep; keep = keep || [];
  const hold = (h) => { keep.push(h); return '\u0000' + (keep.length - 1) + '\u0000'; };
  // the outermost call drops stray NULs (so text cannot forge a placeholder); link text keeps the caller's placeholders
  let s = outer ? String(raw ?? '').replace(/\u0000/g, '') : String(raw ?? '');
  if (outer) s = s.replace(/(`+)([^`]|[^`][\s\S]*?[^`])\1(?!`)/g, (_, __, c) => hold(`<code>${escape(c.trim())}</code>`));
  // [text](url): balanced brackets in the text, balanced parentheses in the url, no spaces in the url
  const close = closers(s, '[', ']', false); const paren = closers(s, '(', ')', true);
  let out = ''; let i = 0;
  while (i < s.length) {
    if (s[i] === '[' && close[i] >= 0 && s[close[i] + 1] === '(' && paren[close[i] + 1] >= 0) {
      const j = close[i] + 1; const k = paren[j] + 1;
      {
        const text = s.slice(i + 1, j - 1); const url = s.slice(j + 1, k - 1);
        if (SAFE_URL.test(url)) { out += hold(link(url, nest < MAX_NEST ? inlineAt(text, keep, nest + 1) : escape(text))); i = k; continue; }
      }
    }
    out += s[i]; i++;
  }
  s = out.replace(/https?:\/\/[^\s<>"'`\u0000]+/gi, (u) => {
    let e = u.length; while (e > 0 && TAIL.includes(u[e - 1])) e--;
    const url = u.slice(0, e); const tail = u.slice(e);
    return SAFE_URL.test(url) ? hold(link(url, escape(url))) + tail : u;
  });
  s = s.split(/(\u0000\d+\u0000)/).map((p) => (/^\u0000\d+\u0000$/.test(p) ? p : escape(p))).join('');
  s = bold(s);
  s = s.replace(/(^|[^*\w])\*(?=[^\s*])([^*\n]*?[^\s*])\*(?![*\w])/g, '$1<em>$2</em>');
  for (let n = 0; n < 4 && s.includes('\u0000'); n++) s = s.replace(/\u0000(\d+)\u0000/g, (_, x) => keep[x]);
  return s.replace(/\u0000/g, '');
}
function inline(raw) { return inlineAt(raw, null, 0); }  // one argument: safe to pass to Array.map
export const mdInline = (text) => inline(text);

// ---- pictures and videos. The path rule is the one of trk/media.py: a path that is not valid, or a web address, is never a source.
const IMAGE = ['png', 'jpg', 'jpeg', 'webp', 'gif']; const VIDEO = ['mp4', 'webm', 'mov'];
const EMBED = '!\\[([^\\]\\n]{0,300})\\]\\(([^()\\s]{1,300})\\)';  // bounded, so every scan stays linear
const EMBED_LINE = new RegExp('^' + EMBED + '$');
const extOf = (path) => path.slice(path.lastIndexOf('.') + 1).toLowerCase();
export const isVideo = (path) => VIDEO.includes(extOf(path));
export function mediaSrc(path) {  // the only place that builds the address of a picture; null when the path is not valid
  if (typeof path !== 'string' || path.length > 300) return null;
  const [name, ...segs] = path.split('/');
  if (!segs.length || !/^[a-z0-9-]{1,30}$/.test(name) || !segs.every((x) => /^[A-Za-z0-9_][A-Za-z0-9_.,@+=~-]*$/.test(x))) return null;
  const last = segs[segs.length - 1]; const ext = extOf(last);
  return last.includes('.') && (IMAGE.includes(ext) || VIDEO.includes(ext)) ? '/api/media?path=' + encodeURIComponent(path) : null;
}
export function embeds(text) {  // [{caption, path}] of every valid embed in a text
  return [...String(text ?? '').slice(0, MAX_LEN).matchAll(new RegExp(EMBED, 'g'))].map((m) => ({ caption: m[1].trim(), path: m[2] })).filter((m) => mediaSrc(m.path));
}
// the text without its embeds; with keepCaption, the caption stands in for the picture (a log line, a property)
export const withoutEmbeds = (text, keepCaption) => String(text ?? '').replace(new RegExp(EMBED, 'g'), (all, cap, path) => (mediaSrc(path) ? (keepCaption ? cap : '') : all));
function embedLine(line) {
  const t = line.length < 1000 ? line.trim() : ''; const m = t.startsWith('![') ? t.match(EMBED_LINE) : null;
  return m && mediaSrc(m[2]) ? { caption: m[1].trim(), path: m[2] } : null;
}
// a small picture (the first frame of a video): a cover, a thumbnail
export function thumb(path, alt = '') {
  const src = mediaSrc(path); if (!src) return '';
  return isVideo(path) ? `<video src="${src}#t=0.1" preload="metadata" playsinline muted tabindex="-1" aria-label="${escape(alt)}"></video>` : `<img src="${src}" alt="${escape(alt)}" loading="lazy" draggable="false">`;
}
export function figure({ caption, path }) {
  const c = escape(caption); const src = mediaSrc(path); if (!src) return '';
  const body = isVideo(path) ? `<video src="${src}" controls preload="metadata" playsinline muted aria-label="${c}"></video>`
    : `<button type="button" class="media-open" data-act="lightbox" data-media="${escape(path)}" data-caption="${c}" aria-label="Open the picture${c ? ': ' + c : ''}"><img src="${src}" alt="${c}" loading="lazy"></button>`;
  return `<figure class="media">${body}${c ? `<figcaption>${c}</figcaption>` : ''}</figure>`;
}

// ---- blocks
const FENCE = /^\s{0,3}(`{3,}|~{3,})(?:[ \t]*[\w+-]+)?[ \t]*$/;
const HEAD = /^\s{0,3}(#{1,4})[ \t]+([\s\S]*)$/;  // the closing #s are stripped by headText (a regex for them backtracks)
const MAX_DEPTH = 16;       // blockquotes and nested lists deeper than this render as plain text
const MAX_LEN = 300000;     // md() reads at most this many characters (a draft file is at most 256 KB)
const headText = (t) => { t = t.trimEnd(); let e = t.length; while (e > 0 && t[e - 1] === '#') e--; return (e === 0 || /\s/.test(t[e - 1]) ? t.slice(0, e) : t).trimEnd(); };
const HR = /^\s{0,3}([-*_])(?:\s*\1){2,}\s*$/;
const ITEM = /^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$/;
const QUOTE = /^\s{0,3}>\s?(.*)$/;
const SEP = /^\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?$/;  // tested on a trimmed line: no two adjacent \s* to backtrack between
const indentOf = (l) => l.match(/^[ \t]*/)[0].replace(/\t/g, '    ').length;
const isBlank = (l) => !l.trim();
const itemOf = (l) => (HR.test(l) ? null : l.match(ITEM));

function cells(line) {
  let t = line.trim();
  if (t.startsWith('|')) t = t.slice(1);
  if (t.endsWith('|') && !t.endsWith('\\|')) t = t.slice(0, -1);
  const out = []; let cur = '';
  for (let i = 0; i < t.length; i++) {
    if (t[i] === '\\' && t[i + 1] === '|') { cur += '|'; i++; } else if (t[i] === '|') { out.push(cur.trim()); cur = ''; } else cur += t[i];
  }
  out.push(cur.trim());
  return out;
}
const startsTable = (lines, i) => lines[i].includes('|') && i + 1 < lines.length && lines[i + 1].includes('|') && SEP.test(lines[i + 1].trim());
const startsBlock = (lines, i) => FENCE.test(lines[i]) || HEAD.test(lines[i]) || HR.test(lines[i]) || !!itemOf(lines[i]) || QUOTE.test(lines[i]) || startsTable(lines, i) || !!embedLine(lines[i]);

// one list at indent `base`; an item indented 2 or more deeper starts a nested list inside the current item
function parseList(lines, i, base) {
  const ordered = /\d/.test(itemOf(lines[i])[2][0]);
  const start = ordered ? parseInt(itemOf(lines[i])[2], 10) : 1;
  const items = [];
  for (;;) {
    const m = i < lines.length ? itemOf(lines[i]) : null;
    if (!m) break;
    const ind = indentOf(lines[i]);
    if (ind < base || ind >= base + 2 || /\d/.test(m[2][0]) !== ordered) break;
    const item = { text: [m[3]], kids: [] };
    i++;
    for (;;) {
      let j = i; while (j < lines.length && isBlank(lines[j])) j++;
      if (j >= lines.length) { i = j; break; }
      const l = lines[j]; const li = indentOf(l); const im = itemOf(l); const gap = j > i;
      if (im && li >= base + 2) { const r = parseList(lines, j, li); item.kids.push(r.html); i = r.i; continue; }
      if (!im && !startsBlock(lines, j) && (li >= base + 2 || (!gap && li > base) || (!gap && base === 0))) { item.text.push(l.trim()); i = j + 1; continue; }
      i = j; break;
    }
    items.push(item);
  }
  const tag = ordered ? 'ol' : 'ul';
  const attr = ordered && start !== 1 ? ` start="${start}"` : '';
  return { html: `<${tag}${attr}>${items.map((it) => `<li>${it.text.map(inline).join('<br>')}${it.kids.join('')}</li>`).join('')}</${tag}>`, i };
}

function blocks(lines, depth = 0) {
  const out = []; let i = 0;
  while (i < lines.length) {
    const l = lines[i];
    if (isBlank(l)) { i++; continue; }
    let m;
    if ((m = l.match(FENCE))) {
      const ch = m[1][0]; const n = m[1].length; const body = []; i++;
      while (i < lines.length && !new RegExp('^\\s{0,3}\\' + ch + '{' + n + ',}\\s*$').test(lines[i])) { body.push(lines[i]); i++; }
      i++;
      out.push(`<pre><code>${escape(body.join('\n'))}</code></pre>`);
    } else if ((m = l.match(HEAD))) {
      const n = m[1].length; out.push(`<h${n + 2} class="mdh mdh${n}">${inline(headText(m[2]))}</h${n + 2}>`); i++;
    } else if (HR.test(l)) { out.push('<hr>'); i++; }
    else if (startsTable(lines, i)) {
      const head = cells(lines[i]);
      const al = cells(lines[i + 1]).map((c) => (/^:-+:$/.test(c) ? 'center' : /-:$/.test(c) ? 'right' : /^:/.test(c) ? 'left' : ''));
      i += 2; const rows = [];
      while (i < lines.length && !isBlank(lines[i]) && lines[i].includes('|')) { rows.push(cells(lines[i])); i++; }
      const td = (tag, c, k) => `<${tag}${al[k] ? ` style="text-align:${al[k]}"` : ''}>${inline(c)}</${tag}>`;
      out.push(`<div class="mdtable"><table><thead><tr>${head.map((c, k) => td('th', c, k)).join('')}</tr></thead><tbody>${rows.map((r) => `<tr>${head.map((_, k) => td('td', r[k] ?? '', k)).join('')}</tr>`).join('')}</tbody></table></div>`);
    } else if (QUOTE.test(l)) {
      const inner = [];
      while (i < lines.length && (QUOTE.test(lines[i]) || (!isBlank(lines[i]) && inner.length && !startsBlock(lines, i)))) { inner.push((lines[i].match(QUOTE) || [0, lines[i]])[1]); i++; }
      out.push(`<blockquote>${depth < MAX_DEPTH ? blocks(inner, depth + 1) : `<p>${inner.map(inline).join('<br>')}</p>`}</blockquote>`);
    } else if (embedLine(l)) {
      const row = [];
      for (let e; i < lines.length && (e = embedLine(lines[i])); i++) row.push(figure(e));
      out.push(row.length > 1 ? `<div class="media-row">${row.join('')}</div>` : row[0]);
    } else if (itemOf(l)) {
      const r = parseList(lines, i, indentOf(l)); out.push(r.html); i = r.i;
    } else {
      const para = [l.trim()]; i++;
      while (i < lines.length && !isBlank(lines[i]) && !startsBlock(lines, i)) { para.push(lines[i].trim()); i++; }
      out.push(`<p>${para.map(inline).join('<br>')}</p>`);
    }
  }
  return out.join('');
}

export function md(text) {
  return `<div class="md">${blocks(String(text ?? '').slice(0, MAX_LEN).replace(/\u0000/g, '').split(/\r?\n/))}</div>`;
}
