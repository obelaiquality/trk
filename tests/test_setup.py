"""Tests for out-of-the-box setup: tracker discovery, the default file, trk hook --install, trk doctor, the plugin files."""
import contextlib, io, json, os, shutil, stat, sys, tempfile, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
from trk import cli  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix='trk-setup-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, 'home')
        self.xdg = os.path.join(self.tmp, 'xdg')
        os.makedirs(self.home)
        cwd = os.getcwd()
        self.addCleanup(os.chdir, cwd)
        p = mock.patch.dict(os.environ, {'HOME': self.home, 'XDG_CONFIG_HOME': self.xdg})
        p.start()
        self.addCleanup(p.stop)
        for k in ('TRK_DB', 'TRK_CONFIG', 'TRK_ME'):
            os.environ.pop(k, None)
        saved = cli.DB
        cli.DB = None
        self.addCleanup(setattr, cli, 'DB', saved)
        cli._cols_cache.clear()
        cli._config_cache.clear()

    def mkdir(self, *parts):
        d = os.path.join(*parts)
        os.makedirs(d, exist_ok=True)
        return d

    def touch(self, path, text=''):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as f:
            f.write(text)

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(args))
        return code, out.getvalue(), err.getvalue()


class TestDiscovery(Base):
    def test_default_file_location_follows_xdg_then_home(self):
        self.assertEqual(cli.default_file(), os.path.join(self.xdg, 'trk', 'default'))
        del os.environ['XDG_CONFIG_HOME']
        self.assertEqual(cli.default_file(), os.path.join(self.home, '.config', 'trk', 'default'))

    def test_order_override_env_nearest_default_cwd(self):
        work = self.mkdir(self.home, 'proj', 'sub')
        os.chdir(work)
        self.touch(os.path.join(self.home, 'proj', 'tracker.db'))
        dflt = os.path.join(self.tmp, 'elsewhere', 'd.db')
        self.touch(cli.default_file(), dflt + '\n')
        envdb = os.path.join(self.tmp, 'env.db')
        self.assertEqual(cli.db_resolve(), (os.path.join(self.home, 'proj', 'tracker.db'), 'nearest'))
        os.environ['TRK_DB'] = envdb
        self.assertEqual(cli.db_resolve(), (envdb, 'env'))
        cli.DB = os.path.join(self.tmp, 'code.db')
        self.assertEqual(cli.db_resolve(), (cli.DB, 'override'))
        cli.DB = None
        del os.environ['TRK_DB']
        os.remove(os.path.join(self.home, 'proj', 'tracker.db'))
        self.assertEqual(cli.db_resolve(), (dflt, 'default'))
        os.remove(cli.default_file())
        self.assertEqual(cli.db_resolve(), (os.path.join(work, 'tracker.db'), 'cwd'))

    def test_nearest_prefers_the_closest_folder(self):
        a = self.mkdir(self.home, 'a')
        b = self.mkdir(a, 'b')
        self.touch(os.path.join(a, 'tracker.db'))
        self.touch(os.path.join(b, 'tracker.db'))
        os.chdir(b)
        self.assertEqual(cli.find_nearest(), os.path.join(b, 'tracker.db'))

    def test_nearest_stops_at_the_home_folder(self):
        self.touch(os.path.join(self.tmp, 'tracker.db'))  # above home: never reached
        deep = self.mkdir(self.home, 'x', 'y')
        os.chdir(deep)
        self.assertIsNone(cli.find_nearest())
        self.touch(os.path.join(self.home, 'tracker.db'))  # the home folder itself is checked
        self.assertEqual(cli.find_nearest(), os.path.join(self.home, 'tracker.db'))

    def test_nearest_gives_up_after_25_levels(self):
        outside = os.path.join(self.tmp, 'o')  # not under home, so only the level limit applies
        self.touch(os.path.join(outside, 'tracker.db'))
        deep = outside
        for i in range(24):
            deep = os.path.join(deep, 'd%d' % i)
        self.mkdir(deep)
        self.assertEqual(cli.find_nearest(deep), os.path.join(outside, 'tracker.db'))  # 25 folders: found
        self.assertIsNone(cli.find_nearest(self.mkdir(deep, 'one-more')))

    def test_default_must_be_an_absolute_path(self):
        for bad in ('relative/x.db', '', '   \n', '~/x.db'):
            self.touch(cli.default_file(), bad)
            self.assertIsNone(cli.read_default(), repr(bad))
        os.chdir(self.mkdir(self.tmp, 'cwd'))
        self.assertEqual(cli.db_resolve()[1], 'cwd')

    def test_missing_default_file_is_none(self):
        self.assertIsNone(cli.read_default())


