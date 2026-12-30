"""Claim activity on temporary boards, with a clock that can cross a lease boundary."""
import json
import os
import shlex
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

    def lease_state(self):
        return {table: list(map(tuple, self.sql('SELECT * FROM ' + table + ' ORDER BY rowid')))
                for table in ('claims', 'events', 'worktrees', 'cursors')}

    def test_copied_release_does_not_end_the_next_iris_assignment_P1767(self):
        self.setting('ticket')
        n = self.ws('Paint the gate')
        first = self.claim(n, 'iris', '--for', '8m', '--brief')
        with mock.patch.dict(os.environ, TRK_PROG='python3 tools/board.py task'):
            out = self.ok('handback', str(n), 'head=none', 'proved=first pass', 'red=none', 'lead=review',
                          'status=in_progress', '--as', 'iris', '--if-event', first['revision'])
        # Copy the actual command, including any safeguards, before the worker goes to sleep.
        copied = shlex.split(out.split('run python3 tools/board.py task ')[-1])
        self.assertEqual(copied[:2], ['release', str(n)])
        self.minutes(9)
        self.claim(n, 'iris', '--for', '20m', '--brief')
        self.ok('wt', 'add', str(n), self.folder('palette'), '--as', 'iris')
        self.ok('tell', '@iris', 'Earlier message', '--as', 'fern')
        self.ok('inbox', '--as', 'iris', '--full')
        self.ok('tell', str(n), 'Use the new palette', '--as', 'fern')
        before = self.lease_state()
        self.assertTrue(all(before.values()))
        code, out, err = self.cli(*copied)
        self.assertIsNone(self.row(n)['ended_at'], out + err)
        self.assertEqual(code, 1)
        self.assertEqual(self.lease_state(), before)

    def test_replacement_does_not_accept_old_release_renewal_or_refresh(self):
        for mode in ('worker', 'ticket'):
            with self.subTest(mode=mode), mock.patch.dict(os.environ, TRK_PROG='python3 tools/board.py task'):
                self.setting(mode)
                n = self.ws('Paint the gate')
                old = self.claim(n, 'iris', '--for', '8m', '--brief')
                self.minutes(8)
                new = self.claim(n, 'iris', '--for', '12m', '--brief')
                self.assertNotEqual(old['revision'], new['revision'])
                self.assertNotEqual(old['claim_event'], new['claim_event'])
                self.minutes(2)
                state = self.lease_state()
                for cmd in ('renew_command', 'release_command', 'refresh_command'):
                    self.bad(*shlex.split(old[cmd])[3:])
                self.bad('release', str(n), '--as', 'iris')
                self.bad('release', str(n), '--as', 'iris', '--if-event', old['revision'], '--because', 'expired')
                self.bad('release', str(n), '--as', 'fern', '--because', 'expired')
                self.assertEqual(self.lease_state(), state)
                self.ok(*shlex.split(new['renew_command'])[3:])
                self.assertEqual(self.left(n), 12)
                self.ok(*shlex.split(new['release_command'])[3:])
                state = self.lease_state()
                self.bad(*shlex.split(new['release_command'])[3:])
                self.bad(*shlex.split(new['renew_command'])[3:])
                self.assertEqual(self.lease_state(), state)

    def test_guarded_worker_can_update_the_revision_only_for_the_same_assignment(self):
        self.setting('ticket')
        n = self.ws('Ferry')
        with mock.patch.dict(os.environ, TRK_PROG='trk'):
            b = self.claim(n, 'iris', '--for', '8m', '--brief')
            other = json.loads(self.ok('brief', str(n), '--as', 'fern', '--json'))
            for key in ('claim_event', 'release_command', 'renew_command', 'refresh_command'):
                self.assertNotIn(key, other)
            self.ok('tell', str(n), 'Check the dock', '--as', 'fern')
            self.minutes(2)
            state = self.lease_state()
            self.bad(*shlex.split(b['release_command'])[1:])
            self.bad(*shlex.split(b['renew_command'])[1:])
            current = json.loads(self.ok(*shlex.split(b['refresh_command'])[1:]))
            self.assertEqual(current['claim_event'], b['claim_event'])
            self.assertNotEqual(current['revision'], b['revision'])
            self.assertEqual(self.lease_state(), state)
            self.ok(*shlex.split(current['renew_command'])[1:])
            self.assertEqual(self.left(n), 8)
            self.minutes(9)
            for key in ('release_command', 'renew_command', 'refresh_command'):
                self.bad(*shlex.split(current[key])[1:])
            self.assertEqual(self.left(n), -1)

    def test_other_holder_cannot_use_current_revision_for_release_or_extension(self):
        n = self.ws('Landing')
        first = self.claim(n, 'iris', '--for', '5m', '--brief')
        self.minutes(6)
        new = self.claim(n, 'fern', '--for', '8m', '--brief')
        state = self.lease_state()
        for revision in (first['revision'], new['revision']):
            for action in ('claim', 'release'):
                self.bad(action, str(n), '--as', 'iris', '--if-event', revision)
        self.assertEqual(self.lease_state(), state)

    def test_guarded_renewal_cannot_take_or_pick_a_ticket(self):
        n = self.ws('Wait')
        self.usage('claim', '--next', '--if-event', 'e0')
        self.usage('claim', str(n), '--take', '--if-event', 'e0')
        self.bad('claim', str(n), '--if-event', 'e0')
        self.assertFalse(self.sql('SELECT * FROM claims'))

    def test_claim_refresh_must_name_only_one_assignment(self):
        n = self.ws('Ferry')
        grant = self.claim(n, 'iris', '--brief')['claim_event']
        for flags in (('--if-claim=e0', '--if-claim', grant), ('--if-claim', 'e0', '--if-claim=' + grant)):
            self.assertIn('only once', self.usage('brief', str(n), '--as', 'iris', '--json', *flags))

    def test_field_text_is_not_a_grant(self):
        n = self.ws('Ferry')
        who = 'artist_7.2-a'
        first = self.claim(n, who, '--brief')
        self.ok('event', str(n), 'claim: another task -> ' + who, '--kind', 'field', '--actor', who)
        latest = json.loads(self.ok('brief', str(n), '--as', who, '--json'))
        self.assertNotEqual(first['revision'], latest['revision'])
        self.assertEqual(latest['claim_event'], first['claim_event'])
        self.ok('brief', str(n), '--as', who, '--if-claim', first['claim_event'])
        self.ok('release', str(n), '--as', who)

    def test_an_unmarked_grant_cannot_inherit_the_previous_assignment(self):
        # An older writer or an exact copy of its text. Even the timestamp can be the same.
        n = self.ws('Repair')
        first = self.claim(n, 'iris', '--brief')
        self.ok('event', str(n), 'claim: iris (lease ended) -> iris', '--kind', 'field', '--actor', 'iris')
        self.bad('brief', str(n), '--as', 'iris', '--if-claim', first['claim_event'])
        b = json.loads(self.ok('brief', str(n), '--as', 'iris', '--json'))
        for key in ('claim_event', 'refresh_command', 'release_command', 'renew_command'):
            self.assertNotIn(key, b)
        self.bad('release', str(n), '--as', 'iris')
        self.bad('claim', str(n), '--as', 'iris', '--if-event', b['revision'])
        self.ok('release', str(n), '--as', 'iris', '--if-event', b['revision'], '--because', 'Verified the older terminal stopped')

    def test_an_older_lease_without_a_grant_marker_needs_manual_recovery(self):
        n = self.ws('Lighting')
        self.ins('claims', ws_id=n, holder='iris', lease_min=8, claimed_at=cli.now_ts(), until='2099-01-01T00:00:00Z')
        b = json.loads(self.ok('brief', str(n), '--as', 'iris', '--json'))
        self.assertNotIn('claim_event', b)
        self.lapse(n)
        new = self.claim(n, 'iris', '--brief')
        self.bad('release', str(n), '--as', 'iris')
        self.ok('release', str(n), '--as', 'iris', '--if-event', new['revision'])

    def test_releasing_an_unmarked_assignment_does_not_erase_its_holder(self):
        for intervening in (False, True):
            with self.subTest(intervening=intervening):
                n = self.ws('Lighting')
                self.ins('claims', ws_id=n, holder='iris', lease_min=8, claimed_at=cli.now_ts(), until='2099-01-01T00:00:00Z')
                self.ok('release', str(n), '--as', 'iris', '--because', 'Old terminal stopped')
                if intervening:
                    self.claim(n, 'fern')
                    self.ok('release', str(n), '--as', 'fern')
                new = self.claim(n, 'iris', '--brief')
                before = self.lease_state()
                self.bad('release', str(n), '--as', 'iris')
                self.assertEqual(self.lease_state(), before)
                self.ok('release', str(n), '--as', 'iris', '--if-event', new['revision'])

    def test_worker_wide_activity_keeps_the_existing_assignment_until_an_explicit_regrant(self):
        self.setting('worker')
        n, b = self.ws('Ferry'), self.ws('Light')
        first = self.claim(n, 'iris', '--for', '5m', '--brief')
        self.minutes(6)
        self.ok('event', str(b), 'Completed review', '--actor', 'iris')
        self.assertEqual(self.left(n), 5)
        refreshed = json.loads(self.ok('brief', str(n), '--as', 'iris', '--if-claim', first['claim_event'], '--json'))
        self.assertEqual(first['claim_event'], refreshed['claim_event'])
        self.minutes(5)
        self.claim(n, 'iris', '--brief')
        self.bad('brief', str(n), '--as', 'iris', '--if-claim', first['claim_event'])

    def test_live_operator_hint_is_guarded_and_keeps_the_reason(self):
        self.setting('ticket')
        n = self.ws('Ferry')
        self.claim(n, 'iris')
        self.ok('release', str(n), '--as', 'iris')
        current = self.claim(n, 'iris', '--brief')
        # Two assignments can start within the same second.
        self.assertEqual(current['claim_event'], current['revision'])
        self.bad('release', str(n), '--as', 'iris', '--because', 'old request')
        with mock.patch.dict(os.environ, TRK_PROG='trk'):
            hint = self.bad('release', str(n), '--as', 'lead')
        command = shlex.split(hint.split('run trk ')[1])
        self.assertIn(current['revision'], command)
        self.assertEqual(command[-2], '--because')
        command[-1] = 'The worker stopped after saving the draft'
        self.ok(*command)
        self.assertIn(command[-1], self.sql('SELECT text FROM events ORDER BY id DESC')[0][0])
        self.assertIsNotNone(self.row(n)['ended_at'])
        self.claim(n, 'iris', '--for', '5m')
        self.minutes(6)
        self.bad('release', str(n), '--as', 'lead')
        self.ok('release', str(n), '--as', 'lead', '--because', 'No active process')
        self.assertIsNotNone(self.row(n)['ended_at'])

    def test_progress_release_uses_the_post_update_revision(self):
        self.setting('ticket')
        n = self.ws('Ferry')
        old = self.claim(n, 'iris', '--brief')
        with mock.patch.dict(os.environ, TRK_PROG='trk'):
            out = self.ok('handback', str(n), 'head=none', 'proved=two samples', 'red=none',
                          'lead=review', 'status=in_progress', '--as', 'iris', '--if-event', old['revision'])
        copied = shlex.split(out.split('run trk ')[1])
        self.assertIn(cli.row_revision(self.d, n), copied)
        self.ok(*copied)
        self.assertIsNotNone(self.row(n)['ended_at'])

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
