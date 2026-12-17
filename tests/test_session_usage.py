"""Cumulative snapshots on an isolated TRK database."""
import io
import json
from pathlib import Path
from unittest.mock import patch

from tests.test_today_lint import Base


class SessionUsage(Base):
    def setUp(self):
        super().setUp()
        self.path = Path(self.tmp, 'usage.json')
        self.row = dict(provider='codex', account='team', session_id='s1', model='model-a',
                        input_tokens=10, output_tokens=3, cost_usd=0.012, last_active='2026-12-16T01:00:00Z')

    def load(self, data, *args):
        self.path.write_text(json.dumps(data))
        return json.loads(self.ok('session-usage', str(self.path), '--json', *args))

    def test_scopes_retries_totals_and_unknowns(self):
        wid = self.ws()
        self.row['item_id'] = self.item(wid)
        rows = [self.row, dict(self.row, provider='local', cost_usd=None), dict(self.row, account='two', cost_usd=0)]
        self.assertEqual(self.load(rows, '--dry-run')['created'], 3)
        self.assertEqual(self.d.execute('SELECT COUNT(*) FROM sessions').fetchone()[0], 0)
        self.assertEqual(self.load(rows)['created'], 3)
        self.assertEqual(self.load(rows)['unchanged'], 3)
        self.assertEqual(self.d.execute("SELECT COUNT(*) FROM events WHERE actor='session-usage'").fetchone()[0], 3)
        summary = json.loads(self.ok('session-usage', '--json'))
        self.assertEqual(summary['tokens'], 39)
        self.assertIsNone(summary['cost_usd'])
        self.assertEqual(summary['known_cost_usd'], .012)
        self.assertEqual(summary['unknown_cost_sessions'], 1)
        self.assertEqual(summary['by_provider']['codex']['tokens'], 26)
        self.assertEqual(summary['by_workstream'][str(wid)]['tokens'], 39)
        self.assertEqual(self.d.execute('SELECT COUNT(uuid) FROM sessions').fetchone()[0], 0)

    def test_newer_snapshot_replaces_usage_and_respects_manual_links(self):
        wid, other = self.ws(), self.ws()
        self.row['ws_id'] = wid
        self.load(self.row)
        sid = self.d.execute('SELECT session_id FROM sessions').fetchone()[0]
        self.ok('link', sid, str(other))
        newer = dict(self.row, last_active='2026-12-17T00:00:00Z', input_tokens=15, cost_usd=None)
        self.assertEqual(self.load(newer)['updated'], 1)
        self.assertEqual(self.load(self.row)['stale'], 1)
        self.assertEqual(tuple(self.d.execute('SELECT tokens,cost_usd,ws_id FROM sessions').fetchone()), (18, None, other))
        self.ok('link', sid, '--clear')
        self.load(dict(newer, last_active='2026-12-18T00:00:00Z'))
        self.assertIsNone(self.d.execute('SELECT ws_id FROM sessions').fetchone()[0])

    def test_invalid_batches_are_atomic_and_private(self):
        wid = self.ws()
        iid = self.item(self.ws())
        for change in (dict(provider='oops:bad'), dict(cost_usd=-1), dict(cost_usd=True),
                       dict(input_tokens=2.5), dict(output_tokens=-1), dict(input_tokens=2**63),
                       dict(tokens=99), dict(prompt='secret example'), dict(last_active='yesterday'),
                       dict(started='2026-12-16T02:00:00Z'), dict(item_id=iid, ws_id=wid), dict(item_id=9876)):
            with self.subTest(change=change):
                self.path.write_text(json.dumps([self.row, dict(self.row, session_id='s2', **change)]))
                code, out, err = self.cli('session-usage', str(self.path))
                self.assertNotEqual(code, 0)
                self.assertNotIn('secret example', out + err)
                self.assertEqual(self.d.execute('SELECT COUNT(*) FROM sessions').fetchone()[0], 0)
                self.assertEqual(self.d.execute('SELECT COUNT(*) FROM events').fetchone()[0], 0)

    def test_stdin_total_and_metadata_only(self):
        row = dict(provider='local', session_id='x', last_active=self.row['last_active'])
        with patch('sys.stdin', io.StringIO(json.dumps([row, dict(row, session_id='y', tokens=23)]))):
            self.ok('session-usage', '-')
        s = json.loads(self.ok('session-usage', '--json'))
        self.assertIsNone(s['tokens'])
        self.assertEqual(s['known_tokens'], 23)
        self.assertEqual(s['by_workstream']['unlinked']['sessions'], 2)

    def test_same_day_counters_cannot_roll_back_and_batches_reject_duplicate_keys(self):
        self.load(self.row)
        self.assertEqual(self.load(dict(self.row, last_active='2026-12-16', input_tokens=2))['stale'], 1)
        self.path.write_text(json.dumps([self.row, self.row]))
        code, _, err = self.cli('session-usage', str(self.path))
        self.assertNotEqual(code, 0)
        self.assertIn('duplicate session', err)
        self.ins('sessions', session_id='non-import', tokens=999, cost_usd=12)
        report = json.loads(self.ok('session-usage', '--json'))
        self.assertEqual(report['tokens'], 13)
        self.assertEqual(report['cost_usd'], .012)

    def test_unrelated_session_with_reserved_id_is_neither_counted_nor_updated(self):
        self.ins('sessions', session_id='usage:codex:team:s1', account='team', tokens=1, cost_usd=.001)
        self.assertEqual(json.loads(self.ok('session-usage', '--json'))['sessions'], 0)
        self.path.write_text(json.dumps(self.row))
        for args in (['--dry-run'], []):
            code, _, err = self.cli('session-usage', str(self.path), *args)
            self.assertNotEqual(code, 0)
            self.assertIn('session ID already in use', err)
        self.assertEqual(tuple(self.d.execute('SELECT tokens,cost_usd FROM sessions').fetchone()), (1, .001))

    def test_same_day_price_replay_and_unpriced_growth(self):
        self.load(self.row)
        earlier = dict(self.row, cost_usd=0, last_active='2026-12-16T00:00:00Z')
        self.assertEqual(self.load(earlier)['stale'], 1)
        self.assertEqual(self.load(self.row)['unchanged'], 1)
        grown = dict(self.row, input_tokens=20)
        del grown['cost_usd']
        self.assertEqual(self.load(grown)['updated'], 1)
        self.assertEqual(self.load(self.row)['stale'], 1)
        report = json.loads(self.ok('session-usage', '--json'))
        self.assertEqual(report['tokens'], 23)
        self.assertIsNone(report['cost_usd'])
        self.assertEqual(report['known_cost_usd'], 0)
        self.assertEqual(self.load(dict(grown, cost_usd=.02))['updated'], 1)
        self.assertEqual(self.load(grown)['unchanged'], 1)

    def test_integer_price_replay_matches_database_precision(self):
        snapshot = dict(self.row, cost_usd=2**53 + 1)
        self.load(snapshot)
        self.assertEqual(self.load(snapshot)['unchanged'], 1)

    def test_unpriced_growth_preserves_previous_cumulative_minimum(self):
        self.load(self.row)
        for count in (30, 40):
            self.assertEqual(self.load(dict(self.row, input_tokens=count, cost_usd=None))['updated'], 1)
        events = self.d.execute('SELECT count(*) FROM events').fetchone()[0]
        for args in (('--dry-run',), ()):
            for price in (0, .001):
                stale = dict(self.row, input_tokens=50, cost_usd=price)
                self.assertEqual(self.load(stale, *args)['stale'], 1)
        self.assertEqual(self.d.execute('SELECT count(*) FROM events').fetchone()[0], events)
        report = json.loads(self.ok('session-usage', '--json'))
        self.assertEqual(report['tokens'], 43)
        self.assertIsNone(report['cost_usd'])
        self.assertEqual(report['known_cost_usd'], 0)
        self.assertEqual(self.load(dict(self.row, input_tokens=40))['updated'], 1)
        self.assertEqual(self.load(dict(self.row, input_tokens=45, cost_usd=.05))['updated'], 1)
        self.load(dict(self.row, input_tokens=50, cost_usd=None))
        self.assertEqual(self.load(dict(self.row, input_tokens=50))['stale'], 1)
        self.assertEqual(self.load(dict(self.row, input_tokens=50, cost_usd=.06))['updated'], 1)

    def test_unpriced_minimum_is_scoped_and_atomic(self):
        self.load(self.row)
        grown = dict(self.row, input_tokens=30, cost_usd=None)
        before = list(self.d.execute('SELECT name FROM sqlite_master ORDER BY name'))
        self.assertEqual(self.load(grown, '--dry-run')['updated'], 1)
        self.path.write_text(json.dumps([grown, dict(grown, session_id='bad', tokens=-1)]))
        self.assertNotEqual(self.cli('session-usage', str(self.path))[0], 0)
        self.assertEqual(list(self.d.execute('SELECT name FROM sqlite_master ORDER BY name')), before)
        self.assertEqual(self.load(self.row)['unchanged'], 1)
        self.load(grown)
        for scope in ({'provider':'local'}, {'account':'other'}, {'session_id':'s2'}):
            row = dict(grown, **scope)
            self.assertEqual(self.load(row)['created'], 1)
            self.assertEqual(self.load(dict(row, cost_usd=0))['updated'], 1)
        totals = json.loads(self.ok('session-usage', '--json'))
        self.assertEqual(totals['unknown_cost_sessions'], 1)
        self.assertEqual(totals['known_cost_usd'], 0)
