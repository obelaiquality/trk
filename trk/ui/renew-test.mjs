// Tests for js/renew.js: when a page that stays open reloads itself after the server got a newer version. Run: node trk/ui/renew-test.mjs
import assert from 'node:assert/strict';
const { createRenew } = await import('./js/renew.js');
let n = 0;
const t = (name, fn) => { fn(); n++; };
const mem = () => { const m = new Map(); return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)) }; };
function rig(over = {}) {
  const r = { busy: false, reloads: 0, note: null, storage: mem(), ...over };
  r.renew = createRenew({ busy: () => r.busy, reload: () => { r.reloads++; }, storage: r.storage, note: (on) => { r.note = on; } });
  return r;
}

t('the same version again: nothing happens', () => {
  const r = rig(); r.renew.onVersion('a'); r.renew.onVersion('a'); r.renew.tick();
  assert.equal(r.reloads, 0); assert.notEqual(r.note, true);
});
t('a new version reloads once', () => {
  const r = rig(); r.renew.onVersion('a'); r.renew.onVersion('b');
  assert.equal(r.reloads, 1); r.renew.onVersion('b'); r.renew.tick();
  assert.equal(r.reloads, 1);
});
t('no loop: a reload that brings the old files again does not reload a second time for that version', () => {
  const r = rig(); r.renew.onVersion('a'); r.renew.onVersion('b');
  const again = rig({ storage: r.storage }); again.renew.onVersion('a'); again.renew.onVersion('b');
  assert.equal(again.reloads, 0); assert.equal(again.note, true, 'it still tells the user, who can press Reload');
});
t('an open editor: no reload, the line shows, then it reloads by itself when nothing is open', () => {
  const r = rig({ busy: true }); r.renew.onVersion('a'); r.renew.onVersion('b');
  assert.equal(r.reloads, 0); assert.equal(r.note, true);
  r.renew.tick(); assert.equal(r.reloads, 0);
  r.busy = false; r.renew.tick();
  assert.equal(r.reloads, 1);
  r.renew.tick(); assert.equal(r.reloads, 1);
});
t('the Reload button reloads at once, even while busy', () => {
  const r = rig({ busy: true }); r.renew.onVersion('a'); r.renew.onVersion('b'); r.renew.reloadNow();
  assert.equal(r.reloads, 1);
});
t('a third version while waiting is the one that counts', () => {
  const r = rig({ busy: true }); r.renew.onVersion('a'); r.renew.onVersion('b'); r.renew.onVersion('c');
  r.busy = false; r.renew.tick();
  assert.equal(r.reloads, 1); assert.equal(r.storage.getItem('trk.renewed'), 'c');
});
t('a server that goes back to the first version cancels the wait', () => {
  const r = rig({ busy: true }); r.renew.onVersion('a'); r.renew.onVersion('b'); r.renew.onVersion('a');
  assert.equal(r.note, false); r.busy = false; r.renew.tick(); assert.equal(r.reloads, 0);
});
t('storage that throws does not break it', () => {
  const bad = { getItem() { throw new Error('x'); }, setItem() { throw new Error('x'); } };
  const r = rig({ storage: bad }); r.renew.onVersion('a'); r.renew.onVersion('b');
  assert.equal(r.reloads, 1);
});
console.log(`renew-test: ${n} ok`);
