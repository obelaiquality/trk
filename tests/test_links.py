"""Tests for session links (trk/links.py, trk work, trk hook, trk sessions, trk link, the usage-sync backfill, the sessions API).
Temp folders only, no network, no real `claude` (shutil.which and os.execvp are mocked). Git repos are fake .git folders.
Run: python3 -m unittest tests.test_links"""
import contextlib, http.client, io, json, os, shlex, shutil, socket, sqlite3, subprocess, sys, tempfile, threading, time, unittest
from unittest import mock

REAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REAL)
os.environ['XDG_CONFIG_HOME'] = tempfile.mkdtemp(prefix='trk-xdg-')  # trk init records a default tracker: never the real one
__import__('atexit').register(shutil.rmtree, os.environ['XDG_CONFIG_HOME'], True)
os.environ.pop('TRK_DB', None)
from trk import cli, links  # noqa: E402

TRK = os.path.join(REAL, 'bin', 'trk')
S1 = '11111111-1111-4111-8111-111111111111'
S2 = '22222222-2222-4222-8222-222222222222'


def write(path, text, mode='w'):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, mode) as f:
        f.write(text)


def fake_git(folder, head='ref: refs/heads/main\n'):
    write(os.path.join(folder, '.git', 'HEAD'), head)
    return folder


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix='trk-links-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db_file = os.path.join(self.tmp, 'root', 'l.db')
        os.makedirs(os.path.dirname(self.db_file))
        write(os.path.join(self.tmp, 'c.json'), json.dumps({'me': 'Alex'}))
        saved = (cli.DB, cli.CONFIG_FILE, {k: os.environ.get(k) for k in ('TRK_ACTOR', 'TRK_SESSION', 'TRK_ME', 'TRK_CONFIG', 'TRK_DB')})
        cli.DB, cli.CONFIG_FILE = self.db_file, os.path.join(self.tmp, 'c.json')
        os.environ['TRK_ACTOR'] = 'tester'
        for k in ('TRK_SESSION', 'TRK_ME', 'TRK_CONFIG', 'TRK_DB'):
            os.environ.pop(k, None)
        cli._cols_cache.clear()
        cli._config_cache.clear()

        def restore():
            cli.DB, cli.CONFIG_FILE = saved[0], saved[1]
            for k, v in saved[2].items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        self.addCleanup(restore)
        self.assertEqual(self.cli('init')[0], 0)

    def cli(self, *args, stdin=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            if stdin is None:
                code = cli.main(list(args))
            else:
                with mock.patch.object(sys, 'stdin', io.StringIO(stdin)):
                    code = cli.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def ok(self, *args, **kw):
        code, out, err = self.cli(*args, **kw)
        self.assertEqual(code, 0, err)
        return out

    def q(self, sql, *p):
        db = sqlite3.connect(self.db_file)
        db.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in db.execute(sql, p)]
        finally:
            db.close()

    def ws(self, title, **f):
        return int(self.ok('add', 'ws', title, *['%s=%s' % kv for kv in f.items()]).split()[-1])

    def item(self, ws, title, **f):
        return int(self.ok('add', 'item', str(ws), title, *['%s=%s' % kv for kv in f.items()]).split()[-1])

    def hook(self, ev, sid=S1, **kw):
        return self.cli('hook', stdin=json.dumps(dict({'hook_event_name': ev, 'session_id': sid}, **kw)))

    def session(self, sid=S1):
        r = self.q('SELECT * FROM sessions WHERE session_id=?', sid)
        return r[0] if r else None

    def dump(self):
        """Every value of every table (the FTS tables included) as one string."""
        db = sqlite3.connect(self.db_file)
        try:
            parts = []
            for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
                for row in db.execute('SELECT * FROM "%s"' % name):
                    parts.extend(str(v) for v in row if v is not None)
            return '\n'.join(parts)
        finally:
            db.close()


class TestFindKeys(unittest.TestCase):
    def test_trk_key_spellings(self):
        self.assertEqual(links.find_keys('trk-42'), ['trk-42'])
        self.assertEqual(links.find_keys('see TRK:42 now'), ['trk-42'])
        self.assertEqual(links.find_keys('fix trk#7'), ['trk-7'])
        self.assertEqual(links.find_keys('on trk item 42, please'), ['trk-42'])
        self.assertEqual(links.find_keys('Trk Item 9'), ['trk-9'])

    def test_outside_keys_are_case_sensitive(self):
        self.assertEqual(links.find_keys('ABC-526 and DEF-7'), ['ABC-526', 'DEF-7'])
        self.assertEqual(links.find_keys('abc-526'), [])
        self.assertEqual(links.find_keys('A-1 AB-1234567 xABC-12'), [])  # too short or too long a number, glued letters

    def test_trk_upper_case_counts_once(self):
        self.assertEqual(links.find_keys('TRK-42'), ['trk-42'])

    def test_bare_hash_is_not_a_key(self):
        self.assertEqual(links.find_keys('merge #42 and PR #7'), [])

    def test_separators_and_junk(self):
        self.assertEqual(links.find_keys('feat/ABC-526_fix'), ['ABC-526'])
        self.assertEqual(links.find_keys('mytrk-42 trk-42x trk-'), [])
        for v in (None, '', 5, [], b'trk-1'):
            self.assertEqual(links.find_keys(v), [])

    def test_order_and_no_repeats(self):
        self.assertEqual(links.find_keys('ABC-1 trk-2 ABC-1 trk-02'), ['ABC-1', 'trk-2'])


