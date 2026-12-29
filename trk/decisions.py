"""A worker can record how a decision was used without answering the next question."""
from trk import cli as C, who


def prefix(did):
    return 'Applied decision %d. ' % did


def has_answer(d):
    return all(C.safe(d[k]).strip() for k in ('question', 'quote'))


def application(db, d):
    """Return whether the answer was used and the ID of its explicit receipt, if any."""
    if not has_answer(d):
        return False, None
    # Prefer the exact answer event. Old imports may have only a decision day.
    answered = db.execute(
        "SELECT max(id) FROM events WHERE ws_id=? AND (instr(text,?)=1 OR "
        "(kind='decision' AND instr(text,?)>0))",
        (d['ws_id'], 'decisions %d:' % d['id'], d['question'])).fetchone()[0]
    # Lease, mail and a move alone do not prove work on either ticket's answer.
    # A real field edit has an arrow, even if its value ends in "moved here.".
    newer = "id>?" if answered else "substr(ts,1,10)>?"
    owner = (d['owner'] or '').lower()
    rows = db.execute(
        "SELECT id,actor,kind FROM events WHERE ws_id=? AND ("
        "(kind='decision_used' AND id>? AND instr(text,?)=1) OR "
        "(kind NOT IN ('tell','decision_used') AND NOT (kind='field' AND (coalesce(text,'') GLOB 'claim: * -> *' "
        "OR (item_id IS NOT NULL AND instr(coalesce(text,''),'items '||item_id||': ws_id: ')=1 AND instr(text,';')=0) "
        "OR (coalesce(text,'') GLOB '* moved here.' AND instr(text,' -> ')=0))) "
        "AND " + newer + "))",
        (d['ws_id'], answered or 0, prefix(d['id']), answered or d['decided_on']))
    owner_work = False
    for eid, actor, kind in rows:
        if kind == 'decision_used':
            return True, eid
        if owner and str(actor).lower() == owner:
            owner_work = True
    return owner_work, None


def used(db, d):
    return application(db, d)[0]


def current(db, wid):
    d = db.execute(
        "SELECT d.id,d.ws_id,d.status,d.question,d.decided_on,d.decided_by,d.quote,w.owner FROM decisions d "
        "JOIN workstreams w ON w.id=d.ws_id WHERE d.ws_id=? AND " + C.SHARE_SQL +
        " AND NOT " + C.HIDDEN_SQL + " AND NOT EXISTS "
        "(SELECT 1 FROM decisions WHERE ws_id=w.id AND status='open') ORDER BY d.id DESC LIMIT 1",
        (wid,)).fetchone()
    if d and d['status'] == 'decided':
        return d


def receipt(db, wid, did, proof):
    from trk import reads
    if not who.harmless(proof):
        raise C.UsageError('give the change and the check that used the decision')
    d = current(db, wid)
    if not d or d['id'] != did or 'quote' not in reads.decision_entry(d) or application(db, d)[1] is not None:
        raise C.TrkError('no matching current decision to apply, read the ticket brief again')
    return prefix(did) + who.harmless(proof)
