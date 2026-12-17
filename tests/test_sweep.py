import json
from unittest.mock import patch
from tests.test_ready import Ready
from trk import cli


class Sweep(Ready):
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
