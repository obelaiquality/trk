"""Import explicit cumulative session snapshots. No provider API or transcript access."""
import datetime
import json
import math
import re
import sys
from contextlib import closing

from trk import cli


PREFIX = 'usage:'
IMPORT_IDS = "SELECT session_id FROM events WHERE actor='session-usage' AND kind='created'"
FIELDS = {'provider', 'account', 'session_id', 'model', 'state', 'started', 'last_active',
          'tokens', 'input_tokens', 'output_tokens', 'cost_usd', 'ws_id', 'item_id'}


def _stamp(value):
    if isinstance(value, str) and cli.is_date(value):
        return value
    if isinstance(value, str) and re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ', value):
        try:
            datetime.datetime.strptime(value, '%Y-%m-%dT%H:%M:%SZ')
            return value[:10]
        except ValueError:
            pass
    raise cli.TrkError('expected YYYY-MM-DD or a UTC timestamp YYYY-MM-DDTHH:MM:SSZ')


def _snapshot(row):
    if not isinstance(row, dict) or row.keys() - FIELDS:
        raise cli.TrkError('expected session metadata and usage fields only')
    for key in ('provider', 'session_id', 'account', 'model', 'state'):
        if key not in row and key not in ('provider', 'session_id'):
            continue
        if not isinstance(row.get(key), str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}', row[key]):
            raise cli.TrkError('invalid or missing ' + key)
    for key in ('ws_id', 'item_id', 'input_tokens', 'output_tokens', 'tokens'):
        if key in row and (type(row[key]) is not int or not 0 <= row[key] < 2**63):
            raise cli.TrkError('invalid ' + key)
    tokens = row.get('tokens')
    if 'input_tokens' in row or 'output_tokens' in row:
        if tokens is not None or not {'input_tokens', 'output_tokens'} <= row.keys():
            raise cli.TrkError('supply tokens or both input_tokens and output_tokens')
        tokens = row['input_tokens'] + row['output_tokens']
        if tokens >= 2**63:
            raise cli.TrkError('token total exceeds the database range')
    cost = row.get('cost_usd')
    if cost is not None and (type(cost) not in (float, int) or not 0 <= cost < 2**63):
        raise cli.TrkError('invalid cost_usd')
    if cost is not None:
        cost = float(cost)  # Compare at the same precision as the SQLite REAL column.
    provider = row['provider'].lower()
    account = row.get('account', 'default')
    sid = PREFIX + ':'.join((provider, account, row['session_id']))
    fields = dict(account=account, tokens=tokens, cost_usd=cost, last_active=_stamp(row.get('last_active')))
    for key in ('model', 'state'):
        if key in row:
            fields[key] = row[key]
    if 'started' in row:
        fields['started'] = _stamp(row['started'])
        both_times = row['started'].endswith('Z') and row['last_active'].endswith('Z')
        if fields['started'] > fields['last_active'] or (both_times and row['started'] > row['last_active']):
            raise cli.TrkError('started must not follow last_active')
    return sid, fields


def _link(db, row):
    item, ws = row.get('item_id'), row.get('ws_id')
    if item is not None:
        target = db.execute('SELECT ws_id FROM items WHERE id=?', (item,)).fetchone()
        if target is None or (ws is not None and target[0] != ws):
            raise cli.TrkError('unknown item or conflicting workstream')
        ws = target[0]
    if ws is not None and not db.execute('SELECT 1 FROM workstreams WHERE id=?', (ws,)).fetchone():
        raise cli.TrkError('unknown workstream')
    if item is not None or ws is not None:
        return dict(ws_id=ws, item_id=item, link_source='work')
    return {}


