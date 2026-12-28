"""Read an optional local archive index. The board remains the authority for each link."""
import hashlib
import json
import os
import re
import sqlite3
import stat
from datetime import datetime

from trk import cli as C, reads

MAX_ROWS = 50000
MAX_BYTES = 32 * 1024 * 1024
FIELDS = ('ticket', 'event', 'provider', 'session', 'version', 'first', 'last', 'anchor', 'schema')
FIELD_SET = frozenset(FIELDS)
TAGGED = FIELD_SET | {'basis'}
RANK = {'legacy': 0, 'citation': 1, None: 2}  # An absent basis denotes a confirmed receipt.
HASH = re.compile('[0-9a-f]{64}')
PROVIDER = re.compile('[a-z][a-z0-9_-]{0,23}')
UTC = re.compile('[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z')


VISIBLE = """SELECT e.id,e.ws_id,e.ts,e.actor,e.item_id,e.session_id,e.kind,e.text
             FROM events e JOIN workstreams w ON w.id=e.ws_id
             WHERE e.id>0 AND w.id>0 AND """ + C.SHARE_SQL


def anchor(row):
    if not row or not isinstance(row['ts'], str) or not UTC.fullmatch(row['ts']):
        return
    try:
        datetime.fromisoformat(row['ts'][:-1])
        data = json.dumps(tuple(row), separators=(',', ':')).encode('ascii')
    except (TypeError, ValueError):
        return
    return dict(event=row['id'], ticket=row['ws_id'], ts=row['ts'], anchor=hashlib.sha256(data).hexdigest())


class Receipt:
    """Bind the dispatched arguments to the event that remains visible after commit."""
    def __init__(self, ticket, argv):
        self.ticket = ticket
        self.saved = []
        # Keep argument boundaries, Unicode and option order without retaining the command.
        self.argv_hash = None
        try:
            encoded = json.dumps(argv, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
            self.argv_hash = hashlib.sha256(encoded).digest()
        except (TypeError, UnicodeError):
            pass  # An unrepresentable command cannot supply a receipt.

    def visible(self, db):
        return db.execute('SELECT 1 FROM workstreams w WHERE w.id=? AND ' + C.SHARE_SQL, (self.ticket,)).fetchone()

    def read(self, db, eid):
        sql = VISIBLE + ' AND e.id=? AND e.ws_id=? AND e.item_id IS NULL'
        return anchor(db.execute(sql, (eid, self.ticket)).fetchone())

    def capture(self, db, eid):
        self.saved.append((db, self.read(db, eid)))

    def emit(self):
        if self.argv_hash is None or len(self.saved) != 1:
            return
        db, row = self.saved[0]
        try:
            if row and not db.in_transaction and self.read(db, row['event']) == row:
                data = b'trk.trace-receipt/2\0' + bytes.fromhex(row['anchor']) + self.argv_hash
                print('trk.trace-receipt/2', self.ticket, row['event'], hashlib.sha256(data).hexdigest())
        except sqlite3.Error:
            pass  # An unavailable receipt cannot undo a successful write.


def anchors(ticket=None, db=None):
    """The indexer and the lookup must hash the same exact event under the same visibility rules."""
    sql = VISIBLE
    params = []
    if ticket is not None:
        sql += ' AND e.ws_id=?'
        params.append(ticket)
    try:
        if db is None:
            db = C.connect(readonly=True)
        rows = db.execute(sql + ' ORDER BY e.id LIMIT ?', params + [MAX_ROWS + 1])
        events = []
        for i, row in enumerate(rows):
            if i == MAX_ROWS:
                break
            event = anchor(row)
            if event:
                events.append(event)
        else:
            return events
    except (sqlite3.Error, C.TrkError, OSError):
        # The regular database error can contain a local path.
        raise C.TrkError('Cannot read trace anchors. Check the board and run trk init if the schema is old.') from None
    raise C.TrkError('Too many events for a trace index.')


def unique_fields(pairs):
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ValueError
    return row


def positive(number):
    return type(number) is int and 0 < number < 2**63


def record(raw, ticket):
    if len(raw) > 1024:
        return
    try:
        row = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_fields)
    except (ValueError, RecursionError):
        return
    if (not isinstance(row, dict) or row.get('ticket') != ticket or row.keys() not in (FIELD_SET, TAGGED)
            or row['schema'] != 'trk.trace/1'):
        return
    if 'basis' in row and (not isinstance(row['basis'], str) or row['basis'] not in RANK):
        return
    if not all(positive(row[k]) for k in ('ticket', 'event', 'first', 'last')):
        return
    if row['last'] < row['first'] or not isinstance(row['provider'], str) or not PROVIDER.fullmatch(row['provider']):
        return
    if all(isinstance(row[k], str) and HASH.fullmatch(row[k]) for k in ('anchor', 'session', 'version')):
        return row


