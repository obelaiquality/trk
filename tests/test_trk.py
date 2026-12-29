"""trk tests. Run: python3 -m unittest discover -s tests   (temp db, no network, a few seconds)."""
import contextlib, http.client, io, json, os, re, shutil, subprocess, sys, tempfile, time, unittest

REAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REAL)
TRK = os.path.join(REAL, 'bin', 'trk')
os.environ['XDG_CONFIG_HOME'] = tempfile.mkdtemp(prefix='trk-xdg-')  # trk init records a default tracker: never the real one
__import__('atexit').register(shutil.rmtree, os.environ['XDG_CONFIG_HOME'], True)
os.environ.pop('TRK_DB', None)
from trk import cli as trk_cli  # noqa: E402


def jdump(obj, path):
    with open(path, 'w') as f:
        json.dump(obj, f)


class Base(unittest.TestCase):
    ME = 'Alex'
    DEMO = True

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='trk-test-')
        cls.root = os.path.join(cls.tmp, 'root')   # the database folder: drafts and notes resolve against it
        os.makedirs(cls.root)
        cls.db = os.path.join(cls.root, 'test.db')
        cls.cfg_path = os.path.join(cls.tmp, 'config.json')
        jdump({'me': cls.ME}, cls.cfg_path)
        cls.env = dict(os.environ, TRK_DB=cls.db, TRK_CONFIG=cls.cfg_path, TRK_ACTOR='tester')
        cls.env.pop('TRK_ME', None)
        cls.saved = {k: os.environ.get(k) for k in ('TRK_ACTOR', 'TRK_CONFIG', 'TRK_DB', 'TRK_ME')}
        os.environ['TRK_ACTOR'] = 'tester'
        os.environ['TRK_CONFIG'] = cls.cfg_path
        os.environ.pop('TRK_ME', None)
        os.environ.pop('TRK_DB', None)
        cls.m = trk_cli
        cls.m.DB, cls.m.CONFIG_FILE = cls.db, None
        cls.m._cols_cache.clear()
        cls.run_cli('init')
        if cls.DEMO:
            cls.demo_out = cls.run_cli('demo')[1]

    @classmethod
    def tearDownClass(cls):
        for k, v in cls.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        cls.m.DB = cls.m.CONFIG_FILE = None
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def run_cli(cls, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cls.m.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def config(self, **cfg):
        jdump(cfg, self.cfg_path)

    def q(self, sql, *p):
        db = self.m.connect()
        try:
            return [dict(r) for r in db.execute(sql, p)]
        finally:
            db.close()

    def mkws(self, title, **f):
        out = self.run_cli('add', 'ws', title, *['%s=%s' % kv for kv in f.items()])
        self.assertEqual(out[0], 0, out[2])
        return int(re.search(r'(\d+)\s*$', out[1].strip()).group(1))


class TestDemo(Base):
    def test_demo_fills_a_full_board(self):
        self.assertIn('demo board', self.demo_out)
        n = self.q('SELECT count(*) n FROM workstreams')[0]['n']
        self.assertGreaterEqual(n, 12)
        cats = {r['category'] for r in self.q('SELECT DISTINCT category FROM workstreams')}
        self.assertEqual(cats, set(self.m.DEFAULT_CATEGORIES))
        for t in ('items', 'messages', 'approvals', 'decisions', 'events', 'sessions', 'risks', 'commitments', 'deploys'):
            self.assertGreater(self.q('SELECT count(*) n FROM %s' % t)[0]['n'], 0, t)
        self.assertGreater(self.q('SELECT sum(ai_cost_usd) s FROM workstreams')[0]['s'], 0)
        self.assertTrue(self.q("SELECT 1 FROM messages WHERE status='draft'"))
        self.assertTrue(self.q("SELECT 1 FROM approvals WHERE status='pending'"))
        for rel in ('drafts/billing-legal-ping.md',):
            self.assertTrue(os.path.isfile(os.path.join(self.root, rel)))

    def test_demo_is_visible_in_views_and_render(self):
        nm = json.loads(self.run_cli('q', 'needs_me', '--json')[1])
        self.assertTrue(nm)
        out = os.path.join(self.root, 'render.md')
        self.assertEqual(self.run_cli('render', '--out', out)[0], 0)
        with open(out, encoding='utf-8') as f:
            text = f.read()
        self.assertTrue(text.startswith('# Work tracker'))
        self.assertIn('## Needs Alex now', text)
        self.assertIn('Snapshot:', text)
        heads = re.findall(r'^### (.*)$', text, re.M)
        self.assertEqual(heads, [h for h in self.m.DEFAULT_CATEGORIES if h in heads])

    def test_demo_refuses_second_run_unless_forced(self):
        before = self.q('SELECT count(*) n FROM workstreams')[0]['n']
        code, _, err = self.run_cli('demo')
        self.assertEqual(code, 1)
        self.assertIn('--force', err)
        self.assertEqual(self.q('SELECT count(*) n FROM workstreams')[0]['n'], before)
        code, out, err = self.run_cli('demo', '--force')
        self.assertEqual(code, 0, err)
        after = self.q('SELECT count(*) n FROM workstreams')[0]['n']
        self.assertEqual(after, before * 2)
        self.assertIn('with %d workstreams' % after, out)

    def test_demo_in_a_new_dir_via_subprocess(self):
        d = tempfile.mkdtemp(prefix='trk-demo-')
        try:
            env = dict(self.env, TRK_DB=os.path.join(d, 'x.db'))
            demo = subprocess.run([sys.executable, TRK, 'demo'], env=env, capture_output=True, text=True, cwd=d)
            self.assertEqual(demo.returncode, 0, demo.stderr)
            r = subprocess.run([sys.executable, TRK, 'ls', '--all', '--json'], env=env, capture_output=True, text=True, cwd=d)
            self.assertEqual(r.returncode, 0, r.stderr)
            count = len(json.loads(r.stdout))
            self.assertGreaterEqual(count, 12)
            self.assertIn('with %d workstreams' % count, demo.stdout)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_demo_follows_a_custom_config(self):
        d = tempfile.mkdtemp(prefix='trk-demo-')
        try:
            cfg = os.path.join(d, 'c.json')
            jdump({'me': 'Sam', 'categories': ['Alpha', 'Beta'], 'approval_types': ['boss'], 'sources': ['mail'],
                   'channels': ['teams'], 'deploy_methods': ['helm']}, cfg)
            env = dict(self.env, TRK_DB=os.path.join(d, 'x.db'), TRK_CONFIG=cfg)
            r = subprocess.run([sys.executable, TRK, 'demo'], env=env, capture_output=True, text=True, cwd=d)
            self.assertEqual(r.returncode, 0, r.stderr)
            rows = json.loads(subprocess.run([sys.executable, TRK, 'ls', '--all', '--json'], env=env, capture_output=True, text=True, cwd=d).stdout)
            self.assertEqual({w['category'] for w in rows}, {'Alpha', 'Beta'})
        finally:
            shutil.rmtree(d, ignore_errors=True)


class TestConfig(Base):
    DEMO = False

    def setUp(self):
        self.cwd = os.getcwd()
        self.empty = tempfile.mkdtemp(prefix='trk-cwd-')
        os.chdir(self.empty)

    def tearDown(self):
        os.chdir(self.cwd)
        shutil.rmtree(self.empty, ignore_errors=True)
        os.environ['TRK_CONFIG'] = self.cfg_path
        os.environ.pop('TRK_ME', None)

    def test_sources_enabled_is_a_known_key(self):
        self.config(me='Sam', sources_enabled=['chat', 'email'])
        self.assertEqual(self.m.config()['sources_enabled'], ['chat', 'email'])
        for bad in ('chat', [1], ['']):
            self.config(me='Sam', sources_enabled=bad)
            with self.assertRaises(self.m.TrkError) as c:
                self.m.config()
            self.assertIn('sources_enabled must be a list of strings', str(c.exception))
        self.config(me='Sam', nope=1)
        with self.assertRaises(self.m.TrkError) as c:
            self.m.config()
        self.assertIn('sources_enabled', str(c.exception))
        self.config(me='Alex')

    def test_defaults_without_a_config_file(self):
        os.environ.pop('TRK_CONFIG')
        os.environ['TRK_ME'] = 'Jordan'
        c = self.m.config()
        self.assertEqual(c['me'], 'Jordan')
        self.assertEqual(c['product_name'], 'Orchestrator')
        self.assertEqual(c['categories'], ['Product', 'Engineering', 'Operations', 'People', 'Admin'])
        self.assertEqual(c['sources'], ['chat', 'email', 'docs', 'tracker', 'code', 'meeting', 'session', 'me', 'other'])
        self.assertEqual(c['approval_types'], ['legal', 'privacy', 'security', 'manager', 'owner', 'finance', 'other'])
        os.environ.pop('TRK_ME')
        self.assertEqual(self.m.config()['me'], self.m.os_user())

    def test_default_config_file_next_to_the_database(self):
        os.environ.pop('TRK_CONFIG')
        p = os.path.join(os.path.dirname(self.db), 'trk.config.json')
        jdump({'me': 'Priya', 'product_name': 'Priya HQ', 'sources_enabled': ['email']}, p)
        try:
            self.assertEqual((self.m.config()['me'], self.m.config()['product_name']), ('Priya', 'Priya HQ'))
            # a config in the current folder is ignored: the allow-list next to the database cannot be lost or overridden
            jdump({'me': 'Mallory', 'sources_enabled': None}, os.path.join(self.empty, 'trk.config.json'))
            self.assertEqual((self.m.config()['me'], self.m.config()['sources_enabled']), ('Priya', ['email']))
        finally:
            os.remove(p)

    def test_override(self):
        self.config(me='Priya', product_name='Team board', categories=['Alpha', 'Beta'], sources=['mail', 'call'],
                    approval_types=['boss'])
        c = self.m.config()
        self.assertEqual((c['me'], c['product_name'], c['categories'], c['sources'], c['approval_types']),
                         ('Priya', 'Team board', ['Alpha', 'Beta'], ['mail', 'call'], ['boss']))
        self.config(me='Priya')
        self.assertEqual(self.m.config()['categories'], self.m.DEFAULT_CATEGORIES)

    def test_bad_config(self):
        for bad in ({'me': ''}, {'categories': 'x'}, {'categories': []}, {'nope': 1}, {'sources': [1]}):
            self.config(**bad)
            code, _, err = self.run_cli('q', 'needs_me')
            self.assertEqual(code, 1, bad)
            self.assertIn('config', err)
        with open(self.cfg_path, 'w') as f:
            f.write('{not json')
        self.assertEqual(self.run_cli('q', 'needs_me')[0], 1)
        os.environ['TRK_CONFIG'] = os.path.join(self.empty, 'missing.json')
        self.assertEqual(self.run_cli('q', 'needs_me')[0], 1)

    def test_values_checked_against_config_at_write_time(self):
        self.config(me='Alex', categories=['Alpha', 'Beta'], sources=['mail'], approval_types=['boss'])
        self.assertEqual(self.run_cli('add', 'ws', 'ok', 'category=Alpha')[0], 0)
        code, _, err = self.run_cli('add', 'ws', 'bad', 'category=Product')
        self.assertEqual(code, 1)
        self.assertIn('Alpha', err)
        wid = self.q("SELECT id FROM workstreams WHERE title='ok'")[0]['id']
        self.assertEqual(self.run_cli('add', 'item', str(wid), 'i1', 'source=mail')[0], 0)
        self.assertEqual(self.run_cli('add', 'item', str(wid), 'i2', 'source=chat')[0], 1)
        self.assertEqual(self.run_cli('add', 'approval', str(wid), 'item=x', 'approver=Z', 'type=boss')[0], 0)
        self.assertEqual(self.run_cli('add', 'approval', str(wid), 'item=x', 'approver=Z', 'type=legal')[0], 1)
        self.assertEqual(self.run_cli('set', str(wid), 'category=Gamma')[0], 1)
        # no hard-coded CHECK list in the schema for the three configurable enums
        sql = ' '.join(r['sql'] or '' for r in self.q("SELECT sql FROM sqlite_master WHERE type='table'"))
        self.assertNotIn("category IN", sql)
        self.assertNotIn("source IN", sql)
        self.assertNotIn("type IN ('legal'", sql)

    def test_channels_and_deploy_methods_come_from_the_config(self):
        self.config(me='Sam')
        c = self.m.config()
        self.assertEqual((c['channels'], c['deploy_methods']), (self.m.DEFAULT_CHANNELS, self.m.DEFAULT_DEPLOY_METHODS))
        self.assertEqual(self.m.DEFAULT_CHANNELS, ['chat', 'email', 'docs', 'tracker', 'other'])
        self.config(me='Alex', channels=['teams', 'sms'], deploy_methods=['helm', 'manual'])
        wid = self.mkws('Chan')
        self.assertEqual(self.run_cli('add', 'msg', str(wid), 'to=Sam', 'subject=Hi', 'channel=teams')[0], 0)
        code, _, err = self.run_cli('add', 'msg', str(wid), 'to=Sam', 'subject=Hi', 'channel=email')
        self.assertEqual(code, 1)
        self.assertIn('teams, sms', err)
        self.assertEqual(self.run_cli('add', 'deploy', str(wid), 'app=a', 'method=helm')[0], 0)
        code, _, err = self.run_cli('add', 'deploy', str(wid), 'app=a', 'method=merge')
        self.assertEqual(code, 1)
        self.assertIn('helm, manual', err)
        self.assertEqual(self.q("SELECT channel FROM messages")[0]['channel'], 'teams')
        sql = ' '.join(r['sql'] or '' for r in self.q("SELECT sql FROM sqlite_master WHERE type='table'"))
        self.assertNotIn('channel IN', sql)
        self.assertNotIn('method IN', sql)

    def test_bad_channels_and_deploy_methods_config(self):
        for bad in ({'channels': 'x'}, {'channels': []}, {'deploy_methods': [1]}):
            self.config(me='Sam', **bad)
            code, _, err = self.run_cli('q', 'needs_me')
            self.assertEqual(code, 1, bad)
            self.assertIn('config', err)

    def test_v6_database_loses_the_channel_and_method_checks(self):
        import sqlite3
        d = tempfile.mkdtemp(prefix='trk-v6-')
        try:
            path = os.path.join(d, 'old.db')
            db = sqlite3.connect(path)
            ddl = self.m.ddl_v1()  # v1 as shipped before: with the two CHECKs
            self.assertIn('channel TEXT ,', ddl)
            self.assertIn('method TEXT ,', ddl)
            ddl = ddl.replace('channel TEXT ,', "channel TEXT CHECK(channel IS NULL OR channel IN ('chat','email','docs','tracker','other')),")
            ddl = ddl.replace('method TEXT ,', "method TEXT CHECK(method IS NULL OR method IN ('merge','pipeline','manual','other')),")
            db.executescript(ddl)
            db.commit()
            db.close()
            db = sqlite3.connect(path)
            db.execute('PRAGMA foreign_keys=ON')
            for v in range(2, 7):  # up to v6, the last schema that had the CHECKs
                self.m.MIGRATIONS[v](db)
            db.execute('PRAGMA user_version=6')
            db.execute("INSERT INTO workstreams(id, title) VALUES(1,'w')")
            db.execute("INSERT INTO messages(ws_id, channel, subject) VALUES(1,'email','keep')")
            db.execute("INSERT INTO deploys(ws_id, method, app) VALUES(1,'merge','keep')")
            self.assertEqual(db.execute("SELECT count(*) FROM sqlite_master WHERE sql LIKE '%channel IN%'").fetchone()[0], 1)
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT INTO messages(channel) VALUES('teams')")
            db.commit()
            self.m.migrate(db)
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], self.m.SCHEMA_VERSION)
            db.execute("INSERT INTO messages(ws_id, channel, subject) VALUES(1,'teams','new')")
            db.execute("INSERT INTO deploys(ws_id, method, app) VALUES(1,'helm','new')")
            self.assertEqual(db.execute("SELECT subject FROM messages ORDER BY id").fetchall(), [('keep',), ('new',)])
            names = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE tbl_name IN ('messages','deploys')")}
            self.assertTrue({'ix_msg_ws', 'ix_msg_status', 'ix_dy_ws', 'tg_msg_ai', 'tg_msg_au'} <= names, names)
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])
            self.m.migrate(db)  # idempotent
            db.close()
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_owner_defaults_to_configured_me(self):
        self.config(me='Riley')
        wid = self.mkws('Owner default')
        self.run_cli('add', 'item', str(wid), 'mine')
        self.assertEqual(self.q('SELECT owner FROM workstreams WHERE id=?', wid)[0]['owner'], 'Riley')
        self.assertEqual(self.q("SELECT owner FROM items WHERE title='mine'")[0]['owner'], 'Riley')

    def test_needs_me_follows_configured_me(self):
        m, run = self.m, self.run_cli
        self.config(me='Priya')
        a = self.mkws('NM urgent', waiting_on='Priya', priority='P1')
        b = self.mkws('NM other', waiting_on='Alex', priority='P1')
        run('add', 'item', str(b), 'priya item', 'owner=Priya')
        run('add', 'item', str(b), 'alex item', 'owner=Alex')
        run('add', 'approval', str(b), 'item=priya approves', 'approver=Priya', 'type=owner')
        run('add', 'approval', str(b), 'item=alex approves', 'approver=Alex', 'type=owner')
        got = {(r['kind'], r['title']) for r in json.loads(run('q', 'needs_me', '--json')[1])}
        self.assertIn(('ws', 'NM urgent'), got)
        self.assertNotIn(('ws', 'NM other'), got)
        self.assertIn(('item', 'priya item'), got)
        self.assertNotIn(('item', 'alex item'), got)
        self.assertIn(('approval', 'priya approves'), got)
        self.assertNotIn(('approval', 'alex approves'), got)
        wo = {r['title'] for r in json.loads(run('q', 'waiting_on_others', '--json')[1])}
        self.assertNotIn('NM urgent', wo)
        # switch "me": the same rows now show up for Alex
        self.config(me='Alex')
        got = {(r['kind'], r['title']) for r in json.loads(run('q', 'needs_me', '--json')[1])}
        self.assertIn(('ws', 'NM other'), got)
        self.assertIn(('item', 'alex item'), got)
        self.assertNotIn(('ws', 'NM urgent'), got)
        self.assertIn('needs_me', m.view_names())

    def test_like_wildcards_in_me_are_literal(self):
        self.config(me='A_b')
        self.mkws('wild hit', waiting_on='A_b', priority='P1')
        self.mkws('wild miss', waiting_on='AxB', priority='P1')
        titles = {r['title'] for r in json.loads(self.run_cli('q', 'needs_me', '--json')[1])}
        self.assertIn('wild hit', titles)
        self.assertNotIn('wild miss', titles)
        self.config(me='%')
        self.assertNotIn('wild miss', {r['title'] for r in json.loads(self.run_cli('q', 'needs_me', '--json')[1])})

    def test_view_names(self):
        self.assertEqual(sorted(self.m.view_names()), sorted(
            ['needs_me', 'my_backlog', 'due_soon', 'stale', 'waiting_on_others', 'drafts_pending', 'sent_no_reply', 'parked',
             'approvals_pending', 'commitments_open', 'decisions_open', 'cost_by_ws', 'autopilot', 'review_rows', 'checks_due', 'ready', 'backlog', 'unclear']))


