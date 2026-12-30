"""Who works on a ticket, and until when (docs/AGENT-BOARD.md). Imported only by the commands that need it.

One row for each ticket, written under the write lock of the board, so one of many callers wins. A claim is a lease. Boards choose
which activity renews it (`renew` in cli.py). An ended lease stays in the list until somebody takes the ticket.
Git runs outside the lock so a slow disk cannot stop the other agents.
"""
import re

from trk import cli as C
from trk import who as W

LEASE = '4h'
UNIT = {'m': 1, 'h': 60, 'd': 1440}
MIN_LEASE, MAX_LEASE = 5, 7 * 1440  # minutes
LIVE = 'ended_at IS NULL AND until>?'
USAGE = ('usage: trk claim N|--next [--for %s] [--take] [--as NAME] [--brief] [--json]\n'
         '       trk claim N --as NAME --if-event eID [--for TIME] [--brief] [--json]\n'
         '       trk release N [--as NAME] [--if-event eID] [--because REASON] | trk claims [--json]' % LEASE)


def lease_minutes(text):
    m = re.fullmatch('([0-9]{1,5})([mhd])', text)
    n = int(m.group(1)) * UNIT[m.group(2)] if m else 0
    if not MIN_LEASE <= n <= MAX_LEASE:
        raise C.UsageError('--for %s is not a time from 5m to 7d, for example 90m, 4h or 2d' % text[:20])
    return n


def claim_of(db, n):
    """The claim that is not ended on ticket n, with live: its lease still runs."""
    return db.execute('SELECT *, until>? AS live FROM claims WHERE ws_id=? AND ended_at IS NULL', (C.now_ts(), n)).fetchone()


def assignments(db, n, who):
    """Include the old writer's two grant formats. Text can stop a worker, never identify one."""
    return db.execute(
        "SELECT id, text FROM events WHERE ws_id=? AND actor=? AND kind='field' AND item_id IS NULL "
        "AND (text=? OR text GLOB ?) ORDER BY id DESC LIMIT 2",
        (n, who, 'claim: none -> ' + who, 'claim: * (lease ended) -> ' + who)).fetchall()


