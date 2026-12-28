"""Evidence for applying a current learned fact. One native event per observation."""
import json
from contextlib import closing

from trk import cli as C, facts, who as W

OUTCOMES = ('applied', 'contradicted', 'unclear')
USAGE = ('usage: trk lesson ID FACT applied|contradicted|unclear proof=".." [--if-event eID] [--as NAME] [--json]\n'
         '       trk lesson summary [FACT] [--json]')
# A completed task can still supply evidence. A communications or data boundary takes precedence.


def visible_facts(db, rows):
    """Filter before matching, so a private source cannot influence a brief through word counts."""
    allowed = {r[0] for r in db.execute('SELECT w.id FROM workstreams w WHERE ' + C.SHARE_SQL)}
    return [f for f in rows if f['ws_id'] is None or f['ws_id'] in allowed]


def current(db, ids=None):
    sql = "SELECT * FROM facts WHERE kind='learned' AND " + facts.CURRENT
    if ids is not None:
        sql += ' AND id IN (%s)' % ','.join('?' for _ in ids)
    rows = db.execute(sql + ' ORDER BY part, id', ids or ())
    return {f['id']: f for f in visible_facts(db, rows) if W.harmless(f['proof'])}


def active(db, wid):
    return db.execute("SELECT 1 FROM workstreams w WHERE w.id=? AND w.status NOT IN ('done','closed') AND " + C.SHARE_SQL, (wid,)).fetchone()


def observations(db, ids, target=None):
    """Read only the dedicated kind. A pasted note is never an observation."""
    sql = """SELECT e.id, e.ws_id, e.actor, e.text FROM events e WHERE e.kind='lesson' AND e.item_id IS NULL
             AND e.ws_id IN (SELECT w.id FROM workstreams w WHERE %s)""" % C.SHARE_SQL
    if target is not None:
        sql += ' AND e.ws_id=?'
    for e in db.execute(sql + ' ORDER BY e.id DESC', (target,) if target is not None else ()):
        try:
            item = json.loads(e['text'])
        except (ValueError, TypeError, RecursionError):
            continue
        if not isinstance(item, dict) or type(item.get('fact')) is not int or item['fact'] not in ids:
            continue
        if item.get('outcome') not in OUTCOMES or not isinstance(item.get('proof'), str) or not W.harmless(item['proof']):
            continue
        yield dict(fact=item['fact'], target=e['ws_id'], ref=C.event_ref(e['id']), actor=W.line(e['actor'], 60),
                   outcome=item['outcome'], proof=W.line(item['proof'], 300))


def latest(db, selected):
    """One result per target and fact version. Older evidence remains in the timeline."""
    by_fact = {fid: {} for fid in selected}
    for r in observations(db, selected):
        by_fact[r['fact']].setdefault(r['target'], r)
    return by_fact


def for_brief(db, wid, few):
    """Only facts already selected by strong_facts. Do not expand a brief into a history."""
    from trk.reads import MAX_FACTS
    ids = list(dict.fromkeys(f['id'] for f in few if f['kind'] == 'learned'))[:MAX_FACTS]
    if not ids or not active(db, wid):
        return []
    selected = current(db, ids)
    by_fact = latest(db, selected)
    rows = []
    for fid in ids:
        if fid not in selected:
            continue
        results = by_fact[fid].values()
        last = next(iter(results), None)
        label = last and '%s on #%d' % (last['outcome'], last['target'])
        # One later success on another target cannot erase a counterexample.
        contrary = next((r for r in results if r['outcome'] == 'contradicted'), None)
        if contrary and contrary != last:
            label += ', contradicted on #%d (%s)' % (contrary['target'], contrary['ref'])
        row = dict(fact=fid, source=selected[fid]['ws_id'], proof=W.line(selected[fid]['proof']),
                   last=label, ref=last and last['ref'])
        if contrary:
            row['counterexample'] = dict(target=contrary['target'], ref=contrary['ref'], proof=W.line(contrary['proof']))
        rows.append(row)
    return rows