class TestItemKeys(Base):
    def keys(self):
        with contextlib.closing(cli.connect()) as db:
            return links.item_keys(db)

    def test_open_items_have_a_trk_key_and_outside_keys(self):
        w = self.ws('Alpha')
        a = self.item(w, 'Fix login ABC-526')
        b = self.item(w, 'Other', source_link='https://tracker.example/browse/DEF-7')
        km = self.keys()
        self.assertEqual(km['trk-%d' % a], [a])
        self.assertEqual(km['ABC-526'], [a])
        self.assertEqual(km['DEF-7'], [b])

    def test_closed_and_parked_are_excluded(self):
        w = self.ws('Alpha')
        p = self.ws('Parked one')
        done, dropped, open_, waiting = (self.item(w, 'Done ABC-1'), self.item(w, 'Dropped ABC-2'), self.item(w, 'Open ABC-3'),
                                         self.item(w, 'Waiting ABC-4'))
        parked_item = self.item(p, 'In parked ABC-5')
        self.ok('done', 'item:%d' % done, 'ok')
        self.ok('set', 'item:%d' % dropped, 'status=dropped')
        self.ok('set', 'item:%d' % waiting, 'status=waiting')
        self.ok('park', str(p), 'later')
        km = self.keys()
        self.assertNotIn('trk-%d' % done, km)
        self.assertNotIn('ABC-1', km)
        self.assertNotIn('ABC-2', km)
        self.assertEqual(km['ABC-3'], [open_])
        self.assertEqual(km['ABC-4'], [waiting])
        self.assertNotIn('trk-%d' % parked_item, km)
        self.assertNotIn('ABC-5', km)
        q = self.ws('Closed')
        self.item(q, 'In closed ABC-6')
        self.ok('set', str(q), 'status=closed')
        self.assertNotIn('ABC-6', self.keys())

    def test_shared_outside_key_keeps_every_item(self):
        w = self.ws('Alpha')
        a, b = self.item(w, 'One ABC-9'), self.item(w, 'Two', source_link='x/ABC-9')
        self.assertEqual(self.keys()['ABC-9'], [a, b])


class TestGitBranch(Base):
    def test_normal_repo_and_subfolder(self):
        repo = fake_git(os.path.join(self.tmp, 'app'), 'ref: refs/heads/feat/abc-1\n')
        self.assertEqual(links.git_branch(repo), 'feat/abc-1')
        sub = os.path.join(repo, 'a', 'b')
        os.makedirs(sub)
        self.assertEqual(links.git_branch(sub), 'feat/abc-1')

    def test_worktree_gitdir_file_absolute_and_relative(self):
        main = os.path.join(self.tmp, 'main')
        write(os.path.join(main, '.git', 'worktrees', 'wt', 'HEAD'), 'ref: refs/heads/wt-branch\n')
        wt = os.path.join(self.tmp, 'wt')
        write(os.path.join(wt, '.git'), 'gitdir: %s\n' % os.path.join(main, '.git', 'worktrees', 'wt'))
        self.assertEqual(links.git_branch(wt), 'wt-branch')
        wt2 = os.path.join(main, 'inner')
        write(os.path.join(wt2, '.git'), 'gitdir: ../.git/worktrees/wt\n')
        self.assertEqual(links.git_branch(wt2), 'wt-branch')

    def test_detached_head_and_no_repo(self):
        repo = fake_git(os.path.join(self.tmp, 'det'), '0123456789abcdef0123456789abcdef01234567\n')
        self.assertIsNone(links.git_branch(repo))
        empty = os.path.join(self.tmp, 'plain', 'x')
        os.makedirs(empty)
        with mock.patch.object(links, 'WALK_MAX', 2):
            self.assertIsNone(links.git_branch(empty))

    def test_bad_input_and_broken_gitfile(self):
        for v in (None, '', 5, 'relative/path', 'a\0b', '/no/such/folder'):
            self.assertIsNone(links.git_branch(v))
        bad = os.path.join(self.tmp, 'bad')
        write(os.path.join(bad, '.git'), 'nonsense')
        self.assertIsNone(links.git_branch(bad))
        gone = os.path.join(self.tmp, 'gone')
        write(os.path.join(gone, '.git'), 'gitdir: /no/such/place\n')
        self.assertIsNone(links.git_branch(gone))

    def test_huge_head_is_capped(self):
        repo = fake_git(os.path.join(self.tmp, 'big'), 'ref: refs/heads/' + 'x' * 5_000_000)
        name = links.git_branch(repo)
        self.assertLessEqual(len(name or ''), links.BRANCH_MAX)
        junk = fake_git(os.path.join(self.tmp, 'junk'), 'z' * 5_000_000)
        self.assertIsNone(links.git_branch(junk))


