"""One worker's board references. Never move a cursor or inspect a checkout."""
from contextlib import closing
import os

from trk import attention, claims, cli as C, mail, who as W

LIMIT = 8
NOTICE = ('Read-only preview. A different name cannot recover previous ownership. '
          'Check the original worker name after an account switch. Claim before starting new or expired work.')
# Rank open message holds before limiting the page, even after the reader saw the message.
OWN = f"""
SELECT c.ws_id, c.until>? AS live, b.hold IS NOT NULL OR w.stage IS 'decision'
       OR EXISTS(SELECT 1 FROM approvals a WHERE a.ws_id=w.id AND a.status='pending') AS held,
       (SELECT count(*) FROM dependencies d LEFT JOIN workstreams bw ON bw.id=d.blocked_by_ws
        WHERE d.ws_id=w.id AND {C.OPEN_DEP_SQL}) AS dependencies,
       EXISTS(SELECT 1 FROM ({attention.HOLDS_SQL}) h WHERE h.ws_id=w.id) AS urgent
FROM claims c JOIN workstreams w ON w.id=c.ws_id JOIN ({C.BACKLOG_SQL}) b ON b.id=c.ws_id
WHERE c.holder=? AND c.ended_at IS NULL AND {C.SHARE_SQL}
ORDER BY urgent DESC, held DESC, live DESC, c.until, c.ws_id LIMIT ?"""

# A takeover replaces the lease row. A registered tree is a reason to look, never proof of ownership.
DETACHED = f"""
SELECT DISTINCT t.ws_id, c.until>? AS busy
FROM worktrees t JOIN workstreams w ON w.id=t.ws_id
LEFT JOIN claims c ON c.ws_id=w.id AND c.ended_at IS NULL
WHERE t.state='open' AND t.holder=? AND (c.holder IS NULL OR c.holder<>?)
 AND NOT {C.HIDDEN_SQL} AND {C.SHARE_SQL}
ORDER BY busy DESC, t.ws_id LIMIT ?"""


def _ticket(db, wid, worker):
    tree = db.execute("SELECT 1 FROM worktrees WHERE ws_id=? AND state='open' LIMIT 1", (wid,)).fetchone()
    return dict(ws_id=wid, open_worktree=bool(tree), brief=C.as_run('trk brief %d --as %s' % (wid, worker)))


def _claim(db, row, worker):
    wid = row['ws_id']
    critical = attention.pending(db, wid, limit=LIMIT + 1)
    decisions = [r[0] for r in db.execute(
        "SELECT id FROM decisions WHERE ws_id=? AND status='open' ORDER BY id LIMIT ?", (wid, LIMIT + 1))]
    return dict(_ticket(db, wid, worker), live=bool(row['live']), held=bool(row['held']), dependencies=row['dependencies'],
                revision=C.row_revision(db, wid), open_decisions=decisions[:LIMIT], more_decisions=len(decisions) > LIMIT,
                critical=list(map(C.event_ref, critical[:LIMIT])), more_critical=len(critical) > LIMIT,
                fetch=attention.fetch(critical[:LIMIT]))


def snapshot(db, worker):
    """The caller owns a read transaction. All lease comparisons use the same instant."""
    now = C.now_ts()
    owned = db.execute(OWN, (now, worker, LIMIT + 1)).fetchall()
    detached = db.execute(DETACHED, (now, worker, worker, LIMIT + 1)).fetchall()
    recent = mail.new_for(db, worker, recent_limit=LIMIT + 1, now=now)
    first = db.execute(claims.FREE_SQL + ' LIMIT 1', (now,)).fetchone()
    return dict(read_only=True, notice=NOTICE,
                claims=[_claim(db, r, worker) for r in owned[:LIMIT]], more_claims=len(owned) > LIMIT,
                detached=[dict(ws_id=n, busy=bool(busy), inspect=C.as_run('trk wt %d' % n))
                          for n, busy in detached[:LIMIT]], more_detached=len(detached) > LIMIT,
                recent=[dict(ref=C.event_ref(e['id']), kind=e['kind'], ws_id=e['ws_id']) for e in recent[:LIMIT]],
                more_mail=len(recent) > LIMIT, fetch=attention.fetch([e['id'] for e in recent[:LIMIT]]),
                next=_ticket(db, first['id'], worker) if first else None)


def _print(d):
    print(d['notice'])
    if not d['claims']:
        print('No visible claims for this name.')
    for r in d['claims']:
        print('#%d %s %s%s · %s' % (r['ws_id'], 'active' if r['live'] else 'expired', r['revision'],
                                     ' · on hold' if r['held'] else '', r['brief']))
        if r['dependencies']:
            print('  Open dependencies %d' % r['dependencies'])
        if r['open_decisions']:
            print('  Open decisions ' + ', '.join(map(str, r['open_decisions'])) + (' and more' if r['more_decisions'] else ''))
        if r['fetch']:
            print('  Review stops · ' + r['fetch'] + (' (more pending)' if r['more_critical'] else ''))
        if r['open_worktree']:
            print('  Open worktree. Check local changes before resuming.')
    if d['more_claims']:
        print('More claims exist for this name.')
    for r in d['detached']:
        print('#%d worktree without your claim%s · %s' % (r['ws_id'], ' (another active lease)' if r['busy'] else '', r['inspect']))
    if d['more_detached']:
        print('More worktrees exist without your claim.')
    if d['fetch']:
        print('Recent unread mail · ' + d['fetch'] + (' (more pending)' if d['more_mail'] else ''))
    if d['next']:
        print('Queue preview only · ' + d['next']['brief'])
        if d['next']['open_worktree']:
            print('An open worktree may prevent a claim. Its files have not been checked.')


def cmd_resume(args):
    pos, opts = C.parse(args, vals=('as', 'since', 'until'), bools=('json',))
    # Project wrappers may translate --as to TRK_ACTOR for all subcommands.
    name = opts.get('as') or (C.prog() and os.environ.get('TRK_ACTOR'))
    if pos or not name or ('until' in opts and 'since' not in opts):
        raise C.UsageError('usage: trk resume --as NAME [--since UTC [--until UTC]] [--json]')
    worker = W.checked(name, '--as')
    with closing(C.connect(readonly=True)) as db:
        db.execute('BEGIN')
        if 'since' in opts:
            from trk import shift
            result = shift.review(db, worker, opts['since'], opts.get('until'))
            return C.jprint(result) if opts.get('json') else shift.show(result)
        result = snapshot(db, worker)
    return C.jprint(result) if opts.get('json') else _print(result)
