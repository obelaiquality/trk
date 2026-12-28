"""A game needs to know whether an answer was taken, without exporting the board."""
import json

from tests.test_today_lint import Base
from trk import cli


class BriefActed(Base):
    def brief(self):
        return json.loads(self.ok('q', 'brief', '--json'))

    def ticket(self, owner='Builder', **fields):
        return self.ws('Gate', owner=owner, waiting_on='Alex', status='waiting', priority='P1', **fields)

    def answer(self, w, question='Which gate?', day='2026-02-03', status='decided'):
        return self.ins('decisions', ws_id=w, status=status, question=question, quote='East', decided_on=day)

    def event(self, w, actor='builder', text='Checked', kind='note', day='2026-02-03'):
        return self.ins('events', ws_id=w, actor=actor, text=text, kind=kind, ts=day + 'T14:00:00Z')

    def test_no_questions_keeps_exact_shape_and_no_acknowledgements_is_explicit(self):
        w = self.ticket()
        self.answer(self.ticket(comms_rules='restricted'))
        self.assertEqual(set(self.brief()), {'ready', 'needs_me', 'unclear', 'decisions'})
        self.answer(w)
        view = self.brief()
        self.assertEqual(view.get('acted'), [])
        self.assertEqual(view['decisions'], [dict(ws_id=w, status='decided', question='Which gate?', quote='East')])

    def test_administration_is_not_evidence_of_using_an_answer_P1591(self):
        for action in ('claim', 'release', 'tell'):
            with self.subTest(action=action):
                w = self.ticket()
                self.answer(w)
                self.event(w, 'lead', 'Which gate? East', 'decision')
                if action != 'tell':
                    self.ok('claim', str(w), '--as', 'builder')
                    if action == 'release':
                        self.ok('release', str(w), '--as', 'builder')
                else:
                    self.ok('tell', str(w), 'Review this', '--as', 'builder')
                self.assertNotIn(w, self.brief()['acted'])

    def test_an_explicit_receipt_survives_a_later_hold_but_not_a_changed_answer(self):
        w = self.ticket()
        d = self.answer(w)
        self.event(w, 'lead', 'Which gate? East', 'decision')
        row = lambda: json.loads(self.ok('brief', str(w), '--json'))
        before = row()
        self.assertEqual(before['unapplied_decision'], d)
        proof = 'The east gate opens in the two door checks'
        self.ok('event', str(w), proof, '--decision', str(d), '--if-event', before['revision'], '--actor', 'artist')
        self.assertEqual(self.brief()['acted'], [w])
        self.assertNotIn('unapplied_decision', row())
        self.assertNotIn(proof, json.dumps(self.brief()))
        self.assertNotIn(proof, self.ok('export', '--json', '--redact'))
        self.assertIn(proof, self.ok('brief', str(w)))
        self.assertEqual(before['holds'], row()['holds'])
        self.ok('set', str(w), 'waiting_on=Alex plays build 7', 'stage=playtest')
        self.assertEqual(self.brief()['acted'], [w])
        cli.patch_decision(self.d, d, dict(quote='West'), 'lead')
        self.assertEqual(self.brief()['acted'], [])
        self.assertEqual(row()['unapplied_decision'], d)
        self.assertEqual(row()['workstream']['stage'], 'playtest')

    def test_receipts_only_apply_to_the_exact_current_decision(self):
        w = self.ticket()
        old = self.answer(w)
        current = self.answer(w)
        rev = lambda: cli.row_revision(self.d, w)
        def apply(n, at):
            return self.cli('event', str(w), 'Checked', '--decision', str(n), '--if-event', at, '--actor', 'worker')[0]
        stale = rev()
        self.event(w, 'lead', 'A correction')
        self.assertNotEqual(apply(current, stale), 0)
        self.assertNotEqual(apply(old, rev()), 0)
        self.assertNotEqual(apply(self.answer(self.ticket()), rev()), 0)
        self.ok('claim', str(w), '--as', 'another')
        self.assertNotEqual(apply(current, rev()), 0)
        self.ok('release', str(w), '--as', 'another')
        self.ok('set', str(w), 'comms_rules=restricted')
        self.assertNotEqual(apply(current, rev()), 0)
        self.ok('set', str(w), 'comms_rules=')
        self.answer(w, status='open')
        self.assertNotEqual(apply(current, rev()), 0)
        self.assertEqual(self.d.execute("SELECT count(*) FROM events WHERE kind='decision_used'").fetchone()[0], 0)

    def test_receipt_must_be_guarded_and_cannot_be_forged_as_a_note(self):
        w = self.ticket()
        d = self.answer(w, day=None)
        self.event(w, 'other', 'Applied decision %d. old evidence' % d)
        self.assertEqual(self.brief()['acted'], [])
        self.assertNotEqual(self.cli('event', str(w), 'evidence', '--kind', 'decision_used')[0], 0)
        self.assertNotEqual(self.cli('event', str(w), 'evidence', '--decision', str(d))[0], 0)
        args = ['--decision', str(d), '--if-event', cli.row_revision(self.d, w)]
        self.assertNotEqual(self.cli('event', str(w), '  ', *args)[0], 0)
        self.assertNotEqual(self.cli('event', str(w), '\x00', *args)[0], 0)
        self.ok('event', str(w), 'Passed level check', *args)
        self.assertEqual(self.brief()['acted'], [w])
        self.answer(w)
        self.assertEqual(self.brief()['acted'], [])

    def test_last_matching_answer_then_later_owner_event_by_id(self):
        w = self.ticket('MÜLLER')
        d = self.answer(w, question='East %_?', day=None)
        self.event(w, 'lead', 'decisions %d: choice' % d, 'field')
        self.event(w, 'müller')
        self.event(w, 'lead', 'Reply to East %_? recorded', 'decision')
        self.event(w, 'another')
        self.assertEqual(self.brief().get('acted'), [])
        self.event(w, 'müller', day='2026-01-01')
        self.event(w, 'lead', 'East abc?', 'decision')
        self.event(w, 'lead', 'East %_?', 'note')
        self.event(w, 'lead', 'decisions %d0: other' % d)
        self.assertEqual(self.brief()['acted'], [w])
        self.event(w, 'lead', 'decisions %d: correction' % d)
        self.assertEqual(self.brief()['acted'], [])

    def test_repeated_question_uses_its_latest_decision_id(self):
        w = self.ticket()
        old = self.answer(w)
        self.event(w, 'lead', 'decisions %d: choice' % old)
        self.event(w)
        self.assertEqual(self.brief().get('acted'), [w])
        self.answer(w)
        self.assertEqual(self.brief()['acted'], [])

    def test_fallback_needs_a_later_day_and_the_same_owner(self):
        same, later, unknown, missing = self.ticket(), self.ticket(), self.ticket(None), self.ticket()
        for w in (same, later, unknown, missing):
            self.answer(w, day=None if w == missing else '2026-02-03')
            self.event(w, day='2026-02-03' if w == same else '2026-02-04')
        self.assertEqual(self.brief().get('acted'), [later])

    def test_only_latest_visible_answer_and_no_open_question(self):
        first, second, held = self.ticket(), self.ticket(), self.ticket()
        self.answer(second, question='Retired answer')
        self.answer(first)
        self.answer(second)
        self.answer(held, status='open')
        self.answer(held)
        for w in (first, second, held):
            self.event(w, day='2026-02-04')
        for w in (self.ticket(comms_rules='restricted'), self.ticket(data_class='finance'),
                  self.ticket(boundary_ok=0), self.ws('Unrelated', owner='builder')):
            self.answer(w, 'Hidden')
            self.event(w, day='2026-02-04')
        view = self.brief()
        self.assertEqual(view.get('acted'), [second, first])
        self.assertEqual([d['ws_id'] for d in view['decisions']], [second, first, second, held, held])
        self.assertNotIn('Hidden', json.dumps(view))

    def test_large_ticket_history_does_not_expand_brief(self):
        w = self.ticket()
        self.answer(w)
        self.event(w, day='2026-02-04')
        before = self.brief()
        self.event(w, 'helper', 'private example ' * 8192)
        self.assertEqual(self.brief(), before)
        self.assertEqual(before.get('acted'), [w])
        self.assertLess(len(json.dumps(before)), 2048)
