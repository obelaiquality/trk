"""Real CLI contenders, an interrupted client and fresh readers on an isolated board."""
import json
import os
from pathlib import Path
import subprocess
import sys

from tests.test_claims import Claiming, REAL
from trk import cli


class SwarmRecovery(Claiming):
    def pause(self, n, reason):
        return self.ok('pause', str(n), reason, '--as', 'reviewer',
                       '--if-event', cli.row_revision(self.d, n)).split()[1]

    def test_plain_finish_cannot_skip_an_acknowledged_stop(self):
        n = self.ws()
        self.claim(n, 'owl')
        ref = self.pause(n, 'Check the carrier')
        self.ok('inbox', '--as', 'owl', '--full')
        code, _, _ = self.cli('done', str(n), 'Checks passed', '--actor', 'owl')
        self.assertEqual((code, self.status(n), cli.row_revision(self.d, n)), (1, 'in_progress', ref))

    def test_ticket_lease_refuses_a_plain_finish_by_the_previous_holder(self):
        Path(self.tmp, 'c.json').write_text(json.dumps({'me': 'Alex', 'claim_renewal': 'ticket'}))
        n = self.ws()
        self.claim(n, 'first')
        self.lapse(n)
        self.client('claim', str(n), '--as', 'replacement', '--json')
        before = list(self.d.iterdump())
        code, _, err = self.cli('done', str(n), 'Delayed result', '--actor', 'first')
        self.assertEqual((code, self.status(n), self.row(n)['holder']), (1, 'in_progress', 'replacement'))
        self.assertIn('replacement holds #', err)
        self.assertEqual(list(self.d.iterdump()), before)
        self.ok('done', str(n), 'Samples checked', '--actor', 'replacement')
        self.assertEqual(self.status(n), 'done')

    def client(self, *args, interrupt=False):
        # Run the same CLI with a fresh interpreter and only this fixture's board.
        env = dict(os.environ, TRK_DB=self.db_file, TRK_CONFIG=os.path.join(self.tmp, 'c.json'),
                   TRK_PROG='python3 tools/board.py task')
        code = ('import os,sys; sys.path.insert(0,sys.argv[1]); from trk import cli; '
                'result=cli.main(sys.argv[2:]); ')
        # The inbox commit reaches SQLite, but this client never returns normally.
        code += 'os._exit(result or 73)' if interrupt else 'sys.exit(result)'
        run = subprocess.run([sys.executable, '-I', '-B', '-c', code, REAL, *args], env=env,
                             cwd=self.tmp, capture_output=True, timeout=15, text=True)
        self.assertEqual(run.returncode, 73 if interrupt else 0, run.stderr)
        if not interrupt:
            return json.loads(run.stdout)

    def test_two_contenders_interrupted_holder_and_one_resolution(self):
        n, independent = self.ws('Prepare labels'), self.ws('Check units')
        ticket = str(n)
        race = self.many(2, 'claim', ticket, '--json')
        self.assertEqual(sorted(rc for rc, _, _ in race), [0, 1], race)
        winner, = [i for i, (code, _, _) in enumerate(race) if code == 0]
        old, other = 'w%d' % winner, 'w%d' % (1 - winner)
        self.assertEqual(self.row(n)['holder'], old)
        self.assertIn('holds #' + ticket, race[1 - winner][2])
        self.assertEqual(len(self.sql("SELECT id FROM events WHERE ws_id=? AND text LIKE 'claim: none -> %'", n)), 1)
        side = self.claim(independent, other, '--brief')
        opened = cli.row_revision(self.d, n)
        self.ok('event', ticket, 'Labels prepared', '--actor', old, '--if-event', opened)
        prepared = cli.row_revision(self.d, n)
        message = self.pause(n, 'Inspect the last label')
        self.assertIn('changed since', self.bad('done', ticket, 'Late result', '--actor', old, '--if-event', prepared))
        self.client('inbox', '--as', old, '--full', interrupt=True)
        self.assertEqual(self.row(n)['mail_seen'], int(message[1:]))
        self.lapse(n)  # Only the interrupted lease expires on this temporary database.
        before = list(self.d.iterdump())
        state = self.client('resume', '--as', old, '--json')
        expired, = state['claims']
        self.assertEqual((expired['live'], expired['critical'], state['recent']), (False, [message], []))
        self.assertEqual(self.client('resume', '--as', 'new', '--json')['claims'], [])
        self.assertEqual(list(self.d.iterdump()), before)
        self.ok('done', str(independent), 'Units match', '--actor', other, '--if-event', side['revision'])
        self.assertEqual(self.status(independent), 'done')

        fresh = self.client('claim', ticket, '--as', 'new', '--brief', '--json')['revision']
        self.assertNotEqual(fresh, message)
        resumed = self.client('resume', '--as', 'new', '--json')
        current, = resumed['claims']
        self.assertEqual((current['revision'], current['critical'], resumed['recent']), (fresh, [message], []))
        resolve = ('resolve', ticket, message, 'Checked the label')
        self.assertIn('holds #', self.bad('done', ticket, 'Delayed result', '--actor', old, '--if-event', fresh))
        self.assertIn('current holder', self.bad(*resolve, '--as', old, '--if-event', fresh))
        self.assertIn('changed since', self.bad(*resolve, '--as', 'new', '--if-event', message))
        self.assertEqual(self.row(n)['holder'], 'new')
        self.ok(*resolve, '--as', 'new', '--if-event', fresh)
        settled = cli.row_revision(self.d, n)
        self.assertIn('changed since', self.bad(*resolve, '--as', 'new', '--if-event', fresh))
        self.assertIn('no open message hold', self.bad(*resolve, '--as', 'new', '--if-event', settled))
        self.assertEqual(len(self.sql("SELECT id FROM events WHERE ws_id=? AND kind='message_resolved'", n)), 1)
        self.ok('done', ticket, 'Final sample matched', '--actor', 'new', '--if-event', settled)
        self.assertEqual(self.status(n), 'done')

    def test_reopened_question_cannot_reuse_the_earlier_resolution(self):
        n = self.ws('Compare labels')
        self.claim(n, 'worker')
        first = self.pause(n, 'Check the print run')
        resolution = ('resolve', str(n), first, 'Sample matched', '--as', 'worker', '--if-event')
        self.ok(*resolution, first)
        settled = cli.row_revision(self.d, n)
        second = self.pause(n, 'New sample from another run')
        self.ok('inbox', '--as', 'worker', '--full')
        self.assertIn('changed since', self.bad('done', str(n), 'First sample', '--actor', 'worker', '--if-event', settled))
        self.assertIn('no open message hold', self.bad(*resolution, second))
        current, = self.client('resume', '--as', 'worker', '--json')['claims']
        self.assertEqual((current['revision'], current['critical']), (second, [second]))

    def test_expired_dirty_checkout_requires_a_deliberate_takeover(self):
        n = self.ws('Layout')
        self.claim(n, 'first')
        path = self.repo()
        self.ok('wt', 'add', str(n), path, '--as', 'first')
        changes = Path(path, 'unfinished.txt')
        changes.write_text('uncommitted')
        self.lapse(n)
        self.assertIn('has work', self.bad('claim', str(n), '--as', 'second'))
        self.assertEqual(self.row(n)['holder'], 'first')
        self.client('claim', str(n), '--take', '--as', 'second', '--json')
        state = self.client('resume', '--as', 'first', '--json')
        self.assertTrue(state['detached'][0]['busy'])
        self.assertFalse(state['claims'])
        self.assertNotIn(path, json.dumps(state))
        self.assertEqual(changes.read_text(), 'uncommitted')