class TestInitDefault(Base):
    def test_init_records_the_default_once_with_mode_0600(self):
        a = os.path.join(self.mkdir(self.tmp, 'a'), 'tracker.db')
        b = os.path.join(self.mkdir(self.tmp, 'b'), 'tracker.db')
        os.environ['TRK_DB'] = a
        code, out, err = self.cli('init')
        self.assertEqual(code, 0)
        self.assertIn('default tracker', err)
        self.assertEqual(cli.read_default(), a)
        self.assertEqual(stat.S_IMODE(os.stat(cli.default_file()).st_mode), 0o600)
        os.environ['TRK_DB'] = b
        self.assertEqual(self.cli('init')[0], 0)
        self.assertEqual(cli.read_default(), a)  # first one wins
        self.assertEqual(self.cli('init', '--default')[0], 0)
        self.assertEqual(cli.read_default(), b)
        with open(cli.default_file()) as f:
            self.assertEqual(f.read(), b + '\n')

    def test_init_in_a_fresh_folder_then_commands_work_from_anywhere(self):
        a = os.path.join(self.mkdir(self.tmp, 'a'), 'tracker.db')
        os.environ['TRK_DB'] = a
        self.assertEqual(self.cli('init')[0], 0)
        del os.environ['TRK_DB']
        os.chdir(self.mkdir(self.tmp, 'elsewhere'))
        self.assertEqual(self.cli('add', 'ws', 'From anywhere', '--actor', 't')[0], 0)
        self.assertIn('From anywhere', self.cli('ls')[1])


class TestHookInstall(Base):
    def snippet_commands(self):
        code, out, err = self.cli('hook', '--install')
        self.assertEqual(code, 0)
        hooks = json.loads(out)['hooks']
        return {ev: g[0]['hooks'][0]['command'] for ev, g in hooks.items()}, err

    def test_bare_form_when_default_resolves_and_trk_is_on_the_path(self):
        db = os.path.join(self.mkdir(self.tmp, 'a'), 'tracker.db')
        os.environ['TRK_DB'] = db
        self.cli('init')
        del os.environ['TRK_DB']
        with mock.patch('shutil.which', return_value='/usr/bin/trk'):
            cmds, err = self.snippet_commands()
        self.assertEqual(cmds, {'SessionStart': 'trk hook', 'UserPromptSubmit': 'trk hook'})
        self.assertNotIn('does not exist', err)

    def test_absolute_form_when_trk_is_not_on_the_path(self):
        db = os.path.join(self.mkdir(self.tmp, 'a'), 'tracker.db')
        os.environ['TRK_DB'] = db
        self.cli('init')
        with mock.patch('shutil.which', return_value=None):
            cmds, err = self.snippet_commands()
        for c in cmds.values():
            self.assertTrue(c.startswith('TRK_DB=') and c.endswith(' hook'), c)

    def test_absolute_form_when_TRK_DB_names_another_board(self):
        db = os.path.join(self.mkdir(self.tmp, 'a'), 'tracker.db')
        os.environ['TRK_DB'] = db
        self.cli('init')
        os.environ['TRK_DB'] = os.path.join(self.tmp, 'other.db')
        with mock.patch('shutil.which', return_value='/usr/bin/trk'):
            cmds, err = self.snippet_commands()
        self.assertTrue(all(c.startswith('TRK_DB=') and 'other.db' in c for c in cmds.values()), cmds)

    def test_absolute_form_without_a_default_and_the_missing_warning_stays(self):
        os.environ['TRK_DB'] = os.path.join(self.tmp, 'nope.db')
        with mock.patch('shutil.which', return_value='/usr/bin/trk'):
            cmds, err = self.snippet_commands()
        for c in cmds.values():
            self.assertTrue(c.startswith('TRK_DB='), c)
        self.assertIn('does not exist', err)

    def test_absolute_form_when_the_default_file_points_at_nothing(self):
        self.touch(cli.default_file(), os.path.join(self.tmp, 'gone.db'))
        with mock.patch('shutil.which', return_value='/usr/bin/trk'):
            cmds, err = self.snippet_commands()
        self.assertTrue(all(c.startswith('TRK_DB=') for c in cmds.values()))


