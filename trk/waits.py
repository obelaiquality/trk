"""Resolve a registered integration wait from a delivery receipt (P1578).

The release lead identifies the artifact and the exact revisions it contains.
The worker chooses the next stage before delivery. Nobody closes a ticket here.
"""
import hashlib
import json
import re
from contextlib import closing

from trk import claims, cli as C, mail, who as W
from trk.wait_review import decode, key

WAIT = 'usage: trk wait ID source=ID key=".." ref=REV then=ready|playtest|decision [on=NAME] next=".." [--if-event eID] [--as NAME] [--json]'
REAFFIRM = 'usage: trk wait ID source=ID key=".." ref=REV --reaffirm eBINDING --if-event eID [--as NAME] [--json]'
REPLACE = ('usage: trk wait ID source=ID key=".." ref=REV [next=".."] --replace eBINDING --if-event eTARGET '
           '--if-source eOLD [--if-destination eNEW] [--as NAME] [--json]')
DELIVER = 'usage: trk deliver SOURCE key=".." [proof=".."] [refs=REV,REV] [--if-event eID] [--bindings eID,eID|none] [--apply] [--as NAME] [--json]'
REF = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9._:/+-]{0,127}')
EVENT = re.compile(r'e[0-9]{1,19}')


def inputs(args, usage, names):
    extra = ('bindings',) if usage == DELIVER else ('reaffirm', 'replace', 'if-source', 'if-destination')
    pos, opts = C.parse(args, vals=('as', 'if-event', *extra),
                        bools=('json', 'apply') if usage == DELIVER else ('json',))
    if not pos or not number(pos[0]):
        raise C.UsageError(usage)
    fields = C.kv(pos[1:])
    if len(fields) != len(pos) - 1 or set(fields) - set(names.split()):
        raise C.UsageError(usage)
    check_fields(fields)
    return int(pos[0]), fields, opts


def check_fields(fields):
    """Apply the same one-line limits to a standalone wait and a hand-back."""
    for k, v in fields.items():
        v = v.strip()
        if not v.strip() or len(v) > (200 if k in ('key', 'on') else 32768 if k == 'refs' else 1000) or W.harmless(v) != v or C.plain(v) != v:
            raise C.UsageError('invalid %s: give a short, nonempty line' % k)
        fields[k] = v


def number(text):
    return C.is_id(text) and len(text) <= 18 and int(text) > 0


def visible(w):
    return not (w['parked'] or w['status'] == 'parked' or (w['comms_rules'] or '').strip() or w['boundary_ok'] not in (None, 1)
                or w['data_class'] not in (None, 'public', 'internal'))


def source_row(db, n, actor=None):
    w = db.execute('SELECT * FROM workstreams WHERE id=?', (n,)).fetchone()
    if not w or not visible(w) or w['status'] == 'closed':
        raise C.TrkError('supply a visible source ticket for the delivery')
    c = claims.claim_of(db, n)
    if actor and c and c['live'] and c['holder'] != actor:
        raise C.TrkError('another worker holds source #%d' % n)
    if actor and (w['stage'] == 'decision' or approval(db, n)):
        raise C.TrkError('source #%d has an open decision or approval' % n)
    if actor and C.open_dependencies(db, n):
        raise C.TrkError('source #%d has an open dependency' % n)
    if actor and mail.ticket_pending(db, n, actor, finished=w['status'] == 'done'):
        hint = review_mail(n, actor) if w['status'] == 'done' else 'have its holder read trk inbox --full'
        raise C.TrkError('unread message on source #%d, %s' % (n, hint))
    return w


def review_mail(n, actor):
    return C.as_run('trk inbox --finished %d --full --as %s' % (n, W.checked(actor)))


def approval(db, n):
    return db.execute("SELECT 1 FROM decisions WHERE ws_id=? AND status='open' UNION ALL "
                      "SELECT 1 FROM approvals WHERE ws_id=? AND status='pending' LIMIT 1", (n, n)).fetchone()


def hold(db, n, owner=None):
    c = claims.claim_of(db, n)
    if c and c['live'] and c['holder'] != owner:
        return 'claimed'
    if approval(db, n):
        return 'open decision or approval'
    if C.open_dependencies(db, n):
        return 'open dependency'
    if claims.open_trees(db, n):
        return 'open worktree'


