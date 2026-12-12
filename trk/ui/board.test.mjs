import test from 'node:test';
import assert from 'node:assert/strict';
globalThis.location = new URL('http://127.0.0.1:1/');
globalThis.localStorage = {getItem: () => null};
const state = await import('./js/state.js');
const list = await import('./js/list.js');
test('Shared task waits keep individual reviewers visible', () => {
  const {S} = state;
  S.mode = 'list'; S.q = ''; S.group = null;
  for (let id=1; id<=4; id++) S.ws.set(id, {id, title:'Test', category:'now', status:'waiting', waiting_on:id===4?'Sam':'release (task 6)'+(id===1?', then Lee':'')});
  const groups = list.viewModel('all').groups;
  assert.equal(groups.length,2);
  assert.deepEqual(groups.map(g=>g.rows.length),[1,3]);
  assert.match(groups[1].label,/release.*6/);
  assert.equal(groups[1].rows.find(r=>r.w.id===1).remainingWait,'Lee');
  assert.equal(S.ws.get(1).waiting_on,'release (task 6), then Lee');
  S.q='Lee';
  assert.equal(list.viewModel('all').groups[0].rows[0].remainingWait,undefined);
});
test('queue position is global and held tasks follow ready ones', () => {
  const rows = [{id:1, priority:'P1',queue_rank:10},{id:2,queue_position:2},{id:3,queue_position:1}];
  assert.deepEqual(state.sortWs(rows).map(w=>w.id),[3,2,1]);
});
