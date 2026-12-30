"""One read-only view of a worker's activity. Show references, never task or event text."""
import hashlib
import json
import os
import shutil
import textwrap
from collections import Counter

from trk import attention, cli as C, who as W
from trk.session_usage import _stamp


def _boundary(value):
    stamp = _stamp(value)
    return value if len(value) > 10 else stamp + 'T00:00:00Z'


def _board(db):
    path = next(r[2] for r in db.execute('PRAGMA database_list') if r[1] == 'main')
    try:
        info = os.stat(path)
        if info.st_ino and os.path.samestat(info, os.stat(C.db_path())):
            return hashlib.sha256(json.dumps([path, info.st_dev, info.st_ino]).encode()).hexdigest()
    except OSError:
        pass
    return None


def _checks(db, wid, worker, since, until):
    """A later correction by any worker wins. A repeated check cannot create another delivery."""
    seen = merged = issue = None
    last, confirmations, transitions = {}, {}, {}
    withdrawn = set()
    for row in db.execute("""
        SELECT c.id,c.ref_id,c.actor,c.ts,c.verdict,c.prev_state,c.state,c.raw_state,
               r.kind,r.state AS current_state,r.ref=c.ref AND r.raw_state IS c.raw_state AS matches,
               trim(c.via)<>'' AS documented
        FROM checks c LEFT JOIN refs r ON r.id=c.ref_id AND r.ws_id=c.ws_id
        WHERE c.ws_id=? AND c.ts>=? ORDER BY c.id""", (wid, since)):
        here = row['actor'] == worker and (until is None or row['ts'] < until)
        ref = row['ref_id']
        if not here and ref not in last:
            continue
        last[ref] = row
        if row['state'] != 'done':
            if ref in confirmations or row['verdict'] == 'reopened':
                withdrawn.add(ref)
            confirmations.pop(ref, None)
            transitions.pop(ref, None)
        elif here and row['documented']:
            withdrawn.discard(ref)
            confirmations[ref] = row['id']
            if (row['kind'] == 'change' and row['prev_state'] in ('open', 'in_review', 'blocked')
                    and row['verdict'] == 'changed' and (row['raw_state'] or '').lower() == 'merged'):
                transitions[ref] = row['id']
    for ref, row in sorted(last.items(), key=lambda pair: pair[1]['id']):
        if not row['matches'] or row['current_state'] != row['state'] or ref in withdrawn:
            issue = (row['id'], 'recheck')
        elif row['state'] == 'blocked':
            issue = (row['id'], 'blocked')
        elif ref in confirmations:
            if ref in transitions and (row['raw_state'] or '').lower() == 'merged':
                merged = (transitions[ref], 'merge observed')
            seen = (confirmations[ref], 'checked')
    return issue or merged or seen or (None, 'unknown')


def _row(db, worker, start, end, event):
    n, status, stage = event['id'], event['status'], event['stage']
    check, evidence = _checks(db, n, worker, start, end)
    state = status
    if status == 'closed':
        state = 'retired'
    elif status == 'done':
        state = 'verified' if stage == 'verified' and evidence in ('checked', 'merge observed') else 'unconfirmed'
    if evidence in ('recheck', 'blocked') or event['changed_later']:
        state = 'recheck'
    holder = event['holder']
    decisions = [r[0] for r in db.execute(
        "SELECT id FROM decisions WHERE ws_id=? AND status='open' ORDER BY id", (n,))]
    approvals = [r[0] for r in db.execute(
        "SELECT id FROM approvals WHERE ws_id=? AND status='pending' ORDER BY id", (n,))]
    critical = attention.pending(db, n)
    # A project may route a human decision by stage alone, without adding a question row.
    review_needed = stage == 'decision' or bool(decisions or approvals)
    if state == 'verified' and (review_needed or event['dependencies']):
        state = 'recheck'
    return dict(ws_id=n, state=state, current_status=status, stage=stage, open_decisions=decisions,
                review_needed=review_needed,
                pending_approvals=approvals, dependencies=event['dependencies'],
                critical=list(map(C.event_ref, critical)), fetch=attention.fetch(critical),
                inspect=C.as_run('trk show %d --full' % n),
                activity=C.event_ref(event['last_event']), revision=C.row_revision(db, n),
                handback=event['handback'] and C.event_ref(event['handback']),
                delivery=event['delivery'] and C.event_ref(event['delivery']),
                holder=holder if W.NAME.fullmatch(holder or '') else None,
                check_id=check, evidence=evidence,
                brief=C.as_run('trk brief %d --as %s' % (n, worker)))


