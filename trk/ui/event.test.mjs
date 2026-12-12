import test from 'node:test';
import assert from 'node:assert/strict';
globalThis.location = new URL('http://127.0.0.1:1/');
globalThis.localStorage = { getItem: () => null };
const {propsHtml} = await import('./js/panel.js');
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
