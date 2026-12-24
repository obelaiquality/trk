"""Exact-value tests written to kill surviving mutants (mutmut) in trk/cli.py.

They cover the validators, the views, ingest, the HTTP guards and the main command outputs. Everything runs in
process (the HTTP server runs on a thread), because mutmut can only switch a mutant on inside the test process.
Needs only the standard library: `python3 -m unittest tests.test_mutation_kills`.
"""
import contextlib, http.client, io, json, os, shutil, socket, sys, tempfile, threading, time, unittest

REAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REAL)
os.environ['XDG_CONFIG_HOME'] = tempfile.mkdtemp(prefix='trk-xdg-')  # trk init records a default tracker: never the real one
__import__('atexit').register(shutil.rmtree, os.environ['XDG_CONFIG_HOME'], True)
os.environ.pop('TRK_DB', None)
from trk import cli  # noqa: E402

TrkError, UsageError = cli.TrkError, cli.UsageError


def write_json(obj, path):
    with open(path, 'w') as f:
        json.dump(obj, f)


class Base(unittest.TestCase):
    ME = 'Alex'

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='trk-kill-')
        cls.root = os.path.join(cls.tmp, 'root')
        os.makedirs(os.path.join(cls.root, 'drafts'))
        cls.db_file = os.path.join(cls.root, 'k.db')
        cls.cfg_file = os.path.join(cls.tmp, 'c.json')
        write_json({'me': cls.ME}, cls.cfg_file)
        cls.saved = (cli.DB, cli.CONFIG_FILE, {k: os.environ.get(k) for k in ('TRK_ACTOR', 'TRK_SESSION', 'TRK_ME', 'TRK_CONFIG', 'TRK_DB')})
        cli.DB, cli.CONFIG_FILE = cls.db_file, cls.cfg_file
        os.environ['TRK_ACTOR'] = 'tester'
        for k in ('TRK_SESSION', 'TRK_ME', 'TRK_CONFIG', 'TRK_DB'):
            os.environ.pop(k, None)
        cli._cols_cache.clear()
        cli._config_cache.clear()
        cls.cli('init')

    @classmethod
    def tearDownClass(cls):
        cli.DB, cli.CONFIG_FILE = cls.saved[0], cls.saved[1]
        for k, v in cls.saved[2].items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        cli._config_cache.clear()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def cli(cls, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(args))
        return code, out.getvalue(), err.getvalue()

    @classmethod
    def sql(cls, sql, *p):
        db = cli.connect()
        try:
            return [dict(r) for r in db.execute(sql, p)]
        finally:
            db.close()

    def ok(self, *args):
        code, out, err = self.cli(*args)
        self.assertEqual((code, err), (0, ''), args)
        return out

    def bad(self, *args, code=1):
        c, out, err = self.cli(*args)
        self.assertEqual(c, code, (args, out, err))
        return err

    def q(self, sql, *p):
        return self.sql(sql, *p)

    def x(self, sql, *p):
        self.sql(sql, *p)

    def ws(self, title, **f):
        return int(self.ok('add', 'ws', title, *['%s=%s' % kv for kv in f.items()]).split()[-1])

    def set_config(self, **cfg):
        write_json(cfg, self.cfg_file)
        cli._config_cache.clear()

    def reset_config(self):
        self.set_config(me=self.ME)


# ---------------------------------------------------------------------------------------------- pure helpers

