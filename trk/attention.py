"""A ticket message can hold work independently of the reader's inbox position."""
from contextlib import closing
import re

from trk import claims, cli as C, mail, waits, who as W

MARK = 'Review message '
REF = re.compile(r'e[1-9][0-9]{0,18}')
# Join by event ID first, then check the exact marker. Recovery uses the same holds before it limits the page.
HOLDS_SQL = f"""
SELECT d.ws_id, d.id AS dependency, e.id AS message, e.actor
FROM dependencies d JOIN events e ON e.id=CAST(substr(d.blocked_by_text,{len(MARK) + 2}) AS INTEGER)
WHERE d.blocked_by_text='{MARK}e'||e.id AND d.ws_id=e.ws_id AND e.kind='tell' AND e.item_id IS NULL
 AND d.item_id IS NULL AND d.blocked_by_ws IS NULL AND d.blocked_by_person IS NULL
 AND coalesce(d.resolved_on,'')=''"""


def protect(old, fields):
    """Generic writes cannot issue, move, rename, clear or reopen a message hold."""
    for text in (old['blocked_by_text'] if old is not None else None, fields.get('blocked_by_text')):
        text = C.safe(text).strip()
        if text.startswith(MARK) and REF.fullmatch(text[len(MARK):]):
            raise C.TrkError('use trk pause or trk resolve for a message hold')


def pending(db, wid, limit=None):
    rows = db.execute("SELECT message FROM (" + HOLDS_SQL + ") WHERE ws_id=? ORDER BY message LIMIT ?",
                      (wid, -1 if limit is None else limit))
    return [row[0] for row in rows]


def fetch(ids, run=None):
    cmd = run + ' inbox' if run else C.as_run('trk inbox')
    return cmd + ' ' + ' '.join(map(C.event_ref, ids)) if ids else None


def _resolve(db, wid, ref, actor, reason):
    hold = db.execute("SELECT dependency, actor FROM (" + HOLDS_SQL + ") WHERE ws_id=? AND message=?",
                      (wid, ref[1:])).fetchone()
    if not hold:
        raise C.TrkError('no open message hold for %s on #%d' % (ref, wid))
    lease = claims.claim_of(db, wid)
    if actor != hold['actor'] and not (lease and lease['live'] and lease['holder'] == actor):
        raise C.TrkError('only the sender or current holder can resolve this message')
    C.update_row(db, 'dependencies', hold['dependency'], {'resolved_on': C.today()}, actor, event=False, attention=True)
    return C.add_event(db, wid, None, actor, C.default_session(), 'message_resolved', 'Resolved %s. %s' % (ref, reason))


def _change(args, resolving):
    pos, opts = C.parse(args, vals=('as', 'if-event'))
    command = 'resolve' if resolving else 'pause'
    if (len(pos) != (3 if resolving else 2) or not waits.number(pos[0]) or 'if-event' not in opts
            or resolving and not REF.fullmatch(pos[1])):
        raise C.UsageError('usage: trk %s N %s"reason" --if-event eID [--as NAME]' %
                           (command, 'eMESSAGE ' if resolving else ''))
    actor = W.known(opts.get('as'), command)
    expected, _ = C.report_revision('workstreams', opts)
    wid, text = int(pos[0]), pos[-1]
    if not text or len(text) > mail.MAX or not text.isprintable() or W.harmless(text) != text:
        raise C.UsageError('supply a reason on one visible line of 1 to %d characters' % mail.MAX)
    with closing(C.connect()) as db, C.Tx(db):
        if not waits.visible(claims.ticket(db, wid)):
            raise C.TrkError('this ticket is not available for review')
        # A second worker can flag a problem without borrowing the holder's identity.
        if C.row_revision(db, wid) != expected:
            raise C.TrkError('#%d changed since %s. Read trk brief %d again' % (wid, expected, wid))
        if resolving:
            eid = _resolve(db, wid, pos[1], actor, text)
        else:
            eid = C.add_event(db, wid, None, actor, C.default_session(), 'tell', text)
            C.create_row(db, 'dependencies', dict(ws_id=wid, type='other', since=C.today(),
                         blocked_by_text=MARK + C.event_ref(eid)), actor, event=False, attention=True)
    print('ok %s on #%d' % (C.event_ref(eid), wid))


def cmd_pause(args):
    _change(args, False)


def cmd_resolve(args):
    _change(args, True)
