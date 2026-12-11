// Tests for ui/js/md.js. Run: node trk/ui/md-test.mjs
import { md, mdInline, mediaSrc, embeds, withoutEmbeds, thumb } from './js/md.js';
import assert from 'node:assert/strict';
let n = 0;
const t = (name, fn) => { fn(); n++; };
const has = (h, s) => assert.ok(h.includes(s), `expected ${JSON.stringify(s)} in ${h}`);
const not = (h, s) => assert.ok(!h.includes(s), `did not expect ${JSON.stringify(s)} in ${h}`);

t('headings', () => { const h = md('# A\n## B\n### C\n#### D\n##### E'); has(h, '<h3 class="mdh mdh1">A</h3>'); has(h, '<h4 class="mdh mdh2">B</h4>'); has(h, '<h6 class="mdh mdh4">D</h6>'); has(h, '<p>##### E</p>'); });
t('paragraphs and single line breaks', () => { const h = md('one\ntwo\n\nthree'); has(h, '<p>one<br>two</p>'); has(h, '<p>three</p>'); });
t('bold italic code', () => { const h = md('a **b** and *c* and `d*e*` x'); has(h, '<strong>b</strong>'); has(h, '<em>c</em>'); has(h, '<code>d*e*</code>'); not(h, '<em>e</em>'); });
t('snake_case and 2*3*4 stay plain', () => { const h = md('use my_file_name and 2*3*4'); not(h, '<em>'); });
t('fenced code', () => { const h = md('```js\n<b>x</b>\n# not a heading\n```\nafter'); has(h, '<pre><code>&lt;b&gt;x&lt;/b&gt;\n# not a heading</code></pre>'); has(h, '<p>after</p>'); });
t('bullets', () => { const h = md('- a\n- b\n* c'); has(h, '<ul><li>a</li><li>b</li><li>c</li></ul>'); });
t('numbered list from 1 and from 3', () => { has(md('1. a\n2. b'), '<ol><li>a</li><li>b</li></ol>'); has(md('3. a\n4. b'), '<ol start="3"><li>a</li><li>b</li></ol>'); });
t('nested lists', () => { const h = md('- a\n  - a1\n  - a2\n    1. deep\n- b'); has(h, '<li>a<ul><li>a1</li><li>a2<ol><li>deep</li></ol></li></ul></li><li>b</li>'); });
t('numbered with nested bullets', () => { const h = md('1. one\n   - x\n2. two'); has(h, '<ol><li>one<ul><li>x</li></ul></li><li>two</li></ol>'); });
t('list item wrapped line and list after a paragraph', () => { const h = md('intro\n- a\n  more\n- b'); has(h, '<p>intro</p>'); has(h, '<li>a<br>more</li>'); });
t('blockquote', () => { const h = md('> quoted **x**\n> more\n\nafter'); has(h, '<blockquote><p>quoted <strong>x</strong><br>more</p></blockquote>'); has(h, '<p>after</p>'); });
t('horizontal rules', () => { const h = md('a\n\n---\n\nb\n\n***'); assert.equal(h.split('<hr>').length - 1, 2); });
t('tables', () => { const h = md('| A | B |\n|---|:-:|\n| 1 | **2** |\n| 3 |'); has(h, '<th>A</th>'); has(h, '<th style="text-align:center">B</th>'); has(h, '<td style="text-align:center"><strong>2</strong></td>'); has(h, '<td>3</td><td style="text-align:center"></td>'); });
t('a pipe line without a separator is a paragraph', () => { const h = md('a | b\nc'); not(h, '<table'); });
t('links', () => { const h = md('[site](https://example.com/a?b=1&c=2) and [m](mailto:a@b.co) and https://x.org/p.'); has(h, '<a href="https://example.com/a?b=1&amp;c=2" target="_blank" rel="noopener noreferrer">site</a>'); has(h, 'href="mailto:a@b.co"'); has(h, '<a href="https://x.org/p" target="_blank" rel="noopener noreferrer">https://x.org/p</a>.'); });
t('link text with nested brackets and url with parens', () => { const h = md('[a [b] c](https://e.com/x_(y))'); has(h, '<a href="https://e.com/x_(y)"'); has(h, '>a [b] c</a>'); });
t('bold inside link text', () => { has(md('[**hi**](http://e.com)'), '><strong>hi</strong></a>'); });