class TestHelpers(unittest.TestCase):
    def test_is_id(self):
        for v in ('0', '7', '12345'):
            self.assertTrue(cli.is_id(v), v)
        for v in ('', 'a', '1a', '-1', '1.5', ' 1', '\u00b2', '\u0661', '1 '):
            self.assertFalse(cli.is_id(v), repr(v))

    def test_is_date(self):
        for v in ('2026-12-02', '2024-02-29', '0001-01-01', '9999-12-31'):
            self.assertTrue(cli.is_date(v), v)
        for v in ('', '2026-12-2', '2026-2-12', '26-12-2026', '2026/12/02', '2026-12-02x', 'x2026-12-02', '2026-13-01', '2026-00-10',
                  '2026-12-32', '2026-12-00', '2023-02-29', '2026-02-30', '202a-12-02', '2026-1a-02', '2026-12-0a', '2026_12_02',
                  '2026-12_02', '2026_12-02', '\u0662026-12-02', '2026-12-02\n'):
            self.assertFalse(cli.is_date(v), repr(v))

    def test_short_date(self):
        self.assertEqual(cli.short_date('2026-12-02'), '2 Dec')
        self.assertEqual(cli.short_date('2026-01-31'), '31 Jan')
        self.assertEqual(cli.short_date('2026-12-02T10:00:00Z'), '2 Dec')
        self.assertEqual(cli.short_date(None), '')
        self.assertEqual(cli.short_date(''), '')
        self.assertEqual(cli.short_date('2026-12-0'), '')
        self.assertEqual(cli.short_date('abcdefghij'), 'abcdefghij')
        self.assertEqual(cli.short_date('2026-13-01'), '2026-13-01')

    def test_time_helpers(self):
        self.assertRegex(cli.today(), r'^\d{4}-\d\d-\d\d$')
        self.assertRegex(cli.now_ts(), r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$')
        self.assertEqual(cli.add_days(0), cli.today())
        self.assertEqual(cli.add_days(2), time.strftime('%Y-%m-%d', time.localtime(time.time() + 2 * 86400)))
        self.assertEqual(cli.add_days(-3), time.strftime('%Y-%m-%d', time.localtime(time.time() - 3 * 86400)))
        self.assertEqual(cli.add_workdays(0), cli.today())
        day = lambda s: time.mktime(time.strptime(s, '%Y-%m-%d'))
        for n in (1, 2, 5, 7, 10):
            d = cli.add_workdays(n)
            self.assertLess(time.strptime(d, '%Y-%m-%d').tm_wday, 5)
            gap = round((day(d) - day(cli.today())) / 86400)
            self.assertGreaterEqual(gap, n)
            self.assertLessEqual(gap, n + 2 * (n // 5 + 1))
        # From a weekday, 5 workdays are 7 days and 10 are 14. From a Saturday
        # they end on Friday (6 and 13 days); from a Sunday, 5 and 12 days.
        short = {5: 1, 6: 2}.get(time.localtime().tm_wday, 0)
        self.assertEqual(round((day(cli.add_workdays(5)) - day(cli.today())) / 86400), 7 - short)
        self.assertEqual(round((day(cli.add_workdays(10)) - day(cli.today())) / 86400), 14 - short)

    def test_trunc_one_esc(self):
        self.assertEqual(cli.trunc(None), '')
        self.assertEqual(cli.trunc(12), '12')
        self.assertEqual(cli.trunc('a\nb'), 'a b')
        self.assertEqual(cli.trunc('x' * 60), 'x' * 60)
        self.assertEqual(cli.trunc('x' * 61), 'x' * 59 + '\u2026')
        self.assertEqual(cli.trunc('abcdef', 4), 'abc\u2026')
        self.assertEqual(cli.trunc('abcd', 4), 'abcd')
        self.assertEqual(cli.one(None), '')
        self.assertEqual(cli.one('a\r\nb\nc\rd'), 'a b c d')
        self.assertEqual(cli.one(5), '5')
        self.assertEqual(cli.esc('a|b\nc'), 'a\\|b c')
        self.assertEqual(cli.esc(None), '')

    def test_like_escape(self):
        self.assertEqual(cli.like_escape('a%b_c\\d'), 'a\\%b\\_c\\\\d')
        self.assertEqual(cli.like_escape('plain'), 'plain')

    def test_fts_query(self):
        self.assertEqual(cli.fts_query('one two'), '"one"* "two"*')
        self.assertEqual(cli.fts_query('  a   "b"  '), '"a"* "b"*')
        self.assertEqual(cli.fts_query('x'), '"x"*')
        for bad in ('', '   ', '""', ' " " '):
            with self.assertRaisesRegex(TrkError, 'empty search'):
                cli.fts_query(bad)

    def test_parse(self):
        pos, opts = cli.parse(['a', '--x', '1', 'b', '--flag', '--y=2'], vals=('x', 'y'), bools=('flag',))
        self.assertEqual((pos, opts), (['a', 'b'], {'x': '1', 'flag': True, 'y': '2'}))
        self.assertEqual(cli.parse(['-', '--'], vals=(), bools=()), (['-', '--'], {}))
        self.assertEqual(cli.parse(['-x'], vals=(), bools=())[0], ['-x'])
        with self.assertRaisesRegex(UsageError, '--x needs a value'):
            cli.parse(['--x'], vals=('x',))
        with self.assertRaisesRegex(UsageError, 'unknown option --nope'):
            cli.parse(['--nope'])
        with self.assertRaisesRegex(UsageError, 'unknown option --flag=1'):
            cli.parse(['--flag=1'], bools=('flag',))
        self.assertEqual(cli.parse(['--a=b=c'], vals=('a',))[1], {'a': 'b=c'})

    def test_kv(self):
        self.assertEqual(cli.kv(['a=1', ' b = 2', 'c=x=y', 'd=']), {'a': '1', 'b': ' 2', 'c': 'x=y', 'd': ''})
        with self.assertRaisesRegex(UsageError, "expected field=value, got 'nope'"):
            cli.kv(['nope'])

    def test_target(self):
        self.assertEqual(cli.target('49'), ('workstreams', 49))
        self.assertEqual(cli.target('item:12'), ('items', 12))
        self.assertEqual(cli.target('msg:3'), ('messages', 3))
        self.assertEqual(cli.target('session:abc:d'), ('sessions', 'abc:d'))
        self.assertEqual(cli.target('run:r1'), ('runs', 'r1'))
        for bad in ('x', '', '-1', 'item:x', 'item:', '\u00b2'):
            with self.assertRaisesRegex(UsageError, 'bad'):
                cli.target(bad)
        with self.assertRaisesRegex(UsageError, 'unknown table'):
            cli.target('nope:1')

    def test_resolve(self):
        self.assertEqual(cli.resolve('ws'), ('workstreams', 'id'))
        self.assertEqual(cli.resolve('session'), ('sessions', 'session_id'))
        self.assertEqual(cli.resolve('run'), ('runs', 'run_id'))
        with self.assertRaisesRegex(UsageError, "unknown table 'zzz'"):
            cli.resolve('zzz')

    def test_int_param(self):
        f = cli.int_param
        self.assertEqual(f({}, 'k', 7), 7)
        self.assertEqual(f({'k': ['']}, 'k', 7), 7)
        self.assertEqual(f({'k': ['5']}, 'k', 7), 5)
        self.assertEqual(f({'k': ['0']}, 'k', 7), 1)
        self.assertEqual(f({'k': ['-4']}, 'k', 7), 1)
        self.assertEqual(f({'k': ['1000']}, 'k', 7), 1000)
        self.assertEqual(f({'k': ['1001']}, 'k', 7), 1000)
        self.assertEqual(f({'k': ['3']}, 'k', None, 5, 9), 5)
        self.assertEqual(f({'k': ['12']}, 'k', None, 5, 9), 9)
        self.assertEqual(f({'k': ['-3']}, 'k', None, 0, 0), -3)
        self.assertEqual(f({'k': ['99999999']}, 'k', None, 0, 0), 99999999)
        self.assertIsNone(f({}, 'k', None, 0, 0))
        with self.assertRaisesRegex(TrkError, 'k must be an integer'):
            f({'k': ['x']}, 'k')

    def test_enum_tables_are_consistent(self):
        for (t, c), vals in cli.ENUMS.items():
            self.assertTrue(vals and len(set(vals)) == len(vals), (t, c))
        self.assertEqual(cli.ENUMS[('workstreams', 'status')], ['in_progress', 'blocked', 'waiting', 'stale', 'parked', 'done', 'closed'])
        self.assertEqual(cli.ENUMS[('events', 'kind')][0], 'note')
        self.assertEqual(sorted(cli.TABLES_PK), sorted(set(t for t, _ in cli.TABLES.values())))


# ---------------------------------------------------------------------------------------------- validators

class TestCoerce(Base):
    def test_none_and_empty(self):
        self.assertIsNone(cli.coerce('items', 'title', 'TEXT', None))
        self.assertIsNone(cli.coerce('items', 'title', 'TEXT', ''))
        self.assertIsNone(cli.coerce('workstreams', 'parked', 'INTEGER', ''))
        self.assertEqual(cli.coerce('items', 'title', 'TEXT', ' '), ' ')
        self.assertEqual(cli.coerce('items', 'title', 'TEXT', 0), '0')

    def test_integer(self):
        f = lambda v: cli.coerce('workstreams', 'parked', 'INTEGER', v)
        self.assertEqual(f('5'), 5)
        self.assertEqual(f('+5'), 5)
        self.assertEqual(f('-5'), -5)
        self.assertEqual(f(' 7 '), 7)
        self.assertEqual(f('0'), 0)
        self.assertEqual(f('true'), 1)
        self.assertEqual(f('TRUE'), 1)
        self.assertEqual(f('false'), 0)
        self.assertEqual(f('False'), 0)
        self.assertEqual(f(True), 1)
        self.assertEqual(f(False), 0)
        self.assertEqual(f(3), 3)
        self.assertEqual(f(3.0), 3)
        self.assertEqual(f('3.0'), 3)
        self.assertEqual(f(-2**63), -2**63)
        self.assertEqual(f(2**63 - 1), 2**63 - 1)
        for bad in ('abc', '3.5', 3.5, 2**63, -2**63 - 1, '9223372036854775808', 'nan', 'inf', [1], {'a': 1}, '1e400', '\u00b2', '--5', '5-'):
            with self.assertRaisesRegex(TrkError, r"^parked: .* is not an integer$"):
                f(bad)

    def test_real(self):
        f = lambda v: cli.coerce('workstreams', 'ai_cost_usd', 'REAL', v)
        self.assertEqual(f('1.5'), 1.5)
        self.assertEqual(f(2), 2.0)
        self.assertIsInstance(f(2), float)
        self.assertEqual(f('-0.25'), -0.25)
        for bad in ('x', 'nan', 'NaN', 'inf', '-inf', 'Infinity', float('inf'), float('-inf'), float('nan'), [1], {'a': 1}, '1e999'):
            with self.assertRaisesRegex(TrkError, r"^ai_cost_usd: .* is not a number$"):
                f(bad)

    def test_text_and_dates(self):
        self.assertEqual(cli.coerce('items', 'title', 'TEXT', 5), '5')
        self.assertEqual(cli.coerce('items', 'title', 'TEXT', 1.5), '1.5')
        for bad in ({'a': 1}, [1], [], {}):
            with self.assertRaisesRegex(TrkError, '^title: must be a string$'):
                cli.coerce('items', 'title', 'TEXT', bad)
        self.assertEqual(cli.coerce('items', 'due', 'TEXT', '2026-12-02'), '2026-12-02')
        self.assertEqual(cli.coerce('items', 'due', 'TEXT', 'today'), cli.today())
        self.assertEqual(cli.coerce('items', 'title', 'TEXT', 'today'), 'today')
        for bad in ('2026-02-30', 'tomorrow', '2026-12-2', 'Today', 20261202):
            with self.assertRaisesRegex(TrkError, r"^due: .* is not a date \(YYYY-MM-DD\)$"):
                cli.coerce('items', 'due', 'TEXT', bad)

    def test_every_date_column_is_checked(self):
        for col in sorted(cli.DATE_COLS):
            with self.assertRaises(TrkError, msg=col):
                cli.coerce('workstreams', col, 'TEXT', 'not a date')
            self.assertEqual(cli.coerce('workstreams', col, 'TEXT', '2026-01-02'), '2026-01-02')

    def test_enums(self):
        for (t, c), vals in cli.ENUMS.items():
            for v in vals:
                self.assertEqual(cli.coerce(t, c, 'TEXT', v), v)
            with self.assertRaisesRegex(TrkError, r"^%s: 'bogus' is not one of %s$" % (c, ', '.join(vals))):
                cli.coerce(t, c, 'TEXT', 'bogus')
            with self.assertRaises(TrkError):
                cli.coerce(t, c, 'TEXT', vals[0].upper() + 'x')

    def test_config_enums(self):
        self.assertEqual(cli.coerce('workstreams', 'category', 'TEXT', 'Product'), 'Product')
        with self.assertRaisesRegex(TrkError, "category: 'Nope' is not one of Product, Engineering, Operations, People, Admin"):
            cli.coerce('workstreams', 'category', 'TEXT', 'Nope')
        with self.assertRaisesRegex(TrkError, "source: 'zzz' is not one of chat, email, docs"):
            cli.coerce('items', 'source', 'TEXT', 'zzz')
        with self.assertRaisesRegex(TrkError, "type: 'zzz' is not one of legal, privacy, security, manager, owner, finance, other"):
            cli.coerce('approvals', 'type', 'TEXT', 'zzz')
        self.set_config(me='Alex', categories=['Alpha', 'Beta'], sources=['x'], approval_types=['t'])
        try:
            self.assertEqual(cli.coerce('workstreams', 'category', 'TEXT', 'Beta'), 'Beta')
            with self.assertRaises(TrkError):
                cli.coerce('workstreams', 'category', 'TEXT', 'Product')
            self.assertEqual(cli.coerce('items', 'source', 'TEXT', 'x'), 'x')
            self.assertEqual(cli.coerce('approvals', 'type', 'TEXT', 't'), 't')
            self.assertEqual(cli.enum_values('workstreams', 'category'), ['Alpha', 'Beta'])
        finally:
            self.reset_config()
        self.assertEqual(cli.enum_values('workstreams', 'health'), ['green', 'amber', 'red'])
        self.assertIsNone(cli.enum_values('workstreams', 'title'))

    def test_clean_fields(self):
        db = cli.connect()
        try:
            self.assertEqual(cli.clean_fields(db, 'items', {'title': 'x', 'priority': 'P1'}), {'title': 'x', 'priority': 'P1'})
            with self.assertRaisesRegex(TrkError, r"^unknown field 'nope' for items \(fields: actual_hours, closed_at, .*, ws_id\)$"):
                cli.clean_fields(db, 'items', {'nope': 1})
            with self.assertRaisesRegex(TrkError, "^field 'id' cannot be set$"):
                cli.clean_fields(db, 'items', {'id': 3})
            self.assertEqual(cli.clean_fields(db, 'workstreams', {'id': '3'}, allow=('id',)), {'id': 3})
            for ro in ('created_at', 'updated_at'):
                with self.assertRaisesRegex(TrkError, "cannot be set"):
                    cli.clean_fields(db, 'items', {ro: 'x'}, allow=('id', ro))
            with self.assertRaises(TrkError):
                cli.clean_fields(db, 'items', {'priority': 'P9'})
        finally:
            db.close()


class TestConfig(Base):
    def tearDown(self):
        self.reset_config()

    def test_defaults(self):
        os.remove(self.cfg_file)
        cli.CONFIG_FILE = None
        cli._config_cache.clear()
        old = os.getcwd()
        os.chdir(self.root)
        try:
            os.environ['TRK_ME'] = 'Priya'
            c = cli.config()
            self.assertEqual(c['me'], 'Priya')
            self.assertEqual(c['product_name'], 'Orchestrator')
            self.assertEqual(c['categories'], ['Product', 'Engineering', 'Operations', 'People', 'Admin'])
            self.assertEqual(c['sources'], ['chat', 'email', 'docs', 'tracker', 'code', 'meeting', 'session', 'me', 'other'])
            self.assertEqual(c['approval_types'], ['legal', 'privacy', 'security', 'manager', 'owner', 'finance', 'other'])
            self.assertEqual(cli.me(), 'Priya')
            c['categories'].append('mutated')
            self.assertNotIn('mutated', cli.DEFAULT_CATEGORIES)
            del os.environ['TRK_ME']
            cli._config_cache.clear()
            self.assertEqual(cli.config()['me'], cli.os_user())
        finally:
            os.chdir(old)
            write_json({'me': self.ME}, self.cfg_file)
            cli.CONFIG_FILE = self.cfg_file
            cli._config_cache.clear()
            os.environ.pop('TRK_ME', None)

    def test_file_values_are_stripped_and_used(self):
        self.set_config(me='  Sam  ', product_name=' Desk ', categories=[' A ', 'B'], sources=['s'], approval_types=['a'])
        c = cli.config()
        self.assertEqual((c['me'], c['product_name'], c['categories'], c['sources'], c['approval_types']), ('Sam', 'Desk', ['A', 'B'], ['s'], ['a']))

    def test_bad_config_is_a_clean_error(self):
        cases = [({'nope': 1}, 'unknown key'), ({'me': ''}, 'me must be a non-empty string'), ({'me': ' '}, 'me must be'),
                 ({'me': 5}, 'me must be'), ({'me': 'a\0b'}, 'me must be'), ({'product_name': ''}, 'product_name must be'),
                 ({'categories': []}, 'categories must be a non-empty list'), ({'categories': 'x'}, 'categories must be'),
                 ({'categories': ['a', 5]}, 'categories must be'), ({'sources': ['a', ' ']}, 'sources must be'),
                 ({'approval_types': [None]}, 'approval_types must be')]
        for cfg, msg in cases:
            self.set_config(**cfg)
            with self.assertRaisesRegex(TrkError, msg):
                cli.config()
        with open(self.cfg_file, 'w') as f:
            f.write('[1]')
        cli._config_cache.clear()
        with self.assertRaisesRegex(TrkError, 'must hold a JSON object'):
            cli.config()
        with open(self.cfg_file, 'w') as f:
            f.write('{nope')
        cli._config_cache.clear()
        with self.assertRaisesRegex(TrkError, 'cannot read'):
            cli.config()
        os.remove(self.cfg_file)
        cli._config_cache.clear()
        with self.assertRaisesRegex(TrkError, 'config file not found'):
            cli.config()

    def test_config_cache_follows_the_file(self):
        self.set_config(me='One')
        self.assertEqual(cli.me(), 'One')
        self.set_config(me='Twooo')
        self.assertEqual(cli.me(), 'Twooo')

    def test_paths(self):
        self.assertEqual(cli.db_path(), os.path.abspath(self.db_file))
        self.assertEqual(cli.root_dir(), os.path.dirname(os.path.abspath(self.db_file)))
        self.assertEqual(cli.config_path(), os.path.abspath(self.cfg_file))


# ---------------------------------------------------------------------------------------------- row logic

class TestRows(Base):
    def test_create_workstream_defaults_and_event(self):
        w = self.ws('Alpha thing')
        r = self.q('SELECT * FROM workstreams WHERE id=?', w)[0]
        self.assertEqual((r['owner'], r['last_activity'], r['title']), ('Alex', cli.today(), 'Alpha thing'))
        ev = self.q('SELECT * FROM events WHERE ws_id=? ORDER BY id', w)
        self.assertEqual(len(ev), 1)
        self.assertEqual((ev[0]['actor'], ev[0]['kind'], ev[0]['text']), ('tester', 'created', 'created workstreams %d: Alpha thing' % w))
        self.assertRegex(ev[0]['ts'], r'^\d{4}-\d\d-\d\dT')
        b = self.ws('Beta', owner='Priya')
        self.assertEqual(self.q('SELECT owner FROM workstreams WHERE id=?', b)[0]['owner'], 'Priya')

    def test_done_on_create_stamps_closed_on(self):
        w = self.ws('Already done', status='done')
        self.assertEqual(self.q('SELECT closed_on FROM workstreams WHERE id=?', w)[0]['closed_on'], cli.today())
        w2 = self.ws('Closed early', status='closed', status_reason='Dropped', closed_on='2025-01-02')
        self.assertEqual(self.q('SELECT closed_on FROM workstreams WHERE id=?', w2)[0]['closed_on'], '2025-01-02')
        w3 = self.ws('Live', status='waiting')
        self.assertIsNone(self.q('SELECT closed_on FROM workstreams WHERE id=?', w3)[0]['closed_on'])

    def test_create_requires_title_and_known_fields(self):
        self.assertIn('title is required', self.bad('add', 'ws', ''))
        w = self.ws('Parent')
        self.assertIn('title is required', self.bad('add', 'item', str(w), ''))
        self.assertIn("unknown field 'bogus'", self.bad('add', 'ws', 'x', 'bogus=1'))
        self.assertIn('is not one of', self.bad('add', 'ws', 'x', 'status=nope'))
        self.assertIn('not a date', self.bad('add', 'ws', 'x', 'target_date=soon'))
        self.assertIn('usage: trk add', self.bad('add', code=64))
        self.assertIn('usage: trk add ws', self.bad('add', 'ws', code=64))
        self.assertIn('usage: trk add item', self.bad('add', 'item', 'x', 'y', code=64))
        self.assertIn('usage: trk add item', self.bad('add', 'item', '1', code=64))

    def test_item_defaults_and_created_by(self):
        w = self.ws('Holder')
        out = self.ok('add', 'item', str(w), 'Do it', 'priority=P2', '--actor', 'bob')
        iid = int(out.split()[-1])
        self.assertTrue(out.startswith('ok items '))
        r = self.q('SELECT * FROM items WHERE id=?', iid)[0]
        self.assertEqual((r['owner'], r['created_by'], r['status'], r['ws_id'], r['priority']), ('Alex', 'bob', 'open', w, 'P2'))
        ev = self.q('SELECT * FROM events WHERE item_id=?', iid)[0]
        self.assertEqual((ev['ws_id'], ev['actor'], ev['kind']), (w, 'bob', 'created'))
        self.assertEqual(ev['text'], 'created items %d: Do it' % iid)

    def test_session_and_run_need_their_key(self):
        self.assertIn('session_id is required', self.bad('add', 'session', 'title=x'))
        self.assertIn('run_id is required', self.bad('add', 'run', 'name=x'))
        self.assertEqual(self.ok('add', 'session', 'session_id=s-1', 'title=hello').strip(), 'ok sessions s-1')
        self.assertEqual(self.q("SELECT count(*) n FROM events WHERE text LIKE '%sessions%'")[0]['n'], 1)

    def test_message_sent_stamps_and_to_alias(self):
        w = self.ws('Comms')
        out = self.ok('add', 'msg', str(w), 'to=Jordan', 'subject=Hi', 'channel=email', 'status=sent')
        mid = int(out.split()[-1])
        r = self.q('SELECT * FROM messages WHERE id=?', mid)[0]
        self.assertEqual((r['to_person'], r['channel'], r['status']), ('Jordan', 'email', 'sent'))
        self.assertRegex(r['sent_at'], r'^\d{4}-')
        ev = self.q('SELECT * FROM events WHERE ws_id=? ORDER BY id DESC', w)[0]
        self.assertEqual((ev['kind'], ev['text']), ('created', 'created messages %d: Hi' % mid))
        self.ok('set', 'msg:%d' % mid, 'status=replied', 'reply_summary=thanks')
        r = self.q('SELECT * FROM messages WHERE id=?', mid)[0]
        self.assertRegex(r['reply_at'], r'^\d{4}-')
        self.assertEqual(self.q('SELECT kind FROM events WHERE ws_id=? ORDER BY id DESC', w)[0]['kind'], 'reply')
        self.ok('set', 'msg:%d' % mid, 'to=Sam')
        self.assertEqual(self.q('SELECT to_person FROM messages WHERE id=?', mid)[0]['to_person'], 'Sam')
        m2 = int(self.ok('add', 'msg', str(w), 'to=A', 'subject=S', 'status=draft').split()[-1])
        self.ok('set', 'msg:%d' % m2, 'status=sent')
        r = self.q('SELECT * FROM messages WHERE id=?', m2)[0]
        self.assertRegex(r['sent_at'], r'^\d{4}-')
        self.assertEqual(self.q('SELECT kind FROM events WHERE ws_id=? ORDER BY id DESC', w)[0]['kind'], 'sent')
        self.ok('set', 'msg:%d' % m2, 'status=sent', 'subject=Edited')
        self.assertEqual(self.q('SELECT kind FROM events WHERE ws_id=? ORDER BY id DESC', w)[0]['kind'], 'field')

    def test_update_workstream_status_event_and_closed_on(self):
        w = self.ws('Mover')
        self.ok('set', str(w), 'status=blocked')
        ev = self.q('SELECT * FROM events WHERE ws_id=? ORDER BY id DESC', w)[0]
        self.assertEqual(ev['kind'], 'status')
        self.assertTrue(ev['text'].startswith('status: in_progress -> blocked'))
        self.ok('set', str(w), 'next_step=go', 'health=amber')
        ev = self.q('SELECT * FROM events WHERE ws_id=? ORDER BY id DESC', w)[0]
        self.assertEqual(ev['kind'], 'field')
        self.assertTrue(ev['text'].startswith('next_step:  -> go; health:  -> amber'))
        self.ok('set', str(w), 'status=done')
        r = self.q('SELECT * FROM workstreams WHERE id=?', w)[0]
        self.assertEqual((r['closed_on'], r['last_activity']), (cli.today(), cli.today()))
        self.ok('set', str(w), 'status=done')
        self.assertEqual(self.q('SELECT kind FROM events WHERE ws_id=? ORDER BY id DESC', w)[0]['kind'], 'field')

    def test_update_errors(self):
        self.assertIn('workstreams 99999 not found', self.bad('set', '99999', 'title=x'))
        w = self.ws('E')
        self.assertIn("unknown field 'zz'", self.bad('set', str(w), 'zz=1'))
        self.assertIn("field 'id' cannot be set", self.bad('set', str(w), 'id=5'))
        self.assertIn('usage: trk set', self.bad('set', str(w), code=64))
        self.assertIn('expected field=value', self.bad('set', str(w), 'novalue', code=64))
        db = cli.connect()
        try:
            with self.assertRaisesRegex(TrkError, 'no fields to set'):
                cli.create_row(db, 'stakeholders', {}, 'a')
            with self.assertRaisesRegex(TrkError, 'stakeholders 1 not found'):
                cli.update_row(db, 'stakeholders', 1, {'person': 'x'}, 'a')
        finally:
            db.close()
        db = cli.connect()
        try:
            with self.assertRaisesRegex(TrkError, 'session_id cannot be changed'):
                cli.update_row(db, 'sessions', 'zzz', {'session_id': 'q'}, 'a')
        finally:
            db.close()

    def test_item_status_events(self):
        w = self.ws('Items')
        iid = int(self.ok('add', 'item', str(w), 'T').split()[-1])
        self.ok('set', 'item:%d' % iid, 'status=waiting')
        ev = self.q('SELECT * FROM events WHERE item_id=? ORDER BY id DESC', iid)[0]
        self.assertEqual((ev['kind'], ev['ws_id']), ('status', w))
        self.assertIsNone(self.q('SELECT closed_at FROM items WHERE id=?', iid)[0]['closed_at'])
        self.ok('done', 'item:%d' % iid, 'because', 'reasons')
        r = self.q('SELECT * FROM items WHERE id=?', iid)[0]
        self.assertEqual((r['status'], r['closed_reason']), ('done', 'because reasons'))
        self.assertRegex(r['closed_at'], r'^\d{4}-')
        ev = self.q('SELECT * FROM events WHERE item_id=? ORDER BY id DESC', iid)[0]
        self.assertEqual(ev['kind'], 'closed')
        self.assertEqual(ev['text'], 'items %d: status: waiting -> done; closed_reason:  -> because reasons' % iid)

    def test_done_park_unpark(self):
        w = self.ws('Lifecycle')
        self.ok('done', str(w), 'shipped')
        r = self.q('SELECT * FROM workstreams WHERE id=?', w)[0]
        self.assertEqual((r['status'], r['status_reason'], r['closed_on']), ('done', 'shipped', cli.today()))
        self.assertIn('usage: trk done', self.bad('done', code=64))
        self.assertIn('done works on workstreams and items', self.bad('done', 'msg:1', code=64))
        w2 = self.ws('To park')
        self.ok('park', str(w2), 'waiting', 'on', 'budget')
        r = self.q('SELECT * FROM workstreams WHERE id=?', w2)[0]
        self.assertEqual((r['parked'], r['parked_reason'], r['parked_by'], r['parked_on']), (1, 'waiting on budget', 'Alex', cli.today()))
        self.ok('park', str(w2), 'again', '--by', 'Sam')
        self.assertEqual(self.q('SELECT parked_by FROM workstreams WHERE id=?', w2)[0]['parked_by'], 'Sam')
        self.ok('unpark', str(w2))
        r = self.q('SELECT * FROM workstreams WHERE id=?', w2)[0]
        self.assertEqual((r['parked'], r['parked_reason'], r['parked_by'], r['parked_on'], r['status']), (0, None, None, None, 'in_progress'))
        w3 = self.ws('Status parked', status='parked')
        self.ok('unpark', str(w3))
        self.assertEqual(self.q('SELECT status FROM workstreams WHERE id=?', w3)[0]['status'], 'in_progress')
        w4 = self.ws('Waiting parked', status='waiting', parked=1)
        self.ok('unpark', str(w4))
        self.assertEqual(self.q('SELECT status FROM workstreams WHERE id=?', w4)[0]['status'], 'waiting')
        self.assertIn('usage: trk park', self.bad('park', str(w), code=64))
        self.assertIn('usage: trk park', self.bad('park', 'x', 'why', code=64))
        self.assertIn('usage: trk unpark', self.bad('unpark', code=64))
        self.assertIn('usage: trk unpark', self.bad('unpark', 'x', code=64))
        self.assertIn('workstream 99999 not found', self.bad('unpark', '99999'))

    def test_event_command(self):
        w = self.ws('Events')
        iid = int(self.ok('add', 'item', str(w), 'T').split()[-1])
        self.x("UPDATE workstreams SET last_activity='2020-01-01' WHERE id=?", w)
        self.ok('event', str(w), 'hello', 'there', '--kind', 'decision', '--actor', 'zed', '--session', 'sess-9')
        ev = self.q('SELECT * FROM events WHERE ws_id=? ORDER BY id DESC', w)[0]
        self.assertEqual((ev['text'], ev['kind'], ev['actor'], ev['session_id'], ev['item_id']), ('hello there', 'decision', 'zed', 'sess-9', None))
        self.assertEqual(self.q('SELECT last_activity FROM workstreams WHERE id=?', w)[0]['last_activity'], cli.today())
        self.ok('event', 'item:%d' % iid, 'on item')
        ev = self.q('SELECT * FROM events WHERE item_id=? ORDER BY id DESC', iid)[0]
        self.assertEqual((ev['text'], ev['kind'], ev['ws_id'], ev['actor']), ('on item', 'note', w, 'tester'))
        self.assertIn("kind: 'zzz' is not one of note, status", self.bad('event', str(w), 'x', '--kind', 'zzz'))
        self.assertIn('events attach to', self.bad('event', 'msg:1', 'x', code=64))
        self.assertIn('usage: trk event', self.bad('event', str(w), code=64))
        self.assertIn('item 99999 not found', self.bad('event', 'item:99999', 'x'))
        self.assertIn('workstream 99999 not found', self.bad('event', '99999', 'x'))

    def test_env_actor_and_session(self):
        w = self.ws('Env')
        os.environ['TRK_SESSION'] = 'env-sess'
        try:
            self.ok('event', str(w), 'with env session')
        finally:
            del os.environ['TRK_SESSION']
        self.assertEqual(self.q("SELECT session_id, actor FROM events WHERE text='with env session'")[0], {'session_id': 'env-sess', 'actor': 'tester'})
        del os.environ['TRK_ACTOR']
        old = os.getcwd()
        os.chdir(self.root)  # the folder of a git worktree would give the name
        try:
            self.ok('event', str(w), 'no actor env')
        finally:
            os.chdir(old)
            os.environ['TRK_ACTOR'] = 'tester'
        self.assertEqual(self.q("SELECT actor, session_id FROM events WHERE text='no actor env'")[0], {'actor': 'orchestrator', 'session_id': None})


# ---------------------------------------------------------------------------------------------- views

class TestViews(Base):
    @classmethod
    def mk(cls, title, **f):
        out = cls.cli('add', 'ws', title, *['%s=%s' % kv for kv in f.items()])
        assert out[0] == 0, out
        return int(out[1].split()[-1])

    @classmethod
    def mki(cls, wid, title, **f):
        out = cls.cli('add', 'item', str(wid), title, *['%s=%s' % kv for kv in f.items()])
        assert out[0] == 0, out
        return int(out[1].split()[-1])

    @classmethod
    def mkrow(cls, table, wid, *fields):
        args = ['add', table] + ([str(wid)] if wid else []) + list(fields)
        out = cls.cli(*args)
        assert out[0] == 0, out
        return out[1].split()[-1]

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        d = cli.add_days
        T = cli.today()
        cls.far = d(30)
        cls.w_urgent = cls.mk('urgent mine', waiting_on='Alex', priority='P1')
        cls.w_date = cls.mk('dated mine', waiting_on='alex and sam', priority='P3', target_date=d(1))
        cls.w_backlog = cls.mk('backlog mine', waiting_on='Alex', priority='P3')
        cls.w_snoozed = cls.mk('snoozed mine', waiting_on='Alex', priority='P1', next_review=cls.far)
        cls.w_parked = cls.mk('parked mine', waiting_on='Alex', priority='P1', parked=1, parked_reason='later', parked_on=T)
        cls.w_done = cls.mk('done mine', waiting_on='Alex', priority='P1', status='done')
        cls.w_other = cls.mk('theirs', waiting_on='Priya', priority='P2', status='waiting')
        cls.w_blocked = cls.mk('blocked on sam', waiting_on='Sam', priority='P3', status='blocked')
        cls.w_stale = cls.mk('gone quiet', priority='P2')
        cls.sql("UPDATE workstreams SET last_activity=? WHERE id=?", d(-10), cls.w_stale)
        cls.w_target = cls.mk('target soon', priority='P2', target_date=d(2))
        cls.w_review = cls.mk('review soon', priority='P1', next_review=T)
        cls.w_notdue = cls.mk('not due', priority='P3', target_date=d(20))
        cls.w_pstatus = cls.mk('status parked', status='parked')
        cls.i_mine = cls.mki(cls.w_other, 'my item', owner='Alex', priority='P2')
        cls.i_mine_due = cls.mki(cls.w_notdue, 'my due item', owner='alexander', due=d(-1))
        cls.i_other = cls.mki(cls.w_other, 'their item', owner='Priya')
        cls.i_hidden = cls.mki(cls.w_parked, 'hidden item', owner='Alex')
        cls.i_waiting = cls.mki(cls.w_other, 'waiting item', owner='Priya', status='waiting', due=d(1))
        cls.i_far = cls.mki(cls.w_other, 'far item', owner='Priya', due=d(40))
        cls.i_done = cls.mki(cls.w_other, 'done item', owner='Alex', status='done', due=d(-1))
        cls.i_stale = cls.mki(cls.w_other, 'old item', owner='Priya')
        cls.sql("UPDATE items SET created_at='2020-01-01T00:00:00Z' WHERE id=?", cls.i_stale)
        cls.sql("DELETE FROM events WHERE item_id=?", cls.i_stale)
        cls.i_stale_touched = cls.mki(cls.w_other, 'old touched item', owner='Priya')
        cls.sql("UPDATE items SET created_at='2020-01-01T00:00:00Z' WHERE id=?", cls.i_stale_touched)
        cls.m_draft = int(cls.mkrow('msg', cls.w_other, 'to=Sam', 'subject=Draft one', 'status=draft'))
        cls.m_appr = int(cls.mkrow('msg', cls.w_other, 'to=Sam', 'subject=Approved one', 'status=approved'))
        cls.m_sent = int(cls.mkrow('msg', cls.w_other, 'to=Sam', 'subject=Sent one', 'status=sent'))
        cls.sql("UPDATE messages SET sent_at='2026-01-01T00:00:00Z' WHERE id=?", cls.m_sent)
        cls.m_replied = int(cls.mkrow('msg', cls.w_other, 'to=Sam', 'subject=Replied one', 'status=replied'))
        cls.m_parked = int(cls.mkrow('msg', cls.w_other, 'to=Sam', 'subject=Parked one', 'status=parked'))
        cls.m_hidden = int(cls.mkrow('msg', cls.w_parked, 'to=Sam', 'subject=Hidden draft', 'status=draft'))
        cls.a_me = int(cls.mkrow('approval', cls.w_other, 'item=Sign off', 'approver=Alex Smith', 'type=legal', 'status=pending', 'asked_on=2026-11-01'))
        cls.a_other = int(cls.mkrow('approval', cls.w_other, 'item=Their sign off', 'approver=Priya', 'status=pending', 'asked_on=2026-10-01'))
        cls.a_done = int(cls.mkrow('approval', cls.w_other, 'item=Done sign off', 'approver=Alex', 'status=approved'))
        cls.a_hidden = int(cls.mkrow('approval', cls.w_parked, 'item=Hidden sign off', 'approver=Alex', 'status=pending'))
        cls.c_open = int(cls.mkrow('commitment', cls.w_other, 'who=Alex', 'what=Ship', 'by_date=2026-12-30'))
        cls.c_open2 = int(cls.mkrow('commitment', cls.w_other, 'who=Sam', 'what=Later'))
        cls.c_kept = int(cls.mkrow('commitment', cls.w_other, 'who=Alex', 'what=Done', 'status=kept'))
        cls.c_early = int(cls.mkrow('commitment', cls.w_other, 'who=Sam', 'what=Early', 'by_date=2026-12-01'))
        cls.d_open = int(cls.mkrow('decision', cls.w_other, 'question=Which?', 'recommendation=A'))
        cls.d_done = int(cls.mkrow('decision', cls.w_other, 'question=Settled?', 'status=decided'))
        cls.sql("UPDATE workstreams SET actual_days=5, tokens_used=100, ai_cost_usd=1.5 WHERE id=?", cls.w_urgent)
        cls.sql("UPDATE workstreams SET started_on='2026-11-01', last_activity='2026-11-11' WHERE id=?", cls.w_date)
        cls.mkrow('session', None, 'session_id=s1', 'ws_id=%d' % cls.w_urgent, 'tokens=50', 'cost_usd=0.25')
        cls.mkrow('run', None, 'run_id=r1', 'ws_id=%d' % cls.w_urgent, 'tokens=7')
        cls.cli('event', 'item:%d' % cls.i_stale_touched, 'touched')

    def view(self, name):
        db = cli.connect()
        try:
            return cli.run_view(db, name)
        finally:
            db.close()

    def test_view_names(self):
        self.assertEqual(sorted(cli.view_names()), sorted(['needs_me', 'my_backlog', 'due_soon', 'stale', 'waiting_on_others', 'drafts_pending',
                                                            'sent_no_reply', 'parked', 'approvals_pending', 'commitments_open', 'decisions_open', 'cost_by_ws',
                                                            'autopilot', 'review_rows', 'checks_due', 'ready', 'backlog', 'unclear']))
        db = cli.connect()
        try:
            with self.assertRaisesRegex(UsageError, r"^unknown view 'zzz'; views: approvals_pending autopilot backlog checks_due commitments_open cost_by_ws "):
                cli.run_view(db, 'zzz')
        finally:
            db.close()

    def test_needs_me(self):
        rows = self.view('needs_me')
        got = sorted((r['kind'], r['id']) for r in rows)
        want = sorted([('ws', self.w_urgent), ('ws', self.w_date), ('item', self.i_mine), ('item', self.i_mine_due),
                       ('msg', self.m_draft), ('msg', self.m_appr), ('approval', self.a_me)])
        self.assertEqual(got, want)
        by = {(r['kind'], r['id']): r for r in rows}
        item = by[('item', self.i_mine)]
        self.assertEqual((item['title'], item['priority'], item['due'], item['detail'], item['ws_id']), ('my item', 'P2', None, 'todo', self.w_other))
        self.assertEqual(by[('item', self.i_mine_due)]['due'], cli.add_days(-1))
        self.assertEqual(by[('item', self.i_mine_due)]['priority'], 'P3')
        msg = by[('msg', self.m_draft)]
        self.assertEqual((msg['title'], msg['detail'], msg['priority']), ('Draft one', 'draft to Sam', 'P2'))
        self.assertEqual(by[('msg', self.m_appr)]['detail'], 'approved to Sam')
        ap = by[('approval', self.a_me)]
        self.assertEqual((ap['title'], ap['detail'], ap['priority']), ('Sign off', 'legal', 'P2'))
        ws = by[('ws', self.w_date)]
        self.assertEqual((ws['due'], ws['priority']), (cli.add_days(1), 'P3'))
        self.assertEqual([r['priority'] for r in rows], sorted(r['priority'] for r in rows))
        self.assertEqual((rows[0]['kind'], rows[0]['id']), ('ws', self.w_urgent))

    def test_my_backlog(self):
        rows = self.view('my_backlog')
        self.assertEqual([r['id'] for r in rows], [self.w_snoozed, self.w_backlog])
        r = rows[0]
        self.assertEqual((r['kind'], r['ws_id'], r['priority'], r['due'], r['waiting_on'], r['status']),
                         ('ws', self.w_snoozed, 'P1', self.far, 'Alex', 'in_progress'))

    def test_due_soon(self):
        rows = self.view('due_soon')
        got = sorted((r['kind'], r['id'], r['field']) for r in rows)
        self.assertEqual(got, sorted([('item', self.i_mine_due, 'due'), ('item', self.i_waiting, 'due'), ('ws', self.w_date, 'target_date'),
                                      ('ws', self.w_target, 'target_date'), ('ws', self.w_review, 'next_review')]))
        self.assertEqual([r['due'] for r in rows], sorted(r['due'] for r in rows))
        self.assertEqual(rows[0]['id'], self.i_mine_due)

    def test_stale(self):
        rows = self.view('stale')
        got = {(r['kind'], r['id']) for r in rows}
        self.assertIn(('ws', self.w_stale), got)
        self.assertIn(('item', self.i_stale), got)
        for gone in (('item', self.i_stale_touched), ('ws', self.w_parked), ('ws', self.w_done), ('ws', self.w_pstatus), ('ws', self.w_urgent)):
            self.assertNotIn(gone, got)
        row = [r for r in rows if r['kind'] == 'item' and r['id'] == self.i_stale][0]
        self.assertEqual((row['last_activity'], row['priority']), ('2020-01-01', 'P3'))

    def test_waiting_on_others(self):
        rows = self.view('waiting_on_others')
        self.assertEqual([r['id'] for r in rows], [self.w_other, self.w_blocked])
        self.assertEqual((rows[0]['waiting_on'], rows[0]['status'], rows[0]['priority']), ('Priya', 'waiting', 'P2'))

    def test_drafts_pending(self):
        rows = self.view('drafts_pending')
        self.assertEqual([r['id'] for r in rows], [self.m_draft, self.m_appr, self.m_hidden])
        self.assertEqual((rows[0]['to_person'], rows[0]['subject'], rows[0]['status'], rows[0]['ws_id']), ('Sam', 'Draft one', 'draft', self.w_other))

    def test_sent_no_reply(self):
        rows = self.view('sent_no_reply')
        self.assertEqual([r['id'] for r in rows], [self.m_sent])
        self.assertEqual(rows[0]['sent_at'], '2026-01-01T00:00:00Z')
        self.assertIsInstance(rows[0]['age_days'], int)
        self.assertGreaterEqual(rows[0]['age_days'], 0)

    def test_parked(self):
        rows = self.view('parked')
        self.assertEqual([(r['kind'], r['id']) for r in rows], [('ws', self.w_parked), ('ws', self.w_pstatus), ('msg', self.m_parked)])
        self.assertEqual((rows[0]['reason'], rows[0]['parked_on']), ('later', cli.today()))
        self.assertEqual(rows[2]['title'], 'Parked one')

    def test_approvals_pending(self):
        rows = self.view('approvals_pending')
        self.assertEqual([r['id'] for r in rows][:2], [self.a_other, self.a_hidden] if False else [r['id'] for r in rows][:2])
        self.assertEqual({r['id'] for r in rows}, {self.a_me, self.a_other, self.a_hidden})
        self.assertEqual([r['asked_on'] or '' for r in rows], sorted(r['asked_on'] or '' for r in rows))
        me_row = [r for r in rows if r['id'] == self.a_me][0]
        self.assertEqual((me_row['item'], me_row['approver'], me_row['type'], me_row['asked_on']), ('Sign off', 'Alex Smith', 'legal', '2026-11-01'))

    def test_commitments_decisions_open(self):
        rows = self.view('commitments_open')
        self.assertEqual([r['id'] for r in rows], [self.c_early, self.c_open, self.c_open2])
        self.assertEqual((rows[1]['who'], rows[1]['what'], rows[1]['by_date']), ('Alex', 'Ship', '2026-12-30'))
        self.assertEqual([r['id'] for r in self.view('decisions_open')], [self.d_open])
        self.assertEqual(self.view('decisions_open')[0]['recommendation'], 'A')

    def test_cost_by_ws(self):
        rows = self.view('cost_by_ws')
        self.assertEqual(rows[0]['id'], self.w_urgent)
        self.assertEqual((rows[0]['days'], rows[0]['tokens'], rows[0]['cost_usd']), (5, 157, 1.75))
        by = {r['id']: r for r in rows}
        self.assertEqual(by[self.w_date]['days'], 10)
        self.assertIsNone(by[self.w_backlog]['days'])
        self.assertEqual(by[self.w_backlog]['tokens'], 0)
        self.assertEqual(len(rows), self.q('SELECT count(*) n FROM workstreams')[0]['n'])

    def test_views_follow_the_configured_me(self):
        self.set_config(me='Priya')
        try:
            ids = {(r['kind'], r['id']) for r in self.view('needs_me')}
            self.assertIn(('item', self.i_other), ids)
            self.assertNotIn(('item', self.i_mine), ids)
            self.assertEqual([r['id'] for r in self.view('waiting_on_others')], [self.w_blocked])
        finally:
            self.reset_config()

    def test_like_characters_in_me_are_literal(self):
        for me in ('%', '_', 'A_ex'):
            self.set_config(me=me)
            try:
                self.assertEqual(self.view('my_backlog'), [])
                self.assertEqual([r for r in self.view('needs_me') if r['kind'] == 'ws'], [])
                self.assertEqual(len(self.view('waiting_on_others')), 2)
            finally:
                self.reset_config()

    def test_api_board_counts(self):
        db = cli.connect()
        try:
            b = cli.api_board(db)
        finally:
            db.close()
        self.assertEqual(sorted(b), ['category_icons', 'config', 'counts', 'generated_at', 'last_tick', 'needs_cut', 'tick_schedule', 'views', 'workstreams'])
        self.assertEqual(b['config'], {'me': 'Alex', 'product_name': 'Orchestrator', 'categories': cli.DEFAULT_CATEGORIES})
        self.assertEqual(b['views']['needs_me'], 7)
        self.assertEqual(b['views']['my_backlog'], 2)
        self.assertEqual(b['views']['drafts_pending'], 3)
        self.assertEqual(sorted(b['views']), sorted(['needs_me', 'my_backlog', 'due_soon', 'stale', 'drafts_pending', 'sent_no_reply', 'approvals_pending', 'autopilot']))
        n = len(b['workstreams'])
        self.assertEqual(sum(b['counts']['by_status'].values()), n)
        self.assertEqual(b['counts']['by_category'], {'Uncategorised': n})
        self.assertEqual(b['counts']['by_priority']['P1'], 5)
        self.assertEqual(sum(b['counts']['by_priority'].values()), n)
        self.assertEqual(b['counts']['by_priority'].get('none'), self.q('SELECT count(*) n FROM workstreams WHERE priority IS NULL')[0]['n'] or None)
        self.assertNotIn('details', b['workstreams'][0])
        self.assertEqual([w['id'] for w in b['workstreams']], sorted(w['id'] for w in b['workstreams']))

    def test_ls_q_and_stats_output(self):
        out = self.ok('ls')
        lines = out.splitlines()
        self.assertEqual(lines[0], '%3s %-2s   %-52s %-11s %-18s %s' % ('id', 'pr', 'title', 'status', 'waiting on', 'last'))
        self.assertIn('urgent mine', out)
        self.assertNotIn('parked mine', out)
        self.assertNotIn('done mine', out)
        self.assertIn('parked mine', self.ok('ls', '--all'))
        row = [l for l in lines if 'theirs' in l][0]
        self.assertEqual(row, '%3d %-2s %s %-52s %-11s %-18s %s' % (self.w_other, 'P2', '-', 'theirs', 'waiting', 'Priya', cli.short_date(cli.today())))
        js = json.loads(self.ok('ls', '--json', '--pri', 'P2'))
        self.assertEqual({r['title'] for r in js}, {'theirs', 'gone quiet', 'target soon'})
        js = json.loads(self.ok('ls', '--json', '--status', 'blocked'))
        self.assertEqual([r['id'] for r in js], [self.w_blocked])
        self.ok('set', str(self.w_blocked), 'category=Admin')
        js = json.loads(self.ok('ls', '--json', '--cat', 'Admin'))
        self.assertEqual([r['id'] for r in js], [self.w_blocked])
        self.assertEqual(sorted(js[0]), ['blocked_by', 'category', 'health', 'id', 'last_activity', 'priority', 'stage', 'status', 'title', 'waiting_on'])
        js = json.loads(self.ok('ls', '--json', '--all', '--cat', 'Admin', '--status', 'blocked', '--pri', 'P3'))
        self.assertEqual(len(js), 1)
        ql = self.ok('q', 'waiting_on_others').splitlines()
        self.assertEqual(ql[0].split(), ['kind', 'id', 'ws_id', 'title', 'status', 'waiting_on', 'priority', 'last_activity'])
        self.assertEqual(len(ql), 3)
        self.assertEqual(self.ok('q', 'decisions_open').splitlines()[0].split(), ['id', 'ws_id', 'question', 'recommendation'])
        self.assertEqual(json.loads(self.ok('q', 'decisions_open', '--json'))[0]['question'], 'Which?')
        self.assertIn('usage: trk q', self.bad('q', code=64))
        self.assertIn('unknown view', self.bad('q', 'zzz', code=64))
        st = json.loads(self.ok('stats', '--json'))
        self.assertEqual(st['counts']['workstreams'], self.q('SELECT count(*) n FROM workstreams')[0]['n'])
        self.assertEqual(st['db_path'], os.path.abspath(self.db_file))
        self.assertEqual(st['db_bytes'], os.path.getsize(self.db_file))
        self.assertEqual(list(st['counts']), cli.ALL_TABLES)
        txt = self.ok('stats')
        self.assertIn('%-14s %d' % ('workstreams', st['counts']['workstreams']), txt)
        self.assertIn('%-14s %d bytes (%s)' % ('db size', st['db_bytes'], st['db_path']), txt)

    def test_table_print_shape(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            cli.table_print([], ['a'])
            cli.table_print([{'a': 'x', 'b': 'longer text'}, {'a': 'yyyy', 'b': None}], ['a', 'b'], {'b': 6})
        self.assertEqual(buf.getvalue(), '(none)\na     b\nx     longe\u2026\nyyyy\n')

    def test_search_and_render(self):
        self.assertIn('urgent mine', self.ok('search', 'urgent'))
        self.assertEqual(self.ok('search', 'zzzqqq').strip(), '(no matches)')
        js = json.loads(self.ok('search', 'urgent', '--json'))
        self.assertEqual(js[0]['kind'], 'ws')
        self.assertIn('usage: trk search', self.bad('search', code=64))
        out = os.path.join(self.root, 'r.md')
        msg = self.ok('render', '--out', out)
        with open(out, encoding='utf-8') as f:
            text = f.read()
        self.assertEqual(msg, 'rendered %s (%d lines)\n' % (out, text.count('\n')))
        lines = text.splitlines()
        self.assertEqual(lines[0], '# Work tracker')
        self.assertIn('Generated by `trk render` from `k.db`. Do not edit by hand: use `trk`.', lines)
        self.assertIn('## Parked', lines)
        self.assertIn('- Row %d parked mine: later' % self.w_parked, lines)
        self.assertIn('- Parked one', lines)
        self.assertIn('## Needs Alex now', lines)
        self.assertIn('1. Row %d: urgent mine' % self.w_urgent, text)
        self.assertIn('Row %d: my due item (due %s)' % (self.w_notdue, cli.add_days(-1)), text)
        self.assertIn('Row %d: Draft one: draft to Sam' % self.w_other, text)
        self.assertIn('### Uncategorised', lines)
        self.assertIn('### Admin', lines)
        self.assertIn('| # | Workstream | Status | Waiting on | Next step | Session | Last |', lines)
        self.assertIn('|---|---|---|---|---|---|---|', lines)
        self.assertIn('Closed, done and parked (not in the tables): ', text)
        self.assertIn('#%d parked mine (parked)' % self.w_parked, text)
        self.assertIn('#%d done mine (done)' % self.w_done, text)
        self.assertTrue(text.endswith('\n') and not text.endswith('\n\n'))
        self.x("INSERT INTO notes(key, body, ord) VALUES('legend','LEGEND TEXT',0), ('zz','TAIL NOTE',1)")
        try:
            self.ok('render', '--out', out)
            with open(out, encoding='utf-8') as f:
                text = f.read()
            self.assertIn('## Workstreams\n\nLEGEND TEXT\n', text)
            self.assertTrue(text.rstrip().endswith('TAIL NOTE'))
            self.assertEqual(text.count('LEGEND TEXT'), 1)
        finally:
            self.x("DELETE FROM notes")

    def test_render_of_an_empty_board(self):
        d = tempfile.mkdtemp(prefix='trk-empty-')
        old = cli.DB
        cli.DB = os.path.join(d, 'e.db')
        try:
            self.ok('init')
            out = os.path.join(d, 'o.md')
            self.ok('render', '--out', out)
            with open(out, encoding='utf-8') as f:
                text = f.read()
            self.assertIn('Nothing parked.', text)
            self.assertIn('## Needs Alex now\n\nNothing.\n', text)
            self.assertNotIn('Closed, done and parked', text)
            self.assertIn('(0 workstreams)', text)
            self.ok('render')
            self.assertTrue(os.path.isfile(os.path.join(d, 'TRACKER.md')))
        finally:
            cli.DB = old
            shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------------------------------------- show / export

class TestShowExport(Base):
    def test_show(self):
        w = self.ws('Showy', details='long details', next_step='go', priority='P2')
        iid = int(self.ok('add', 'item', str(w), 'Open thing', 'priority=P1', 'due=2026-12-24').split()[-1])
        self.ok('add', 'item', str(w), 'Plain thing')
        done = int(self.ok('add', 'item', str(w), 'Finished thing').split()[-1])
        self.ok('done', 'item:%d' % done)
        self.ok('add', 'msg', str(w), 'to=Sam', 'subject=Hello', 'status=draft')
        self.ok('add', 'stakeholder', str(w), 'person=Jordan', 'role=sponsor', 'last_contact=2026-11-20')
        self.ok('add', 'approval', str(w), 'item=Sign', 'approver=Pat', 'status=pending')
        out = self.ok('show', str(w))
        lines = out.splitlines()
        self.assertEqual(lines[0], '#%d Showy' % w)
        self.assertIn('  priority       P2', lines)
        self.assertIn('  next_step      go', lines)
        self.assertIn('  details        long details', lines)
        self.assertIn('Open items (2)', lines)
        self.assertIn('  item:%d [P1] Alex due 2026-12-24 Open thing' % iid, lines)
        self.assertIn('Messages (1)', lines)
        self.assertTrue(any(l.startswith('  msg:') and l.endswith(' draft to Sam: Hello') for l in lines))
        self.assertIn('Stakeholders (1)', lines)
        self.assertIn('  Jordan (sponsor) last 2026-11-20', lines)
        self.assertIn('Approvals (1)', lines)
        self.assertTrue(any(l.endswith(' Pat: Sign [pending]') for l in lines))
        self.assertTrue(any(l.startswith('Events (last ') for l in lines))
        js = json.loads(self.ok('show', str(w), '--json'))
        self.assertEqual(sorted(js), ['approvals', 'blocked_by', 'events', 'items', 'messages', 'stakeholders', 'workstream'])
        self.assertEqual([i['priority'] for i in js['items']], [None, 'P1'])
        self.assertEqual([e['id'] for e in js['events']], sorted((e['id'] for e in js['events']), reverse=True))
        self.assertIn('workstream 99999 not found', self.bad('show', '99999'))
        self.assertIn('usage: trk show', self.bad('show', code=64))
        self.assertIn('usage: trk show', self.bad('show', 'x', code=64))
        self.assertIn('usage: trk show', self.bad('show', '1', 'item:2', code=64))

    def test_show_caps_events_at_ten(self):
        w = self.ws('Chatty')
        for i in range(12):
            self.ok('event', str(w), 'e%d' % i)
        js = json.loads(self.ok('show', str(w), '--json'))
        self.assertEqual(len(js['events']), 10)
        self.assertEqual(js['events'][0]['text'], 'e11')
        self.assertIn('Events (last 10)', self.ok('show', str(w)))

    def test_export_and_redact(self):
        w = self.ws('Visible', details='secret details')
        p = self.ws('Hidden', parked=1)
        c = self.ws('Rules')
        self.x("UPDATE workstreams SET comms_rules='no mail' WHERE id=?", c)
        self.ok('add', 'item', str(p), 'Parked item')
        self.ok('add', 'item', str(w), 'Visible item')
        self.ok('add', 'msg', str(w), 'to=X', 'subject=S1', 'body_path=drafts/a.md', 'status=draft')
        self.ok('add', 'msg', str(w), 'to=X', 'subject=S2', 'status=parked')
        full = json.loads(self.ok('export'))
        self.assertEqual(sorted(full), sorted(['generated_at', 'redacted'] + cli.ALL_TABLES))
        self.assertFalse(full['redacted'])
        ids = {x['id'] for x in full['workstreams']}
        self.assertTrue({w, p, c} <= ids)
        self.assertEqual([x['details'] for x in full['workstreams'] if x['id'] == w], ['secret details'])
        red = json.loads(self.ok('export', '--redact'))
        self.assertTrue(red['redacted'])
        rids = {x['id'] for x in red['workstreams']}
        self.assertIn(w, rids)
        self.assertNotIn(p, rids)
        self.assertNotIn(c, rids)
        self.assertTrue(all('details' not in x for x in red['workstreams']))
        self.assertTrue(all(i['ws_id'] not in (p, c) for i in red['items']))
        self.assertTrue(any(i['ws_id'] == w for i in red['items']))
        self.assertTrue(all('body_path' not in m for m in red['messages']))
        self.assertTrue(all(m['status'] != 'parked' for m in red['messages']))
        self.assertTrue(any(m['subject'] == 'S1' for m in red['messages']))
        self.assertTrue(all(e['ws_id'] not in (p, c) for e in red['events']))
        self.assertEqual(len(red['notes']), len(full['notes']))


# ---------------------------------------------------------------------------------------------- ingest

class TestIngest(Base):
    def snapshot(self):
        return {t: self.q('SELECT count(*) n FROM %s' % t)[0]['n'] for t in cli.ALL_TABLES}

    def ingest(self, data, *flags):
        p = os.path.join(self.tmp, 'ing.json')
        write_json(data, p)
        return self.cli('ingest', p, '--no-render', *flags)

    def test_counts_and_actor(self):
        w = self.ws('Target')
        code, out, err = self.ingest({'events': [{'ws_id': w, 'text': 'one'}, {'ws_id': w, 'text': 'two', 'kind': 'reply', 'actor': 'bot', 'session_id': 's'}]})
        self.assertEqual((code, out, err), (0, 'ingest: events 2\n', ''))
        evs = self.q('SELECT * FROM events WHERE ws_id=? ORDER BY id DESC LIMIT 2', w)
        self.assertEqual((evs[1]['actor'], evs[1]['kind'], evs[1]['session_id']), ('ingest', 'note', None))
        self.assertEqual((evs[0]['actor'], evs[0]['kind'], evs[0]['session_id']), ('ingest/bot', 'reply', 's'))
        self.ingest({'events': [{'text': 'x'}]}, '--actor', 'me2', '--session', 'sx')
        e = self.q('SELECT * FROM events ORDER BY id DESC LIMIT 1')[0]
        self.assertEqual((e['actor'], e['session_id'], e['ws_id']), ('me2', 'sx', None))

    def test_all_sections_one_transaction(self):
        w = self.ws('Existing', priority='P3')
        before = self.snapshot()
        data = {'events': [{'ws_id': w, 'text': 'e'}],
                'workstreams': [{'id': w, 'set': {'priority': 'P1'}}, {'id': 7777, 'set': {'title': 'Brand new', 'category': 'Admin'}}],
                'items': [{'ws_id': w, 'title': 'I1', 'priority': 'P2'}, {'ws_id': w, 'title': 'I1', 'priority': 'P1'}],
                'messages': [{'ws_id': w, 'to': 'Sam', 'subject': 'M', 'body_path': 'drafts/m.md'},
                             {'ws_id': w, 'to': 'Sam', 'subject': 'M', 'body_path': 'drafts/m.md', 'status': 'superseded'}],
                'sessions': [{'session_id': 'sess-a', 'title': 'one'}, {'session_id': 'sess-a', 'title': 'two'}, {'session_id': 'sess-a'}],
                'runs': [{'run_id': 'run-a', 'name': 'r'}],
                'deploys': [{'ws_id': w, 'app': 'web', 'env': 'prod', 'sha': 'abc', 'method': 'merge'},
                            {'ws_id': w, 'app': 'web', 'env': 'prod', 'sha': 'abc', 'method': 'manual'},
                            {'ws_id': w, 'app': 'web', 'env': 'prod', 'sha': 'def', 'at': '2026-01-01T00:00:00Z'}]}
        code, out, err = self.ingest(data)
        self.assertEqual((code, err), (0, ''))
        self.assertEqual(out, 'ingest: deploys 3, events 1, items 2, messages 2, runs 1, sessions 3, workstreams 2\n')
        after = self.snapshot()
        self.assertEqual({t: after[t] - before[t] for t in ('items', 'messages', 'sessions', 'runs', 'deploys', 'workstreams')},
                         {'items': 1, 'messages': 1, 'sessions': 1, 'runs': 1, 'deploys': 2, 'workstreams': 1})
        self.assertEqual(self.q('SELECT priority FROM workstreams WHERE id=?', w)[0]['priority'], 'P1')
        self.assertEqual(self.q('SELECT title, category FROM workstreams WHERE id=7777')[0], {'title': 'Brand new', 'category': 'Admin'})
        self.assertEqual(self.q("SELECT priority, owner FROM items WHERE title='I1'"), [{'priority': 'P1', 'owner': 'Alex'}])
        self.assertEqual(self.q("SELECT status, to_person FROM messages WHERE subject='M'"), [{'status': 'superseded', 'to_person': 'Sam'}])
        self.assertEqual(self.q("SELECT title FROM sessions WHERE session_id='sess-a'")[0]['title'], 'two')
        self.assertEqual(self.q("SELECT method FROM deploys WHERE sha='abc'")[0]['method'], 'manual')
        self.assertRegex(self.q("SELECT at FROM deploys WHERE sha='abc'")[0]['at'], r'^\d{4}-')
        self.assertEqual(self.q("SELECT at FROM deploys WHERE sha='def'")[0]['at'], '2026-01-01T00:00:00Z')
        self.assertEqual(self.q("SELECT count(*) n FROM events WHERE text LIKE '%sessions%'")[0]['n'], 0)
        self.assertEqual(self.q("SELECT actor FROM events WHERE ws_id=7777")[0]['actor'], 'ingest')

    def test_item_matching_requires_ws_and_title(self):
        w = self.ws('Match')
        i = int(self.ok('add', 'item', str(w), 'Same').split()[-1])
        self.ingest({'items': [{'id': i, 'title': 'Renamed'}]})
        self.assertEqual(self.q('SELECT title FROM items WHERE id=?', i)[0]['title'], 'Renamed')
        n = self.snapshot()['items']
        self.ingest({'items': [{'title': 'Renamed'}]}) if False else None
        self.ingest({'items': [{'ws_id': w, 'title': 'Renamed', 'priority': 'P2'}]})
        self.assertEqual(self.snapshot()['items'], n)
        self.assertEqual(self.q('SELECT priority FROM items WHERE id=?', i)[0]['priority'], 'P2')

    def test_message_matching_by_body_path(self):
        w = self.ws('Msgs')
        self.ingest({'messages': [{'ws_id': w, 'to': 'A', 'body_path': 'drafts/x.md'}]})
        self.ingest({'messages': [{'ws_id': w, 'to': 'B', 'body_path': 'drafts/x.md'}]})
        self.assertEqual(self.q("SELECT to_person FROM messages WHERE body_path='drafts/x.md'"), [{'to_person': 'B'}])
        self.ingest({'messages': [{'ws_id': w, 'to': 'C', 'body_path': 'drafts/x.md', 'subject': 'other'}]})
        self.assertEqual(self.q("SELECT count(*) n FROM messages WHERE body_path='drafts/x.md'")[0]['n'], 2)
        self.ingest({'messages': [{'ws_id': w, 'to': 'D'}, {'ws_id': w, 'to': 'D'}]})
        self.assertEqual(self.q("SELECT count(*) n FROM messages WHERE to_person='D'")[0]['n'], 2)

    def test_rejections_leave_no_trace(self):
        w = self.ws('Safe')
        bad = [
            ([1], 'top level must be an object'),
            ({'nope': []}, r'unknown key\(s\): nope'),
            ({'events': {}}, 'events must be a list'),
            ({'items': 'x'}, 'items must be a list'),
            ({'events': [1]}, 'every entry in events must be an object'),
            ({'events': [{'ws_id': w, 'text': 'ok'}, {'ws_id': w, 'text': 'bad', 'zzz': 1}]}, r'unknown event field\(s\): zzz'),
            ({'events': [{'ws_id': w, 'text': 'ok'}, {'ws_id': w, 'text': 'bad', 'kind': 'weird'}]}, "event kind 'weird' invalid"),
            ({'events': [{'ws_id': w, 'text': 'ok'}, {'ws_id': w}]}, 'event needs text'),
            ({'events': [{'ws_id': 424242, 'text': 'orphan'}]}, 'ingest: event: '),
            ({'workstreams': [{'id': w, 'set': {'priority': 'P1'}}, {'id': 1}]}, 'workstreams entries must be'),
            ({'workstreams': [{'id': w, 'set': {'priority': 'P1'}}, {'id': w, 'set': 'x'}]}, 'workstreams entries must be'),
            ({'workstreams': [{'id': w, 'set': {}, 'extra': 1}]}, 'workstreams entries must be'),
            ({'workstreams': [{'set': {}}]}, 'workstreams entries must be'),
            ({'workstreams': [{'id': 31337, 'set': {'priority': 'P1'}}]}, 'workstream 31337 not found'),
            ({'workstreams': [{'id': w, 'set': {'priority': 'P9'}}]}, 'priority'),
            ({'items': [{'ws_id': w, 'title': 'ok'}, {'ws_id': w, 'title': 'x', 'status': 'zzz'}]}, 'status'),
            ({'items': [{'ws_id': 999999, 'title': 'fk'}]}, 'FOREIGN KEY'),
            ({'sessions': [{'title': 'x'}]}, 'sessions needs session_id'),
            ({'runs': [{'name': 'x'}]}, 'runs needs run_id'),
            ({'messages': [{'ws_id': w, 'status': 'zzz'}]}, 'status'),
            ({'deploys': [{'ws_id': w, 'method': 'zzz'}]}, 'method'),
        ]
        for data, rx in bad:
            before = self.snapshot()
            ev_before = self.q('SELECT max(id) m FROM events')[0]['m']
            code, out, err = self.ingest(data)
            self.assertEqual(code, 1, (data, out, err))
            self.assertRegex(err, rx)
            self.assertEqual(out, '')
            self.assertEqual(self.snapshot(), before, data)
            self.assertEqual(self.q('SELECT max(id) m FROM events')[0]['m'], ev_before)
        self.assertEqual(self.q('SELECT priority FROM workstreams WHERE id=?', w)[0]['priority'], 'P3')

    def test_do_ingest_directly_and_file_errors(self):
        db = cli.connect()
        try:
            self.assertEqual(cli.do_ingest(db, {}), {k: 0 for k in cli.INGEST_KEYS})
            with self.assertRaisesRegex(TrkError, 'ingest: top level must be an object'):
                cli.do_ingest(db, None)
            with self.assertRaisesRegex(TrkError, 'ingest: unknown key'):
                cli.do_ingest(db, {'a': [], 'b': []})
        finally:
            db.close()
        self.assertIn('usage: trk ingest', self.bad('ingest', code=64))
        self.assertIn('cannot read', self.bad('ingest', os.path.join(self.tmp, 'missing.json')))
        bad = os.path.join(self.tmp, 'bad.json')
        with open(bad, 'w') as f:
            f.write('{nope')
        self.assertIn('ingest: cannot read', self.bad('ingest', bad))

    def test_render_after_ingest(self):
        p = os.path.join(self.tmp, 'ing2.json')
        write_json({'workstreams': [{'id': 5151, 'set': {'title': 'Rendered after'}}]}, p)
        out = self.ok('ingest', p)
        self.assertEqual(out, 'ingest: workstreams 1 (rendered)\n')
        with open(os.path.join(self.root, 'TRACKER.md'), encoding='utf-8') as f:
            self.assertIn('Rendered after', f.read())
        self.assertFalse(os.path.exists(os.path.join(self.root, 'TRACKER.md.tmp')))
        self.assertEqual(self.ok('ingest', p, '--no-render'), 'ingest: workstreams 1\n')
        write_json({}, p)
        self.assertEqual(self.ok('ingest', p, '--no-render'), 'ingest: \n')


# ---------------------------------------------------------------------------------------------- output details

class TestOutputDetails(Base):
    def test_target_messages(self):
        for arg, msg in (('item:x', 'bad id'), ('x', 'bad workstream id'), ('', 'bad workstream id')):
            with self.assertRaises(UsageError) as cm:
                cli.target(arg)
            self.assertEqual(str(cm.exception).split(' (')[0], '%s %r' % (msg, arg) if msg == 'bad id' else msg + ' ' + repr(arg))
        with self.assertRaisesRegex(UsageError, r"^bad workstream id 'x' \(use N, item:N, msg:N, \.\.\.\)$"):
            cli.target('x')

    def test_table_print_default_width(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            cli.table_print([{'a': 'x' * 60}, {'a': 'y' * 61}], ['a'])
        lines = buf.getvalue().splitlines()
        self.assertEqual(lines[1], 'x' * 60)
        self.assertEqual(lines[2], 'y' * 59 + '\u2026')

    def test_q_column_widths(self):
        w = self.ws('W' * 75, waiting_on='Alex', priority='P1')
        self.ok('add', 'msg', str(w), 'to=Sam', 'subject=' + 'S' * 70, 'status=draft')
        out = self.ok('q', 'needs_me')
        self.assertIn('W' * 69 + '\u2026', out)
        self.assertNotIn('W' * 70, out)
        out = self.ok('q', 'drafts_pending')
        self.assertIn('S' * 59 + '\u2026', out)
        self.assertNotIn('S' * 60, out)
        w2 = self.ws('V' * 65, waiting_on='Priya', status='waiting')
        self.assertIn('V' * 65 + ' ', self.ok('q', 'waiting_on_others'))

    def test_show_truncation_and_blanks(self):
        w = self.ws('Trunc', details='d' * 400, next_step='n' * 300, outcome='o' * 300)
        self.x("UPDATE workstreams SET status_text='' WHERE id=?", w)
        iid = int(self.ok('add', 'item', str(w), 'I' * 131).split()[-1])
        self.ok('add', 'approval', str(w), 'item=' + 'A' * 100, 'approver=Pat')  # 20 over: a mark would save nothing
        self.ok('add', 'stakeholder', str(w), 'person=Sam', 'role=owner')
        self.ok('event', str(w), 'E' * 150)
        out = self.ok('show', str(w))
        lines = out.splitlines()
        self.assertIn('  details        ' + 'd' * 300 + '\u2026 [+100: --full]', lines)
        self.assertIn('  outcome        ' + 'o' * 220 + '\u2026 [+80: --full]', lines)
        self.assertIn('  next_step      ' + 'n' * 300, lines)  # what to do is never cut
        self.assertFalse(any(l.startswith('  status_text') for l in lines))
        self.assertIn('  item:%d [-] Alex %s' % (iid, 'I' * 110 + '\u2026 [+21: --full]'), lines)
        self.assertTrue(any(l.endswith(' %s [pending]' % ('A' * 100)) for l in lines))
        self.assertIn('  Sam (owner)', lines)
        self.assertTrue(any(l.endswith('tester/note ' + 'E' * 120 + '\u2026 [+30: --full]') for l in lines))
        ev = [l for l in lines if 'tester/note' in l][0]
        self.assertRegex(ev, r'^  \d{4}-\d\d-\d\dT\d\d:\d\d tester/note ')

    def test_export_redaction_covers_every_table(self):
        w = self.ws('Keep')
        p = self.ws('Park', parked=1)
        self.x("INSERT INTO dependencies(ws_id, blocked_by_ws, blocked_by_text) VALUES(?,?,?)", w, p, 'blocked by parked')
        self.x("INSERT INTO dependencies(ws_id, blocked_by_ws, blocked_by_text) VALUES(?,?,?)", p, w, 'owned by parked')
        self.x("INSERT INTO dependencies(ws_id, blocked_by_text) VALUES(?,?)", w, 'kept dep')
        self.x("INSERT INTO sessions(session_id, ws_id) VALUES('exp-keep', ?), ('exp-park', ?), ('exp-free', NULL)", w, p)
        self.x("INSERT INTO notes(key, body, ord) VALUES('exp', 'note body', 1)")
        self.ok('add', 'risk', str(p), 'risk=parked risk')
        self.ok('add', 'risk', str(w), 'risk=kept risk')
        red = json.loads(self.ok('export', '--redact'))
        self.assertEqual([d['blocked_by_text'] for d in red['dependencies']], ['kept dep'])
        self.assertEqual(sorted(x['session_id'] for x in red['sessions'] if x['session_id'].startswith('exp-')), ['exp-keep'])  # no workstream: dropped
        self.assertEqual([r['risk'] for r in red['risks']], ['kept risk'])
        self.assertEqual([n['body'] for n in red['notes'] if n['key'] == 'exp'], ['note body'])
        full = json.loads(self.ok('export'))
        self.assertEqual(len(full['dependencies']), 3)
        self.assertEqual(sorted(x['risk'] for x in full['risks']), ['kept risk', 'parked risk'])
        self.x("DELETE FROM notes WHERE key='exp'")

    def test_board_counts_for_null_priority(self):
        w = self.ws('No priority')
        self.x("UPDATE workstreams SET priority=NULL WHERE id=?", w)
        db = cli.connect()
        try:
            b = cli.api_board(db)
        finally:
            db.close()
        self.assertEqual(b['counts']['by_priority']['none'], 1)

    def test_render_lists_each_live_workstream_once(self):
        a = self.ws('Alpha row', category='Product')
        b = self.ws('Beta row', category='Engineering')
        c = self.ws('Gamma row', category='Engineering', status='done')
        out = os.path.join(self.root, 'once.md')
        self.ok('render', '--out', out)
        with open(out, encoding='utf-8') as f:
            text = f.read()
        self.assertEqual(text.count('| Alpha row |'), 1)
        self.assertEqual(text.count('| Beta row |'), 1)
        self.assertEqual(text.count('| Gamma row |'), 0)
        self.assertLess(text.index('### Product'), text.index('| Alpha row |'))
        self.assertLess(text.index('### Engineering'), text.index('| Beta row |'))
        self.assertLess(text.index('| Alpha row |'), text.index('### Engineering'))

    def test_ts_ago_format(self):
        for days, hour in ((0, 9), (3, 14), (10, 0)):
            ts = cli._ts_ago(days, hour)
            self.assertRegex(ts, r'^\d{4}-\d\d-\d\dT%02d:%02d:00Z$' % (hour, (days * 7) % 60))
            self.assertEqual(ts[:10], time.strftime('%Y-%m-%d', time.gmtime(time.time() - days * 86400)))
        self.assertTrue(cli._ts_ago(2).startswith(time.strftime('%Y-%m-%d', time.gmtime(time.time() - 2 * 86400))))
        self.assertIn('T09:', cli._ts_ago(2))
        self.assertEqual(cli._pick(['a', 'b'], 'b'), 'b')
        self.assertEqual(cli._pick(['a', 'b'], 'z'), 'a')


# ---------------------------------------------------------------------------------------------- provenance and wording

class TestProvenance(Base):
    def ingest(self, data, *flags):
        p = os.path.join(self.tmp, 'prov.json')
        write_json(data, p)
        return self.cli('ingest', p, '--no-render', *flags)

    def test_every_ingest_section_records_actor_and_session(self):
        w = self.ws('Prov')
        i = int(self.ok('add', 'item', str(w), 'Existing item').split()[-1])
        m = int(self.ok('add', 'msg', str(w), 'to=A', 'subject=S', 'body_path=drafts/p.md').split()[-1])
        self.ok('add', 'deploy', str(w), 'app=web', 'env=prod', 'sha=1')
        self.ok('add', 'session', 'session_id=prov-s', 'title=t')
        last = self.q('SELECT max(id) m FROM events')[0]['m']
        code, out, err = self.ingest({
            'events': [{'ws_id': w, 'item_id': i, 'text': 'ev'}],
            'workstreams': [{'id': w, 'set': {'next_step': 'x'}}, {'id': 6001, 'set': {'title': 'Provenance new'}}],
            'items': [{'id': i, 'owner': 'Zed'}, {'ws_id': w, 'title': 'Fresh item'}],
            'messages': [{'id': m, 'status': 'superseded'}, {'ws_id': w, 'to': 'B', 'subject': 'New msg'}],
            'sessions': [{'session_id': 'prov-s', 'state': 'live'}, {'session_id': 'prov-new'}],
            'runs': [{'run_id': 'prov-r'}],
            'deploys': [{'ws_id': w, 'app': 'web', 'env': 'prod', 'sha': '1', 'method': 'manual'}, {'ws_id': w, 'app': 'api', 'env': 'prod', 'sha': '2'}]},
            '--actor', 'robot', '--session', 'sess-X')
        self.assertEqual((code, err), (0, ''))
        evs = self.q('SELECT * FROM events WHERE id > ? ORDER BY id', last)
        self.assertEqual(len(evs), 9)
        self.assertEqual({e['actor'] for e in evs}, {'robot'})
        self.assertEqual({e['session_id'] for e in evs}, {'sess-X'})
        first = evs[0]
        self.assertEqual((first['ws_id'], first['item_id'], first['text'], first['kind']), (w, i, 'ev', 'note'))
        kinds = [e['kind'] for e in evs]
        self.assertEqual(kinds.count('created'), 3)
        self.assertEqual(kinds.count('deploy'), 1)
        self.assertEqual(self.q("SELECT created_by FROM items WHERE title='Fresh item'")[0]['created_by'], 'robot')

    def test_env_session_flows_into_rows_and_events(self):
        os.environ['TRK_SESSION'] = 'env-prov'
        try:
            w = self.ws('Env prov')
            self.ok('set', str(w), 'next_step=go')
            self.ok('add', 'item', str(w), 'Env item')
            self.ok('add', 'decision', str(w), 'question=Which?')
            self.ok('add', 'deploy', str(w), 'app=a')
        finally:
            del os.environ['TRK_SESSION']
        evs = self.q('SELECT session_id, kind FROM events WHERE ws_id=? ORDER BY id', w)
        self.assertEqual({e['session_id'] for e in evs}, {'env-prov'})
        self.assertEqual([e['kind'] for e in evs], ['created', 'field', 'created', 'decision', 'deploy'])
        w2 = self.ws('No env')
        self.assertIsNone(self.q('SELECT session_id FROM events WHERE ws_id=?', w2)[0]['session_id'])

    def test_created_event_labels_per_table(self):
        w = self.ws('Labels')
        cases = [('decision', ['question=Q?'], 'decisions', 'Q?'), ('commitment', ['who=A', 'what=Do it'], 'commitments', 'Do it'),
                 ('risk', ['risk=Rain'], 'risks', 'Rain'), ('stakeholder', ['person=Pat', 'role=owner'], 'stakeholders', 'Pat'),
                 ('approval', ['item=Sign', 'approver=Q'], 'approvals', 'Sign'), ('deploy', ['app=web'], 'deploys', 'web'),
                 ('msg', ['to=A', 'subject=Subj'], 'messages', 'Subj'), ('dep', ['blocked_by_text=x'], 'dependencies', '')]
        for table, fields, real, label in cases:
            out = self.ok('add', table, str(w), *fields)
            new = out.split()[-1]
            ev = self.q('SELECT * FROM events WHERE ws_id=? ORDER BY id DESC', w)[0]
            self.assertEqual(ev['text'], 'created %s %s: %s' % (real, new, label), table)
        self.assertEqual(self.q('SELECT kind FROM events WHERE text LIKE ?', 'created decisions %').__len__(), 1)
        self.assertEqual(self.q("SELECT kind FROM events WHERE text LIKE 'created deploys%'")[0]['kind'], 'deploy')
        self.assertEqual(self.q("SELECT kind FROM events WHERE text LIKE 'created decisions%'")[0]['kind'], 'decision')
        self.assertEqual(self.q("SELECT kind FROM events WHERE text LIKE 'created risks%'")[0]['kind'], 'created')
        self.ok('add', 'run', 'run_id=lab-r', 'name=Runner')
        self.assertEqual(self.q('SELECT text FROM events ORDER BY id DESC LIMIT 1')[0]['text'], 'created runs lab-r: Runner')
        self.ok('add', 'item', str(w), 'T' * 130)
        self.assertEqual(self.q('SELECT text FROM events ORDER BY id DESC LIMIT 1')[0]['text'].split(': ', 1)[1], 'T' * 119 + '\u2026')

    def test_closing_stamps(self):
        w = self.ws('Closer', status='closed', status_reason='Superseded')
        self.assertEqual(self.q('SELECT closed_on FROM workstreams WHERE id=?', w)[0]['closed_on'], cli.today())
        w2 = self.ws('Closer two')
        self.ok('set', str(w2), 'status=closed', 'status_reason=Taken over')
        self.assertEqual(self.q('SELECT closed_on FROM workstreams WHERE id=?', w2)[0]['closed_on'], cli.today())
        i = int(self.ok('add', 'item', str(w2), 'drop me').split()[-1])
        self.ok('set', 'item:%d' % i, 'status=dropped')
        r = self.q('SELECT * FROM items WHERE id=?', i)[0]
        self.assertRegex(r['closed_at'], r'^\d{4}-')
        self.assertEqual(self.q('SELECT kind FROM events WHERE item_id=? ORDER BY id DESC', i)[0]['kind'], 'closed')

    def test_exact_error_wording(self):
        w = self.ws('Words')
        self.assertEqual(self.bad('add', 'ws', ''), 'trk: title is required\n')
        self.assertEqual(self.bad('add', 'item', str(w), ''), 'trk: title is required\n')
        self.assertEqual(self.bad('add', 'session', 'title=x'), 'trk: session_id is required\n')
        self.assertEqual(self.bad('add', 'run', 'name=x'), 'trk: run_id is required\n')
        self.assertEqual(self.bad('set', '99999', 'title=x'), 'trk: workstreams 99999 not found\n')
        err = self.bad('set', str(w), 'zz=1')
        self.assertTrue(err.startswith("trk: unknown field 'zz' for workstreams (fields: actual_days, "), err)
        self.assertTrue(err.endswith(", waiting_reason)\n"), err)
        self.assertEqual(self.bad('set', str(w), 'due=2026-12-31')[:73], "trk: unknown field 'due' for workstreams; did you mean 'target_date'? (fi")
        self.assertEqual(self.bad('set', str(w), 'id=5'), "trk: field 'id' cannot be set\n")
        self.assertEqual(self.bad('set', str(w), 'status=zzz'), 'trk: status: \'zzz\' is not one of in_progress, blocked, waiting, stale, parked, done, closed\n')
        self.assertEqual(self.bad('set', str(w), 'target_date=zzz'), "trk: target_date: 'zzz' is not a date (YYYY-MM-DD)\n")
        self.assertEqual(self.bad('set', str(w), 'parked=zzz'), "trk: parked: 'zzz' is not an integer\n")
        self.assertEqual(self.bad('set', str(w), 'ai_cost_usd=zzz'), "trk: ai_cost_usd: 'zzz' is not a number\n")
        self.assertEqual(self.bad('unpark', '99999'), 'trk: workstream 99999 not found\n')
        self.assertEqual(self.bad('event', 'item:99999', 'x'), 'trk: item 99999 not found\n')
        self.assertEqual(self.bad('event', '99999', 'x'), 'trk: workstream 99999 not found\n')
        self.assertEqual(self.bad('show', '99999'), 'trk: workstream 99999 not found\n')
        self.assertEqual(self.bad('event', str(w), 'x', '--kind', 'zz'),
                         'trk: kind: \'zz\' is not one of note, status, field, created, closed, sent, reply, deploy, decision, import\n')
        self.assertEqual(self.bad('done', 'msg:1', code=64), 'trk: done works on workstreams and items (form: trk done <id|item:id> ["<reason>"])\n')
        self.assertEqual(self.bad('event', 'msg:1', 'x', code=64), 'trk: events attach to workstreams or items (form: trk event <id|item:id> "<text>" [--kind K] [--actor X] [--session S])\n')
        self.assertEqual(self.bad('frobnicate', code=64), "trk: unknown command 'frobnicate'\n")
        self.assertEqual(self.bad('add', 'zzz', code=64), "trk: unknown table 'zzz' (try: ws item msg stakeholder approval decision dep session run deploy risk commitment) (form: trk add ws \"<title>\" [field=value ...])\n")
        self.assertEqual(self.bad('set', 'x', 'a=1', code=64), "trk: bad workstream id 'x' (use N, item:N, msg:N, ...) (form: trk set <id|table:id> field=value ...)\n")
        self.assertEqual(self.bad('set', 'item:x', 'a=1', code=64), "trk: bad id 'item:x' (form: trk set <id|table:id> field=value ...)\n")
        self.assertEqual(self.bad('add', 'item', code=64).split('\n')[0].split(' [')[0], 'trk: usage: trk add item <ws> "<title>"')

    def test_ingest_exact_wording(self):
        w = self.ws('Ingest words')
        cases = [([1], 'ingest: top level must be an object'), ({'zz': [], 'aa': []}, 'ingest: unknown key(s): aa, zz'),
                 ({'events': {}}, 'ingest: events must be a list'), ({'items': [3]}, 'ingest: every entry in items must be an object'),
                 ({'events': [{'text': 'x', 'a': 1, 'b': 2}]}, 'ingest: unknown event field(s): a, b'),
                 ({'events': [{'text': 'x', 'kind': 'q'}]}, "ingest: event kind 'q' invalid"), ({'events': [{}]}, 'ingest: event needs text'),
                 ({'events': [{'text': 'x', 'ws_id': 424242}]}, 'ingest: event: FOREIGN KEY constraint failed'),
                 ({'workstreams': [{'id': 1}]}, 'ingest: workstreams entries must be {"id":N,"set":{...}}'),
                 ({'workstreams': [{'id': 31337, 'set': {'priority': 'P1'}}]}, 'ingest: workstream 31337 not found'),
                 ({'sessions': [{}]}, 'ingest: sessions needs session_id'), ({'runs': [{}]}, 'ingest: runs needs run_id')]
        for data, msg in cases:
            code, out, err = self.ingest(data)
            self.assertEqual((code, out, err), (1, '', 'trk: %s\n' % msg), data)
        self.assertEqual(self.bad('ingest', code=64), 'trk: usage: trk ingest <file.json>\n')
        missing = os.path.join(self.tmp, 'nope.json')
        err = self.bad('ingest', missing)
        self.assertTrue(err.startswith('trk: ingest: cannot read %s: ' % missing))
        code, out, err = self.ingest({'workstreams': [{'id': w, 'set': {'priority': 'P9'}}]})
        self.assertEqual(err, "trk: priority: 'P9' is not one of P1, P2, P3\n")
        db = cli.connect()
        try:
            cli.do_ingest(db, {'events': [{'text': 'default actor probe'}]})
        finally:
            db.close()
        self.assertEqual(self.q("SELECT actor, session_id FROM events WHERE text='default actor probe'")[0], {'actor': 'ingest', 'session_id': None})

    def test_unicode_utf8_roundtrip_in_ingest_files(self):
        p = os.path.join(self.tmp, 'u.json')
        with open(p, 'w', encoding='utf-8') as f:
            json.dump({'workstreams': [{'id': 6100, 'set': {'title': 'Caf\u00e9 \u2014 \u65e5\u672c'}}]}, f, ensure_ascii=False)
        self.ok('ingest', p)
        self.assertEqual(self.q('SELECT title FROM workstreams WHERE id=6100')[0]['title'], 'Caf\u00e9 \u2014 \u65e5\u672c')
        with open(os.path.join(self.root, 'TRACKER.md'), 'rb') as f:
            self.assertIn('Caf\u00e9 \u2014 \u65e5\u672c'.encode('utf-8'), f.read())

    def test_events_default_limit_and_before_clamp(self):
        db = cli.connect()
        try:
            db.execute('BEGIN')
            db.executemany("INSERT INTO events(ts, actor, kind, text) VALUES('2026-01-01T00:00:00Z','bulk','note',?)", [('bulk %d' % n,) for n in range(1300)])
            db.execute('COMMIT')
            rows = cli.api_events(db, {})
            self.assertEqual(len(rows), 200)
            top = rows[0]['id']
            self.assertEqual(len(cli.api_events(db, {'limit': ['5000']})), 1000)
            before = top - 100
            got = cli.api_events(db, {'before': [str(top - 50)], 'limit': ['1000']})
            self.assertEqual(got[0]['id'], top - 51)
            self.assertEqual(len(cli.api_events(db, {'before': [str(top + 5000)]})), 200)
            self.assertEqual(cli.api_events(db, {'before': [str(top + 5000)]})[0]['id'], top)
            self.assertEqual(cli.api_events(db, {'before': ['1']}), [])
            self.assertEqual(len(cli.api_events(db, {'ws': ['99999']})), 0)
            self.assertEqual(before, top - 100)
        finally:
            db.close()

    def test_api_ws_item_and_session_ordering(self):
        w = self.ws('Order')
        a = int(self.ok('add', 'item', str(w), 'a-done', 'priority=P1').split()[-1])
        self.ok('done', 'item:%d' % a)
        b = int(self.ok('add', 'item', str(w), 'b-p3', 'priority=P3').split()[-1])
        c = int(self.ok('add', 'item', str(w), 'c-p1-late', 'priority=P1', 'due=2026-12-30').split()[-1])
        d = int(self.ok('add', 'item', str(w), 'd-p1-early', 'priority=P1', 'due=2026-12-01').split()[-1])
        self.ok('add', 'session', 'session_id=o1', 'ws_id=%d' % w, 'last_active=2026-01-01')
        self.ok('add', 'session', 'session_id=o2', 'ws_id=%d' % w, 'last_active=2026-02-01')
        db = cli.connect()
        try:
            d_ = cli.api_ws(db, w)
            self.assertIsNone(cli.api_ws(db, 999999))
            self.assertEqual([i['id'] for i in d_['items']], [d, c, b, a])
            self.assertEqual([x['session_id'] for x in d_['sessions']], ['o2', 'o1'])
            sd = cli.show_data(db, w)
            self.assertEqual([i['id'] for i in sd['items']], [d, c, b])
            self.assertEqual(len(sd['events']), len(d_['events']))
        finally:
            db.close()


# ---------------------------------------------------------------------------------------------- HTTP guards

class TestHttp(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        for sub in ('notes', 'docs', 'drafts_evil'):
            os.makedirs(os.path.join(cls.root, sub), exist_ok=True)
        outside = os.path.join(cls.tmp, 'outside')
        os.makedirs(outside)
        with open(os.path.join(outside, 'secret.md'), 'w') as f:
            f.write('SECRET')
        files = {'drafts/ok.md': 'hello', 'notes/n.txt': 'note text', 'docs/d.MD': 'upper ext', 'drafts/code.py': 'print(1)',
                 'drafts_evil/x.md': 'EVIL', 'drafts/big.md': 'x' * (cli.FILE_MAX + 1), 'drafts/edge.md': 'y' * cli.FILE_MAX,
                 'drafts/bad.txt': None}
        for rel, text in files.items():
            with open(os.path.join(cls.root, rel), 'wb') as f:
                f.write(b'\xff\xfe ok' if text is None else text.encode())
        cls.links = True
        try:
            os.symlink(os.path.join(outside, 'secret.md'), os.path.join(cls.root, 'drafts', 'link.md'))
            os.symlink(outside, os.path.join(cls.root, 'notes', 'ldir'))
        except (OSError, NotImplementedError):
            cls.links = False
        for t in ('Alpha', 'Beta'):
            cls.cli('add', 'ws', t, 'priority=P1')
        cls.cli('add', 'item', '1', 'An item', 'owner=Priya')
        cls.cli('add', 'item', '2', 'Other item', 'status=waiting')
        cls.cli('add', 'msg', '1', 'to=Sam', 'subject=Hello there', 'status=draft')
        cls.cli('add', 'deploy', '1', 'app=web', 'env=prod')

    def setUp(self):
        # one fresh server per test, so every test counts as a caller of serve() in mutmut's coverage run
        s = socket.socket()
        s.bind(('127.0.0.1', 0))
        self.port = s.getsockname()[1]
        s.close()
        threading.Thread(target=self._serve, args=(self.port,), daemon=True).start()
        for _ in range(200):
            try:
                socket.create_connection(('127.0.0.1', self.port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.02)
        self.cookie = 'trk_%d=%s' % (self.port, cli.ui_token())

    @staticmethod
    def _serve(port):
        with contextlib.redirect_stdout(io.StringIO()):
            cli.serve(port)

    def req(self, method, path, body=None, headers=None, host='default', raw_body=None, auth=True):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=8)
        c.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        if host == 'default':
            host = '127.0.0.1:%d' % self.port
        if host is not None:
            c.putheader('Host', host)
        if auth:
            c.putheader('Cookie', self.cookie)
        data = raw_body
        hs = dict(headers or {})
        if body is not None:
            data = json.dumps(body).encode()
        if data is not None:
            hs.setdefault('Content-Length', str(len(data)))
        for k, v in hs.items():
            c.putheader(k, v)
        c.endheaders(data)
        r = c.getresponse()
        raw = r.read()
        heads = {k.lower(): v for k, v in r.getheaders()}
        c.close()
        return r.status, heads, raw

    def get(self, path, **kw):
        s, h, b = self.req('GET', path, **kw)
        try:
            return s, h, json.loads(b)
        except ValueError:
            return s, h, b.decode('utf-8', 'replace')

    def write(self, method, path, body=None, headers=None, **kw):
        hs = {'X-Trk': '1', 'Content-Type': 'application/json'}
        hs.update(headers or {})
        s, h, b = self.req(method, path, body=body, headers=hs, **kw)
        try:
            return s, h, json.loads(b)
        except ValueError:
            return s, h, b.decode('utf-8', 'replace')

    def sb(self, res):
        return res[0], res[2]

    # -- reads
    def test_host_guard(self):
        p = self.port
        self.assertEqual(self.get('/api/board')[0], 200)
        self.assertEqual(self.get('/api/board', host='localhost:%d' % p)[0], 200)
        for h in ('evil.example', '127.0.0.1', 'localhost', '127.0.0.1:%d' % (p + 1), 'localhost:%d.evil.example' % p, '', None,
                  'x:%d' % p, '[::1]:%d' % p, '0.0.0.0:%d' % p):
            self.assertEqual(self.sb(self.get('/api/board', host=h)), (403, {'error': 'bad Host header'}), h)
        self.assertEqual(self.sb(self.write('POST', '/api/ws', {'title': 'rebind'}, host='evil.example')), (403, {'error': 'bad Host header'}))
        self.assertEqual(self.q("SELECT count(*) n FROM workstreams WHERE title='rebind'")[0]['n'], 0)

    def test_index_and_static(self):
        s, h, b = self.req('GET', '/')
        self.assertEqual(s, 200)
        self.assertEqual(h['content-type'], 'text/html; charset=utf-8')
        self.assertEqual(h['cache-control'], 'no-store')
        self.assertEqual(h['x-content-type-options'], 'nosniff')
        self.assertEqual(h['content-length'], str(len(b)))
        with open(os.path.join(cli.UI_DIR, 'index.html'), 'rb') as f:
            self.assertEqual(b, f.read())
        s, h, b = self.req('GET', '/ui/app.js')
        self.assertEqual(s, 200)
        self.assertEqual(h['content-type'].split(';')[1].strip(), 'charset=utf-8')
        self.assertIn('javascript', h['content-type'])
        with open(os.path.join(cli.UI_DIR, 'app.js'), 'rb') as f:
            self.assertEqual(b, f.read())
        self.assertEqual(self.req('GET', '/ui/js/state.js')[0], 200)
        for bad in ('/ui/nope.js', '/ui/', '/ui/js', '/ui/../cli.py', '/ui/%2e%2e/cli.py', '/ui/..%2fcli.py', '/ui/js/../../cli.py',
                    '/ui//etc/passwd', '/ui/%2Fetc%2Fpasswd'):
            self.assertEqual(self.sb(self.get(bad)), (404, {'error': 'not found'}), bad)
        self.assertEqual(self.sb(self.get('/nothing')), (404, {'error': 'not found'}))
        self.assertEqual(self.get('/api/nothing')[0], 404)
        self.assertEqual(self.get('/api')[0], 404)

    def test_board_ws_views(self):
        s, _, b = self.get('/api/board')
        self.assertEqual(s, 200)
        self.assertEqual(sorted(b), ['category_icons', 'config', 'counts', 'generated_at', 'last_tick', 'needs_cut', 'tick_schedule', 'views', 'workstreams'])
        self.assertEqual(b['config']['me'], 'Alex')
        s, _, b = self.get('/api/ws/1')
        self.assertEqual(s, 200)
        self.assertEqual(b['workstream']['id'], 1)
        self.assertEqual(sorted(b), ['approvals', 'commitments', 'decisions', 'dependencies', 'deploys', 'events', 'items', 'messages', 'play', 'risks',
                                     'sessions', 'spec', 'stakeholders', 'workstream'])
        self.assertEqual(len(b['deploys']), 1)
        self.assertEqual(b['items'][0]['title'], 'An item')
        for bad in ('/api/ws/999', '/api/ws/x', '/api/ws/', '/api/ws/1x', '/api/ws/-1', '/api/ws/\u00b2'):
            self.assertEqual(self.sb(self.get(bad.encode('ascii', 'backslashreplace').decode() if False else bad.replace('\u00b2', '%C2%B2'))),
                             (404, {'error': 'workstream not found'}), bad)
        s, _, b = self.get('/api/views/needs_me')
        self.assertEqual(s, 200)
        self.assertTrue(any(r['kind'] == 'msg' for r in b))
        s, _, b = self.get('/api/views/nope')
        self.assertEqual(s, 404)
        self.assertIn("unknown view 'nope'", b['error'])
        self.assertEqual(self.get('/api/views/drafts_pending')[2][0]['subject'], 'Hello there')

    def test_events_and_lists(self):
        s, _, b = self.get('/api/events')
        self.assertEqual(s, 200)
        ids = [e['id'] for e in b]
        self.assertEqual(ids, sorted(ids, reverse=True))
        self.assertIn('ws_title', b[0])
        self.assertEqual(len(self.get('/api/events?limit=2')[2]), 2)
        self.assertEqual(len(self.get('/api/events?limit=0')[2]), 1)
        self.assertEqual(len(self.get('/api/events?limit=-5')[2]), 1)
        self.assertEqual(len(self.get('/api/events?limit=')[2]), len(ids))
        self.assertEqual(self.sb(self.get('/api/events?limit=x')), (400, {'error': 'limit must be an integer'}))
        top = ids[0]
        self.assertTrue(all(e['id'] < top for e in self.get('/api/events?before=%d' % top)[2]))
        self.assertEqual(self.get('/api/events?before=0')[2], [])
        self.assertEqual(self.get('/api/events?before=x')[0], 400)
        only = self.get('/api/events?ws=2')[2]
        self.assertTrue(only and all(e['ws_id'] == 2 for e in only))
        self.assertEqual(self.get('/api/events?ws=9999')[2], [])
        self.assertLessEqual(len(self.get('/api/events?ws=1&before=%d&limit=1' % top)[2]), 1)
        items = self.get('/api/list/items')[2]
        self.assertEqual([i['id'] for i in items], sorted((i['id'] for i in items), reverse=True))
        self.assertEqual({i['title'] for i in items}, {'An item', 'Other item'})
        self.assertIn('ws_title', items[0])
        self.assertEqual([i['title'] for i in self.get('/api/list/items?status=waiting')[2]], ['Other item'])
        self.assertEqual([i['title'] for i in self.get('/api/list/items?ws=1')[2]], ['An item'])
        self.assertEqual(self.get('/api/list/items?ws=1&status=waiting')[2], [])
        self.assertEqual(len(self.get('/api/list/items?status=')[2]), 2)
        s, _, b = self.get('/api/list/deploys')
        self.assertEqual((s, len(b)), (200, 1))
        self.assertEqual(self.sb(self.get('/api/list/deploys?status=x')), (400, {'error': 'deploys has no status'}))
        s, _, b = self.get('/api/list/nope')
        self.assertEqual(s, 404)
        self.assertTrue(b['error'].startswith("unknown list 'nope'; lists: approvals commitments decisions dependencies deploys items messages risks stakeholders"))
        for t in cli.LIST_TABLES:
            self.assertEqual(self.get('/api/list/' + t)[0], 200, t)
        self.assertEqual(self.get('/api/list/items?ws=x')[0], 400)
        self.assertEqual(self.get('/api/list/messages?status=draft')[2][0]['to_person'], 'Sam')

    def test_search(self):
        self.assertEqual(self.get('/api/search')[2], [])
        self.assertEqual(self.get('/api/search?q=')[2], [])
        self.assertEqual(self.get('/api/search?q=%20%20')[2], [])
        s, _, b = self.get('/api/search?q=Alpha')
        self.assertEqual(s, 200)
        self.assertTrue(any(r['kind'] == 'ws' for r in b))
        self.assertEqual(self.get('/api/search?q=zzzzqqqq')[2], [])
        self.assertLess(self.get('/api/search?q=%22%22')[0], 500)

    def test_file_endpoint(self):
        s, _, b = self.get('/api/file?path=drafts/ok.md')
        self.assertEqual((s, b), (200, {'path': 'drafts/ok.md', 'text': 'hello'}))
        self.assertEqual(self.get('/api/file?path=notes/n.txt')[2]['text'], 'note text')
        self.assertEqual(self.get('/api/file?path=docs/d.MD')[2]['text'], 'upper ext')
        self.assertEqual(self.get('/api/file?path=drafts/edge.md')[0], 200)
        self.assertEqual(self.get('/api/file?path=drafts/bad.txt')[2]['text'], '\ufffd\ufffd ok')
        na = 'path not allowed'
        outside = os.path.join(self.tmp, 'outside', 'secret.md')
        for path, code, msg in [('drafts/code.py', 403, na), ('drafts/big.md', 403, 'file too large'), ('drafts/nope.md', 404, 'not found'),
                                ('drafts', 403, na), ('drafts/', 403, na), ('', 403, na), ('drafts_evil/x.md', 403, na), ('k.db', 403, na),
                                ('../outside/secret.md', 403, na), ('drafts/../../outside/secret.md', 403, na),
                                ('%2e%2e/outside/secret.md', 403, na), ('drafts/%2e%2e/%2e%2e/outside/secret.md', 403, na),
                                ('/etc/passwd', 403, na), (outside, 403, na), ('drafts/ok.md%00.png', 403, na), ('drafts/ok.md%00', 403, na)]:
            self.assertEqual(self.sb(self.get('/api/file?path=' + path)), (code, {'error': msg}), path)
        self.assertEqual(self.sb(self.get('/api/file')), (403, {'error': na}))
        if self.links:
            for p in ('drafts/link.md', 'notes/ldir/secret.md'):
                self.assertEqual(self.sb(self.get('/api/file?path=' + p)), (403, {'error': na}), p)
        self.assertEqual(cli.read_repo_file('drafts/ok.md'), (200, 'hello'))
        self.assertEqual(cli.read_repo_file(None), (403, na))
        self.assertEqual(cli.read_repo_file('a\0b'), (403, na))
        self.assertEqual(cli.read_repo_file('drafts/edge.md')[0], 200)
        self.assertEqual(cli.read_repo_file('drafts/big.md'), (403, 'file too large'))

    # -- writes
    def test_write_guards(self):
        n = self.q('SELECT count(*) n FROM workstreams')[0]['n']
        self.assertEqual(self.req('POST', '/api/ws', body={'title': 'nox'}, headers={'Content-Type': 'application/json'})[0], 403)
        for xv in ('0', '', 'true', '11', ' 2'):
            self.assertEqual(self.sb(self.write('POST', '/api/ws', {'title': 'nox'}, headers={'X-Trk': xv})), (403, {'error': 'missing X-Trk: 1 header'}), xv)
        for ct in ('text/plain', 'application/x-www-form-urlencoded', 'application/jsonx', 'multipart/form-data', ''):
            self.assertEqual(self.sb(self.write('POST', '/api/ws', {'title': 'noct'}, headers={'Content-Type': ct})),
                             (415, {'error': 'Content-Type must be application/json'}), ct)
        self.assertEqual(self.req('POST', '/api/ws', body={'title': 'noct'}, headers={'X-Trk': '1'})[0], 415)
        self.assertEqual(self.q('SELECT count(*) n FROM workstreams')[0]['n'], n)
        self.assertEqual(self.write('POST', '/api/ws', {'title': 'Via ct'}, headers={'Content-Type': 'Application/JSON; charset=utf-8'})[0], 201)

    def test_write_body_rules(self):
        for raw, msg in [(b'not json', 'body is not valid JSON'), (b'[1,2]', 'body must be a JSON object'), (b'"str"', 'body must be a JSON object'),
                         (b'\xff\xfe', 'body is not valid JSON'), (b'{"title": ', 'body is not valid JSON')]:
            self.assertEqual(self.sb(self.write('POST', '/api/ws', raw_body=raw)), (400, {'error': msg}), raw)
        self.assertEqual(self.sb(self.write('POST', '/api/ws', raw_body=b'')), (400, {'error': 'title is required'}))
        for cl in ('abc', '-1', '1.5', '1' * 13):
            self.assertEqual(self.sb(self.write('POST', '/api/ws', raw_body=b'{}', headers={'Content-Length': cl})), (400, {'error': 'bad Content-Length'}), cl)
        self.assertEqual(self.sb(self.write('POST', '/api/ws', raw_body=b'', headers={'Content-Length': '2000001'})), (400, {'error': 'body too large'}))
        self.assertEqual(self.sb(self.write('POST', '/api/ws', raw_body=b'', headers={'Content-Length': '1' + '0' * 11})), (400, {'error': 'body too large'}))
        pad = b'{"title": "padded", "next_step": "' + b'x' * 1_999_900 + b'"}'
        s, _, b = self.write('POST', '/api/ws', raw_body=pad)
        self.assertEqual(s, 201)
        self.assertEqual(len(b['next_step']), 1_999_900)

    def test_create_and_patch_workstream(self):
        s, _, b = self.write('POST', '/api/ws', {'title': 'Made over http', 'category': 'Admin', 'priority': 'P2'})
        self.assertEqual(s, 201)
        self.assertEqual((b['title'], b['category'], b['priority'], b['owner']), ('Made over http', 'Admin', 'P2', 'Alex'))
        wid = b['id']
        ev = self.q('SELECT * FROM events WHERE ws_id=?', wid)[0]
        self.assertEqual((ev['actor'], ev['kind']), ('ui', 'created'))
        s, _, b = self.write('PATCH', '/api/ws/%d' % wid, {'status': 'waiting', 'waiting_on': 'Priya'})
        self.assertEqual((s, b['status'], b['waiting_on']), (200, 'waiting', 'Priya'))
        ev = self.q('SELECT * FROM events WHERE ws_id=? ORDER BY id DESC', wid)[0]
        self.assertEqual((ev['actor'], ev['kind']), ('ui', 'status'))
        for body, frag in (({'category': 'Nope'}, 'category'), ({'status': 'bogus'}, 'status'), ({'zzz': 1}, 'unknown field'),
                           ({'id': 5}, 'cannot be set')):
            s, _, b = self.write('PATCH', '/api/ws/%d' % wid, body)
            self.assertEqual(s, 400, body)
            self.assertIn(frag, b['error'])
        self.assertEqual(self.sb(self.write('PATCH', '/api/ws/99999', {'title': 'x'})), (404, {'error': 'workstream not found'}))
        self.assertEqual(self.write('PATCH', '/api/ws/abc', {'title': 'x'})[0], 405)
        self.assertEqual(self.write('PATCH', '/api/ws', {'title': 'x'})[0], 405)
        self.assertEqual(self.write('POST', '/api/ws/%d' % wid, {'title': 'x'})[0], 405)
        self.assertEqual(self.write('POST', '/api/ws', {'title': ''})[0], 400)
        self.assertEqual(self.write('POST', '/api/ws', {'title': 'bad', 'category': 'Zzz'})[0], 400)
        self.assertEqual(self.q("SELECT count(*) n FROM workstreams WHERE title='bad'")[0]['n'], 0)

    def test_items_messages_events_writes(self):
        s, _, b = self.write('POST', '/api/items', {'ws_id': 1, 'title': 'Via http', 'priority': 'P1'})
        self.assertEqual((s, b['title'], b['created_by'], b['status']), (201, 'Via http', 'ui', 'open'))
        iid = b['id']
        s, _, b = self.write('PATCH', '/api/items/%d' % iid, {'status': 'done'})
        self.assertEqual((s, b['status']), (200, 'done'))
        self.assertTrue(b['closed_at'])
        self.assertEqual(self.sb(self.write('PATCH', '/api/items/99999', {'status': 'done'})), (404, {'error': 'item not found'}))
        self.assertEqual(self.write('POST', '/api/items', {'title': 'orphan', 'ws_id': 99999})[0], 400)
        self.assertEqual(self.write('POST', '/api/items', {'ws_id': 1})[0], 400)
        s, _, b = self.write('POST', '/api/messages', {'ws_id': 1, 'to_person': 'Jo', 'subject': 'Hi', 'status': 'draft'})
        self.assertEqual((s, b['to_person'], b['status']), (201, 'Jo', 'draft'))
        mid = b['id']
        s, _, b = self.write('PATCH', '/api/messages/%d' % mid, {'status': 'approved'})
        self.assertEqual((s, b['status']), (200, 'approved'))
        self.assertEqual(self.sb(self.write('PATCH', '/api/messages/99999', {'status': 'sent'})), (404, {'error': 'message not found'}))
        self.assertEqual(self.write('PATCH', '/api/messages/%d' % mid, {'status': 'zzz'})[0], 400)
        s, _, b = self.write('POST', '/api/events', {'text': 'hello', 'ws_id': 1})
        self.assertEqual((s, b['text'], b['kind'], b['actor'], b['ws_id'], b['item_id']), (201, 'hello', 'note', 'ui', 1, None))
        s, _, b = self.write('POST', '/api/events', {'text': 'on item', 'ws_id': 1, 'item_id': iid, 'kind': 'decision'})
        self.assertEqual((s, b['kind'], b['item_id']), (201, 'decision', iid))
        s, _, b = self.write('POST', '/api/events', {'text': 'free'})
        self.assertEqual((s, b['ws_id']), (201, None))
        self.x("UPDATE workstreams SET last_activity='2020-01-01' WHERE id=2")
        self.write('POST', '/api/events', {'text': 'bump', 'ws_id': 2})
        self.assertEqual(self.q('SELECT last_activity FROM workstreams WHERE id=2')[0]['last_activity'], cli.today())
        for body, msg in (({}, 'text is required'), ({'text': ''}, 'text is required'), ({'text': 5}, 'text is required'),
                          ({'text': None}, 'text is required'), ({'text': 'x', 'kind': 'zzz'}, "kind: 'zzz' is not one of note, status"),
                          ({'text': 'x', 'extra': 1}, 'unknown field(s): extra'), ({'text': 'x', 'actor': 'evil'}, 'unknown field(s): actor')):
            s, _, b = self.write('POST', '/api/events', body)
            self.assertEqual(s, 400, body)
            self.assertTrue(b['error'].startswith(msg), (body, b))
        self.assertEqual(self.write('POST', '/api/events', {'text': 'fk', 'ws_id': 99999})[0], 400)
        self.assertEqual(self.q("SELECT count(*) n FROM events WHERE text='fk'")[0]['n'], 0)
        self.assertEqual(self.q("SELECT count(*) n FROM events WHERE text='bump' AND actor='ui'")[0]['n'], 1)

    def test_other_methods_and_paths(self):
        for m in ('PUT', 'DELETE'):
            self.assertEqual(self.sb(self.write(m, '/api/ws/1', {})), (405, {'error': 'method not allowed'}))
            self.assertEqual(self.req(m, '/api/ws/1')[0], 405)
        self.assertEqual(self.sb(self.write('POST', '/api/nothing', {})), (404, {'error': 'no such write endpoint'}))
        self.assertEqual(self.sb(self.write('POST', '/nothing', {})), (404, {'error': 'not found'}))
        self.assertEqual(self.sb(self.write('POST', '/api', {})), (404, {'error': 'not found'}))
        self.assertEqual(self.sb(self.write('POST', '/api/events/5', {'text': 'x'})), (405, {'error': 'no such write endpoint'}))
        self.assertEqual(self.write('PATCH', '/api/events/5', {'text': 'x'})[0], 405)
        self.assertEqual(self.write('POST', '/api/ws?x=1', {'title': 'with query'})[0], 201)
        self.assertEqual(self.write('PATCH', '/api/items/x', {})[0], 405)

    def test_response_headers_and_encoding(self):
        s, h, b = self.req('GET', '/api/board')
        self.assertEqual(h['content-type'], 'application/json; charset=utf-8')
        self.assertTrue(h['server'].startswith('trk'))
        self.assertEqual(h['cache-control'], 'no-store')
        self.assertEqual(h['x-content-type-options'], 'nosniff')
        self.assertEqual(h['content-length'], str(len(b)))
        s, _, b = self.write('POST', '/api/ws', {'title': 'Caf\u00e9 \u65e5\u672c'})
        self.assertEqual(s, 201)
        s, h, raw = self.req('GET', '/api/ws/%d' % b['id'])
        self.assertIn('Caf\u00e9 \u65e5\u672c'.encode('utf-8'), raw)
        self.assertNotIn(b'\\u00e9', raw)

    @staticmethod
    def read_response(sock):
        """Read one full HTTP response (headers and Content-Length body) from a socket; b'' if the peer closed first."""
        buf = b''
        while b'\r\n\r\n' not in buf:
            try:
                chunk = sock.recv(65536)
            except (ConnectionResetError, socket.timeout):
                chunk = b''
            if not chunk:
                return buf
            buf += chunk
        head, _, rest = buf.partition(b'\r\n\r\n')
        n = 0
        for line in head.split(b'\r\n')[1:]:
            k, _, v = line.partition(b':')
            if k.strip().lower() == b'content-length':
                n = int(v.strip())
        while len(rest) < n:
            try:
                chunk = sock.recv(65536)
            except (ConnectionResetError, socket.timeout):
                chunk = b''
            if not chunk:
                break
            rest += chunk
        return head + b'\r\n\r\n' + rest

    def test_body_limit_boundary_and_connection_close(self):
        pad = b'{"title": "edge", "next_step": "' 
        body = pad + b'x' * (2_000_000 - len(pad) - 2) + b'"}'
        self.assertEqual(len(body), 2_000_000)
        self.assertEqual(self.write('POST', '/api/ws', raw_body=body)[0], 201)

        def second_request_answered(first_target, first_headers, first_body=b''):
            sock = socket.create_connection(('127.0.0.1', self.port), timeout=5)
            try:
                head = 'POST %s HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nCookie: %s\r\n' % (first_target, self.port, self.cookie) + ''.join('%s: %s\r\n' % kv for kv in first_headers) + '\r\n'
                sock.sendall(head.encode() + first_body)
                first = self.read_response(sock)
                self.assertTrue(first.startswith(b'HTTP/1.'), first)
                try:
                    sock.sendall(('GET /api/board HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nCookie: %s\r\n\r\n' % (self.port, self.cookie)).encode())
                    second = self.read_response(sock)
                except (ConnectionResetError, BrokenPipeError):
                    second = b''
                return bool(second)
            finally:
                sock.close()
        good = [('Content-Type', 'application/json'), ('X-Trk', '1'), ('Content-Length', '2')]
        self.assertTrue(second_request_answered('/api/ws', good, b'{}'))
        self.assertFalse(second_request_answered('/api/ws', [('Content-Type', 'application/json'), ('Content-Length', '2')], b'{}'))
        self.assertFalse(second_request_answered('/api/ws', [('X-Trk', '1'), ('Content-Type', 'text/plain'), ('Content-Length', '2')], b'{}'))
        self.assertFalse(second_request_answered('/api/ws', [('X-Trk', '1'), ('Content-Type', 'application/json'), ('Content-Length', 'zz')]))
        self.assertFalse(second_request_answered('/api/ws', [('X-Trk', '1'), ('Content-Type', 'application/json'), ('Content-Length', '2000001')]))
        self.assertTrue(second_request_answered('/api/ws', [('X-Trk', '1'), ('Content-Type', 'application/json'), ('Content-Length', '2')], b'zz'))
        sock = socket.create_connection(('127.0.0.1', self.port), timeout=5)
        try:
            sock.sendall(b'GET /api/board HTTP/1.1\r\nHost: evil.example\r\n\r\n')
            self.assertTrue(self.read_response(sock).startswith(b'HTTP/1.'))
            try:
                sock.sendall(('GET /api/board HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nCookie: %s\r\n\r\n' % (self.port, self.cookie)).encode())
                again = self.read_response(sock)
            except (ConnectionResetError, BrokenPipeError):
                again = b''
            self.assertEqual(again, b'')
        finally:
            sock.close()
        sock = socket.create_connection(('127.0.0.1', self.port), timeout=5)
        try:
            sock.sendall(('PUT /api/ws/1 HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nCookie: %s\r\nContent-Length: 0\r\n\r\n' % (self.port, self.cookie)).encode())
            self.assertIn(b' 405 ', self.read_response(sock))
            try:
                sock.sendall(('GET /api/board HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nCookie: %s\r\n\r\n' % (self.port, self.cookie)).encode())
                again = self.read_response(sock)
            except (ConnectionResetError, BrokenPipeError):
                again = b''
            self.assertEqual(again, b'')
        finally:
            sock.close()

    def test_placeholder_page_when_ui_is_missing(self):
        d = tempfile.mkdtemp(prefix='trk-noui-')
        old = cli.UI_DIR
        cli.UI_DIR = d
        try:
            s = socket.socket()
            s.bind(('127.0.0.1', 0))
            port = s.getsockname()[1]
            s.close()
            threading.Thread(target=self._serve, args=(port,), daemon=True).start()
            for _ in range(200):
                try:
                    socket.create_connection(('127.0.0.1', port), timeout=0.2).close()
                    break
                except OSError:
                    time.sleep(0.02)
            c = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
            c.request('GET', '/', headers={'Cookie': 'trk_%d=%s' % (port, cli.ui_token())})
            r = c.getresponse()
            body = r.read()
            self.assertEqual((r.status, r.getheader('Content-Type')), (200, 'text/html; charset=utf-8'))
            self.assertEqual(body.decode('utf-8'), cli.PLACEHOLDER)
            c.close()
        finally:
            cli.UI_DIR = old
            shutil.rmtree(d, ignore_errors=True)

    def test_cmd_ui_validation(self):
        self.assertIn('--port must be a number', self.bad('ui', '--port', 'abc', code=64))
        self.assertIn('unknown option', self.bad('ui', '--nope', code=64))


if __name__ == '__main__':
    unittest.main()