class TestCli(Base):
    def test_set_event_done(self):
        self.assertEqual(self.run_cli('set', '4', 'health=amber', 'priority=P1')[0], 0)
        w = self.q('SELECT * FROM workstreams WHERE id=4')[0]
        self.assertEqual((w['health'], w['priority']), ('amber', 'P1'))
        ev = self.q('SELECT * FROM events WHERE ws_id=4 ORDER BY id DESC LIMIT 1')[0]
        self.assertEqual(ev['actor'], 'tester')
        self.assertIn('health', ev['text'])
        self.assertEqual(self.run_cli('event', '4', 'checked with Sam', '--actor', 'sess-x', '--session', 'sess-abc')[0], 0)
        ev = self.q("SELECT * FROM events WHERE ws_id=4 AND kind='note' ORDER BY id DESC LIMIT 1")[0]
        self.assertEqual((ev['actor'], ev['session_id'], ev['text']), ('sess-x', 'sess-abc', 'checked with Sam'))
        code, out, _ = self.run_cli('add', 'item', '4', 'Send the thing', 'priority=P1', 'due=2026-12-03')
        self.assertEqual(code, 0)
        iid = int(out.split()[-1])
        self.assertEqual(self.run_cli('done', 'item:%d' % iid, 'sent')[0], 0)
        it = self.q('SELECT * FROM items WHERE id=?', iid)[0]
        self.assertEqual((it['status'], it['closed_reason'], it['owner']), ('done', 'sent', 'Alex'))
        self.assertTrue(it['closed_at'])
        self.assertEqual(self.q('SELECT kind FROM events WHERE item_id=? ORDER BY id DESC LIMIT 1', iid)[0]['kind'], 'closed')

    def test_unknown_field_hint(self):
        before = self.q('SELECT target_date, priority FROM workstreams WHERE id=4')[0]
        code, _, err = self.run_cli('set', '4', 'priority=P1', 'due=2026-12-31')
        self.assertEqual(code, 1)
        self.assertIn("did you mean 'target_date'", err)
        self.assertIn('fields: ', err)
        self.assertEqual(self.q('SELECT target_date, priority FROM workstreams WHERE id=4')[0], before)
        self.assertIn("did you mean 'status'", self.run_cli('set', '4', 'statuss=done')[2])
        self.assertNotIn('did you mean', self.run_cli('set', '4', 'zzzz=1')[2])
        self.assertEqual(self.run_cli('set', '4', 'target_date=2026-12-31')[0], 0)

    def test_validation(self):
        code, _, err = self.run_cli('set', '4', 'nope=1')
        self.assertEqual(code, 1)
        self.assertIn('unknown field', err)
        self.assertEqual(self.run_cli('set', '4', 'health=purple')[0], 1)
        self.assertEqual(self.run_cli('set', '4', 'target_date=tomorrow')[0], 1)
        self.assertEqual(self.run_cli('set', '4', 'tokens_used=abc')[0], 1)
        self.assertEqual(self.run_cli('set', '9999', 'health=red')[0], 1)
        self.assertEqual(self.run_cli('frobnicate')[0], 64)
        self.assertEqual(self.run_cli('set', '4')[0], 64)
        self.assertEqual(self.run_cli('q', 'nonesuch')[0], 64)
        self.assertEqual(self.run_cli('import')[0], 64)  # no importer command

    def test_deploy_methods_are_generic(self):
        self.assertEqual(self.m.DEFAULT_DEPLOY_METHODS, ['merge', 'pipeline', 'manual', 'other'])
        self.assertEqual(self.run_cli('add', 'deploy', '1', 'app=a', 'method=manual')[0], 0)
        self.assertEqual(self.run_cli('add', 'deploy', '1', 'app=a', 'method=vercel')[0], 1)

    def test_park_unpark(self):
        wid = self.mkws('Park me', category='Admin')
        self.assertEqual(self.run_cli('park', str(wid), 'not now')[0], 0)
        self.assertEqual(self.q('SELECT parked_by FROM workstreams WHERE id=?', wid)[0]['parked_by'], 'Alex')
        self.assertIn('Park me', self.run_cli('q', 'parked')[1])
        self.assertNotIn('Park me', self.run_cli('ls')[1])
        self.assertIn('Park me', self.run_cli('ls', '--all')[1])
        self.run_cli('unpark', str(wid))
        self.assertIn('Park me', self.run_cli('ls')[1])

    def test_views(self):
        self.run_cli('add', 'item', '1', 'Due tomorrow', 'due=%s' % self.m.add_days(1), 'priority=P1')
        self.run_cli('add', 'item', '1', 'Not mine', 'owner=Sam')
        nm = json.loads(self.run_cli('q', 'needs_me', '--json')[1])
        titles = [r['title'] for r in nm]
        self.assertIn('Due tomorrow', titles)
        self.assertNotIn('Not mine', titles)
        self.assertEqual(nm[0]['priority'], 'P1')
        ds = json.loads(self.run_cli('q', 'due_soon', '--json')[1])
        self.assertIn('Due tomorrow', [r['title'] for r in ds])
        st = json.loads(self.run_cli('q', 'stale', '--json')[1])
        self.assertTrue(any(r['kind'] == 'ws' and r['id'] == 6 for r in st))  # the demo's stale workstream
        wo = json.loads(self.run_cli('q', 'waiting_on_others', '--json')[1])
        self.assertTrue(wo)
        self.assertTrue(all('alex' not in (r['waiting_on'] or '').lower() for r in wo))
        dp = json.loads(self.run_cli('q', 'drafts_pending', '--json')[1])
        self.assertTrue(dp)
        self.run_cli('add', 'msg', '1', 'to=Sam', 'channel=chat', 'subject=Hi', 'status=sent')
        snr = json.loads(self.run_cli('q', 'sent_no_reply', '--json')[1])
        self.assertTrue(any(r['subject'] == 'Hi' and r['age_days'] == 0 for r in snr))
        for v in self.m.view_names():
            self.assertEqual(self.run_cli('q', v, '--json')[0], 0, v)
        self.assertEqual(len(self.m.view_names()), 18)

    def test_needs_me_and_my_backlog_definitions(self):
        m, run = self.m, self.run_cli
        cut = m.add_workdays(2)
        far = m.add_days(30)
        urgent = self.mkws('NN urgent P1', waiting_on='Alex', priority='P1')
        dated = self.mkws('NN dated P3', waiting_on='Alex', priority='P3', target_date=m.today())
        review = self.mkws('NN review P3', waiting_on='Alex', priority='P3', next_review=m.add_days(1) if m.add_days(1) <= cut else cut)
        plain = self.mkws('NN plain P3', waiting_on='Alex', priority='P3')
        self.mkws('NN snoozed P1', waiting_on='Alex', priority='P1', next_review=far)
        parked = self.mkws('NN parked P1', waiting_on='Alex', priority='P1')
        run('park', str(parked), 'later')
        self.mkws('NN done P1', waiting_on='Alex', priority='P1', status='done')
        self.mkws('NN other P1', waiting_on='Sam', priority='P1')
        run('add', 'item', str(plain), 'NN my item', 'owner=Alex')
        run('add', 'item', str(plain), 'NN sam item', 'owner=Sam')
        run('add', 'item', str(parked), 'NN parked item', 'owner=Alex')
        run('add', 'msg', str(plain), 'to=Jordan', 'channel=chat', 'subject=NN draft', 'status=draft')
        run('add', 'msg', str(plain), 'to=Jordan', 'channel=chat', 'subject=NN sent', 'status=sent')
        run('add', 'approval', str(plain), 'item=NN approve me', 'approver=Alex', 'type=owner')
        run('add', 'approval', str(plain), 'item=NN approve other', 'approver=Sam', 'type=owner')
        nn = json.loads(run('q', 'needs_me', '--json')[1])
        mb = json.loads(run('q', 'my_backlog', '--json')[1])
        key = lambda rows: {(r['kind'], r['title']) for r in rows}
        nk, bk = key(nn), key(mb)
        for t in ('NN urgent P1', 'NN dated P3', 'NN review P3'):
            self.assertIn(('ws', t), nk)
            self.assertNotIn(('ws', t), bk)
        for t in ('NN plain P3', 'NN snoozed P1'):
            self.assertNotIn(('ws', t), nk)
            self.assertIn(('ws', t), bk)
        for t in ('NN parked P1', 'NN done P1', 'NN other P1'):
            self.assertNotIn(('ws', t), nk | bk)
        self.assertIn(('item', 'NN my item'), nk)
        self.assertNotIn(('item', 'NN sam item'), nk)
        self.assertNotIn(('item', 'NN parked item'), nk)
        self.assertIn(('msg', 'NN draft'), nk)
        self.assertNotIn(('msg', 'NN sent'), nk)
        self.assertIn(('approval', 'NN approve me'), nk)
        self.assertNotIn(('approval', 'NN approve other'), nk)
        self.assertTrue({r['kind'] for r in nn} <= {'ws', 'item', 'msg', 'approval'})
        self.assertTrue(all(r['kind'] == 'ws' for r in mb))
        self.assertEqual({r['id'] for r in mb} & {r['id'] for r in nn if r['kind'] == 'ws'}, set())

    def test_ws_id_on_every_view_and_days(self):
        for v in self.m.view_names():
            for r in json.loads(self.run_cli('q', v, '--json')[1]):
                self.assertIn('ws_id', r, v)
        cost = json.loads(self.run_cli('q', 'cost_by_ws', '--json')[1])
        self.assertTrue(all('days' in r for r in cost))
        self.assertGreater(sum(r['cost_usd'] for r in cost), 0)
        wid = self.mkws('Days check', started_on='2026-11-01', last_activity='2026-11-11')
        get = lambda: [r for r in json.loads(self.run_cli('q', 'cost_by_ws', '--json')[1]) if r['id'] == wid][0]
        self.assertEqual(get()['days'], 10)
        self.run_cli('set', str(wid), 'actual_days=4')
        self.assertEqual(get()['days'], 4)

    def test_search(self):
        r = json.loads(self.run_cli('search', 'Billing', '--json')[1])
        self.assertTrue(r and {'kind', 'ref', 'title', 'snippet'} <= set(r[0]))
        self.assertTrue(any(x['kind'] == 'ws' and x['ref'] == '2' for x in r))
        self.assertEqual(self.run_cli('search', 'ABC-1779 "quoted', '--json')[0], 0)  # hyphen and quote do not break FTS
        self.run_cli('set', '5', 'next_step=zebracrossing unique token')
        r = json.loads(self.run_cli('search', 'zebracrossing', '--json')[1])
        self.assertEqual([x['ref'] for x in r if x['kind'] == 'ws'], ['5'])

    def test_export_redact(self):
        full = json.loads(self.run_cli('export', '--json')[1])
        red = json.loads(self.run_cli('export', '--json', '--redact')[1])
        self.assertIn('details', full['workstreams'][0])
        self.assertTrue(all('details' not in w and not w['parked'] and not w['comms_rules'] for w in red['workstreams']))
        self.assertLess(len(red['workstreams']), len(full['workstreams']))
        self.assertTrue(all('body_path' not in m for m in red['messages']))

    def test_stats(self):
        out = self.run_cli('stats')[1]
        self.assertIn('workstreams', out)
        self.assertIn('db size', out)

    def test_render_is_generic(self):
        out = os.path.join(self.root, 'r2.md')
        self.run_cli('render', '--out', out)
        with open(out, encoding='utf-8') as f:
            first = f.readline()
        self.assertEqual(first.strip(), '# Work tracker')