class TestResolve(Base):
    def res(self, **kw):
        with contextlib.closing(cli.connect()) as db:
            return links.resolve(db, **kw)

    def test_single_key_in_branch_links_the_item(self):
        w = self.ws('Alpha')
        i = self.item(w, 'Fix ABC-526')
        r = self.res(branch='feat/ABC-526-fix')
        self.assertEqual((r['item_id'], r['ws_id'], r['source']), (i, w, 'key'))
        self.assertEqual(r['candidates'][0]['why'], 'key ABC-526 in branch')

    def test_lower_case_branch_matches_a_claimed_outside_key_only(self):
        w = self.ws('Alpha')
        i = self.item(w, 'Fix ABC-526')
        self.assertEqual(self.res(branch='dev/abc-526-fix-login')['item_id'], i)
        self.assertIsNone(self.res(branch='dev/zzz-526-fix-login')['item_id'])
        self.assertIsNone(self.res(text='abc-526')['item_id'])  # prompt text stays case-sensitive

    def test_trk_key_in_text(self):
        w = self.ws('Alpha')
        i = self.item(w, 'Thing')
        r = self.res(text='Please continue trk-%d today' % i)
        self.assertEqual((r['item_id'], r['source']), (i, 'key'))

    def test_branch_beats_text(self):
        w = self.ws('Alpha')
        a, b = self.item(w, 'One'), self.item(w, 'Two')
        r = self.res(branch='fix/trk-%d' % a, text='about trk-%d' % b)
        self.assertEqual(r['item_id'], a)
        self.assertEqual(len(r['candidates']), 1)

    def test_two_keys_is_no_link_with_candidates(self):
        w = self.ws('Alpha')
        a, b = self.item(w, 'One'), self.item(w, 'Two')
        r = self.res(text='trk-%d and trk-%d' % (a, b))
        self.assertEqual((r['item_id'], r['ws_id'], r['source']), (None, None, None))
        self.assertEqual({c['item_id'] for c in r['candidates']}, {a, b})

    def test_shared_outside_key_is_ambiguous(self):
        w = self.ws('Alpha')
        a, b = self.item(w, 'One ABC-9'), self.item(w, 'Two ABC-9')
        r = self.res(branch='ABC-9')
        self.assertIsNone(r['item_id'])
        self.assertEqual({c['item_id'] for c in r['candidates']}, {a, b})

    def test_unknown_key_falls_through_to_the_folder_rule(self):
        repo = os.path.join(self.tmp, 'app')
        os.makedirs(repo)
        w = self.ws('Alpha', repo=repo)
        r = self.res(cwd=repo, branch='feat/ZZZ-1')
        self.assertEqual((r['item_id'], r['ws_id'], r['source']), (None, w, 'repo'))

    def test_repo_longest_prefix_wins(self):
        outer = os.path.join(self.tmp, 'mono')
        inner = os.path.join(outer, 'svc')
        os.makedirs(inner)
        a, b = self.ws('Mono', repo=outer), self.ws('Svc', repo=inner)
        self.assertEqual(self.res(cwd=os.path.join(inner, 'src'))['ws_id'], b)
        self.assertEqual(self.res(cwd=outer)['ws_id'], a)
        self.assertEqual(self.res(cwd=os.path.join(self.tmp, 'mono-other'))['ws_id'], None)  # a sibling with the same prefix

    def test_repo_tie_is_no_link(self):
        repo = os.path.join(self.tmp, 'shared')
        os.makedirs(repo)
        a, b = self.ws('One', repo=repo), self.ws('Two', repo=repo)
        r = self.res(cwd=repo)
        self.assertEqual((r['ws_id'], r['source']), (None, None))
        self.assertEqual({c['ws_id'] for c in r['candidates']}, {a, b})

    def test_repo_through_a_symlink(self):
        repo = os.path.join(self.tmp, 'real')
        os.makedirs(repo)
        link = os.path.join(self.tmp, 'link')
        os.symlink(repo, link)
        w = self.ws('Alpha', repo=repo)
        self.assertEqual(self.res(cwd=link)['ws_id'], w)

    def test_tilde_repo(self):
        home = os.path.join(self.tmp, 'home')
        os.makedirs(os.path.join(home, 'src', 'my-app'))
        w = self.ws('Alpha', repo='~/src/my-app')
        with mock.patch.dict(os.environ, {'HOME': home}):
            self.assertEqual(self.res(cwd=os.path.join(home, 'src', 'my-app', 'x'))['ws_id'], w)

    def test_slug_and_relative_repos_ignored(self):
        self.ws('Slug', repo='example/payments')
        self.ws('Rel', repo='./app')
        self.ws('Other user', repo='~someone/app')
        self.assertEqual(self.res(cwd=os.getcwd())['candidates'], [])

    def test_parked_and_done_workstreams_have_no_repo_match(self):
        repo = os.path.join(self.tmp, 'app')
        os.makedirs(repo)
        w = self.ws('Alpha', repo=repo)
        self.ok('park', str(w), 'later')
        self.assertIsNone(self.res(cwd=repo)['ws_id'])

    def test_bad_input_returns_empty(self):
        for kw in ({}, {'cwd': 5}, {'cwd': 'relative'}, {'cwd': 'a\0b'}, {'branch': 7}, {'text': ['x']}):
            r = self.res(**kw)
            self.assertEqual((r['item_id'], r['ws_id'], r['source'], r['candidates']), (None, None, None, []), kw)
        r = links.resolve(None, cwd='/x', branch='ABC-1')  # no database at all
        self.assertEqual((r['item_id'], r['source']), (None, None))


