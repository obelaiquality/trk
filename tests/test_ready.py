"""Tests for open dependencies: `trk show` Blocked by, `trk ls` marks, `trk q ready`, and the lint rule dependency_circle.
Temp folders and synthetic data only. Run: python3 -m unittest tests.test_ready"""
import json, os, sys, unittest

REAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REAL)
from tests import test_today_lint as T  # noqa: E402  (its Base sets up a temporary board)


class Ready(T.Base):
    def dep(self, ws, **kw):
        return self.ins('dependencies', ws_id=ws, **kw)

    def ready_ids(self):
        return [r['id'] for r in json.loads(self.ok('q', 'ready', '--json'))]


class Blocked(Ready):
    def setUp(self):
        super().setUp()
        self.site = self.ws('Website launch')
        self.copy = self.ws('Write the copy', status='in_progress')
        self.photos = self.ws('Shoot the photos')

    def test_open_and_resolved_and_finished_blockers(self):
        a = self.dep(self.site, blocked_by_text='Logo files', blocked_by_person='Priya', since='2026-12-01')
        self.dep(self.site, blocked_by_text='Old question', resolved_on='2026-12-02')
        self.dep(self.site, blocked_by_ws=self.copy, since='2026-12-03')
        done = self.ws('Pick the font', status='done')
        self.dep(self.site, blocked_by_ws=done)
        shut = self.ws('Dropped idea', status='closed')
        self.dep(self.site, blocked_by_ws=shut)
        got = json.loads(self.ok('show', str(self.site), '--json'))['blocked_by']
        self.assertEqual([b['id'] for b in got], [a, a + 2])
        self.assertEqual(got[1]['blocked_by_ws_title'], 'Write the copy')
        self.assertEqual(got[0]['blocked_by_person'], 'Priya')

    def test_show_text_has_a_blocked_by_section(self):
        self.dep(self.site, blocked_by_text='Logo files', blocked_by_person='Priya', since='2026-12-01')
        self.dep(self.site, blocked_by_ws=self.copy)
        out = self.ok('show', str(self.site))
        self.assertIn('Blocked by (2)', out)
        self.assertIn('Priya / Logo files since 2026-12-01', out)
        self.assertIn('ws #%d Write the copy [in_progress]' % self.copy, out)

    def test_show_omits_the_section_when_nothing_blocks(self):
        self.dep(self.site, blocked_by_text='Done already', resolved_on='2026-12-02')
        self.assertNotIn('Blocked by', self.ok('show', str(self.site)))
        self.assertEqual(json.loads(self.ok('show', str(self.site), '--json'))['blocked_by'], [])

    def test_ls_marks_a_blocked_row_and_keeps_the_columns(self):
        self.dep(self.site, blocked_by_text='Logo files')
        self.dep(self.site, blocked_by_ws=self.copy)
        lines = self.ok('ls').splitlines()
        marked = [l for l in lines if 'Website launch' in l][0]
        plain = [l for l in lines if 'Shoot the photos' in l][0]
        self.assertIn('[dep 2]', marked)
        self.assertNotIn('[dep', plain)
        self.assertEqual(marked.index('in_progress'), plain.index('in_progress'))

    def test_ls_marks_a_long_title_without_moving_columns(self):
        w = self.ws('X' * 80)
        self.dep(w, blocked_by_text='Logo files')
        lines = self.ok('ls').splitlines()
        marked = [l for l in lines if 'XXXX' in l][0]
        self.assertIn('[dep 1]', marked)
        self.assertEqual(marked.index('in_progress'), lines[0].index('status'))

    def test_ls_json_has_blocked_by_for_every_row(self):
        self.dep(self.site, blocked_by_text='Logo files')
        rows = {r['id']: r for r in json.loads(self.ok('ls', '--json'))}
        self.assertEqual(len(rows[self.site]['blocked_by']), 1)
        self.assertEqual(rows[self.site]['blocked_by'][0]['blocked_by_text'], 'Logo files')
        self.assertEqual(rows[self.photos]['blocked_by'], [])