def has_values(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE name='event_values'").fetchone() is not None


def reused_name(db, n, who):
    grants = assignments(db, n, who)
    same = 'claim: %s (lease ended) -> %s' % (who, who)
    if len(grants) > 1 or (grants and grants[0]['text'] == same):
        return True
    # A board can start with just a claims row. Remember its holder even if an
    # operator ended that lease and another worker took the ticket in between.
    return has_values(db) and db.execute(
        "SELECT 1 FROM events e JOIN event_values v ON v.event_id=e.id "
        "WHERE e.ws_id=? AND v.field='claims.holder' AND v.old=? LIMIT 1", (n, who)).fetchone() is not None


def claim_event(db, n, who):
    """The current live assignment in this snapshot, or None for an older or ambiguous grant."""
    if not who or not W.NAME.fullmatch(who):
        return None
    grants = assignments(db, n, who)
    if not grants or not has_values(db):
        return None
    # A name, event text and even a timestamp can repeat. Only the grant writer saves this field.
    eid = grants[0]['id']
    if db.execute("SELECT 1 FROM claims c JOIN event_values v ON v.event_id=? AND v.field='claims.claimed_at' "
                  "WHERE c.ws_id=? AND c.holder=? AND c.claimed_at=v.new AND c.ended_at IS NULL AND c.until>?",
                  (eid, n, who, C.now_ts())).fetchone():
        return C.event_ref(eid)
    return None


def check_lease(db, n, who, old, expect, *, recovery=False):
    """A guarded worker can neither take over nor revive a lease. Caller owns the write lock."""
    C.check_revision(db, n, expect, who)
    if not old or not old['live'] or old['holder'] != who:
        raise C.TrkError('no live claim for %s on #%d' % (who, n))
    if not recovery and not claim_event(db, n, who):
        raise C.TrkError('no verified assignment on #%d. The lead must review this claim before release' % n)


def open_trees(db, n):
    return db.execute("SELECT * FROM worktrees WHERE ws_id=? AND state='open' ORDER BY id", (n,)).fetchall()


def left_work(trees):
    """Open worktrees with unfinished work. Ask Git outside the board lock."""
    from trk import wt
    found = [(t['path'], wt.changes(t)) for t in trees]
    return ['%s (%s)' % (C.plain(p), why) for p, why in found if why]


def inspection(db, n, who, old, checked):
    """Return trees to read outside the lock, or the result for this exact claim and ordered set of tree rows."""
    if old and old['holder'] == who and (old['live'] or C.config()['claim_renewal'] == 'worker'):
        return [], []
    trees = open_trees(db, n)
    if checked and checked[:2] == (old, trees):
        return [], checked[2]
    return trees, []


def ticket(db, n):
    w = db.execute('SELECT * FROM workstreams WHERE id=?', (n,)).fetchone()
    if w is None:
        raise C.TrkError('workstream %d not found' % n)
    if w['status'] in ('done', 'closed'):
        raise C.TrkError('#%d is %s: there is nothing to claim' % (n, w['status']))
    if w['parked'] or w['status'] == 'parked':
        raise C.TrkError('#%d is parked: only the owner takes it back (trk unpark %d)' % (n, n))
    return w


def write(db, n, who, lease, old):
    """Give ticket n to who. Caller owns the transaction and has read `old`, the claim that is not ended, in it."""
    ticket_mode = C.config()['claim_renewal'] == 'ticket'
    mine = old is not None and old['holder'] == who
    if lease is None:  # Repeat a ticket claim without silently changing its duration.
        lease = old['lease_min'] if mine and ticket_mode else lease_minutes(LEASE)
    f = {'holder': who, 'lease_min': lease, 'ended_at': None,
         'until': C.time.strftime('%Y-%m-%dT%H:%M:%SZ', C.time.gmtime(C.time.time() + lease * 60))}
    # An expired ticket claimed under the same name starts a new assignment.
    # Its event invalidates reports based on the previous worker's brief.
    renewal = mine and old['live']
    if not renewal:
        f['claimed_at'] = C.now_ts()
    previous = db.execute('SELECT holder, claimed_at FROM claims WHERE ws_id=?', (n,)).fetchone()
    if previous:
        C.update_row(db, 'claims', n, f, who, event=False)
    else:
        C.create_row(db, 'claims', dict(f, ws_id=n), who, event=False)
    if not renewal:
        eid = C.add_event(db, n, None, who, C.default_session(), 'field', 'claim: %s -> %s' % (old['holder'] + ' (lease ended)' if old else 'none', who))
        values = [('claims.claimed_at', previous['claimed_at'] if previous else None, f['claimed_at'])]
        if previous:
            values.append(('claims.holder', previous['holder'], who))
        C.save_event_values(db, eid, values)


def grant(db, n, who, lease, old, brief):
    """Read the optional brief inside the grant. A failed read leaves no partial lease."""
    from trk import reviews
    if reviews.blocked(db, n):
        raise C.TrkError(reviews.REQUIRED)
    write(db, n, who, lease, old)
    if brief is not None:
        from trk import reads
        brief.update(reads.brief_data(db, n, reader=who))
        if brief['left_out']:
            raise C.TrkError('this ticket is not available for a worker brief')


def claim_one(db, n, who, lease, take, brief=None, expect=None):
    """-> the claim that ended and was taken over, or None."""
    checked = None
    while True:
        with C.Tx(db):
            if brief is not None and not db.execute(
                    'SELECT 1 FROM workstreams w WHERE w.id=? AND ' + C.SHARE_SQL, (n,)).fetchone():
                raise C.TrkError('this ticket is not available for a worker brief')
            ticket(db, n)
            old = claim_of(db, n)
            if expect is not None:
                check_lease(db, n, who, old, expect)
                if lease is None:
                    lease = old['lease_min']
            if old and old['holder'] != who and old['live']:
                raise C.TrkError('%s holds #%d until %s: take another one (trk claim --next), or write to it (trk tell %d "..")'
                                 % (old['holder'], n, C.timeline_when(old['until']), n))
            trees, work = ([], []) if take else inspection(db, n, who, old, checked)
            if work:
                reason = ('the lease of %s on #%d ended %s' % (old['holder'], n, C.timeline_when(old['until']))
                          if old else 'nobody holds #%d' % n)
                raise C.TrkError('%s, but its worktree has work: %s. Look at it first, then: trk claim %d --take'
                                 % (reason, '; '.join(work), n))
            if not trees:
                grant(db, n, who, lease, old, brief)
                return old if old and old['holder'] != who else None
        checked = (old, trees, left_work(trees))


# Both the read-only preview and the transaction below start from this order. Even the caller's live leases are busy.
FREE_SQL = ('SELECT id, title, priority, queue_rank, target_date FROM (%s) WHERE hold IS NULL '
            'AND id IN (SELECT w.id FROM workstreams w WHERE %s) AND id NOT IN '
            '(SELECT ws_id FROM claims WHERE %s) ORDER BY %s' % (C.BACKLOG_SQL, C.SHARE_SQL, LIVE, C.QUEUE_ORDER_SQL))


def claim_next(db, who, lease, brief=None):
    """The first ready ticket that nobody holds. -> (ticket id or None, the ended claim that was taken over, [what was passed over])."""
    checked, passed = {}, {}
    while True:
        with C.Tx(db):
            n = next((r['id'] for r in db.execute(FREE_SQL, (C.now_ts(),)) if r['id'] not in passed), None)
            if n is None:
                return None, None, list(passed.values())
            old = claim_of(db, n)
            trees, work = inspection(db, n, who, old, checked.get(n))
            if work:
                reason = 'the lease of %s ended' % old['holder'] if old else 'nobody holds it'
                passed[n] = '#%d: %s, but %s has work' % (n, reason, '; '.join(work))
                continue
            if not trees:
                grant(db, n, who, lease, old, brief)
                return n, old if old and old['holder'] != who else None, list(passed.values())
        checked[n] = (old, trees, left_work(trees))


# ---------------------------------------------------------------- commands

def cmd_claim(args):
    pos, opts = C.parse(args, vals=('for', 'as', 'if-event'), bools=('next', 'take', 'brief', 'json'))
    if (len(pos) != (0 if opts.get('next') else 1) or (pos and not C.is_id(pos[0])) or (opts.get('next') and opts.get('take'))
            or ('if-event' in opts and (opts.get('next') or opts.get('take')))):
        raise C.UsageError(USAGE)
    lease = lease_minutes(opts['for']) if 'for' in opts else None
    who = W.known(opts.get('as'), 'a claim')
    db = C.connect()
    passed = []
    brief = {} if opts.get('brief') else None
    if pos:
        n = int(pos[0])
        old = claim_one(db, n, who, lease, opts.get('take'), brief, opts.get('if-event'))
    else:
        n, old, passed = claim_next(db, who, lease, brief)
    for x in passed:
        C.sys.stderr.write('trk: passed over %s\n' % x)
    if n is None:
        print('null' if opts.get('json') else '(no ready ticket is free)')
        raise C.CheckFailed()
    if brief is not None:
        from trk import reads
        db.close()
        return C.jprint(brief) if opts.get('json') else reads.print_worker_brief(brief)
    d = card(db, n)
    db.close()
    if opts.get('json'):
        return C.jprint(d)
    print('ok #%d is yours, %s, until %s: %s' % (n, who, C.timeline_when(d['until']), d['title']))
    if old:
        print('  before: %s, whose lease ended %s' % (old['holder'], C.timeline_when(old['until'])))
    for label, v in (('next', d['next_step']), ('it still waits for', d['waits_for'])):
        if v:
            print('  %s: %s' % (label, W.line(v, 200)))
    if d['mail']:
        print('  mail: %d for this ticket: trk inbox%s' % (d['mail'], ' --as ' + who if opts.get('as') else ''))
    for t in d['worktrees']:
        print('  open worktree: %s (%s, %s)' % (C.plain(t['path']), t['branch'] or 'no branch', t['holder']))


def card(db, n):
    """What an agent needs to start on ticket n."""
    w, c = db.execute('SELECT title, next_step FROM workstreams WHERE id=?', (n,)).fetchone(), claim_of(db, n)
    hold = db.execute('SELECT hold FROM (%s) WHERE id=?' % C.BACKLOG_SQL, (n,)).fetchone()
    return {'ws_id': n, 'title': W.line(w['title']), 'holder': c['holder'], 'until': c['until'], 'next_step': W.harmless(w['next_step']) or None,
            'waits_for': hold[0] if hold else None,
            'mail': db.execute("SELECT count(*) FROM events WHERE ws_id=? AND kind='tell' AND id>? AND actor<>?", (n, c['mail_seen'], c['holder'])).fetchone()[0],
            'worktrees': [{k: t[k] for k in ('path', 'branch', 'holder')} for t in open_trees(db, n)]}


def release_command(n, who, revision, run='trk'):
    """Copy only the release reviewed by this worker."""
    return '%s release %d --as %s --if-event %s' % (run, n, who, revision)


def cmd_release(args):
    pos, opts = C.parse(args, vals=('as', 'if-event', 'because'))
    expect, reason = opts.get('if-event'), opts.get('because', '').strip()
    if len(pos) != 1 or not C.is_id(pos[0]) or ('because' in opts and not reason):
        raise C.UsageError(USAGE)
    who = W.known(opts.get('as'), 'a guarded release') if expect is not None else W.whoami(opts.get('as'))[0]
    n = int(pos[0])
    db = C.connect()
    with C.Tx(db):
        old = claim_of(db, n)
        if old is None:
            raise C.TrkError('nobody holds #%d' % n)
        if expect is not None:
            check_lease(db, n, who, old, expect, recovery=bool(reason))
        if old['live'] and old['holder'] != who:
            raise C.TrkError('%s holds #%d until %s. The lead can review and run %s --because "reason"'
                             % (old['holder'], n, C.timeline_when(old['until']), release_command(n, old['holder'], C.row_revision(db, n))))
        if expect is None and (old['live'] or not reason) and reused_name(db, n, old['holder']):
            raise C.TrkError('reused name on #%d. Check the original assignment and use --if-event for a live claim or --because for an expired one' % n)
        C.update_row(db, 'claims', n, {'ended_at': C.now_ts()}, who, event=False)
        note = 'claim: %s -> none' % old['holder']
        C.add_event(db, n, None, who, C.default_session(), 'field', note + (' (' + C.safe(reason) + ')' if reason else ''))
        trees = open_trees(db, n)
    db.close()
    print('ok #%d is free' % n)
    for t in trees:
        print('  open worktree: %s (%s)' % (C.plain(t['path']), t['branch'] or 'no branch'))


def cmd_claims(args):
    pos, opts = C.parse(args, bools=('json',))
    if pos:
        raise C.UsageError(USAGE)
    db = C.connect()
    rows = [dict(r) for r in db.execute(
        "SELECT c.ws_id, w.title, c.holder, c.claimed_at, c.until, c.until>? AS live FROM claims c JOIN workstreams w ON w.id=c.ws_id "
        "WHERE c.ended_at IS NULL AND w.status NOT IN ('done','closed') ORDER BY live DESC, c.until, c.ws_id", (C.now_ts(),))]
    for r in rows:
        r['live'] = bool(r['live'])
        r['worktrees'] = [t['path'] for t in open_trees(db, r['ws_id'])]
    db.close()
    if opts.get('json'):
        return C.jprint(rows)
    for r in rows:
        print('#%d %s  %s %s  %s%s' % (r['ws_id'], W.line(r['holder'], 60), 'until' if r['live'] else 'LEASE ENDED', C.timeline_when(r['until']), W.line(r['title'], 60),
                                       '  ' + ' '.join(C.plain(p) for p in r['worktrees']) if r['worktrees'] else ''))
    if not rows:
        print('(no claims)')
