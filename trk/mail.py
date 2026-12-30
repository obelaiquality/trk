"""Messages between agents (docs/AGENT-BOARD.md). Imported only by the commands that need it.

A message is an event of kind `tell`: on a ticket, or with no ticket and `@NAME: ` before the text. The kind is not in ENUMS, so only
`trk tell` writes one. What is new for a reader goes by event ids and never by time: the ids follow the order of the writes, and a
clock does not. A reader has separate positions for direct mail, addressed reports and the full report list. A ticket has its own place (claims.mail_seen),
so that mail which no holder has read goes to the next holder.
"""
from contextlib import closing
import os

from trk import cli as C
from trk import who as W
from trk import handback as H
from trk.claims import claim_of

MAX = 4000
SHORT = 140  # characters of a message on its line
PAGE = 50    # messages of one look; the next look goes on after them
PREVIEW = 3  # pending messages in a worker brief
USAGE = ('usage: trk tell N|@NAME "text" [--as NAME] | trk inbox [--as NAME] [--peek [--recent]] [--full] [--json] | '
         'trk inbox ID [ID ...] | trk inbox --finished N --full --as NAME [--peek] [--json] | trk inbox --as NAME --ack RECEIPT [--json]')
STALE = 'inbox page changed or already acknowledged. Compare saved event IDs with a fresh trk inbox --as NAME --peek --json'


def cmd_tell(args):
    pos, opts = C.parse(args, vals=('as',))
    if len(pos) != 2 or not (pos[0][:1] == '@' or C.is_id(pos[0])):
        raise C.UsageError(USAGE)
    who, text = W.whoami(opts.get('as'))[0], W.harmless(pos[1])
    if not text or len(text) > MAX:
        raise C.UsageError('a message has 1 to %d characters, not %d: put a long text in a file and name the file' % (MAX, len(text)))
    name = W.checked(pos[0][1:], 'the name after @') if pos[0][:1] == '@' else None
    db = C.connect()
    with C.Tx(db):
        if name:
            eid = C.add_event(db, None, None, who, C.default_session(), 'tell', '@%s: %s' % (name, text))
            known = db.execute('SELECT 1 FROM cursors WHERE name=? UNION ALL SELECT 1 FROM claims WHERE holder=? LIMIT 1', (name, name)).fetchone()
            to, more = '@' + name, '' if known else ' (nobody of that name has read mail or held a ticket yet)'
        else:
            n = int(pos[0])
            ticket = db.execute('SELECT status FROM workstreams WHERE id=?', (n,)).fetchone()
            if not ticket:
                raise C.TrkError('workstream %d not found' % n)
            if ticket['status'] in ('done', 'closed'):
                raise C.TrkError('#%d is %s and cannot be claimed. Use trk tell @NAME instead' % (n, ticket['status']))
            eid, claim = C.add_event(db, n, None, who, C.default_session(), 'tell', text), claim_of(db, n)
            to = '#%d' % n
            if not claim or (not claim['live'] and C.config().get('claim_renewal') == 'ticket'):
                more = ' (nobody holds it: the next holder gets it)'
            elif claim['holder'] == who:
                more = ' (you hold it, so only a later holder gets this. To reach somebody now: trk tell @NAME "..")'
            elif claim['live']:
                more = ', held by %s' % claim['holder']
            else:
                more = ' (the lease of %s ended %s: %s or the next holder gets it)' % (claim['holder'], C.timeline_when(claim['until']), claim['holder'])
    db.close()
    print('ok %s to %s%s' % (C.event_ref(eid), to, more))