class TestDoctor(Base):
    def setUp(self):
        super().setUp()
        self.db = os.path.join(self.mkdir(self.tmp, 'a'), 'tracker.db')
        os.environ['TRK_DB'] = self.db

    def test_no_tracker_fails_with_exit_1(self):
        code, out, err = self.cli('doctor')
        self.assertEqual(code, 1)
        self.assertIn('FAIL tracker', out)
        self.assertIn('does not exist', out)
        self.assertFalse(os.path.exists(self.db))  # read only

    def test_healthy_setup_with_hook_in_user_settings(self):
        self.cli('init')
        self.touch(os.path.join(self.home, '.claude', 'settings.json'), json.dumps(
            {'hooks': {'SessionStart': [{'hooks': [{'type': 'command', 'command': 'trk hook'}]}]}}))
        code, out, err = self.cli('doctor')
        self.assertEqual(code, 0, out)
        for line in ('ok   trk: version', 'ok   tracker: %s (rule 1: TRK_DB is set)' % self.db, 'ok   schema: v%d (current)' % cli.SCHEMA_VERSION,
                     'ok   hook: hook in user settings', 'ok   last session: none yet'):
            self.assertIn(line, out)

    def test_plugin_enabled_counts_as_a_hook(self):
        self.cli('init')
        self.touch(os.path.join(self.home, '.claude', 'settings.json'), json.dumps({'enabledPlugins': {'trk@trk': True}}))
        code, out, err = self.cli('doctor')
        self.assertEqual(code, 0, out)
        self.assertIn('plugin enabled in user settings', out)

    def test_project_settings_hook(self):
        self.cli('init')
        proj = self.mkdir(self.tmp, 'proj')
        self.touch(os.path.join(proj, '.claude', 'settings.json'), json.dumps(
            {'hooks': {'UserPromptSubmit': [{'hooks': [{'command': "TRK_DB=/x/tracker.db '/x/bin/trk' hook"}]}]}}))
        os.chdir(proj)
        code, out, err = self.cli('doctor')
        self.assertEqual(code, 0, out)
        self.assertIn('hook in project settings', out)

    def test_missing_hook_fails(self):
        self.cli('init')
        code, out, err = self.cli('doctor')
        self.assertEqual(code, 1)
        self.assertIn('FAIL hook: not found', out)

    def test_old_schema_fails_and_says_how_to_fix(self):
        import sqlite3
        self.cli('init')
        db = sqlite3.connect(self.db)
        db.execute('PRAGMA user_version=3')
        db.commit()
        db.close()
        code, out, err = self.cli('doctor')
        self.assertEqual(code, 1)
        self.assertIn('FAIL schema: v3, trk expects v%d: run trk init' % cli.SCHEMA_VERSION, out)

    def test_last_session_row(self):
        import sqlite3
        self.cli('init')
        db = sqlite3.connect(self.db)
        db.execute("INSERT INTO sessions(session_id, uuid, state, last_active, link_source) VALUES('11111111-2222-3333-4444-555555555555','11111111-2222-3333-4444-555555555555','active','2026-12-01','key')")
        db.commit()
        db.close()
        out = self.cli('doctor')[1]
        self.assertIn('ok   last session: 11111111, last active 2026-12-01, not linked to an item', out)

    def test_json_shape_and_why(self):
        self.cli('init')
        code, out, err = self.cli('doctor', '--json')
        rep = json.loads(out)
        self.assertEqual(code, 1)  # no hook in this temp HOME
        self.assertEqual(set(rep), {'ok', 'version', 'code', 'tracker', 'hook_tracker', 'roles', 'warnings', 'checks'})
        self.assertEqual(rep['tracker'], {'path': self.db, 'why': 'env'})
        self.assertEqual([c['name'] for c in rep['checks']], ['trk', 'tracker', 'schema', 'hook', 'roles', 'last session', 'tick'])
        for c in rep['checks']:
            self.assertEqual(set(c), {'name', 'ok', 'warn', 'detail'})
        self.assertFalse(rep['ok'])

    def test_says_why_for_nearest_and_default(self):
        self.cli('init')
        del os.environ['TRK_DB']
        os.chdir(os.path.dirname(self.db))
        self.assertEqual(json.loads(self.cli('doctor', '--json')[1])['tracker']['why'], 'nearest')
        os.chdir(self.mkdir(self.tmp, 'other'))
        self.assertEqual(json.loads(self.cli('doctor', '--json')[1])['tracker']['why'], 'default')

    def test_usage_error(self):
        self.assertEqual(self.cli('doctor', 'extra')[0], 64)