class TestHook(Base):
    def test_session_start_in_a_repo_links_the_workstream(self):
        repo = fake_git(os.path.join(self.tmp, 'app'), 'ref: refs/heads/main\n')
        w = self.ws('Alpha', repo=repo)
        code, out, err = self.hook('SessionStart', cwd=repo, source='startup')
        self.assertEqual((code, err), (0, ''))
        o = json.loads(out)['hookSpecificOutput']
        self.assertEqual(o['hookEventName'], 'SessionStart')
        self.assertIn('workstream %d' % w, o['additionalContext'])
        self.assertIn('trk-<id>', o['additionalContext'])
        s = self.session()
        self.assertEqual((s['ws_id'], s['item_id'], s['link_source'], s['cwd'], s['branch'], s['state']), (w, None, 'repo', repo, 'main', 'active'))
        self.assertEqual(s['uuid'], S1)

    def test_prompt_with_a_key_links_the_item_and_stores_no_prompt(self):
        repo = fake_git(os.path.join(self.tmp, 'app'))
        w = self.ws('Alpha', repo=repo)
        i = self.item(w, 'Fix the login')
        self.hook('SessionStart', cwd=repo)
        marker = 'ZEBRA-MARKER-please-do-not-store-this trk-%d' % i
        code, out, err = self.hook('UserPromptSubmit', cwd=repo, prompt=marker)
        self.assertEqual((code, err), (0, ''))
        o = json.loads(out)['hookSpecificOutput']
        self.assertEqual(o['hookEventName'], 'UserPromptSubmit')
        self.assertIn('trk item %d: Fix the login' % i, o['additionalContext'])
        self.assertIn('event item:%d' % i, o['additionalContext'])
        self.assertIn('--session ' + S1, o['additionalContext'])
        s = self.session()
        self.assertEqual((s['item_id'], s['ws_id'], s['link_source']), (i, w, 'key'))
        ev = self.q("SELECT * FROM events WHERE item_id=? AND actor='hook'", i)
        self.assertEqual(len(ev), 1)
        self.assertIn('linked by key trk-%d in prompt' % i, ev[0]['text'])
        self.assertNotIn('ZEBRA-MARKER', self.dump())

    def test_second_prompt_does_not_announce_again(self):
        w = self.ws('Alpha')
        i = self.item(w, 'Thing')
        self.assertTrue(self.hook('UserPromptSubmit', prompt='trk-%d' % i)[1])
        for p in ('trk-%d again' % i, 'something else'):
            self.assertEqual(self.hook('UserPromptSubmit', prompt=p)[1:], ('', ''))
        self.assertEqual(self.q("SELECT count(*) n FROM events WHERE actor='hook'")[0]['n'], 1)

    def test_hook_gives_the_revision_after_linking_and_hides_restricted_titles(self):
        for hidden, sid in ((True, S1), (False, S2)):
            w = self.ws('Example', boundary_ok=0 if hidden else 1)
            i = self.item(w, 'Example item')
            with mock.patch.dict(os.environ, TRK_ACTOR='artist'):
                code, out, err = self.hook('UserPromptSubmit', sid=sid, prompt='trk-%d' % i)
            self.assertEqual((code, err), (0, ''))
            text = json.loads(out)['hookSpecificOutput']['additionalContext']
            if hidden:
                self.assertNotRegex(text, 'Example| done | event ')
            else:
                done = 'done ' + text.rsplit(' done ', 1)[1].split(' when ', 1)[0]
                self.ok(*shlex.split(done))
                self.assertEqual(self.q('SELECT status FROM items WHERE id=?', i)[0]['status'], 'done')

    def test_branch_key_links_at_session_start(self):
        repo = fake_git(os.path.join(self.tmp, 'app'), 'ref: refs/heads/dev/abc-526-login\n')
        w = self.ws('Alpha')
        i = self.item(w, 'Login ABC-526')
        out = self.hook('SessionStart', cwd=repo)[1]
        self.assertIn('trk item %d' % i, out)
        self.assertEqual(self.session()['link_source'], 'key')

    def test_ambiguous_and_no_match_print_nothing(self):
        w = self.ws('Alpha')
        a, b = self.item(w, 'One'), self.item(w, 'Two')
        self.assertEqual(self.hook('UserPromptSubmit', prompt='trk-%d trk-%d' % (a, b))[1:], ('', ''))
        self.assertEqual(self.hook('UserPromptSubmit', sid=S2, prompt='hello')[1:], ('', ''))
        s = self.session()
        self.assertEqual((s['item_id'], s['ws_id'], s['link_source']), (None, None, None))

    def test_repo_link_never_replaces_a_workstream_already_set(self):
        repo = fake_git(os.path.join(self.tmp, 'app'))
        a, b = self.ws('Mine', repo=repo), self.ws('Other')
        self.ok('add', 'session', 'session_id=%s' % S1, 'ws_id=%d' % b)
        self.assertEqual(self.hook('SessionStart', cwd=repo)[1], '')
        self.assertEqual(self.session()['ws_id'], b)

    def test_manual_unlink_is_respected(self):
        w = self.ws('Alpha')
        i = self.item(w, 'Thing')
        self.assertTrue(self.hook('UserPromptSubmit', prompt='trk-%d' % i)[1])
        self.ok('link', S1, '--clear')
        self.assertEqual(self.hook('UserPromptSubmit', prompt='trk-%d' % i)[1], '')
        self.assertIsNone(self.session()['item_id'])

    def test_existing_row_found_by_uuid(self):
        w = self.ws('Alpha')
        i = self.item(w, 'Thing')
        self.ok('add', 'session', 'session_id=orch-1', 'uuid=%s' % S1, 'title=mine')
        self.assertTrue(self.hook('UserPromptSubmit', prompt='trk-%d' % i)[1])
        self.assertEqual(self.q('SELECT count(*) n FROM sessions')[0]['n'], 1)
        self.assertEqual(self.q("SELECT item_id FROM sessions WHERE session_id='orch-1'")[0]['item_id'], i)

    def test_other_events_and_bad_ids_are_ignored(self):
        self.assertEqual(self.hook('Stop')[1:], ('', ''))
        self.assertEqual(self.hook('SessionStart', sid='../../etc')[1:], ('', ''))
        self.assertEqual(self.hook('SessionStart', sid=5)[1:], ('', ''))
        self.assertEqual(self.q('SELECT count(*) n FROM sessions')[0]['n'], 0)

    def test_malformed_empty_and_huge_input_exit_zero_silently(self):
        for raw in ('', '   ', 'not json', '[1,2]', '{"hook_event_name":', 'null', '{"hook_event_name": 5}'):
            self.assertEqual(self.cli('hook', stdin=raw), (0, '', ''), raw)
        big = json.dumps({'hook_event_name': 'UserPromptSubmit', 'session_id': S1, 'prompt': 'x' * 2_000_000})
        self.assertEqual(self.cli('hook', stdin=big), (0, '', ''))
        self.assertIsNone(self.session())

    def test_missing_database_and_old_schema_exit_zero_silently(self):
        os.remove(self.db_file)
        self.assertEqual(self.hook('SessionStart', cwd='/x'), (0, '', ''))
        self.assertFalse(os.path.exists(self.db_file))  # the hook never creates a database
        db = sqlite3.connect(self.db_file)
        db.execute('PRAGMA user_version=4')
        db.close()
        self.assertEqual(self.hook('SessionStart', cwd='/x'), (0, '', ''))

    def test_busy_database_exits_zero_fast(self):
        blocker = sqlite3.connect(self.db_file, isolation_level=None)
        blocker.execute('BEGIN IMMEDIATE')
        try:
            with mock.patch.object(cli, 'HOOK_BUSY_MS', 150):
                t = time.time()
                res = self.hook('SessionStart', cwd='/x')
                took = time.time() - t
        finally:
            blocker.execute('ROLLBACK')
            blocker.close()
        self.assertEqual(res[0], 0)
        self.assertEqual(res[1], '')
        self.assertLess(took, 2.0)
        self.assertIsNone(self.session())

    def test_real_process_exits_zero(self):
        env = dict(os.environ, TRK_DB=self.db_file)
        for raw in (b'', b'garbage', b'{"hook_event_name":"SessionStart","session_id":"%s","cwd":"%s"}' % (S1.encode(), self.tmp.encode())):
            p = subprocess.run([sys.executable, TRK, 'hook'], input=raw, env=env, capture_output=True, timeout=20)
            self.assertEqual((p.returncode, p.stdout), (0, b''), p.stderr)
        self.assertEqual(self.session()['cwd'], self.tmp)

    def test_install_prints_the_settings_snippet_and_edits_nothing(self):
        before = set(os.listdir(self.tmp))
        code, out, err = self.cli('hook', '--install')
        self.assertEqual(code, 0)
        snip = json.loads(out)
        self.assertEqual(set(snip['hooks']), {'SessionStart', 'UserPromptSubmit'})
        for ev in snip['hooks'].values():
            h = ev[0]['hooks'][0]
            self.assertEqual((h['type'], h['timeout']), ('command', 5))
            argv = shlex.split(h['command'])
            self.assertEqual(argv[0], 'TRK_DB=' + self.db_file)
            self.assertTrue(os.path.isabs(argv[1]) or argv[1] == sys.executable)
            self.assertEqual(argv[-1], 'hook')
        self.assertIn('.claude/settings.json', err)
        self.assertEqual(set(os.listdir(self.tmp)), before)

    def test_install_warns_when_the_database_file_is_missing(self):
        code, out, err = self.cli('hook', '--install')
        self.assertNotIn('does not exist', err)  # setUp ran trk init
        os.remove(self.db_file)
        code, out, err = self.cli('hook', '--install')
        self.assertEqual(code, 0)
        self.assertIn('warning: %s does not exist; set TRK_DB or run trk init first' % self.db_file, err)
        self.assertIn('hooks', json.loads(out))


