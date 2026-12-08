"""Tests for `trk doctor` (tick check), `trk today`, `trk lint` and `trk sessions --unlinked`.
Temp folders and synthetic data only. Run: python3 -m unittest tests.test_today_lint"""
import contextlib, io, json, os, shutil, sqlite3, sys, tempfile, unittest

REAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REAL)
os.environ['XDG_CONFIG_HOME'] = tempfile.mkdtemp(prefix='trk-xdg-')  # trk init records a default tracker: never the real one
__import__('atexit').register(shutil.rmtree, os.environ['XDG_CONFIG_HOME'], True)
os.environ.pop('TRK_DB', None)
from trk import cli  # noqa: E402

TODAY = '2026-12-08'  # a Tuesday


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix='trk-tdl-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db_file = os.path.join(self.tmp, 't.db')
        with open(os.path.join(self.tmp, 'c.json'), 'w') as f:
            json.dump({'me': 'Alex'}, f)
        keys = ('TRK_ACTOR', 'TRK_SESSION', 'TRK_ME', 'TRK_CONFIG', 'TRK_DB', 'HOME')
        saved = (cli.DB, cli.CONFIG_FILE, {k: os.environ.get(k) for k in keys})
        cli.DB, cli.CONFIG_FILE = self.db_file, os.path.join(self.tmp, 'c.json')
        os.environ['TRK_ACTOR'] = 'tester'
        for k in ('TRK_SESSION', 'TRK_ME', 'TRK_CONFIG', 'TRK_DB'):
            os.environ.pop(k, None)
        os.environ['HOME'] = self.tmp
        cli._cols_cache.clear()
        cli._config_cache.clear()

        def restore():
            cli.DB, cli.CONFIG_FILE = saved[0], saved[1]
            for k, v in saved[2].items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            cli._cols_cache.clear()
            cli._config_cache.clear()
        self.addCleanup(restore)
        self.ok('init')
        self.d = sqlite3.connect(self.db_file)
        self.d.row_factory = sqlite3.Row
        self.addCleanup(self.d.close)

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def ok(self, *args):
        code, out, err = self.cli(*args)
        self.assertEqual(code, 0, err)
        return out

    def ins(self, table, **kw):
        cols = ','.join(kw)
        cur = self.d.execute('INSERT INTO %s(%s) VALUES(%s)' % (table, cols, ','.join('?' * len(kw))), list(kw.values()))
        self.d.commit()
        return cur.lastrowid

    def ws(self, title='Sample', **kw):
        kw.setdefault('status', 'in_progress')
        return self.ins('workstreams', title=title, **kw)

    def item(self, ws, title='Task', **kw):
        return self.ins('items', ws_id=ws, title=title, **kw)

    def msg(self, ws, **kw):
        return self.ins('messages', ws_id=ws, **kw)


class DoctorTick(Base):
    def setUp(self):
        super().setUp()
        os.makedirs(os.path.join(self.tmp, '.claude'))
        with open(os.path.join(self.tmp, '.claude', 'settings.json'), 'w') as f:
            json.dump({'hooks': {'SessionStart': [{'hooks': [{'type': 'command', 'command': 'trk hook'}]}]}}, f)

    def set_tick(self, ts):
        self.d.execute("INSERT OR REPLACE INTO notes(key, body, ord) VALUES('last_tick', ?, 96)", (ts,))
        self.d.commit()

    def tick_check(self, today_s):
        rep = cli.doctor_report(today_s)
        return rep, [c for c in rep['checks'] if c['name'] == 'tick'][0]

    def test_recent_tick_is_ok(self):
        self.set_tick('2026-12-07T08:00:00Z')
        rep, c = self.tick_check(TODAY)
        self.assertTrue(c['ok'])
        self.assertFalse(c['warn'])
        self.assertEqual(c['detail'], 'last tick 2026-12-07')
        self.assertEqual(rep['warnings'], [])

    def test_friday_tick_checked_on_monday_is_ok(self):
        self.set_tick('2026-12-04T17:00:00Z')
        self.assertFalse(self.tick_check('2026-12-07')[1]['warn'])
        self.assertTrue(self.tick_check('2026-12-09')[1]['warn'])

    def test_old_tick_warns_with_working_days(self):
        self.set_tick('2026-12-03T08:00:00Z')
        rep, c = self.tick_check(TODAY)
        self.assertTrue(c['warn'])
        self.assertTrue(c['ok'])
        self.assertEqual(c['detail'], 'last tick 2026-12-03, 3 working days ago: run trk tick or check its schedule')
        self.assertEqual(rep['warnings'], ['tick'])

    def test_missing_tick_warns(self):
        rep, c = self.tick_check(TODAY)
        self.assertTrue(c['warn'])
        self.assertEqual(c['detail'], 'never ran: run trk tick (see docs/AUTOPILOT.md for a schedule)')

    def test_warning_keeps_ok_and_exit_code(self):
        code, out, err = self.cli('doctor')
        self.assertEqual(code, 0, out)
        self.assertIn('warn tick: never ran', out)
        self.assertNotIn('FAIL', out)
        code, out, err = self.cli('doctor', '--json')
        rep = json.loads(out)
        self.assertEqual(code, 0)
        self.assertTrue(rep['ok'])
        self.assertEqual(rep['warnings'], ['tick'])

    def test_no_warnings_when_tick_is_fresh(self):
        self.set_tick(cli.now_ts())
        code, out, err = self.cli('doctor', '--json')
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)['warnings'], [])
        self.assertIn('ok   tick: last tick', self.cli('doctor')[1])

    def test_a_failure_still_fails_next_to_a_warning(self):
        os.remove(os.path.join(self.tmp, '.claude', 'settings.json'))
        code, out, err = self.cli('doctor')
        self.assertEqual(code, 1)
        self.assertIn('FAIL hook', out)
        self.assertIn('warn tick', out)


if __name__ == '__main__':
    unittest.main()