// XSS
t('script tag is text', () => { const h = md('<script>alert(1)</script>'); not(h, '<script'); has(h, '&lt;script&gt;'); });
t('img onerror is text', () => { const h = md('<img src=x onerror=alert(1)>'); not(h, '<img'); has(h, '&lt;img src=x onerror=alert(1)&gt;'); });
t('javascript, data and vbscript links are not links', () => {
  for (const u of ['javascript:alert(1)', 'JavaScript:alert(1)', ' javascript:alert(1)', 'data:text/html,<script>x</script>', 'vbscript:x', 'java\tscript:alert(1)', '//evil.com', 'file:///etc/passwd', 'ftp://x.org/a']) {
    const h = md(`[x](${u})`); not(h, '<a '); not(h, 'href=');
  }
});
t('quote and tag breakouts in the url or text', () => {
  const h = md('[x](https://e.com/"onmouseover="alert(1))'); not(h, 'onmouseover="'); has(h, 'onmouseover=&quot;');  // the quote is escaped text, never an attribute
  const h2 = md('[<b>x</b>](https://e.com)'); not(h2, '<b>'); has(h2, '&lt;b&gt;x&lt;/b&gt;');
  const h3 = md('https://e.com/<script>alert(1)</script>'); not(h3, '<script');
});
t('html in headings, tables, quotes, lists, code', () => {
  const h = md('# <img src=x onerror=1>\n\n| <i>a</i> | b |\n|---|---|\n| <script> | y |\n\n> <svg onload=1>\n\n- <iframe src=x>\n\n`<u>`');
  for (const bad of ['<img', '<i>', '<script', '<svg', '<iframe', '<u>']) not(h, bad);
});
t('no inline event handlers or style injection anywhere', () => { const h = md('[a](https://e.com) **b** *c* `d`\n\n| a |\n|:-|\n| x |'); not(h, ' on'); not(h, 'javascript:'); });
t('null bytes cannot forge placeholders', () => { const h = md('a \u00000\u0000 b `c`'); not(h, '\u0000'); has(h, '<code>c</code>'); });
t('mdInline', () => { assert.equal(mdInline('a <b> **c**'), 'a &lt;b&gt; <strong>c</strong>'); });
t('empty and null', () => { assert.equal(md(''), '<div class="md"></div>'); assert.equal(md(null), '<div class="md"></div>'); });

