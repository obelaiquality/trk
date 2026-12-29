"""A preview on a checkpointed board must work after the last writer leaves."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from tests.test_trk import Base
from trk import cli


class IdleBoard(Base):
    DEMO = False

    def setUp(self):
        self.assertEqual(self.run_cli('tell', '@rowan', 'Check this draft', '--as', 'ash')[0], 0)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone(), (0, 0, 0))
        # Some hosts keep empty side files on close. Recreate the portable fixture
        # from the fully checkpointed main file, leaving both side files absent.
        self.path = Path(self.root, self._testMethodName + ' %23 ?#.db')
        self.before = Path(self.db).read_bytes()
        self.assertEqual(self.before[18:20], b'\x02\x02')
        self.path.write_bytes(self.before)
        change = patch.object(cli, 'DB', str(self.path))
        change.start()
        self.addCleanup(change.stop)

    def test_clean_close_keeps_the_inbox_read_only(self):
        for args in (('inbox', '--peek'), ('resume',), ('inbox', '--peek', '--recent')):
            code, out, err = self.run_cli(*args, '--as', 'rowan', '--json')
            self.assertEqual(code, 0, err)
            self.assertTrue(json.loads(out))
        self.assertEqual(self.path.read_bytes(), self.before)
        with closing(cli.connect(readonly=True)) as db:
            self.assertFalse(db.execute('SELECT * FROM cursors').fetchall())
            self.assertFalse(db.execute('SELECT * FROM claims').fetchall())
            with self.assertRaises(sqlite3.OperationalError):
                db.execute('DELETE FROM events')
        self.assertIn('Check this draft', self.run_cli('inbox', '--as', 'rowan')[1])

    def test_delayed_open_uses_a_new_read_only_reader_P1741(self):
        # Reproduce a system SQLite build that cannot initialise the WAL index
        # with a read-only handle. It reports CANTOPEN on the first page read.
        real, seen = sqlite3.connect, []
        class Idle(sqlite3.Connection):
            def execute(inner, *args, **kwargs):
                raise sqlite3.OperationalError('unable to open database file')
        def open_db(name, **kwargs):
            seen.append(name.rpartition('=')[-1])
            if len(seen) == 1:
                kwargs['factory'] = Idle
            return real(name, **kwargs)
        with patch.object(sqlite3, 'connect', side_effect=open_db):
            code, out, err = self.run_cli('inbox', '--as', 'rowan', '--peek')
            self.assertEqual(code, 0, err)
            self.assertIn('Check this draft', out)
            self.assertEqual(seen, ['ro', 'rw', 'ro'])
            # The preview may have left side files. Start from a second idle copy.
            fresh = self.path.with_suffix('.fresh')
            fresh.write_bytes(self.before)
            seen.clear()
            with patch.object(cli, 'DB', str(fresh)), closing(cli.connect(readonly=True)) as db:
                self.assertTrue(db.execute('SELECT id FROM events').fetchall())
                with self.assertRaises(sqlite3.OperationalError):
                    db.execute('DELETE FROM events')
        self.assertEqual(seen, ['ro', 'rw', 'ro'])
        self.assertEqual(fresh.read_bytes(), self.before)
        self.assertEqual(self.path.read_bytes(), self.before)

    def test_latest_wal_records_are_visible_and_pending_work_is_not(self):
        with closing(cli.connect()) as db:
            self.assertEqual(self.run_cli('tell', '@rowan', 'Latest change', '--as', 'ash')[0], 0)
            db.execute('BEGIN IMMEDIATE')
            try:
                db.execute('DELETE FROM events')
                code, out, err = self.run_cli('inbox', '--as', 'rowan', '--peek')
                self.assertEqual(code, 0, err)
                self.assertIn('Latest change', out)
            finally:
                db.rollback()

    def test_another_opener_can_win_the_side_file_race(self):
        real, modes = sqlite3.connect, []
        with closing(real(str(self.path))) as holder:
            class Interrupted(sqlite3.Connection):
                def execute(inner, *args, **kwargs):
                    holder.execute('PRAGMA user_version').fetchone()
                    raise sqlite3.OperationalError('unable to open database file')
            def open_db(name, **kwargs):
                modes.append(name.rpartition('=')[-1])
                if len(modes) == 1:
                    kwargs['factory'] = Interrupted
                return real(name, **kwargs)
            with patch.object(sqlite3, 'connect', side_effect=open_db):
                with closing(cli.connect(readonly=True)) as db:
                    self.assertTrue(db.execute('SELECT id FROM events').fetchall())
        self.assertEqual(modes, ['ro', 'ro'])

    def test_doctor_understands_a_quoted_path(self):
        report = cli.doctor_report()
        self.assertTrue(next(c['ok'] for c in report['checks'] if c['name'] == 'schema'))
        self.assertEqual(self.path.read_bytes(), self.before)

    def test_other_errors_are_not_retried_or_hidden(self):
        with patch.object(sqlite3, 'connect', side_effect=sqlite3.OperationalError('unable to open database file')) as refused:
            with self.assertRaisesRegex(sqlite3.OperationalError, 'unable to open'):
                cli.connect(readonly=True)
            self.assertEqual(refused.call_count, 1)
        with patch.object(sqlite3, 'connect', side_effect=sqlite3.OperationalError('database is locked')) as open_db:
            with self.assertRaisesRegex(sqlite3.OperationalError, 'locked'):
                cli.connect(readonly=True)
            self.assertEqual(open_db.call_count, 1)
        missing = self.path.with_suffix('.absent')
        with patch.object(cli, 'DB', str(missing)):
            with self.assertRaisesRegex(cli.TrkError, 'no database'):
                cli.connect(readonly=True)
        self.assertFalse(missing.exists())