def stamp(w):
    fields = ('status', 'stage', 'waiting_on', 'waiting_reason', 'status_reason', 'status_text',
              'next_step', 'next_review', 'owner', 'title', 'outcome', 'plan_area', 'problem')
    return hashlib.sha256(json.dumps([w[k] for k in fields]).encode()).hexdigest()


def receipts(db, source, name):
    rows = db.execute("SELECT id,text FROM events WHERE ws_id=? AND item_id IS NULL AND kind='delivery' ORDER BY id", (source,))
    for eid, body in rows:
        r = decode(body)
        if r.get('key') == name and r.get('proof') and isinstance(r.get('refs'), list):
            yield C.event_ref(eid), r


def check_undelivered(db, source, name, ref):
    if any(ref in r['refs'] for _, r in receipts(db, source, name)):
        raise C.TrkError('already delivered: review the receipt and choose the next stage')


def bind(db, n, plan, actor):
    event = C.add_event(db, n, None, actor, C.default_session(), 'wait_for', json.dumps(plan, sort_keys=True))
    return dict(ticket=n, event=C.event_ref(event), **{k: v for k, v in plan.items() if k != 'stamp'})


def register(db, n, f, actor):
    source, name = int(f['source']), key(f['key'])
    source_row(db, source)
    w = claims.ticket(db, n)
    if n == source or not visible(w) or hold(db, n, actor):
        raise C.TrkError('check the ticket, its holds and its source first')
    check_undelivered(db, source, name, f['ref'])
    if w['status'] != 'in_progress' or w['waiting_on'] or w['waiting_reason']:
        raise C.TrkError('only active work without an existing hold can register a delivery wait')
    return _set_wait(db, n, source, f, actor)


def _set_wait(db, n, source, f, actor):
    C.update_row(db, 'workstreams', n, {
        'stage': 'integration', 'waiting_on': f['key'], 'waiting_reason': 'Awaiting receipt',
        'status_text': 'Awaiting delivery from #%d' % source, 'next_step': f['next'],
    }, actor)
    plan = dict(source=source, key=key(f['key']), ref=f['ref'], then=f['then'], on=f.get('on'), stamp=stamp(claims.ticket(db, n)))
    return bind(db, n, plan, actor)


def revise(db, n, f, actor, opts):
    """Keep the existing hold until every reviewed revision and both receipts agree."""
    binding = opts.get('replace') or opts['reaffirm']
    source, name = int(f['source']), key(f['key'])
    w, plan = next(registrations(db, n), (None, None))
    if not w or n == source or source_row(db, source)['status'] == 'done':
        raise C.TrkError('review the current registration and source first')
    claim = claims.claim_of(db, n)
    reviewer = claim['holder'] if claim and claim['live'] else w['registrant']
    if actor != reviewer:
        raise C.TrkError('only the current holder or, without a live claim, the last registrant can revise this wait')
    C.check_revision(db, n, opts['if-event'], actor)
    if binding != C.event_ref(w['binding']) or key(w['waiting_on']) != plan['key'] or hold(db, n, actor):
        raise C.TrkError('check the registration, source, reference and holds before revising the wait')
    same = (source, name, f['ref']) == (plan['source'], plan['key'], plan['ref'])
    if 'replace' in opts:
        old = plan['source']
        if (source != old) != ('if-destination' in opts):
            raise C.UsageError(REPLACE)
        if same or stamp(w) != plan.get('stamp'):
            raise C.TrkError('replace only a different delivery with the original instructions intact')
        source_row(db, old)
        C.check_revision(db, old, opts['if-source'], actor)
        if old != source:
            C.check_revision(db, source, opts['if-destination'], actor)
        check_undelivered(db, old, plan['key'], plan['ref'])
        check_undelivered(db, source, name, f['ref'])
        # The review destination and stage are independent of which build carries the work.
        replacement = dict(f, then=plan['then'], on=plan.get('on'), next=f.get('next', w['next_step']))
        return _set_wait(db, n, source, replacement, actor)
    if not same:
        raise C.TrkError('check the registration, source, reference and holds before reaffirming')
    check_undelivered(db, source, name, f['ref'])
    if stamp(w) != plan.get('stamp') or not changed(db, w, plan):
        raise C.TrkError('reaffirm only a changed wait with the original instructions intact')
    return bind(db, n, plan, actor)