class TestWork(Base):
    which = staticmethod(lambda n: '/opt/bin/claude' if n == 'claude' else None)

    def run_work(self, *args):
        with mock.patch('shutil.which', self.which), mock.patch('os.execvp') as ex, mock.patch('os.chdir') as cd:
            res = self.cli('work', *args)
        return res, ex, cd

    def test_creates_row_and_event_and_execs_claude(self):
        repo = os.path.join(self.tmp, 'app')
        os.makedirs(repo)
        w = self.ws('Alpha', repo=repo)
        i = self.item(w, 'Fix the login')
        (code, out, err), ex, cd = self.run_work('item:%d' % i)
        self.assertEqual((code, err), (0, ''))
        s = self.q('SELECT * FROM sessions')[0]
        self.assertEqual((s['item_id'], s['ws_id'], s['link_source'], s['state'], s['cwd'], s['title']), (i, w, 'work', 'active', repo, 'Fix the login'))
        self.assertEqual(s['uuid'], s['session_id'])
        ev = self.q("SELECT * FROM events WHERE item_id=? AND text LIKE 'Session started on item%'", i)
        self.assertEqual((len(ev), ev[0]['actor'], ev[0]['session_id']), (1, 'tester', s['session_id']))
        cd.assert_called_once_with(repo)
        ex.assert_called_once()
        file, argv = ex.call_args[0]
        self.assertEqual(file, '/opt/bin/claude')
        self.assertEqual(argv[:3], ['claude', '--session-id', s['session_id']])
        self.assertEqual(len(argv), 4)
        self.assertIn('Work on trk item %d: Fix the login.' % i, argv[3])
        self.assertIn('event item:%d "<what changed>" --session %s' % (i, s['session_id']), argv[3])
        self.assertIn('done item:%d "<reason>"' % i, argv[3])
        self.assertEqual(os.environ.get('TRK_SESSION'), s['session_id'])
        os.environ.pop('TRK_SESSION', None)
        os.environ.pop('TRK_DB', None)

    def test_bare_number_and_current_folder_when_repo_is_a_slug(self):
        w = self.ws('Alpha', repo='example/app')
        i = self.item(w, 'Thing')
        (code, _, _), ex, cd = self.run_work(str(i))
        self.assertEqual(code, 0)
        cd.assert_called_once_with(os.getcwd())
        for k in ('TRK_SESSION', 'TRK_DB'):
            os.environ.pop(k, None)

    def test_print_shows_a_quoted_command_and_still_creates_the_row(self):
        w = self.ws('Alpha')
        i = self.item(w, 'It\'s "tricky" $(rm)')
        (code, out, err), ex, cd = self.run_work('item:%d' % i, '--print')
        self.assertEqual(code, 0)
        ex.assert_not_called()
        cd.assert_not_called()
        words = shlex.split(out.strip().split('&&', 1)[1])
        self.assertEqual(words[:2], ['TRK_DB=' + self.db_file, 'TRK_SESSION=' + self.q('SELECT session_id FROM sessions')[0]['session_id']])
        self.assertEqual(words[2:4], ['claude', '--session-id'])
        self.assertIn('It\'s "tricky" $(rm)', words[-1])
        self.assertEqual(self.q('SELECT count(*) n FROM sessions')[0]['n'], 1)

    def test_no_claude_on_the_path_prints_the_command(self):
        w = self.ws('Alpha')
        i = self.item(w, 'Thing')
        with mock.patch('shutil.which', lambda n: None), mock.patch('os.execvp') as ex:
            code, out, err = self.cli('work', str(i))
        self.assertEqual(code, 0)
        ex.assert_not_called()
        self.assertIn('--session-id', out)
        self.assertIn('claude is not on the PATH', err)
        self.assertEqual(self.q('SELECT count(*) n FROM sessions')[0]['n'], 1)

    def test_done_dropped_and_unknown_items_are_refused(self):
        w = self.ws('Alpha')
        a, b = self.item(w, 'Done'), self.item(w, 'Dropped')
        self.ok('done', 'item:%d' % a, 'x')
        self.ok('set', 'item:%d' % b, 'status=dropped')
        for arg in (str(a), str(b), '9999'):
            (code, _, err), ex, _ = self.run_work(arg)
            self.assertEqual(code, 1, arg)
            ex.assert_not_called()
        self.assertEqual(self.run_work('abc')[0][0], 64)
        self.assertEqual(self.run_work()[0][0], 64)
        self.assertEqual(self.q('SELECT count(*) n FROM sessions')[0]['n'], 0)