class ReadyView(Ready):
    def test_ready_rows_and_order(self):
        late = self.ws('Late and P3', priority='P3', target_date='2026-12-20')
        early = self.ws('Early and P3', priority='P3', target_date='2026-12-10')
        nodate = self.ws('No date P3', priority='P3')
        top = self.ws('Top', priority='P1', target_date='2026-12-30')
        tie = self.ws('Same date, later id', priority='P3', target_date='2026-12-10')
        self.assertEqual(self.ready_ids(), [top, early, tie, late, nodate])

    def test_rows_that_are_not_ready(self):
        ok = self.ws('Ready')
        held = self.ws('Held by a task', status='in_progress')
        self.dep(held, blocked_by_text='Vendor quote')
        chain = self.ws('Held by a row')
        first = self.ws('First step')
        self.dep(chain, blocked_by_ws=first)
        self.ws('Parked', parked=1, status='parked')
        self.ws('Done', status='done')
        self.ws('Closed', status='closed')
        self.ws('Waits on Sam', status='waiting', waiting_on='Sam')
        self.ws('Blocked on Sam', status='blocked', waiting_on='Sam')
        self.ws('Busy with Sam', status='in_progress', waiting_on='Sam')
        self.ws('Stale, and Sam has it', status='stale', waiting_on='Sam')
        self.assertEqual(self.ready_ids(), [ok, first])

    def test_explicit_hold_survives_a_missing_person(self):
        a = self.ws('Waiting, no name', status='waiting', waiting_on='')
        b = self.ws('Blocked, blank name', status='blocked', waiting_on='  ')
        self.assertEqual(self.ready_ids(), [])
        self.ok("set", str(a), "status=in_progress")
        self.assertEqual(self.ready_ids(), [a])

    def test_a_resolved_or_finished_blocker_frees_the_row(self):
        a = self.ws('A')
        b = self.ws('B')
        done = self.ws('Done step', status='done')
        self.dep(a, blocked_by_text='Quote', resolved_on='2026-12-01')
        self.dep(b, blocked_by_ws=done)
        self.assertEqual(self.ready_ids(), [a, b])

    def test_json_keys_and_help(self):
        w = self.ws('Kitchen refit', priority='P2', target_date='2026-12-12', next_step='Order the tiles')
        row = json.loads(self.ok('q', 'ready', '--json'))[0]
        self.assertEqual(sorted(row), ['id', 'kind', 'next_step', 'priority', 'status', 'target_date', 'title', 'ws_id'])
        self.assertEqual((row['id'], row['priority']), (w, 'P2'))
        self.assertIn('Kitchen refit', self.ok('q', 'ready'))
        self.assertIn(' ready', T.cli.USAGE)
        self.assertIn('ready', T.cli.view_names())


class Circles(Ready):
    def circles(self):
        return [f for f in json.loads(self.ok('lint', '--json')) if f['rule'] == 'dependency_circle']

    def test_a_circle_is_named_and_nothing_loops(self):
        a, b, c = self.ws('Paint walls'), self.ws('Fit cabinets'), self.ws('Lay floor')
        self.dep(a, blocked_by_ws=b)
        self.dep(b, blocked_by_ws=c)
        self.dep(c, blocked_by_ws=a)
        free = self.ws('Free row')
        found = self.circles()
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]['ws_id'], a)
        for name in ('#%d Paint walls' % a, '#%d Fit cabinets' % b, '#%d Lay floor' % c):
            self.assertIn(name, found[0]['detail'])
        self.assertEqual(self.ready_ids(), [free])
        self.ok('show', str(a))
        self.ok('ls')

    def test_a_row_that_waits_on_itself_and_two_separate_circles(self):
        s = self.ws('Self')
        self.dep(s, blocked_by_ws=s)
        a, b, c, d = (self.ws(n) for n in 'ABCD')
        self.dep(a, blocked_by_ws=b)
        self.dep(b, blocked_by_ws=a)
        self.dep(c, blocked_by_ws=d)
        self.dep(d, blocked_by_ws=c)
        self.assertEqual([f['ws_id'] for f in self.circles()], [s, a, c])

    def test_a_chain_or_a_resolved_link_is_not_a_circle(self):
        a, b, c = self.ws('A'), self.ws('B'), self.ws('C')
        self.dep(a, blocked_by_ws=b)
        self.dep(b, blocked_by_ws=c)
        self.dep(c, blocked_by_ws=a, resolved_on='2026-12-01')
        self.assertEqual(self.circles(), [])


if __name__ == '__main__':
    unittest.main()
