"""Returning workers get references only. All boards are temporary."""
import json
import os
from importlib.util import find_spec
from unittest import mock

from tests.test_mail import Mail
from trk import cli as C


class Resume(Mail):
    def read(self, who='owl'):
        return json.loads(self.ok('resume', '--as', who, '--json'))

    def pause(self, n):
        self.ok('pause', str(n), 'private warning', '--as', 'sender', '--if-event', C.row_revision(self.d, n))
        return C.row_revision(self.d, n)

    def test_project_wrapper_has_already_consumed_as(self):
        n = self.ws('Work')
        self.claim(n, 'owl')
        with mock.patch.dict(os.environ, TRK_PROG='python3 tool.py task', TRK_ACTOR='owl'):
            data = json.loads(self.ok('resume', '--json'))
            self.assertEqual(data['claims'][0]['brief'], 'python3 tool.py task brief %d --as owl' % n)
            self.assertEqual(data, self.read('owl'))

    def test_read_recoverable_holds_after_acknowledgment(self):
        n = self.ws('private title', waiting_on='private owner')
        self.claim(n, 'owl')
        self.ins('dependencies', ws_id=n, blocked_by_text='private reason')
        decision = self.ins('decisions', ws_id=n, question='private question')
        refs = [self.pause(n), self.pause(n)]
        self.new('owl')
        self.assertIsNotNone(find_spec('trk.recovery'), 'the inbox is empty but both ticket stops still need review')
        before = list(self.d.iterdump())
        d = self.read()
        self.assertTrue(d['read_only'])
        self.assertFalse(d['recent'])
        row, = d['claims']
        self.assertEqual((row['ws_id'], row['live'], row['held']), (n, True, True))
        self.assertEqual((row['critical'], row['open_decisions']), (refs, [decision]))
        self.assertEqual(row['dependencies'], 3)
        self.assertEqual(row['revision'], C.row_revision(self.d, n))
        self.assertEqual(row['fetch'], C.as_run('trk inbox ' + ' '.join(refs)))
        text = self.ok('resume', '--as', 'owl')
        self.assertIn(row['fetch'], text)
        for secret in ('private', 'sender', self.tmp):
            self.assertNotIn(secret, text + json.dumps(d))
        self.assertEqual(list(self.d.iterdump()), before)

    def test_recent_after_fifty_and_exact_identity(self):
        n = self.ws('private job')
        self.claim(n, 'owl')
        for i in range(50):
            self.tell('@owl', 'private note %d' % i)
        last = self.tell(n, 'private note').split()[1]
        self.tell('@Owl', 'private other')
        before = list(self.d.iterdump())
        with mock.patch.dict(os.environ, TRK_PROG='python3 tools/board.py task'):
            result = self.read()
        self.assertEqual(result['recent'][0], dict(ref=last, ws_id=n, kind='tell'))
        self.assertTrue(result['more_mail'])
        self.assertIn('python3 tools/board.py task inbox ' + last, result['fetch'])
        self.assertEqual(result['claims'][0]['brief'], 'python3 tools/board.py task brief %d --as owl' % n)
        self.assertNotIn('private', json.dumps(result))
        other = self.read('fresh')
        self.assertEqual((other['claims'], other['recent'], other['next']), ([], [], None))
        self.assertIn('name', other['notice'])
        self.assertEqual(list(self.d.iterdump()), before)

    def test_one_snapshot_even_when_new_mail_arrives_mid_read(self):
        from trk import mail
        n = self.ws()
        self.claim(n, 'owl')
        prior = C.row_revision(self.d, n)
        read_mail = mail.new_for

        def deliver(db, worker, **kwargs):
            self.assertTrue(db.in_transaction)
            self.tell(n, 'late message')
            return read_mail(db, worker, **kwargs)

        with mock.patch.object(mail, 'new_for', deliver):
            before = self.read()
        self.assertEqual(before['claims'][0]['revision'], prior)
        self.assertEqual(before['recent'], [])
        after = self.read()
        self.assertEqual(after['recent'][0]['ref'], after['claims'][0]['revision'])
        self.assertNotEqual(after['claims'][0]['revision'], prior)

    def test_each_list_is_bounded_without_losing_the_hold(self):
        from trk import recovery
        n = self.ws()
        self.claim(n, 'owl')
        ids = [self.ins('decisions', ws_id=n, question='private') for _ in range(3)]
        refs = [self.pause(n) for _ in range(3)]
        with mock.patch.object(recovery, 'LIMIT', 2):
            d = self.read()
        row, = d['claims']
        self.assertEqual((row['critical'], row['open_decisions']), (refs[:2], ids[:2]))
        self.assertTrue(row['more_critical'] and row['more_decisions'] and d['more_mail'])
        self.assertEqual([e['ref'] for e in d['recent']], refs[:0:-1])
        self.assertEqual(self.read()['claims'][0]['critical'], refs)

    def test_expiry_takeover_and_stored_tree_warning(self):
        n = self.ws('private job')
        self.claim(n, 'owl')
        self.ins('worktrees', ws_id=n, path='/private/tree', holder='owl')
        self.d.execute("UPDATE claims SET until='2000-01-01T00:00:00Z'")
        self.d.commit()
        with mock.patch('trk.claims.left_work', side_effect=AssertionError('no git calls')):
            d = self.read()
        self.assertFalse(d['claims'][0]['live'])
        self.assertTrue(d['claims'][0]['open_worktree'])
        self.assertNotIn('private', json.dumps(d))
        self.ok('claim', str(n), '--as', 'replacement', '--take')
        d = self.read()
        self.assertFalse(d['claims'])
        self.assertTrue(d['detached'][0]['busy'])
        self.assertNotIn('replacement', json.dumps(d))
        self.assertFalse(self.read('fresh')['detached'])

    def test_limited_page_keeps_critical_work_and_queue_order(self):
        from trk import recovery
        for i in range(recovery.LIMIT + 1):
            self.claim(self.ws(), 'owl')
        n = self.ws()
        self.claim(n, 'owl')
        ref = self.pause(n)
        self.ws(priority='P1', status='waiting')
        self.ws(priority='P2')
        first = self.ws(priority='P1', queue_rank=1)
        d = self.read()
        self.assertEqual(d['claims'][0]['critical'], [ref])
        self.assertTrue(d['more_claims'])
        self.assertEqual(len(d['claims']), recovery.LIMIT)
        self.assertEqual(d['next']['ws_id'], first)
        self.assertFalse(self.sql('SELECT * FROM claims WHERE ws_id=?', first))

    def test_no_hidden_references_or_implicit_worker(self):
        for fields in ({'data_class': 'hr'}, {'comms_rules': 'private'}, {'boundary_ok': 0},
                       {'status': 'parked'}, {'parked': 1}, {'status': 'done'}, {'status': 'closed'}):
            n = self.ws('private job')
            self.claim(n, 'owl')
            self.tell(n, 'private note')
            self.d.execute('UPDATE workstreams SET %s=? WHERE id=?' % next(iter(fields)),
                           (next(iter(fields.values())), n))
            self.d.commit()
        d = self.read()
        self.assertEqual((d['claims'], d['detached'], d['recent'], d['next']), ([], [], [], None))
        for args in ((), ('--as', 'bad worker'), ('--as', 'a', '--as', 'b'), ('1', '--as', 'a')):
            self.usage('resume', *args)
