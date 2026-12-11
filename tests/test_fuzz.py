"""Property and fuzz tests for trk (Hypothesis). Needs the dev extra: pip install hypothesis. Run: make fuzz.

Core promise under test: whatever the input, trk either does the work or fails with a clean TrkError or UsageError
(exit code 1 or 64). It never crashes with another exception, never leaves a half-applied write, and never lets
a value change the SQL.
"""
import contextlib, io, json, os, re, shutil, sqlite3, sys, tempfile, unittest

try:
    from hypothesis import HealthCheck, given, settings, strategies as st
except ImportError:  # the plain `make test` run has no dev dependencies
    raise unittest.SkipTest('hypothesis is not installed (pip install hypothesis)')

REAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REAL)
os.environ['XDG_CONFIG_HOME'] = tempfile.mkdtemp(prefix='trk-xdg-')  # trk init records a default tracker: never the real one
__import__('atexit').register(shutil.rmtree, os.environ['XDG_CONFIG_HOME'], True)
os.environ.pop('TRK_DB', None)
from trk import cli  # noqa: E402

N = int(os.environ.get('TRK_FUZZ_EXAMPLES', '60'))
SET = dict(max_examples=N, deadline=None, suppress_health_check=list(HealthCheck))

SQLISH = ["'); DROP TABLE items;--", '" OR 1=1 --', "'; DELETE FROM workstreams; --", '%', '_', '\\', "a' || 'b",
          '\x00', 'x\ny', '\r\n', '|', '\u2028', '\U0001F600', 'Robert\'); DROP TABLE workstreams;--', '{}', '[]', 'null']
text = st.one_of(st.text(max_size=40), st.sampled_from(SQLISH), st.text(alphabet="'\"%_\\;-|\n\r =", max_size=20))
words = st.text(alphabet=st.characters(blacklist_categories=('Cs',)), max_size=30)


