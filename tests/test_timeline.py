"""Tests for the timeline: `trk timeline`, the reference that `trk event` prints, and the helpers behind them.
Temp folders and synthetic data only. Run: python3 -m unittest tests.test_timeline"""
import contextlib, io, json, os, re, shutil, sqlite3, sys, tempfile, time, unittest

REAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REAL)
os.environ['XDG_CONFIG_HOME'] = tempfile.mkdtemp(prefix='trk-xdg-')  # trk init records a default tracker: never the real one
__import__('atexit').register(shutil.rmtree, os.environ['XDG_CONFIG_HOME'], True)
os.environ.pop('TRK_DB', None)
from trk import cli  # noqa: E402


class Timeline(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix='trk-tl-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db_file = os.path.join(self.tmp, 't.db')
        with open(os.path.join(self.tmp, 'c.json'), 'w') as f:
            json.dump({'me': 'Alex'}, f)
        keys = ('TRK_ACTOR', 'TRK_SESSION', 'TRK_ME', 'TRK_CONFIG', 'TRK_DB', 'TZ')
        saved = (cli.DB, cli.CONFIG_FILE, {k: os.environ.get(k) for k in keys})
        cli.DB, cli.CONFIG_FILE = self.db_file, os.path.join(self.tmp, 'c.json')
        os.environ['TRK_ACTOR'] = 'tester'
        for k in keys[1:5]:
            os.environ.pop(k, None)
        os.environ['TZ'] = 'UTC'  # the timeline shows local time: fix the zone so the expected text is the same everywhere
        time.tzset()
        cli._cols_cache.clear()
        cli._config_cache.clear()

        def restore():
            cli.DB, cli.CONFIG_FILE = saved[0], saved[1]
            for k, v in saved[2].items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            time.tzset()
            cli._cols_cache.clear()
            cli._config_cache.clear()
        self.addCleanup(restore)
        self.ok('init')
        self.ok('add', 'ws', 'Sample migration')
        self.wid = 1

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def ok(self, *args):
        code, out, err = self.cli(*args)
        self.assertEqual(code, 0, err)
        return out

    def set_ts(self, eid, ts):
        d = sqlite3.connect(self.db_file)
        with d:
            d.execute('UPDATE events SET ts=? WHERE id=?', (ts, eid))
        d.close()

    def event(self, text, ts, *extra):
        out = self.ok('event', str(self.wid), text, *extra)
        m = re.fullmatch(r'ok e(\d+)\n', out)
        self.assertIsNotNone(m, out)
        eid = int(m.group(1))
        self.set_ts(eid, ts)
        return eid

    def test_event_prints_its_reference(self):
        out = self.ok('event', str(self.wid), 'sample note')
        eid = int(re.fullmatch(r'ok e(\d+)\n', out).group(1))
        d = sqlite3.connect(self.db_file)
        self.addCleanup(d.close)
        self.assertEqual(d.execute('SELECT text FROM events WHERE id=?', (eid,)).fetchone()[0], 'sample note')
        self.assertEqual(cli.event_ref(eid), 'e%d' % eid)

    def test_lines_newest_first_facts_only(self):
        this_year = time.strftime('%Y')
        a = self.event('called the sample vendor', '%s-12-01T09:05:00Z' % this_year, '--actor', 'sample-person')
        b = self.event('keep the dry run', '%s-12-03T19:20:00Z' % this_year, '--kind', 'decision')
        self.ok('set', str(self.wid), 'priority=P2')  # a field change: hidden by default
        d = sqlite3.connect(self.db_file)
        with d:
            d.execute("UPDATE events SET ts=? WHERE kind IN ('field','created')", ('%s-11-30T08:00:00Z' % this_year,))
        d.close()
        out = self.ok('timeline', str(self.wid))
        lines = out.splitlines()
        ref_w = max(len('e%d' % a), len('e%d' % b), len('e1'))
        wd = lambda day: time.strftime('%a', time.strptime('%s-12-%02d' % (this_year, day), '%Y-%m-%d'))
        self.assertEqual(lines[0], '%-*s  %s 3 Dec 19:20  tester  keep the dry run' % (ref_w, 'e%d' % b, wd(3)))
        self.assertEqual(lines[1], '%-*s  %s 1 Dec 09:05  sample-person  called the sample vendor' % (ref_w, 'e%d' % a, wd(1)))
        self.assertTrue(lines[2].startswith('e1 '), lines[2])  # the 'created' event is a fact
        self.assertNotIn('priority', out.replace('hidden', ''))
        self.assertEqual(lines[-1], '(1 field change hidden: trk timeline %d --all)' % self.wid)

    def test_all_shows_field_changes_and_json_has_refs(self):
        self.event('sample note', '2026-12-01T09:00:00Z')
        self.ok('set', str(self.wid), 'priority=P2')
        out = self.ok('timeline', str(self.wid), '--all')
        self.assertIn('priority', out)
        self.assertNotIn('hidden', out)
        rows = json.loads(self.ok('timeline', str(self.wid), '--json'))
        self.assertTrue(all(r['ref'] == 'e%d' % r['id'] for r in rows))
        self.assertEqual({r['kind'] for r in rows}, {'note', 'created'})
        self.assertEqual([r['ts'] for r in rows], sorted((r['ts'] for r in rows), reverse=True))  # newest first, by time
        self.assertIn('field', {r['kind'] for r in json.loads(self.ok('timeline', str(self.wid), '--all', '--json'))})

    def test_other_year_and_plain_text(self):
        eid = self.event('line one\nline two \x1b[31mred', '2020-03-04T10:00:00Z')
        out = self.ok('timeline', str(self.wid))
        line = [l for l in out.splitlines() if l.startswith('e%d ' % eid)][0]
        self.assertIn('Wed 4 Mar 2020 10:00', line)
        self.assertIn('line one line two [31mred', line)
        self.assertNotIn('\x1b', out)

    def test_when_helper(self):
        self.assertEqual(cli.timeline_when('2026-12-03T19:20:00Z', '2026'), 'Thu 3 Dec 19:20')
        self.assertEqual(cli.timeline_when('2025-01-02T00:05:00Z', '2026'), 'Thu 2 Jan 2025 00:05')
        self.assertEqual(cli.timeline_when('not a time', '2026'), 'not a time')
        self.assertEqual(cli.timeline_when(None, '2026'), '')

    def test_errors_and_empty(self):
        self.assertEqual(self.cli('timeline')[0], 64)
        self.assertEqual(self.cli('timeline', 'item:1')[0], 64)
        self.assertEqual(self.cli('timeline', '1', '2')[0], 64)
        code, _, err = self.cli('timeline', '99')
        self.assertEqual((code, err), (1, 'trk: workstream 99 not found\n'))
        self.ok('add', 'ws', 'Empty sample')
        d = sqlite3.connect(self.db_file)
        with d:
            d.execute('DELETE FROM events WHERE ws_id=2')
        d.close()
        self.assertEqual(self.ok('timeline', '2'), '(no events)\n')
        self.assertEqual(json.loads(self.ok('timeline', '2', '--json')), [])


if __name__ == '__main__':
    unittest.main()
