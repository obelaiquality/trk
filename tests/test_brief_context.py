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
        detail = self.read(w)
        self.assertNotIn('decision', detail['context'])
        self.assertIn('Open decision or approval', detail['holds'])
        self.assertFalse(any(' done ' in c for c in detail['commands']))

    def test_an_answer_requires_an_identifiable_reader_and_the_whole_choice_P1700(self):
        for failure in ('empty', 'blank', 'long', 'reopened', 'unnamed', 'intact'):
            with self.subTest(answer=failure):
                w = self.ws('Sample', owner='Artist', status='waiting', waiting_on='Alex', priority='P1')
                d = self.answer(w)
                quote = {'empty': '', 'blank': '   ', 'long': 'Yes ' * 500 + 'unless it rains'}.get(failure, 'Choose teal')
                cli.patch_decision(self.d, d, dict(quote=quote), 'lead')
                if failure == 'reopened':
                    cli.patch_decision(self.d, d, dict(status='open'), 'lead')
                if failure == 'unnamed':
                    with mock.patch.dict(os.environ, TRK_ACTOR=''):
                        brief = json.loads(self.ok('brief', str(w), '--context', '--json'))
                    self.assertNotIn('--decision', ' '.join(brief['commands']))
                    continue
                brief = self.claim(w, 'rowan', '--brief')
                detail = self.read(w)
                if failure == 'intact':
                    self.assertIn('--decision', ' '.join(brief['commands']))
                    self.assertEqual(detail['context']['decision']['quote'], quote)
                    continue
                for b in (brief, detail):
                    self.assertNotIn('--decision', ' '.join(b['commands']))
                    self.assertNotIn('Yes ', json.dumps(b))
                    self.assertNotIn('Choose teal', json.dumps(b))
                if failure in ('empty', 'blank'):
                    self.assertNotIn('unapplied_decision', detail)
                    self.bad('event', str(w), 'Tested option', '--decision', str(d),
                             '--actor', 'rowan', '--if-event', detail['revision'])
                    self.ins('events', ws_id=w, actor='Artist', kind='note', text='Reviewed')
                    summary = json.loads(self.ok('q', 'brief', '--json'))
                    self.assertIn(w, [a['ws_id'] for a in summary['decisions']])
                    self.assertNotIn(w, summary['acted'])
                else:
                    self.assertIn('unless it rains' if failure == 'long' else 'Choose teal',
                                  self.ok('timeline', str(w), '--json'))

    def test_later_reversal_stays_in_the_timeline(self):
        w = self.ws()
        d = self.answer(w)
        cli.patch_decision(self.d, d, dict(quote='Follow the line'), 'lead')
        cli.patch_decision(self.d, d, dict(status='reversed'), 'lead')
        self.ok('event', str(w), 'Marker on the wall', '--kind', 'note')
        self.assertIn('Follow the line', self.ok('timeline', str(w), '--json'))
        for option in ([], ['--context']):
            txt = self.ok('brief', str(w), '--as', 'artist', *option)
            self.assertIn('Marker on the wall', txt)
            self.assertNotIn('Follow the line', txt)

    def test_only_the_current_receipt_reaches_a_worker_P1700(self):
        for change in ('reversed', 'open', 'corrected', 'replaced', 'blank', 'unrelated'):
            with self.subTest(change=change):
                w = self.ws()
                d = self.answer(w)
                self.claim(w, 'rowan')
                proof = 'Checked the south entrance'
                self.ok('event', str(w), proof, '--decision', str(d), '--actor', 'rowan',
                        '--if-event', self.read(w)['revision'])
                if change == 'replaced':
                    self.answer(w, quote='North arch')
                elif change == 'unrelated':
                    self.ok('event', str(w), 'Rehearsal follows')
                else:
                    edit = dict(status=change) if change in ('reversed', 'open') else dict(
                        quote='North arch' if change == 'corrected' else ' ')
                    cli.patch_decision(self.d, d, edit, 'lead')
                self.assertIn(proof, self.ok('timeline', str(w), '--json'))
                for result in (self.ok('brief', str(w), '--as', 'rowan'), json.dumps(self.read(w))):
                    self.assertEqual(proof in result, change == 'unrelated')

    def test_a_ticket_with_an_open_dependency_cannot_finish(self):
        w = self.ws()
        other = self.ws('Restricted', data_class='finance')
        self.ins('dependencies', ws_id=w, blocked_by_ws=other)
        worker = self.claim(w, 'rowan', '--brief')
        for d in (worker, self.read(w)):
            self.assertFalse(any(' done ' in s for s in d['commands']))
            self.assertTrue(any(' handback ' in s for s in d['commands']))
        self.ok('done', str(other), 'Ready')
        self.assertTrue(any(' done ' in s for s in self.read(w)['commands']))

    def test_incoming_context_invalidates_destination_brief_P1701(self):
        for move in ('decision', 'commitment'):
            with self.subTest(move=move):
                src, dest = self.ws('Source'), self.ws('Destination', owner='lead')
                if move == 'decision':
                    row = self.answer(src, quote='Original choice')
                    edit = 'quote=New choice'
                else:
                    row = self.ins('commitments', ws_id=src, what='Original promise')
                    edit = 'what=New promise'
                before = self.claim(dest, 'rowan', '--brief')['revision']
                self.ok('set', '%s:%d' % (move, row), 'ws_id=%d' % dest, edit, '--actor', 'lead')
                finish = ('done', str(dest), 'Checked', '--actor', 'rowan', '--if-event')
                self.assertIn('changed since', self.bad(*finish, before))
                after = self.read(dest)
                self.assertNotEqual(after['revision'], before)
                self.assertIn(edit.split('=')[1], json.dumps(after['context']))
                if move == 'decision':
                    self.assertEqual(after.get('unapplied_decision'), row)
                self.assertNotIn('Original', self.ok('timeline', str(dest), '--all', '--json'))
                self.ok(*finish, after['revision'])

    def test_receiving_a_row_is_not_work_on_an_answer(self):
        for move in ('item', 'decision', 'commitment'):
            with self.subTest(move=move):
                src, dest = self.ws(), self.ws(owner='lead')
                if move == 'item':
                    row = self.item(src)
                elif move == 'decision':
                    row = self.answer(src)
                else:
                    row = self.ins('commitments', ws_id=src, what='Cut a reel')
                current = self.answer(dest)
                cli.patch_decision(self.d, current, dict(quote='West arch'), 'lead')
                self.ok('set', '%s:%d' % (move, row), 'ws_id=%d' % dest, '--actor', 'lead')
                self.assertEqual(self.read(dest).get('unapplied_decision'), current)
                self.ok('set', str(dest), 'next_step=Confirm the arch moved here.', '--actor', 'lead')
                self.assertNotIn('unapplied_decision', self.read(dest))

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
