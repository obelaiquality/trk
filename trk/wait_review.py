"""Read-only sweep findings. A delivery prompts a review, never a release."""
import json
from itertools import islice

from trk import cli


def key(value):
    """Compare the entire deliverable name, preserving punctuation and numbers."""
    return ' '.join((value or '').split()).casefold()


def _deliveries(db):
    # Use the kind index. Ordinary notes and item events cannot prove delivery.
    rows = db.execute("""SELECT e.text FROM events e JOIN workstreams w ON w.id=e.ws_id
        WHERE e.kind='delivery' AND e.item_id IS NULL AND w.parked=0
        AND w.status<>'parked' AND coalesce(w.comms_rules,'')=''""")
    delivered = set()
    for (text,) in rows:
        try:
            event = json.loads(text)
        except (ValueError, TypeError, RecursionError):
            continue
        if not isinstance(event, dict):
            continue
        name, proof = event.get('key'), event.get('proof')
        if isinstance(name, str) and isinstance(proof, str) and proof.strip():
            delivered.add(key(name))
    delivered.discard('')
    return delivered


def review(db):
    """Return up to 20 IDs per nonempty group in the same order as the sweep."""
    findings = {}

    def collect(group, ids):
        matches = list(islice(ids, 20))
        if matches:
            findings[group] = matches

    def rows(fields, condition):
        return db.execute("SELECT " + fields + " FROM workstreams w WHERE w.parked=0 "
                          "AND coalesce(w.comms_rules,'')='' AND " + condition +
                          " ORDER BY " + cli.QUEUE_ORDER_SQL)

    delivered = _deliveries(db)
    if delivered:
        active = rows('id, waiting_on', "NOT " + cli.HIDDEN_SQL + " AND waiting_on<>''")
        collect('delivered_wait', (i for i, wait in active if key(wait) in delivered))

    for field, group in [('waiting_on', 'closed_with_wait'), ('next_step', 'closed_with_next_step')]:
        closed = rows('id, ' + field, "status IN ('done','closed') AND " + field + "<>''")
        collect(group, (i for i, value in closed if value.strip()))

    linked = rows('id', """stage='integration' AND id IN (
        SELECT r.ws_id FROM play_question_rows r JOIN play_questions q ON q.id=r.question_id
        JOIN playtests p ON p.id=q.play_id WHERE p.status='ready')""")
    collect('integration_with_ready_card', (i for (i,) in linked))
    return findings
