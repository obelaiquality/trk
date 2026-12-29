"""One optional comparison for a lead. This never changes the queue, buys work or grants a lease."""
import math
from contextlib import closing

from trk import claims, cli as C, roa
from trk.who import line


def age(now, stamp):
    try:
        return (C.parse_date(now) - C.parse_date(stamp)).days
    except (ValueError, TypeError):
        return None


def current(e):
    days = e['updated_days_ago']
    return days is not None and 0 <= days <= C.REVIEW_DAYS and e['hours'] and e['remaining_hours'] != 0


def estimate(i, now, factor, price):
    """Unpriced work can be compared on time alone. Do not mix that with priced work or partial cost records."""
    hours, actual = roa.num(i['roa_hours']), roa.num(i['actual_hours'])
    if not hours or hours <= 0 or not math.isfinite(hours):
        hours = None
    left = max(0, hours - actual) if hours and actual is not None else None
    cost = roa.num(i['cost'])
    partial = i['sessions'] != i['priced'] or (cost is not None and (cost < 0 or not math.isfinite(cost)))
    result = dict(item_id=i['id'], item=line(i['title']), hours=hours,
                  remaining_hours=left, cost_usd=None if partial else cost, score=None,
                  updated_days_ago=age(now, i['updated_at']), has_source=bool(i['source_link']))
    if (not current(result) or partial or i['roa_worth'] is None or i['roa_chance'] not in roa.PROB
            or not roa.num(factor) or factor <= 0 or not math.isfinite(factor)):
        return result
    # Use the same total cost as the portfolio. Working longer on a ticket cannot inflate its return.
    value, _, _ = roa.score(i['roa_worth'], i['roa_chance'], hours, i['roa_undo'], i['roa_know'],
                            i['roa_opens'], cost, price, factor)
    if math.isfinite(value):
        result.update(score=value, factor=factor)
    return result


def candidates(db, now, settings):
    """Keep at most one delivery estimate per free workstream. Experiments never inflate a delivery estimate."""
    factors = roa.load_state(db)['factors']
    actor = C.default_actor()
    rows = {r['id']: dict(r, title=line(r['title']), item_id=None, score=None, hours=None, cost_usd=None)
            for r in db.execute(claims.FREE_SQL, (now,))}
    # Released and never-claimed tickets can still have open worktrees.
    inspect = db.execute("""SELECT ws_id FROM claims WHERE ended_at IS NULL AND until<=? AND (holder<>? OR ?)
                            UNION SELECT ws_id FROM worktrees WHERE state='open'
                              AND ws_id NOT IN (SELECT ws_id FROM claims WHERE ended_at IS NULL)""",
                         (now, actor, C.config()['claim_renewal'] == 'ticket'))
    trees = {r[0]: claims.open_trees(db, r[0]) for r in inspect if r[0] in rows}
    questions = []
    sql = """SELECT i.*, w.category, w.outcome, w.next_step, count(s.session_id) sessions,
                    count(s.cost_usd) priced, sum(s.cost_usd) cost
             FROM items i JOIN workstreams w ON w.id=i.ws_id
             LEFT JOIN sessions s ON s.item_id=i.id AND (s.ws_id=i.ws_id OR s.ws_id IS NULL)
             WHERE i.status='open' AND i.kind IN ('todo','followup','review')
               AND i.ws_id IN (SELECT id FROM (%s))
             GROUP BY i.id ORDER BY i.id""" % claims.FREE_SQL
    for i in db.execute(sql, (now,)):
        row = rows[i['ws_id']]
        if i['due']:
            row['item_due'] = min(i['due'], row.get('item_due', i['due']))
        e = estimate(i, now, factors.get(i['category'] or '', 1.0), settings['roa_hour_value'])
        tag, _, stop = (i['effort'] or '').partition(':')
        if tag.strip().lower() == 'research':
            questions.append(dict(e, id=row['id'], priority=row['priority'], question=e['item'],
                                  age_days=age(now, i['created_at']), decision=line(i['outcome']),
                                  test=line(i['next_step']), stop=line(stop)))
        elif row['item_id'] is None or (e['score'] is not None and (row['score'] is None or e['score'] > row['score'])):
            row.update(e, outcome=line(i['outcome']))
    return rows, questions, trees


def protected(r):
    return r['priority'] == 'P1' or r['queue_rank'] or r['target_date'] or r.get('item_due')