def new_for(db, who, *, brief_for=None, recent_limit=None, now=None):
    """Oldest page plus one, or a read-only preview. Only the previews can filter and reorder pending mail."""
    to = '@%s: ' % who
    # A ticket's cursor belongs to its next holder after expiry. Direct mail stays with the named worker.
    live_at = (now or C.now_ts()) if C.config().get('claim_renewal') == 'ticket' else None
    # An address is a whole line. LIKE would also give a hand-back to a name that differs only in case.
    pending = (
        "SELECT e.*, w.title FROM events e LEFT JOIN workstreams w ON w.id=e.ws_id WHERE e.kind='tell' AND e.ws_id IS NULL "
        " AND e.id>? AND substr(e.text,1,?)=? "
        "UNION ALL SELECT e.*, w.title FROM claims c JOIN events e ON e.ws_id=c.ws_id JOIN workstreams w ON w.id=e.ws_id "
        " WHERE c.holder=? AND c.ended_at IS NULL AND e.kind='tell' AND e.id>c.mail_seen AND e.actor<>? "
        " AND (? IS NULL OR c.until>?) "
        "UNION ALL " + H.SELECT + " AND e.id>? AND " + H.ADDRESSED)
    params = (H.seen(db, who, 'mail'), len(to), to, who, who, live_at, live_at,
              max(H.seen(db, who, 'handbacks'), H.seen(db, who, 'addressed'))) + H.address(who)
    if brief_for is None and recent_limit is None:
        return db.execute(pending + ' ORDER BY id LIMIT ?', params + (PAGE + 1,)).fetchall()
    # Filter and rank before the limit. A long backlog on other tickets must not hide this ticket's mail.
    order = 'p.id DESC'
    if brief_for is not None:
        order = 'p.ws_id IS ? DESC, ' + order
        params += (brief_for,)
        recent_limit = PREVIEW + 1
    return db.execute("SELECT p.* FROM (" + pending + ") p LEFT JOIN workstreams w ON w.id=p.ws_id "
                      "WHERE p.ws_id IS NULL OR (NOT " + C.HIDDEN_SQL + " AND " + C.SHARE_SQL + ") "
                      "ORDER BY " + order + " LIMIT ?", params + (recent_limit,)).fetchall()


def page(rows):
    """Keep the extra row out of both the displayed page and its acknowledgment."""
    return rows[:PAGE], len(rows) > PAGE


def positions(db, rows):
    """Last visible event per destination, with the ticket revisions from this same snapshot."""
    boxes, tickets = {}, {}
    for r in rows:
        if r['kind'] == 'handback':
            boxes['addressed'] = r['id']
        elif r['ws_id'] is None:
            boxes['mail'] = r['id']
        else:
            tickets[r['ws_id']] = r['id']
    return boxes, {n: (last, C.row_revision(db, n)) for n, last in tickets.items()}


def mark(db, who, boxes, tickets, *, strict=False):
    for box, last in boxes.items():
        if box != 'addressed' or last > H.seen(db, who, 'handbacks'):
            H.move_to(db, who, box, last)
    for n, (last, revision) in tickets.items():
        claim = claim_of(db, n)
        # Even the same name can now refer to a replacement. Redeliver on uncertainty.
        if (claim and claim['holder'] == who and claim['mail_seen'] < last
                and (claim['live'] or (not strict and C.config()['claim_renewal'] != 'ticket'))
                and C.row_revision(db, n) == revision):
            C.update_row(db, 'claims', n, {'mail_seen': last}, who, event=False)
        elif strict:
            raise C.TrkError(STALE)


def page_receipt(db, who, rows, tickets):
    """A comparison key for the oldest prefix of this inbox. No message text leaves in the key."""
    import hashlib
    from trk import claims
    if not rows:
        return None
    grants = [(n, revision, claims.claim_event(db, n, who)) for n, (_, revision) in tickets.items()]
    if any(grant is None for _, _, grant in grants):
        return None
    path = next((r[2] for r in db.execute('PRAGMA database_list') if r[1] == 'main'), '')
    try:
        board = os.stat(path)
        if not board.st_ino or not os.path.samestat(board, os.stat(C.db_path())):
            return None
    except OSError:
        return None
    data = (path, board.st_dev, board.st_ino, who, grants, [tuple(row) for row in rows])
    return 'p1.%d.%s' % (len(rows), hashlib.sha256(C.json.dumps(data).encode('ascii')).hexdigest())


