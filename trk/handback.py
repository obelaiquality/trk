"""The hand-back of a ticket to its lead (docs/AGENT-BOARD.md). Imported only by the commands that need it.

One call writes one event of kind `handback`, the commit as a ref to check, the state of the ticket and the end of the claim, in one
transaction. The kind is not in ENUMS, so `trk event`, ingest and the page cannot write one. The text of the event is the record:
a label starts each part, and the further lines of a part are indented, so that no value can pose as another part.
"""
from contextlib import closing
import re
import sys

from trk import cli as C
from trk import who as W
from trk.claims import claim_of

PARTS = ('head', 'to', 'proved', 'red', 'lead', 'next')
RELEASE = ('source', 'key', 'then', 'on')
KEYS = PARTS + ('status',) + RELEASE
MAX = 4000  # characters of one part: a longer text belongs in a file
STATUSES = ('waiting', 'in_progress', 'blocked', 'done', 'closed')
HANDED = 'handed back'  # raw_state of the ref that a hand-back makes: a later one replaces it, a check does not leave it so
USAGE = ('usage: trk handback N head=SHA|none proved=".." red=".." lead=".." [next=".."] [status=%s] [to=NAME] [--if-event eID] [--as NAME]\n'
         '       add source=ID key=".." then=ready|playtest|decision [on=NAME] to register a release wait\n'
         '       trk handback show ID [--json] | trk handbacks [--new [--peek]] [--limit N] [--json] [--as NAME]' % '|'.join(STATUSES))


# ---------------------------------------------------------------- the text of the event

def write_text(f):
    return '\n'.join('%s: %s' % (k, f[k].replace('\n', '\n  ')) for k in PARTS if f.get(k))


def read_text(text):
    out, key = dict.fromkeys(PARTS), None
    for x in (text or '').split('\n'):
        k, colon, v = x.partition(': ')
        if colon and k in PARTS:
            key, out[k] = k, v
        elif key:
            out[key] += '\n' + x[2:]
    out['to'] = out['to'] or W.LEAD
    return out


def as_json(e):
    return dict({'id': e['id'], 'ref': C.event_ref(e['id']), 'ts': e['ts'], 'ws_id': e['ws_id'], 'title': W.line(e['title']), 'from': e['actor']},
                **{k: W.harmless(v) if v else None for k, v in read_text(e['text']).items()})


def short(e):
    f = read_text(e['text'])
    return '%s  %s  #%d %s  %s  red: %s  lead: %s' % (C.event_ref(e['id']), C.timeline_when(e['ts']), e['ws_id'], W.line(e['actor'], 30),
                                                    (f['head'] or 'none')[:7], W.line(f['red'], 50), W.line(f['lead'], 90))


# ---------------------------------------------------------------- where a reader is

def seen(db, name, box):
    r = db.execute('SELECT seen FROM cursors WHERE name=? AND box=?', (name, box)).fetchone()
    return r[0] if r else 0


def move_to(db, name, box, event_id):
    # Another reader may have finished a later page while this one was printing.
    if event_id > seen(db, name, box):
        db.execute('INSERT OR REPLACE INTO cursors(name, box, seen, at) VALUES(?,?,?,?)', (name, box, event_id, C.now_ts()))


def deliver(render, *args, **kwargs):
    """Finish one CLI page before taking its receipt. print() alone ignores short writes."""
    from contextlib import redirect_stdout
    from io import StringIO
    with redirect_stdout(StringIO()) as page:
        render(*args, **kwargs)
    text = page.getvalue()
    if sys.stdout.write(text) != len(text):
        raise BrokenPipeError('incomplete page')
    sys.stdout.flush()


# ---------------------------------------------------------------- write

def fields_of(rest, *, guarded=False):
    f = {}
    for a in rest:
        k, eq, v = a.partition('=')
        if not eq or k not in KEYS:
            raise C.UsageError('%r is not one of %s\n%s' % (a[:60], ', '.join(k + '=' for k in KEYS), USAGE))
        f[k] = W.harmless(v)
        if k in RELEASE and v != f[k]:
            raise C.UsageError('give the exact %s on one line' % k)
        if len(f[k]) > MAX:
            raise C.UsageError('%s has %d characters; the limit is %d: put the long text in a file and name the file' % (k, len(f[k]), MAX))
    missing = [k for k in ('head', 'proved', 'red', 'lead') if not f.get(k)]
    if missing:
        raise C.UsageError('a hand-back needs %s (write none where there is nothing)\n%s' % (', '.join(k + '=' for k in missing), USAGE))
    f['head'] = f['head'].lower()
    if f['head'] != 'none' and not re.fullmatch('[0-9a-f]{7,64}', f['head']):
        raise C.UsageError('head=%s is not a commit: give at least 7 characters of its id, or head=none' % f['head'][:60])
    if f.setdefault('status', 'waiting') not in STATUSES:
        raise C.UsageError('status=%s is not one of %s' % (f['status'][:30], ', '.join(STATUSES)))
    if f.get('to'):
        W.checked(f['to'], 'to=')
    registering = any(k in f for k in RELEASE)
    if (guarded or registering) and len({a.partition('=')[0] for a in rest}) != len(rest):
        raise C.UsageError('give each hand-back field only once')
    if registering:
        from trk import waits
        if f['status'] != 'waiting' or f['red'] != 'none' or len(f['head']) not in (40, 64) or not f.get('next'):
            raise C.UsageError('a release hand-back needs a full commit ID, red=none, next= and status=waiting')
        plan = {k: f[k] for k in RELEASE + ('next',) if k in f}
        plan['ref'] = f['head']
        waits.check_fields(plan)
        waits.check_plan(plan)
        f['plan'] = plan
    return f


