"""A staged finish and an expired worker must respect the same ticket checks."""
import json

from tests.test_claims import Claiming
from trk import cli as C


class WorkerStops(Claiming):
    def test_a_guarded_finish_releases_only_its_own_assignment(self):
        other = self.ws()
        self.claim(other, 'iris')
        for end in ('stage=verified', 'status=done', 'status=closed'):
            with self.subTest(change=end):
                n = self.ws(outcome='All samples match')
                self.claim(n, 'iris')
                self.ok('set', str(n), end, 'status_reason=confirmed', '--actor', 'iris',
                        '--if-event', C.row_revision(self.d, n))
                self.assertIsNotNone(self.row(n)['ended_at'])
                self.assertIsNone(self.row(other)['ended_at'])
                self.ok('set', str(n), 'status=in_progress', '--actor', 'next')
                self.assertEqual(self.claim(n, 'next')['holder'], 'next')

    def test_verified_stage_respects_each_guarded_finish_check(self):
        for obstacle in ('decision', 'item', 'mail'):
            with self.subTest(obstacle=obstacle):
                n = self.ws('Check samples', outcome='All samples match')
                self.claim(n, 'iris')
                if obstacle == 'decision':
                    self.ins('decisions', ws_id=n, question='Which batch?')
                elif obstacle == 'item':
                    self.item(n)
                else:
                    self.ok('tell', str(n), 'Check the second batch', '--as', 'lead')
                guard = ('status_reason=Samples match', '--actor', 'iris', '--if-event', C.row_revision(self.d, n))
                before = list(self.d.iterdump())
                error = self.bad('set', str(n), 'status=done', *guard)
                self.assertEqual(self.bad('set', str(n), 'stage=verified', *guard), error)
                self.assertEqual(list(self.d.iterdump()), before)
        n = self.ws('Clear batch', outcome='All samples match')
        brief = self.claim(n, 'iris', '--brief')
        self.ok('set', str(n), 'stage=verified', 'status_reason=Samples match',
                '--actor', 'iris', '--if-event', brief['revision'])
        self.assertEqual(self.status(n), 'done')

    def ticket_leases(self):
        with open(C.CONFIG_FILE, 'w') as f:
            json.dump({'me': 'Alex', 'claim_renewal': 'ticket'}, f)

    def test_expired_worker_cannot_finish_from_an_unchanged_brief(self):
        self.ticket_leases()
        n = self.ws()
        brief = self.claim(n, 'iris', '--brief')
        self.lapse(n)
        before = list(self.d.iterdump())
        err = self.bad('done', str(n), 'Samples match', '--actor', 'iris', '--if-event', brief['revision'])
        self.assertIn('expired', err)
        self.assertEqual(list(self.d.iterdump()), before)
        fresh = self.claim(n, 'next', '--brief')
        self.ok('done', str(n), 'Samples match', '--actor', 'next', '--if-event', fresh['revision'])
        self.assertEqual(self.status(n), 'done')

    def test_expiry_withholds_report_commands_and_stops_item_sessions(self):
        self.ticket_leases()
        n = self.ws()
        i = self.item(n)
        item = 'item:%d' % i
        self.claim(n, 'iris')
        self.lapse(n)
        before = list(self.d.iterdump())
        for who in ('iris', 'next'):
            for target in (str(n), item):
                with self.subTest(worker=who, target=target):
                    brief = json.loads(self.ok('brief', target, '--as', who, '--json'))
                    self.assertEqual(len(brief['commands']), 0)
                    self.assertIn('expired', brief['coordination'])
            with self.subTest(worker=who, action='report'):
                self.bad('event', item, 'Late note', '--actor', who, '--parent', str(n),
                         '--if-event', C.item_revision(self.d, n, i))
            for mode in ('--brief', '--print'):
                with self.subTest(worker=who, action=mode):
                    self.assertEqual(self.cli('work', item, '--actor', who, mode)[0], 1)
        self.assertTrue(list(self.d.iterdump()) == before, 'a rejected start or report changed the board')
        self.assertTrue(self.claim(n, 'next', '--brief')['commands'])
        self.ok('work', item, '--actor', 'next', '--print')
        self.assertEqual(len(self.sql('SELECT * FROM sessions WHERE item_id=?', i)), 1)

    def test_expired_handback_keeps_only_the_report(self):
        self.ticket_leases()
        n = self.ws(next_step='Check the sample')
        revision = self.claim(n, 'iris', '--brief')['revision']
        self.lapse(n)
        report = ('handback', str(n), 'head=abcdef1', 'proved=Late check', 'red=none', 'lead=Review', '--as', 'iris')
        before = list(self.d.iterdump())
        self.assertIn('expired', self.bad(*report, '--if-event', revision))
        self.assertEqual(list(self.d.iterdump()), before)
        ticket = self.sql('SELECT * FROM workstreams WHERE id=?', n)
        lease = self.row(n)
        receipt = self.ok(*report)
        self.assertIn('expired', receipt)
        self.assertEqual(self.sql('SELECT * FROM workstreams WHERE id=?', n), ticket)
        self.assertEqual(self.row(n), lease)
        self.assertFalse(self.sql('SELECT id FROM refs WHERE ws_id=?', n))
        saved, = json.loads(self.ok('handbacks', '--json'))
        self.assertEqual((saved['head'], saved['proved']), ('abcdef1', 'Late check'))

    def test_default_worker_leases_keep_expired_work_and_handback(self):
        n = self.ws()
        item = 'item:%d' % self.item(n)
        self.claim(n, 'iris')
        self.lapse(n)
        self.assertTrue(json.loads(self.ok('brief', item, '--as', 'iris', '--json'))['commands'])
        self.ok('work', item, '--actor', 'iris', '--brief')
        self.ok('handback', str(n), 'head=none', 'proved=Late check', 'red=none', 'lead=Review', '--as', 'iris')
        self.assertEqual(self.status(n), 'waiting')
        self.assertIsNotNone(self.row(n)['ended_at'])

    def inbox(self, who, *flags):
        data = json.loads(self.ok('inbox', '--json', '--as', who, *flags))
        return [m['text'] for m in data['mail']]

    def test_expired_reader_leaves_ticket_mail_for_the_successor(self):
        self.ticket_leases()
        n, active = self.ws(), self.ws()
        self.claim(n, 'iris')
        self.claim(active, 'iris')
        self.lapse(n)
        receipt = self.ok('tell', str(n), 'For the next holder', '--as', 'lead')
        self.ok('tell', '@iris', 'Direct', '--as', 'lead')
        self.ok('tell', str(active), 'Current job', '--as', 'lead')
        with self.subTest(view='receipt'):
            self.assertIn('the next holder gets it', receipt)
            self.assertNotIn('iris or', receipt)
        with self.subTest(view='preview'):
            self.assertEqual(self.inbox('iris', '--recent', '--peek'), ['Current job', 'Direct'])
        with self.subTest(view='read'):
            self.assertEqual(self.inbox('iris', '--full'), ['Direct', 'Current job'])
            self.assertEqual(self.row(n)['mail_seen'], 0)
        with self.subTest(view='takeover'):
            self.assertEqual(self.claim(n, 'next')['mail'], 1)
            self.assertEqual(self.inbox('next'), ['For the next holder'])
            self.assertEqual(self.inbox('next'), [])

    def test_default_worker_leases_keep_the_old_inbox_behaviour(self):
        n = self.ws()
        self.claim(n, 'iris')
        self.lapse(n)
        self.ok('tell', str(n), 'Still available', '--as', 'lead')
        self.assertEqual(self.inbox('iris'), ['Still available'])
        self.assertEqual(self.claim(n, 'next')['mail'], 0)
