"""Owner activity can quiet a reminder before anyone records proof."""
import json
import os
import shlex
from unittest.mock import patch

from tests.test_claims import Claiming
from trk import cli


class AnswerProof(Claiming):
    def ticket(self, imported=False):
        w = self.ws('Which gate?', owner='iris', status='waiting', waiting_on='Alex', priority='P1')
        n = self.ins('decisions', ws_id=w, question='Gate?', quote='West', status='decided',
                     decided_by='Jo', decided_on='2025-01-01')
        if not imported:
            self.ok('set', 'decision:%d' % n, 'quote=East', '--actor', 'lead')
        self.ins('events', ws_id=w, ts='2025-01-02T14:00:00Z', actor='iris', kind='note', text='I have not started')
        return w, n

    def brief(self, w, *flags):
        return json.loads(self.ok('brief', str(w), '--json', '--as', 'reed', *flags))

    def submit(self, w, n, revision=None):
        return ['event', str(w), 'Two route checks passed', '--decision', str(n),
                '--if-event', revision or cli.row_revision(self.d, w), '--actor', 'reed']

    def test_owner_activity_leaves_room_for_proof_P1709(self):
        for case in ('note', 'import', 'direct', 'oversize'):
            with self.subTest(case=case), patch.dict(os.environ, TRK_PROG='trk'):
                w, n = self.ticket(imported=case == 'import')
                if case == 'oversize':
                    self.ok('set', 'decision:%d' % n, 'quote=' + 'Yes ' * 301 + 'unless it rains')
                    self.bad(*self.submit(w, n))
                    continue
                self.assertIn(w, json.loads(self.ok('q', 'brief', '--json'))['acted'])
                short = self.brief(w)
                self.assertNotIn('unapplied_decision', short)
                self.assertNotIn('--decision', str(short['commands']))
                command = self.submit(w, n)
                if case != 'direct':
                    detail = self.brief(w, '--context')
                    self.assertEqual(detail['revision'], short['revision'])
                    self.assertNotIn('unapplied_decision', detail)
                    self.assertIn('--decision', str(detail['commands']))
                    line, = (s for s in detail['commands'] if '--decision' in s)
                    self.assertIn(line, self.ok('brief', str(w), '--context', '--as', 'reed'))
                    self.assertEqual(shlex.split(line)[1:3] + [command[2]] + shlex.split(line)[4:], command)
                self.ok(*command)
                self.bad(*self.submit(w, n))
                after = self.brief(w, '--context')
                self.assertNotIn('--decision', str(after['commands']))
                self.assertIn('Two route checks passed', str(after['notes']))
                self.assertEqual(after['workstream']['status'], 'waiting')

    def test_correction_starts_a_new_check_and_keeps_prior_proof(self):
        w, n = self.ticket()
        self.ok(*self.submit(w, n))
        stale = self.submit(w, n)
        self.ok('set', 'decision:%d' % n, 'quote=North', '--actor', 'lead')
        self.assertIn('changed since', self.bad(*stale))
        d = self.brief(w, '--context')
        self.assertEqual(d['context']['decision']['quote'], 'North')
        self.assertNotIn('Two route checks passed', str(d))
        self.assertIn('Two route checks passed', self.ok('timeline', str(w)))
        self.ok(*self.submit(w, n, d['revision']))
        self.assertEqual(len(self.sql("SELECT id FROM events WHERE kind='decision_used'")), 2)

    def test_first_receipt_still_needs_current_access(self):
        for restriction in ('claim', 'private', 'question', 'stale'):
            with self.subTest(restriction=restriction):
                w, n = self.ticket()
                before = self.submit(w, n)
                if restriction == 'claim':
                    self.claim(w, 'iris')
                elif restriction == 'private':
                    self.ok('set', str(w), 'boundary_ok=0')
                elif restriction == 'question':
                    self.ok('add', 'decision', str(w), 'question=When?')
                else:
                    self.ok('event', str(w), 'Another note')
                self.bad(*(before if restriction == 'stale' else self.submit(w, n)))
                self.assertFalse(self.sql("SELECT id FROM events WHERE kind='decision_used'"))

    def test_direct_write_uses_the_same_budget_as_the_context_card(self):
        for extra in (0, 1):
            with self.subTest(extra=extra):
                w, n = self.ticket()
                # The 1200 characters include question, answer, name and date.
                quote = 'x' * (1200 - len('Gate?Jo2025-01-01') + extra)
                self.ok('set', 'decision:%d' % n, 'quote=' + quote)
                detail = self.brief(w, '--context')
                self.assertEqual('omitted' in detail['context']['decision'], bool(extra))
                self.assertEqual('--decision' in str(detail['commands']), not extra)
                (self.bad if extra else self.ok)(*self.submit(w, n))