class TestPaths(Base):
    DEMO = False

    def test_db_and_root_follow_env(self):
        self.m.DB = None
        os.environ['TRK_DB'] = self.db
        try:
            self.assertEqual(self.m.db_path(), os.path.abspath(self.db))
            self.assertEqual(self.m.root_dir(), os.path.dirname(os.path.abspath(self.db)))
        finally:
            os.environ.pop('TRK_DB', None)
            self.m.DB = self.db

    def test_default_db_is_in_the_current_directory(self):
        d = tempfile.mkdtemp(prefix='trk-cwd-')
        cwd = os.getcwd()
        self.m.DB = None
        os.chdir(d)
        try:
            if os.path.exists(self.m.default_file()):
                os.remove(self.m.default_file())  # no default recorded: the old ./tracker.db fallback
            self.assertEqual(os.path.realpath(self.m.db_path()), os.path.realpath(os.path.join(d, 'tracker.db')))
            self.assertEqual(self.run_cli('init')[0], 0)
            self.assertTrue(os.path.exists(os.path.join(d, 'tracker.db')))
        finally:
            os.chdir(cwd)
            self.m.DB = self.db
            shutil.rmtree(d, ignore_errors=True)

    def test_python_module_entry_point(self):
        r = subprocess.run([sys.executable, '-m', 'trk', 'ls', '--json'], env=self.env, cwd=REAL, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), [])
        self.assertEqual(self.m.__file__.endswith('cli.py'), True)
        import trk
        self.assertEqual(trk.__version__, '0.2.0')


class TestIngest(Base):
    def test_ingest_ok_and_rollback(self):
        good = os.path.join(self.tmp, 'good.json')
        jdump({'events': [{'ws_id': 3, 'actor': 'sweep', 'text': 'sweep saw a thing'}],
               'items': [{'ws_id': 3, 'title': 'ingested item', 'priority': 'P2'}],
               'workstreams': [{'id': 3, 'set': {'health': 'red', 'waiting_on': 'Sam'}}],
               'sessions': [{'session_id': 'sess_test1', 'title': 'test session', 'ws_id': 3}],
               'runs': [{'run_id': 'r1', 'ws_id': 3, 'kind': 'agent', 'name': 'x', 'tokens': 10}],
               'deploys': [{'ws_id': 3, 'app': 'a', 'env': 'prd', 'sha': 'abc', 'method': 'merge'}]}, good)
        code, out, err = self.run_cli('ingest', good)
        self.assertEqual(code, 0, err)
        self.assertIn('ingest:', out)
        self.assertEqual(self.q('SELECT health FROM workstreams WHERE id=3')[0]['health'], 'red')
        self.assertTrue(os.path.exists(os.path.join(self.root, 'TRACKER.md')))  # rendered next to the database
        self.assertIn('ingested item', json.dumps(self.q('SELECT title FROM items WHERE ws_id=3')))
        n_ev = self.q('SELECT count(*) n FROM events')[0]['n']
        n_it = self.q('SELECT count(*) n FROM items')[0]['n']
        for bad in ({'events': [{'text': 'would be rolled back'}], 'bogus': []},
                    {'events': [{'text': 'rolled back too'}], 'items': [{'ws_id': 3, 'title': 'x', 'nofield': 1}]},
                    {'items': [{'ws_id': 3, 'title': 'rolled back item'}], 'workstreams': [{'id': 3, 'set': {'health': 'purple'}}]}):
            p = os.path.join(self.tmp, 'bad.json')
            jdump(bad, p)
            code, _, err = self.run_cli('ingest', p)
            self.assertEqual(code, 1)
            self.assertTrue(err.strip())
            self.assertEqual(self.q('SELECT count(*) n FROM events')[0]['n'], n_ev)
            self.assertEqual(self.q('SELECT count(*) n FROM items')[0]['n'], n_it)


class TestApi(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.proc = subprocess.Popen([sys.executable, TRK, 'ui', '--port', '0'], env=cls.env, cwd=cls.tmp, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, text=True)
        line = cls.proc.stdout.readline()
        cls.port = int(re.search(r':(\d+)/', line).group(1))
        cls.cookie = 'trk_%d=%s' % (cls.port, re.search(r'\?t=([A-Za-z0-9_-]+)', line).group(1))

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.stdout.close()
        cls.proc.stderr.close()
        try:
            cls.proc.wait(3)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        super().tearDownClass()

    def req(self, method, path, body=None, headers=None, host=None, auth=True):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        c.putrequest(method, path, skip_host=True)
        c.putheader('Host', host or '127.0.0.1:%d' % self.port)
        if auth:
            c.putheader('Cookie', self.cookie)
        hs = dict(headers or {})
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            hs.setdefault('Content-Type', 'application/json')
            hs['Content-Length'] = str(len(data))
        for k, v in hs.items():
            c.putheader(k, v)
        c.endheaders(data)
        r = c.getresponse()
        raw = r.read()
        c.close()
        try:
            return r.status, json.loads(raw)
        except ValueError:
            return r.status, raw.decode()

    W = {'X-Trk': '1'}

    def test_root_serves_html(self):
        st, body = self.req('GET', '/')
        self.assertEqual(st, 200)
        self.assertIn('<html', body.lower())

    def test_ui_static_root_is_the_package_ui_dir(self):
        self.assertEqual(os.path.realpath(self.m.UI_DIR), os.path.realpath(os.path.join(REAL, 'trk', 'ui')))
        self.assertEqual(self.req('GET', '/ui/%2e%2e/cli.py')[0], 404)
        self.assertEqual(self.req('GET', '/ui/../cli.py')[0], 404)
        self.assertEqual(self.req('GET', '/ui/nope.js')[0], 404)

    def test_board(self):
        t = time.perf_counter()
        st, b = self.req('GET', '/api/board')
        ms = (time.perf_counter() - t) * 1000
        self.assertEqual(st, 200)
        self.assertGreaterEqual(len(b['workstreams']), 12)
        self.assertNotIn('details', b['workstreams'][0])
        self.assertEqual(set(b['counts']), {'by_status', 'by_category', 'by_priority'})
        self.assertEqual(set(b['views']), {'needs_me', 'my_backlog', 'due_soon', 'stale', 'drafts_pending', 'sent_no_reply', 'approvals_pending', 'autopilot'})
        self.assertIn('generated_at', b)
        self.assertEqual(b['needs_cut'], trk_cli.add_workdays(2))  # the page uses the window of trk q needs_me
        self.assertEqual(b['config'], {'me': 'Alex', 'product_name': 'Orchestrator',
                                       'categories': ['Product', 'Engineering', 'Operations', 'People', 'Admin']})
        self.assertLess(ms, 200)

    def test_board_config_follows_the_config_file(self):
        jdump({'me': 'Priya', 'product_name': 'Team HQ', 'categories': ['One', 'Two']}, self.cfg_path)
        try:
            st, b = self.req('GET', '/api/board')
            self.assertEqual(b['config'], {'me': 'Priya', 'product_name': 'Team HQ', 'categories': ['One', 'Two']})
        finally:
            jdump({'me': self.ME}, self.cfg_path)

    def test_ws_views_search(self):
        st, d = self.req('GET', '/api/ws/4')
        self.assertEqual(st, 200)
        for k in ('workstream', 'items', 'messages', 'stakeholders', 'approvals', 'decisions', 'dependencies', 'deploys',
                  'risks', 'commitments', 'sessions', 'events'):
            self.assertIn(k, d)
        self.assertIn('details', d['workstream'])
        self.assertEqual(self.req('GET', '/api/ws/9999')[0], 404)
        st, rows = self.req('GET', '/api/views/parked')
        self.assertEqual(st, 200)
        self.assertIsInstance(rows, list)
        self.assertEqual(self.req('GET', '/api/views/nope')[0], 404)
        self.assertEqual(self.req('GET', '/api/views/needs_me')[0], 200)
        st, r = self.req('GET', '/api/search?q=Billing')
        self.assertTrue(r and set(r[0]) == {'kind', 'ref', 'title', 'snippet'})

    def test_events_endpoint(self):
        st, ev = self.req('GET', '/api/events?limit=5')
        self.assertEqual(st, 200)
        self.assertEqual(len(ev), 5)
        self.assertTrue(all('ws_title' in e for e in ev))
        self.assertEqual([e['id'] for e in ev], sorted((e['id'] for e in ev), reverse=True))
        st, older = self.req('GET', '/api/events?limit=5&before=%d' % ev[-1]['id'])
        self.assertTrue(older and older[0]['id'] < ev[-1]['id'])
        wid = next(e['ws_id'] for e in ev if e['ws_id'])
        st, one = self.req('GET', '/api/events?ws=%d' % wid)
        self.assertTrue(one and all(e['ws_id'] == wid for e in one))
        self.assertEqual(self.req('GET', '/api/events?limit=abc')[0], 400)

    def test_list_endpoint(self):
        for t in ('items', 'messages', 'approvals', 'decisions', 'risks', 'deploys', 'commitments', 'dependencies', 'stakeholders'):
            st, rows = self.req('GET', '/api/list/' + t)
            self.assertEqual(st, 200, t)
            self.assertTrue(rows, t)
            self.assertTrue(all('ws_title' in r for r in rows), t)
        st, rows = self.req('GET', '/api/list/messages?status=draft')
        self.assertTrue(rows and all(r['status'] == 'draft' for r in rows))
        st, rows = self.req('GET', '/api/list/items?ws=4')
        self.assertTrue(rows and all(r['ws_id'] == 4 for r in rows))
        for bad in ('sessions', 'events', 'notes', 'sqlite_master', 'workstreams;drop'):
            self.assertEqual(self.req('GET', '/api/list/' + bad)[0], 404, bad)
        self.assertEqual(self.req('GET', '/api/list/items?status=x%27%20OR%201=1--')[1], [])

    def test_file_endpoint(self):
        base = os.path.join(self.root, 'docs')
        os.makedirs(base, exist_ok=True)
        with open(os.path.join(base, 'ok.md'), 'w') as f:
            f.write('# hello\nbody')
        with open(os.path.join(base, 'bad.py'), 'w') as f:
            f.write('x=1')
        with open(os.path.join(base, 'big.txt'), 'w') as f:
            f.write('x' * (256 * 1024 + 1))
        secret = os.path.join(self.tmp, 'secret.md')
        with open(secret, 'w') as f:
            f.write('secret')
        os.symlink(secret, os.path.join(base, 'link.md'))
        os.symlink(self.tmp, os.path.join(base, 'dirlink'))
        open(os.path.join(self.root, 'TRACKER.md'), 'a').close()
        get = lambda p: self.req('GET', '/api/file?path=' + p.replace(' ', '%20'))
        st, d = get('docs/ok.md')
        self.assertEqual(st, 200)
        self.assertIn('hello', d['text'])
        st, d = get('drafts/billing-legal-ping.md')  # demo drafts resolve relative to the database folder
        self.assertEqual(st, 200)
        self.assertIn('invoice', d['text'])
        self.assertEqual(get('docs/missing.md')[0], 404)
        self.assertEqual(get('docs/bad.py')[0], 403)         # wrong extension
        self.assertEqual(get('docs/big.txt')[0], 403)        # over 256 KB
        self.assertEqual(get('docs/../TRACKER.md')[0], 403)  # traversal to a non-allowed file
        self.assertEqual(get('../secret.md')[0], 403)
        self.assertEqual(get('%2e%2e/secret.md')[0], 403)
        self.assertEqual(get(secret)[0], 403)                # absolute path
        self.assertEqual(get('/etc/passwd')[0], 403)
        self.assertEqual(get('docs/link.md')[0], 403)        # symlink out
        self.assertEqual(get('docs/dirlink/secret.md')[0], 403)
        self.assertEqual(get('')[0], 403)
        self.assertEqual(get('docs')[0], 403)
        self.assertEqual(self.req('GET', '/api/file?path=docs/ok.md', host='evil.example:1')[0], 403)

    def test_post_message_draft(self):
        st, b = self.req('POST', '/api/messages', {'ws_id': 12, 'subject': 'UI draft', 'status': 'draft'}, self.W)
        self.assertEqual(st, 201)
        self.assertEqual((b['subject'], b['status'], b['ws_id']), ('UI draft', 'draft', 12))
        self.assertEqual(self.req('POST', '/api/messages', {'ws_id': 12, 'subject': 'x'})[0], 403)
        self.assertEqual(self.req('POST', '/api/messages', {'ws_id': 12, 'bogus': 1}, self.W)[0], 400)

    def test_patch_with_and_without_header(self):
        st, b = self.req('PATCH', '/api/ws/12', {'health': 'red'})
        self.assertEqual(st, 403)
        self.assertEqual(self.q('SELECT health FROM workstreams WHERE id=12')[0]['health'], 'green')
        st, b = self.req('PATCH', '/api/ws/12', {'health': 'red'}, self.W)
        self.assertEqual(st, 200)
        self.assertEqual(b['health'], 'red')
        self.assertEqual(self.q('SELECT actor FROM events WHERE ws_id=12 ORDER BY id DESC LIMIT 1')[0]['actor'], 'ui')
        self.assertEqual(self.req('PATCH', '/api/ws/12', {'health': 'purple'}, self.W)[0], 400)
        self.assertEqual(self.req('PATCH', '/api/ws/12', {'category': 'Nonexistent'}, self.W)[0], 400)
        self.assertEqual(self.req('PATCH', '/api/ws/12', {'bogus': 1}, self.W)[0], 400)
        self.assertEqual(self.req('PATCH', '/api/ws/9999', {'health': 'red'}, self.W)[0], 404)
        st, _ = self.req('PATCH', '/api/ws/12', {'health': 'green'}, dict(self.W, **{'Content-Type': 'application/x-www-form-urlencoded'}))
        self.assertEqual(st, 415)

    def test_suggestions_api_and_patch_guard(self):
        db = self.m.connect()
        with self.m.Tx(db):
            self.m.create_row(db, 'workstreams', {'id': 900, 'title': 'Autopilot API row', 'last_activity': '2026-01-05', 'priority': 'P1'})
        self.m.tick(db)
        db.close()
        st, rows = self.req('GET', '/api/suggestions')
        self.assertEqual(st, 200)
        mine = [r for r in rows if r['ws_id'] == 900 and r['kind'] == 'stale']
        self.assertEqual(len(mine), 1)
        self.assertEqual((mine[0]['priority'], mine[0]['route_model'], mine[0]['ws_title'], mine[0]['snoozed']), ('P1', 'haiku', 'Autopilot API row', 0))
        self.assertEqual(self.req('GET', '/api/suggestions?status=bogus')[0], 400)
        self.assertEqual(self.req('GET', '/api/suggestions?ws=abc')[0], 400)
        self.assertTrue(all(r['ws_id'] == 900 for r in self.req('GET', '/api/suggestions?ws=900&status=all')[1]))
        self.assertEqual(self.req('GET', '/api/suggestions', host='evil.example:%d' % self.port)[0], 403)
        sid = mine[0]['id']
        self.assertGreater(self.req('GET', '/api/board')[1]['views']['autopilot'], 0)
        self.assertIn(sid, [r['id'] for r in self.req('GET', '/api/views/autopilot')[1]])
        # guards: X-Trk header, Host header, JSON content type
        self.assertEqual(self.req('PATCH', '/api/suggestions/%d' % sid, {'status': 'dismissed'})[0], 403)
        self.assertEqual(self.req('PATCH', '/api/suggestions/%d' % sid, {'status': 'dismissed'}, self.W, host='evil.example')[0], 403)
        self.assertEqual(self.req('PATCH', '/api/suggestions/%d' % sid, {'status': 'dismissed'}, dict(self.W, **{'Content-Type': 'text/plain'}))[0], 415)
        self.assertEqual(self.q('SELECT status FROM suggestions WHERE id=?', sid)[0]['status'], 'open')
        # validation: only status and snooze_until, valid values, known id; no POST or PUT
        self.assertEqual(self.req('PATCH', '/api/suggestions/%d' % sid, {'title': 'x'}, self.W)[0], 400)
        self.assertEqual(self.req('PATCH', '/api/suggestions/%d' % sid, {}, self.W)[0], 400)
        self.assertEqual(self.req('PATCH', '/api/suggestions/%d' % sid, {'status': 'purple'}, self.W)[0], 400)
        self.assertEqual(self.req('PATCH', '/api/suggestions/%d' % sid, {'snooze_until': 'tomorrow'}, self.W)[0], 400)
        self.assertEqual(self.req('PATCH', '/api/suggestions/99999', {'status': 'done'}, self.W)[0], 404)
        self.assertEqual(self.req('POST', '/api/suggestions', {'status': 'done'}, self.W)[0], 405)
        self.assertEqual(self.req('PUT', '/api/suggestions/%d' % sid, {'status': 'done'}, self.W)[0], 405)
        st, b = self.req('PATCH', '/api/suggestions/%d' % sid, {'snooze_until': '2099-01-01'}, self.W)
        self.assertEqual((st, b['snooze_until']), (200, '2099-01-01'))
        self.assertNotIn(sid, [r['id'] for r in self.req('GET', '/api/views/autopilot')[1]])
        self.assertEqual([r['snoozed'] for r in self.req('GET', '/api/suggestions')[1] if r['id'] == sid], [1])
        st, b = self.req('PATCH', '/api/suggestions/%d' % sid, {'status': 'dismissed', 'snooze_until': None}, self.W)
        self.assertEqual((st, b['status'], b['snooze_until']), (200, 'dismissed', None))
        ev = self.q("SELECT actor, ws_id FROM events WHERE text LIKE 'suggestions %d:%%' ORDER BY id DESC LIMIT 1" % sid)[0]
        self.assertEqual((ev['actor'], ev['ws_id']), ('ui', 900))

    def test_tick_endpoint_and_guards(self):
        self.assertEqual(self.req('POST', '/api/tick', {})[0], 403)  # no X-Trk header
        self.assertEqual(self.req('POST', '/api/tick', {}, self.W, host='evil.example:80')[0], 403)
        self.assertEqual(self.req('POST', '/api/tick', {}, dict(self.W, **{'Content-Type': 'text/plain'}))[0], 415)
        self.assertEqual(self.req('POST', '/api/tick', {'x': 1}, self.W)[0], 400)
        self.assertEqual(self.req('PATCH', '/api/tick', {}, self.W)[0], 405)
        st, b = self.req('POST', '/api/tick', {}, self.W)
        self.assertEqual(st, 200)
        for k in ('new', 'reopened', 'still_open', 'expired', 'done', 'open', 'at'):
            self.assertIn(k, b)
        st, bd = self.req('GET', '/api/board')
        self.assertTrue(bd.get('last_tick'))
        self.assertEqual(bd.get('tick_schedule'), 'weekdays at 08:30')
        st, rows = self.req('GET', '/api/views/autopilot')
        self.assertTrue(rows)
        for r in rows:
            self.assertNotIn('1 working days', r['detail'] or '')

    def test_category_icons_endpoint(self):
        body = {'category': 'Admin', 'icon': 'star'}
        self.assertEqual(self.req('PATCH', '/api/category-icons', body)[0], 403)  # no X-Trk header
        self.assertEqual(self.req('PATCH', '/api/category-icons', body, self.W, host='evil.example:80')[0], 403)
        self.assertEqual(self.req('PATCH', '/api/category-icons', body, dict(self.W, **{'Content-Type': 'text/plain'}))[0], 415)
        self.assertEqual(self.req('PATCH', '/api/category-icons', {'category': 'Admin', 'icon': 'folder'}, self.W)[0], 400)  # not an abstract mark
        self.assertEqual(self.req('PATCH', '/api/category-icons', {'icon': 'star'}, self.W)[0], 400)
        self.assertEqual(self.req('PATCH', '/api/category-icons', dict(body, extra=1), self.W)[0], 400)
        self.assertEqual(self.req('POST', '/api/category-icons', body, self.W)[0], 405)
        st, b = self.req('PATCH', '/api/category-icons', body, self.W)
        self.assertEqual((st, b.get('Admin')), (200, 'star'))
        self.assertEqual(self.req('GET', '/api/board')[1]['category_icons'].get('Admin'), 'star')
        st, b = self.req('PATCH', '/api/category-icons', {'category': 'Admin', 'icon': None}, self.W)
        self.assertEqual((st, 'Admin' in b), (200, False))

    def test_board_chips_tokens_and_waiting_reason(self):
        st, b = self.req('GET', '/api/board')
        ws = {w['title']: w for w in b['workstreams']}
        pay = ws['Payments API migration']
        self.assertEqual((pay['waiting_on'], pay['waiting_reason'], pay['wait_people'], pay['wait_me']),
                         ('Priya', 'sandbox credentials from the vendor', ['Priya'], False))
        self.assertTrue(ws['Billing revamp']['wait_me'])
        self.assertEqual(len(ws['Security training compliance']['wait_people']), 4)
        self.assertGreater(ws['Mobile app v2']['tokens'], 0)
        self.assertGreater(ws['Mobile app v2']['cost_usd'], 0)

    def test_host_guard(self):
        self.assertEqual(self.req('GET', '/api/board', host='evil.example:%d' % self.port)[0], 403)
        self.assertEqual(self.req('GET', '/api/board', host='127.0.0.1:1')[0], 403)
        self.assertEqual(self.req('GET', '/api/board', host='localhost:%d' % self.port)[0], 200)
        self.assertEqual(self.req('PATCH', '/api/ws/12', {'health': 'red'}, self.W, host='evil.example')[0], 403)

    def test_origin_guard(self):
        ok = 'http://127.0.0.1:%d' % self.port
        for o in ('http://evil.com', 'null', 'http://127.0.0.1:1', 'https://127.0.0.1:%d' % self.port):
            h = dict(self.W, Origin=o)
            self.assertEqual(self.req('POST', '/api/ws', {'title': 'x', 'category': 'Admin'}, h)[0], 403, o)
        for o in (ok, 'http://localhost:%d' % self.port):
            h = dict(self.W, Origin=o)
            self.assertEqual(self.req('POST', '/api/ws', {'title': 'o', 'category': 'Admin'}, h)[0], 201, o)

    def test_binds_loopback_only(self):
        with open(os.path.join(REAL, 'trk', 'cli.py'), encoding='utf-8') as f:
            src = f.read()
        self.assertIn("ThreadingHTTPServer(('127.0.0.1', port), H)", src)

    def test_create_and_events(self):
        st, w = self.req('POST', '/api/ws', {'title': 'API made', 'category': 'Admin'}, self.W)
        self.assertEqual(st, 201)
        self.assertEqual(w['owner'], 'Alex')
        st, it = self.req('POST', '/api/items', {'ws_id': w['id'], 'title': 'api item', 'priority': 'P2'}, self.W)
        self.assertEqual((st, it['title']), (201, 'api item'))
        st, it2 = self.req('PATCH', '/api/items/%d' % it['id'], {'status': 'done'}, self.W)
        self.assertEqual((st, it2['status']), (200, 'done'))
        st, ev = self.req('POST', '/api/events', {'ws_id': w['id'], 'text': 'from the ui'}, self.W)
        self.assertEqual((st, ev['actor']), (201, 'ui'))
        st, m = self.req('PATCH', '/api/messages/1', {'status': 'approved'}, self.W)
        self.assertEqual((st, m['status']), (200, 'approved'))
        self.assertEqual(self.req('POST', '/api/ws', {'title': 'x'}, None)[0], 403)

    def test_sse_change(self):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=6)
        c.putrequest('GET', '/api/stream', skip_host=True)
        c.putheader('Host', '127.0.0.1:%d' % self.port)
        c.putheader('Cookie', self.cookie)
        c.endheaders()
        r = c.getresponse()
        self.assertEqual(r.getheader('Content-Type'), 'text/event-stream')
        time.sleep(0.3)
        self.assertEqual(subprocess.run([sys.executable, TRK, 'set', '5', 'health=amber'], env=self.env, cwd=self.tmp, capture_output=True).returncode, 0)  # a CLI write
        got = b''
        t0 = time.time()
        while b'event: change' not in got and time.time() - t0 < 4:
            got += r.fp.readline()
        c.close()
        self.assertIn(b'event: change', got)