def _index_path(board=None):
    return os.environ.get('TRK_TRACE_INDEX', (board or C.db_path()) + '.traces.jsonl')


def _stamp(info):
    if not stat.S_ISREG(info.st_mode):
        raise ValueError
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _pairing(db):
    """Bind to SQLite's main file, not a fresh search for the default board."""
    selected = C.db_path()
    index = _stamp(os.lstat(_index_path(selected)))
    path = next((r[2] for r in db.execute('PRAGMA database_list') if r[1] == 'main'), '')
    board = os.stat(path)
    if 'TRK_TRACE_INDEX' not in os.environ and not os.path.samestat(board, os.stat(selected)):
        raise ValueError
    # Ordinary board writes change its size and times. The index is a published snapshot.
    data = json.dumps((board.st_dev, board.st_ino, index)).encode('ascii')
    return hashlib.sha256(data).hexdigest(), index


def guarded_links(ticket, db=None, expected=None):
    """Preview and copied lookup use the same pair of local files and a single index read."""
    try:
        if db is None:
            db = C.connect(readonly=True)
        context, index = _pairing(db)
        if expected is None or expected == context:
            rows = links(ticket, db, index=index)
            if _pairing(db)[0] == context:
                return rows, context
    except (C.TrkError, sqlite3.Error, OSError, ValueError):
        pass
    raise C.TrkError('Cannot confirm the board or index. Refresh the ticket and copy the lookup again.')


def indexed(ticket, index=None):
    """Skip malformed records, reject an oversized or non-regular index as a whole."""
    path = _index_path()
    links = {}
    try:
        if not stat.S_ISREG(os.lstat(path).st_mode):
            return []
        flags = getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
        with open(path, 'rb', opener=lambda p, f: os.open(p, f | flags)) as src:
            info = os.fstat(src.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES:
                return []
            if index is not None and _stamp(info) != index:
                raise C.TrkError('Trace index changed.')
            for i, raw in enumerate(src):
                if i == MAX_ROWS:
                    return []
                row = record(raw, ticket)
                if row:
                    key = tuple(row[k] for k in FIELDS)
                    if key not in links or RANK[row.get('basis')] > RANK[links[key].get('basis')]:
                        links[key] = row
    except (OSError, ValueError):
        return []
    return [links[key] for key in sorted(links)]


def links(ticket, db=None, *, index=None):
    """The board detail can reuse its connection and skip an empty lookup."""
    candidates = indexed(ticket, index)
    if db is not None and not candidates:
        return []
    live = {e['event']: e['anchor'] for e in anchors(ticket, db)}
    return [r for r in candidates if live.get(r['event']) == r['anchor']]


def cmd_trace(args):
    expected = None
    if '--if-board' in args:
        i = args.index('--if-board')
        if i + 1 == len(args) or not HASH.fullmatch(args[i + 1]):
            raise C.UsageError('supply the complete --if-board value from the ticket')
        expected = args[i + 1]
        args = args[:i] + args[i + 2:]
    pos = [a for a in args if a != '--json']
    arg = pos[0] if len(pos) == 1 and len(args) <= 2 else ''
    if arg == '--anchors' and '--json' in args and expected is None:
        return C.jprint(dict(schema='trk.trace-anchors/1', events=anchors()))
    ticket = int(arg) if C.is_id(arg) and len(arg) <= 19 else 0
    if not positive(ticket):
        raise C.UsageError('usage: trk trace ID [--json] [--if-board HEX] | trk trace --anchors --json')
    rows = links(ticket) if expected is None else guarded_links(ticket, expected=expected)[0]
    if '--json' in args:
        return C.jprint(dict(schema='trk.trace-links/1', ticket=ticket, links=rows))
    if not rows:
        print('Unknown. No verified archive link for this ticket.')
    for r in rows[:reads.SHOWN]:
        label = '[%s] ' % r['basis'] if 'basis' in r else ''
        selector = '{provider}:{session}:{version}:{first}-{last}'.format(**r)
        print('e%d  %s%s' % (r['event'], label, selector))
    if len(rows) > reads.SHOWN:
        print('(%d more, use --json)' % (len(rows) - reads.SHOWN))
