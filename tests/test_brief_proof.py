"""Worker verification hints use the same evidence as done. Disposable boards only."""
import json
from pathlib import Path

from tests.test_short_reads import Base


class BriefProof(Base):
    def setUp(self):
        super().setUp()
        self.config(done_needs_proof=True, sources=['improve record', 'tracker'])

    def check(self, w, ref, state, source='improve record'):
        self.ok('check', str(w), ref, 'source=' + source, 'kind=work_item',
                'via=Private receipt', 'state=' + state, 'url=https://example.invalid/private', 'title=Private title')

    def test_verification_describes_the_current_gap_P1598(self):
        for case in ('no evidence', 'manual state', 'cancelled only', 'open exception', 'reopened', 'unlinked finding'):
            with self.subTest(case=case):
                w = self.ws(details='See P345 twice, P345' if case == 'unlinked finding' else '')
                expected, count = [], 0
                if case == 'manual state':
                    self.ok('add', 'ref', str(w), 'ref=manual', 'source=tracker', 'kind=change', 'state=done')
                if case == 'cancelled only':
                    self.check(w, 'P567', 'cancelled')
                if case in ('open exception', 'reopened', 'unlinked finding'):
                    self.check(w, 'P123', 'done')
                if case in ('open exception', 'reopened'):
                    expected, count = ['P234' if case == 'open exception' else 'P123'], 1
                    self.check(w, expected[0], 'open')
                if case == 'unlinked finding':
                    expected = ['P345']
                before = list(self.d.iterdump())
                row = self.js('brief', str(w))
                text = self.ok('brief', str(w))
                self.assertEqual(list(self.d.iterdump()), before)
                self.assertIn('verification', row)
                hint = row['verification']
                self.assertTrue(hint['required'])
                self.assertEqual((hint['refs'], hint['unsettled']), (expected, count))
                self.assertEqual(hint['unlinked'], int(case == 'unlinked finding'))
                self.assertEqual(hint['needs_done_check'], case in ('no evidence', 'manual state', 'cancelled only', 'reopened'))
                self.assertIn(hint['next'], text)
                self.assertIn('Verification', text)
                self.assertIn('done_needs_proof', self.bad('done', str(w)))

    def test_check_notes_cannot_bypass_the_limit_or_leak_a_link(self):
        w = str(self.ws())
        self.ok('event', w, 'check latch: left -> right (measure again)')
        self.check(w, 'P1599', 'open')
        self.check(w, 'https://example.invalid/secret', 'open', 'tracker')
        self.check(w, 'A private detail', 'open')
        self.check(w, 'P1600', 'open')
        self.check(w, 'P1601', 'open')
        self.check(w, 'A private detail', 'done')
        self.check(w, 'A private detail', 'open')
        for command in [('claim', w, '--brief'), ('brief', w)]:
            row = self.js(*command, '--as', 'iris')
            text = self.ok(*command, '--as', 'iris')
            for result in (str(row), text):
                self.assertNotRegex(result, r'Private receipt|Private title|A private detail|example\.invalid|P1600|P1601')
                self.assertIn('check latch: left -> right (measure again)', result)
            hint = row['verification']
            self.assertEqual(hint['refs'], ['P1599', 'ref:2', 'ref:3'])
            self.assertEqual(hint['unsettled'], 5)
            self.assertIn('5 unsettled', text)
            for ref in hint['refs']:
                self.assertIn(ref, text)
            self.assertIn(hint['next'], text)
            self.assertIn(' handback ', row['commands'][-2])
            self.assertIn(' done ', row['commands'][-1])
            self.assertIn('--if-event ' + row['revision'], row['commands'][-1])
        self.assertEqual(row, self.js('brief', w, '--as', 'iris'))

    def test_imported_and_reopened_refs_stay_on_the_timeline(self):
        for case in ('import', 'reopen after done'):
            with self.subTest(case=case):
                w = self.ws()
                ref = 'https://example.invalid/secret'
                if case == 'import':
                    doc = Path(self.tmp) / 'input.json'
                    doc.write_text(json.dumps({'evidence': [dict(ws=w, role='work_items', ref=ref, source='tracker',
                                                                 proposed_state='open', summary='Read it', via='Private receipt')]}))
                    self.ok('ingest', str(doc))
                else:
                    self.check(w, ref, 'done', 'tracker')
                    self.ok('done', str(w))
                    self.check(w, ref, 'open', 'tracker')
                self.assertIn(ref, self.ok('timeline', str(w)))
                for command in [('claim', str(w), '--brief'), ('brief', str(w))]:
                    row = self.js(*command, '--as', 'iris')
                    self.assertNotIn('example.invalid', str(row))
                    self.assertNotIn('example.invalid', self.ok(*command, '--as', 'iris'))
                    self.assertEqual(row['verification']['unsettled'], 1)

    def test_same_count_replacement_and_latest_settled_check(self):
        w = self.ws()
        self.check(w, 'P123', 'open')
        row = self.js('brief', str(w))
        self.assertIn('verification', row)
        self.assertEqual(row['verification']['refs'], ['P123'])
        self.check(w, 'P123', 'done')
        self.check(w, 'P234', 'blocked')
        self.assertEqual(self.js('brief', str(w))['verification']['refs'], ['P234'])
        self.check(w, 'P234', 'cancelled')
        self.assertNotIn('verification', self.js('brief', str(w)))
        self.ok('done', str(w))

    def test_optional_board_and_signed_completion(self):
        w = self.ws()
        self.config(done_needs_proof=False)
        self.assertNotIn('verification', self.js('brief', str(w)))
        self.check(w, 'P123', 'open', 'tracker')
        row = self.js('brief', str(w))
        self.assertIn('verification', row)
        hint = row['verification']
        self.assertFalse(hint['required'])
        self.assertFalse(hint['needs_done_check'])
        self.assertIn('optional', self.ok('brief', str(w)))
        self.config(done_needs_proof=True)
        self.ins('decisions', ws_id=w, question='Which option?', status='decided', quote='Plan A')
        self.assertIn('verification', self.js('brief', str(w)))
        self.ins('decisions', ws_id=w, question='Done: shipped?', status='decided', quote='Yes')
        self.assertNotIn('verification', self.js('brief', str(w)))
        self.assertNotIn('Verification', self.ok('brief', str(w)))
        self.ok('done', str(w))

    def test_a_follow_up_settles_the_link_without_exposing_the_other_ticket(self):
        w = self.ws(details='P345 P456 P567 P678 P345')
        self.check(w, 'build', 'done', 'tracker')
        row = self.js('brief', str(w))
        self.assertIn('verification', row)
        self.assertEqual(row['verification']['unlinked'], 4)
        self.assertEqual(row['verification']['refs'], ['P345', 'P456', 'P567'])
        other = self.ws('Separate review', comms_rules='restricted')
        for ref in ('P345', 'P456', 'P567', 'P678'):
            self.check(other, ref, 'open')
        brief = self.js('brief', str(w))
        self.assertNotIn('verification', brief)
        self.assertNotIn('Separate review', str(brief))
        self.ok('done', str(w))

    def test_workstream_proof_stays_out_of_items_and_hidden_rows(self):
        for fields in (dict(comms_rules='ask'), dict(boundary_ok=0), dict(data_class='hr'), dict(parked=1),
                       dict(status='parked'), dict(status='closed'), dict(status='done')):
            w = self.ws(**fields)
            self.check(w, 'P123', 'open')
            self.assertNotIn('verification', self.js('brief', str(w)))
            self.assertNotIn('P123', self.ok('brief', str(w)))
        target = 'item:%d' % self.item(self.ws())
        self.assertNotIn('verification', self.js('brief', target))