def compare(rows, hurdle):
    if not rows:
        return None, 'No free ticket.'
    first = rows[0]
    if protected(first):
        return None, 'Keep the priority, manual rank or deadline.'
    if first['score'] is None:
        return None, 'Return unknown. Keep the queue until there is a current estimate.'
    peers = [r for r in rows[1:] if r['priority'] == first['priority'] and not protected(r)
             and (r['cost_usd'] is None) == (first['cost_usd'] is None) and r['score'] is not None
             and r['score'] >= hurdle and r['score'] > first['score']]
    if not peers:
        return None, 'No higher comparable return. Keep the queue.'
    return max(peers, key=lambda r: r['score']), 'Higher estimated return. Check the outcome and remaining costs before grooming.'


def research(questions, occupied, spare):
    """Show the oldest useful question that fits. If none fits, show the oldest deferral."""
    choices = []
    for q in questions:
        if not q['hours']:
            why = 'Set a time limit.'
        elif not q['decision']:
            why = 'Name the decision this can change.'
        elif not q['test'] or not q['stop']:
            why = 'Specify a test and stopping rule.'
        elif q['id'] in occupied:
            why = 'Use a different ticket for parallel work.'
        elif not current(q):
            why = 'Review the time limit.'
        else:
            choices.append(q)
            why = 'Needs spare time and independent resources.' if (q['remaining_hours'] or q['hours']) > spare else ''
        q.update(state='deferred' if why else 'consider', reason=why)
    oldest = min(choices or questions, key=lambda q: (q['state'] == 'deferred', -(q['age_days'] or 0), q['item_id']), default=None)
    return oldest, len({q['id'] for q in questions}) - int(bool(oldest and oldest['state'] == 'consider'))


def suggest(spare):
    settings = C.roa_settings()
    with closing(C.connect(readonly=True)) as db:
        db.execute('BEGIN')
        tickets, questions, trees = candidates(db, C.now_ts(), settings)
    # As in claim --next, look at unfinished work outside the database transaction.
    busy = {n for n, paths in trees.items() if paths and claims.left_work(paths)}
    rows = [r for n, r in tickets.items() if n not in busy]
    questions = [q for q in questions if q['id'] not in busy]
    first = rows[0] if rows else None
    alt, reason = compare(rows, settings['roa_hurdle'])
    experiment, delayed = research(questions, {r['id'] for r in (first, alt) if r}, spare)
    return dict(first=first, alternative=alt, research=experiment, reason=reason,
                unknown=sum(r['score'] is None for r in rows), research_deferred=delayed)


def preview(args):
    pos, opts = C.parse(args, vals=('spare-hours',), bools=('suggest', 'json'))
    try:
        spare = float(opts.get('spare-hours', 0))
    except ValueError:
        spare = -1
    if pos or not opts.get('suggest') or not math.isfinite(spare) or spare < 0:
        raise C.UsageError('usage: trk groom --suggest [--spare-hours HOURS] [--json]')
    result = suggest(spare)
    if opts.get('json'):
        return C.jprint(result)
    for name in ('first', 'alternative'):
        r = result[name]
        if r:
            detail = 'return unknown'
            if r['score'] is not None:
                time = '%g h left' % r['remaining_hours'] if r['remaining_hours'] is not None else '%g h estimate' % r['hours']
                cost = 'time only' if r['cost_usd'] is None else '$%g recorded' % r['cost_usd']
                detail = 'item:%s, return %.3g, %s, %s' % (r['item_id'], r['score'], time, cost)
            print('%s  #%d [%s] %s  (%s)' % (name.capitalize(), r['id'], r['priority'], r['title'], detail))
            if r['score'] is not None:
                print('  %s  %s' % (r['item'], r['outcome']))
    print('%s  Unknown returns %d.' % (result['reason'], result['unknown']))
    q = result['research']
    if q:
        limit = '%g h limit' % q['hours'] if q['hours'] else 'time unknown'
        print('Research  #%d item:%d, %s, %s, age %s d  %s' %
              (q['id'], q['item_id'], q['state'], limit, q['age_days'], q['question']))
        print('  %s  %s  %s' % (q['decision'], q['test'], q['stop']))
        print('  %s  Deferred %d.' % (q['reason'] or 'Check independent capacity.', result['research_deferred']))
