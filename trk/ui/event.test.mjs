import test from 'node:test';
import assert from 'node:assert/strict';
globalThis.location = new URL('http://127.0.0.1:1/');
globalThis.localStorage = { getItem: () => null };
const {propsHtml, wsPageHtml} = await import('./js/panel.js');
const {renderBody} = await import('./js/list.js');
const {S, esc} = await import('./js/state.js');
const panel = (kind,text) => propsHtml({status:'waiting'}, {events:[{kind,text,ts:'2026-01-01T10:00:00Z'}]},true);
test('a bulk change has a short label and expandable original', () => {
  const h = panel('status','status: in_progress -> waiting; next_step: a -> b; last_activity: x -> x');
  assert.match(h, /<summary>[^<]*Waiting[^<]*<\/summary>/);
  assert.match(h, /<details/);
  assert.match(h, /next_step/);
  assert.doesNotMatch(h.split('<summary>')[1].split('</summary>')[0], /last_activity|next_step|->/);
});
test('notes are escaped and long text remains available', () => {
  assert.doesNotMatch(panel('note','<img onerror=x>'), /<img onerror/);
  assert.match(panel('note','word '.repeat(70)+'finish'), /<details[^]*finish/);
  assert.match(panel('field','next_step: a -> b'), /Changed next step/);
});

test('overview offers a local conversation lookup only for current visible metadata', () => {
  const w = {id:17, title:'Example', status:'done'};
  const d = {workstream:w, events:[]};
  S.ws.set(w.id, w); S.tab = 1; S.details.set(w.id, d);
  const page = () => wsPageHtml(w.id);
  assert.doesNotMatch(page(), /Conversation history|trk trace/);
  const rows = ['receipt','citation','legacy','receipt','receipt'].map((basis, i) =>
    ({basis, provider:'local', event:String(72+i), first:'4', last:'9', session:'hidden-key'}));
  d.traces = {count:7, rows};
  const guard = 'ab34'.repeat(16);
  d.trace_context = guard;
  const html = page();
  assert.match(html, /<details[^>]*><summary>Conversation history[^<]*5 of 7/);
  for (const r of rows) assert.ok(html.includes('local · e' + r.event + ' · messages 4–9 · ' + r.basis));
  const command = 'trk trace 17 --json --if-board ' + guard;
  assert.ok(html.includes('data-selectable>' + command + '</code>'));
  assert.ok(html.includes('data-act="copy" data-text="' + command + '"'));
  assert.doesNotMatch(html, /hidden-key/);
  for (const unsafe of [undefined, [guard], guard.toUpperCase(), guard + '\n', guard + '";echo injection']) {
    d.trace_context = unsafe;
    assert.doesNotMatch(page(), /trk trace|echo injection/);
  }
  d.trace_context = guard;
  rows[0].provider = '<img onerror=x>';
  assert.doesNotMatch(page(), /<img onerror/);
  S.ws.set(w.id, {...w, comms_rules:'restricted'});
  assert.doesNotMatch(page(), /Conversation history|trk trace/);
});

// Exercise the actual fixed-height log and both places where the ticket displays the event.
function views(kind, text) {
  const row = {id:72, ws_id:5, ts:'2026-01-01T10:00:00Z', kind, text};
  S.ws.set(5, {id:5, title:'Example', status:'waiting'});
  S.tl.set(5, [row]); S.tab = 8; S.details.set(5, {events:[row]});
  const [history, latest] = wsPageHtml(5).split('<aside');
  const win = {style:{}};
  const list = {_mode:'log', scrollTop:0, clientHeight:320, querySelector: () => win};
  S.route = {name:'log'}; S.events = {loaded:true, rows:[row]};
  globalThis.document = {querySelector: () => list};
  try { renderBody(); } finally { delete globalThis.document; }
  return {history, latest, log:win.innerHTML};
}

function check(kind, payload, expected) {
  const text = JSON.stringify(payload);
  const {history, latest, log} = views(kind, text);
  for (const h of [history, latest]) {
    const summary = h.match(/<details[^>]*><summary>([^<]+)<\/summary>/)?.[1];
    assert.ok(summary && summary.length <= 120);
    assert.match(summary, expected);
    assert.doesNotMatch(summary, /[{}]|stamp/);
    assert.ok(h.includes(esc(text)), 'the original is available in full');
    assert.doesNotMatch(h, /<img|<script|href="https:/);
  }
  assert.match(log, expected);
  assert.match(latest, /data-act="evref" data-ev="72"/);
  assert.match(history, /data-act="copy" data-text="e72"/);
  assert.match(log, /data-act="evref" data-ev="72"/);
  assert.doesNotMatch(log, /[{}]|<img|<script|href="https:/);
}

test('lesson proof stays plain text in every view', () => {
  for (const outcome of ['applied', 'contradicted', 'unclear']) {
    check('lesson', {fact:12, outcome, proof:'<img> [trial](https://example.test)'}, new RegExp(outcome + '.*f12.*&lt;img&gt;', 'i'));
  }
});

test('a wait names the source, artifact, revision and next action', () => {
  const plan = {source:9, key:'build 4', ref:'abc123', stamp:'a'.repeat(64)};
  check('wait_for', {...plan, then:'playtest', on:'Lee'}, /#9.*build 4.*abc123.*playtest.*Lee/i);
  check('wait_for', {...plan, then:'decision', on:'Lee'}, /#9.*build 4.*abc123.*decision.*Lee/i);
  check('wait_for', {...plan, then:'ready', on:null}, /#9.*build 4.*abc123.*ready/i);
});

test('a long receipt keeps every revision and the last word of proof', () => {
  const refs = Array.from({length:500}, (_,i) => 'rev-' + i);
  check('delivery', {key:'build 4', refs, proof:'Verified ' + 'on device '.repeat(60) + 'finish'}, /Delivered build 4.*500 revisions.*Verified/);
  check('delivery', {key:'build 4', refs:['abc123'], proof:'Trial 7'}, /Delivered build 4.*abc123.*Trial 7/);
});

test('a receipt can omit revision information', () => {
  check('delivery', {key:'build 4', refs:[], proof:'Trial 7'}, /Delivered build 4.*no revisions listed.*Trial 7/);
});

test('a temporary highlight cannot replace a timeline with an open receipt (P1579)', () => {
  const receipt = JSON.stringify({key:'build 4', refs:['rev-41'], proof:'Trial 7'});
  // Both the panel and the full page replace their DOM when the generated markup changes.
  const history = () => views('delivery', receipt).history;
  const before = history();
  S.tlHl = {id:72, until:Date.now()+2400};
  try { assert.equal(history(), before); }
  finally { S.tlHl = null; }
  assert.equal(history(), before);
});

test('broken records stay inert and a JSON note stays a note', () => {
  for (const text of ['<img>', 'null', '{"refs":4}']) {
    const {history, latest, log} = views('delivery', text);
    for (const h of [history, latest, log]) assert.match(h, /Unreadable delivery/);
  }
  assert.doesNotMatch(panel('note', '{"fact":12,"outcome":"applied","proof":"done"}'), /Applied f12/);
});