class TestPluginFiles(unittest.TestCase):
    def load(self, *parts):
        with open(os.path.join(ROOT, *parts), encoding='utf-8') as f:
            return json.load(f)

    def test_plugin_manifest(self):
        m = self.load('.claude-plugin', 'plugin.json')
        self.assertEqual(m['name'], 'trk')
        self.assertTrue(all(isinstance(m[k], str) for k in ('description', 'license')))
        for p in m['skills']:
            self.assertTrue(p.startswith('./'))
            d = os.path.join(ROOT, p)
            self.assertTrue(os.path.isdir(d))
            self.assertTrue(any(os.path.isfile(os.path.join(d, n, 'SKILL.md')) for n in os.listdir(d)))

    def test_skill_files_name_themselves(self):
        d = os.path.join(ROOT, '.claude', 'skills')
        for n in sorted(os.listdir(d)):
            with open(os.path.join(d, n, 'SKILL.md'), encoding='utf-8') as f:
                head = f.read().split('---')[1]
            self.assertIn('\nname: ' + n + '\n', head)
            self.assertIn('\ndescription: ', head)

    def test_marketplace(self):
        m = self.load('.claude-plugin', 'marketplace.json')
        self.assertEqual(set(m) >= {'name', 'owner', 'plugins'}, True)
        self.assertTrue(m['owner']['name'])
        self.assertEqual([(p['name'], p['source']) for p in m['plugins']], [('trk', './')])
        self.assertEqual(m['plugins'][0]['name'], self.load('.claude-plugin', 'plugin.json')['name'])

    def test_hooks_file(self):
        h = self.load('hooks', 'hooks.json')
        self.assertEqual(list(h), ['hooks'])  # wrapped in a top-level "hooks" key
        self.assertEqual(set(h['hooks']), {'SessionStart', 'UserPromptSubmit'})
        for groups in h['hooks'].values():
            hook = groups[0]['hooks'][0]
            self.assertEqual(hook['type'], 'command')
            self.assertEqual(hook['timeout'], 5)
            self.assertEqual(hook['command'], '"${CLAUDE_PLUGIN_ROOT}"/bin/trk hook')
        self.assertTrue(os.access(os.path.join(ROOT, 'bin', 'trk'), os.X_OK))

    def test_no_private_paths_in_plugin_files(self):
        for f in (('.claude-plugin', 'plugin.json'), ('.claude-plugin', 'marketplace.json'), ('hooks', 'hooks.json')):
            with open(os.path.join(ROOT, *f)) as h:
                text = h.read()
            self.assertNotIn('/Use' + 'rs/', text)
            self.assertNotIn('@', text)


if __name__ == '__main__':
    unittest.main()