def acknowledge(name, token, as_json):
    """The client already saved this page. Recheck the entire prefix before moving any cursor."""
    import re
    who = W.checked(name, '--as')
    part = re.fullmatch(r'p1\.([1-9][0-9]?)\.[0-9a-f]{64}', token)
    if not part or int(part[1]) > PAGE:
        raise C.UsageError('use the receipt from trk inbox --as NAME --peek --json')
    with closing(C.connect()) as db, C.Tx(db):
        rows = new_for(db, who)[:int(part[1])]
        boxes, tickets = positions(db, rows)
        if page_receipt(db, who, rows, tickets) != token:
            raise C.TrkError(STALE)
        mark(db, who, boxes, tickets, strict=True)
    refs = [C.event_ref(row['id']) for row in rows]
    if as_json:
        return C.jprint({'for': who, 'acknowledged': refs})
    print('acknowledged ' + ' '.join(refs))


def body(e):
    return e['text'].split(': ', 1)[1] if e['kind'] == 'tell' and e['ws_id'] is None else e['text']


def preview(db, who, wid, run):
    """Read-only. Fetch by id because the first inbox page may not include the selected messages."""
    rows = new_for(db, who, brief_for=wid)
    if not rows:
        return None
    messages = []
    for e in rows[:PREVIEW]:
        if e['kind'] == 'handback':
            f = H.read_text(e['text'])
            text = 'red: %s, lead: %s' % (W.line(f['red'], 50), W.line(f['lead'], 76))
        else:
            text = W.line(body(e), SHORT)
        messages.append({'id': e['id'], 'ref': C.event_ref(e['id']), 'kind': e['kind'], 'ws_id': e['ws_id'],
                         'from': W.line(e['actor'], 60), 'preview': text})
    inbox = '%s inbox --as %s' % (run, who)
    return {'for': who, 'read_only': True, 'more': len(rows) > PREVIEW, 'mail': messages,
            'fetch': '%s inbox %s' % (run, ' '.join(e['ref'] for e in messages)),
            'peek': inbox + ' --peek --full', 'advance': inbox + ' --full'}


def print_row(e, full):
    """-> was the text cut?"""
    if e['kind'] == 'handback' and not full:
        print(H.short(e) + '  (hand-back)')
        return True
    text = W.harmless(body(e))
    head = '%s  %s  %s%s' % (C.event_ref(e['id']), C.timeline_when(e['ts']), W.line(e['actor'], 60),
                             ' to #%d %s' % (e['ws_id'], W.line(e['title'], 40)) if e['ws_id'] else '')
    if full:
        print('%s\n  | %s' % (head, text.replace('\n', '\n  | ')))
        return False
    print('%s: "%s"' % (head, W.line(text, SHORT)))
    return len(' '.join(text.split())) > SHORT


def ticket_pending(db, n, who, *, finished=False, limit=1):
    """The holder's position is shared. A reviewer of a finished source can only speak for themselves."""
    reviewed = H.seen(db, who, 'finished:%d' % n) if finished else 0
    return db.execute(
        "SELECT e.*, w.title FROM events e JOIN workstreams w ON w.id=e.ws_id "
        "WHERE e.kind='tell' AND e.ws_id=? AND e.actor<>? "
        "AND e.id>max(?, COALESCE((SELECT mail_seen FROM claims WHERE ws_id=?),0)) ORDER BY e.id LIMIT ?",
        (n, who, reviewed, n, limit)).fetchall()


def finished_inbox(opts, ids):
    """Review mail left on an unclaimable ticket. No claim changes and no other mailbox moves."""
    from trk import waits
    if ids or not waits.number(opts['finished']) or not opts.get('full'):
        raise C.UsageError(USAGE)
    n = int(opts['finished'])
    who = W.known(opts.get('as'), 'inbox --finished')
    box = 'finished:%d' % n
    with closing(C.connect(readonly=bool(opts.get('peek')))) as db:
        db.execute('BEGIN')
        if waits.source_row(db, n)['status'] != 'done':
            raise C.TrkError('use the ordinary holder inbox for an active ticket')
        rows, more = page(ticket_pending(db, n, who, finished=True, limit=PAGE + 1))
        db.rollback()
        if not rows or opts.get('peek'):
            return show(rows, who, ids, opts, more=more)
        # Write only after displaying the entire page. A slow terminal must not hold the board lock.
        H.deliver(show, rows, who, ids, opts, more=more)
        with C.Tx(db):
            if waits.source_row(db, n)['status'] == 'done':
                H.move_to(db, who, box, rows[-1]['id'])


