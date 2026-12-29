"""A worker can record how a decision was used without answering the next question."""
from trk import cli as C, who


def prefix(did):
    return 'Applied decision %d. ' % did


def has_answer(d):
    return all(C.safe(d[k]).strip() for k in ('question', 'quote'))


def revises_answer(old, edits):
    """Advice, options and repeated assignments do not change the worker's instruction."""
    return any(k in edits and old[k] != edits[k]
               for k in ('ws_id', 'status', 'question', 'quote', 'decided_by', 'decided_on'))


def record_answer(db, old, new, actor):
    did, wid = new['id'], new['ws_id']
    if not revises_answer(old, new):
        return C.add_event(db, wid, None, actor, None, 'field', 'Decision %d unchanged.' % did)
    what = {'decided': 'Decided', 'open': 'Opened again'}.get(new['status'], new['status'].capitalize())
    # A ticket with several questions needs an explicit target even when the words coincide.
    many = db.execute('SELECT 1 FROM decisions WHERE ws_id=? AND id<>? LIMIT 1', (wid, did)).fetchone()
    tag = '(decision %d) ' % did if many or new['question'].startswith('(decision ') else ''
    answer = ' Answer: ' + new['quote'] if new['quote'] else ''
    return C.add_event(db, wid, None, actor, None, 'decision', '%s: %s%s%s' % (what, tag, new['question'], answer))


def application(db, d):
    """Return whether the answer was used and the ID of its explicit receipt, if any."""
    if not has_answer(d):
        return False, None
    # Prefer the exact ID. Earlier web entries have only the question, and some
    # imports have just a date. Never match another tagged entry by its prose.
    answered = db.execute(
        "SELECT max(id) FROM events WHERE ws_id=? AND (instr(text,?)=1 OR "
        "instr(text,?)=1 OR (kind='decision' AND text NOT GLOB 'created decisions *' AND "
        "CASE WHEN substr(text,instr(text,': ')+2) GLOB '(decision [0-9]*) *' "
        "THEN instr(substr(text,instr(text,': ')+2),?)=1 ELSE instr(text,?)>0 END))",
        (d['ws_id'], 'decisions %d:' % d['id'], 'created decisions %d:' % d['id'],
         '(decision %d) ' % d['id'], d['question'])).fetchone()[0]
    # Lease, mail and a move alone do not prove work on either ticket's answer.
    # A real field edit has an arrow, even if its value ends in "moved here.".
    newer = "id>?" if answered else "substr(ts,1,10)>?"
    owner = (d['owner'] or '').lower()
    rows = db.execute(
        "SELECT id,actor,kind FROM events WHERE ws_id=? AND ("
        "(kind='decision_used' AND id>? AND instr(text,?)=1) OR "
        "(kind NOT IN ('tell','decision_used','message_resolved','reviewed_start','review_ended') AND NOT (kind='field' AND (coalesce(text,'') GLOB 'claim: * -> *' "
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
