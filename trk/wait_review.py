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


def _deliveries(db):
    # Use the kind index. Ordinary notes and item events cannot prove delivery.
    rows = db.execute("""SELECT e.ws_id, e.text FROM events e JOIN workstreams w ON w.id=e.ws_id
        WHERE e.kind='delivery' AND e.item_id IS NULL AND w.status<>'closed' AND """ + cli.SHARE_SQL)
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
    from trk.waits import registrations
    if not db.execute("SELECT 1 FROM events WHERE kind='wait_for' LIMIT 1").fetchone():
        return
    sources = dict(db.execute('SELECT w.id,w.status FROM workstreams w WHERE ' + cli.SHARE_SQL))
    delivered = _deliveries(db)
    for w, plan in registrations(db):
        source, n, name = plan['source'], w['id'], plan['key']
        if ticket is not None and ticket not in (source, n):
            continue
        if source not in sources or source == n or name != key(w['waiting_on']):
            continue
        state = 'awaiting receipt'
        if (source, plan['ref']) in delivered.get(name, ()):
            state = 'receipt held'
        elif sources[source] in ('done', 'closed'):
            state = 'source ended'
        elif ticket is None:
            continue
        yield dict(ticket=n, source=source, binding=cli.event_ref(w['binding']), state=state)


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

    last = "(SELECT text FROM events WHERE ws_id=w.id AND item_id IS NULL AND kind='wait_for' ORDER BY id DESC LIMIT 1)"
    delivered = _deliveries(db)
    if delivered:
        def matches():
            active = rows('id, stage, waiting_on, ' + last, "NOT " + cli.HIDDEN_SQL + " AND waiting_on<>''")
            for i, stage, wait, plan in active:
                name = key(wait)
                if name not in delivered:
                    continue
                p = decode(plan)
                if stage == 'integration' and p.get('key') == name:
                    if (type(p.get('source')) is not int or not isinstance(p.get('ref'), str)
                            or (p['source'], p['ref']) not in delivered[name]):
                        continue
                yield i
        collect('delivered_wait', matches())

    for field, group in [('waiting_on', 'closed_with_wait'), ('next_step', 'closed_with_next_step')]:
        closed = rows('id, ' + field, "status IN ('done','closed') AND " + field + "<>''")
        collect(group, (i for i, value in closed if value.strip()))

    linked = rows('id', """stage='integration' AND id IN (
        SELECT r.ws_id FROM play_question_rows r JOIN play_questions q ON q.id=r.question_id
        JOIN playtests p ON p.id=q.play_id WHERE p.status='ready')""")
    collect('integration_with_ready_card', (i for (i,) in linked))
    # An unregistered hold has no source to wake it. A completed or cancelled
    # source alone proves nothing about the release or the next step.
    ended = {i for (i,) in rows('id', "status IN ('done','closed')")}
    for i, name, plan in rows('id, waiting_on, ' + last, "stage='integration'"):
        p = decode(plan)
        group = None
        if (p.get('key') != key(name) or type(p.get('source')) is not int
                or not isinstance(p.get('ref'), str) or not p['ref']):
            group = 'untracked_integration'
        elif p['source'] in ended:
            group = 'source_ended'
        if group and len(findings.setdefault(group, [])) < 20:
            findings[group].append(i)
    return findings
