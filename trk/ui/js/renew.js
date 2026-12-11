// A page that stays open keeps its old files when the server restarts with newer ones. The stream names the version of
// the files on every connection; this decides what the page does when the version changes. No DOM here, so node can test it.
export const KEY = 'trk.renewed';

// busy(): true while the user types, has unsaved text, a dialog or editor is open, or a write is in flight.
// reload(): reload the page. note(on): show or hide the quiet line with its Reload button.
export function createRenew({ busy, reload, storage, note }) {
  let first = null, waiting = null;
  const seen = () => { try { return storage.getItem(KEY); } catch { return null; } };
  const mark = (v) => { try { storage.setItem(KEY, v); } catch { /* the page still reloads once: it has no other memory */ } };
  function go() {
    const v = waiting; waiting = null; note(false);
    if (v == null) return;
    mark(v); reload();
  }
  return {
    onVersion(v) {
      if (first === null) { first = v; return; }
      if (v === first) { waiting = null; note(false); return; }
      if (seen() === v) { waiting = v; note(true); return; }  // already reloaded once for this version and still old: no loop, the user decides
      waiting = v;
      if (busy()) note(true); else go();
    },
    tick() { if (waiting != null && seen() !== waiting && !busy()) go(); },
    reloadNow() { if (waiting != null) go(); },
  };
}
