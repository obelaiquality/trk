"""An embedded CLI worker can perform several operations on one board."""
import sqlite3
from unittest import mock

from tests.test_today_lint import Base
from trk import cli


class Connections(Base):
    def test_command_releases_its_own_read_write_and_failure_handles(self):
        own = cli.connect()
        self.addCleanup(own.close)
        n = str(self.ws())
        opened, original = [], sqlite3.connect

        def capture(*args, **kwargs):
            db = original(*args, **kwargs)
            opened.append(db)
            self.addCleanup(db.close)
            return db

        for command, args, expected in (('read', ['show', n], 0), ('write', ['set', n, 'next_step=Inspect'], 0),
                                        ('rejected', ['set', '9999', 'status=done'], 1)):
            with self.subTest(command=command), mock.patch.object(sqlite3, 'connect', capture):
                opened.clear()
                self.assertEqual(self.cli(*args)[0], expected)
                self.assertTrue(opened)
                self.assertEqual(own.execute('SELECT 1').fetchone()[0], 1)
                for db in opened:
                    with self.assertRaises(sqlite3.ProgrammingError):
                        db.execute('SELECT 1')

    def test_bad_schema_closes_the_handle_even_before_the_command_gets_it(self):
        self.d.execute('PRAGMA user_version=1')
        saved, original = [], sqlite3.connect

        def capture(*args, **kwargs):
            db = original(*args, **kwargs)
            saved.append(db)
            self.addCleanup(db.close)
            return db

        with mock.patch.object(sqlite3, 'connect', capture), self.assertRaisesRegex(cli.TrkError, 'schema'):
            cli.connect()
        self.assertEqual(len(saved), 1)
        with self.assertRaises(sqlite3.ProgrammingError):
            saved[0].execute('SELECT 1')