// a real draft file shape: several drafts split by --- and "## N. Name" headings
t('multi-draft file', () => {
  const h = md('# Drafts: x (NOT SENT)\n\nContext\n- one\n  - nested\n\n---\n\n## 1. Priya (chat 1:1)\n\nHi Priya,\nline two\n1. Turn on A\n2. Create B\n\n---\n\n## 2. HR Support\n\nThanks,\nAlex');
  has(h, '<h3 class="mdh mdh1">Drafts: x (NOT SENT)</h3>'); has(h, '<h4 class="mdh mdh2">1. Priya (chat 1:1)</h4>'); has(h, '<h4 class="mdh mdh2">2. HR Support</h4>');
  assert.equal(h.split('<hr>').length - 1, 2); has(h, '<ol><li>Turn on A</li><li>Create B</li></ol>'); has(h, '<p>Hi Priya,<br>line two</p>');
});
// hostile shapes seen in mail and chat text (security review ui-4)
const noLink = (h) => { not(h, '<a '); not(h, 'href='); };
// every '<' in the output is a tag md.js wrote (text is escaped): only these tags and attributes may appear
const TAGS = new Set(['div', 'p', 'br', 'a', 'strong', 'em', 'code', 'pre', 'h3', 'h4', 'h5', 'h6', 'ul', 'ol', 'li', 'blockquote', 'hr', 'table', 'thead', 'tbody', 'tr', 'th', 'td']);
const ATTRS = new Set(['class', 'href', 'target', 'rel', 'start', 'style']);
const noTag = (h) => {
  for (const m of h.matchAll(/<\/?([^\s>\/]+)([^>]*)>/g)) {
    assert.ok(TAGS.has(m[1]), `unexpected tag <${m[1]}> in ${h}`);
    for (const a of m[2].matchAll(/([^\s=]+)="[^"]*"/g)) assert.ok(ATTRS.has(a[1]), `unexpected attribute ${a[1]} in ${h}`);
    assert.equal(m[2].replace(/\s*[^\s=]+="[^"]*"/g, '').trim(), '', `stray attribute text in ${m[0]}`);
  }
};
t('encoded, prefixed and slashless schemes are not links', () => {
  for (const u of ['&#106;avascript:alert(1)', 'javascript&colon;alert(1)', '​javascript:alert(1)', '\u0001javascript:alert(1)', 'https:javascript:alert(1)', 'jav&#x09;ascript:alert(1)']) noLink(md(`[x](${u})`));
  noLink(md('![i](javascript:alert(1))'));
});
t('raw html, comments and fence-close injection stay text', () => {
  for (const s of ['<a href=javascript:alert(1)>x</a>', '<!-- x --> y', '~~~\n</code></pre><script>alert(1)</script>\n~~~', '```\n```<img src=x onerror=1>']) noTag(md(s));
});
t('quote breakouts in urls and table cells', () => {
  for (const s of ["[x](http://a.com'onmouseover=alert(1))", '| a |\n|---|\n| [x](https://e.com/"><img src=x>) |', '[x](https://e.com/\\"onx=1)', 'https://e.com/"onmouseover="x']) {
    const h = md(s); noTag(h);
    for (const m of h.matchAll(/href="([^"]*)"/g)) assert.ok(!/['<>]/.test(m[1]), `bad href ${m[1]}`);
  }
});
t('code span inside link text keeps its text', () => { has(mdInline('[`a`](https://e.com)'), '<a href="https://e.com" target="_blank" rel="noopener noreferrer"><code>a</code></a>'); });
t('mailto with a query', () => { has(md('[m](mailto:a@b.co?subject=hi&body=x)'), 'href="mailto:a@b.co?subject=hi&amp;body=x"'); });
t('heading closing hashes', () => { has(md('# Title ##'), '>Title</h3>'); has(md('# C#'), '>C#</h3>'); has(md('## a #  '), '>a</h4>'); has(md('#\tTab'), '>Tab</h3>'); });
t('deep nesting does not overflow the stack', () => {
  const q = md('>'.repeat(10000) + ' x'); has(q, 'x'); noTag(q);
  const l = md('['.repeat(3000) + 'x' + '](https://e.com)'.repeat(3000)); has(l, 'x');
});
// pictures and videos
const MTAGS = ['figure', 'figcaption', 'button', 'img', 'video']; const MATTRS = ['type', 'data-act', 'data-media', 'data-caption', 'aria-label', 'src', 'alt', 'loading', 'preload'];
const noBadMedia = (h) => {  // as noTag, with the tags of a picture; every source is a checked path of this server
  for (const m of h.matchAll(/<\/?([^\s>\/]+)([^>]*)>/g)) {
    assert.ok(TAGS.has(m[1]) || MTAGS.includes(m[1]), `unexpected tag <${m[1]}> in ${h}`);
    for (const a of m[2].matchAll(/([^\s=]+)="[^"]*"/g)) assert.ok(ATTRS.has(a[1]) || MATTRS.includes(a[1]), `unexpected attribute ${a[1]} in ${h}`);
    assert.ok(/^(\s+(controls|playsinline|muted))*$/.test(m[2].replace(/\s*[^\s=]+="[^"]*"/g, '')), `stray attribute text in ${m[0]}`);
  }
  for (const m of h.matchAll(/src="([^"]*)"/g)) assert.match(m[1], /^\/api\/media\?path=[a-z0-9-]{1,30}(%2F[A-Za-z0-9_.~%-]+)+$/);
};
t('a picture alone on a line', () => {
  const h = md('before\n![Grey tiles](media/7/a.png)\nafter'); noBadMedia(h);
  has(h, '<p>before</p><figure class="media">'); has(h, '<img src="/api/media?path=media%2F7%2Fa.png" alt="Grey tiles" loading="lazy">'); has(h, '<figcaption>Grey tiles</figcaption></figure><p>after</p>');
  not(h, 'media-row'); not(md('![](media/a.png)'), 'figcaption');
});
t('a video', () => { const h = md('![Walk round](shots/a.MP4)'); noBadMedia(h); has(h, '<video src="/api/media?path=shots%2Fa.MP4" controls preload="metadata" playsinline muted aria-label="Walk round"></video>'); not(h, '<img'); });
t('consecutive lines form one row; a blank line ends it', () => {
  const h = md('![a](media/a.png)\n  ![b](media/b.mp4)\n\n![c](media/c.png)'); noBadMedia(h);
  assert.equal(h.split('<div class="media-row">').length - 1, 1); assert.match(h, /<\/figure><\/div><figure class="media">/); assert.equal(h.split('<figure').length - 1, 3);
});
t('a picture ends a list, a quote and a paragraph, and keeps out of code', () => {
  has(md('- a\n![x](media/a.png)'), '</ul><figure'); has(md('> a\n![x](media/a.png)'), '</blockquote><figure'); not(md('```\n![x](media/a.png)\n```'), '<img');
});
t('inline, or a web address, is never a picture', () => {
  for (const s of ['see ![x](media/a.png) here', '![x](media/a.png) ![y](media/b.png)', '- ![x](media/a.png)', '| ![x](media/a.png) | b |\n|---|---|', '# ![x](media/a.png)']) { const h = md(s); not(h, '<img'); has(h, '![x](media/a.png)'); noTag(h); }
  const h = md('![x](https://e.com/a.png)'); not(h, '<img'); has(h, 'href="https://e.com/a.png"');
  not(mdInline('![x](media/a.png)'), '<img');
});
// the list of bad paths is the one of tests/test_media.py
const BAD = ['', 'media', 'media/', '/media/a.png', 'media/../a.png', '../media/a.png', 'media/./a.png', 'media//a.png', 'media/.a.png',
  'media/a.svg', 'media/a.html', 'media/a', 'media/a.png/', 'media/png', 'Media/a.png', 'me dia/a.png', 'media/a b.png', 'media/a\\b.png',
  'media/..\\a.png', 'media/a%2e.png', 'media/a"b.png', "media/a'b.png", 'media/a<b.png', 'media/a?.png', 'media/a#.png', 'media/a:b.png',
  'javascript:alert(1)/a.png', 'http://e.com/a.png', '//e.com/a.png', 'media/a\u0000.png', 'media/a.png\n', 'media/a.png\u0000',
  'media/\u00e9.png', 'x'.repeat(31) + '/a.png', 'media/' + 'a'.repeat(400) + '.png', 'data:image/png;base64,AA/a.png', 'media/"onerror="alert(1)/a.png'];
t('a path that is not valid is text', () => {
  for (const p of BAD) { assert.equal(mediaSrc(p), null, p); assert.equal(thumb(p), ''); }
  for (const p of BAD.filter((x) => !/\u0000|\n/.test(x))) { const h = md(`![x](${p})`); not(h, '<img'); not(h, '<video'); noTag(h); }
  assert.equal(mediaSrc('media/a.png'), '/api/media?path=media%2Fa.png'); assert.equal(mediaSrc(undefined), null);
});
t('a hostile caption is text', () => {
  for (const c of ['" onerror="alert(1)', "' onerror='alert(1)", '<img src=x onerror=alert(1)>', '"><script>alert(1)</script>', '\u00000\u0000', '&quot; onload=1', '`x` **b** https://e.com']) {
    const h = md(`![${c}](media/a.png)`); noBadMedia(h); not(h, '<script'); assert.equal(h.split('<img').length - 1, 1, h);
  }
});
t('embeds and withoutEmbeds', () => {
  assert.deepEqual(embeds('a ![x](media/a.png) ![no](../a.png) ![y](m/b.mp4)'), [{ caption: 'x', path: 'media/a.png' }, { caption: 'y', path: 'm/b.mp4' }]);
  assert.equal(withoutEmbeds('a ![x](media/a.png) ![no](../a.png)'), 'a  ![no](../a.png)'); assert.equal(withoutEmbeds('![x](media/a.png)', true), 'x'); assert.deepEqual(embeds(null), []);
});
// timing: each hostile 20k-character input must render fast (they were cubic or quadratic: seconds to minutes)
const BUDGET = 100;  // ms; the linear code takes a few ms, the old code took 0.2 s to 17 s on these
const N = 20000;
for (const [name, fn] of [
  ['heading padded with spaces', () => md('# a' + ' '.repeat(N) + 'b')],
  ['run of [', () => md('['.repeat(N))],
  ['run of [ inline', () => mdInline('['.repeat(N))],
  ['[a]( repeated', () => md('[a]('.repeat(N / 4))],
  ['url then dots', () => mdInline('http://a.com' + '.'.repeat(N) + 'x')],
  ['run of >', () => md('>'.repeat(N))],
  ['unclosed bold openers', () => md('**a '.repeat(N / 4))],
  ['table separator padded with spaces', () => md('a|b\n|---' + ' '.repeat(N) + 'x|')],
  ['fence padded with spaces', () => md('```' + ' '.repeat(N) + '!')],
  ['run of ![', () => { md('!['.repeat(N / 2)); embeds('!['.repeat(N / 2)); }],
  ['![a]( repeated', () => { md('![a]('.repeat(N / 5)); embeds('![a]('.repeat(N / 5)); }],
  ['![ with a long caption', () => { md('![' + 'a'.repeat(N) + '](media/a.png)'); embeds('![' + 'a'.repeat(N) + '](media/a.png)'); }],
  ['a long path', () => { md('![a](media/' + 'a/'.repeat(N / 2) + 'a.png)'); mediaSrc('media/' + 'a.'.repeat(N / 2)); }],
  ['many pictures', () => md('![a](media/a.png)\n'.repeat(N / 20))],
  ['many lines', () => md('a\n'.repeat(N / 2))],
]) {
  t('fast: ' + name, () => { const t0 = performance.now(); fn(); const ms = performance.now() - t0; assert.ok(ms < BUDGET, `${name} took ${ms.toFixed(0)} ms`); });
}
console.log(`md-test: ${n} tests passed`);