def stays(db, w, claim, who):
    """Why a hand-back leaves the state of the ticket alone, or None. The report itself is always kept."""
    from trk import reads
    if w['status'] in ('done', 'closed'):
        return 'the ticket is %s' % w['status']
    if w['parked'] or w['status'] == 'parked':
        return 'the ticket is parked'
    if claim and claim['live'] and claim['holder'] != who:
        return '%s holds the ticket until %s' % (claim['holder'], C.timeline_when(claim['until']))
    if reads.needs_reclaim(claim):
        return 'the claim expired'
    reason = reads.review_stop(db, w['id'])
    if reason:
        return reason
    if w['stage'] in ('decision', 'playtest'):
        return 'a review is pending'
    return None


def save_ref(db, n, head, who):
    """Keep a matching check. Return the resulting ref state for the receipt."""
    same = None
    for r in db.execute("SELECT * FROM refs WHERE ws_id=? AND kind='change' ORDER BY id", (n,)).fetchall():
        if r['ref'].startswith(head) or (len(r['ref']) >= 7 and head.startswith(r['ref'])):
            same = r
        elif r['raw_state'] == HANDED and r['state'] == 'in_review':
            C.update_row(db, 'refs', r['id'], {'state': 'cancelled', 'raw_state': 'replaced by %s' % head[:12]}, who, event=False)
    if same is None:
        C.create_row(db, 'refs', {'ws_id': n, 'kind': 'change', 'ref': head, 'title': 'handed back by %s' % who, 'state': 'in_review', 'raw_state': HANDED,
                              'checked_at': None}, who, event=False)  # nobody has read it at its source yet
    elif same['state'] == 'cancelled':
        C.update_row(db, 'refs', same['id'], {'state': 'in_review', 'raw_state': HANDED}, who, event=False)
    else:
        return same['state']
    return 'in_review'


def do_handback(db, n, f, who, session, *, guarded=False):
    """Caller owns the transaction. Return the event id, reason for no change and commit state."""
    w = db.execute('SELECT * FROM workstreams WHERE id=?', (n,)).fetchone()
    if w is None:
        raise C.TrkError('workstream %d not found' % n)
    claim = claim_of(db, n)
    why = stays(db, w, claim, who)
    if not why and w['status'] == 'waiting' and w['stage'] == 'integration':
        # The report may have been composed before another worker registered
        # the release. Keep its evidence without replacing the dependency.
        from trk.wait_review import decode, key
        binding = db.execute("""SELECT text FROM events WHERE ws_id=? AND item_id IS NULL
                                AND kind='wait_for' ORDER BY id DESC LIMIT 1""", (n,)).fetchone()
        if binding and decode(binding[0]).get('key') == key(w['waiting_on']):
            why = 'a release wait is registered'
    if why and 'plan' in f:
        raise C.TrkError('cannot register the hand-back because ' + why)
    if guarded and not why and f['status'] in ('done', 'closed'):
        from trk import writes
        writes.check_finish(db, n, who)
    eid = C.add_event(db, n, None, who, session, 'handback', write_text(f))
    if why:
        return eid, why, None
    ref_state = save_ref(db, n, f['head'], who) if f['head'] != 'none' else None
    status, to = f['status'], f.get('to') or W.LEAD
    if 'plan' in f:
        from trk import waits
        waits.register(db, n, f['plan'], who)
    else:
        row = {'status': status, 'next_step': f.get('next') or f['lead']}
        if status in ('waiting', 'blocked'):
            row.update(waiting_on=to, waiting_reason='hand-back %s' % C.event_ref(eid))
        else:
            row.update(waiting_on=None, waiting_reason=None)
        if status in ('done', 'closed'):
            row['status_reason'] = 'hand-back %s: %s' % (C.event_ref(eid), W.line(f['proved'], 300))
        if w['stage'] and status == 'waiting' and C.STAGE_STATUS[w['stage']] != 'waiting':
            row['stage'] = 'integration'  # a plain status=waiting would take the ticket out of its stages
        C.update_row(db, 'workstreams', n, row, who, session)
    if claim and status != 'in_progress':
        C.update_row(db, 'claims', n, {'ended_at': C.now_ts()}, who, event=False)
    return eid, None, ref_state