def check_plan(f):
    if (not number(f.get('source', '')) or not f.get('key') or not REF.fullmatch(f.get('ref', '')) or not f.get('next')
            or f.get('then') not in ('ready', 'playtest', 'decision') or ('on' in f) != (f['then'] != 'ready')):
        raise C.UsageError(WAIT)
    if f.get('on', '').startswith('@'):
        W.checked(f['on'][1:], 'the board name after @')


def cmd_wait(args):
    n, f, opts = inputs(args, WAIT, 'source key ref then on next')
    replacing = 'replace' in opts
    if (replacing and 'reaffirm' in opts) or (not replacing and ('if-source' in opts or 'if-destination' in opts)):
        raise C.UsageError(REPLACE)
    if replacing or 'reaffirm' in opts:
        guards = ['replace', 'if-source'] if replacing else ['reaffirm']
        if 'if-destination' in opts:
            guards.append('if-destination')
        if (set(f) - ({'next'} if replacing else set()) != {'source', 'key', 'ref'}
                or not number(f['source']) or not REF.fullmatch(f['ref'])
                or not all(EVENT.fullmatch(opts.get(k, '')) for k in ['if-event', *guards])):
            raise C.UsageError(REPLACE if replacing else REAFFIRM)
    else:
        check_plan(f)
    actor = W.known(opts.get('as'), 'wait')
    with closing(C.connect()) as db, C.board_change(db):
        if replacing or 'reaffirm' in opts:
            out = revise(db, n, f, actor, opts)
        else:
            C.check_revision(db, n, opts.get('if-event'), actor)
            out = register(db, n, f, actor)
    if opts.get('json'):
        return C.jprint(out)
    print('%s #%d waits for %s from #%d, then %s' % (out['event'], n, f['key'], out['source'], out['then']))


def valid_plan(p):
    return (isinstance(p.get('key'), str) and p['key'] and type(p.get('source')) is int
            and isinstance(p.get('ref'), str) and REF.fullmatch(p['ref'])
            and p.get('then') in ('ready', 'playtest', 'decision')
            and (p.get('on') is None if p['then'] == 'ready' else isinstance(p.get('on'), str) and p['on'].strip()))


def registrations(db, ticket=None):
    """Only the last registration on a ticket can advance. A note can never be one."""
    where = ' AND w.id=?' if ticket is not None else ''
    rows = db.execute("""SELECT * FROM (SELECT w.*, e.text AS plan, e.id AS binding, e.actor AS registrant FROM workstreams w
        JOIN events e ON e.id=(SELECT MAX(id) FROM events WHERE ws_id=w.id AND item_id IS NULL AND kind='wait_for')
        WHERE w.status='waiting' AND w.stage='integration'""" + where + ') ORDER BY ' + C.QUEUE_ORDER_SQL,
                      (ticket,) if ticket is not None else ())
    for w in rows:
        if not visible(w):
            continue
        p = decode(w['plan'])
        if valid_plan(p):
            yield w, p


def candidates(db, source, name):
    for w, p in registrations(db):
        if p['source'] == source and p['key'] == name:
            yield w, p


def changed(db, w, plan):
    # A decision followed by a return to the previous fields still replaces the
    # instruction. A worker may claim and release the ticket without editing it.
    return stamp(w) != plan.get('stamp') or db.execute("""
        SELECT 1 FROM events WHERE ws_id=? AND id>?
        AND NOT (kind IS 'field' AND COALESCE(text,'') GLOB 'claim: * -> *') LIMIT 1
    """, (w['id'], w['binding'])).fetchone()