def _cost_floor(db, sid):
    """An older board may never have seen an unpriced token increase."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='usage_cost_floors'").fetchone():
        return None
    row = db.execute('SELECT usd FROM usage_cost_floors WHERE session_id=?', (sid,)).fetchone()
    return row[0] if row else None


def _remember_cost(db, sid, cost):
    # Auxiliary import state only. Keep sessions.cost_usd NULL until we have
    # a price for the full token count. Like event_values this is lazy and
    # transactional, so previews, failed batches and older boards stay intact.
    db.execute('CREATE TABLE IF NOT EXISTS usage_cost_floors('
               'session_id TEXT PRIMARY KEY REFERENCES sessions(session_id) ON DELETE CASCADE, usd REAL NOT NULL)')
    db.execute('INSERT INTO usage_cost_floors(session_id, usd) VALUES (?, ?) '
               'ON CONFLICT(session_id) DO UPDATE SET usd=max(usd, excluded.usd)', (sid, cost))


def import_usage(db, records, dry=False):
    """Snapshot rows are unique within a batch. Apply all or none, preserving existing links."""
    result = dict(created=0, updated=0, unchanged=0, stale=0, dry_run=dry)
    seen = set()
    with cli.Tx(db):
        # A manually created session may happen to have the same reserved ID.
        imported = {r[0] for r in db.execute(IMPORT_IDS)}
        for index, row in enumerate(records, 1):
            try:
                sid, fields = _snapshot(row)
                if sid in seen:
                    raise cli.TrkError('duplicate session in this batch')
                seen.add(sid)
                link = _link(db, row)
                old = db.execute('SELECT * FROM sessions WHERE session_id=?', (sid,)).fetchone()
                if old is None:
                    if not dry:
                        cli.create_row(db, 'sessions', dict(fields, session_id=sid, **link), 'session-usage', sid)
                    result['created'] += 1
                    continue
                if sid not in imported or old['uuid'] is not None or old['account'] != fields['account']:
                    raise cli.TrkError('session ID already in use')
                # TRK stores calendar dates. Reject older counters within a day, too.
                minimum = old['cost_usd']
                if minimum is None and fields['cost_usd'] is not None:
                    minimum = _cost_floor(db, sid)
                if ((old['last_active'] and old['last_active'] > fields['last_active']) or
                        (old['tokens'] is not None and fields['tokens'] is not None and old['tokens'] > fields['tokens']) or
                        (minimum is not None and fields['cost_usd'] is not None and minimum > fields['cost_usd'])):
                    result['stale'] += 1
                    continue
                if fields['tokens'] is None and old['tokens'] is not None:
                    fields['tokens'] = old['tokens']
                if fields['tokens'] == old['tokens'] and fields['cost_usd'] is None:
                    fields['cost_usd'] = old['cost_usd']
                if old['link_source'] is None and old['ws_id'] is None and old['item_id'] is None:
                    fields.update(link)
                changes = {k: v for k, v in fields.items() if old[k] != v}
                if changes and not dry:
                    if old['cost_usd'] is not None and fields['cost_usd'] is None:
                        _remember_cost(db, sid, old['cost_usd'])
                    cli.update_row(db, 'sessions', sid, changes, 'session-usage', sid)
                result['updated' if changes else 'unchanged'] += 1
            except cli.TrkError as exc:
                raise cli.TrkError('session record %d: %s' % (index, exc)) from exc
    return result


def _total(rows):
    unknown = sum(r['cost_usd'] is None for r in rows)
    missing = sum(r['tokens'] is None for r in rows)
    cost = math.fsum(r['cost_usd'] or 0 for r in rows)
    tokens = sum(r['tokens'] or 0 for r in rows)
    return dict(sessions=len(rows), known_tokens=tokens, unknown_token_sessions=missing,
                tokens=None if missing else tokens, known_cost_usd=cost, unknown_cost_sessions=unknown,
                cost_usd=None if unknown else cost)


def summary(db):
    rows = db.execute("SELECT session_id, ws_id, tokens, cost_usd FROM sessions "
                      "WHERE session_id GLOB 'usage:*:*:*' AND uuid IS NULL "
                      f"AND session_id IN ({IMPORT_IDS})").fetchall()
    report = _total(rows)
    for name, key in [('provider', lambda r: r['session_id'].split(':')[1]),
                      ('workstream', lambda r: str(r['ws_id'] or 'unlinked'))]:
        groups = {}
        for row in rows:
            groups.setdefault(key(row), []).append(row)
        report['by_' + name] = {k: _total(group) for k, group in groups.items()}
    return report


def cmd_session_usage(args):
    pos, opts = cli.parse(args, bools=('dry-run', 'json'))
    if len(pos) > 1 or (not pos and opts.get('dry-run')):
        raise cli.UsageError('usage: trk session-usage [FILE|-] [--dry-run] [--json]')
    if pos:
        try:
            if pos[0] == '-':
                data = json.load(sys.stdin)
            else:
                with open(pos[0], encoding='utf-8') as f:
                    data = json.load(f)
        except (OSError, ValueError, RecursionError) as exc:
            raise cli.TrkError('cannot read a JSON session snapshot') from exc
    with closing(cli.connect()) as db:
        if pos:
            result = import_usage(db, data if isinstance(data, list) else [data], bool(opts.get('dry-run')))
        else:
            result = summary(db)
    if opts.get('json'):
        return cli.jprint(result)
    if pos:
        print(('preview ' if result['dry_run'] else '') +
              '{created} created, {updated} updated, {unchanged} unchanged, {stale} stale'.format(**result))
    else:
        print('{sessions} sessions, {known_tokens} known tokens, USD {known_cost_usd:g} known cost, '
              '{unknown_token_sessions} without tokens, {unknown_cost_sessions} without cost'.format(**result))
