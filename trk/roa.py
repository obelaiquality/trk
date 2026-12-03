"""Return on attention (RoA): score, call, budget line and the weekly estimate note. Python 3.9+ stdlib only.

Pure functions over a sqlite connection and plain settings. Nothing here imports trk.cli (cli imports this lazily).
Formula (see docs/ROA.md):  RoA = F * (P*(V+O) - (1-P)*D) / (A + T/H)
"""
import json

PROB = {'unlikely': 0.3, 'maybe': 0.5, 'likely': 0.8}
DOWNSIDE = {'easy': 0.0, 'costly': 0.3, 'one-way': 1.0}
FEEDBACK = {'day': 1.0, 'week': 0.8, 'month': 0.6, 'later': 0.4}
DEFAULTS = {'roa_hour_value': 100.0, 'roa_budget_hours': 20.0, 'roa_hurdle': 1.0}
OVER_LIMIT = 1.5      # hours used above this multiple of the estimate: over the limit
LEARN_MIN = 5         # done items with both hours before a note is shown
LEARN_CLAMP = (0.5, 3.0)
LEARN_QUIET = (0.8, 1.25)  # a factor inside this band is not worth a note
NOTE_KEY = 'roa'      # notes key: {"factors": {category: f}, "seen": {category: n}}


def num(v):
    """A real number, or None: a crafted database can hold text in a REAL column (no STRICT tables)."""
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v else None


def hrs(x):
    """One decimal, without a trailing .0 (a budget of 20 prints as 20)."""
    s = fmt(x)
    return s[:-2] if s.endswith('.0') else s


def fmt(x):
    """One decimal; never '-0.0'."""
    s = '%.1f' % x
    return '0.0' if s == '-0.0' else s


def score(worth, chance, hours, undo=None, know=None, opens=0, tokens_usd=0.0, hour_value=100.0, factor=1.0):
    """-> (score, cost_hours). Unrounded. cost_hours is A + T/H with A = hours * factor."""
    p = PROB[chance]
    v = float(worth)
    d = DOWNSIDE[undo or 'easy'] * v
    f = FEEDBACK[know or 'week']
    ret = p * (v + (opens or 0)) - (1 - p) * d
    cost = float(hours) * factor + float(tokens_usd or 0) / hour_value
    return (f * ret / cost if cost > 0 else 0.0), cost, ret


def load_state(db):
    r = db.execute("SELECT body FROM notes WHERE key=?", (NOTE_KEY,)).fetchone()
    try:
        st = json.loads(r[0]) if r and r[0] else {}
    except ValueError:
        st = {}
    if not isinstance(st, dict):
        st = {}
    for k in ('factors', 'seen'):
        if not isinstance(st.get(k), dict):
            st[k] = {}
    return st


def save_state(db, st):
    db.execute("INSERT OR REPLACE INTO notes(key, body, ord) VALUES(?, ?, 97)",
               (NOTE_KEY, json.dumps(st, sort_keys=True, separators=(',', ':'))))


