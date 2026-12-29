"""Board-owned start policy. A trusted project adapter checks the deliverable.

No CLI flag, command in config, inbox text or imported event can attest to a review.
The adapter must recheck the deliverable before integrating the recorded version.
"""
import json
import re

from trk import cli as C

_DIGEST = re.compile('[a-f0-9]{64}')
_REF = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}(?:/[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95})?')
REQUIRED = 'use the project review adapter to start this ticket after review'


def protected(area):
    return bool(area and area.strip().casefold() in C.config()['reviewed_areas'])


def latest(db, wid):
    event = db.execute("SELECT id, text FROM events WHERE ws_id=? AND kind IN "
                       "('reviewed_start','review_ended') ORDER BY id DESC LIMIT 1", (wid,)).fetchone()
    if not event:
        return None
    try:
        data = json.loads(event['text'])
    except (TypeError, ValueError):
        return None
    if not valid(data):
        return None
    return dict(data, event=C.event_ref(event['id']))


def valid(data):
    return (isinstance(data, dict) and set(data) == {'ref', 'version', 'review', 'area', 'revision'}
            and all(isinstance(v, str) for v in data.values()) and data['area'].strip()
            and _REF.fullmatch(data['ref']) and re.fullmatch(r'e[0-9]{1,19}', data['revision'])
            and all(_DIGEST.fullmatch(data[k]) for k in ('version', 'review')))


def blocked(db, wid):
    if not wid or not C.config()['reviewed_areas']:
        return False
    row = db.execute("SELECT plan_area FROM workstreams WHERE id=?", (wid,)).fetchone()
    return bool(row and protected(row[0]) and (latest(db, wid) or {}).get('area') != row[0])


def unpaused(db, wid):
    if wid:
        from trk import attention
        ids = attention.pending(db, wid, 3)
        if ids:
            raise C.TrkError('#%d is paused. Read %s and resolve the hold before proceeding' % (wid, attention.fetch(ids)))


def child(db, fields, old=None):
    prev = dict(old) if old is not None else {}
    parent = fields.get('ws_id', prev.get('ws_id'))
    if fields.get('status') in ('done', 'dropped') or (old is not None and parent != prev.get('ws_id')):
        for wid in {parent, prev.get('ws_id')}:
            unpaused(db, wid)
            if blocked(db, wid):
                raise C.TrkError(REQUIRED)


def transition(db, fields, old=None, reviewed=False):
    """Shared by direct, UI, import, play, hand-back and bulk updates."""
    if not fields.keys() & {'status', 'stage', 'parked', 'plan_area'} and old is not None:
        return
    prev = dict(old) if old is not None else {}
    wid = prev.get('id')
    before = prev.get('plan_area')
    area = fields.get('plan_area', before)
    state = fields.get('status', prev.get('status', 'in_progress'))
    changed = any(k in fields and fields[k] != prev.get(k) for k in ('status', 'stage', 'parked', 'plan_area'))
    if wid and changed and (state not in ('blocked', 'waiting') or fields.get('stage') or fields.get('parked')):
        unpaused(db, wid)
    if before != area and protected(before):
        raise C.TrkError('cannot remove a reviewed area. Withdraw the ticket with a reason instead')
    if not protected(area) or reviewed:
        return
    if state == 'closed' and not (fields.get('status_reason') or '').strip() and prev.get('status') != 'closed':
        raise C.TrkError('withdrawing a reviewed ticket requires status_reason')
    if fields.get('parked') and prev.get('status') == state:
        return
    if state in ('closed', 'blocked', 'parked') or (state == 'waiting' and fields.get('stage') in (None, 'decision')):
        return
    if not wid or before != area or blocked(db, wid):
        raise C.TrkError(REQUIRED)


def end_review(old, fields):
    """An integration or playtest may use the current receipt. A new cycle cannot."""
    if not protected(old['plan_area']):
        return False
    if not old['parked'] and fields.get('parked'):
        return True
    state = fields.get('status', old['status'])
    if state == 'waiting':
        return (fields.get('stage', old['stage']) not in ('integration', 'playtest') and
                (old['status'] != state or fields.get('stage', old['stage']) != old['stage']))
    return state in ('closed', 'blocked', 'parked', 'done') and old['status'] != state


def prepare(db, wid, *, expected, actor, area, ref, version, review):
    """Preview the same checks as start. An adapter can re-read board evidence in this snapshot."""
    from trk import claims, waits, who
    who.checked(actor)
    if not isinstance(expected, str):
        raise C.TrkError('review needs the current ticket revision')
    C.check_revision(db, wid, expected, actor)
    w = claims.ticket(db, wid)
    if not waits.visible(w) or not protected(area) or w['plan_area'] != area or w['status'] != 'waiting':
        raise C.TrkError('review requires a waiting shared ticket in the configured area')
    if w['waiting_on'] != 'review' or w['waiting_reason'] or w['stage'] not in (None, 'decision'):
        raise C.TrkError('review starts only a ticket waiting_on=review without a separate hold')
    unpaused(db, wid)
    reason = waits.hold(db, wid, actor)
    if reason:
        raise C.TrkError('review is held by ' + reason)
    if callable(review):
        review = review(db)
    data = dict(ref=ref, version=version, review=review, area=area, revision=expected)
    if not valid(data):
        raise C.TrkError('review needs a reference, two SHA256 values and the current ticket revision')
    return data


def start(db, wid, *, expected, actor, area, ref, version, review):
    """Record one external decision and its start under the same revision fence."""
    with C.Tx(db):
        data = prepare(db, wid, expected=expected, actor=actor, area=area, ref=ref, version=version, review=review)
        C.update_row(db, 'workstreams', wid, dict(stage='developing', waiting_on=None, waiting_reason=None),
                     actor, reviewed=True)
        eid = C.add_event(db, wid, None, actor, C.default_session(), 'reviewed_start', json.dumps(data, sort_keys=True))
    return dict(data, event=C.event_ref(eid))
