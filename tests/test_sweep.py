import json
from unittest.mock import patch
from tests.test_ready import Ready
from trk import cli


class Sweep(Ready):
    def test_legacy_integration_waits_surface_without_changing_any_hold_P1578(self):
        for build in ("Preview 12", "Candidate 35"):
            with self.subTest(build=build):
                n = self.ws('Check the release', status='waiting', stage='integration', waiting_on=build)
                self.ws('Ask first', status='waiting', stage='decision', waiting_on=build)
                self.ws('Look at it', status='waiting', stage='playtest', waiting_on=build)
                found = json.loads(self.ok('sweep', '--json'))['review']
                self.assertIn(n, found.get('untracked_integration', []))
                self.assertEqual([tuple(row) for row in self.d.execute(
                    'SELECT status,stage,waiting_on FROM workstreams WHERE waiting_on=? ORDER BY id', (build,))],
                    [('waiting', stage, build) for stage in ('integration', 'decision', 'playtest')])

    def test_preview_enable_and_repeat(self):
        done = self.ws('Shipped', status='done')
        live = self.ws('Investigate', waiting_on='Pat')
        self.dep(live, blocked_by_ws=done)
        for ws, source in [(done, 'tick'), (live, 'tick'), (done, 'manual')]:
            self.ins('suggestions', ws_id=ws, kind='stale', title='test', source=source,
                     dedupe_key=str(ws)+source)
        before = self.ready_ids()
        preview = json.loads(self.ok('sweep', '--json'))
        self.assertEqual(preview['review']['inactive_dependency'], [live])
        self.assertEqual(self.d.execute("select count(*) from suggestions where status='open'").fetchone()[0], 3)
        self.assertEqual(json.loads(self.ok('sweep', '--enable', '--json'))['expired'], 1)
        self.assertEqual(self.ready_ids(), before)
        self.assertEqual(self.d.execute('select waiting_on from workstreams where id=?',(live,)).fetchone()[0], 'Pat')
        self.assertEqual(self.d.execute("select count(*) from suggestions where status='open'").fetchone()[0], 2)
        with patch.object(cli, 'sweep_report', side_effect=AssertionError('unnecessary scan')):
            self.ok('event', str(live), 'new result')
            self.ok('sweep','--disable')
            self.ok('event', str(live), 'later result')

    def test_review_priority_and_rank_before_limit(self):
        # Low IDs must not crowd a later urgent review off a full report.
        def overdue(priority, rank=None):
            return self.ws('Review', priority=priority, queue_rank=rank, next_review='2000-01-01')

        older = [overdue('P3', 1) for _ in range(22)]
        middle = overdue('P2', 1)
        unranked = overdue('P1')
        later = overdue('P1', 10)
        first = overdue('P1', 2)
        tied = overdue('P1', 2)
        dated = self.ws('Dated', priority='P1', queue_rank=2, target_date='2030-01-01', next_review='2000-01-01')
        expected = [dated, first, tied, later, unranked, middle] + older[:14]
        for args in [(), ('--enable',), ('--last',)]:
            with self.subTest(args=args):
                report = json.loads(self.ok('sweep', *args, '--json'))['review']
                self.assertEqual(report['overdue_review'], expected)
                self.assertEqual(report['missing_next_step'], expected)

    def test_overdue_reviews_put_ready_work_ahead_of_shared_waits(self):
        overdue = '2000-01-01'
        held = self.ws('Dependency hold', priority='P1', next_review=overdue)
        self.dep(held, blocked_by_text='Upstream approval')
        for _ in range(21):
            self.ws('Waiting', status='waiting', stage='playtest', waiting_on='Shared QA',
                    priority='P1', next_review=overdue)
        self.ws('Fresh', priority='P1', next_review='2099-01-01')
        first = self.ws('First', priority='P2', next_review=overdue)
        second = self.ws('Second', priority='P3', next_review=overdue)
        before = self.ready_ids()
        expected = [r['id'] for r in json.loads(self.ok('q', 'backlog', '--json'))
                    if r['next_review'] == overdue][:20]
        self.assertEqual(expected[:3], [first, second, held])
        for args in [(), ('--enable',), ('--last',)]:
            report = json.loads(self.ok('sweep', *args, '--json'))
            self.assertEqual(report['review']['overdue_review'], expected)
            self.assertEqual(self.ready_ids(), before)

    def test_periodic_failure_never_breaks_writer(self):
        ws = self.ws('Active')
        self.ok('sweep', '--enable')
        with patch.object(cli.time, 'time', return_value=2500000000), patch.object(
                cli, 'sweep_report', side_effect=cli.sqlite3.OperationalError('busy')) as scan:
            self.ok('event', str(ws), 'still written')
            scan.assert_called_once()
        self.assertTrue(self.d.execute("select 1 from events where ws_id=?",(ws,)).fetchone())

    def test_cached_review_refreshes_on_changed_board_only(self):
        ws = self.ws('Missing next step')
        self.ok('sweep', '--enable')
        with patch.object(cli.time, 'time', return_value=2500000000):
            self.assertEqual(json.loads(self.ok('sweep', '--due', '--json')), {'skipped': True})
            self.ok('event', str(ws), 'a change')
            last = json.loads(self.ok('sweep', '--last', '--json'))
            self.assertIn(ws, last['review']['missing_next_step'])
            self.assertEqual(last['event'], self.d.execute('select max(id) from events').fetchone()[0])

    def test_background_timeout_does_not_leak_to_next_board_write(self):
        self.d.execute('PRAGMA busy_timeout=1730')
        for fail in (False, True):
            with self.subTest(fail=fail):
                def scan(db, mode):
                    self.assertEqual(db.execute('PRAGMA busy_timeout').fetchone()[0], 0)
                    if fail:
                        raise cli.sqlite3.OperationalError('contended')
                with patch.object(cli, 'sweep', side_effect=scan):
                    cli.sweep_after_write(self.d)
                self.assertEqual(self.d.execute('PRAGMA busy_timeout').fetchone()[0], 1730)
