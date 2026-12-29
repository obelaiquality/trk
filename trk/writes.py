"""Two writes that many workers do: end a row and its open items together, and add text to a long field. Imported only when used.
Every change goes through cli.update_row, in the transaction of the caller."""
import sys

from trk import cli as C

OPEN = "SELECT id FROM items WHERE ws_id=? AND status IN ('open','waiting') ORDER BY id"


def ended(db, wid):
    w = db.execute('SELECT status FROM workstreams WHERE id=?', (wid,)).fetchone()
    return bool(w) and w['status'] in ('done', 'closed')


def is_parked(db, wid):
    w = db.execute('SELECT status, parked FROM workstreams WHERE id=?', (wid,)).fetchone()
    return bool(w['parked']) or w['status'] == 'parked'


def items_left(db, wid):
    """After a row ends: say how many of its items are still open, and the one command for them. An ended row leaves the lists, so nobody
    would see those items again."""
    n = len(db.execute(OPEN, (wid,)).fetchall()) if ended(db, wid) else 0
    if n:
        print(C.as_run('%d item%s still open on this row: trk done %d --items close (drops them) or trk done %d --items move=<id>' % (n, ' is' if n == 1 else 's are', wid, wid)))


def items_option(text, wid):
    """'close' -> None, 'move=7' -> 7 (the row that takes the items)."""
    if text == 'close':
        return None
    to = text[5:].lstrip('#') if text.startswith('move=') else ''
    if not C.is_id(to):
        raise C.UsageError('--items needs close or move=<workstream id>, got %r' % text)
    if int(to) == wid:
        raise C.UsageError('--items move=%s is the same row' % to)
    return int(to)


def end_items(db, wid, to, reason, actor, session):
    """Drop the open items of row wid, or move them to row `to`. -> how many"""
    if to is not None:
        if not db.execute('SELECT 1 FROM workstreams WHERE id=?', (to,)).fetchone():
            raise C.TrkError('workstream %d not found: the items stay where they are' % to)
        if ended(db, to) or is_parked(db, to):
            raise C.TrkError('workstream %d is %s: move the items to a live row' % (to, 'parked' if is_parked(db, to) else 'ended too'))
    ids = [r['id'] for r in db.execute(OPEN, (wid,)).fetchall()]
    for i in ids:
        C.update_row(db, 'items', i, {'ws_id': to} if to is not None else
                     {'status': 'dropped', 'closed_reason': reason or 'workstream %d ended' % wid}, actor, session)
    return len(ids)


def check_finish(db, wid, actor, with_items=False):
    """Check a guarded finish after its revision and before recording the result."""
    from trk import claims, mail, waits
    w = claims.ticket(db, wid)
    if not waits.visible(w) or w['status'] != 'in_progress' or w['waiting_on'] or w['waiting_reason']:
        raise C.TrkError('a guarded finish needs active work without a wait. Read trk brief %d' % wid)
    hold = waits.hold(db, wid, actor)
    if hold:
        raise C.TrkError('cannot finish #%d with an %s. Read trk brief %d' % (wid, hold, wid))
    if mail.ticket_pending(db, wid, actor):
        raise C.TrkError('unread message on #%d. Have its holder read trk inbox --full before finishing' % wid)
    if not with_items and db.execute(OPEN, (wid,)).fetchone():
        raise C.TrkError('open items on #%d. Read trk brief %d before moving or closing them' % (wid, wid))


def end_assignment(db, wid, actor, session):
    """A worker's explicit finish ends that worker's lease in the same transaction."""
    from trk import claims
    claim = claims.claim_of(db, wid)
    if claim and claim['holder'] == actor:
        C.update_row(db, 'claims', wid, {'ended_at': C.now_ts()}, actor, session, event=False)


def finish(db, wid, fields, actor, session, with_items=False, expect=None, receipt=None):
    if expect is not None:
        C.check_revision(db, wid, expect, actor)
        check_finish(db, wid, actor, with_items)
        fields = dict(fields, next_step=None)
    change = not ended(db, wid)
    if change or not with_items:
        C.update_row(db, 'workstreams', wid, fields, actor, session, receipt=receipt)
    if change:
        end_assignment(db, wid, actor, session)
    return change


def done_with_items(wid, fields, items, reason, actor, session, expect=None):
    """`trk done N --items ..`: the row and its items in one transaction, so a gate that refuses the row leaves the items alone too.
    A row that has ended already keeps its status and reason. -> True when the row itself was changed"""
    to = items_option(items, wid)
    db = C.connect()
    with C.board_change(db):
        change = finish(db, wid, fields, actor, session, with_items=True, expect=expect)
        n = end_items(db, wid, to, reason, actor, session)
    print('ok: %d item%s %s' % (n, '' if n == 1 else 's', 'dropped' if to is None else 'moved to workstream %d' % to))
    return change


def set_and_append(args):
    """The words of `trk set` -> (fields to set, {field: text to add})."""
    put, add = [], {}
    for a in args:
        k, plus, text = a.partition('+=')
        if not plus or '=' in k:
            put.append(a)
            continue
        if not text.strip():
            raise C.UsageError('%s+= needs the text to add' % k.strip())
        add.setdefault(k.strip(), []).append(text)
    return C.kv(put), {k: '\n'.join(v) for k, v in add.items()}


def append(db, table, rid, fields, add, actor, session, receipt=None):
    """Add texts to the end of fields. The old value is read here, inside the write transaction, so two workers cannot lose each other's
    text (read, then `set`, keeps only the last one)."""
    cs = C.cols(db, table)
    pk = C.TABLES_PK.get(table) or C.LOG_PK[table]
    old = db.execute('SELECT * FROM %s WHERE %s=?' % (table, pk), (rid,)).fetchone()
    if old is None:
        raise C.TrkError('%s %s not found' % (table, rid))
    new = dict(fields)
    for k, text in add.items():
        if k in fields:
            raise C.UsageError('%s= and %s+= in one command: use one of them' % (k, k))
        if k in cs and (cs[k] not in ('TEXT', '') or k in C.DATE_COLS or k in C.TS_COLS or k == 'stage' or C.enum_values(table, k)):
            raise C.UsageError('%s holds one value: use %s=, not %s+=' % (k, k, k))
        new[k] = '%s\n%s' % (old[k], text) if k in cs and old[k] else text
    own = not fields and table in ('workstreams', 'items')
    C.update_row(db, table, rid, new, actor, session, event=not own, receipt=receipt)
    if own:
        # The usual event keeps the whole old and new text (event_values). For a text that only grows, that is the sum of all its versions.
        who = '' if table == 'workstreams' else 'items %s: ' % rid
        eid = C.add_event(db, rid if table == 'workstreams' else old['ws_id'], None if table == 'workstreams' else rid,
                          actor, session, 'field', who + '; '.join('%s: (append) -> %s' % (k, C.trunc(t, 80)) for k, t in add.items()))
        if receipt:
            receipt.capture(db, eid)