class TestLinkAndSessions(Base):
    def test_link_to_item_workstream_and_clear(self):
        w = self.ws('Alpha')
        i = self.item(w, 'Thing')
        self.ok('add', 'session', 'session_id=s-1', 'title=hello')
        self.ok('link', 's-1', 'item:%d' % i)
        s = self.q("SELECT * FROM sessions WHERE session_id='s-1'")[0]
        self.assertEqual((s['item_id'], s['ws_id'], s['link_source']), (i, w, 'manual'))
        ev = self.q("SELECT * FROM events WHERE item_id=? AND text LIKE '%linked to item%'", i)
        self.assertEqual((len(ev), ev[0]['actor']), (1, 'tester'))
        w2 = self.ws('Beta')
        self.ok('link', 's-1', str(w2))
        s = self.q("SELECT * FROM sessions WHERE session_id='s-1'")[0]
        self.assertEqual((s['item_id'], s['ws_id'], s['link_source']), (None, w2, 'manual'))
        self.ok('link', 's-1', '--clear')
        s = self.q("SELECT * FROM sessions WHERE session_id='s-1'")[0]
        self.assertEqual((s['item_id'], s['ws_id'], s['link_source']), (None, None, 'manual'))

    def test_link_errors(self):
        w = self.ws('Alpha')
        self.ok('add', 'session', 'session_id=s-1')
        self.assertEqual(self.cli('link', 'nope', 'item:1')[0], 1)
        self.assertEqual(self.cli('link', 's-1', 'item:999')[0], 1)
        self.assertEqual(self.cli('link', 's-1', '999')[0], 1)
        self.assertEqual(self.cli('link', 's-1')[0], 64)
        self.assertEqual(self.cli('link', 's-1', 'msg:1')[0], 64)
        self.assertEqual(self.q("SELECT link_source FROM sessions")[0]['link_source'], None)

    def test_sessions_lists_with_suggestions(self):
        repo = fake_git(os.path.join(self.tmp, 'app'), 'ref: refs/heads/feat/ABC-526-x\n')
        w = self.ws('Alpha', repo=repo)
        i = self.item(w, 'Login ABC-526')
        self.ok('add', 'session', 'session_id=s-open', 'cwd=%s' % repo, 'branch=feat/ABC-526-x', 'last_active=2026-12-02')
        self.ok('add', 'session', 'session_id=s-linked', 'last_active=2026-12-01')
        self.ok('link', 's-linked', 'item:%d' % i)
        out = self.ok('sessions', '--unlinked')
        self.assertIn('s-open', out)
        self.assertNotIn('s-linked', out)
        self.assertIn('suggest: item:%d (key ABC-526 in branch)' % i, out)
        rows = json.loads(self.ok('sessions', '--json'))
        self.assertEqual([r['session_id'] for r in rows], ['s-open', 's-linked'])
        self.assertEqual(rows[0]['candidates'][0]['item_id'], i)
        self.assertEqual(rows[1]['candidates'], [])
        self.assertEqual(self.cli('sessions', 'x')[0], 64)

    def test_sessions_is_read_only(self):
        w = self.ws('Alpha')
        i = self.item(w, 'T ABC-1')
        self.ok('add', 'session', 'session_id=s-1', 'branch=ABC-1')
        before = self.dump()
        self.ok('sessions')
        self.ok('sessions', '--unlinked', '--json')
        self.assertEqual(self.dump(), before)


class TestIngest(Base):
    def ingest(self, data):
        p = os.path.join(self.tmp, 'in.json')
        write(p, json.dumps(data))
        return self.cli('ingest', p, '--no-render')

    def test_ingest_may_link_but_cannot_claim_evidence(self):
        w = self.ws('Alpha')
        i = self.item(w, 'Thing')
        self.assertEqual(self.ingest({'sessions': [{'session_id': 's-1', 'ws_id': w, 'item_id': i, 'cwd': '/x', 'branch': 'b'}]})[0], 0)
        s = self.q('SELECT * FROM sessions')[0]
        self.assertEqual((s['item_id'], s['ws_id'], s['link_source']), (i, w, None))
        for v in ('manual', 'work', 'key', 'repo', 'bogus'):
            code, _, err = self.ingest({'sessions': [{'session_id': 's-1', 'link_source': v}]})
            self.assertEqual(code, 1, v)
        self.assertIsNone(self.q('SELECT link_source FROM sessions')[0]['link_source'])

    def test_ingest_bad_item_rolls_back(self):
        code, _, err = self.ingest({'sessions': [{'session_id': 's-1', 'item_id': 9999}], 'events': [{'text': 'kept?'}]})
        self.assertEqual(code, 1)
        self.assertEqual(self.q('SELECT count(*) n FROM sessions')[0]['n'], 0)
        self.assertEqual(self.q("SELECT count(*) n FROM events WHERE text='kept?'")[0]['n'], 0)


def make_transcript(home, sid, lines):
    p = os.path.join(home, '.claude', 'projects', '-tmp-proj', sid + '.jsonl')
    write(p, ''.join(json.dumps(x) + '\n' for x in lines))
    return p


def user(text, cwd='/x', branch=None, **kw):
    o = {'type': 'user', 'cwd': cwd, 'message': {'role': 'user', 'content': text}}
    if branch:
        o['gitBranch'] = branch
    o.update(kw)
    return o


