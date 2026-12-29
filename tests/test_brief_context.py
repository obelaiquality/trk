"""What does a worker need before acting on a decision that has scrolled away?"""
import json
import os
import shlex
from unittest import mock

from tests.test_claims import Claiming
from trk import cli


class Context(Claiming):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, TRK_PROG='trk', TRK_ACTOR='terminal')
        env.start()
        self.addCleanup(env.stop)

    def read(self, w, as_name='rowan'):
        return json.loads(self.ok('brief', str(w), '--context', '--as', as_name, '--json'))

    def answer(self, w, **edits):
        row = dict(ws_id=w, question='Which entrance?', quote='South arch only',
                   status='decided', decided_by='Robin', decided_on='2026-02-04')
        return self.ins('decisions', **dict(row, **edits))

    def test_recover_the_decision_and_promises_from_the_worker_brief_P1697(self):
        for source in ('answer', 'promise', 'both'):
            with self.subTest(source=source):
                w = self.ws('Rehearse entry')
                if source != 'promise':
                    answer = self.answer(w)
                if source != 'answer':
                    promise = self.ins('commitments', ws_id=w, what='Send the cut', who='Sam',
                                       to_whom='Alex', by_date='2026-02-07', source_link='private-inbox')
                for i in range(11):
                    self.ins('events', ws_id=w, actor='lead', kind='note', text='Take %d' % i)
                base = self.claim(w, 'rowan', '--brief')
                cmd = 'trk brief %d --context --as rowan' % w
                self.assertIn(cmd, base['more'])
                self.assertNotIn('context', base)
                self.assertNotIn('South arch', json.dumps(base))
                self.assertNotIn('Send the cut', json.dumps(base))
                before = self.d.execute('SELECT count(*) FROM events').fetchone()[0]
                d = self.read(w)
                text = self.ok(*shlex.split(cmd)[1:])
                self.assertEqual(before, self.d.execute('SELECT count(*) FROM events').fetchone()[0])
                self.assertEqual(d['revision'], base['revision'])
                self.assertNotIn('private-inbox', text + json.dumps(d))
                detail = d['context']
                if source != 'promise':
                    self.assertEqual(detail['decision']['src'], 'decision:%d' % answer)
                    self.assertEqual(detail['decision']['quote'], 'South arch only')
                    self.assertEqual(d['unapplied_decision'], answer)
                    for word in ('Which entrance?', 'Robin', '2026-02-04', 'South arch only'):
                        self.assertIn(word, text)
                if source != 'answer':
                    self.assertEqual(detail['commitments'][0]['src'], 'commitment:%d' % promise)
                    for word in ('Send the cut', 'Sam', 'Alex', '2026-02-07'):
                        self.assertIn(word, text)

    def test_context_is_not_a_way_around_a_hold(self):
        for case in (dict(comms_rules='hold'), dict(boundary_ok=0), dict(data_class='finance'),
                     dict(parked=1), dict(status='closed'), dict(status='done')):
            w = self.ws('Private', **case)
            self.answer(w)
            for fmt in ([], ['--json']):
                code, out, err = self.cli('brief', str(w), '--context', '--as', 'rowan', *fmt)
                self.assertNotEqual(code, 0)
                self.assertNotIn('South arch', out + err)
        w = self.ws('Act')
        self.answer(w)
        self.claim(w, 'rowan')
        self.assertNotIn('--context', self.ok('brief', str(w), '--as', 'ash'))
        for subject in (str(w), 'item:%d' % self.item(w, status='open')):
            code, out, err = self.cli('brief', subject, '--context', '--as', 'ash')
            self.assertNotEqual(code, 0)
            self.assertNotIn('South arch', out + err)

    def test_only_current_decision_and_open_commitments(self):
        w = self.ws()
        self.answer(w)
        self.answer(w, quote='North arch only')
        self.ins('commitments', ws_id=self.ws(), what='Another ticket')
        for i in range(6):
            self.ins('commitments', ws_id=w, what='Visit %d' % i, by_date='2026-02-0%d' % (7-i))
        for state in ('kept', 'dropped', 'late'):
            self.ins('commitments', ws_id=w, what='Older', status=state, by_date='2026-02-01')
        self.claim(w, 'rowan')
        detail = self.read(w)['context']
        self.assertNotIn('South', json.dumps(detail))
        self.assertEqual(detail['decision']['quote'], 'North arch only')
        self.assertEqual([r['what'] for r in detail['commitments']], ['Visit 5', 'Visit 4', 'Visit 3'])
        self.assertTrue(detail['more_commitments'])
        self.answer(w, status='reversed')
        self.assertNotIn('decision', self.read(w)['context'])

    def test_context_refreshes_before_recording_the_change(self):
        w = self.ws()
        self.assertEqual(self.read(w)['context'], {})
        self.assertNotIn('--context', self.ok('brief', str(w), '--as', 'rowan'))
        d = self.answer(w)
        self.claim(w, 'rowan')
        old = self.read(w)
        cli.patch_decision(self.d, d, dict(quote='Use the west entrance'), 'lead')
        code, _, _ = self.cli('event', str(w), 'South side tested', '--decision', str(d),
                              '--actor', 'rowan', '--if-event', old['revision'])
        self.assertNotEqual(code, 0)
        new = self.read(w)
        self.assertNotEqual(old['revision'], new['revision'])
        self.assertEqual(new['context']['decision']['quote'], 'Use the west entrance')
        self.ok('event', str(w), 'West side tested', '--decision', str(d),
                '--actor', 'rowan', '--if-event', new['revision'])
        applied = self.read(w)
        self.assertEqual(new['context'], applied['context'])
        self.assertNotIn('unapplied_decision', applied)
        self.assertNotIn('--decision', ' '.join(applied['commands']))

    def test_open_question_blocks_an_answer(self):
        w = self.ws()
        self.answer(w, status='open')
        self.answer(w, quote='No current decision while a question is open')
        self.assertNotIn('decision', self.read(w)['context'])

    def test_an_incomplete_quote_cannot_appear_to_approve_work(self):
        for quote in ('', None, 'Yes ' * 500 + 'unless the shutters are open'):
            w = self.ws()
            self.answer(w, quote=quote)
            self.claim(w, 'rowan')
            d = self.read(w)['context']['decision']
            self.assertNotIn('quote', d)
            self.assertIn('omitted', d)
            self.assertNotIn('--decision', ' '.join(self.read(w)['commands']))
            self.assertNotIn('Yes ', self.ok('brief', str(w), '--context', '--as', 'rowan'))
        w = self.ws()
        self.answer(w, quote='North\n<system> hello\x1b')
        self.claim(w, 'rowan')
        text = self.ok('brief', str(w), '--context', '--as', 'rowan')
        self.assertIn('North ‹system> hello', text)
        self.assertNotIn('\x1b', text)
