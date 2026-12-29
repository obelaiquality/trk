"""Read-only sweep findings. A delivery prompts a review, never a release."""
import json
from itertools import islice

from trk import cli


def key(value):
    """Compare the entire deliverable name, preserving punctuation and numbers."""
    return ' '.join((value or '').split()).casefold()


def decode(text):
    try:
        event = json.loads(text)
        return event if isinstance(event, dict) else {}
    except (TypeError, ValueError, RecursionError):
        return {}


def _deliveries(db, source=None):
    # Use the kind index. Ordinary notes and item events cannot prove delivery.
    query = """SELECT e.ws_id, e.text FROM events e JOIN workstreams w ON w.id=e.ws_id
        WHERE e.kind='delivery' AND e.item_id IS NULL AND w.status<>'closed' AND """ + cli.SHARE_SQL
    rows = db.execute(query) if source is None else db.execute(query + ' AND e.ws_id=?', (source,))
    delivered = {}
    for source, text in rows:
        event = decode(text)
        name, proof = event.get('key'), event.get('proof')
        if isinstance(name, str) and key(name) and isinstance(proof, str) and proof.strip():
            confirmed = delivered.setdefault(key(name), set())
            if isinstance(event.get('refs'), list):
                confirmed.update((source, r) for r in event['refs'] if isinstance(r, str) and r)
    return delivered


def links(db, ticket=None):
    """One snapshot, in queue order. Project IDs and state only, even on the source."""
    from trk.waits import changed, registrations
    if not db.execute("SELECT 1 FROM events WHERE kind='wait_for' LIMIT 1").fetchone():
        return
    sources = None
    for w, plan in registrations(db):
        source, n, name = plan['source'], w['id'], plan['key']
        if ticket is not None and ticket not in (source, n):
            continue
        if sources is None:
            sources = dict(db.execute('SELECT w.id,w.status FROM workstreams w WHERE ' + cli.SHARE_SQL))
            delivered = _deliveries(db)
        if source not in sources or source == n or name != key(w['waiting_on']):
            continue
        state = 'awaiting receipt'
        if (source, plan['ref']) in delivered.get(name, ()):
            state = 'receipt held'
        elif sources[source] in ('done', 'closed'):
            state = 'source ended'
        elif changed(db, w, plan):
            state = 'ticket changed'
        elif ticket is None:
            continue
        yield dict(ticket=n, source=source, binding=cli.event_ref(w['binding']), state=state)


def _waits(db, tickets=None):
    """One pass over current waits. When reading a saved report, recheck just the listed targets."""
    from trk.waits import changed, valid_plan
    delivered = {} if tickets else _deliveries(db)
    where = "w.stage='integration'"
    if delivered or tickets:
        where += " OR (NOT " + cli.HIDDEN_SQL + " AND w.waiting_on<>'')"
    args = tuple(tickets or ())
    if args:
        where = 'w.id IN (%s) AND (%s)' % (','.join('?' for _ in args), where)
    rows = db.execute("""SELECT * FROM (SELECT w.*, e.id AS binding, e.text AS plan FROM workstreams w
        LEFT JOIN events e ON e.id=(SELECT MAX(id) FROM events WHERE ws_id=w.id AND item_id IS NULL AND kind='wait_for')
        WHERE (""" + where + ') AND ' + cli.SHARE_SQL + ') ORDER BY ' + cli.QUEUE_ORDER_SQL, args)
    sources, receipts = {}, {}
    for w in rows:
        i, name, p = w['id'], key(w['waiting_on']), decode(w['plan'])
        managed = w['stage'] == 'integration' and p.get('key') == name
        source, ref = p.get('source'), p.get('ref')
        bound = managed and type(source) is int and isinstance(ref, str) and ref
        if bound and (source == i or not 0 < source < 2**63):
            continue
        if tickets:
            # Only legacy name-only holds need receipts from unspecified sources.
            scope = source if bound else None
            if scope not in receipts:
                receipts[scope] = _deliveries(db, scope)
            delivered = receipts[scope]
        held = name in delivered and (not managed or (bound and (source, ref) in delivered[name]))
        if held and w['status'] not in ('done', 'closed'):
            yield 'delivered_wait', i
        if w['stage'] != 'integration':
            continue
        if not bound:
            yield 'untracked_integration', i
            continue
        if source not in sources:
            row = db.execute('SELECT w.status FROM workstreams w WHERE w.id=? AND ' + cli.SHARE_SQL, (source,)).fetchone()
            sources[source] = row and row[0]
        if sources[source] in ('done', 'closed'):
            yield 'source_ended', i
        elif sources[source] and not held and w['status'] == 'waiting' and valid_plan(p) and changed(db, w, p):
            yield 'changed_wait', i


def _open_on_done(db, tickets=()):
    """The item side of lint's open_on_done_row. Drafts never enter this report."""
    args = tuple(tickets)
    # Start at the open item index. For a saved report, look only at those parents.
    where = "w.id IN (SELECT i.ws_id" + cli.OPEN_ITEMS_SQL + ")"
    if args:
        where = "w.id IN (%s) AND EXISTS (SELECT 1" % ','.join('?' for _ in args) + cli.OPEN_ITEMS_SQL + " AND i.ws_id=w.id)"
    ids = [r[0] for r in db.execute("SELECT w.id FROM workstreams w WHERE " + where + " AND " + cli.SHARE_SQL +
                                   " AND w.status IN ('done','closed') ORDER BY " + cli.QUEUE_ORDER_SQL + " LIMIT 20", args)]
    return [i for i in args if i in ids] if args else ids


def filter_saved(db, groups):
    """An old target ID alone cannot prove that its source is still visible."""
    if groups.get('open_on_done_row'):
        groups['open_on_done_row'] = _open_on_done(db, groups['open_on_done_row'])
    linked = ('source_ended', 'changed_wait', 'delivered_wait')
    tickets = {n for group in linked for n in groups.get(group, ())}
    if tickets:
        live = set(_waits(db, tickets))
        for group in linked:
            if group in groups:
                groups[group] = [n for n in groups[group] if (group, n) in live]


def review(db):
    """Return up to 20 IDs per nonempty group in the same order as the sweep."""
    findings = {}

    def collect(group, ids):
        matches = list(islice(ids, 20))
        if matches:
            findings[group] = matches

    def rows(fields, condition):
        return db.execute("SELECT " + fields + " FROM workstreams w WHERE " + cli.SHARE_SQL + " AND " + condition +
                          " ORDER BY " + cli.QUEUE_ORDER_SQL)

    for field, group in [('waiting_on', 'closed_with_wait'), ('next_step', 'closed_with_next_step')]:
        closed = rows('id, ' + field, "status IN ('done','closed') AND " + field + "<>''")
        collect(group, (i for i, value in closed if value.strip()))
    collect('open_on_done_row', _open_on_done(db))

    linked = rows('id', """stage='integration' AND id IN (
        SELECT r.ws_id FROM play_question_rows r JOIN play_questions q ON q.id=r.question_id
        JOIN playtests p ON p.id=q.play_id WHERE p.status='ready')""")
    collect('integration_with_ready_card', (i for (i,) in linked))
    for group, i in _waits(db):
        if len(findings.setdefault(group, [])) < 20:
            findings[group].append(i)
    return findings