class TestDemoExtras(Base):
    """trk demo exercises the autopilot, waiting_reason, parked messages, token numbers and routed runs."""

    def test_demo_has_suggestions_after_its_tick(self):
        kinds = {r['kind'] for r in self.q("SELECT kind FROM suggestions WHERE status='open'")}
        self.assertTrue({'stale', 'approved_not_sent', 'no_reply'} <= kinds, kinds)
        self.assertTrue(self.q("SELECT 1 FROM notes WHERE key='last_tick'"))
        self.assertEqual(self.q("SELECT body FROM notes WHERE key='tick_schedule'")[0]['body'], 'weekdays at 08:30')

    def test_demo_rows_for_the_new_columns(self):
        self.assertTrue(self.q("SELECT 1 FROM workstreams WHERE waiting_reason IS NOT NULL AND waiting_on NOT LIKE '%(%'"))
        self.assertGreaterEqual(self.q("SELECT count(*) n FROM messages WHERE status='parked'")[0]['n'], 2)
        self.assertTrue([r for r in json.loads(self.run_cli('q', 'parked', '--json')[1]) if r['kind'] == 'msg'])
        ses = self.q("SELECT * FROM sessions WHERE session_id LIKE 'demo-session-%'")
        self.assertTrue(ses and all(s['tokens'] and s['cost_usd'] and s['model'].startswith('claude-') and not s['uuid'] for s in ses))
        runs = self.q("SELECT * FROM runs WHERE run_id LIKE 'demo-run-%'")
        self.assertTrue(runs and all(r['model'] and r['work_class'] and r['attempt'] for r in runs))
        self.assertTrue({'pass', 'partial'} <= {r['outcome'] for r in runs})

    def test_usage_sync_leaves_demo_sessions_alone(self):
        before = self.q("SELECT session_id, tokens, cost_usd, model FROM sessions ORDER BY session_id")
        home = tempfile.mkdtemp(prefix='trk-home-')
        saved = os.environ.get('HOME')
        os.environ['HOME'] = home
        try:
            code, out, err = self.run_cli('usage-sync', '--json')
        finally:
            os.environ['HOME'] = saved
            shutil.rmtree(home, ignore_errors=True)
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)['sessions'], 0)
        self.assertEqual(self.q("SELECT session_id, tokens, cost_usd, model FROM sessions ORDER BY session_id"), before)

    def test_demo_me_is_alex_without_a_configured_me(self):
        d = tempfile.mkdtemp(prefix='trk-demo-')
        try:
            env = dict(os.environ, TRK_DB=os.path.join(d, 'x.db'), USER='osloginname', LOGNAME='osloginname')
            for k in ('TRK_CONFIG', 'TRK_ME'):
                env.pop(k, None)
            r = subprocess.run([sys.executable, TRK, 'demo'], env=env, capture_output=True, text=True, cwd=d)
            self.assertEqual(r.returncode, 0, r.stderr)
            r = subprocess.run([sys.executable, TRK, 'render', '--out', os.path.join(d, 'T.md')], env=env, capture_output=True, text=True, cwd=d)
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(os.path.join(d, 'T.md'), encoding='utf-8') as f:
                txt = f.read()
            self.assertIn('## Needs Alex now', txt)
            self.assertNotIn('osloginname', txt)
            self.assertNotIn('weekdays at 08:30', txt)  # settings notes are not prose
            r = subprocess.run([sys.executable, TRK, 'ls', '--all', '--json'], env=env, capture_output=True, text=True, cwd=d)
            self.assertNotIn('osloginname', r.stdout)
            # TRK_ME still wins over the stored name
            r = subprocess.run([sys.executable, TRK, 'render', '--out', os.path.join(d, 'T.md')], env=dict(env, TRK_ME='Jordan'),
                               capture_output=True, text=True, cwd=d)
            with open(os.path.join(d, 'T.md'), encoding='utf-8') as f:
                self.assertIn('## Needs Jordan now', f.read())
        finally:
            shutil.rmtree(d, ignore_errors=True)


class TestMePrecedence(Base):
    DEMO = False

    def tearDown(self):
        jdump({'me': self.ME}, self.cfg_path)
        os.environ.pop('TRK_ME', None)
        db = self.m.connect()
        db.execute("DELETE FROM notes WHERE key='me'")
        db.close()

    def test_env_then_config_then_notes_then_os_user(self):
        db = self.m.connect()
        db.execute("INSERT OR REPLACE INTO notes(key, body, ord) VALUES('me', 'Sam', 1)")
        self.assertEqual(self.m.me(db), 'Alex')         # config "me" beats notes
        os.environ['TRK_ME'] = 'Jordan'
        self.assertEqual(self.m.me(db), 'Jordan')       # TRK_ME beats config
        os.environ.pop('TRK_ME')
        jdump({}, self.cfg_path)
        self.assertEqual(self.m.me(db), 'Sam')          # notes beat the OS user
        self.assertEqual(self.m.me(), 'Sam')            # read-only lookup without a connection
        self.assertEqual(self.m.api_board(db)['config']['me'], 'Sam')
        db.execute("DELETE FROM notes WHERE key='me'")
        self.assertEqual(self.m.me(db), self.m.os_user())
        db.close()

    def test_work_classes_config(self):
        jdump({'me': 'Alex', 'work_classes': {'opus': ['docs']}}, self.cfg_path)
        self.assertEqual(self.m.classify('docs'), ('docs', 'opus'))
        self.assertEqual(self.m.classify('triage'), ('triage', 'opus') if 'triage' in self.m.class_table() else (None, 'opus'))
        for bad in ({'gpt': ['x']}, {'opus': 'docs'}, {'opus': [1]}, []):
            jdump({'me': 'Alex', 'work_classes': bad}, self.cfg_path)
            with self.assertRaises(self.m.TrkError):
                self.m.config()


