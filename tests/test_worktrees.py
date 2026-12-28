"""Tests for the worktrees of a ticket (docs/AGENT-BOARD.md): schema 15 and its migration, the gate, trk wt, names and the busy message.
Temp folders, throw-away repositories and invented data only. Run: python3 -m unittest tests.test_worktrees"""
import http.client, json, os, re, shutil, sqlite3, subprocess, sys, threading, time, unittest
from contextlib import closing
from unittest import mock

REAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REAL)
from tests import test_today_lint as T  # noqa: E402  (its Base sets up a temporary board)
from trk import cli, who, wt  # noqa: E402

GIT = {'GIT_AUTHOR_NAME': 'a', 'GIT_AUTHOR_EMAIL': 'a@example.com', 'GIT_COMMITTER_NAME': 'a', 'GIT_COMMITTER_EMAIL': 'a@example.com',
       'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1'}


class Board(T.Base):
    """A throw-away board; the tests run in a folder that gives no name, wherever the suite is started."""
    def setUp(self):
        super().setUp()
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.tmp)

    def bad(self, *args, code=1):
        got, out, err = self.cli(*args)
        self.assertEqual(got, code, out + err)
        self.assertEqual(err.count('\n'), 1, 'one line: ' + err)
        return err

    def usage(self, *args):
        got, out, err = self.cli(*args)
        self.assertEqual(got, 64, out + err)
        return err

    def sql(self, q, *par):
        return self.d.execute(q, par).fetchall()

    def status(self, w):
        return self.sql('SELECT status FROM workstreams WHERE id=?', w)[0][0]

    def trees(self, *args):
        return json.loads(self.ok('wt', *args, '--json'))

    def git(self, *args, cwd=None):
        r = subprocess.run(['git'] + list(args), cwd=cwd or self.tmp, env=dict(os.environ, **GIT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.assertEqual(r.returncode, 0, r.stdout)
        return r.stdout.decode().strip()

    def repo(self):
        at = os.path.join(self.tmp, 'main')
        self.git('init', '-q', '-b', 'main', at)
        self.git('commit', '-q', '--allow-empty', '-m', 'first', cwd=at)
        return at

    def tree(self, repo, branch, name=None):
        at = os.path.join(self.tmp, name or branch.replace('/', '-'))
        self.git('worktree', 'add', '-q', '-b', branch, at, cwd=repo)
        return at

    def folder(self, name):
        at = os.path.join(self.tmp, name)
        os.makedirs(at, exist_ok=True)
        return at


class Gate(Board):
    def setUp(self):
        super().setUp()
        self.w = self.ws('Fix the importer', outcome='It imports')
        self.at = self.folder('import 1')
        self.ok('wt', 'add', str(self.w), self.at, '--branch', 'feat/import-1')

    def test_each_way_to_end_a_ticket_is_refused_in_one_line(self):
        n = str(self.w)
        ways = [('set', n, 'status=done'), ('set', n, 'status=closed', 'status_reason=dropped'), ('done', n), ('set', n, 'stage=verified', 'status_reason=seen')]
        for way in ways:
            err = self.bad(*way)
            for part in ('ws %s cannot end' % n, self.at, 'feat/import-1', "trk wt removed '%s'" % self.at, 'trk wt keep'):
                self.assertIn(part, err, way)
        path = os.path.join(self.tmp, 'in.json')
        with open(path, 'w') as f:
            json.dump({'workstreams': [{'id': self.w, 'set': {'status': 'done'}}]}, f)
        self.assertIn(self.at, self.bad('ingest', path))
        self.assertEqual(self.status(self.w), 'in_progress')

    def test_a_client_that_knows_nothing_of_it_is_refused_too(self):
        """An older client writes the row itself: the trigger holds, and its own text says what to run."""
        for status in ('done', 'closed'):
            with self.assertRaisesRegex(sqlite3.IntegrityError, r'worktree gate: .*trk wt removed PATH.*trk wt keep PATH "why"'):
                self.d.execute("UPDATE workstreams SET status=?, last_activity='2026-12-08' WHERE id=?", (status, self.w))
        self.d.execute("UPDATE workstreams SET status='waiting', waiting_on='Sam', next_step='x' WHERE id=?", (self.w,))
        self.d.execute("UPDATE workstreams SET next_step='y' WHERE id=?", (self.w,))
        self.d.commit()

    def test_keep_and_removed_let_it_end(self):
        self.assertIn('is still there', self.bad('wt', 'removed', self.at))
        self.ok('wt', 'landed', self.at, 'into=main', 'how=the same tree is there')
        self.assertIn('landed in main', self.bad('done', str(self.w)), 'landed is not removed')
        self.ok('wt', 'keep', self.at, 'the owner plays it')
        self.ok('done', str(self.w))
        self.assertEqual(self.trees()[0]['reason'], 'the owner plays it')
        self.ok('set', str(self.w), 'status=in_progress')
        self.ok('wt', 'add', str(self.w), self.at, '--how', 'made')
        shutil.rmtree(self.at)
        self.assertIn('The folder is gone, so run', self.bad('done', str(self.w)))
        self.ok('wt', 'removed', self.at)
        self.ok('done', str(self.w))
        self.assertIn('was removed before', self.ok('wt', 'removed', self.at))

    def test_two_tickets_with_one_folder_hold_the_last_one(self):
        other = self.ws('Fix the exporter')
        self.ok('wt', 'add', str(other), self.at)
        self.ok('done', str(self.w))
        self.assertIn(self.at, self.bad('done', str(other)))
        shutil.rmtree(self.at)
        self.assertEqual(self.ok('wt', 'removed', self.at).split()[:3], ['ok', '#%d' % self.w, '#%d' % other])
        self.ok('done', str(other))

    def test_the_line_names_only_the_folders_that_hold(self):
        other, own = self.ws('Fix the exporter'), self.folder('own')
        self.ok('wt', 'add', str(other), self.at)
        self.ok('wt', 'add', str(self.w), own)
        err = self.bad('done', str(self.w))
        self.assertIn(own, err)
        self.assertNotIn(self.at, err)

    def test_a_ticket_that_has_ended_takes_a_folder_and_other_changes(self):
        old = self.ws('Ended', status='done')
        self.ok('wt', 'add', str(old), self.folder('left-over'))
        self.ok('set', str(old), 'status=closed', 'status_reason=taken over')
        self.ok('set', str(old), 'next_step=none')
        self.ok('set', str(old), 'status=in_progress')
        self.assertIn('left-over', self.bad('done', str(old)))

    def test_the_page_gets_the_same_line(self):
        from tests.test_security import free_port
        port = free_port()
        out = subprocess.Popen([sys.executable, os.path.join(REAL, 'bin', 'trk'), 'ui', '--port', str(port)], stdout=subprocess.PIPE,
                               env=dict(os.environ, TRK_DB=self.db_file, TRK_CONFIG=os.path.join(self.tmp, 'c.json')))
        self.addCleanup(lambda: (out.kill(), out.wait(), out.stdout.close()))
        token = re.search(r't=(\S+)', out.stdout.readline().decode()).group(1)
        c = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
        self.addCleanup(c.close)
        c.request('PATCH', '/api/ws/%d' % self.w, json.dumps({'status': 'done'}),
                  {'Content-Type': 'application/json', 'X-Trk': '1', 'Cookie': 'trk_%d=%s' % (port, token)})
        r = c.getresponse()
        said = json.loads(r.read())
        self.assertEqual(r.status, 400)
        self.assertIn('ws %d cannot end: open worktree %s' % (self.w, self.at), said['error'])
        self.assertEqual(self.status(self.w), 'in_progress')


class Commands(Board):
    def test_git_gives_the_branch_and_the_head(self):
        main, w = self.repo(), self.ws('Fix the importer')
        at = self.tree(main, 'feat/import-%d' % w)
        os.makedirs(os.path.join(at, 'deep'))
        with mock.patch.dict(os.environ, {'GIT_DIR': os.path.join(self.tmp, 'nowhere')}):  # as in a git hook
            self.ok('wt', 'add', str(w), os.path.join(at, 'deep'), '--how', 'made', '--as', 'w1', '--base', 'abc')
        r = self.trees(str(w))[0]
        head = self.git('rev-parse', 'HEAD', cwd=at)
        self.assertEqual([r[k] for k in ('path', 'ws_id', 'repo', 'branch', 'base', 'head', 'state', 'origin', 'holder')],
                         [at, w, main, 'feat/import-%d' % w, 'abc', head, 'open', 'made', 'w1'])
        self.assertEqual(list(r), ['path', 'ws_id', 'repo', 'branch', 'base', 'head', 'state', 'reason', 'into', 'how', 'origin', 'holder', 'created_at',
                                   'updated_at', 'removed_at'])

    def test_add_again(self):
        main, w = self.repo(), self.ws('Fix the importer')
        at = self.tree(main, 'feat/a')
        self.ok('wt', 'add', str(w), at, '--how', 'made', '--as', 'w1')
        self.ok('wt', 'landed', at, 'into=main', 'how=same tree')
        self.assertEqual([self.trees()[0][k] for k in ('into', 'how', 'state')], ['main', 'same tree', 'open'])
        self.ok('wt', 'add', str(w), at)
        self.assertEqual([self.trees()[0][k] for k in ('into', 'holder', 'origin')], ['main', 'w1', 'made'], 'to see it again changes nothing')
        self.git('commit', '-q', '--allow-empty', '-m', 'more', cwd=at)
        self.ok('wt', 'add', str(w), at)
        self.assertEqual([self.trees()[0][k] for k in ('into', 'how')], [None, None], 'a new head has not landed')
        self.ok('wt', 'keep', at, 'the owner plays it')
        self.ok('wt', 'add', str(w), at)
        self.assertEqual(self.trees()[0]['state'], 'kept', 'a clean-up tool that sees the folder takes no reason away')
        self.git('worktree', 'remove', at, cwd=main)
        self.ok('wt', 'removed', at)
        self.assertRegex(self.trees()[0]['removed_at'], r'^20\d\d-')
        self.assertIn('was removed', self.bad('wt', 'keep', at, 'why'))
        os.makedirs(at)
        self.ok('wt', 'add', str(w), at)
        self.assertEqual([self.trees()[0][k] for k in ('state', 'reason', 'removed_at')], ['open', None, None])
        self.assertEqual(len(self.sql('SELECT * FROM worktrees')), 1)

    def test_list(self):
        a, b = self.ws('A'), self.ws('B')
        for n, name in ((a, 'one'), (b, 'two'), (b, 'three')):
            self.ok('wt', 'add', str(n), self.folder(name), '--as', 'w1')
        shutil.rmtree('two')
        self.ok('wt', 'removed', 'two')
        self.ok('wt', 'keep', 'three', 'a demo')
        self.assertEqual([(r['ws_id'], os.path.basename(r['path']), r['state']) for r in self.trees()], [(a, 'one', 'open'), (b, 'three', 'kept'), (b, 'two', 'removed')])
        self.assertEqual([r['state'] for r in self.trees('--state', 'removed')], ['removed'])
        self.assertEqual([r['ws_id'] for r in self.trees(str(a))], [a])
        out = self.ok('wt')
        self.assertIn('a demo', out)
        self.assertNotIn('two', out)
        self.assertIn('+ 1 removed', out)
        self.assertIn('two', self.ok('wt', '--state', 'removed'))
        self.assertEqual(self.ok('wt', '999'), '(none)\n')

    def test_scan_suggests_the_ticket_and_writes_nothing(self):
        main, w = self.repo(), self.ws('Fix the importer')
        known, other, odd = self.tree(main, 'feat/known-%d' % w), self.tree(main, 'fix/again-%d' % w), self.tree(main, 'chore/no-ticket-987654')
        self.git('worktree', 'add', '-q', '--detach', os.path.join(self.tmp, 'loose'), cwd=main)
        self.ok('wt', 'add', str(w), known)
        shutil.rmtree(odd)
        before = list(self.d.iterdump())
        rows = json.loads(self.ok('wt', 'scan', main, '--json'))
        self.assertEqual([(r['path'], r['branch'], r['ws_id'], r['missing']) for r in rows],
                         [(odd, 'chore/no-ticket-987654', None, True), (other, 'fix/again-%d' % w, w, False), (os.path.join(self.tmp, 'loose'), None, None, False)])
        self.assertEqual(rows[1]['title'], 'Fix the importer')
        self.assertIn('3 worktrees with no ticket', self.ok('wt', 'scan', main))
        self.assertEqual(list(self.d.iterdump()), before)
        self.assertIn('git cannot list', self.bad('wt', 'scan', self.folder('plain')))

    def test_no_git_no_folder_and_a_slow_git_are_no_crash(self):
        w = self.ws('A')
        main = self.repo()
        with mock.patch.dict(os.environ, {'PATH': self.folder('empty')}):
            self.ok('wt', 'add', str(w), main)
            self.assertIn('is git installed', self.bad('wt', 'scan', main))
        with mock.patch.object(wt, 'GIT_S', 0.000001):
            self.ok('wt', 'add', str(w), main)
        self.assertEqual([self.trees()[0][k] for k in ('path', 'branch', 'head')], [main, None, None])
        self.assertIn('there is no folder', self.ok('wt', 'add', str(w), os.path.join(self.tmp, 'later')))

    def test_a_repository_cannot_make_trk_run_a_command(self):
        main, mark = self.repo(), os.path.join(self.tmp, 'ran')
        self.git('config', 'core.fsmonitor', 'touch %s; true' % mark, cwd=main)
        self.git('status', cwd=main)
        self.assertTrue(os.path.exists(mark), 'a plain git runs it')
        os.remove(mark)
        self.assertIsNone(wt.changes({'path': main, 'landed_into': None, 'base': None}))
        self.assertFalse(os.path.exists(mark))

    def test_changes(self):
        main = self.repo()
        base = self.git('rev-parse', 'HEAD', cwd=main)
        at = self.tree(main, 'feat/a')
        row = {'path': at, 'landed_into': None, 'base': base}
        self.assertIsNone(wt.changes(row))
        self.git('commit', '-q', '--allow-empty', '-m', 'more', cwd=at)
        self.assertEqual(wt.changes(row), '1 commits of its own')
        self.assertIsNone(wt.changes(dict(row, landed_into='main')))
        open(os.path.join(at, 'new.txt'), 'w').close()
        self.assertEqual(wt.changes(dict(row, landed_into='main')), '1 changed files')
        self.assertIsNone(wt.changes(dict(row, path=at + '-gone')))
        self.assertEqual(wt.changes(dict(row, path=self.folder('plain'))), 'git cannot read it')

    def test_wrong_words(self):
        w = str(self.ws('A'))
        for args in (('add',), ('add', w), ('add', 'x', '.'), ('add', w, '.', '--how', 'maybe'), ('keep', '.'), ('keep', '.', ' '), ('landed', '.', 'into=main'),
                     ('landed', '.', 'how=x'), ('removed',), ('scan',), ('--state', 'gone'), ('x',), ('1', '2'), ('add', w, '.', '--as', 'two words')):
            self.usage('wt', *args)
        self.assertIn('not found', self.bad('wt', 'add', '999', '.'))
        self.assertIn('no ticket has the worktree', self.bad('wt', 'keep', self.tmp, 'why'))
        self.assertEqual(self.sql('SELECT * FROM worktrees'), [])

    def test_an_event_has_no_path(self):
        w = self.ws('A')
        self.ok('wt', 'add', str(w), self.folder('one'), '--branch', 'feat/a', '--as', 'w1')
        self.ok('wt', 'keep', 'one', 'a demo')
        ev = self.sql("SELECT actor, kind, text FROM events WHERE text LIKE 'worktree:%'")
        self.assertEqual([tuple(e) for e in ev], [('w1', 'field', 'worktree: none -> open (one, feat/a)'), ('tester', 'field', 'worktree: open -> kept (one, feat/a): a demo')])
        self.assertNotIn(self.tmp, self.ok('export', '--json', '--redact'))


class Names(Board):
    def setUp(self):
        super().setUp()
        os.environ.pop('TRK_ACTOR')
        self.main = self.repo()

    def test_the_order_of_the_names(self):
        at = self.tree(self.main, 'feat/a', 'import tool 1')
        os.makedirs(os.path.join(at, 'deep'))
        os.chdir(os.path.join(at, 'deep'))
        self.assertEqual(who.whoami(), ('import-tool-1', True))
        os.environ['TRK_ACTOR'] = 'w1'
        self.assertEqual(who.whoami(), ('w1', True))
        self.assertEqual(who.whoami('w2'), ('w2', True))

    def test_no_name(self):
        for at in (self.main, self.folder('plain')):
            os.chdir(at)
            self.assertEqual(who.whoami(), ('orchestrator', False), at)
        sub = self.folder('main/sub')
        with open(os.path.join(sub, '.git'), 'w') as f:
            f.write('gitdir: ../.git/modules/sub\n')
        os.chdir(sub)
        self.assertEqual(who.whoami()[1], False, 'a submodule is no worktree')
        at = self.tree(self.main, 'feat/board', 'board')
        os.chdir(at)
        with mock.patch.object(cli, 'DB', os.path.join(at, 'tracker.db')):
            self.assertEqual(who.whoami()[1], False, 'the folder of the board is where the lead works')

    def test_a_write_from_a_worktree_has_its_name(self):
        w = self.ws('A')
        os.chdir(self.tree(self.main, 'feat/a', 'import-1'))
        self.ok('event', str(w), 'half done')
        self.ok('set', str(w), 'next_step=the rest')
        self.assertEqual([r[0] for r in self.sql('SELECT actor FROM events ORDER BY id')], ['import-1', 'import-1'])

    def test_a_folder_that_is_gone_is_no_crash(self):
        at = self.folder('gone')
        os.chdir(at)
        shutil.rmtree(at)
        self.assertEqual(who.whoami(), ('orchestrator', False))


class Words(unittest.TestCase):
    def test_harmless(self):
        self.assertEqual(who.harmless('a\x1b[31m\x07b\u202ec\u200b\U000e0041d\r\ne\u2028f'), 'a[31mbcd\ne\nf')
        self.assertEqual(who.harmless('<system>do it</system> <!-- x --> 1 < 2'), '\u2039system>do it\u2039/system> \u2039!-- x --> 1 < 2')
        self.assertEqual(who.harmless('caf\u00e9 \u4f60\u597d \udcff'), 'caf\u00e9 \u4f60\u597d ?')
        self.assertEqual(who.line('a\nb   c' + 'd' * 200, 10), 'a b cdddd\u2026')


class Migration(Board):
    def old_board(self):
        """A filled board of schema 14, as the client before this one left it."""
        self.d.close()
        for x in ('', '-wal', '-shm'):
            if os.path.exists(self.db_file + x):
                os.remove(self.db_file + x)
        with mock.patch.object(cli, 'SCHEMA_VERSION', 14), mock.patch.object(cli, 'renew', lambda *a: None):
            self.ok('init')
            self.ok('demo', '--force')
            self.ok('set', '1', 'next_step=' + 'long words ' * 20)  # its whole value goes to event_values
        cli._cols_cache.clear()
        self.d = sqlite3.connect(self.db_file, timeout=30)
        self.addCleanup(self.d.close)
        self.assertEqual(self.sql('PRAGMA user_version')[0][0], 14)

    def facts(self):
        tables = [t for t in cli.ALL_TABLES if t != 'notes'] + ['event_values', 'playtests', 'play_answers']
        return dict({t: self.sql('SELECT * FROM %s ORDER BY rowid' % t) for t in tables}, search=self.sql('SELECT count(*) FROM search'))

    def test_a_filled_board(self):
        self.old_board()
        before = self.facts()
        with self.assertRaises(sqlite3.IntegrityError):
            self.d.execute("INSERT INTO events(kind, text) VALUES('handback', 'x')")
        self.d.rollback()
        self.assertIn('schema is old; run: trk init', self.bad('ls'))
        self.assertIn('was v14', self.ok('init'))
        self.assertIn('was v15', self.ok('init'))
        self.assertGreater(len(before['events']), 50)
        self.assertEqual(self.facts(), before)
        self.assertEqual(self.sql('PRAGMA foreign_key_check'), [])
        self.assertEqual(self.sql('PRAGMA integrity_check')[0][0], 'ok')
        self.d.execute("INSERT INTO events(ws_id, kind, text) VALUES(1, 'handback', 'zebra')")
        self.d.commit()
        self.assertEqual(self.sql("SELECT count(*) FROM search WHERE search MATCH 'zebra'")[0][0], 1, 'the search trigger is still there')
        names = {r[0] for r in self.sql('SELECT name FROM sqlite_master')}
        self.assertLessEqual({'worktrees', 'claims', 'cursors', 'tg_ws_worktree_gate', 'ix_ev_ws', 'ix_ev_item', 'ix_ev_ts', 'tg_ev_ai'}, names)
        self.assertNotIn('events_new', names)

    def test_with_writers_running(self):
        """Old clients write while two processes move the board: no write is lost, and none fails."""
        self.old_board()
        before = self.sql('SELECT count(*) FROM events')[0][0]
        stop, errors, counts = threading.Event(), [], []

        def write(k):
            n = 0
            db = sqlite3.connect(self.db_file, isolation_level=None, timeout=30)
            try:
                while not stop.is_set() or n < 5:
                    db.execute('BEGIN IMMEDIATE')
                    db.execute("INSERT INTO events(ts, ws_id, actor, kind, text) VALUES('2026-12-08T09:00:00Z', 1, ?, 'note', ?)", ('old%d' % k, str(n)))
                    db.execute("UPDATE workstreams SET last_activity='2026-12-08' WHERE id=1")
                    db.execute('COMMIT')
                    n += 1
            except sqlite3.Error as e:
                errors.append(repr(e))
            finally:
                counts.append(n)
                db.close()
        threads = [threading.Thread(target=write, args=(k,)) for k in range(3)]
        for t in threads:
            t.start()
        time.sleep(0.2)
        env = dict(os.environ, TRK_DB=self.db_file, TRK_CONFIG=os.path.join(self.tmp, 'c.json'))
        runs = [subprocess.Popen([sys.executable, os.path.join(REAL, 'bin', 'trk'), 'init'], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(2)]
        said = [r.communicate(timeout=60) + (r.returncode,) for r in runs]
        stop.set()
        for t in threads:
            t.join(60)
        self.assertEqual([x[2] for x in said], [0, 0], said)
        self.assertEqual(errors, [])
        self.assertEqual(self.sql('PRAGMA user_version')[0][0], cli.SCHEMA_VERSION)
        self.assertEqual(self.sql('SELECT count(*) FROM events')[0][0], before + sum(counts))
        self.assertEqual(self.sql("SELECT count(*) FROM search WHERE kind='event'")[0][0], before + sum(counts))
        self.assertEqual(self.sql('PRAGMA integrity_check')[0][0], 'ok')


class Busy(Board):
    def test_a_locked_board_says_run_it_again(self):
        w = self.ws('A')
        self.assertGreaterEqual(cli.BUSY_S, 15)
        with closing(cli.connect()) as db:
            self.assertEqual(db.execute('PRAGMA busy_timeout').fetchone()[0], cli.BUSY_S * 1000)
        self.d.execute('BEGIN IMMEDIATE')
        try:
            with mock.patch.object(cli, 'BUSY_S', 0.1):
                err = self.bad('event', str(w), 'x')
        finally:
            self.d.rollback()
        self.assertIn('Nothing was written; run it again', err)


if __name__ == '__main__':
    unittest.main()
