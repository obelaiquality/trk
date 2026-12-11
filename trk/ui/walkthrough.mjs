// Mouse walkthrough and screenshots over the Chrome DevTools Protocol. Node 22+, system Chrome, no packages.
// Usage: TRK_UI_TOKEN=<token> node trk/ui/walkthrough.mjs <base url, e.g. http://127.0.0.1:7399> <screenshot dir> [--no-shots | --shots-only]
// The token is the ?t= value that `trk ui` prints (or the .trk-ui-token file next to the database); it signs the browser in.
// Run it against a SYNTHETIC db (see `trk demo`): the walkthrough writes (status, priority, category, a new item).
// Checks: drag a board card Waiting -> Blocked then Undo in the toast; right-click a row -> Priority -> P1;
// drag a list row onto a sidebar category; add an item through + New; pan the board by dragging empty space (wide and stacked);
// the title field in edit mode is not clipped at 375px; the next step keeps a Shift+Enter line break and shows dates as chips
// and a dated list in view mode; the timeline tab, its field-change toggle and an event reference link. Exits 1 if a check failed.
import { spawn } from 'node:child_process';
import fs from 'node:fs'; import os from 'node:os'; import path from 'node:path';

const [base, shotDir] = process.argv.slice(2).filter((a) => !a.startsWith('--')); const shotsOnly = process.argv.includes('--shots-only'); const shots = !process.argv.includes('--no-shots');
if (!base) { console.error('usage: node trk/ui/walkthrough.mjs <base url> <screenshot dir>'); process.exit(64); }
const CHROME = process.env.CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const port = 9300 + Math.floor(Math.random() * 500);
const prof = fs.mkdtempSync(path.join(os.tmpdir(), 'trk-cdp-'));
const chrome = spawn(CHROME, ['--headless=new', `--remote-debugging-port=${port}`, `--user-data-dir=${prof}`, '--no-first-run', '--hide-scrollbars', 'about:blank'], { stdio: 'ignore' });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let ws, id = 0; const pending = new Map(); const errors = [];
async function connect() {
  for (let i = 0; i < 50; i++) {
    try { const tabs = await (await fetch(`http://127.0.0.1:${port}/json`)).json(); const t = tabs.find((x) => x.type === 'page'); if (t) { ws = new WebSocket(t.webSocketDebuggerUrl); await new Promise((r, j) => { ws.onopen = r; ws.onerror = j; }); break; } } catch { /* chrome still starting */ }
    await sleep(200);
  }
  if (!ws) throw new Error('could not reach Chrome');
  ws.onmessage = (m) => {
    const d = JSON.parse(m.data);
    if (d.id && pending.has(d.id)) { pending.get(d.id)(d); pending.delete(d.id); }
    else if (d.method === 'Runtime.exceptionThrown') errors.push(d.params.exceptionDetails.text + ' ' + (d.params.exceptionDetails.exception?.description || ''));
    else if (d.method === 'Runtime.consoleAPICalled' && d.params.type === 'error') errors.push('console.error ' + d.params.args.map((a) => a.value || a.description).join(' '));
  };
}
const cdp = (method, params = {}) => new Promise((res, rej) => { const i = ++id; pending.set(i, (d) => (d.error ? rej(new Error(method + ': ' + d.error.message)) : res(d.result))); ws.send(JSON.stringify({ id: i, method, params })); });
const ev = async (expr) => { const r = await cdp('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) throw new Error(r.exceptionDetails.text + ' ' + (r.exceptionDetails.exception?.description || '')); return r.result.value; };
const view = (w, h, mobile = false) => cdp('Emulation.setDeviceMetricsOverride', { width: w, height: h, deviceScaleFactor: 1, mobile });
let signedIn = false;
async function nav(hash, theme = 'light') {
  await cdp('Page.navigate', { url: 'about:blank' }); await sleep(100);
  if (!signedIn && process.env.TRK_UI_TOKEN) { await cdp('Page.navigate', { url: `${base}/?t=${encodeURIComponent(process.env.TRK_UI_TOKEN)}` }); await sleep(400); signedIn = true; }
  await cdp('Page.navigate', { url: `${base}/?today=2026-12-02&theme=${theme}${hash}` });
  for (let i = 0; i < 60; i++) { await sleep(150); if (await ev('!!window.__orch && window.__orch.S.loaded')) break; }
  await sleep(450);
}
const rect = (sel) => ev(`(() => { const e = document.querySelector(${JSON.stringify(sel)}); if (!e) return null; const r = e.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2, w: r.width, h: r.height }; })()`);
const need = async (sel) => { const r = await rect(sel); if (!r) throw new Error('missing element ' + sel); return r; };
const mouse = (type, x, y, button = 'left', buttons = 1, clickCount = 1) => cdp('Input.dispatchMouseEvent', { type, x, y, button, buttons: type === 'mouseReleased' ? 0 : buttons, clickCount });
async function click(x, y) { await mouse('mouseMoved', x, y, 'none', 0); await mouse('mousePressed', x, y); await mouse('mouseReleased', x, y); await sleep(120); }
async function rclick(x, y) { await mouse('mouseMoved', x, y, 'none', 0); await mouse('mousePressed', x, y, 'right', 2); await mouse('mouseReleased', x, y, 'right', 2); await sleep(200); }
async function drag(a, b) {
  await mouse('mouseMoved', a.x, a.y, 'none', 0); await mouse('mousePressed', a.x, a.y);
  for (let i = 1; i <= 12; i++) { await mouse('mouseMoved', a.x + ((b.x - a.x) * i) / 12, a.y + ((b.y - a.y) * i) / 12); await sleep(16); }
  await mouse('mouseReleased', b.x, b.y); await sleep(250);
}
const api = (p) => ev(`fetch(${JSON.stringify(p)}).then((r) => r.json())`);
const shot = async (name) => { if (!shots) return; const r = await cdp('Page.captureScreenshot', { format: 'png' }); fs.writeFileSync(path.join(shotDir, name + '.png'), Buffer.from(r.data, 'base64')); console.log('  shot', name); };
let failed = 0;
const check = (ok, msg) => { console.log((ok ? 'PASS ' : 'FAIL ') + msg); if (!ok) failed++; };
const textIn = async (s) => { await cdp('Input.insertText', { text: s }); await sleep(120); };
const enter = async () => { await cdp('Input.dispatchKeyEvent', { type: 'keyDown', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13 }); await cdp('Input.dispatchKeyEvent', { type: 'keyUp', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13 }); await sleep(400); };
const menuItem = async (label) => { const r = await ev(`(() => { const b = [...document.querySelectorAll('.menu:last-of-type .mi, .menu .mi')].filter((x) => x.textContent.trim() === ${JSON.stringify(label)}).pop(); if (!b) return null; const r = b.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; })()`); if (!r) throw new Error('missing menu item ' + label); return r; };

try {
  await connect(); await cdp('Runtime.enable'); await cdp('Page.enable'); await view(1440, 900);
  if (!shotsOnly) {
  const wsOf = async (n) => (await api('/api/ws/' + n)).workstream;

  // 1. board: drag Waiting -> Blocked, then Undo in the toast
  await nav('&mode=board#/view/all?mode=board');
  const card = await ev(`document.querySelector('.bcards[data-col="waiting"] .bcard').dataset.id`); const wid = Number(card);
  await drag(await need(`.bcard[data-id="${wid}"]`), await need('.bcol[data-drop-status="blocked"] .bch'));
  check((await wsOf(wid)).status === 'blocked', `board drag: #${wid} Waiting -> Blocked`);
  await click(...Object.values(await need('.toast [data-u="undo"]')).slice(0, 2));
  await sleep(500);
  check((await wsOf(wid)).status === 'waiting', 'toast Undo: back to Waiting');

  // 2. right-click a row -> Priority -> P1
  await nav('&mode=list#/view/all?mode=list');
  const rid = Number(await ev(`[...document.querySelectorAll('.row')].find((r) => window.__orch.S.ws.get(Number(r.dataset.id)).priority !== 'P1').dataset.id`));
  const rr = await need(`.row[data-id="${rid}"] .c-title`); await rclick(rr.x, rr.y);
  await click(...Object.values(await menuItem('Priority')).slice(0, 2)); await sleep(150);
  await click(...Object.values(await menuItem('P1')).slice(0, 2)); await sleep(500);
  check((await wsOf(rid)).priority === 'P1', `right-click Priority -> P1 on #${rid}`);

  // 3. drag a list row onto a sidebar category
  const mv = Number(await ev(`[...document.querySelectorAll('.row')].find((r) => window.__orch.S.ws.get(Number(r.dataset.id)).category !== 'Engineering').dataset.id`));
  await drag(await need(`.row[data-id="${mv}"] .c-title`), await need('.sb-item[data-drop-cat="Engineering"]'));
  check((await wsOf(mv)).category === 'Engineering', `drag #${mv} onto sidebar Engineering`);
  // a plain click still opens the panel
  const first = await need('.row .c-title'); await click(first.x, first.y); await sleep(300);
  check(await ev(`!!window.__orch.S.peek`), 'click on a row (no drag) opens the panel');
  await click(...Object.values(await need('[data-act="close"]')).slice(0, 2)); await sleep(600);

  // 4. + New -> Add item
  await click(...Object.values(await need('[data-act="newmenu"]')).slice(0, 2)); await sleep(150);
  await click(...Object.values(await menuItem('Add item')).slice(0, 2)); await sleep(200);
  await textIn('Billing'); await enter();
  await textIn('Walkthrough item'); await enter();
  const items = await api('/api/list/items');
  check(items.some((i) => i.title === 'Walkthrough item'), 'New -> Add item created the item');

  // 5. board pan: a mouse drag on empty board space scrolls the board and the column, and opens nothing
  const B = `document.querySelector('#list .board')`;
  const panState = (col) => ev(`({ x: ${B}.scrollLeft, y: ${B}.scrollTop, cy: document.querySelector('.bcards[data-col="${col}"]').scrollTop, fold: document.querySelector('.bcol[data-drop-status="${col}"]').dataset.fold, peek: window.__orch.S.peek || null, sel: String(getSelection()).length })`);
  const tallest = `[...document.querySelectorAll('.bcards')].sort((a, b) => (b.scrollHeight - b.clientHeight) - (a.scrollHeight - a.clientHeight))[0].dataset.col`;
  await view(1024, 480); await nav('&mode=board#/view/all?mode=board');
  let col = await ev(tallest); let hd = await need(`.bcol[data-drop-status="${col}"] .bch`);
  const fit = await ev(`({ wide: ${B}.scrollWidth > ${B}.clientWidth, tall: (() => { const c = document.querySelector('.bcards[data-col="${col}"]'); return c.scrollHeight > c.clientHeight; })() })`);
  await drag({ x: hd.x - hd.w / 2 + 30, y: hd.y }, { x: hd.x - hd.w / 2 - 170, y: hd.y - 200 });
  let ps = await panState(col);
  check(!fit.wide || ps.x > 0, `board pan: a drag on a column header scrolls the board across${fit.wide ? '' : ' (no overflow, skipped)'}`);
  check(!fit.tall || ps.cy > 0, `board pan: the same drag scrolls the tall "${col}" column${fit.tall ? '' : ' (no overflow, skipped)'}`);
  check(!ps.peek && ps.sel === 0, 'board pan: no card opened and no text selected');
  await nav('&mode=board#/view/all?mode=board');
  const cardAt = await need('.bcard .bc-title'); await click(cardAt.x, cardAt.y); await sleep(300);
  check(!!(await ev('window.__orch.S.peek')), 'board: a plain click on a card still opens it');
  await view(375, 700, true); await nav('&mode=board#/view/all?mode=board');
  col = await ev(`document.querySelector('.bcol').dataset.dropStatus`); hd = await need(`.bcol[data-drop-status="${col}"] .bch`);
  const fold0 = (await panState(col)).fold;
  await drag({ x: hd.x, y: hd.y }, { x: hd.x, y: hd.y - 300 });
  ps = await panState(col);
  check(ps.y > 0 && ps.fold === fold0 && !ps.peek, 'stacked board: a drag on a section header scrolls the board and does not fold the section');

  // 6. the title field in edit mode is tall enough for its text (a narrow, long panel used to shrink it to a few pixels)
  const tws = Number(await ev(`[...window.__orch.S.ws.values()].sort((a, b) => b.title.length - a.title.length)[0].id`));
  await nav(`&mode=list#/view/all?peek=${tws}`);
  await click(...Object.values(await need('#panel .ptitle')).slice(0, 2)); await sleep(200);
  const tt = await ev(`(() => { const t = document.querySelector('#panel textarea.ptitle'); return t && { h: t.offsetHeight, ch: t.clientHeight, sh: t.scrollHeight }; })()`);
  check(!!tt && tt.ch >= tt.sh && tt.h > 24, `title edit at 375px is not clipped (${JSON.stringify(tt)})`);
  await cdp('Input.dispatchKeyEvent', { type: 'keyDown', key: 'Escape', code: 'Escape', windowsVirtualKeyCode: 27 }); await cdp('Input.dispatchKeyEvent', { type: 'keyUp', key: 'Escape', code: 'Escape', windowsVirtualKeyCode: 27 }); await sleep(200);
  await view(1440, 900);

  // 7. the next step: a click on the view opens the raw text; Shift+Enter keeps a line break, Enter saves;
  //    the view then shows date chips and, with several dated clauses, a dated list newest first
  await nav(`&mode=list#/view/all?peek=${tws}`);
  const openNext = async () => { if (await ev(`!!document.querySelector('#panel .nextview')`)) { await click(...Object.values(await need('#panel .nextview')).slice(0, 2)); await sleep(250); } return ev(`document.activeElement && document.activeElement.id === 'next-input'`); };
  check(await openNext(), 'next step: a click on the view opens the editor with the focus in it');
  await ev(`document.getElementById('next-input').select()`);
  const key = async (mod) => { await cdp('Input.dispatchKeyEvent', { type: 'keyDown', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13, modifiers: mod, text: '\r', unmodifiedText: '\r' }); await cdp('Input.dispatchKeyEvent', { type: 'keyUp', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13, modifiers: mod }); await sleep(150); };
  await textIn('First line'); await key(8); await textIn('Second line'); await key(0); await sleep(500);
  check((await wsOf(tws)).next_step === 'First line\nSecond line', 'next step: Shift+Enter keeps a line break, Enter saves');
  await nav(`&mode=list#/view/all?peek=${tws}`);
  const nv = await ev(`(() => { const v = document.querySelector('#panel .nextview'); return v && { text: v.innerText, ch: v.clientHeight, sh: v.scrollHeight }; })()`);
  check(!!nv && nv.text.trim() === 'First line\nSecond line' && nv.ch >= nv.sh, 'next step: the view keeps the line break and shows all of the text');
  check(await openNext(), 'next step: the editor opens again');
  await ev(`document.getElementById('next-input').select()`);
  await textIn('30 Nov: sample kickoff.'); await key(8); await textIn('2 Dec 14:00 SAST: sample review booked'); await key(0); await sleep(500);
  const dl = await ev(`(() => { const v = document.querySelector('#panel .nextview'); if (!v) return null; return { rows: [...v.querySelectorAll('.dlist li')].map((li) => li.querySelector('.dchip').getAttribute('datetime')), title: v.querySelector('.dchip').title }; })()`);
  check(!!dl && dl.rows.join() === '2026-12-02T14:00,2026-11-30', `next step: two dated clauses show as a dated list, newest first (${JSON.stringify(dl)})`);
  check((await wsOf(tws)).next_step === '30 Nov: sample kickoff.\n2 Dec 14:00 SAST: sample review booked', 'next step: the formatting never changes the stored text');
  check(!!dl && /^Wednesday 2 December 2026, 14:00 SAST/.test(dl.title) && /ago|today/.test(dl.title), 'next step: the chip title has the full date, time and relative age');

  // 8. timeline: facts newest first with references; field changes behind the toggle; e<id> in another row's next step links here
  const post = (path, method, body) => ev(`fetch(${JSON.stringify(path)}, { method: ${JSON.stringify(method)}, headers: { 'Content-Type': 'application/json', 'X-Trk': '1' }, body: ${JSON.stringify(JSON.stringify(body))} }).then((r) => r.json())`);
  const other = Number(await ev(`[...window.__orch.S.ws.keys()].find((k) => k !== ${tws})`));
  const evNew = await post('/api/events', 'POST', { ws_id: tws, kind: 'decision', text: 'Walkthrough sample decision' });
  await post('/api/ws/' + other, 'PATCH', { next_step: `Follow up on e${evNew.id} with the sample team` });
  await nav(`&mode=list#/view/all?peek=${tws}`);
  await ev(`document.querySelector('[data-act="tab"][data-i="8"]').scrollIntoView({ block: 'nearest', inline: 'nearest' })`); await sleep(150);
  await click(...Object.values(await need('[data-act="tab"][data-i="8"]')).slice(0, 2)); await sleep(400);
  check(await ev('window.__orch.S.tab') === 8, 'timeline: a click on the Timeline tab opens it');
  const tl0 = await ev(`({ n: document.querySelectorAll('#panel .tl-e').length, first: document.querySelector('#panel .tl-e')?.dataset.ev, ref: document.querySelector('#panel .tl-e .evid')?.dataset.text, field: [...document.querySelectorAll('#panel .tl-e .sub')].some((x) => x.textContent.startsWith('field')) })`);
  check(tl0.n > 0 && Number(tl0.first) === evNew.id && tl0.ref === 'e' + evNew.id && !tl0.field, `timeline: newest event first with its reference, no field changes by default (${JSON.stringify(tl0)})`);
  if (await ev(`!!document.querySelector('[data-act="tl-fields"]')`)) {
    await click(...Object.values(await need('[data-act="tl-fields"]')).slice(0, 2)); await sleep(300);
    check(await ev(`document.querySelectorAll('#panel .tl-e').length`) > tl0.n, 'timeline: "Show field changes" adds the field changes');
    await click(...Object.values(await need('[data-act="tl-fields"]')).slice(0, 2)); await sleep(200);
  }
  await nav(`&mode=list#/view/all?peek=${other}`);
  await click(...Object.values(await need('#panel .nextview .evref')).slice(0, 2)); await sleep(800);
  const jump = await ev(`({ peek: window.__orch.S.peek, tab: window.__orch.S.tab, hl: document.querySelector('#panel .tl-e.ev-hl')?.dataset.ev, editing: window.__orch.S.nextEdit })`);
  check(jump.peek === tws && jump.tab === 8 && Number(jump.hl) === evNew.id && !jump.editing, `reference: e${evNew.id} in another row opens this row's timeline at the event (${JSON.stringify(jump)})`);

  // a question: one click answers it once, Undo opens it again
  const clickOn = async (sel) => { const r = await ev(`(() => { const e = document.querySelector(${JSON.stringify(sel)}); if (!e) return null; e.scrollIntoView({ block: 'center' }); const r = e.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; })()`); if (r) await click(r.x, r.y); return !!r; };
  const ask = (await api('/api/list/decisions')).find((x) => x.status === 'open' && x.options);
  const answers = async () => (await api(`/api/events?ws=${ask.ws_id}&limit=500`)).filter((e) => e.kind === 'decision' && e.text.startsWith('Decided: ')).length;
  const ask1 = async () => (await api('/api/list/decisions')).find((x) => x.id === ask.id);
  const a0 = await answers(); await nav(`&mode=list#/view/all?peek=${ask.ws_id}`); await sleep(300);
  const hit = await clickOn('#panel .q-btn'); await ev(`document.querySelector('#panel .q-btn')?.click()`); await sleep(700);  // twice: a double click
  const got = await ask1();
  check(hit && got.status === 'decided' && got.quote === ask.options.split(';')[0].trim() && await answers() === a0 + 1, `question: a double click on the first option answers it, once (${got.status}, ${got.quote})`);
  check(await ev(`document.querySelector('#panel .q-done')?.textContent.includes('You decided: ')`) === true, 'question: the card shows the answer');
  const un = await clickOn('#panel [data-act="answer-undo"]'); await sleep(700);
  check(un && (await ask1()).status === 'open' && !(await ask1()).quote && await ev(`!!document.querySelector('#panel .q-btn')`), 'question: Undo opens it again');

  // not clear: the button stores a note, and the page counts it
  const nc = await clickOn('#panel [data-act="unclear"]'); await textIn('what is a riser?'); if (nc) await enter(); await sleep(600);
  check((await ev(`fetch('/api/views/unclear').then((r) => (r.ok ? r.json() : []))`)).some((r) => r.ws_id === ask.ws_id && r.text === 'what is a riser?'), 'not clear: the button stores what the reader asks');
  check(await ev(`document.querySelector('.sb-item[href="#/view/unclear"] .n')?.textContent`) === '1', 'not clear: the sidebar counts it');

  // a picture that is not there says so in a box
  await ev(`fetch('/api/events', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Trk': '1' }, body: JSON.stringify({ ws_id: ${ask.ws_id}, kind: 'note', text: '![Gone](media/none.png)' }) }).then((r) => r.status)`);
  await nav(`&mode=list#/view/all?peek=${ask.ws_id}`); await ev(`document.querySelector('#panel .strip')?.scrollIntoView()`); await sleep(800);
  check(await ev(`[...document.querySelectorAll('#panel .media-missing')].some((x) => x.textContent === 'Picture not found: media/none.png')`), 'picture: a missing file shows a box with its path');

  // the full page shows the title once; the narrow sidebar names its icons
  await nav(`&mode=list#/ws/${ask.ws_id}`);
  check(await ev(`(() => { const t = window.__orch.S.ws.get(${ask.ws_id}).title; return [...document.querySelectorAll('h1, .ptitle')].filter((x) => x.textContent.trim() === t).length; })()`) === 1, 'full page: the title shows once');
  await view(1100, 800); await nav('&mode=list#/view/all');
  check(await ev(`[...document.querySelectorAll('.sb-item')].every((x) => x.title && x.getAttribute('aria-label'))`), 'narrow sidebar: each icon has a tooltip and a name');
  await view(1440, 900);

  check(errors.length === 0, 'no console errors during the walkthrough' + (errors.length ? ': ' + errors[0] : ''));

  }
  if (shots) {
    // context menu with the Priority submenu open (nothing is clicked)
    await nav('&mode=list#/view/all?mode=list');
    const t = await need('.row .c-title'); await rclick(t.x, t.y);
    await click(...Object.values(await menuItem('Priority')).slice(0, 2)); await sleep(250); await shot('context-menu-light-1440');
    // screenshots: synthetic data, 1440 light and dark, plus phone
    for (const theme of ['light', 'dark']) {
      await nav('&mode=list#/view/needs_me', theme); await shot(`needs-me-${theme}-1440`);
      await nav('&mode=list#/view/needs_me?peek=1', theme); await sleep(500); await shot(`panel-${theme}-1440`);
      await nav('&mode=board#/view/all?mode=board', theme); await shot(`board-${theme}-1440`);
    }
    await view(375, 812, true); await nav('&mode=list#/view/needs_me'); await shot('needs-me-light-375'); await view(1440, 900);
  }
} catch (e) { console.error('walkthrough error:', e.message); failed++; }
finally { try { ws?.close(); } catch { /* closed */ } chrome.kill(); await sleep(600); try { fs.rmSync(prof, { recursive: true, force: true, maxRetries: 5 }); } catch { /* temp profile, harmless */ } }
console.log(failed ? `${failed} check(s) failed` : 'mouse walkthrough passed');
process.exit(failed ? 1 : 0);