def deliver(db, source, name, proof, refs, actor, expect=None, bindings=None):
    """With no actor this is a read-only preview. Apply recomputes the plan under the write lock."""
    if expect and expect != C.row_revision(db, source):
        raise C.TrkError('source #%d changed since %s, preview the release again' % (source, expect))
    source_row(db, source, actor)
    previous = list(receipts(db, source, name))
    if any(proof and proof != r['proof'] for _, r in previous):
        raise C.TrkError('different proof for this source and key: identify the replacement with a new key')
    receipt = next((e for e, r in previous if refs.issubset(r['refs'])), None)
    eligible, advanced, pending, matched = [], [], [], []
    # An adapter may have its own approval gate on starting particular kinds of work.
    manual = C.manual_ready_areas()
    if actor and not receipt:
        body = json.dumps(dict(key=name, proof=proof, refs=sorted(refs)), sort_keys=True)
        receipt = C.event_ref(C.add_event(db, source, None, actor, C.default_session(), 'delivery', body))
    for w, p in list(candidates(db, source, name)):
        n = w['id']
        event = C.event_ref(w['binding'])
        reason = 'ticket changed' if changed(db, w, p) else hold(db, n)
        from trk import reviews
        if not reason and p['then'] == 'ready' and (w['plan_area'] in manual or reviews.protected(w['plan_area'])):
            reason = 'manual review required to start this work'
        if not reason and bindings is not None and event not in bindings:
            reason = 'not in preview'
        if not reason and p.get('ref') not in refs:
            reason = 'reference not confirmed'
        if reason:
            pending.append({'ticket': n, 'binding': event, 'ref': p.get('ref'), 'reason': reason})
            continue
        eligible.append(n)
        matched.append(event)
        if actor:
            note = 'Delivered in %s (%s)' % (w['waiting_on'], receipt)
            C.update_row(db, 'workstreams', n, dict(stage=p['then'], waiting_on=p['on'],
                         waiting_reason=note if p['on'] else None, status_text=note,
                         status_reason='Delivery %s for %s' % (receipt, event)), actor)
            # Plain labels can refer to people. Only an explicit board address opts into local mail.
            if (p['on'] or '').startswith('@'):
                who = W.checked(p['on'][1:])
                C.add_event(db, None, None, actor, C.default_session(), 'tell',
                            '@%s: Review #%d after delivery %s.' % (who, n, receipt))
            advanced.append(n)
    return dict(source=source, key=name, receipt=receipt, eligible=eligible, advanced=advanced, pending=pending,
                revision=C.row_revision(db, source), bindings=matched)


def cmd_deliver(args):
    source, f, opts = inputs(args, DELIVER, 'key proof refs')
    refs = set(f['refs'].split(',')) if 'refs' in f else set()
    expect = opts.get('if-event')
    bindings = set(opts['bindings'].split(',')) if 'bindings' in opts else None
    if bindings == {'none'}:
        # A late claim can leave the adapter with verified contents but no
        # ticket to move. A release of that claim must not widen this set.
        if not expect or not refs:
            raise C.UsageError(DELIVER)
        bindings = set()
    if expect is not None and not EVENT.fullmatch(expect) or bindings is not None and not all(EVENT.fullmatch(b) for b in bindings):
        raise C.UsageError(DELIVER)
    if not f.get('key') or opts.get('apply') and not f.get('proof') or not all(REF.fullmatch(r) for r in refs):
        raise C.UsageError(DELIVER)
    actor = W.known(opts.get('as'), 'deliver') if opts.get('apply') else None
    with closing(C.connect(readonly=not actor)) as db:
        if actor:
            with C.board_change(db):
                d = deliver(db, source, key(f['key']), f['proof'], refs, actor, expect, bindings)
        else:
            db.execute('BEGIN')
            d = deliver(db, source, key(f['key']), f.get('proof'), refs, None, expect, bindings)
            reader, known = W.whoami(opts.get('as'))
            if (known and source_row(db, source)['status'] == 'done'
                    and mail.ticket_pending(db, source, reader, finished=True)):
                d['source_mail'] = dict(finished=source, reader=W.checked(reader))
    if opts.get('json'):
        return C.jprint(d)
    print('%s · %s %s' % (d['receipt'] or 'preview', 'advanced' if actor else 'would advance',
                          ', '.join('#%d' % n for n in d['eligible']) or 'none'))
    for p in d['pending']:
        print('#%(ticket)d (%(ref)s) %(reason)s' % p)
    if not actor:
        if d.get('source_mail'):
            print('Review unread source mail before applying. Run ' + review_mail(source, d['source_mail']['reader']))
        print('No changes. Confirm the included references and proof before using --apply.')
        if d['bindings']:
            print('To apply only this review: --if-event %s --bindings %s' % (d['revision'], ','.join(d['bindings'])))