class TestRowCheck(Base):
    """The closed-without-reason warning and the review_rows view, on a fresh empty board per test."""
    DEMO = False

    def setUp(self):
        for ext in ('', '-wal', '-shm'):
            if os.path.exists(self.db + ext):
                os.remove(self.db + ext)
        db = self.m.connect(create=True)
        self.m.migrate(db)
        db.close()
        self.config(me=self.ME)

    def sql(self, q, *p):
        db = self.m.connect()
        try:
            with self.m.Tx(db):
                db.execute(q, p)
        finally:
            db.close()

    def ok(self, *args):
        code, out, err = self.run_cli(*args)
        self.assertEqual(code, 0, err)
        return out, err

    def item(self, ws, title, done=False):
        i = int(self.ok('add', 'item', str(ws), title)[0].split()[-1])
        if done:
            self.ok('done', 'item:%d' % i, 'finished')
        return i

    def review(self):
        return {r['id']: r for r in json.loads(self.ok('q', 'review_rows', '--json')[0])}

    # ---- closed without a reason: a warning, never an error
    def test_set_closed_without_reason_warns_and_still_writes(self):
        w = self.mkws('Taken over')
        out, err = self.ok('set', str(w), 'status=closed')
        self.assertEqual(out, 'ok\n')
        self.assertIn('warning: workstream %d is closed without a status_reason' % w, err)
        self.assertIn('trk set %d status_reason=' % w, err)
        self.assertEqual(self.q('SELECT status FROM workstreams WHERE id=?', w)[0]['status'], 'closed')

    def test_closed_with_reason_or_done_does_not_warn(self):
        w = self.mkws('Superseded')
        self.assertEqual(self.ok('set', str(w), 'status=closed', 'status_reason=Another team owns it now')[1], '')
        w2 = self.mkws('Shipped')
        self.assertEqual(self.ok('done', str(w2), 'Released')[1], '')
        self.assertEqual(self.ok('set', str(w2), 'status=done')[1], '')
        self.assertEqual(self.ok('set', str(w2), 'health=green')[1], '')

    def test_blank_reason_or_old_reason_still_warns(self):
        w = self.mkws('Dropped', status_reason='Blocked on a vendor')  # an old reason is not the reason for the close
        self.assertIn('warning', self.ok('set', str(w), 'status=closed')[1])
        self.assertIn('warning', self.ok('set', str(w), 'status=closed', 'status_reason=  ')[1])

    def test_add_closed_without_reason_warns(self):
        out, err = self.ok('add', 'ws', 'Old idea', 'status=closed')
        w = int(out.split()[-1])
        self.assertIn('warning: workstream %d is closed' % w, err)
        self.assertEqual(self.ok('add', 'ws', 'Old idea 2', 'status=closed', 'status_reason=Dropped')[1], '')
        self.assertEqual(self.ok('add', 'item', str(w), 'an item', 'status=done')[1], '')

    # ---- one set, one event (a duplicate field event was reported on a live board; the write path has one)
    def test_one_set_logs_one_event_and_one_search_row(self):
        w = self.mkws('Row', next_step='A')
        before = self.q('SELECT max(id) m FROM events')[0]['m']
        self.ok('set', str(w), 'next_step=B', 'status=waiting', 'waiting_on=Sam', 'health=amber')
        self.ok('set', str(w), 'next_step=C')
        ev = self.q('SELECT id, kind, text FROM events WHERE id > ? ORDER BY id', before)
        self.assertEqual([e['kind'] for e in ev], ['status', 'field'])
        self.assertEqual([e['text'].count('next_step: ') for e in ev], [1, 1])
        self.assertTrue(ev[0]['text'].startswith('next_step: A -> B; status: in_progress -> waiting'))
        for e in ev:
            self.assertEqual(self.q("SELECT count(*) n FROM search WHERE kind='event' AND ref=?", str(e['id']))[0]['n'], 1)
        shown = [l for l in self.ok('show', str(w))[0].splitlines() if '/field ' in l or '/status ' in l]
        self.assertEqual(len(shown), 2)

    # ---- review_rows
    def test_review_rows_reasons(self):
        idle = self.mkws('Idle row')
        all_done = self.mkws('All items done')
        self.item(all_done, 'a', done=True)
        self.item(all_done, 'b', done=True)
        one_open = self.mkws('One item open')
        self.item(one_open, 'a', done=True)
        self.item(one_open, 'b')
        no_items = self.mkws('Fresh, no items')
        dropped = self.mkws('Items dropped')
        i = self.item(dropped, 'a')
        self.ok('set', 'item:%d' % i, 'status=dropped')
        both = self.mkws('Idle and done')
        self.item(both, 'a', done=True)
        old = self.m.add_days(-10)
        for w in (idle, both):
            self.sql('UPDATE workstreams SET last_activity=? WHERE id=?', old, w)
        self.sql('UPDATE workstreams SET last_activity=? WHERE id=?', self.m.add_days(-7), no_items)  # exactly 7 days: not yet
        r = self.review()
        self.assertEqual(r[idle]['reason'], 'idle')
        self.assertEqual(r[all_done]['reason'], 'items all closed')
        self.assertEqual((r[all_done]['items'], r[all_done]['items_open']), (2, 0))
        self.assertEqual(r[dropped]['reason'], 'items all closed')
        self.assertEqual(r[both]['reason'], 'idle, items all closed')
        self.assertNotIn(one_open, r)
        self.assertNotIn(no_items, r)  # no items is not "every item done"
        self.assertEqual(r[idle]['kind'], 'ws')
        self.assertEqual(r[idle]['ws_id'], idle)

    def test_review_rows_next_step_unchanged(self):
        stuck = self.mkws('Same next step')
        self.ok('set', str(stuck), 'next_step=Ask for the review')
        fresh = self.mkws('New next step')
        self.ok('set', str(fresh), 'next_step=Ship it')
        from_create = self.mkws('Next step set at create', next_step='Write the plan')
        with_status = self.mkws('Changed with a status')
        self.ok('set', str(with_status), 'status=waiting', 'next_step=Wait for the reply')
        blank = self.mkws('No next step')
        old_ts = self.m.add_days(-10) + 'T09:00:00Z'
        self.sql('UPDATE events SET ts=? WHERE ws_id IN (?,?,?)', old_ts, stuck, with_status, blank)
        self.sql('UPDATE workstreams SET created_at=? WHERE id IN (?,?,?,?)', old_ts, stuck, fresh, from_create, blank)
        r = self.review()
        self.assertEqual(r[stuck]['reason'], 'next step unchanged')
        self.assertEqual(r[stuck]['next_step_since'], old_ts[:10])
        self.assertEqual(r[with_status]['reason'], 'next step unchanged')
        self.assertEqual(r[from_create]['reason'], 'next step unchanged')  # no field event: the row's created_at
        self.assertNotIn(fresh, r)  # a recent next_step event wins over an old created_at
        self.assertNotIn(blank, r)
        self.ok('set', str(stuck), 'next_step=Ask again')
        self.assertNotIn(stuck, self.review())

    def test_review_rows_skips_finished_parked_and_snoozed(self):
        ids = {}
        for name, extra in (('done', ['status=done']), ('closed', ['status=closed', 'status_reason=Taken over']),
                            ('snoozed', ['next_review=' + self.m.add_days(3)]), ('due today', ['next_review=' + self.m.today()])):
            ids[name] = self.mkws(name)
            self.ok('set', str(ids[name]), *extra)
        ids['parked'] = self.mkws('parked')
        self.ok('park', str(ids['parked']), 'Not now')
        for w in ids.values():
            self.sql('UPDATE workstreams SET last_activity=? WHERE id=?', self.m.add_days(-30), w)
        r = self.review()
        self.assertEqual(set(r), {ids['due today']})

    def test_review_rows_cli_output(self):
        w = self.mkws('Old row', priority='P1')
        self.sql('UPDATE workstreams SET last_activity=NULL WHERE id=?', w)
        out = self.ok('q', 'review_rows')[0]
        self.assertEqual(out.splitlines()[0].split()[:4], ['kind', 'id', 'ws_id', 'title'])
        self.assertIn('Old row', out)
        self.assertEqual(json.loads(self.ok('q', 'review_rows', '--json')[0])[0]['reason'], 'idle')
        self.assertIn('review_rows', self.run_cli()[2])


class TestRowCheckRefs(TestRowCheck):
    """Generic refs, configured sources (roles, ref patterns, state maps) and evidence. No tool is named in core."""
    SOURCES = ['chat', 'me', {'name': 'tracker_a', 'roles': ['work_items'], 'ref_patterns': ['[A-Z]+-[0-9]+'],
                              'state_map': {'In Progress': 'open', 'Closed': 'done', "Won't do": 'cancelled'}},
               {'name': 'code_host', 'roles': ['changes', 'work_items'], 'ref_patterns': ['#[0-9]+', 'code.example.org'],
                'state_map': {'merged': 'done', 'draft': 'in_review'}},
               {'name': 'mail', 'roles': ['outbound', 'calendar']}]

    def setUp(self):
        super().setUp()
        self.config(me=self.ME, sources=self.SOURCES)

    # these come from the parent class and are not about refs: run them there only
    test_set_closed_without_reason_warns_and_still_writes = test_closed_with_reason_or_done_does_not_warn = None
    test_blank_reason_or_old_reason_still_warns = test_add_closed_without_reason_warns = None
    test_review_rows_reasons = test_review_rows_next_step_unchanged = None
    test_review_rows_skips_finished_parked_and_snoozed = test_review_rows_cli_output = None

    def ingest(self, data, code=0):
        path = os.path.join(self.root, 'ev.json')
        jdump(data, path)
        r = self.run_cli('ingest', path)
        self.assertEqual(r[0], code, r[2])
        return r

    def refs(self, w):
        return self.q('SELECT * FROM refs WHERE ws_id=? ORDER BY id', w)

    # ---- config
    def test_sources_config_names_and_roles(self):
        cfg = self.m.config()
        self.assertEqual(cfg['sources'], ['chat', 'me', 'tracker_a', 'code_host', 'mail'])
        self.assertEqual(self.m.role_sources(), {'outbound': ['mail'], 'work_items': ['tracker_a', 'code_host'],
                                                 'changes': ['code_host'], 'docs': [], 'calendar': ['mail']})
        self.assertEqual([d['hosts'] for d in cfg['source_defs']], [[], ['code.example.org'], []])
        w = self.mkws('Row')
        self.ok('add', 'item', str(w), 'from a source object', 'source=tracker_a')  # object names are item sources too
        self.assertEqual(self.run_cli('add', 'item', str(w), 'x', 'source=nowhere')[0], 1)

    def test_sources_config_errors(self):
        for bad, words in ((['x', {'name': 'x'}], 'listed twice'), ([{'roles': []}], 'needs a name'),
                           ([{'name': 'a', 'roles': ['nope']}], 'roles must be'),
                           ([{'name': 'a', 'ref_patterns': ['(']}], 'not a valid regex'),
                           ([{'name': 'a', 'state_map': {'Shipped': 'finished'}}], 'state_map must map'),
                           ([{'name': 'a', 'colour': 'red'}], 'unknown key'), ([], 'non-empty list'), ([3], 'non-empty list')):
            self.config(me=self.ME, sources=bad)
            code, _, err = self.run_cli('q', 'needs_me')
            self.assertEqual(code, 1, bad)
            self.assertIn(words, err, bad)

    def test_normalise_state(self):
        n = self.m.normalise_state
        self.assertEqual(n('tracker_a', 'done'), 'done')            # a normalised state passes through
        self.assertEqual(n('tracker_a', 'in progress'), 'open')     # case ignored
        self.assertEqual(n('tracker_a', "Won't do"), 'cancelled')
        self.assertEqual(n('tracker_a', 'Triage'), 'unknown')       # not in the map
        self.assertEqual(n('chat', 'Closed'), 'unknown')            # a plain source has no map
        self.assertEqual(n('chat', 'Done'), 'done')                 # ... but the obvious words still read right
        self.assertEqual(n('chat', 'In  review'), 'in_review')
        self.assertEqual(n('code_host', 'Merged'), 'done')          # the map comes first
        self.assertIsNone(n('tracker_a', '  '))

    def test_doctor_lists_roles(self):
        rep = self.m.doctor_report()
        roles = [c for c in rep['checks'] if c['name'] == 'roles'][0]
        self.assertTrue(roles['ok'])
        self.assertIn('work_items: tracker_a, code_host', roles['detail'])
        self.assertIn('docs: no source', roles['detail'])
        self.assertEqual(rep['roles']['changes'], ['code_host'])

    # ---- refs by hand (no connector needed)
    def test_add_and_set_ref_by_hand(self):
        w = self.mkws('Row')
        out = self.ok('add', 'ref', str(w), 'ref=ABC-1', 'kind=work_item', 'state=open', 'source=me')[0]
        rid = int(out.split()[-1])
        r = self.refs(w)[0]
        self.assertRegex(r['checked_at'], r'^\d{4}-\d\d-\d\dT')
        self.sql("UPDATE refs SET checked_at='2026-01-01T00:00:00Z' WHERE id=?", rid)
        self.ok('set', 'ref:%d' % rid, 'state=done')
        r = self.refs(w)[0]
        self.assertEqual(r['state'], 'done')
        self.assertNotEqual(r['checked_at'], '2026-01-01T00:00:00Z')  # a state given is a state checked
        self.assertIn('ref:%d work_item ABC-1 [done]' % rid, self.ok('show', str(w))[0])
        self.assertEqual(self.run_cli('add', 'ref', str(w), 'ref=X', 'state=finished')[0], 1)
        self.assertEqual(self.run_cli('add', 'ref', str(w), 'state=open')[0], 1)  # no ref
        self.assertEqual(self.run_cli('add', 'ref', str(w), 'ref=ABC-1')[0], 1)   # one ref per row

    # ---- evidence
    def test_evidence_with_a_ref_sets_the_ref_and_never_the_row(self):
        w = self.mkws('Row')
        self.ingest({'evidence': [
            {'ws': w, 'role': 'changes', 'source': 'code_host', 'ref': '#12', 'url': 'https://code.example.org/x/12',
             'summary': 'The change is merged', 'proposed_state': 'Merged'},
            {'ws': w, 'role': 'work_items', 'source': 'tracker_a', 'ref': 'ABC-3', 'summary': 'Ticket in triage',
             'proposed_state': 'Triage'}]})
        r = {x['ref']: x for x in self.refs(w)}
        self.assertEqual((r['#12']['kind'], r['#12']['state'], r['#12']['raw_state'], r['#12']['source']),
                         ('change', 'done', 'Merged', 'code_host'))
        self.assertEqual((r['ABC-3']['kind'], r['ABC-3']['state'], r['ABC-3']['raw_state']), ('work_item', 'unknown', 'Triage'))
        shown = self.ok('show', str(w))[0]
        self.assertIn('ABC-3 [unknown: Triage]', shown)   # the tool's own word, so the user can add it to the map
        self.assertIn('#12 [done: Merged]', shown)
        self.assertEqual(self.q('SELECT status FROM workstreams WHERE id=?', w)[0]['status'], 'in_progress')
        notes = [e['text'] for e in self.q("SELECT text FROM events WHERE ws_id=? AND kind='note' ORDER BY id", w)]
        self.assertEqual(notes[0], 'evidence (changes, code_host) #12: The change is merged [done]')
        self.ingest({'evidence': [{'ws': w, 'role': 'work_items', 'source': 'tracker_a', 'ref': 'ABC-3',
                                   'summary': 'Closed now', 'proposed_state': 'closed'}]})
        self.assertEqual([(x['ref'], x['state']) for x in self.refs(w)], [('#12', 'done'), ('ABC-3', 'done')])  # updated, not added

    def test_evidence_without_a_ref_only_proposes(self):
        w = self.mkws('Write-up')
        self.ingest({'evidence': [{'ws': w, 'role': 'outbound', 'source': 'mail', 'summary': 'The user sent the write-up',
                                   'proposed_state': 'done'}]})
        self.assertEqual(self.q('SELECT status FROM workstreams WHERE id=?', w)[0]['status'], 'in_progress')
        self.assertEqual(self.refs(w), [])
        self.assertEqual(self.q("SELECT text FROM events WHERE ws_id=? AND kind='note'", w)[0]['text'],
                         'evidence (outbound, mail): The user sent the write-up; proposed: done')

    def test_evidence_errors_reject_the_whole_file(self):
        w = self.mkws('Row')
        good = {'ws': w, 'role': 'changes', 'source': 'code_host', 'ref': '#1', 'summary': 's', 'proposed_state': 'open'}
        for bad, words in (({'ws': 999}, 'not a workstream id'), ({'ws': '1'}, 'not a workstream id'),
                           ({'role': 'mailbox'}, 'role must be'), ({'source': 'elsewhere'}, 'not in the config sources'),
                           ({'summary': ''}, 'needs summary'), ({'ref': None, 'proposed_state': 'open'}, 'may only propose'),
                           ({'colour': 'red'}, 'unknown evidence field'), ({'ref': 7}, 'must be text')):
            e = dict(good, **bad)
            if e.get('ref') is None:
                e.pop('ref')
            err = self.ingest({'evidence': [good, e]}, code=1)[2]
            self.assertIn(words, err, bad)
        self.assertEqual(self.refs(w), [])

    # ---- review_rows on refs
    def test_review_rows_refs(self):
        closed = self.mkws('Every ref closed')
        mixed = self.mkws('One ref still open')
        stale = self.mkws('Evidence not checked')
        fine = self.mkws('Open ref, checked')
        ev = [{'ws': closed, 'role': 'changes', 'source': 'code_host', 'ref': '#1', 'summary': 's', 'proposed_state': 'merged'},
              {'ws': closed, 'role': 'work_items', 'source': 'tracker_a', 'ref': 'ABC-1', 'summary': 's', 'proposed_state': "won't do"},
              {'ws': mixed, 'role': 'work_items', 'source': 'tracker_a', 'ref': 'ABC-2', 'summary': 's', 'proposed_state': 'Closed'},
              {'ws': mixed, 'role': 'changes', 'source': 'code_host', 'ref': '#2', 'summary': 's', 'proposed_state': 'draft'},
              {'ws': stale, 'role': 'work_items', 'source': 'tracker_a', 'ref': 'ABC-4', 'summary': 's', 'proposed_state': 'In Progress'},
              {'ws': stale, 'role': 'changes', 'source': 'code_host', 'ref': '#4', 'summary': 's', 'proposed_state': 'merged'},
              {'ws': fine, 'role': 'work_items', 'source': 'tracker_a', 'ref': 'ABC-5', 'summary': 's', 'proposed_state': 'In Progress'}]
        self.ingest({'evidence': ev})
        self.sql("UPDATE refs SET checked_at='2026-01-01T00:00:00Z' WHERE ws_id=?", stale)  # the done ref is old too: not stale
        r = self.review()
        self.assertEqual(r[closed]['reason'], 'refs all closed')
        self.assertIsNone(r[closed]['open_refs'])
        self.assertEqual((r[mixed]['reason'], r[mixed]['open_refs']), ('refs partly closed', '#2 (in_review)'))
        self.assertEqual((r[stale]['reason'], r[stale]['open_refs']), ('refs partly closed, ref not checked', 'ABC-4 (open)'))
        self.assertEqual(r[closed]['refs'], 2)
        self.assertNotIn(fine, r)

    def test_export_redact_drops_ref_urls(self):
        w = self.mkws('Row')
        self.ok('add', 'ref', str(w), 'ref=D-1', 'kind=doc', 'url=https://docs.example.org/d1', 'source=me')
        full = json.loads(self.ok('export', '--json')[0])
        red = json.loads(self.ok('export', '--json', '--redact')[0])
        self.assertEqual(full['refs'][0]['url'], 'https://docs.example.org/d1')
        self.assertNotIn('url', red['refs'][0])