class TestBackfill(Base):
    def setUp(self):
        super().setUp()
        self.home = os.path.join(self.tmp, 'home')
        os.makedirs(self.home)

    def sync(self, dry=False):
        db = cli.connect()
        try:
            return cli.usage_sync(db, self.home, None, dry)
        finally:
            db.close()

    def test_links_by_key_from_branch_then_stores_no_text(self):
        w = self.ws('Alpha')
        i = self.item(w, 'Login ABC-526')
        self.ok('add', 'session', 'session_id=s-1', 'uuid=%s' % S1)
        make_transcript(self.home, S1, [{'type': 'summary', 'summary': 'x'}, {'type': 'file-history-snapshot'},
                                        user('SECRET-PROMPT-WORDS', cwd='/some/where', branch='feat/ABC-526-fix')])
        res = self.sync()
        self.assertEqual(res['linked'], 1)
        s = self.q('SELECT * FROM sessions')[0]
        self.assertEqual((s['item_id'], s['ws_id'], s['link_source'], s['cwd'], s['branch']), (i, w, 'key', '/some/where', 'feat/ABC-526-fix'))
        ev = self.q("SELECT * FROM events WHERE actor='usage-sync'")
        self.assertEqual((len(ev), ev[0]['item_id']), (1, i))
        self.assertNotIn('SECRET-PROMPT-WORDS', self.dump())

    def test_key_in_first_prompt_with_block_content(self):
        w = self.ws('Alpha')
        i = self.item(w, 'Thing')
        self.ok('add', 'session', 'session_id=s-1', 'uuid=%s' % S1)
        make_transcript(self.home, S1, [user([{'type': 'text', 'text': 'work on trk-%d please' % i}])])
        self.assertEqual(self.sync()['linked'], 1)
        self.assertEqual(self.q('SELECT item_id FROM sessions')[0]['item_id'], i)

    def test_repo_link_only_when_workstream_is_empty(self):
        repo = os.path.join(self.tmp, 'app')
        os.makedirs(repo)
        w, other = self.ws('Alpha', repo=repo), self.ws('Other')
        self.ok('add', 'session', 'session_id=s-1', 'uuid=%s' % S1)
        self.ok('add', 'session', 'session_id=s-2', 'uuid=%s' % S2, 'ws_id=%d' % other)
        make_transcript(self.home, S1, [user('hi', cwd=repo)])
        make_transcript(self.home, S2, [user('hi', cwd=repo)])
        self.assertEqual(self.sync()['linked'], 1)
        rows = {r['session_id']: r for r in self.q('SELECT * FROM sessions')}
        self.assertEqual((rows['s-1']['ws_id'], rows['s-1']['item_id'], rows['s-1']['link_source']), (w, None, 'repo'))
        self.assertEqual((rows['s-2']['ws_id'], rows['s-2']['link_source']), (other, None))

    def test_two_keys_and_manual_and_linked_sessions_are_left_alone(self):
        w = self.ws('Alpha')
        a, b = self.item(w, 'One'), self.item(w, 'Two')
        for n, sid in (('s-1', S1), ('s-2', S2)):
            self.ok('add', 'session', 'session_id=' + n, 'uuid=' + sid)
        make_transcript(self.home, S1, [user('trk-%d and trk-%d' % (a, b))])
        make_transcript(self.home, S2, [user('trk-%d' % a)])
        self.ok('link', 's-2', '--clear')
        self.assertEqual(self.sync()['linked'], 0)
        self.assertEqual({r['item_id'] for r in self.q('SELECT item_id FROM sessions')}, {None})

    def test_dry_run_changes_nothing(self):
        w = self.ws('Alpha')
        i = self.item(w, 'Thing')
        self.ok('add', 'session', 'session_id=s-1', 'uuid=%s' % S1)
        make_transcript(self.home, S1, [user('trk-%d' % i, branch='b')])
        before = self.dump()
        res = self.sync(dry=True)
        self.assertEqual((res['linked'], res['links'][0]['item_id']), (1, i))
        self.assertEqual(self.dump(), before)

    def test_reads_only_the_head_of_a_transcript(self):
        w = self.ws('Alpha')
        i = self.item(w, 'Thing')
        self.ok('add', 'session', 'session_id=s-1', 'uuid=%s' % S1)
        filler = [{'type': 'assistant', 'message': {'role': 'assistant', 'content': 'x'}}] * 250
        make_transcript(self.home, S1, filler + [user('trk-%d' % i)])
        self.assertEqual(self.sync()['linked'], 0)
        cwd, branch, text = cli.transcript_head(make_transcript(self.home, S2, [user('<command-name>x</command-name>', branch='HEAD'), user('real one')]))
        self.assertEqual((cwd, branch, text), ('/x', None, 'real one'))

    def test_usage_sync_command_reports_links(self):
        w = self.ws('Alpha')
        i = self.item(w, 'Thing')
        self.ok('add', 'session', 'session_id=s-1', 'uuid=%s' % S1)
        make_transcript(self.home, S1, [user('trk-%d' % i)])
        with mock.patch('os.path.expanduser', lambda p: self.home if p == '~' else p):
            out = self.ok('usage-sync')
        self.assertIn('sessions linked by evidence: 1', out)


class TestMigration(Base):
    def test_v4_database_upgrades_and_keeps_sessions(self):
        os.remove(self.db_file)
        with mock.patch.object(cli, 'SCHEMA_VERSION', 4):
            self.ok('init')
        db = sqlite3.connect(self.db_file)
        self.assertNotIn('item_id', [r[1] for r in db.execute('PRAGMA table_info(sessions)')])
        db.execute("INSERT INTO sessions(session_id, uuid, title, ws_id, tokens) VALUES('keep-me', 'u-1', 'old row', NULL, 42)")
        db.commit()
        db.close()
        cli._cols_cache.clear()
        out = self.ok('init')
        self.assertIn('schema v%d' % cli.SCHEMA_VERSION, out)
        self.assertIn('was v4', out)
        row = self.q('SELECT * FROM sessions')[0]
        self.assertEqual((row['session_id'], row['title'], row['tokens'], row['item_id'], row['cwd'], row['branch'], row['link_source']),
                         ('keep-me', 'old row', 42, None, None, None, None))
        self.assertIn('ix_ses_item', [r['name'] for r in self.q("SELECT name FROM sqlite_master WHERE type='index'")])
        self.assertIn('schema v%d' % cli.SCHEMA_VERSION, self.ok('init'))  # idempotent
        self.assertEqual(self.q('PRAGMA user_version')[0]['user_version'], cli.SCHEMA_VERSION)

    def test_link_source_is_checked_by_the_write_path(self):
        self.ok('add', 'session', 'session_id=s-1')
        self.assertEqual(self.cli('set', 'session:s-1', 'link_source=bogus')[0], 1)
        self.assertEqual(self.cli('set', 'session:s-1', 'link_source=manual')[0], 0)


