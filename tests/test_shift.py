"""A read-only worker summary. Only invented records and synthetic UTC windows."""
import json
import os
import sqlite3
from unittest import mock

from tests.test_today_lint import Base
from trk import cli as C

OPEN = '2026-06-01T00:00:00Z'
THEN = '2026-06-01T01:00:00Z'
END = '2026-06-01T02:00:00Z'


class Shift(Base):
    def event(self, n, kind='note', at=THEN, actor='sky'):
        return self.ins('events', ws_id=n, ts=at, kind=kind, actor=actor, text='private caption')

    def check(self, n, old=None, raw='merged', state='done', kind='change', at=THEN, ref=None,
              actor='sky', link='private link'):
        ref = ref or self.ins('refs', ws_id=n, ref=link, state=state, raw_state=raw, kind=kind)
        return self.ins('checks', ws_id=n, ref_id=ref, ref=link, prev_state=old,
                        state=state, raw_state=raw, ts=at, actor=actor, via='private evidence',
                        verdict='first' if not old else 'confirmed' if old == state else 'changed')

    def read(self, *args):
        return json.loads(self.ok('resume', '--as', 'sky', '--since', OPEN, '--until', END, '--json', *args))

    def test_one_decision_first_no_payload_and_no_hidden_writes(self):
        earlier = self.ws('private title', status='done', stage='verified')
        self.event(earlier, 'status')
        checked = self.check(earlier)
        n = self.ws('private name', status='waiting', stage='decision')
        self.event(n)
        action = self.ins('decisions', ws_id=n, question='private choice', recommendation='private advice')
        self.ins('decisions', ws_id=n, question='private old', status='decided')
        self.ins('claims', ws_id=n, holder='bee', claimed_at=OPEN, until='2099-01-01T01:00:00Z', lease_min=10)
        self.ins('claims', ws_id=earlier, holder='private', claimed_at=OPEN, until=THEN, lease_min=10)
        last = self.event(n, 'handback')
        before = list(self.d.iterdump())
        result = self.read()
        self.assertEqual(result, self.read())
        self.assertTrue(result['read_only'])
        self.assertEqual(result['worker'], 'sky')
        self.assertEqual((result['since'], result['until']), (OPEN, END))
        self.assertEqual(result['total'], 2)
        self.assertIsNone(result['remaining_budget'])
        self.assertEqual(result['decisions'], 1)
        held, done = result['tickets']
        self.assertEqual((held['ws_id'], held['open_decisions'], held['holder']), (n, [action], 'bee'))
        self.assertEqual(held['activity'], 'e%d' % last)
        self.assertEqual(held['handback'], held['activity'])
        self.assertEqual((done['state'], done['evidence'], done['check_id']), ('verified', 'checked', checked))
        self.assertIsNone(done['holder'])
        text = self.ok('resume', '--as', 'sky', '--since', OPEN, '--until', END)
        self.assertIn('#%d' % n, text.splitlines()[1])
        for secret in ('private', self.db_file):
            self.assertNotIn(str(secret), text + json.dumps(result))
        self.assertEqual(before, list(self.d.iterdump()))

    def test_counts_are_per_ticket_even_with_repeated_older_proofs(self):
        numbers = ([('done', 'verified')] * 33 + [('in_progress', 'developing')] * 22 +
                   [('waiting', 'integration')] * 2 + [('closed', None)] * 3)
        for i, (status, stage) in enumerate(numbers):
            n = self.ws('One', status=status, stage=stage)
            self.event(n, 'status', OPEN)
            self.event(n)
            if status == 'done':
                self.check(n, old='done')
                for tick in range(111 if i == 0 else 0):
                    self.event(n, 'note')
                    self.check(n, old='done', raw='done', kind='doc', link='private file %d' % tick)
        d = self.read()
        self.assertEqual(d['total'], len(numbers))
        self.assertEqual(d['counts'], {'verified': 33, 'in_progress': 22, 'waiting': 2, 'retired': 3})
        self.assertEqual(d['merge_transitions'], 0)

    def test_seen_closed_does_not_mean_landed_and_a_reopened_check_wins(self):
        a, b, c = [self.ws('Project', status='done', stage='verified') for _ in range(3)]
        for n in (a, b, c):
            self.event(n)
        first = self.check(a, old='open')
        self.check(b, old='open', raw='closed')
        r = {t['ws_id']: t for t in self.read()['tickets']}
        self.assertEqual(r[a]['evidence'], 'merge observed')
        self.assertEqual(r[a]['check_id'], first)
        self.assertEqual(r[b]['evidence'], 'checked')
        self.assertEqual(r[c]['state'], 'unconfirmed')
        ref = self.d.execute('SELECT ref_id FROM checks WHERE id=?', (first,)).fetchone()[0]
        self.check(a, old='done', raw='reopened', state='open', at=END, ref=ref, actor='bee')
        self.d.execute("UPDATE refs SET state='open' WHERE id=?", (ref,))
        self.d.commit()
        self.assertEqual(self.read()['merge_transitions'], 0)
        self.assertEqual(next(t for t in self.read()['tickets'] if t['ws_id'] == a)['state'], 'recheck')

    def test_only_visible_tickets_and_current_assignment_survive(self):
        for condition in [{'boundary_ok': 0}, {'comms_rules': 'private'}, {'parked': 1}, {'status': 'parked'}]:
            self.event(self.ws('Hidden', **condition))
        self.event(self.ws('Earlier'), at='2026-05-31T23:59:59Z')
        self.event(self.ws('Later'), at=END)
        self.event(self.ws('Someone else'), actor='Sky')
        self.event(None, kind='tell')
        empty = self.read()
        self.assertEqual((empty['tickets'], empty['counts'], empty['total']), ([], {}, 0))
        self.assertNotIn('claims', empty)
        self.assertNotIn('tickets', json.loads(self.ok('resume', '--as', 'sky', '--json')))

    def test_reopened_work_does_not_get_a_success_badge(self):
        n = self.ws('Again', status='in_progress', stage='developing')
        self.event(n, kind='status')
        self.check(n, old='open')
        self.event(n, kind='status', at=END, actor='new-owner')
        t, = self.read()['tickets']
        self.assertEqual(t['state'], 'recheck')
        self.assertEqual(t['current_status'], 'in_progress')
        self.assertEqual(self.read()['merge_transitions'], 0)
        self.assertEqual(t['revision'], C.row_revision(self.d, n))

    def test_same_ticket_on_a_copy_does_not_share_identity(self):
        n = self.ws('Here')
        self.event(n)
        result = self.read()
        other = os.path.join(self.tmp, 'second.db')
        clone = sqlite3.connect(other)
        self.d.backup(clone)
        clone.close()
        with mock.patch.object(C, 'DB', other):
            second = self.read()
        self.assertTrue(result['board'])
        self.assertNotEqual(result['board'], second['board'])
        self.assertEqual(result['tickets'], second['tickets'])

    def test_wrong_windows_and_forwarded_commands(self):
        for args in [('--until', END), ('--since', 'yesterday'), ('--since', END, '--until', OPEN),
                     ('--since', OPEN, '--until', OPEN), ('--since', '2026-02-30T17:00:00Z')]:
            with self.subTest(args=args):
                self.assertNotEqual(self.cli('resume', '--as', 'sky', *args)[0], 0)
        n = self.ws('Review')
        self.event(n)
        with mock.patch.dict(os.environ, TRK_PROG='python3 tool.py task', TRK_ACTOR='sky'):
            result = json.loads(self.ok('resume', '--since', OPEN, '--json'))
        self.assertEqual(result['tickets'][0]['brief'], 'python3 tool.py task brief %d --as sky' % n)
        daily = json.loads(self.ok('resume', '--as', 'sky', '--since', OPEN[:10], '--json'))
        self.assertEqual((daily['since'], daily['until']), (OPEN, None))

    def test_the_early_open_check_cannot_erase_a_later_checked_merge(self):
        n = self.ws('Release', status='done', stage='verified')
        self.event(n)
        ref = self.ins('refs', ws_id=n, ref='private link', state='done', raw_state='merged', kind='change')
        self.check(n, state='open', raw='open', ref=ref, at=OPEN)
        merged = self.check(n, old='open', ref=ref)
        self.check(n, old='done', ref=ref)
        t, = self.read()['tickets']
        self.assertEqual((t['state'], t['evidence'], t['check_id']), ('verified', 'merge observed', merged))

    def test_prefer_the_first_human_action_to_regular_work_on_a_narrow_screen(self):
        held = self.ws('Hold', status='waiting')
        self.event(held)
        approval = self.ins('approvals', ws_id=held, status='pending', item='private terms')
        self.ins('approvals', ws_id=held, status='withdrawn')
        self.ins('approvals', ws_id=held, status='approved')
        self.ins('dependencies', ws_id=held, blocked_by_text='private constraint')
        self.ins('dependencies', ws_id=held, blocked_by_text='resolved', resolved_on='2026-05-31')
        self.ins('dependencies', ws_id=held, blocked_by_ws=self.ws('Already done', status='done'))
        message = self.event(held, kind='tell', actor='lead')
        self.ins('dependencies', ws_id=held, blocked_by_text='Review message e%d' % message)
        work = self.ws('Routine')
        self.event(work)
        before = list(self.d.iterdump())
        r = self.read()
        one, two = r['tickets']
        self.assertEqual((r['approvals'], one['pending_approvals'], r['decisions']), (1, [approval], 0))
        self.assertEqual((one['ws_id'], one['dependencies'], one['critical']), (held, 2, ['e%d' % message]))
        self.assertEqual((two['dependencies'], two['pending_approvals'], two['fetch']), (0, [], None))
        self.assertEqual(one['fetch'], 'trk inbox e%d' % message)
        self.assertEqual(one['inspect'], 'trk show %d --full' % held)
        for width in ('42', '100'):
            with mock.patch.dict(os.environ, COLUMNS=width):
                text = self.ok('resume', '--as', 'sky', '--since', OPEN, '--until', END)
            self.assertIn('#%d' % held, text.splitlines()[1])
            self.assertLess(text.index('approval %d' % approval), text.index('#%d' % work))
            self.assertIn(one['fetch'], text)
            self.assertIn(one['inspect'], text)
            self.assertNotIn('private', text)
            self.assertLessEqual(max(map(len, text.splitlines())), int(width))
        self.assertEqual(before, list(self.d.iterdump()))

    def test_a_later_loss_on_another_reference_takes_priority(self):
        n = self.ws('Two changes', status='done', stage='verified')
        self.event(n)
        self.check(n, old='open')
        late = self.check(n, old='done', state='blocked', raw='failed', link='private second')
        self.check(n, old='open', link='private third')
        r = self.read()
        t, = r['tickets']
        self.assertEqual((t['state'], t['check_id'], r['merge_transitions']), ('recheck', late, 0))

    def test_a_pending_approval_prevents_a_success_badge_even_on_a_completed_ticket(self):
        n = self.ws('Changed after approval', status='done', stage='verified')
        self.event(n)
        self.check(n, old='open')
        self.ins('approvals', ws_id=n, status='pending')
        r = self.read()
        t, = r['tickets']
        self.assertEqual((t['state'], r['merge_transitions'], r['approvals']), ('recheck', 0, 1))

    def test_unverified_source_edit_even_to_the_same_normalised_state_withdraws_credit(self):
        n = self.ws('Revised reference', status='done', stage='verified')
        self.event(n)
        self.check(n, old='open')
        self.d.execute("UPDATE refs SET raw_state='closed' WHERE ws_id=?", (n,))
        self.d.commit()
        result = self.read()
        self.assertEqual(result['counts'], {'recheck': 1})
        self.assertEqual(result['merge_transitions'], 0)

    def test_a_decision_stage_routes_review_once_without_an_extra_question_P1775(self):
        for kind in ('stage alone', 'stage and decision', 'stage and approval'):
            with self.subTest(kind=kind):
                self.d.execute('UPDATE workstreams SET parked=1')
                n = self.ws('private choice', status='waiting', stage='decision', waiting_on='private reviewer')
                self.event(n)
                if kind == 'stage and decision':
                    self.ins('decisions', ws_id=n, question='private answer')
                elif kind == 'stage and approval':
                    self.ins('approvals', ws_id=n, status='pending')
                self.event(self.ws('Later ordinary activity', status='waiting', stage='playtest'))
                self.event(self.ws('private hold', status='waiting', stage='decision', boundary_ok=0))
                self.event(self.ws('Retired', status='closed'))
                report = self.read()
                self.assertEqual(report['tickets'][0]['ws_id'], n)
                self.assertEqual(report.get('review_needed'), 1)
                self.assertEqual([t['ws_id'] for t in report['tickets'] if t['review_needed']], [n])
                self.assertEqual(report['decisions'], int(kind == 'stage and decision'))
                self.assertEqual(report['approvals'], int(kind == 'stage and approval'))
                text = self.ok('resume', '--as', 'sky', '--since', OPEN, '--until', END)
                self.assertIn('#%d' % n, text.splitlines()[1])
                self.assertIn('trk show %d --full' % n, text)
                self.assertNotIn('private', text + json.dumps(report))
                if kind == 'stage alone':
                    self.assertIn('awaiting decision', text.splitlines()[1])