def cmd_inbox(args):
    pos, opts = C.parse(args, vals=('as', 'finished', 'ack'), bools=('peek', 'recent', 'full', 'json'))
    name = opts.get('as', C.prog() and os.environ.get('TRK_ACTOR'))
    if 'ack' in opts:
        if pos or not name or set(opts) - {'as', 'ack', 'json'}:
            raise C.UsageError(USAGE)
        return acknowledge(name, opts['ack'], opts.get('json'))
    ids = [p[1:] if p[:1] == 'e' else p for p in pos]
    if opts.get('recent') and (not opts.get('peek') or ids or 'finished' in opts):
        raise C.UsageError('use trk inbox --recent --peek without message IDs or --finished')
    if 'finished' in opts:
        return finished_inbox(opts, ids)
    if not all(C.is_id(i) for i in ids):
        raise C.UsageError(USAGE)
    who, counts = W.whoami(opts.get('as')) if ids or opts.get('peek') else W.reader(opts.get('as'))
    more, refs, token = False, [], None
    with closing(C.connect(readonly=bool(ids or opts.get('peek')))) as db:
        db.execute('BEGIN')
        if ids:  # whole texts again: a look at one message moves no place
            rows = [db.execute("SELECT e.*, w.title FROM events e LEFT JOIN workstreams w ON w.id=e.ws_id WHERE e.id=? AND e.kind IN ('tell','handback')", (int(i),)).fetchone()
                    for i in ids]
            if None in rows:
                raise C.TrkError('e%s is no message' % ids[rows.index(None)])
        elif opts.get('peek'):
            W.checked(who, 'TRK_ACTOR')
            now = C.now_ts()
            rows, more = page(new_for(db, who, recent_limit=PAGE + 1 if opts.get('recent') else None, now=now))
            if rows and name and opts.get('json') and not opts.get('recent'):
                token = page_receipt(db, who, rows, positions(db, rows)[1])
            if more and not opts.get('recent'):
                refs = [C.event_ref(e['id']) for e in new_for(db, who, recent_limit=PREVIEW, now=now) if e['id'] > rows[-1]['id']]
        else:
            rows, more = page(new_for(db, who))
        if ids or opts.get('peek') or not counts or not rows:
            db.rollback()
            return show(rows, who, ids, opts, more=more, refs=refs, token=token)
        receipt = positions(db, rows)
        db.rollback()
        H.deliver(show, rows, who, ids, opts, more=more)
        with C.Tx(db):
            mark(db, who, *receipt)


def show(rows, who, ids, opts, *, more=False, refs=(), token=None):
    if opts.get('json'):
        result = {'for': who, 'notice': W.NOTICE, 'more': more, 'mail': [
            {'id': e['id'], 'ref': C.event_ref(e['id']), 'ts': e['ts'], 'kind': e['kind'], 'from': e['actor'], 'ws_id': e['ws_id'],
             'title': W.line(e['title']) or None, 'text': W.harmless(body(e))} for e in rows]}
        if refs:
            result['recent_refs'] = refs
        if token:
            result['receipt'] = token
        return C.jprint(result)
    if not rows:
        return print('(nothing new for %s)' % who)
    print('%s%s' % ('' if ids else '%d new for %s. ' % (len(rows), who), W.NOTICE))
    cut = [e['id'] for e in rows if print_row(e, bool(ids) or opts.get('full'))]
    if cut:
        print('whole text: trk inbox %s' % ' '.join(map(C.event_ref, cut)))
    if refs:
        print('Newest pending %s  |  To preview these, run it again as %s' %
              (' '.join(refs), C.as_run('trk inbox --as %s --recent --peek --full' % who)))
    elif more and opts.get('peek'):
        print('More messages remain. This preview leaves them unread.')
    elif more:
        print('More messages remain. To read the next page, run it again.')