def tables_snapshot(db):
    out = {}
    for (t,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'search%' ORDER BY name"):
        out[t] = [tuple(r) for r in db.execute('SELECT * FROM %s ORDER BY rowid' % t)]
    return out


def schema_names(db):
    return sorted(r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view','trigger','index')"))


class Env(unittest.TestCase):
    """A temp folder with a database and a config. Subclasses set CFG."""
    CFG = {'me': 'Alex'}

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='trk-fuzz-')
        cls.db_file = os.path.join(cls.tmp, 'f.db')
        cls.cfg_file = os.path.join(cls.tmp, 'c.json')
        with open(cls.cfg_file, 'w') as f:
            json.dump(cls.CFG, f)
        cls.saved = (cli.DB, cli.CONFIG_FILE, {k: os.environ.get(k) for k in ('TRK_ME', 'TRK_ACTOR', 'TRK_DB', 'TRK_CONFIG')})
        cli.DB, cli.CONFIG_FILE = cls.db_file, cls.cfg_file
        for k in ('TRK_ME', 'TRK_DB', 'TRK_CONFIG'):
            os.environ.pop(k, None)
        os.environ['TRK_ACTOR'] = 'fuzz'
        cli._cols_cache.clear()
        cls.cli(['init'])
        cls.db = cli.connect()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cli.DB, cli.CONFIG_FILE = cls.saved[0], cls.saved[1]
        for k, v in cls.saved[2].items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def cli(cls, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(argv))
        return code, out.getvalue(), err.getvalue()


class TestParsing(Env):
    @settings(**SET)
    @given(k=st.text(alphabet=st.characters(blacklist_characters='=', blacklist_categories=('Cs',)), min_size=1, max_size=15), v=text)
    def test_kv_roundtrip(self, k, v):
        self.assertEqual(cli.kv(['%s=%s' % (k, v)]), {k.strip(): v})

    @settings(**SET)
    @given(a=st.text(alphabet=st.characters(blacklist_characters='=', blacklist_categories=('Cs',)), max_size=20))
    def test_kv_needs_equals(self, a):
        with self.assertRaises(cli.UsageError):
            cli.kv([a])

    @settings(**SET)
    @given(args=st.lists(text, max_size=8))
    def test_parse_never_crashes(self, args):
        try:
            pos, opts = cli.parse(args, vals=('actor', 'session'), bools=('json',))
        except cli.UsageError:
            return
        for a in pos:
            self.assertFalse(a.startswith('--') and len(a) > 2)

    @settings(**SET)
    @given(v=st.text(max_size=14))
    def test_is_date_matches_real_calendar_dates(self, v):
        import datetime
        try:
            datetime.date(int(v[:4]), int(v[5:7]), int(v[8:10]))
            real = len(v) == 10 and v[4] == '-' and v[7] == '-' and v.isascii() and v[:4].isdigit() and v[5:7].isdigit() and v[8:].isdigit()
        except ValueError:
            real = False
        self.assertEqual(cli.is_date(v), real)

    @settings(**SET)
    @given(y=st.integers(1, 9999), m=st.integers(1, 12), d=st.integers(1, 31))
    def test_is_date_accepts_valid_and_rejects_impossible(self, y, m, d):
        import calendar
        s = '%04d-%02d-%02d' % (y, m, d)
        self.assertEqual(cli.is_date(s), d <= calendar.monthrange(y, m)[1])

    def test_unicode_digits_are_not_dates_or_ids(self):
        self.assertFalse(cli.is_date('\u0662\u0660\u0662\u0666-12-01'))
        with self.assertRaises(cli.UsageError):
            cli.target('\u00b2')
        with self.assertRaises(cli.UsageError):
            cli.target('item:\u0663')


class TestTime(Env):
    @settings(**SET)
    @given(d=st.one_of(st.none(), st.text(max_size=14)))
    def test_short_date_total(self, d):
        self.assertIsInstance(cli.short_date(d), str)

    @settings(**SET)
    @given(n=st.integers(0, 400))
    def test_workdays_land_on_weekdays(self, n):
        import datetime
        s = cli.add_workdays(n)
        self.assertTrue(cli.is_date(s))
        if n > 0:
            self.assertLess(datetime.date.fromisoformat(s).weekday(), 5)
        else:
            self.assertEqual(s, cli.today())

    @settings(**SET)
    @given(n=st.integers(-3000, 3000))
    def test_add_days_format(self, n):
        self.assertTrue(cli.is_date(cli.add_days(n)))

    def test_now_ts_format(self):
        self.assertRegex(cli.now_ts(), r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$')


class TestValidators(Env):
    CFG = {'me': 'Alex', 'categories': ['Core', 'Side'], 'sources': ['chat', 'x y'], 'approval_types': ['legal', 'z']}

    @settings(**SET)
    @given(v=st.one_of(text, st.sampled_from(sum(cli.ENUMS.values(), []) + ['Core', 'Side', 'x y', 'z'])))
    def test_every_enum_accepts_only_its_values(self, v):
        keys = list(cli.ENUMS) + list(cli.CONFIG_ENUMS)
        for (t, c) in keys:
            allowed = cli.enum_values(t, c)
            try:
                got = cli.coerce(t, c, 'TEXT', v)
            except cli.TrkError:
                self.assertTrue(v != '' and v not in allowed, (t, c, v))
                continue
            if v == '':
                self.assertIsNone(got)
            else:
                self.assertIn(got, allowed)
                self.assertEqual(got, v)

    @settings(**SET)
    @given(v=text)
    def test_config_lists_replace_defaults(self, v):
        for t, c, default in (('workstreams', 'category', cli.DEFAULT_CATEGORIES), ('items', 'source', cli.DEFAULT_SOURCES),
                              ('approvals', 'type', cli.DEFAULT_APPROVAL_TYPES)):
            allowed = cli.config()[cli.CONFIG_ENUMS[(t, c)]]
            self.assertNotEqual(allowed, default)
            try:
                cli.coerce(t, c, 'TEXT', v)
            except cli.TrkError:
                self.assertTrue(v != '' and v not in allowed)
            else:
                self.assertTrue(v == '' or v in allowed)

    @settings(**SET)
    @given(val=st.one_of(st.integers(-10**12, 10**12), st.floats(allow_nan=True, allow_infinity=True), text, st.booleans(),
                         st.none(), st.lists(st.integers(), max_size=2), st.dictionaries(st.text(max_size=3), st.integers(), max_size=2)))
    def test_coerce_total_for_every_column_type(self, val):
        for typ in ('INTEGER', 'REAL', 'TEXT'):
            for col in ('title', 'started_on', 'priority', 'parked', 'tokens'):
                try:
                    out = cli.coerce('workstreams', col, typ, val)
                except cli.TrkError:
                    continue
                self.assertTrue(out is None or isinstance(out, (int, float, str)))
                if typ == 'INTEGER' and out is not None:
                    self.assertIsInstance(out, int)

    @settings(**SET)
    @given(v=text)
    def test_date_columns_only_hold_dates(self, v):
        for col in sorted(cli.DATE_COLS):
            try:
                out = cli.coerce('workstreams', col, 'TEXT', v)
            except cli.TrkError:
                continue
            self.assertTrue(out is None or cli.is_date(out), (col, v, out))

    @settings(**SET)
    @given(st.lists(text, max_size=4))
    def test_status_priority_health_validated_at_write(self, vals):
        for v in vals:
            for field, allowed in (('status', cli.ENUMS[('workstreams', 'status')]), ('priority', ['P1', 'P2', 'P3']),
                                   ('health', ['green', 'amber', 'red'])):
                code, _, _ = self.cli(['add', 'ws', 'v', '%s=%s' % (field, v)])
                self.assertIn(code, (0, 1, 64))
                if code == 0:
                    self.assertTrue(v == '' or v in allowed, (field, v))
                else:
                    self.assertTrue(v != '' and v not in allowed or v == '', (field, v))


class TestConfigFile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='trk-cfg-')
        self.path = os.path.join(self.tmp, 'c.json')
        self.saved = cli.CONFIG_FILE
        cli.CONFIG_FILE = self.path

    def tearDown(self):
        cli.CONFIG_FILE = self.saved
        shutil.rmtree(self.tmp, ignore_errors=True)

    @settings(**SET)
    @given(data=st.recursive(st.none() | st.booleans() | st.integers() | st.text(max_size=8),
                             lambda c: st.lists(c, max_size=3) | st.dictionaries(st.sampled_from(
                                 ['me', 'product_name', 'categories', 'sources', 'approval_types', 'zzz']), c, max_size=4), max_leaves=12))
    def test_random_config_valid_or_clean_error(self, data):
        with open(self.path, 'w') as f:
            json.dump(data, f)
        os.utime(self.path, ns=(0, __import__('time').time_ns()))
        try:
            cfg = cli.config()
        except cli.TrkError:
            return
        self.assertTrue(cfg['me'].strip() and cfg['product_name'].strip())
        for k in ('categories', 'sources', 'approval_types'):
            self.assertTrue(cfg[k] and all(isinstance(x, str) and x for x in cfg[k]))

    @settings(**SET)
    @given(raw=st.binary(max_size=60))
    def test_garbage_bytes_config(self, raw):
        with open(self.path, 'wb') as f:
            f.write(raw)
        os.utime(self.path, ns=(0, __import__('time').time_ns()))
        try:
            cli.config()
        except cli.TrkError:
            pass


json_leaf = st.none() | st.booleans() | st.integers(-5, 10**6) | st.floats(allow_nan=False) | text
json_any = st.recursive(json_leaf, lambda c: st.lists(c, max_size=3) | st.dictionaries(text, c, max_size=4), max_leaves=15)
row_like = st.dictionaries(st.sampled_from(['id', 'ws_id', 'title', 'status', 'priority', 'kind', 'text', 'due', 'owner', 'set',
                                           'session_id', 'run_id', 'subject', 'to', 'body_path', 'app', 'env', 'sha', 'tokens', 'zzz']),
                           json_any, max_size=5)
ingest_like = st.dictionaries(st.sampled_from(sorted(cli.INGEST_KEYS) + ['bogus']), st.lists(row_like, max_size=3), max_size=5)


class TestIngest(Env):
    def run_ingest(self, data):
        before = tables_snapshot(self.db)
        try:
            cli.do_ingest(self.db, data)
        except cli.TrkError:
            self.assertFalse(self.db.in_transaction)
            self.assertEqual(tables_snapshot(self.db), before, 'a failed ingest left a partial write')
            return False
        return True

    @settings(**SET)
    @given(data=json_any)
    def test_random_json_applies_or_fails_cleanly(self, data):
        self.run_ingest(data)

    @settings(**SET)
    @given(data=ingest_like)
    def test_structured_json_is_all_or_nothing(self, data):
        self.run_ingest(data)

    @settings(**SET)
    @given(good=st.lists(words.filter(bool), min_size=1, max_size=3), bad=st.sampled_from([
        {'events': [{'text': 'x', 'kind': 'nonsense'}]},
        {'items': [{'ws_id': 999999, 'title': 't'}]},
        {'workstreams': [{'id': 1, 'set': {'priority': 'P9'}}]},
        {'sessions': [{'tokens': 1}]},
        {'events': [5]}, {'items': ['x']}, {'messages': [None]}, {'deploys': [[]]}, {'runs': [1.5]}, {'sessions': [{}]},
        {'workstreams': [{'id': [1], 'set': {}}]}]))
    def test_good_then_bad_rolls_back(self, good, bad):
        data = {'workstreams': [{'id': 5000 + i, 'set': {'title': g}} for i, g in enumerate(good)]}
        for k, v in bad.items():
            data[k] = v
        self.assertFalse(self.run_ingest(data))
        self.assertIsNone(self.db.execute('SELECT 1 FROM workstreams WHERE id>=5000').fetchone())

    @settings(**SET)
    @given(titles=st.lists(text.filter(lambda s: s != ''), min_size=1, max_size=4))
    def test_valid_ingest_lands_verbatim_and_is_idempotent_on_title(self, titles):
        for sql in ('DELETE FROM events WHERE ws_id=7001', 'DELETE FROM items WHERE ws_id=7001', 'DELETE FROM workstreams WHERE id=7001'):
            self.db.execute(sql)
        data = {'workstreams': [{'id': 7001, 'set': {'title': titles[0]}}],
                'items': [{'ws_id': 7001, 'title': t} for t in titles]}
        self.assertTrue(self.run_ingest(data))
        self.assertEqual(self.db.execute('SELECT title FROM workstreams WHERE id=7001').fetchone()[0], titles[0])
        n1 = self.db.execute('SELECT COUNT(*) FROM items WHERE ws_id=7001').fetchone()[0]
        self.assertTrue(self.run_ingest(data))
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM items WHERE ws_id=7001').fetchone()[0], n1)
        self.assertEqual({r[0] for r in self.db.execute('SELECT title FROM items WHERE ws_id=7001')}, set(titles))

    @settings(**SET)
    @given(data=json_any)
    def test_ingest_file_command_never_crashes(self, data):
        p = os.path.join(self.tmp, 'in.json')
        with open(p, 'w') as f:
            json.dump(data, f)
        code, _, err = self.cli(['ingest', p, '--no-render'])
        self.assertIn(code, (0, 1, 64), err)
        self.assertNotIn('Traceback', err)


class TestSetAdd(Env):
    @settings(**SET)
    @given(title=text.filter(lambda s: s != ''), extra=text)
    def test_add_and_set_store_values_verbatim(self, title, extra):
        before = schema_names(self.db)
        code, out, err = self.cli(['add', 'ws', title, 'next_step=' + extra])
        self.assertIn(code, (0, 1, 64), err)
        if code == 0:
            wid = int(out.split()[-1])
            r = self.db.execute('SELECT title, next_step FROM workstreams WHERE id=?', (wid,)).fetchone()
            self.assertEqual(r[0], title)
            self.assertEqual(r[1], extra if extra != '' else None)
            code, _, err = self.cli(['set', str(wid), 'status_text=' + extra, 'waiting_on=' + title])
            self.assertIn(code, (0, 1, 64), err)
            self.assertEqual(self.db.execute('SELECT waiting_on FROM workstreams WHERE id=?', (wid,)).fetchone()[0], title)
        self.assertEqual(schema_names(self.db), before)

    @settings(**SET)
    @given(argv=st.lists(text, max_size=6), cmd=st.sampled_from(['add', 'set', 'done', 'park', 'unpark', 'event', 'ls', 'show',
                                                                  'q', 'search', 'export', 'render', 'ingest', 'stats']))
    def test_any_args_never_crash_a_command(self, argv, cmd):
        before = schema_names(self.db)
        if cmd == 'render':
            argv = ['--out', os.path.join(self.tmp, 'T.md')]
        if cmd == 'ingest':
            argv = [os.path.join(self.tmp, 'missing.json')]
        code, out, err = self.cli([cmd] + argv)
        self.assertIn(code, (0, 1, 64), err)
        self.assertNotIn('Traceback', err)
        self.assertEqual(schema_names(self.db), before)

    @settings(**SET)
    @given(field=text, value=text)
    def test_random_field_names_are_rejected_or_valid(self, field, value):
        code, _, err = self.cli(['add', 'ws', 'probe', '%s=%s' % (field.replace('=', ''), value)])
        self.assertIn(code, (0, 1, 64), err)
        if code == 0:
            self.assertIn(field.replace('=', '').strip(), cli.cols(self.db, 'workstreams'))

    @settings(**SET)
    @given(q=text)
    def test_search_and_views_survive_hostile_text(self, q):
        self.cli(['add', 'ws', 'needle ' + q])
        code, _, err = self.cli(['search', q])
        self.assertIn(code, (0, 1, 64), err)
        for v in cli.view_names():
            code, _, err = self.cli(['q', v])
            self.assertEqual(code, 0, err)

    @settings(**SET)
    @given(q=text)
    def test_search_with_a_fact_never_raises(self, q):
        db = self.db
        db.execute("INSERT INTO facts(part,kind,text,proof) SELECT 'P','learned','needle fact text','p' WHERE NOT EXISTS (SELECT 1 FROM facts)")
        self.assertIsInstance(cli.do_search(db, q), list)

    @settings(**SET)
    @given(who=text.filter(lambda s: s.strip() != '' and '\x00' not in s))
    def test_like_metacharacters_in_me_match_literally(self, who):
        cfg = dict(self.CFG, me=who)
        with open(self.cfg_file, 'w') as f:
            json.dump(cfg, f)
        os.utime(self.cfg_file, ns=(0, __import__('time').time_ns()))
        try:
            me = cli.me()
            self.cli(['add', 'ws', 'mine', 'waiting_on=' + me, 'priority=P1'])
            wid = self.db.execute('SELECT MAX(id) FROM workstreams').fetchone()[0]
            ids = {r['ws_id'] for r in cli.run_view(self.db, 'needs_me') if r['kind'] == 'ws'}
            self.assertIn(wid, ids)
            other = '\u03a9\u03a9-nobody'
            self.cli(['add', 'ws', 'other', 'waiting_on=' + other, 'priority=P1'])
            wid2 = self.db.execute('SELECT MAX(id) FROM workstreams').fetchone()[0]
            if me.lower() not in other.lower():
                self.assertNotIn(wid2, {r['ws_id'] for r in cli.run_view(self.db, 'needs_me') if r['kind'] == 'ws'})
        finally:
            with open(self.cfg_file, 'w') as f:
                json.dump(self.CFG, f)
            os.utime(self.cfg_file, ns=(0, __import__('time').time_ns()))


class TestMeValue(Env):
    def test_nul_in_me_is_rejected(self):
        for k in ('me', 'product_name'):
            with open(self.cfg_file, 'w') as f:
                json.dump({k: 'a\x00b'}, f)
            os.utime(self.cfg_file, ns=(0, __import__('time').time_ns()))
            try:
                with self.assertRaises(cli.TrkError):
                    cli.config()
            finally:
                with open(self.cfg_file, 'w') as f:
                    json.dump(self.CFG, f)
                os.utime(self.cfg_file, ns=(0, __import__('time').time_ns() + 1))


class TestRender(Env):
    @settings(**SET)
    @given(rows=st.lists(st.fixed_dictionaries({'title': text.filter(lambda s: s != ''), 'next_step': text, 'waiting_on': text,
                                                'category': st.sampled_from(['Product', 'Engineering', 'People', '']),
                                                'status': st.sampled_from(cli.ENUMS[('workstreams', 'status')])}), max_size=6))
    def test_render_on_random_boards(self, rows):
        for r in rows:
            self.cli(['add', 'ws', r['title'], 'next_step=' + r['next_step'], 'waiting_on=' + r['waiting_on'],
                      'category=' + r['category'], 'status=' + r['status']])
        out = cli.render_text(self.db)
        self.assertTrue(out.startswith('# Work tracker\n'))
        self.assertTrue(out.endswith('\n'))
        for line in out.split('\n'):
            self.assertNotIn('\r', line)
            if line.startswith('| ') and not line.startswith('| #'):
                cells = re.split(r'(?<!\\)\|', line)
                self.assertGreaterEqual(len(cells), 9, line)

    def test_render_command_writes_file(self):
        p = os.path.join(self.tmp, 'R.md')
        code, _, err = self.cli(['render', '--out', p])
        self.assertEqual(code, 0, err)
        with open(p, encoding='utf-8') as f:
            self.assertTrue(f.read().startswith('# Work tracker'))


class TestDemo(unittest.TestCase):
    def test_demo_runs_on_arbitrary_config_lists(self):
        tmp = tempfile.mkdtemp(prefix='trk-demo-')
        saved = (cli.DB, cli.CONFIG_FILE)
        try:
            cfg = os.path.join(tmp, 'c.json')
            with open(cfg, 'w') as f:
                json.dump({'me': 'Q', 'categories': ['Only'], 'sources': ['zz'], 'approval_types': ['yy']}, f)
            cli.DB, cli.CONFIG_FILE = os.path.join(tmp, 'd.db'), cfg
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main(['init']), 0)
                self.assertEqual(cli.main(['demo']), 0)
            db = cli.connect()
            self.assertEqual({r[0] for r in db.execute('SELECT DISTINCT category FROM workstreams')}, {'Only'})
            db.close()
        finally:
            cli.DB, cli.CONFIG_FILE = saved
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
