"""A worker can record how a decision was used without answering the next question."""
from trk import cli as C, who


def prefix(did):
    return 'Applied decision %d. ' % did


def used(db, d):
    """Prefer the exact answer event. Old imports may have only a decision day."""
    answered = db.execute(
        "SELECT max(id) FROM events WHERE ws_id=? AND (instr(text,?)=1 OR "
        "(kind='decision' AND instr(text,?)>0))",
        (d['ws_id'], 'decisions %d:' % d['id'], d['question'])).fetchone()[0]
    # Keep the existing owner-work fallback. Taking a lease and sending mail
    # are administrative actions, not evidence of work on an answer.
    newer = "id>?" if answered else "substr(ts,1,10)>?"
    owner = (d['owner'] or '').lower()
    rows = db.execute(
        "SELECT actor,kind FROM events WHERE ws_id=? AND ("
        "(kind='decision_used' AND id>? AND instr(text,?)=1) OR "
        "(kind NOT IN ('tell','decision_used') AND NOT (kind='field' AND coalesce(text,'') GLOB 'claim: * -> *') "
        "AND " + newer + "))",
        (d['ws_id'], answered or 0, prefix(d['id']), answered or d['decided_on']))
    return any(kind == 'decision_used' or (owner and str(actor).lower() == owner) for actor, kind in rows)


def current(db, wid):
    d = db.execute(
        "SELECT d.id,d.ws_id,d.status,d.question,d.decided_on,d.decided_by,d.quote,w.owner FROM decisions d "
        "JOIN workstreams w ON w.id=d.ws_id WHERE d.ws_id=? AND " + C.SHARE_SQL +
        " AND NOT " + C.HIDDEN_SQL + " AND NOT EXISTS "
        "(SELECT 1 FROM decisions WHERE ws_id=w.id AND status='open') ORDER BY d.id DESC LIMIT 1",
        (wid,)).fetchone()
    if d and d['status'] == 'decided':
        return d


def unapplied(db, wid):
    d = current(db, wid)
    if d and not used(db, d):
        return d['id']


def receipt(db, wid, did, proof):
    if not who.harmless(proof):
        raise C.UsageError('give the change and the check that used the decision')
    if unapplied(db, wid) != did:
        raise C.TrkError('no matching current decision to apply, read the ticket brief again')
    return prefix(did) + who.harmless(proof)
