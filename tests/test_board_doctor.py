"""Check a restored board in a clean home without configuring the host."""
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from tests.test_setup import Base
from trk import cli

QUOTED_SUFFIX = ' %23 ?#.db' if os.name == 'posix' else ' %23 #.db'


class BoardDoctor(Base):
    def setUp(self):
        super().setUp()
        os.chdir(self.home)
        self.board = str(Path(self.home, 'tracker.db'))
        with closing(sqlite3.connect(self.board)) as db:
            cli.migrate(db)

    def test_clean_profile_checks_only_the_expected_board_P1762(self):
        for why in ('nearest', 'env'):
            with self.subTest(why=why):
                if why == 'env':
                    os.environ['TRK_DB'] = self.board
                code, out, err = self.cli('doctor', '--json')
                self.assertEqual(code, 1, err)
                self.assertEqual([c['name'] for c in json.loads(out)['checks'] if not c['ok']], ['hook'])
                before = Path(self.board).read_bytes()
                with patch.object(cli, '_hook_in_settings', side_effect=AssertionError), \
                        patch.object(cli, 'role_sources', side_effect=AssertionError):
                    code, out, err = self.cli('doctor', '--board', self.board, '--json')
                self.assertEqual(code, 0, err)
                report = json.loads(out)
                self.assertTrue(report['ok'])
                self.assertEqual(report['scope'], 'board')
                self.assertEqual(report['tracker'], {'path': self.board, 'why': why})
                self.assertEqual([c['name'] for c in report['checks']], ['tracker', 'schema'])
                self.assertEqual(Path(self.board).read_bytes(), before)
                self.assertEqual(os.listdir(self.home), ['tracker.db'])
                self.assertFalse(os.path.exists(self.xdg))

    def test_another_healthy_board_is_rejected_before_reading(self):
        other = Path(self.home, 'other.db')
        other.write_bytes(Path(self.board).read_bytes())
        os.environ['TRK_DB'] = str(other)
        with patch.object(cli, '_reader', side_effect=AssertionError):
            code, out, err = self.cli('doctor', '--board', self.board, '--json')
        self.assertEqual(code, 1, err)
        report = json.loads(out)
        self.assertFalse(report['ok'])
        self.assertEqual(report['tracker']['path'], str(other))
        self.assertIn(self.board, report['checks'][0]['detail'])

    def test_missing_corrupt_and_incompatible_files_fail_without_repair(self):
        for case in ('absent', 'corrupt', 'old', 'future', 'wrong tables', 'missing table', 'missing column'):
            with self.subTest(case=case):
                path = Path(self.home, case + QUOTED_SUFFIX)
                os.environ['TRK_DB'] = str(path)
                if case == 'corrupt':
                    path.write_bytes(b'invalid database' * 10)
                elif case != 'absent':
                    if case != 'wrong tables':
                        path.write_bytes(Path(self.board).read_bytes())
                    with closing(sqlite3.connect(path)) as db:
                        delta = {'old': -1, 'future': 1}.get(case, 0)
                        db.execute('PRAGMA user_version=%d' % (cli.SCHEMA_VERSION + delta))
                        if case == 'missing table':
                            db.execute('DROP TABLE workstreams')
                        if case == 'missing column':
                            db.execute('ALTER TABLE sessions RENAME COLUMN last_active TO unknown')
                before = path.read_bytes() if path.exists() else None
                code, out, err = self.cli('doctor', '--board', str(path), '--json')
                self.assertEqual(code, 1, err)
                self.assertFalse(json.loads(out)['ok'])
                self.assertEqual(path.read_bytes() if path.exists() else None, before)

    def test_explicit_path_required_and_text_is_scoped(self):
        for args in ((), ('',), ('tracker.db',), ('--json',), (self.board, '--board', self.board)):
            with self.subTest(args=args):
                self.assertEqual(self.cli('doctor', '--board', *args)[0], 64)
        code, out, err = self.cli('doctor', '--board', self.board)
        self.assertEqual(code, 0, err)
        self.assertIn('ok   tracker: ' + self.board, out)
        self.assertIn('ok   schema: v%d' % cli.SCHEMA_VERSION, out)
        self.assertNotIn('hook', out)

    def test_orphaned_event_fails_without_exposing_the_row(self):
        with closing(sqlite3.connect(self.board, isolation_level=None)) as db:
            db.execute('PRAGMA foreign_keys=OFF')
            db.execute("INSERT INTO events(ws_id, text) VALUES(912345, 'invented private note')")
            self.assertEqual(db.execute('PRAGMA quick_check(1)').fetchone(), ('ok',))
            self.assertIsNotNone(db.execute('PRAGMA foreign_key_check').fetchone())
        code, out, err = self.cli('doctor', '--board', self.board, '--json')
        self.assertEqual(code, 1, out)
        self.assertIn('foreign key check failed', out)
        self.assertNotIn('invented private note', out + err)
        self.assertNotIn('912345', out + err)

    def test_detached_wal_snapshot_creates_no_files_and_live_wal_is_respected(self):
        with closing(sqlite3.connect(self.board)) as writer:
            self.assertEqual(writer.execute('PRAGMA journal_mode=WAL').fetchone(), ('wal',))
            writer.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            snapshot = Path(self.home, 'restored' + QUOTED_SUFFIX)
            snapshot.write_bytes(Path(self.board).read_bytes())
            before = set(os.listdir(self.home))
            writer.execute('PRAGMA user_version=3')
            code, out, err = self.cli('doctor', '--board', self.board)
            self.assertEqual(code, 1, err)
            self.assertIn('FAIL schema: v3', out)
            os.environ['TRK_DB'] = str(snapshot)
            code, out, err = self.cli('doctor', '--board', str(snapshot))
            self.assertEqual(code, 0, err)
            self.assertEqual(set(os.listdir(self.home)), before)

    def test_version_and_tables_come_from_the_same_wal_snapshot(self):
        original = cli._reader
        with closing(sqlite3.connect(self.board, isolation_level=None)) as writer:
            self.assertEqual(writer.execute('PRAGMA journal_mode=WAL').fetchone(), ('wal',))
            writer.execute('ALTER TABLE cursors RENAME TO saved_cursors')
            code, out, err = self.cli('doctor', '--board', self.board)
            self.assertEqual(code, 1, err)
            self.assertIn('missing TRK tables: cursors', out)

            def commit_after_version(*args, **kwargs):
                reader = original(*args, **kwargs)
                # The first state lacks a table. The second restores it but has the wrong version.
                writer.executescript('BEGIN; ALTER TABLE saved_cursors RENAME TO cursors; '
                                     'PRAGMA user_version=3; COMMIT;')
                return reader

            with patch.object(cli, '_reader', side_effect=commit_after_version):
                code, out, err = self.cli('doctor', '--board', self.board)
            self.assertEqual(code, 1, out)
            self.assertIn('missing TRK tables: cursors', out)
            code, out, err = self.cli('doctor', '--board', self.board)
            self.assertEqual(code, 1, err)
            self.assertIn('FAIL schema: v3', out)

    def test_partial_or_changing_snapshot_cannot_pass(self):
        original = cli._reader

        def read_then_change(*args, **kwargs):
            reader = original(*args, **kwargs)
            Path(self.board + '-wal').touch()
            return reader

        with patch.object(cli, '_reader', side_effect=read_then_change):
            self.assertEqual(self.cli('doctor', '--board', self.board)[0], 1)
        with patch.object(cli, '_reader', side_effect=AssertionError):
            self.assertEqual(self.cli('doctor', '--board', self.board)[0], 1)
        self.assertFalse(Path(self.board + '-shm').exists())
