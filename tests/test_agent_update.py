"""The lead must never apply a plan made on a stale view of a ticket."""
import json
import os
from unittest.mock import patch

from tests.test_worktrees import Board


class Worker(Board):
    def test_appending_a_step_keeps_the_handback_private_P1579(self):
        for field in ('lead', 'next'):
            with self.subTest(copied=field):
                n = str(self.ws('Inspect ' + field))
                private = 'Internal ' + field + '\nSecond line'
                extra = ['lead=Review', 'next=' + private] if field == 'next' else ['lead=' + private]
                self.ok('handback', n, 'head=none', 'red=none', 'proved=ok', *extra, '--as', 'worker')
                self.ok('set', n, 'next_step+=Follow up')
                self.ok('set', n, 'next_step+=Review again')
                row = lambda *flags: next(w for w in json.loads(self.ok('export', *flags))['workstreams'] if w['id'] == int(n))
                self.assertEqual(row()['next_step'], private + '\nFollow up\nReview again')
                self.assertNotIn('Internal ' + field, self.ok('export', '--redact'))
                self.ok('set', n, 'next_step=Publish results')
                self.ok('set', n, 'next_step+=Share dates')
                self.assertEqual(row('--redact')['next_step'], 'Publish results\nShare dates')

    def test_redaction_includes_copies_from_a_handback(self):
        for status in ('waiting', 'done'):
            with self.subTest(status=status):
                n = self.ws('Check')
                self.ok('handback', str(n), 'head=none', 'red=none', 'proved=PrivateProof',
                        'lead=LocalLead', 'status=' + status, '--as', 'worker')
                self.assertIn('LocalLead', self.ok('export'))
                for phrase in ('PrivateProof', 'LocalLead'):
                    self.assertNotIn(phrase, self.ok('export', '--redact'))
                self.ok('set', str(n), 'next_step=Updated')
                self.assertNotIn('LocalLead', self.ok('export', '--redact'))

    def test_restricted_tickets_and_cached_sweeps_stay_private(self):
        secret = self.ws('Restricted', boundary_ok=-1, outcome='Do not forward', status_text='job running')
        self.ws('Internal report', data_class='finance', status_text='job running')
        self.ws('Local only', comms_rules='private', status_text='job running')
        self.ws('Public', next_step='Test', status_text='job running')
        self.assertNotIn('Do not forward', self.ok('brief', str(secret)))
        item = self.ins('items', ws_id=secret, title='Private item', status='open')
        self.ok('event', str(secret), 'Not clear: Confidential')
        self.ins('decisions', ws_id=secret, status='open', question='Private decision')
        # A restricted brief is redacted. Preparing a worker session is refused,
        # even in preview mode. Check both output streams and the session table.
        code, out, err = self.cli('work', str(item), '--brief')
        self.assertEqual(code, 1)
        self.assertEqual(out, '')
        self.assertIn('not available to this worker', err)
        self.assertFalse(self.sql('SELECT * FROM sessions WHERE ws_id=?', secret))
        for view in (self.ok('brief', str(secret), '--json'), self.ok('brief', 'item:%d' % item),
                     self.ok('q', 'brief', '--json'), out, err):
            for term in ('Restricted', 'Do not forward', 'Private item', 'Internal report',
                         'Local only', 'Confidential', 'Private decision'):
                self.assertNotIn(term, view)
        report = json.loads(self.ok('sweep', '--enable', '--json'))['review']
        self.assertNotIn('missing_next_step', report)
        self.assertNotIn('shared_job_status', report)
        exported = self.ok('export', '--json', '--redact')
        for word in ('sweep.report', 'Restricted', 'Internal report', 'Local only'):
            self.assertNotIn(word, exported)

    def head(self, n):
        return json.loads(self.ok('brief', str(n), '--json'))['revision']

    def test_reviewed_write_rejects_intervening_edits_and_claims_P1578(self):
        n = self.ws('Review')
        self.ok('event', str(n), 'Read the release')
        stale = self.head(n)
        self.ok('set', str(n), 'next_step=Check it', '--if-event', stale)
        self.assertIn('changed', self.bad('set', str(n), 'next_step=Overwrite', '--if-event', stale))
        etag = self.head(n)
        self.assertNotEqual(etag, stale, 'field changes count too')
        self.ok('claim', str(n), '--as', 'other')
        self.assertIn('holds', self.bad('set', str(n), 'next_step=Replace', '--if-event', self.head(n)))
        self.ok('release', str(n), '--as', 'other')
        self.ok('tell', str(n), 'Stop', '--as', 'other')
        self.assertIn('changed', self.bad('set', str(n), 'status=waiting', '--if-event', etag))
        self.assertEqual(self.sql('SELECT next_step FROM workstreams WHERE id=?', n)[0][0], 'Check it')
        self.usage('set', str(n), 'status=waiting', '--if-event', 'yesterday')

    def test_queue_surfaces_only_pending_ids_in_one_read_P1579(self):
        n = self.ws('A single review')
        for reader in ('tester', 'artist'):
            result = self.ok('tell', '@' + reader, 'Details for the reader', '--as', 'sender')
            with self.subTest(recipient=reader), patch.dict(os.environ, TRK_ACTOR=reader):
                peek = json.loads(self.ok('q', 'brief', '--json'))
                self.assertIn('pending', peek)
                self.assertEqual(peek['pending']['refs'], [result.split()[1]])
            if reader == 'tester':
                expected = result.split()[1]
        self.ok('tell', '@other', 'Unrelated', '--as', 'sender')
        for _ in range(2):
            view = self.ok('q', 'brief', '--json')
            self.assertNotIn('Details for the reader', view)
            self.assertNotIn('Unrelated', view)
            self.assertIn('pending', json.loads(view))
            self.assertEqual(json.loads(view)['pending']['refs'], [expected])
        with patch.dict(os.environ, TRK_ACTOR=''):
            self.assertNotIn('pending', json.loads(self.ok('q', 'brief', '--json')))
        self.ok('inbox', '--full')
        self.assertNotIn('pending', json.loads(self.ok('q', 'brief', '--json')))
        self.assertEqual(self.status(n), 'in_progress')