# ---------------------------------------------------------------- commands

SELECT = "SELECT e.*, w.title FROM events e JOIN workstreams w ON w.id=e.ws_id WHERE e.kind='handback'"
# An inbox sees only its own addressed reports. The full list also includes those for other leads.
ADDRESSED = "(instr('\n'||e.text||'\n', ?) OR (?=? AND NOT instr('\n'||e.text, '\nto: ')))"


def address(who):
    return ('\nto: ' + who + '\n', who, W.LEAD)


def cmd_handback(args):
    pos, opts = C.parse(args, vals=('as', 'session', 'if-event'), bools=('json',))
    if pos[:1] == ['show'] and len(pos) == 2:
        return show(pos[1], opts)
    if not pos or not C.is_id(pos[0]):
        raise C.UsageError(USAGE)
    f = fields_of(pos[1:], guarded='if-event' in opts)
    n, who = int(pos[0]), W.known(opts.get('as'), 'a hand-back')
    db = C.connect()
    with C.board_change(db):
        C.check_revision(db, n, opts.get('if-event'), who)
        eid, why, ref_state = do_handback(db, n, f, who, opts.get('session') or C.default_session(), guarded='if-event' in opts)
        # The report renews the writer's claims. Read the resulting lease before another worker can take the ticket.
        kept = claim_of(db, n) if why or f['status'] == 'in_progress' else None
        release = None
        if kept and kept['live'] and kept['holder'] == who:
            from trk.claims import claim_event, release_command
            verified = claim_event(db, n, who)
            release = release_command(n, who, C.row_revision(db, n))
    if why:
        print('ok %s is on record; %s, so its state stays' % (C.event_ref(eid), why))
    else:
        line = 'ok %s: #%d is %s' % (C.event_ref(eid), n, f['status'])
        if 'plan' in f:
            line += ' on release #%s (then %s)' % (f['source'], f['then'])
        elif f['status'] in ('waiting', 'blocked'):
            line += ' on %s' % (f.get('to') or W.LEAD)
        if ref_state is not None:
            line += '; commit %s %s' % (f['head'][:7], 'is marked done' if ref_state == 'done' else 'waits for a check')
        print(line)
    if release:
        hint = 'To hand it over, run' if verified else 'Unverified assignment. Ask the lead to review it and add --because with the reason to'
        print(C.as_run('  %s still holds #%d until %s. %s %s' % (who, n, C.timeline_when(kept['until']), hint, release)))


def show(ref, opts):
    ref = ref[1:] if ref[:1] == 'e' else ref
    if not C.is_id(ref):
        raise C.UsageError(USAGE)
    db = C.connect()
    e = db.execute(SELECT + ' AND e.id=?', (int(ref),)).fetchone()
    db.close()
    if e is None:
        raise C.TrkError('no hand-back e%s; the list: trk handbacks' % ref)
    d = as_json(e)
    if opts.get('json'):
        return C.jprint(d)
    print('%s  %s  #%d %s, from %s to %s. %s' % (d['ref'], C.timeline_when(d['ts']), d['ws_id'], d['title'], W.line(d['from'], 60), d['to'], W.NOTICE))
    for k in PARTS:
        if d[k] and k != 'to':
            print('%s: %s' % (k, d[k].replace('\n', '\n  | ')))


def cmd_handbacks(args):
    """The list for the lead, newest first. --new: since the last look of this reader, and that look moves on unless --peek."""
    pos, opts = C.parse(args, vals=('as', 'limit'), bools=('new', 'peek', 'json'))
    limit = opts.get('limit', '20')
    if pos or not (C.is_id(limit) and 0 < int(limit) <= 1000):
        raise C.UsageError(USAGE)
    with closing(C.connect(readonly=bool(opts.get('peek')))) as db:
        if not opts.get('new'):
            rows = db.execute(SELECT + ' ORDER BY e.id DESC LIMIT ?', (int(limit),)).fetchall()
            return show_list(rows, opts)
        who, counts = W.whoami(opts.get('as')) if opts.get('peek') else W.reader(opts.get('as'))
        db.execute('BEGIN')
        rows = db.execute(SELECT + ' AND e.id>? AND (e.id>? OR NOT ' + ADDRESSED + ') ORDER BY e.id DESC',
                          (seen(db, who, 'handbacks'), seen(db, who, 'addressed')) + address(who)).fetchall()
        db.rollback()
        if not rows or not counts or opts.get('peek'):
            return show_list(rows, opts)
        deliver(show_list, rows, opts)
        with C.Tx(db):
            move_to(db, who, 'handbacks', rows[0]['id'])


def show_list(rows, opts):
    if opts.get('json'):
        return C.jprint([as_json(e) for e in rows])
    if not rows:
        return print('(no %shand-back)' % ('new ' if opts.get('new') else ''))
    print('%s Whole text: trk handback show ID' % W.NOTICE)
    for e in rows:
        print(short(e))