class TestAutopilot(Base):
    """tick rules and trk route on small synthetic boards. Today is fixed: Wed 2 Dec 2026. "me" is Alex."""
    DEMO = False
    TODAY = '2026-12-02'

    def setUp(self):
        for ext in ('', '-wal', '-shm'):
            if os.path.exists(self.db + ext):
                os.remove(self.db + ext)
        db = self.m.connect(create=True)
        self.m.migrate(db)
        db.close()

    def cli(self, *args):
        return self.run_cli(*args)

    def add(self, table, **f):
        db = self.m.connect()
        try:
            with self.m.Tx(db):
                return self.m.create_row(db, table, f, 'tester')
        finally:
            db.close()

    def sql(self, q, *p):
        db = self.m.connect()
        try:
            cur = db.execute(q, p)
            return [dict(r) for r in cur.fetchall()] if cur.description else None
        finally:
            db.close()

    def tick(self, today=None, dry=False):
        db = self.m.connect()
        try:
            return self.m.tick(db, today or self.TODAY, dry)
        finally:
            db.close()

    def sug(self, key=None):
        rows = self.sql('SELECT * FROM suggestions ORDER BY id')
        return {r['dedupe_key']: r for r in rows} if key is None else next((r for r in rows if r['dedupe_key'] == key), None)

    def keys(self, status='open'):
        return {r['dedupe_key'] for r in self.sql('SELECT dedupe_key FROM suggestions WHERE status=?', status)}

    # ---- schema
    def test_migration_idempotent_and_keeps_data(self):
        self.add('workstreams', id=1, title='keep me')
        self.add('runs', run_id='r0', name='old')
        db = self.m.connect()
        self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], self.m.SCHEMA_VERSION)
        db.execute('PRAGMA user_version=1')
        self.m.migrate(db)  # replays v2 and v3 on a db that already has them
        self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], self.m.SCHEMA_VERSION)
        db.close()
        self.assertEqual(self.sql('SELECT title FROM workstreams')[0]['title'], 'keep me')
        cols = {r['name'] for r in self.sql('PRAGMA table_info(runs)')}
        self.assertTrue({'model', 'work_class', 'attempt', 'outcome'} <= cols)
        with self.assertRaises(self.m.TrkError):
            self.add('runs', run_id='r1', outcome='great')
        self.add('runs', run_id='r2', model='sonnet', work_class='docs', attempt=1, outcome='pass')
        with self.assertRaises(__import__('sqlite3').IntegrityError):
            self.sql("INSERT INTO suggestions(kind,title,dedupe_key,route_model) VALUES('stale','t','k','gpt')")

    def test_old_v1_database_upgrades_with_init(self):
        db = self.m.connect()
        db.execute('PRAGMA user_version=1')
        db.close()
        code, _, err = self.cli('ls')
        self.assertEqual((code, 'trk init' in err), (1, True))
        self.assertEqual(self.cli('init')[1].strip().endswith('(was v1)'), True)
        self.assertEqual(self.cli('ls')[0], 0)

    # ---- rules
    def test_stale(self):
        self.add('workstreams', id=1, title='old', last_activity='2026-11-20')
        self.add('workstreams', id=2, title='fresh', last_activity='2026-11-26')  # 4 working days
        self.add('workstreams', id=3, title='snoozed', last_activity='2026-11-20', next_review='2026-12-10')
        self.add('workstreams', id=4, title='done', last_activity='2026-11-20', status='done')
        self.add('workstreams', id=5, title='snooze over', last_activity='2026-11-20', next_review='2026-12-01')
        r = self.tick()
        self.assertEqual(self.keys(), {'stale:workstreams:1', 'stale:workstreams:5'})
        s = self.sug('stale:workstreams:1')
        self.assertEqual((s['route_model'], s['comms'], s['action']), ('haiku', 0, 'Check the latest state; update the row or park it'))
        self.assertEqual(s['detail'], 'No activity for 8 working days (last 2026-11-20)')
        self.assertEqual(r['new'], 2)

    def test_due_soon_and_overdue(self):
        self.add('workstreams', id=1, title='ws soon', target_date='2026-12-04', last_activity=self.TODAY)
        self.add('workstreams', id=2, title='ws late', target_date='2026-12-01', last_activity=self.TODAY)
        self.add('workstreams', id=3, title='ws far', target_date='2026-12-10', last_activity=self.TODAY)
        self.add('items', ws_id=1, title='soon', due='2026-12-03')
        self.add('items', ws_id=1, title='late', due='2026-11-30')
        self.add('items', ws_id=1, title='far', due='2026-12-09')
        self.add('items', ws_id=1, title='finished', due='2026-11-30', status='done')
        self.tick()
        self.assertEqual(self.keys(), {'due_soon:workstreams:1', 'overdue:workstreams:2', 'due_soon:items:1', 'overdue:items:2'})
        self.assertEqual(self.sug('overdue:items:2')['route_model'], 'sonnet')
        self.assertEqual(self.sug('overdue:items:2')['item_id'], 2)
        self.assertEqual(self.sug('due_soon:items:1')['detail'], 'Due 2026-12-03 (1 working day)')

    def test_blocker_routes_by_priority(self):
        self.add('workstreams', id=1, title='p1', status='blocked', priority='P1', last_activity=self.TODAY)
        self.add('workstreams', id=2, title='p2', status='blocked', priority='P2', last_activity=self.TODAY)
        self.tick()
        self.assertEqual(self.sug('blocker:workstreams:1')['route_model'], 'opus')
        self.assertEqual(self.sug('blocker:workstreams:2')['route_model'], 'sonnet')
        self.assertEqual(self.sug('blocker:workstreams:2')['action'], 'Name who unblocks it and what we ask of them')

    def test_waiting_too_long(self):
        self.add('workstreams', id=1, title='w', status='waiting', waiting_on='Priya', last_activity='2026-11-27')
        self.add('workstreams', id=2, title='mine', status='waiting', waiting_on='Alex', last_activity='2026-11-20')
        self.add('workstreams', id=3, title='recent', status='waiting', waiting_on='Priya', last_activity='2026-12-01')
        self.add('workstreams', id=4, title='nobody', status='waiting', last_activity='2026-11-27')
        self.add('workstreams', id=5, title='in progress', status='in_progress', waiting_on='Priya', last_activity='2026-11-27')
        self.tick()
        k = self.keys() - {x for x in self.keys() if x.startswith('stale')}
        self.assertEqual(k, {'waiting_too_long:workstreams:1'})
        s = self.sug('waiting_too_long:workstreams:1')
        self.assertEqual((s['comms'], s['route_model'], s['action']), (1, 'sonnet', 'Draft a nudge to Priya'))

    def test_nudge_due_and_no_reply(self):
        def mk(sent, **f):  # rows from before next_chase (schema 9): the old spacing rule, which test_replies.py does not repeat
            n = self.sql('SELECT count(*) AS n FROM workstreams')[0]['n'] + 1  # one row each: a newer message to the same person on a row supersedes the older
            self.add('workstreams', id=n, title='w%d' % n, last_activity=self.TODAY)
            i = self.add('messages', ws_id=n, to_person='Priya', subject='s' + sent, status='sent', sent_at=sent + 'T08:00:00Z', **f)
            self.sql('UPDATE messages SET next_chase=NULL WHERE id=?', i)
            return i
        a = mk('2026-11-25')                      # 5 working days, no nudges: nudge_due
        b = mk('2026-12-01')                      # 1 working day: nothing
        c = mk('2026-11-24', nudge_count=3)       # max nudges used: no_reply
        d = mk('2026-11-24', nudge_count=1)
        self.sql("UPDATE messages SET updated_at='2026-12-01T09:00:00Z' WHERE id=?", d)  # nudged yesterday: no_reply (gap too short)
        e = mk('2026-11-24', nudge_count=1)
        self.sql("UPDATE messages SET updated_at='2026-11-26T09:00:00Z' WHERE id=?", e)  # nudged 4 working days ago: nudge_due
        f = mk('2026-11-24')
        self.sql("UPDATE messages SET reply_at='2026-11-30T09:00:00Z' WHERE id=?", f)    # replied: nothing
        self.tick()
        self.assertEqual(self.keys(), {'nudge_due:messages:%d' % a, 'no_reply:messages:%d' % c, 'no_reply:messages:%d' % d, 'nudge_due:messages:%d' % e})
        s = self.sug('nudge_due:messages:%d' % a)
        self.assertEqual((s['comms'], s['route_model'], s['msg_id']), (1, 'sonnet', a))
        self.assertEqual(s['detail'], 'Sent 2026-11-25 to Priya, no reply after 5 working days (0 nudges so far)')
        self.assertEqual(self.sug('no_reply:messages:%d' % c)['comms'], 1)
        self.assertNotIn(b, [self.sug(k)['msg_id'] for k in self.keys()])

    def test_approved_not_sent(self):
        self.add('workstreams', id=1, title='w', last_activity=self.TODAY)
        a = self.add('messages', ws_id=1, to_person='Priya', subject='ready', status='approved')
        self.add('messages', ws_id=1, to_person='Priya', subject='just a draft', status='draft')
        self.tick()
        self.assertEqual(self.keys(), {'approved_not_sent:messages:%d' % a})
        s = self.sug('approved_not_sent:messages:%d' % a)
        self.assertEqual((s['comms'], s['route_model'], s['action']), (1, None, 'Send it (needs you)'))

    def test_approval_stuck(self):
        self.add('workstreams', id=1, title='w', last_activity=self.TODAY)
        a = self.add('approvals', ws_id=1, item='Privacy sign-off', approver='Legal', asked_on='2026-11-26')
        self.add('approvals', ws_id=1, item='recent', approver='Legal', asked_on='2026-12-01')
        self.add('approvals', ws_id=1, item='done', approver='Legal', asked_on='2026-11-01', status='approved')
        self.add('approvals', ws_id=1, item='mine', approver='Alex', asked_on='2026-11-01')
        self.tick()
        self.assertEqual(self.keys(), {'approval_stuck:approvals:%d' % a})
        s = self.sug('approval_stuck:approvals:%d' % a)
        self.assertEqual((s['comms'], s['approval_id'], s['action']), (1, a, 'Draft a nudge to Legal'))

    def test_parked_rows_get_nothing(self):
        self.add('workstreams', id=1, title='parked', parked=1, status='waiting', waiting_on='Priya', last_activity='2026-10-01', target_date='2026-11-01')
        self.add('workstreams', id=2, title='parked status', status='parked', last_activity='2026-10-01')
        self.add('items', ws_id=1, title='late item', due='2026-11-01')
        self.add('messages', ws_id=1, to_person='K', subject='s', status='sent', sent_at='2026-11-01T08:00:00Z')
        self.add('messages', ws_id=1, to_person='K', subject='a', status='approved')
        self.add('approvals', ws_id=1, item='x', approver='Legal', asked_on='2026-11-01')
        r = self.tick()
        self.assertEqual((self.keys(), r['new']), (set(), 0))

    def test_comms_rules_skip_comms_only(self):
        self.add('workstreams', id=1, title='quiet', comms_rules='never mention in messages', status='waiting', waiting_on='Priya',
                 last_activity='2026-11-20', target_date='2026-12-01')
        self.add('messages', ws_id=1, to_person='K', subject='s', status='sent', sent_at='2026-11-20T08:00:00Z')
        self.add('messages', ws_id=1, to_person='K', subject='a', status='approved')
        self.add('approvals', ws_id=1, item='x', approver='Legal', asked_on='2026-11-01')
        self.tick()
        self.assertEqual(self.keys(), {'stale:workstreams:1', 'overdue:workstreams:1'})
        self.assertFalse(any(s['comms'] for s in self.sug().values()))

    def test_thresholds_override_from_notes(self):
        self.add('workstreams', id=1, title='w', last_activity='2026-11-30')  # 2 working days idle
        self.tick()
        self.assertEqual(self.keys(), set())
        self.sql("INSERT INTO notes(key,body,ord) VALUES('autopilot','{\"stale_days\": 1}',99)")
        self.tick()
        self.assertEqual(self.keys(), {'stale:workstreams:1'})
        for bad in ('{"stale_dayz": 1}', 'not json', '[1]', '{"stale_days": -1}', '{"stale_days": true}'):
            self.sql("UPDATE notes SET body=? WHERE key='autopilot'", bad)
            with self.assertRaises(self.m.TrkError):
                self.tick()

    # ---- upsert behaviour
    def test_dedupe_and_event_only_on_change(self):
        self.add('workstreams', id=1, title='w', last_activity='2026-11-01')
        r1 = self.tick()
        ids = [s['id'] for s in self.sug().values()]
        n_ev = self.sql("SELECT count(*) n FROM events WHERE actor='tick'")[0]['n']
        self.assertEqual((r1['new'], n_ev), (1, 1))
        self.assertIsNone(self.sql("SELECT ws_id FROM events WHERE actor='tick'")[0]['ws_id'])
        r2 = self.tick()
        self.assertEqual((r2['new'], r2['still_open'], r2['expired']), (0, 1, 0))
        self.assertEqual([s['id'] for s in self.sug().values()], ids)
        self.assertEqual(self.sql("SELECT count(*) n FROM events WHERE actor='tick'")[0]['n'], 1)  # nothing changed, no event

    def test_expire_when_condition_clears(self):
        self.add('workstreams', id=1, title='w', last_activity='2026-11-01')
        self.add('workstreams', id=2, title='w2', last_activity='2026-11-01')
        self.tick()
        self.sql("UPDATE workstreams SET last_activity=? WHERE id IN (1,2)", self.TODAY)
        self.sql("UPDATE suggestions SET snooze_until='2026-12-20' WHERE dedupe_key='stale:workstreams:2'")
        r = self.tick()
        self.assertEqual(r['expired'], 1)
        self.assertEqual(self.sug('stale:workstreams:1')['status'], 'expired')
        self.assertEqual(self.sug('stale:workstreams:2')['status'], 'open')  # snoozed: left as it is
        self.sql("UPDATE suggestions SET snooze_until='2026-12-01' WHERE dedupe_key='stale:workstreams:2'")
        self.tick()
        self.assertEqual(self.sug('stale:workstreams:2')['status'], 'expired')
        # the condition returns: the expired row reopens, same id
        self.sql("UPDATE workstreams SET last_activity='2026-11-01' WHERE id=1")
        sid = self.sug('stale:workstreams:1')['id']
        self.tick()
        self.assertEqual((self.sug('stale:workstreams:1')['status'], self.sug('stale:workstreams:1')['id']), ('open', sid))

    def test_accepted_becomes_done_when_condition_clears(self):
        self.add('workstreams', id=1, title='w', last_activity='2026-11-01')
        self.tick()
        self.cli('set', 'suggestion:1', 'status=accepted')
        self.assertEqual(self.tick()['new'], 0)                   # accepted: left alone while the condition holds
        self.sql("UPDATE workstreams SET last_activity=?", self.TODAY)
        self.assertEqual(self.tick()['done'], 1)
        self.assertEqual(self.sug('stale:workstreams:1')['status'], 'done')

    def test_snoozed_open_suggestion_stays_open_and_hidden(self):
        self.add('workstreams', id=1, title='w', last_activity='2026-11-01')
        self.tick()
        self.cli('set', 'suggestion:1', 'snooze_until=2099-12-05')
        self.tick()
        self.assertEqual(self.sug('stale:workstreams:1')['status'], 'open')
        rows = json.loads(self.cli('q', 'autopilot', '--json')[1])
        self.assertEqual(rows, [])
        self.cli('set', 'suggestion:1', 'snooze_until=2020-01-01')
        self.assertEqual(len(json.loads(self.cli('q', 'autopilot', '--json')[1])), 1)

    def test_dismissed_stays_dismissed_for_7_days(self):
        self.add('workstreams', id=1, title='w', last_activity='2026-11-01')
        self.tick()
        self.cli('set', 'suggestion:1', 'status=dismissed')
        self.sql("UPDATE suggestions SET updated_at='2026-11-27T10:00:00Z'")
        r = self.tick()  # 5 days after: still held
        self.assertEqual((self.sug('stale:workstreams:1')['status'], r['new'], r['reopened']), ('dismissed', 0, 0))
        r = self.tick('2026-12-04')  # 7 days after the dismissal: may reopen, condition holds
        self.assertEqual((self.sug('stale:workstreams:1')['status'], r['reopened']), ('open', 1))
        # a dismissed row whose condition cleared is left alone
        self.cli('set', 'suggestion:1', 'status=dismissed')
        self.sql("UPDATE workstreams SET last_activity=?", self.TODAY)
        self.sql("UPDATE suggestions SET updated_at='2026-11-01T10:00:00Z'")
        self.tick()
        self.assertEqual(self.sug('stale:workstreams:1')['status'], 'dismissed')

    def test_dry_run_writes_nothing(self):
        self.add('workstreams', id=1, title='w', last_activity='2026-11-01')
        r = self.tick(dry=True)
        self.assertEqual(r['new'], 1)
        self.assertEqual(self.sql('SELECT count(*) n FROM suggestions')[0]['n'], 0)
        self.assertEqual(self.sql("SELECT count(*) n FROM events WHERE actor='tick'")[0]['n'], 0)
        self.assertEqual(self.sql("SELECT count(*) n FROM notes WHERE key='last_tick'")[0]['n'], 0)

    def test_tick_cli_output(self):
        self.add('workstreams', id=1, title='lowly', last_activity='2026-01-01', priority='P3')
        self.add('workstreams', id=2, title='urgent', last_activity='2026-01-01', priority='P1')
        code, out, _ = self.cli('tick', '--dry-run')
        self.assertEqual(code, 0)
        lines = out.strip().splitlines()
        self.assertRegex(lines[0], r'^tick \(dry run\): 2 new, 0 still open, 0 expired')
        self.assertTrue(lines[1].startswith('P1') and 'urgent' in lines[1])
        j = json.loads(self.cli('tick', '--json')[1])
        self.assertEqual((j['new'], len(j['suggestions']), j['suggestions'][0]['priority']), (2, 2, 'P1'))
        self.assertEqual(self.cli('tick', '--bogus')[0], 64)
        self.assertEqual(self.cli('tick', 'extra')[0], 64)

    def test_tick_record_and_json_fields(self):
        self.assertIsNone(json.loads(self.cli('tick', '--json')[1])['last_run'])
        self.assertEqual(self.sql("SELECT count(*) n FROM notes WHERE key='autopilot.last_run'")[0]['n'], 0)
        self.assertEqual(self.cli('tick', '--dry-run', '--record')[0], 64)
        self.assertEqual(self.cli('tick', '--record')[0], 0)
        j = json.loads(self.cli('tick', '--json')[1])
        self.assertRegex(j['last_run'], r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$')
        self.assertIsNone(j['sources_enabled'])
        self.config(me=self.ME, sources_enabled=['chat', 'email'])
        self.assertEqual(json.loads(self.cli('tick', '--json')[1])['sources_enabled'], ['chat', 'email'])
        self.config(me=self.ME)

    def test_render_section(self):
        self.add('workstreams', id=1, title='render me', last_activity='2026-11-01')
        self.tick()
        out = os.path.join(self.root, 'T.md')
        self.assertEqual(self.cli('render', '--out', out)[0], 0)
        with open(out, encoding='utf-8') as fh:
            txt = fh.read()
        self.assertLess(txt.index('## Needs Alex now'), txt.index('## Autopilot suggestions'))
        self.assertLess(txt.index('## Autopilot suggestions'), txt.index('## Workstreams'))
        self.assertIn('Row 1: render me [stale]', txt)
        self.assertNotIn('last_tick', txt)

    # ---- route
    def route(self, text, pri=None, attempt=1):
        db = self.m.connect()
        try:
            return self.m.route(db, text, pri, attempt)[:2]
        finally:
            db.close()

    def test_route_classes(self):
        for model, classes in self.m.DEFAULT_WORK_CLASSES.items():
            for c in classes:
                self.assertEqual(self.route(c)[0], model, c)
        self.assertEqual(self.route('Small_Merge')[0], 'sonnet')
        self.assertEqual(self.route('triage')[0], 'opus')

    def test_route_free_text(self):
        self.assertEqual(self.route('collect the log files and list them')[0], 'haiku')
        self.assertEqual(self.route('draft a nudge to Priya about the invoice')[0], 'sonnet')
        self.assertEqual(self.route('triage the failing C++ build')[0], 'opus')
        self.assertEqual(self.route('design a gate for release spend')[0], 'fable')
        self.assertEqual(self.route('something unclassifiable')[0], 'sonnet')
        self.assertEqual(self.route('')[0], 'sonnet')
        code, out, _ = self.cli('route', 'review', 'the', 'plan', '--json')
        self.assertEqual((code, json.loads(out)['model']), (0, 'opus'))
        self.assertEqual(self.cli('route')[0], 64)
        self.assertEqual(self.cli('route', 'docs', '--pri', 'P9')[0], 64)
        self.assertEqual(self.cli('route', 'docs', '--attempt', '0')[0], 64)
        self.assertEqual(self.cli('route', 'docs', '--attempt', 'x')[0], 64)
        self.assertRegex(self.cli('route', 'docs')[1], r'^sonnet  \S')

    def test_route_keywords_cross_system(self):
        self.assertEqual(self.route('why does the deploy fail across gateway and bot')[0], 'opus')
        for t in ('why is the build slow', 'root cause of the outage', 'the job keeps failing', 'login is broken',
                  'check across the two repos', 'mismatch between api and web', 'a regression in billing', 'flaky integration run'):
            self.assertEqual(self.route(t)[0], 'opus', t)
        for t in ('design a gate for the release', 'add a spend guard', 'release review of the build', 'what mechanism stops this',
                  'review the guard'):
            self.assertEqual(self.route(t)[0], 'fable', t)
        self.assertEqual(self.route('why does the deploy fail across gateway and bot', 'P1', attempt=3)[0], 'fable')
        self.assertEqual(self.route('why does the deploy fail across gateway and bot', 'P2', attempt=3)[0], 'opus')
        self.assertEqual(self.route('root-cause-cross-system')[0], 'fable')  # the exact class name stays fable
        self.assertEqual(self.route('draft a nudge to Priya')[0], 'sonnet')
        self.assertEqual(self.route('read the gateway logs')[0], 'haiku')      # 'gateway' is not 'gate'

    def test_route_escalation(self):
        self.assertEqual(self.route('docs', attempt=2)[0], 'opus')
        self.assertEqual(self.route('read', attempt=2)[0], 'sonnet')
        self.assertEqual(self.route('triage', attempt=2)[0], 'opus')            # fable only for a P1 third attempt
        self.assertEqual(self.route('triage', 'P2', attempt=3)[0], 'opus')
        self.assertEqual(self.route('triage', 'P1', attempt=2)[0], 'opus')
        self.assertEqual(self.route('triage', 'P1', attempt=3)[0], 'fable')
        self.assertEqual(self.route('docs', 'P1', attempt=4)[0], 'fable')
        self.assertIn('attempt 2', self.route('docs', attempt=2)[1])

    def test_route_fable_cap(self):
        self.assertEqual(self.route('gate')[0], 'fable')
        self.add('runs', run_id='f1', model='fable', status='running')
        self.assertEqual(self.route('gate')[0], 'fable')
        self.add('runs', run_id='f2', model='fable', status='running')
        m, why = self.route('gate')
        self.assertEqual((m, why.startswith('fable cap')), ('opus', True))
        self.assertEqual(self.route('triage', 'P1', attempt=3)[0], 'opus')
        self.assertEqual(self.route('docs')[0], 'sonnet')
        self.sql("UPDATE runs SET status='done' WHERE run_id='f2'")
        self.assertEqual(self.route('gate')[0], 'fable')

    def test_route_de_escalation(self):
        for i in range(3):
            self.add('runs', run_id='d%d' % i, model='sonnet', work_class='docs', outcome='pass', started_at='2026-12-0%dT10:00:00Z' % (i + 1))
        m, why = self.route('docs')
        self.assertEqual(m, 'haiku')
        self.assertIn('one tier down', why)
        self.assertEqual(self.route('docs', 'P1')[0], 'sonnet')          # never for a P1
        self.assertEqual(self.route('docs', attempt=2)[0], 'opus')       # a retry escalates, it does not de-escalate
        self.assertEqual(self.route('python')[0], 'sonnet')              # other class: no history
        self.add('runs', run_id='d3', model='sonnet', work_class='docs', outcome='fail', started_at='2026-12-04T10:00:00Z')
        self.assertEqual(self.route('docs')[0], 'sonnet')                # the last 3 are no longer all passes
        for i in range(3):
            self.add('runs', run_id='h%d' % i, model='haiku', work_class='read', outcome='pass', started_at='2026-12-0%dT10:00:00Z' % (i + 1))
        self.assertEqual(self.route('read')[0], 'haiku')                 # never below haiku


class TestWaitingSplit(TestAutopilot):
    """waiting_on 'Name (reason)' -> waiting_on + waiting_reason (schema v3), chip data in /api/board, tick and needs_me."""

    CASES = {
        'Alex (share with Sam)': ('Alex', 'share with Sam'),
        'Alex (approve round 2, image push, PR), Security, Cloud team, IT': ('Alex, Security, Cloud team, IT', 'approve round 2, image push, PR'),
        'Riley (13 rows), PR reviewer, Priya (prod sign-off)': ('Riley, PR reviewer, Priya', 'Riley: 13 rows; Priya: prod sign-off'),
        'Alex (review + send), then Priya': ('Alex, Priya', 'review + send'),
        'Alex (a); Taylor, Jordan, Sam (tags)': ('Alex, Taylor, Jordan, Sam', 'Alex: a; Taylor, Jordan, Sam: tags'),
        'Jordan, Alex': None, 'Priya': None, '': None,
    }

    def test_split_function(self):
        for raw, want in self.CASES.items():
            self.assertEqual(self.m.split_waiting(raw), want, raw)

    def test_migration_splits_existing_rows(self):
        db = self.m.connect()
        for i, raw in enumerate(self.CASES, 1):
            db.execute('INSERT INTO workstreams(id,title,waiting_on) VALUES(?,?,?)', (i, 'r%d' % i, raw or None))
        db.execute('PRAGMA user_version=2')
        db.close()
        db = self.m.connect(create=True)
        self.assertEqual(self.m.migrate(db), 2)
        db.close()
        rows = {r['id']: r for r in self.sql('SELECT * FROM workstreams')}
        for i, (raw, want) in enumerate(self.CASES.items(), 1):
            if want:
                self.assertEqual((rows[i]['waiting_on'], rows[i]['waiting_reason']), want, raw)
            else:
                self.assertEqual((rows[i]['waiting_on'], rows[i]['waiting_reason']), (raw or None, None), raw)
        db = self.m.connect()
        self.m.migrate(db)
        self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], self.m.SCHEMA_VERSION)
        db.close()
        self.assertEqual(self.sql('SELECT waiting_reason FROM workstreams WHERE id=1')[0]['waiting_reason'], 'share with Sam')

    def test_set_and_ingest_accept_waiting_reason(self):
        self.add('workstreams', id=1, title='w')
        self.assertEqual(self.cli('set', '1', 'waiting_on=Priya', 'waiting_reason=prod sign-off')[0], 0)
        self.assertEqual(self.sql('SELECT waiting_on, waiting_reason FROM workstreams')[0], {'waiting_on': 'Priya', 'waiting_reason': 'prod sign-off'})
        path = os.path.join(self.tmp, 'ing.json')
        jdump({'workstreams': [{'id': 1, 'set': {'waiting_reason': 'via ingest'}}]}, path)
        self.assertEqual(self.cli('ingest', path, '--no-render')[0], 0)
        self.assertEqual(self.sql('SELECT waiting_reason FROM workstreams')[0]['waiting_reason'], 'via ingest')

    def test_board_chip_data_and_me(self):
        self.add('workstreams', id=1, title='a', waiting_on='Jordan, Alex', waiting_reason='access decisions')
        self.add('workstreams', id=2, title='b', waiting_on='A, B, C, D, E')
        self.add('workstreams', id=3, title='c')
        self.add('workstreams', id=4, title='d', waiting_on='Alexandra')
        db = self.m.connect()
        board = self.m.api_board(db)
        b = {w['id']: w for w in board['workstreams']}
        self.assertEqual(board['config']['me'], 'Alex')
        self.assertEqual((b[1]['wait_people'], b[1]['wait_me'], b[1]['waiting_reason']), (['Jordan', 'Alex'], True, 'access decisions'))
        self.assertEqual((b[2]['wait_people'], b[2]['wait_me']), (['A', 'B', 'C', 'D', 'E'], False))
        self.assertEqual((b[3]['wait_people'], b[3]['wait_me']), ([], False))
        self.assertEqual(b[4]['wait_me'], False)  # a longer name is not me
        db.close()

    def test_tick_and_needs_me_with_split(self):
        self.add('workstreams', id=1, title='w', status='waiting', waiting_on='Priya', waiting_reason='the grants', last_activity='2026-11-27')
        self.add('workstreams', id=2, title='mine', status='waiting', waiting_on='Alex', waiting_reason='review', priority='P1', last_activity='2026-11-20')
        self.tick()
        s = self.sug('waiting_too_long:workstreams:1')
        self.assertEqual((s['comms'], s['action']), (1, 'Draft a nudge to Priya'))
        self.assertIsNone(self.sug('waiting_too_long:workstreams:2'))
        db = self.m.connect()
        nn = self.m.run_view(db, 'needs_me')
        txt = self.m.render_text(db)
        db.close()
        self.assertEqual([r['id'] for r in nn if r['kind'] == 'ws'], [2])
        self.assertIn('Alex (review)', txt)