def summary(db, fid=None):
    selected = current(db, [fid] if fid else None)
    if fid and not selected:
        raise C.TrkError('no visible current learned fact f%d' % fid)
    by_fact = latest(db, selected)
    rows = []
    for key, f in selected.items():
        results, source = by_fact[key], f['ws_id']
        if not results and not fid:
            continue
        counts = dict.fromkeys(OUTCOMES, 0)
        for target, r in results.items():
            if target != source:
                counts[r['outcome']] += 1
        row = dict(fact=key, part=W.line(f['part']), text=W.line(f['text'], 300), source=source,
                   source_result=results.get(source, {}).get('outcome'),
                   other_targets=counts if source else dict.fromkeys(OUTCOMES, 0), unlinked=0 if source else len(results))
        if not source:
            row['unlinked_results'] = counts
        if fid:
            row.update(proof=W.line(f['proof'], 300), results=list(results.values()))
        rows.append(row)
    return rows


def record(db, wid, fid, outcome, proof, actor, expect=None):
    """Caller holds the write lock. Retrying even an older observation cannot undo a correction."""
    if not active(db, wid) or not current(db, [fid]):
        raise C.TrkError('use an active visible workstream and a current visible learned fact')
    entry = dict(fact=fid, outcome=outcome, proof=proof)
    for old in observations(db, {fid}, wid):
        if all(old[k] == v for k, v in entry.items()):
            return dict(target=wid, fact=fid, outcome=outcome, ref=old['ref'], duplicate=True)
    C.check_revision(db, wid, expect, actor)
    eid = C.add_event(db, wid, None, actor, C.default_session(), 'lesson', json.dumps(entry, ensure_ascii=False))
    return dict(target=wid, fact=fid, outcome=outcome, ref=C.event_ref(eid), duplicate=False)


def number(s):
    if not C.is_id(s) or len(s) > 19 or not 0 < int(s) < 2**63:
        raise C.UsageError(USAGE)
    return int(s)


def cmd_lesson(args):
    pos, opts = C.parse(args, vals=('as', 'if-event'), bools=('json',))
    if pos[:1] == ['summary'] and len(pos) <= 2 and 'as' not in opts and 'if-event' not in opts:
        fid = number(pos[1].removeprefix('f')) if len(pos) == 2 else None
        with closing(C.connect(readonly=True)) as db:
            db.execute('BEGIN')
            rows = summary(db, fid)
        if opts.get('json'):
            return C.jprint({'lessons': rows})
        if not rows:
            return print('(no reported results on current learned facts)')
        for row in rows:
            print('f%d %s  %s' % (row['fact'], row['part'], row['text']))
            label = ('source #%d %s, other tasks' % (row['source'], row['source_result'] or 'no result recorded')
                     if row['source'] else 'no linked source')
            counts = row.get('unlinked_results', row['other_targets'])
            print('  %s  %s' % (label, ', '.join('%s %d' % x for x in counts.items())))
            if fid:
                print('  proof %s' % row['proof'])
                for r in row['results']:
                    print('  %s #%d %s %s  %s' % (r['ref'], r['target'], r['actor'], r['outcome'], r['proof']))
        return
    if len(pos) != 4 or pos[2] not in OUTCOMES or not pos[3].startswith('proof='):
        raise C.UsageError(USAGE)
    wid, fid = number(pos[0]), number(pos[1].removeprefix('f'))
    proof = ' '.join(W.harmless(pos[3][6:]).split())
    if not proof or len(proof) > 300:
        raise C.UsageError('proof must have 1 to 300 characters. Name the test or observation.')
    actor = W.known(opts.get('as'), 'lesson')
    with closing(C.connect()) as db, C.Tx(db):
        receipt = record(db, wid, fid, pos[2], proof, actor, opts.get('if-event'))
    if opts.get('json'):
        return C.jprint(receipt)
    print('%s %s #%d f%d %s' % ('already recorded' if receipt['duplicate'] else 'ok', receipt['ref'], wid, fid, pos[2]))