class TestHookIgnoresNearest(Base):
    S = '11111111-2222-3333-4444-555555555555'

    def run_hook(self):
        out, err = io.StringIO(), io.StringIO()
        raw = json.dumps({'hook_event_name': 'SessionStart', 'session_id': self.S, 'cwd': os.getcwd()})
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), mock.patch.object(sys, 'stdin', io.StringIO(raw)):
            code = cli.main(['hook'])
        return code, out.getvalue(), err.getvalue()

    def sessions(self, db_file):
        import sqlite3
        db = sqlite3.connect(db_file)
        try:
            return db.execute('SELECT count(*) FROM sessions').fetchone()[0]
        finally:
            db.close()

    def test_a_tracker_db_in_cwd_is_ignored_by_the_hook(self):
        proj = self.mkdir(self.home, 'cloned')
        os.environ['TRK_DB'] = os.path.join(proj, 'tracker.db')
        self.cli('init')  # a database in the cloned folder (this also records it as the default: clear that)
        os.remove(cli.default_file())
        del os.environ['TRK_DB']
        os.chdir(proj)
        self.assertEqual(cli.db_resolve(), (os.path.join(proj, 'tracker.db'), 'nearest'))  # the CLI would use it
        self.assertEqual(self.run_hook(), (0, '', ''))  # no TRK_DB, no default: silent
        self.assertEqual(self.sessions(os.path.join(proj, 'tracker.db')), 0)

    def test_the_hook_uses_the_default_not_the_nearer_database(self):
        mine = os.path.join(self.mkdir(self.tmp, 'mine'), 'tracker.db')
        theirs = os.path.join(self.mkdir(self.home, 'cloned'), 'tracker.db')
        os.environ['TRK_DB'] = theirs
        self.cli('init')
        os.environ['TRK_DB'] = mine
        self.cli('init', '--default')
        del os.environ['TRK_DB']
        os.chdir(os.path.dirname(theirs))
        self.assertEqual(self.run_hook()[0], 0)
        self.assertEqual((self.sessions(mine), self.sessions(theirs)), (1, 0))

    def test_hook_db_path_order(self):
        self.assertIsNone(cli.hook_db_path())
        self.touch(cli.default_file(), os.path.join(self.tmp, 'd.db'))
        self.assertEqual(cli.hook_db_path(), os.path.join(self.tmp, 'd.db'))
        os.environ['TRK_DB'] = os.path.join(self.tmp, 'e.db')
        self.assertEqual(cli.hook_db_path(), os.path.join(self.tmp, 'e.db'))


class TestNearestSafety(Base):
    def test_group_or_other_writable_is_ignored(self):
        d = self.mkdir(self.home, 'p')
        db = os.path.join(d, 'tracker.db')
        self.touch(db)
        os.chdir(d)
        os.chmod(db, 0o600)
        self.assertEqual(cli.find_nearest(), db)
        for mode in (0o620, 0o602, 0o666):
            os.chmod(db, mode)
            self.assertIsNone(cli.find_nearest(), oct(mode))
        os.chmod(db, 0o644)  # readable by others is fine
        self.assertEqual(cli.find_nearest(), db)

    @unittest.skipUnless(hasattr(os, 'getuid'), 'needs POSIX ownership')
    def test_a_database_owned_by_someone_else_is_ignored(self):
        d = self.mkdir(self.home, 'p')
        self.touch(os.path.join(d, 'tracker.db'))
        os.chdir(d)
        with mock.patch('os.getuid', return_value=os.getuid() + 1):
            self.assertIsNone(cli.find_nearest())
            self.assertEqual(cli.db_resolve()[1], 'cwd')

    def test_an_unsafe_one_does_not_hide_a_safe_one_further_up(self):
        a = self.mkdir(self.home, 'a')
        b = self.mkdir(a, 'b')
        self.touch(os.path.join(a, 'tracker.db'))
        self.touch(os.path.join(b, 'tracker.db'))
        os.chmod(os.path.join(b, 'tracker.db'), 0o666)
        os.chdir(b)
        self.assertEqual(cli.find_nearest(), os.path.join(a, 'tracker.db'))

    def test_doctor_says_which_rule_picked_the_tracker(self):
        d = self.mkdir(self.home, 'p')
        db = os.path.join(d, 'tracker.db')
        os.environ['TRK_DB'] = db
        self.cli('init')
        del os.environ['TRK_DB']
        os.chdir(d)
        out = self.cli('doctor')[1]
        self.assertIn('rule 2: nearest tracker.db', out)
        self.assertIn('owned by you and not group or other writable', out)
        self.assertIn('the hook never uses the nearest search', out)
        os.environ['TRK_DB'] = db
        self.assertIn('rule 1: TRK_DB is set', self.cli('doctor')[1])
        del os.environ['TRK_DB']
        os.chdir(self.mkdir(self.tmp, 'other'))
        self.assertIn('rule 3: the default recorded by trk init', self.cli('doctor')[1])