def free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    p = s.getsockname()[1]
    s.close()
    return p


class TestApi(Base):
    def setUp(self):
        super().setUp()
        self.port = free_port()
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

    def req(self, method, path, body=None, headers=None, cookie=True, host=None, raw=None):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=8)
        hs = {'Host': host or '127.0.0.1:%d' % self.port}
        if cookie:
            hs['Cookie'] = self.cookie
        hs.update(headers if headers is not None else {})
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        c.request(method, path, body=data, headers=hs)
        r = c.getresponse()
        out = r.read()
        c.close()
        try:
            return r.status, json.loads(out)
        except ValueError:
            return r.status, out.decode()

    W = {'X-Trk': '1', 'Content-Type': 'application/json'}

    def seed(self):
        repo = fake_git(os.path.join(self.tmp, 'app'), 'ref: refs/heads/feat/ABC-526-x\n')
        w = self.ws('Alpha', repo=repo)
        i = self.item(w, 'Login ABC-526')
        self.ok('add', 'session', 'session_id=s-1', 'cwd=' + repo, 'branch=feat/ABC-526-x', 'title=one')
        self.ok('add', 'session', 'session_id=s-2', 'title=two')
        self.ok('link', 's-2', 'item:%d' % i)
        return w, i

    def test_get_sessions_unlinked_with_candidates(self):
        w, i = self.seed()
        st, rows = self.req('GET', '/api/sessions?unlinked=1')
        self.assertEqual(st, 200)
        self.assertEqual([r['session_id'] for r in rows], ['s-1'])
        self.assertEqual(rows[0]['candidates'][0]['item_id'], i)
        st, rows = self.req('GET', '/api/sessions')
        self.assertEqual({r['session_id'] for r in rows}, {'s-1', 's-2'})
        self.assertEqual(self.req('GET', '/api/sessions?unlinked=maybe')[0], 400)
        self.assertEqual(self.req('GET', '/api/sessions?unlinked=1', cookie=False)[0], 403)
        self.assertEqual(self.req('GET', '/api/sessions', host='evil.example:1')[0], 403)

    def test_api_ws_carries_the_link_fields(self):
        w, i = self.seed()
        st, d = self.req('GET', '/api/ws/%d' % w)
        s2 = [s for s in d['sessions'] if s['session_id'] == 's-2'][0]
        self.assertEqual((s2['item_id'], s2['link_source']), (i, 'manual'))

    def test_patch_links_by_hand_and_logs_an_event(self):
        w, i = self.seed()
        st, row = self.req('PATCH', '/api/sessions/s-1', {'item_id': i}, self.W)
        self.assertEqual((st, row['item_id'], row['ws_id'], row['link_source']), (200, i, w, 'manual'))
        ev = self.q("SELECT * FROM events WHERE actor='ui' AND item_id=?", i)
        self.assertEqual(len(ev), 1)
        st, row = self.req('PATCH', '/api/sessions/s-1', {'item_id': None, 'ws_id': None}, self.W)
        self.assertEqual((st, row['item_id'], row['ws_id']), (200, None, None))
        st, row = self.req('PATCH', '/api/sessions/s-1', {'ws_id': w}, self.W)
        self.assertEqual((st, row['ws_id'], row['item_id']), (200, w, None))

    def test_patch_guards_and_validation(self):
        w, i = self.seed()
        before = self.dump()
        for kw, code in (({'headers': {'Content-Type': 'application/json'}}, 403),            # no X-Trk
                         ({'headers': {'X-Trk': '1'}}, 415),                                    # no JSON content type
                         ({'headers': dict(self.W, Origin='http://evil.example')}, 403),
                         ({'cookie': False, 'headers': self.W}, 403),
                         ({'host': 'evil.example:1', 'headers': self.W}, 403)):
            self.assertEqual(self.req('PATCH', '/api/sessions/s-1', {'item_id': i}, **kw)[0], code, kw)
        for body in ({'title': 'x'}, {'item_id': i, 'link_source': 'key'}, {'tokens': 1}, {}, {'item_id': '5'}, {'item_id': True},
                     {'item_id': 1.5}, {'item_id': 9999}, {'ws_id': 9999}, {'item_id': i, 'ws_id': w + 5}, {'item_id': [1]}):
            st, out = self.req('PATCH', '/api/sessions/s-1', body, self.W)
            self.assertEqual(st, 400, body)
            self.assertIn('error', out)
        self.assertEqual(self.req('PATCH', '/api/sessions/nope', {'item_id': i}, self.W)[0], 404)
        self.assertEqual(self.req('PATCH', '/api/sessions/bad%2Fid', {'item_id': i}, self.W)[0], 405)
        self.assertEqual(self.req('PATCH', '/api/sessions/s-1', headers=self.W, raw=b'[1]')[0], 400)
        self.assertEqual(self.req('PATCH', '/api/sessions/s-1', headers=self.W, raw=b'{nope')[0], 400)
        self.assertEqual(self.req('DELETE', '/api/sessions/s-1', headers=self.W)[0], 405)
        self.assertEqual(self.dump(), before)


if __name__ == '__main__':
    unittest.main()