def portfolio(db, settings):
    """Ranked list of scored open items, the call for each, the budget line and the unscored count."""
    hv, budget, hurdle = settings['roa_hour_value'], settings['roa_budget_hours'], settings['roa_hurdle']
    factors = load_state(db)['factors']
    spend = {r[0]: r[1] or 0.0 for r in db.execute(
        'SELECT item_id, SUM(cost_usd) FROM sessions WHERE item_id IS NOT NULL GROUP BY item_id')}
    rows, unscored = [], 0
    q = ("SELECT i.*, w.title AS ws_title, w.category AS category FROM items i LEFT JOIN workstreams w ON w.id=i.ws_id "
         "WHERE i.status IN ('open','waiting') AND (w.id IS NULL OR (w.parked=0 AND w.status NOT IN ('done','closed','parked'))) "
         "ORDER BY i.id")
    for i in db.execute(q):
        if i['roa_worth'] is None or i['roa_chance'] is None or i['roa_hours'] is None:
            unscored += 1
            continue
        if i['roa_worth'] not in (1, 3, 10, 30, 100) or i['roa_chance'] not in PROB or num(i['roa_hours']) is None \
                or i['roa_hours'] <= 0 or i['roa_undo'] not in DOWNSIDE or i['roa_know'] not in FEEDBACK:
            continue  # a value the write path would have refused
        fac = factors.get(i['category'] or '', 1.0)
        tok = spend.get(i['id'], 0.0)
        s, cost, ret = score(i['roa_worth'], i['roa_chance'], i['roa_hours'], i['roa_undo'], i['roa_know'],
                             i['roa_opens'], tok, hv, fac)
        rows.append({'id': i['id'], 'title': i['title'], 'ws_id': i['ws_id'], 'ws_title': i['ws_title'],
                     'category': i['category'], 'score_raw': s, 'ret': ret, 'cost_hours': cost,
                     'worth': i['roa_worth'], 'chance': i['roa_chance'], 'hours_est': round(i['roa_hours'], 1),
                     'factor': fac, 'tokens_usd': round(tok, 1), 'actual_hours': num(i['actual_hours']),
                     'over_limit': over_limit(i['actual_hours'], i['roa_hours'])})
    rows.sort(key=lambda r: (-r['score_raw'], r['title'].lower(), r['id']))
    used, full = 0.0, False
    for r in rows:
        if r['ret'] <= 0 or r['score_raw'] < hurdle:
            r['call'] = 'Cut'
        elif not full and used + r['cost_hours'] <= budget + 1e-9:
            r['call'] = 'Fund'
            used += r['cost_hours']
        else:
            full = True  # strict ranking: once one does not fit, everything below it that clears the hurdle is Later
            r['call'] = 'Later'
        r['score'] = round(r['score_raw'], 1) + 0.0
        r['hours'] = round(r['cost_hours'], 1)
        if r['actual_hours'] is not None:
            r['actual_hours'] = round(r['actual_hours'], 1)
        del r['score_raw'], r['ret'], r['cost_hours']
    return {'rows': rows, 'budget': {'used': round(used, 1), 'limit': round(budget, 1), 'hurdle': hurdle, 'hour_value': hv},
            'unscored': unscored}


def over_limit(actual, estimate):
    a, e = num(actual), num(estimate)
    return a is not None and e is not None and a > OVER_LIMIT * e


def median(xs):
    xs = sorted(xs)
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0


def learn(db):
    """Proposals: [{category, factor, n, text, ask}] per category with >= LEARN_MIN done items (not under a closed
    workstream: closed is not delivered work) that have both roa_hours and actual_hours, when the clamped median of actual/estimate is outside LEARN_QUIET. A category already
    answered (accepted or dismissed) stays quiet until LEARN_MIN more items have closed."""
    st = load_state(db)
    by = {}
    for r in db.execute("SELECT w.category, i.roa_hours, i.actual_hours FROM items i JOIN workstreams w ON w.id=i.ws_id "
                        "WHERE i.status='done' AND w.status <> 'closed' AND i.roa_hours > 0 AND i.actual_hours IS NOT NULL "
                        "AND w.category IS NOT NULL"):
        if num(r[1]) is not None and num(r[2]) is not None and r[1] > 0:
            by.setdefault(r[0], []).append(r[2] / r[1])
    out = []
    for cat in sorted(by):
        ratios = by[cat]
        n = len(ratios)
        if n < LEARN_MIN:
            continue
        seen = st['seen'].get(cat)
        if seen is not None and n < seen + LEARN_MIN:
            continue
        f = min(max(median(ratios), LEARN_CLAMP[0]), LEARN_CLAMP[1])
        if LEARN_QUIET[0] <= f <= LEARN_QUIET[1]:
            continue
        f = round(f, 1)
        how = '%s× longer than' % fmt(f) if f > 1 else '%s× as long as' % fmt(f)
        out.append({'category': cat, 'factor': f, 'n': n,
                    'text': 'Your %s items took %s you guessed (%d items).' % (cat, how, n),
                    'ask': 'Plan %s× your guess for %s from now on?' % (fmt(f), cat)})
    return out


def answer(db, category, action):
    """Accept stores the factor; Dismiss only records that the category was answered. Returns the event text.
    Caller owns the transaction and logs the event."""
    if action not in ('accept', 'dismiss'):
        raise ValueError('action must be accept or dismiss')
    p = next((x for x in learn(db) if x['category'] == category), None)
    if p is None:
        raise ValueError('no estimate note for %r' % category)
    st = load_state(db)
    st['seen'][category] = p['n']
    if action == 'accept':
        st['factors'][category] = p['factor']
    save_state(db, st)
    return 'roa learn: %s factor %s× for %s (%d items)' % (
        'accepted' if action == 'accept' else 'dismissed', fmt(p['factor']), category, p['n'])
