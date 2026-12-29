"""Claim activity on temporary boards, with a clock that can cross a lease boundary."""
import json
import os
from unittest import mock

from tests.test_claims import Claiming
from trk import cli


class Renewal(Claiming):
    def setUp(self):
        super().setUp()
        self.clock = 1800000000
        for patch in (mock.patch.object(cli.time, 'time', lambda: self.clock),
                      mock.patch.object(cli, 'now_ts', lambda: cli.time.strftime('%Y-%m-%dT%H:%M:%SZ', cli.time.gmtime(self.clock)))):
            patch.start()
            self.addCleanup(patch.stop)

    def minutes(self, n):
        self.clock += n * 60

    def setting(self, value):
        with open(cli.CONFIG_FILE, 'w') as f:
            json.dump({'me': 'Alex', 'claim_renewal': value}, f)
        cli._config_cache.clear()

    def test_unrelated_activity_leaves_the_second_ticket_available(self):
        # Isolate renewal from config parsing so the old behavior can be reproduced.
        cli.config()['claim_renewal'] = 'ticket'
        idle, active, other = self.ws('Import'), self.ws('Export'), self.ws('Review')
        self.claim(idle, 'iris', '--for', '5m')
        self.claim(active, 'iris', '--for', '90m')
        self.claim(other, 'fern', '--for', '30m')
        self.minutes(2)
        self.ok('event', str(active), 'checked export', '--actor', 'iris')
        with self.subTest(axis='live'):
            self.assertEqual((self.left(idle), self.left(active), self.left(other)), (3, 90, 28))
        self.minutes(6)  # Even a lease renewed by the unrelated edit has now expired.
        self.ok('tell', '@fern', 'ready for review', '--as', 'iris')
        with self.subTest(axis='expired'):
            self.assertEqual((self.left(idle), self.left(active), self.left(other)), (-3, 84, 22))
            self.assertEqual(self.ready('fern'), [idle, other])
        with self.subTest(axis='replacement'):
            result = self.claim('--next', 'fern')
            self.assertEqual(result['ws_id'], idle)
            self.assertEqual((self.left(active), self.left(other)), (84, 22))

    def test_default_worker_renewal_and_reversion(self):
        a, b = self.ws('Import'), self.ws('Export')
        self.claim(a, 'iris', '--for', '5m')
        self.claim(b, 'iris', '--for', '10m')
        for mode in (None, 'ticket', 'worker'):
            with self.subTest(mode=mode):
                if mode:
                    self.setting(mode)
                self.minutes(6)
                self.ok('event', str(b), 'checked export', '--actor', 'iris')
                self.assertEqual((self.left(a), self.left(b)), (-1, 10) if mode == 'ticket' else (5, 10))
        for invalid in ('all', '', True, None, ['ticket']):
            with self.subTest(invalid=invalid):
                self.setting(invalid)
                self.assertIn('claim_renewal', self.bad('ls'))

    def test_live_holder_work_and_explicit_return(self):
        self.setting('ticket')
        n, b = self.ws('Import'), self.ws('Export')
        item = 'item:%d' % self.item(n)
        self.claim(n, 'iris', '--for', '10m')
        self.claim(b, 'iris', '--for', '60m')
        self.minutes(2)
        self.ok('brief', str(n), '--as', 'iris')
        self.ok('event', str(n), 'a review', '--actor', 'fern')
        self.ok('tell', str(n), 'note for the next holder', '--as', 'iris')
        self.ok('tell', str(n), 'new mail', '--as', 'fern')
        self.ok('inbox', '--as', 'iris')
        self.ok('event', str(n), 'daily import', '--kind', 'import', '--actor', 'iris')
        with open('rows.json', 'w') as f:
            json.dump({'workstreams': [{'id': n, 'set': {'priority': 'P1'}}]}, f)
        self.ok('ingest', 'rows.json', '--no-render', '--actor', 'iris')
        self.assertEqual((self.left(n), self.left(b)), (8, 58))
        with self.subTest(axis='item renews its own parent'):
            self.ok('set', item, 'title=Import report', '--actor', 'iris')
            self.assertEqual((self.left(n), self.left(b)), (10, 58))
        report = ('handback', str(n), 'head=none', 'proved=one test', 'red=none', 'lead=check', 'status=in_progress', '--as', 'iris')
        self.minutes(3)
        self.assertIn('still holds', self.ok(*report))
        self.assertEqual((self.left(n), self.left(b)), (10, 55))
        self.minutes(10)
        self.assertNotIn('still holds', self.ok(*report))
        self.ok('event', item, 'back on the same account', '--actor', 'iris')
        self.assertEqual((self.left(n), self.left(b)), (0, 45))
        self.claim(n, 'iris')
        self.assertEqual((self.left(n), self.left(b)), (10, 45))
        self.claim(n, 'iris', '--for', '20m')
        self.assertEqual(self.left(n), 20)

    def test_reordering_another_ticket_does_not_count_as_work(self):
        self.setting('ticket')
        a, b = self.ws('Import'), self.ws('Export')
        self.ok('groom', str(a))
        self.claim(a, 'iris', '--for', '5m')
        self.minutes(3)
        self.ok('groom', str(b), '--actor', 'iris')  # Moves A down automatically.
        self.assertEqual(self.left(a), 2)

    def test_automatic_link_and_worker_with_the_same_name(self):
        self.setting('ticket')
        n = self.ws('Import')
        item = self.item(n)
        self.claim(n, 'hook', '--for', '5m')
        self.minutes(3)
        cli.hook_apply(self.d, dict(hook_event_name='UserPromptSubmit', prompt='Review trk-%d' % item,
                                    session_id='10000000-1111-4111-8111-222222222222'))
        self.assertEqual(self.sql('SELECT item_id FROM sessions')[0][0], item)
        self.assertEqual(self.left(n), 2)
        self.ok('event', 'item:%d' % item, 'checked', '--actor', 'hook')
        self.assertEqual(self.left(n), 5)

    def test_same_name_after_expiry_gets_a_new_revision(self):
        self.setting('ticket')
        n = self.ws('Import')
        first = self.claim(n, 'iris', '--for', '8m', '--brief')['revision']
        started = self.row(n)['claimed_at']
        self.minutes(2)
        self.assertEqual(self.claim(n, 'iris', '--brief')['revision'], first)
        self.assertEqual(self.left(n), 8)
        self.minutes(8)
        fresh = self.claim(n, 'iris', '--brief')['revision']
        self.assertNotEqual(fresh, first)
        self.assertNotEqual(self.row(n)['claimed_at'], started)
        self.assertEqual(self.left(n), 8)
        self.bad('handback', str(n), 'head=none', 'proved=late', 'red=none', 'lead=read',
                 '--as', 'iris', '--if-event', first)
        self.assertIsNone(self.row(n)['ended_at'])
        self.ok('event', str(n), 'new session', '--actor', 'iris', '--if-event', fresh)

    def test_simultaneous_claims_have_one_winner_and_leave_other_tickets_alone(self):
        self.setting('ticket')
        for name in ('w0', 'w1'):
            n = self.ws(name)
            self.claim(n, name)
            self.lapse(n)
        before = self.sql('SELECT ws_id, until FROM claims ORDER BY ws_id')
        free = self.ws('Review')
        with mock.patch.dict(os.environ, PYTHONDONTWRITEBYTECODE='1'):
            attempts = self.many(2, 'claim', str(free), '--json')
        self.assertEqual(sorted(code for code, out, err in attempts), [0, 1])
        self.assertIn('holds #%d' % free, next(err for code, out, err in attempts if code))
        self.assertEqual(next(json.loads(out)['holder'] for code, out, err in attempts if not code), self.row(free)['holder'])
        self.assertEqual(self.sql('SELECT ws_id, until FROM claims WHERE ws_id<>? ORDER BY ws_id', free), before)

    def test_dirty_work_and_late_report_after_takeover(self):
        self.setting('ticket')
        a, b = self.ws('Import'), self.ws('Export')
        self.claim(a, 'iris', '--for', '5m')
        self.claim(b, 'iris')
        at = self.folder('unfinished')
        self.git('init', '-q', at)
        with open(os.path.join(at, 'draft.txt'), 'w') as f:
            f.write('first pass')
        self.ok('wt', 'add', str(a), at, '--as', 'iris')
        rev = json.loads(self.ok('brief', str(a), '--as', 'iris', '--json'))['revision']
        self.minutes(6)
        self.ok('set', str(b), 'next_step=retry', '--actor', 'iris')
        self.assertIn('1 changed files', self.bad('claim', str(a), '--as', 'fern'))
        self.assertIn('passed over', self.bad('claim', '--next', '--as', 'fern'))
        self.claim(a, 'fern', '--take', '--for', '20m')
        self.minutes(1)
        report = ('handback', str(a), 'head=none', 'proved=late', 'red=none', 'lead=read', '--as', 'iris')
        self.bad(*report, '--if-event', rev)
        self.assertIn('on record', self.ok(*report))
        self.assertEqual((self.row(a)['holder'], self.left(a), self.left(b)), ('fern', 19, 239))
        self.assertEqual(self.status(a), 'in_progress')