class TestUsageSync(TestAutopilot):
    """usage-sync on a temp HOME with fake Claude Code transcripts."""

    def setUp(self):
        super().setUp()
        self.home = os.path.join(self.tmp, 'home')
        shutil.rmtree(self.home, ignore_errors=True)
        self.proj = os.path.join(self.home, '.claude', 'projects', '-p-one')
        os.makedirs(self.proj)
        self._home = os.environ.get('HOME')
        os.environ['HOME'] = self.home

    def tearDown(self):
        if self._home is None:
            os.environ.pop('HOME', None)
        else:
            os.environ['HOME'] = self._home

    def line(self, mid, model, i=0, o=0, cw=0, cr=0, c5=None, c1=None):
        u = {'input_tokens': i, 'output_tokens': o, 'cache_creation_input_tokens': cw, 'cache_read_input_tokens': cr}
        if c5 is not None or c1 is not None:
            u['cache_creation'] = {'ephemeral_5m_input_tokens': c5 or 0, 'ephemeral_1h_input_tokens': c1 or 0}
        return json.dumps({'type': 'assistant', 'message': {'id': mid, 'model': model, 'usage': u}})

    def write(self, rel, lines):
        path = os.path.join(self.proj, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as f:
            f.write('\n'.join(lines) + '\n')
        return path

    def sync(self, *a):
        code, out, err = self.cli('usage-sync', '--json', *a)
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def ses(self, sid='ses_a', uuid='u-1', ws=None, last='2026-12-01'):
        self.add('sessions', session_id=sid, uuid=uuid, ws_id=ws, last_active=last)

    def row(self, sid='ses_a'):
        return self.sql('SELECT * FROM sessions WHERE session_id=?', sid)[0]

    def test_sums_dedupes_and_prices(self):
        self.ses()
        self.write('u-1.jsonl', [
            self.line('m1', 'claude-opus-5-5', i=100, o=10, cw=1000, cr=5000, c5=400, c1=600),
            self.line('m1', 'claude-opus-5-5', i=100, o=50, cw=1000, cr=5000, c5=400, c1=600),   # streamed repeat: counted once, fullest line wins
            self.line('m2', 'claude-sonnet-5-5', i=1000000),
            json.dumps({'type': 'user', 'message': {'content': 'hi'}}),
            self.line('m3', '<synthetic>', i=999),
            '{"usage": not json',
        ])
        r = self.sync()
        want_tok = 100 + 50 + 1000 + 5000 + 1000000
        self.assertEqual(r['tokens'], want_tok)
        opus = (100 * 4 + 50 * 20 + 400 * 5 + 600 * 8 + 5000 * 0.20) / 1e6
        self.assertAlmostEqual(self.row()['cost_usd'], opus + 2.0, places=5)
        self.assertEqual((self.row()['tokens'], self.row()['model']), (want_tok, 'claude-sonnet-5-5'))  # 1 message each: the one with more tokens wins
        self.assertEqual(r['unknown_models'], {})
        self.assertEqual(r['prices_checked'], self.m.PRICES_CHECKED)

    def test_dated_model_ids_use_the_base_price(self):
        self.ses()
        self.write('u-1.jsonl', [self.line('a', 'claude-opus-5-5-20261101', o=1000000)])
        self.sync()
        self.assertAlmostEqual(self.row()['cost_usd'], 20.0, places=5)

    def test_subagent_files_and_shared_ids(self):
        self.ses()
        self.write('u-1.jsonl', [self.line('p1', 'claude-opus-5-5', o=100)])
        self.write('u-1/subagents/workflows/w1/agent-a.jsonl', [self.line('s1', 'claude-haiku-5-5', i=1000000), self.line('p1', 'claude-opus-5-5', o=100)])
        self.write('u-1/agent-b.jsonl', [self.line('s2', 'claude-haiku-5-5', o=2000000)])
        self.write('u-2.jsonl', [self.line('x', 'claude-opus-5-5', o=7)])   # another session's file is not ours
        r = self.sync()
        self.assertEqual(r['tokens'], 100 + 1000000 + 2000000)
        self.assertAlmostEqual(self.row()['cost_usd'], 100 * 20 / 1e6 + 0.10 + 1.0, places=5)
        self.assertEqual(self.row()['model'], 'claude-haiku-5-5')

    def test_unknown_model_counts_tokens_not_cost(self):
        self.ses()
        self.ses('ses_b', 'u-2')
        self.write('u-1.jsonl', [self.line('a', 'claude-mystery-9', i=500, o=500), self.line('b', 'claude-opus-5-5', o=1000000)])
        self.write('u-2.jsonl', [self.line('c', 'claude-mystery-9', i=300)])
        r = self.sync()
        self.assertEqual(r['unknown_models'], {'claude-mystery-9': 1300})
        self.assertEqual(self.row()['tokens'], 1001000)
        self.assertAlmostEqual(self.row()['cost_usd'], 20.0, places=5)       # priced part only
        self.assertEqual((self.row('ses_b')['tokens'], self.row('ses_b')['cost_usd']), (300, None))
        self.assertIn('claude-mystery-9', self.cli('usage-sync')[1])

    def test_idempotent_and_cache_skip(self):
        self.ses()
        path = self.write('u-1.jsonl', [self.line('a', 'claude-opus-5-5', o=1000)])
        r1 = self.sync()
        self.assertEqual((r1['parsed'], r1['cached'], r1['changed']), (1, 0, 1))
        r2 = self.sync()
        self.assertEqual((r2['parsed'], r2['cached'], r2['changed'], r2['tokens'], r2['cost']), (0, 1, 0, r1['tokens'], r1['cost']))
        with open(path, 'a') as f:                                            # file grows: re-read
            f.write(self.line('b', 'claude-opus-5-5', o=500) + '\n')
        r3 = self.sync()
        self.assertEqual((r3['parsed'], r3['tokens']), (1, 1500))
        self.assertEqual(self.row()['tokens'], 1500)
        self.sql("UPDATE sessions SET tokens=1 WHERE session_id='ses_a'")    # a hand edit is repaired from the cache
        self.assertEqual(self.sync()['changed'], 1)
        self.assertEqual(self.row()['tokens'], 1500)
        self.sql("INSERT OR REPLACE INTO notes(key, body, ord) VALUES('prices', ?, 1)", json.dumps({'claude-opus-5-5': {'out': 40}}))
        r4 = self.sync()                                                       # new prices invalidate the cache
        self.assertEqual(r4['parsed'], 1)
        self.assertAlmostEqual(self.row()['cost_usd'], 1500 * 40 / 1e6, places=6)
        for bad in ('not json', '[1]', '{"claude-opus-5-5": {"out": "x"}}', '{"claude-opus-5-5": {"zz": 1}}'):
            self.sql("UPDATE notes SET body=? WHERE key='prices'", bad)
            self.assertEqual(self.cli('usage-sync')[0], 1, bad)

    def test_dry_run_since_and_missing(self):
        self.ses('ses_a', 'u-1', last='2026-12-01')
        self.ses('ses_old', 'u-old', last='2026-06-01')
        self.ses('ses_none', 'u-none', last='2026-12-01')
        self.ses('ses_nouuid', None, last='2026-12-01')
        self.write('u-1.jsonl', [self.line('a', 'claude-opus-5-5', o=10)])
        self.write('u-old.jsonl', [self.line('o', 'claude-opus-5-5', o=10)])
        r = self.sync('--dry-run')
        self.assertEqual((r['sessions'], r['missing'], r['dry_run']), (2, 1, True))
        self.assertIsNone(self.row()['tokens'])
        self.assertEqual(self.sql("SELECT count(*) n FROM notes WHERE key='usage_cache'")[0]['n'], 0)
        r = self.sync('--since', '2026-11-01')
        self.assertEqual((r['sessions'], r['skipped_since']), (1, 1))
        self.assertIsNone(self.row('ses_old')['tokens'])
        self.assertEqual(self.cli('usage-sync', '--since', 'soon')[0], 64)
        self.assertEqual(self.cli('usage-sync', 'extra')[0], 64)

    def test_cost_by_ws_and_board_add_without_double_counting(self):
        self.add('workstreams', id=7, title='seven', tokens_used=100, ai_cost_usd=1.5)
        self.add('workstreams', id=8, title='eight')
        self.ses('ses_a', 'u-1', ws=7)
        self.ses('ses_b', 'u-2', ws=7)
        self.add('runs', run_id='r1', ws_id=7, tokens=1000)
        self.write('u-1.jsonl', [self.line('a', 'claude-opus-5-5', o=1000000)])
        self.write('u-1/subagents/agent-x.jsonl', [self.line('a', 'claude-opus-5-5', o=1000000), self.line('b', 'claude-opus-5-5', o=1000000)])
        self.write('u-2.jsonl', [self.line('c', 'claude-sonnet-5-5', o=1000000)])
        r = self.sync()
        self.assertEqual(r['top_workstreams'][0]['id'], 7)
        out = self.cli('usage-sync')[1]
        self.assertIn('top workstreams by cost:', out)
        self.assertIn('seven', out)
        db = self.m.connect()
        v = {x['id']: x for x in self.m.run_view(db, 'cost_by_ws')}
        self.assertEqual(v[7]['tokens'], 100 + 1000 + 3000000)
        self.assertAlmostEqual(v[7]['cost_usd'], 1.5 + 40 + 10, places=4)
        b = {w['id']: w for w in self.m.api_board(db)['workstreams']}
        db.close()
        self.assertEqual((b[7]['tokens'], b[7]['cost_usd']), (v[7]['tokens'], round(v[7]['cost_usd'], 4)))
        self.assertEqual((b[8]['tokens'], b[8]['cost_usd']), (0, 0))


for _cls in (TestWaitingSplit, TestUsageSync):  # they reuse TestAutopilot's helpers; do not re-run its tests
    for _n in dir(TestAutopilot):
        if _n.startswith('test_') and _n not in _cls.__dict__:
            setattr(_cls, _n, None)


if __name__ == '__main__':
    unittest.main()
