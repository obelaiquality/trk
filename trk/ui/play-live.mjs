// Live refresh keeps the words a person is typing on a playtest card. Needs Chrome, like walkthrough.mjs. Node 22+.
// Usage: TRK_UI_TOKEN=<token> node trk/ui/play-live.mjs <base url> <card id>   (run it against a SYNTHETIC board: `trk demo`, then a ready card)
// Checks: type half a sentence in the open question, let another write reach the board (the stream fires a refresh),
// then the field still holds the text and has the focus, the same question is open, and a blur saves the words.
import { spawn } from 'node:child_process';
import fs from 'node:fs'; import os from 'node:os'; import path from 'node:path';
const [base, cardId] = process.argv.slice(2);
if (!base || !cardId) { console.error('usage: node trk/ui/play-live.mjs <base url> <card id>'); process.exit(64); }
const CHROME = process.env.CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const port = 9300 + Math.floor(Math.random() * 500); const prof = fs.mkdtempSync(path.join(os.tmpdir(), 'trk-cdp-'));
const chrome = spawn(CHROME, ['--headless=new', `--remote-debugging-port=${port}`, `--user-data-dir=${prof}`, '--no-first-run', 'about:blank'], { stdio: 'ignore' });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms)); let ws, id = 0; const pending = new Map();
for (let i = 0; i < 50 && !ws; i++) { try { const t = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find((x) => x.type === 'page'); if (t) { ws = new WebSocket(t.webSocketDebuggerUrl); await new Promise((r, j) => { ws.onopen = r; ws.onerror = j; }); } } catch { /* starting */ } await sleep(200); }
ws.onmessage = (m) => { const d = JSON.parse(m.data); if (d.id && pending.has(d.id)) { pending.get(d.id)(d); pending.delete(d.id); } };
const cdp = (method, params = {}) => new Promise((res, rej) => { const i = ++id; pending.set(i, (d) => (d.error ? rej(new Error(method + ': ' + d.error.message)) : res(d.result))); ws.send(JSON.stringify({ id: i, method, params })); });
const ev = async (e) => (await cdp('Runtime.evaluate', { expression: e, awaitPromise: true, returnByValue: true })).result.value;
let failed = 0; const check = (ok, msg) => { console.log((ok ? 'PASS ' : 'FAIL ') + msg); if (!ok) failed++; };
try {
  await cdp('Page.enable'); await cdp('Runtime.enable'); await cdp('Emulation.setDeviceMetricsOverride', { width: 1200, height: 900, deviceScaleFactor: 1, mobile: false });
  await cdp('Page.navigate', { url: `${base}/?t=${encodeURIComponent(process.env.TRK_UI_TOKEN)}` }); await sleep(500);
  await cdp('Page.navigate', { url: `${base}/#/play/${cardId}` });
  for (let i = 0; i < 60 && !(await ev('!!document.querySelector("textarea[data-play-words]")')); i++) await sleep(150);
  const qid = await ev('document.querySelector("textarea[data-play-words]").dataset.q');
  await ev('document.querySelector(".pc-opt").click()'); await sleep(600);  // the first option saves at once
  await ev('document.querySelector("textarea[data-play-words]").focus()');
  await cdp('Input.insertText', { text: 'half a sent' }); await sleep(200);
  await ev(`fetch('/api/events',{method:'POST',headers:{'Content-Type':'application/json','X-Trk':'1'},body:JSON.stringify({ws_id:1,text:'another write',kind:'note'})}).then((r)=>r.status)`);
  await sleep(3000);  // the stream announces the change; the page refreshes
  check(await ev('document.querySelector("textarea[data-play-words]")?.value') === 'half a sent', 'the typed words are still in the field after a refresh');
  check(await ev('document.activeElement && document.activeElement.matches("textarea[data-play-words]")'), 'the field still has the focus');
  check(await ev('document.querySelector(".pc-q.is-open textarea")?.dataset.q') === qid, 'the same question is still open');
  await ev('document.activeElement.blur()'); await sleep(800);
  const saved = await ev(`fetch('/api/play/${Number(cardId)}').then((r)=>r.json()).then((c)=>c.questions.find((q)=>q.id===${Number(qid)}).answers[0].words)`);
  check(saved === 'half a sent', 'a blur saves the words (saved: ' + JSON.stringify(saved) + ')');
} catch (e) { console.log('FAIL ' + e.message); failed++; }
chrome.kill(); process.exit(failed ? 1 : 0);
