import test from 'node:test';
import assert from 'node:assert/strict';
globalThis.location = new URL('http://127.0.0.1:1/');
globalThis.localStorage = {getItem: () => null};
const state = await import('./js/state.js');
test('Refresh only visible lists and the direct route', () => {
  state.applyConfig({hide:['my backlog','stale','waiting on others','drafts pending','sent no reply','parked','autopilot']});
  const views = r => state.refreshViews?.(r) ?? [...state.VIEWS.map(v=>v.id),'autopilot'];
  assert.deepEqual(views({name:'view',arg:'all'}),['needs_me','due_soon','unclear']);
  assert.ok(views({name:'view',arg:'parked'}).includes('parked'));
  assert.ok(views({name:'autopilot'}).includes('autopilot'));
  state.applyConfig({});
  assert.equal(views({name:'view',arg:'all'}).length,10);
});