def review(db, worker, since, until=None):
    """One consistent snapshot. Restrict visibility before grouping. Holds and ownership are current."""
    start, end = _boundary(since), _boundary(until) if until is not None else None
    if end is not None and end <= start:
        raise C.UsageError('--until must be later than --since')
    events = db.execute(f"""
        WITH work AS (
            SELECT e.ws_id,max(e.id) AS last_event,
                   max(CASE WHEN e.kind='handback' THEN e.id END) AS handback,
                   max(CASE WHEN e.kind='delivery' THEN e.id END) AS delivery
            FROM events e WHERE e.actor=? AND e.ts>=? AND (? IS NULL OR e.ts<?) AND e.ws_id IS NOT NULL
            GROUP BY e.ws_id)
        SELECT w.id,w.status,w.stage,work.last_event,work.handback,work.delivery,c.holder,
               (SELECT count(*) FROM dependencies d LEFT JOIN workstreams bw ON bw.id=d.blocked_by_ws
                WHERE d.ws_id=w.id AND {C.OPEN_DEP_SQL}) AS dependencies,
               ? IS NOT NULL AND EXISTS (
                   SELECT 1 FROM events x WHERE x.ws_id=w.id AND x.ts>=? AND x.kind IN ('status','closed')
               ) AS changed_later
        FROM work JOIN workstreams w ON w.id=work.ws_id
        LEFT JOIN claims c ON c.ws_id=w.id AND c.ended_at IS NULL AND c.until>?
        WHERE {C.SHARE_SQL}""", (worker, start, end, end, end, end, C.now_ts()))
    tickets = [_row(db, worker, start, end, r) for r in events]
    tickets.sort(key=lambda r: (not r['review_needed'], not r['critical'],
                                r['state'] != 'recheck', not r['dependencies'], -r['ws_id']))
    return dict(read_only=True, board=_board(db), worker=worker, since=start, until=end,
                total=len(tickets), tickets=tickets,
                review_needed=sum(t['review_needed'] for t in tickets),
                counts=dict(Counter(t['state'] for t in tickets)),
                decisions=sum(len(t['open_decisions']) for t in tickets),
                approvals=sum(len(t['pending_approvals']) for t in tickets),
                merge_transitions=sum(t['evidence'] == 'merge observed' and t['state'] == 'verified' for t in tickets),
                remaining_budget=None)


def show(result):
    width = max(40, shutil.get_terminal_size().columns)
    print('%d tickets · %d for review' % (result['total'], result['review_needed']))
    for t in result['tickets']:
        bits = ['#%s' % t['ws_id'], t['state']]
        if t['stage'] == 'decision' and not (t['open_decisions'] or t['pending_approvals']):
            bits.append('awaiting decision')
        bits.extend('decision %d' % n for n in t['open_decisions'])
        bits.extend('approval %d' % n for n in t['pending_approvals'])
        if t['dependencies']:
            bits.append('open dependencies %d' % t['dependencies'])
        bits.append(t['activity'])
        for key in ('handback', 'delivery'):
            if t[key] and t[key] != t['activity']:
                bits.append(key + ' ' + t[key])
        if t['check_id']:
            bits.append('check %d' % t['check_id'])
        if t['holder']:
            bits.append('@' + t['holder'])
        print(textwrap.fill(' · '.join(bits), width, subsequent_indent='  ', break_long_words=False))
        if t['review_needed'] or t['state'] == 'recheck':
            print('  ' + t['inspect'])
        if t['fetch']:
            print('  ' + t['fetch'])
    print('Verified with merge changes %d' % result['merge_transitions'])
    print('Current holds and owners. Budget unknown.')
    print('Open a ticket with ' + C.as_run('trk show N') + '.')
