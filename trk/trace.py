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
HASH = re.compile('[0-9a-f]{64}')
PROVIDER = re.compile('[a-z][a-z0-9_-]{0,23}')
UTC = re.compile('[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z')


def anchors(ticket=None):
    """The indexer and the lookup must hash the same exact event under the same visibility rules."""
    sql = """SELECT e.id,e.ws_id,e.ts,e.actor,e.item_id,e.session_id,e.kind,e.text
             FROM events e JOIN workstreams w ON w.id=e.ws_id
             WHERE e.id>0 AND w.id>0 AND """ + C.SHARE_SQL
    params = []
    if ticket is not None:
        sql += ' AND e.ws_id=?'
        params.append(ticket)
    try:
        db = C.connect(readonly=True)
        rows = db.execute(sql + ' ORDER BY e.id LIMIT ?', params + [MAX_ROWS + 1])
        events = []
        for i, row in enumerate(rows):
            if i == MAX_ROWS:
                break
            ts = row['ts']
            if not isinstance(ts, str) or not UTC.fullmatch(ts):
                continue
            try:
                datetime.fromisoformat(ts[:-1])
                data = json.dumps(tuple(row), separators=(',', ':')).encode('ascii')
            except (TypeError, ValueError):
                continue
            events.append(dict(event=row['id'], ticket=row['ws_id'], ts=ts, anchor=hashlib.sha256(data).hexdigest()))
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
    if not isinstance(row, dict) or row.get('ticket') != ticket or row.keys() != FIELD_SET or row['schema'] != 'trk.trace/1':
        return
    if not all(positive(row[k]) for k in ('ticket', 'event', 'first', 'last')):
        return
    if row['last'] < row['first'] or not isinstance(row['provider'], str) or not PROVIDER.fullmatch(row['provider']):
        return
    if all(isinstance(row[k], str) and HASH.fullmatch(row[k]) for k in ('anchor', 'session', 'version')):
        return row


def indexed(ticket):
    """Skip malformed records, reject an oversized or non-regular index as a whole."""
    path = os.environ.get('TRK_TRACE_INDEX', C.db_path() + '.traces.jsonl')
    links = {}
    try:
        if not stat.S_ISREG(os.lstat(path).st_mode):
            return []
        flags = getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
        with open(path, 'rb', opener=lambda p, f: os.open(p, f | flags)) as src:
            info = os.fstat(src.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES:
                return []
            for i, raw in enumerate(src):
                if i == MAX_ROWS:
                    return []
                row = record(raw, ticket)
                if row:
                    links[tuple(row[k] for k in FIELDS)] = row
    except (OSError, ValueError):
        return []
    return [links[key] for key in sorted(links)]


def cmd_trace(args):
    pos = [a for a in args if a != '--json']
    arg = pos[0] if len(pos) == 1 and len(args) <= 2 else ''
    if arg == '--anchors' and '--json' in args:
        return C.jprint(dict(schema='trk.trace-anchors/1', events=anchors()))
    ticket = int(arg) if C.is_id(arg) and len(arg) <= 19 else 0
    if not positive(ticket):
        raise C.UsageError('usage: trk trace ID [--json] | trk trace --anchors --json')
    candidates = indexed(ticket)
    live = {e['event']: e['anchor'] for e in anchors(ticket)}
    links = [r for r in candidates if live.get(r['event']) == r['anchor']]
    if '--json' in args:
        return C.jprint(dict(schema='trk.trace-links/1', ticket=ticket, links=links))
    if not links:
        print('Unknown. No verified archive link for this ticket.')
    for r in links[:reads.SHOWN]:
        print('e%(event)d  %(provider)s:%(session)s:%(version)s:%(first)d-%(last)d' % r)
    if len(links) > reads.SHOWN:
        print('(%d more, use --json)' % (len(links) - reads.SHOWN))
