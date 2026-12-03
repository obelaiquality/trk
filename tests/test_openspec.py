"""Tests for the OpenSpec integration (trk/openspec.py, `trk spec`, the spec_ready tick rule, the api_ws spec field).
Temp folders only. No network. They pass without the openspec CLI installed: the CLI is mocked.
Run: python3 -m unittest tests.test_openspec"""
import contextlib, io, json, os, shutil, subprocess, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ['XDG_CONFIG_HOME'] = tempfile.mkdtemp(prefix='trk-xdg-')  # trk init records a default tracker: never the real one
__import__('atexit').register(shutil.rmtree, os.environ['XDG_CONFIG_HOME'], True)
os.environ.pop('TRK_DB', None)
from trk import cli, openspec  # noqa: E402

TODAY = '2026-12-02'

# the shape `openspec validate --all --strict --json` prints (captured from openspec 2.1.0, trimmed)
CLI_JSON = {
    'items': [
        {'id': 'add-login', 'type': 'change', 'valid': True, 'issues': [], 'durationMs': 22},
        {'id': 'bad-one', 'type': 'change', 'valid': False, 'durationMs': 13,
         'issues': [{'level': 'ERROR', 'path': 'file', 'message': 'Change must have at least one delta.'}]},
    ],
    'summary': {'totals': {'items': 2, 'passed': 1, 'failed': 1}},
    'version': '1.0',
}


def write(path, text, mode='w'):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, mode) as f:
        f.write(text)


def make_repo(base, name='app'):
    repo = os.path.join(base, name)
    os.makedirs(os.path.join(repo, 'openspec', 'changes', 'archive'))
    os.makedirs(os.path.join(repo, 'openspec', 'specs'))
    return repo


def make_change(repo, name, tasks=None, proposal=None):
    d = os.path.join(repo, 'openspec', 'changes', name)
    os.makedirs(d, exist_ok=True)
    if tasks is not None:
        write(os.path.join(d, 'tasks.md'), tasks)
    if proposal is not None:
        write(os.path.join(d, 'proposal.md'), proposal)
    return d


class Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix='trk-spec-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)


class TestSpecRoot(Tmp):
    def test_slug_and_relative_rejected(self):
        for v in ('example/payments', 'openspec', './app', '../app', 'app'):
            self.assertIsNone(openspec.spec_root(v), v)

    def test_bad_input_returns_none(self):
        for v in (None, '', '   ', 'a\0b', '/x\0y', 5, 1.5, [], {}, b'/tmp'):
            self.assertIsNone(openspec.spec_root(v), repr(v))

    def test_absolute_path_with_openspec(self):
        repo = make_repo(self.tmp)
        self.assertEqual(openspec.spec_root(repo), repo)

    def test_missing_openspec_folder(self):
        repo = os.path.join(self.tmp, 'plain')
        os.makedirs(repo)
        self.assertIsNone(openspec.spec_root(repo))
        self.assertIsNone(openspec.spec_root(os.path.join(self.tmp, 'nope')))

    def test_openspec_is_a_file(self):
        repo = os.path.join(self.tmp, 'f')
        write(os.path.join(repo, 'openspec'), 'x')
        self.assertIsNone(openspec.spec_root(repo))

    def test_openspec_symlink_rejected(self):
        repo = os.path.join(self.tmp, 'linked')
        os.makedirs(os.path.join(repo, 'real-spec'))
        os.symlink(os.path.join(repo, 'real-spec'), os.path.join(repo, 'openspec'))
        self.assertIsNone(openspec.spec_root(repo))

    def test_openspec_symlink_to_outside_rejected(self):
        outside = make_repo(self.tmp, 'outside')
        repo = os.path.join(self.tmp, 'victim')
        os.makedirs(repo)
        os.symlink(os.path.join(outside, 'openspec'), os.path.join(repo, 'openspec'))
        self.assertIsNone(openspec.spec_root(repo))

    def test_repo_path_through_a_symlink_is_resolved(self):
        repo = make_repo(self.tmp)
        link = os.path.join(self.tmp, 'alias')
        os.symlink(repo, link)
        self.assertEqual(openspec.spec_root(link), repo)

    def test_tilde_expansion(self):
        home = os.path.join(self.tmp, 'home')
        repo = make_repo(os.path.join(home, 'src'), 'my-app')
        with mock.patch.dict(os.environ, {'HOME': home}):
            self.assertEqual(openspec.spec_root('~/src/my-app'), repo)
            self.assertIsNone(openspec.spec_root('~/src/missing'))
            self.assertIsNone(openspec.spec_root('~someone/src/my-app'))

    def test_no_upward_search(self):
        repo = make_repo(self.tmp)
        sub = os.path.join(repo, 'packages', 'web')
        os.makedirs(sub)
        self.assertIsNone(openspec.spec_root(sub))


class TestSummary(Tmp):
    def setUp(self):
        super().setUp()
        self.repo = make_repo(self.tmp)

    def one(self, name='c1'):
        return {c['name']: c for c in openspec.summary(self.repo)['changes']}[name]

    def test_task_counting_and_status(self):
        make_change(self.repo, 'planning', tasks='# Tasks\nnothing yet\n')
        make_change(self.repo, 'doing', tasks='- [x] a\n  - [ ] b\n* [X] c\n* [ ] d\n')
        make_change(self.repo, 'finished', tasks='- [x] a\n* [X] b\n')
        make_change(self.repo, 'notasks')
        s = openspec.summary(self.repo)
        by = {c['name']: c for c in s['changes']}
        self.assertEqual((by['planning']['tasks_done'], by['planning']['tasks_total'], by['planning']['status']), (0, 0, 'planning'))
        self.assertEqual((by['doing']['tasks_done'], by['doing']['tasks_total'], by['doing']['status']), (2, 4, 'in-progress'))
        self.assertEqual((by['finished']['tasks_done'], by['finished']['tasks_total'], by['finished']['status']), (2, 2, 'complete'))
        self.assertEqual(by['notasks']['status'], 'planning')
        self.assertEqual(s['ready'], ['finished'])
        self.assertEqual([c['name'] for c in s['changes']], ['doing', 'finished', 'notasks', 'planning'])

    def test_non_task_lines_are_not_counted(self):
        make_change(self.repo, 'c1', tasks='- [x]no space\n- [] none\n-[x] x\ntext - [x] a\n- [y] a\n- [ ] real\n')
        c = self.one()
        self.assertEqual((c['tasks_done'], c['tasks_total']), (0, 1))

    def test_title_from_heading_and_fallback(self):
        make_change(self.repo, 'with-title', proposal='\nsome text\n# Add the login page  \n## Why\n')
        make_change(self.repo, 'h2', proposal='## Why we do this\n')
        make_change(self.repo, 'no-heading', proposal='just text\n')
        make_change(self.repo, 'no-file')
        make_change(self.repo, 'long', proposal='# ' + 'x' * 500 + '\n')
        make_change(self.repo, 'ctl', proposal='# bad\x1b[31mtitle\n')
        by = {c['name']: c for c in openspec.summary(self.repo)['changes']}
        self.assertEqual(by['with-title']['title'], 'Add the login page')
        self.assertEqual(by['h2']['title'], 'Why we do this')
        self.assertEqual(by['no-heading']['title'], 'no-heading')
        self.assertEqual(by['no-file']['title'], 'no-file')
        self.assertEqual(len(by['long']['title']), 120)
        self.assertNotIn('\x1b', by['ctl']['title'])

    def test_has_flags_and_updated(self):
        d = make_change(self.repo, 'c1', tasks='- [ ] a\n', proposal='# P\n')
        write(os.path.join(d, 'specs', 'auth', 'spec.md'), '## ADDED Requirements\n')
        c = self.one()
        self.assertEqual(c['has'], {'proposal': True, 'design': False, 'tasks': True, 'specs': True})
        self.assertRegex(c['updated'], r'^\d{4}-\d\d-\d\d$')

    def test_archive_excluded_and_counted(self):
        make_change(self.repo, 'live', tasks='- [ ] a\n')
        arch = os.path.join(self.repo, 'openspec', 'changes', 'archive')
        for n in ('2026-11-01-old-one', '2026-11-20-newer', '2026-10-05-oldest'):
            os.makedirs(os.path.join(arch, n))
        write(os.path.join(arch, '.gitkeep'), '')
        s = openspec.summary(self.repo)
        self.assertEqual([c['name'] for c in s['changes']], ['live'])
        self.assertEqual((s['archived'], s['last_archived']), (3, '2026-11-20-newer'))

    def test_no_archive_means_none(self):
        shutil.rmtree(os.path.join(self.repo, 'openspec', 'changes', 'archive'))
        s = openspec.summary(self.repo)
        self.assertEqual((s['archived'], s['last_archived']), (0, None))

    def test_specs_count(self):
        sd = os.path.join(self.repo, 'openspec', 'specs')
        write(os.path.join(sd, 'auth', 'spec.md'), '# Auth')
        write(os.path.join(sd, 'billing', 'spec.md'), '# Billing')
        os.makedirs(os.path.join(sd, 'empty'))
        write(os.path.join(sd, '.gitkeep'), '')
        self.assertEqual(openspec.summary(self.repo)['specs'], 2)

    def test_symlinked_change_folder_skipped(self):
        real = os.path.join(self.tmp, 'elsewhere')
        write(os.path.join(real, 'tasks.md'), '- [x] a\n')
        os.symlink(real, os.path.join(self.repo, 'openspec', 'changes', 'sneaky'))
        make_change(self.repo, 'fine', tasks='- [ ] a\n')
        s = openspec.summary(self.repo)
        self.assertEqual([c['name'] for c in s['changes']], ['fine'])

    def test_symlinked_task_file_ignored(self):
        secret = os.path.join(self.tmp, 'secret.md')
        write(secret, '- [x] a\n- [x] b\n')
        d = make_change(self.repo, 'c1')
        os.symlink(secret, os.path.join(d, 'tasks.md'))
        c = self.one()
        self.assertEqual((c['tasks_total'], c['has']['tasks']), (0, False))

    def test_unsafe_names_skipped(self):
        for n in ('.hidden', '-rf', '_x', 'has space', 'a' * 101):
            make_change(self.repo, n, tasks='- [ ] a\n')
        make_change(self.repo, 'ok.name_1-x', tasks='- [ ] a\n')
        self.assertEqual([c['name'] for c in openspec.summary(self.repo)['changes']], ['ok.name_1-x'])

    def test_big_tasks_file_read_is_capped(self):
        line = '- [x] task\n'
        make_change(self.repo, 'big', tasks=line * (1024 * 1024 // len(line)))
        c = self.one('big')
        self.assertEqual(c['tasks_done'], c['tasks_total'])
        self.assertLessEqual(c['tasks_total'] * len(line), 256 * 1024 + len(line))
        self.assertGreater(c['tasks_total'], 1000)

    def test_binary_file_does_not_raise(self):
        d = make_change(self.repo, 'bin')
        write(os.path.join(d, 'tasks.md'), b'\xff\xfe\n- [x] a\n\x00\x80\n', 'wb')
        write(os.path.join(d, 'proposal.md'), b'# \xff\xfe title\n', 'wb')
        self.assertEqual(self.one('bin')['tasks_total'], 1)

    def test_201_changes_truncated(self):
        for i in range(201):
            os.makedirs(os.path.join(self.repo, 'openspec', 'changes', 'c%03d' % i))
        s = openspec.summary(self.repo)
        self.assertEqual((len(s['changes']), s['truncated']), (200, True))
        self.assertEqual(s['changes'][-1]['name'], 'c199')

    def test_200_changes_not_truncated(self):
        for i in range(200):
            os.makedirs(os.path.join(self.repo, 'openspec', 'changes', 'c%03d' % i))
        s = openspec.summary(self.repo)
        self.assertEqual((len(s['changes']), s['truncated']), (200, False))

    def test_501_specs_truncated(self):
        for i in range(501):
            write(os.path.join(self.repo, 'openspec', 'specs', 's%03d' % i, 'spec.md'), '#')
        s = openspec.summary(self.repo)
        self.assertEqual((s['specs'], s['truncated']), (500, True))

    def test_symlinked_folders_inside_openspec_are_not_followed(self):
        out = os.path.join(self.tmp, 'outside')
        write(os.path.join(out, 'c1', 'tasks.md'), '- [x] a\n')
        write(os.path.join(out, 's1', 'spec.md'), '#')
        os.makedirs(os.path.join(out, '2026-01-01-old'))
        base = os.path.join(self.repo, 'openspec')
        for sub in ('changes', 'specs'):
            shutil.rmtree(os.path.join(base, sub))
            os.symlink(out, os.path.join(base, sub))
        s = openspec.summary(self.repo)
        self.assertEqual((s['changes'], s['specs'], s['archived'], s['last_archived']), ([], 0, 0, None))

    def test_symlinked_archive_and_specs_dirs(self):
        out = os.path.join(self.tmp, 'outside')
        os.makedirs(os.path.join(out, '2026-01-01-old'))
        arch = os.path.join(self.repo, 'openspec', 'changes', 'archive')
        shutil.rmtree(arch)
        os.symlink(out, arch)
        d = make_change(self.repo, 'c1', tasks='- [ ] a\n')
        os.symlink(out, os.path.join(d, 'specs'))
        s = openspec.summary(self.repo)
        self.assertEqual((s['archived'], s['last_archived']), (0, None))
        self.assertFalse(s['changes'][0]['has']['specs'])

    def test_symlinked_spec_md_not_counted(self):
        sd = os.path.join(self.repo, 'openspec', 'specs')
        write(os.path.join(self.tmp, 'real.md'), '#')
        os.makedirs(os.path.join(sd, 'cap'))
        os.symlink(os.path.join(self.tmp, 'real.md'), os.path.join(sd, 'cap', 'spec.md'))
        self.assertEqual(openspec.summary(self.repo)['specs'], 0)

    def test_missing_changes_folder(self):
        shutil.rmtree(os.path.join(self.repo, 'openspec', 'changes'))
        s = openspec.summary(self.repo)
        self.assertEqual((s['changes'], s['ready'], s['truncated']), ([], [], False))

    def test_shape(self):
        s = openspec.summary(self.repo)
        self.assertEqual(set(s), {'root', 'changes', 'specs', 'archived', 'last_archived', 'ready', 'truncated'})
        self.assertEqual(s['root'], self.repo)
        json.dumps(s)


class TestValidate(Tmp):
    def setUp(self):
        super().setUp()
        self.repo = make_repo(self.tmp)
        make_change(self.repo, 'add-login', tasks='- [ ] a\n')

    def fake(self, payload=None, rc=1, raw=None):
        out = raw if raw is not None else json.dumps(payload).encode()
        return mock.Mock(return_value=subprocess.CompletedProcess([], rc, out, b''))

    def test_cli_missing(self):
        with mock.patch('shutil.which', return_value=None), mock.patch('subprocess.run') as run:
            r = openspec.validate(self.repo)
        self.assertEqual(r, {'ok': None, 'error': 'openspec CLI not found'})
        run.assert_not_called()

    def test_bad_names_rejected_without_a_process(self):
        with mock.patch('shutil.which', return_value='/bin/openspec'), mock.patch('subprocess.run') as run:
            for n in ('--all', '../x', '-rf', '', 'a b', 'x/y', 'archive', 'a\0b', 5, '.hidden'):
                r = openspec.validate(self.repo, n)
                self.assertIsNone(r['ok'], repr(n))
                self.assertIn('error', r)
        run.assert_not_called()

    def test_nonexistent_change_rejected(self):
        with mock.patch('shutil.which', return_value='/bin/openspec'), mock.patch('subprocess.run') as run:
            r = openspec.validate(self.repo, 'missing-one')
        self.assertIsNone(r['ok'])
        run.assert_not_called()

    def test_symlinked_change_rejected(self):
        os.symlink(self.tmp, os.path.join(self.repo, 'openspec', 'changes', 'linked'))
        with mock.patch('shutil.which', return_value='/bin/openspec'), mock.patch('subprocess.run') as run:
            self.assertIsNone(openspec.validate(self.repo, 'linked')['ok'])
        run.assert_not_called()

    def test_command_for_one_change(self):
        run = self.fake(CLI_JSON)
        with mock.patch('shutil.which', return_value='/bin/openspec'), mock.patch('subprocess.run', run):
            openspec.validate(self.repo, 'add-login')
        (argv,), kw = run.call_args
        self.assertEqual(argv, ['/bin/openspec', 'validate', 'add-login', '--strict', '--json', '--no-interactive'])
        self.assertEqual(kw['cwd'], self.repo)
        self.assertEqual(kw['stdin'], subprocess.DEVNULL)
        self.assertTrue(kw['timeout'])
        self.assertFalse(kw.get('shell', False))
        self.assertEqual(kw['env']['DO_NOT_TRACK'], '1')
        self.assertEqual(kw['env']['OPENSPEC_TELEMETRY'], '0')
        self.assertEqual(kw['env']['CI'], '1')

    def test_command_for_all(self):
        run = self.fake(CLI_JSON)
        with mock.patch('shutil.which', return_value='/bin/openspec'), mock.patch('subprocess.run', run):
            openspec.validate(self.repo)
        self.assertEqual(run.call_args[0][0], ['/bin/openspec', 'validate', '--all', '--strict', '--json', '--no-interactive'])

    def test_only_validate_is_allowed(self):
        self.assertEqual(openspec.ALLOWED, ('validate',))

    def test_timeout(self):
        run = mock.Mock(side_effect=subprocess.TimeoutExpired('openspec', 30))
        with mock.patch('shutil.which', return_value='/bin/openspec'), mock.patch('subprocess.run', run):
            r = openspec.validate(self.repo)
        self.assertIsNone(r['ok'])
        self.assertIn('timed out', r['error'])

    def test_oserror(self):
        with mock.patch('shutil.which', return_value='/bin/openspec'), mock.patch('subprocess.run', side_effect=OSError('x')):
            self.assertIsNone(openspec.validate(self.repo)['ok'])

    def test_non_json(self):
        for raw in (b'Error: nope', b'', b'{"items": []}', b'[1,2]', b'{"summary": {"totals": {"failed": "x", "passed": 1}}}'):
            with mock.patch('shutil.which', return_value='/bin/openspec'), mock.patch('subprocess.run', self.fake(raw=raw)):
                r = openspec.validate(self.repo)
            self.assertIsNone(r['ok'], raw)
            self.assertIn('error', r)

    def test_failed_count_gives_false(self):
        with mock.patch('shutil.which', return_value='/bin/openspec'), mock.patch('subprocess.run', self.fake(CLI_JSON)):
            r = openspec.validate(self.repo)
        self.assertEqual((r['ok'], r['passed'], r['failed']), (False, 1, 1))
        self.assertEqual([i['id'] for i in r['items']], ['add-login', 'bad-one'])
        self.assertEqual(r['items'][1]['issues'], ['file: Change must have at least one delta.'])

    def test_all_passed_gives_true(self):
        ok = {'items': [CLI_JSON['items'][0]], 'summary': {'totals': {'items': 1, 'passed': 1, 'failed': 0}}}
        with mock.patch('shutil.which', return_value='/bin/openspec'), mock.patch('subprocess.run', self.fake(ok, rc=0)):
            r = openspec.validate(self.repo, 'add-login')
        self.assertEqual((r['ok'], r['passed'], r['failed']), (True, 1, 0))

    def test_issue_caps(self):
        issues = [{'message': 'm' * 1000} for _ in range(50)] + []
        issues[0] = 'a plain string issue'
        data = {'items': [{'id': 'add-login', 'valid': False, 'issues': issues}], 'summary': {'totals': {'passed': 0, 'failed': 1}}}
        with mock.patch('shutil.which', return_value='/bin/openspec'), mock.patch('subprocess.run', self.fake(data)):
            r = openspec.validate(self.repo)
        got = r['items'][0]['issues']
        self.assertEqual(len(got), 20)
        self.assertEqual(got[0], 'a plain string issue')
        self.assertTrue(all(len(x) <= 300 for x in got))

    def test_output_cap(self):
        big = b'{"summary": {"totals": {"passed": 1, "failed": 0}}, "pad": "' + b'x' * (2 * 1024 * 1024) + b'"}'
        with mock.patch('shutil.which', return_value='/bin/openspec'), mock.patch('subprocess.run', self.fake(raw=big)):
            r = openspec.validate(self.repo)
        self.assertIsNone(r['ok'])


class CliBase(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix='trk-spec-cli-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        root = os.path.join(self.tmp, 'root')
        os.makedirs(root)
        self.db_file = os.path.join(root, 't.db')
        cfg = os.path.join(self.tmp, 'c.json')
        with open(cfg, 'w') as f:
            json.dump({'me': 'Alex'}, f)
        saved = (cli.DB, cli.CONFIG_FILE, {k: os.environ.get(k) for k in ('TRK_ACTOR', 'TRK_DB', 'TRK_CONFIG', 'TRK_ME')})
        cli.DB, cli.CONFIG_FILE = self.db_file, cfg
        os.environ['TRK_ACTOR'] = 'tester'
        for k in ('TRK_DB', 'TRK_CONFIG', 'TRK_ME'):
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
            cli._cols_cache.clear()
            cli._config_cache.clear()
        self.addCleanup(restore)
        self.assertEqual(self.run_cli('init')[0], 0)
        self.repo = make_repo(self.tmp, 'with-spec')
        make_change(self.repo, 'add-login', tasks='- [x] a\n- [x] b\n', proposal='# Add login\n')
        make_change(self.repo, 'wip', tasks='- [x] a\n- [ ] b\n', proposal='# Work in progress\n')

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def add(self, table, **f):
        db = cli.connect()
        try:
            with cli.Tx(db):
                return cli.create_row(db, table, f, 'tester')
        finally:
            db.close()

    def sql(self, q, *p):
        db = cli.connect()
        try:
            cur = db.execute(q, p)
            return [dict(r) for r in cur.fetchall()] if cur.description else None
        finally:
            db.close()

    def dump(self):
        db = cli.connect()
        try:
            return '\n'.join(db.iterdump())
        finally:
            db.close()


class TestSpecCommand(CliBase):
    def setUp(self):
        super().setUp()
        self.a = self.add('workstreams', id=1, title='Has spec', repo=self.repo, last_activity=TODAY)
        self.b = self.add('workstreams', id=2, title='Slug repo', repo='example/payments', last_activity=TODAY)
        self.c = self.add('workstreams', id=3, title='No repo', last_activity=TODAY)
        self.d = self.add('workstreams', id=4, title='Parked with spec', repo=self.repo, status='parked', last_activity=TODAY)
        self.e = self.add('workstreams', id=5, title='Flag parked', repo=self.repo, parked=1, last_activity=TODAY)
        self.f = self.add('workstreams', id=6, title='Done with spec', repo=self.repo, status='done', last_activity=TODAY)
        self.g = self.add('workstreams', id=7, title='Local path no spec', repo=os.path.join(self.tmp, 'root'), last_activity=TODAY)

    def test_json_lists_only_workstreams_with_a_root(self):
        code, out, err = self.run_cli('spec', '--json')
        self.assertEqual((code, err), (0, ''))
        rows = json.loads(out)
        self.assertEqual([r['ws_id'] for r in rows], [1])
        self.assertEqual(rows[0]['ws_title'], 'Has spec')
        self.assertEqual(rows[0]['spec']['ready'], ['add-login'])
        self.assertEqual([c['name'] for c in rows[0]['spec']['changes']], ['add-login', 'wip'])
        self.assertNotIn('validate', rows[0])

    def test_text_output(self):
        code, out, _ = self.run_cli('spec')
        self.assertEqual(code, 0)
        lines = out.splitlines()
        self.assertEqual(lines[0], '#1 Has spec - 2 open changes, 1 ready to archive, 0 specs')
        self.assertTrue(lines[1].split()[:4] == ['add-login', '2/2', 'complete', 'Add'])
        self.assertTrue(lines[2].split()[:3] == ['wip', '1/2', 'in-progress'])

    def test_one_workstream(self):
        code, out, _ = self.run_cli('spec', '1', '--json')
        d = json.loads(out)
        self.assertEqual((code, d['ws_id'], d['spec']['root']), (0, 1, self.repo))

    def test_workstream_without_a_root(self):
        for wid in ('2', '3', '7'):
            code, out, err = self.run_cli('spec', wid)
            self.assertEqual((code, err), (0, ''))
            self.assertIn('openspec/', out)
            self.assertIn('local path', out)
            self.assertEqual(len(out.strip().splitlines()), 1)
            code, out, _ = self.run_cli('spec', wid, '--json')
            d = json.loads(out)
            self.assertEqual((code, d['ws_id'], d['spec']), (0, int(wid), None))

    def test_explicit_id_of_a_parked_workstream_works(self):
        code, out, _ = self.run_cli('spec', '4', '--json')
        self.assertEqual((code, json.loads(out)['spec']['root']), (0, self.repo))

    def test_unknown_id_is_an_error(self):
        code, _, err = self.run_cli('spec', '99')
        self.assertEqual(code, 1)
        self.assertIn('not found', err)

    def test_usage_errors(self):
        for args in (('spec', 'abc'), ('spec', '1', '2'), ('spec', '--bogus'), ('spec', '-1')):
            self.assertEqual(self.run_cli(*args)[0], 64, args)

    def test_empty_board_message(self):
        self.sql("UPDATE workstreams SET repo=NULL")
        code, out, _ = self.run_cli('spec')
        self.assertEqual(code, 0)
        self.assertIn('No live workstream', out)
        self.assertEqual(json.loads(self.run_cli('spec', '--json')[1]), [])

    def test_validate_flag(self):
        fake = {'ok': False, 'passed': 1, 'failed': 1, 'items': [{'id': 'wip', 'valid': False, 'issues': ['file: broken thing']}]}
        with mock.patch.object(openspec, 'validate', return_value=fake) as v:
            code, out, _ = self.run_cli('spec', '--validate')
            self.assertEqual(code, 0)
            v.assert_called_once_with(self.repo)
            self.assertIn('validate: passed 1, failed 1', out)
            self.assertIn('wip: file: broken thing', out)
            rows = json.loads(self.run_cli('spec', '--json', '--validate')[1])
            self.assertEqual(rows[0]['validate'], fake)

    def test_validate_not_run_when_cli_missing(self):
        with mock.patch('shutil.which', return_value=None):
            code, out, _ = self.run_cli('spec', '1', '--validate')
        self.assertEqual(code, 0)
        self.assertIn('validate: not run (openspec CLI not found)', out)

    def test_never_changes_the_database(self):
        before = self.dump()
        counts = self.sql('SELECT (SELECT count(*) FROM events) e, (SELECT count(*) FROM workstreams) w, '
                          '(SELECT count(*) FROM suggestions) s')
        for args in (('spec',), ('spec', '--json'), ('spec', '1'), ('spec', '2', '--json'), ('spec', '99'), ('spec', '--validate')):
            with mock.patch('shutil.which', return_value=None):
                self.run_cli(*args)
        self.assertEqual(self.dump(), before)
        self.assertEqual(self.sql('SELECT (SELECT count(*) FROM events) e, (SELECT count(*) FROM workstreams) w, '
                                  '(SELECT count(*) FROM suggestions) s'), counts)


class TestTickRule(CliBase):
    def tick(self, today=TODAY):
        db = cli.connect()
        try:
            return cli.tick(db, today)
        finally:
            db.close()

    def keys(self):
        return {r['dedupe_key'] for r in self.sql("SELECT dedupe_key FROM suggestions WHERE status='open'")}

    def spec_keys(self):
        return {k for k in self.keys() if k.startswith('spec_ready')}

    def test_ready_change_makes_one_suggestion(self):
        make_change(self.repo, 'also-done', tasks='- [x] a\n')
        self.add('workstreams', id=1, title='Login work', repo=self.repo, last_activity=TODAY)
        self.tick()
        self.assertEqual(self.spec_keys(), {'spec_ready:workstreams:1'})
        s = self.sql("SELECT * FROM suggestions WHERE kind='spec_ready'")
        self.assertEqual(len(s), 1)
        s = s[0]
        self.assertEqual((s['title'], s['route_model'], s['comms'], s['ws_id']), ('Login work', 'haiku', 0, 1))
        self.assertEqual(s['detail'], '2 changes have every task done and are not archived: add-login, also-done')
        self.assertEqual(s['action'], 'Check the acceptance evidence, then archive with openspec')
        self.tick()  # a second tick adds nothing
        self.assertEqual(self.sql("SELECT count(*) n FROM suggestions WHERE kind='spec_ready'")[0]['n'], 1)

    def test_single_change_wording_and_name_cap(self):
        self.add('workstreams', id=1, title='w', repo=self.repo, last_activity=TODAY)
        self.tick()
        self.assertEqual(self.sql("SELECT detail FROM suggestions WHERE kind='spec_ready'")[0]['detail'],
                         '1 change has every task done and is not archived: add-login')
        for i in range(6):
            make_change(self.repo, 'x%d' % i, tasks='- [x] a\n')
        self.tick()
        d = self.sql("SELECT detail FROM suggestions WHERE kind='spec_ready'")[0]['detail']
        self.assertEqual(d, '7 changes have every task done and are not archived: add-login, x0, x1, x2, x3 and 2 more')

    def test_not_ready_gives_nothing(self):
        shutil.rmtree(os.path.join(self.repo, 'openspec', 'changes', 'add-login'))
        self.add('workstreams', id=1, title='w', repo=self.repo, last_activity=TODAY)
        self.tick()
        self.assertEqual(self.spec_keys(), set())

    def test_hidden_workstreams_get_nothing(self):
        self.add('workstreams', id=1, title='p1', repo=self.repo, status='parked', last_activity=TODAY)
        self.add('workstreams', id=2, title='p2', repo=self.repo, parked=1, last_activity=TODAY)
        self.add('workstreams', id=3, title='p3', repo=self.repo, status='done', last_activity=TODAY)
        self.add('workstreams', id=4, title='p4', repo=self.repo, status='closed', last_activity=TODAY)
        with mock.patch.object(openspec, 'summary') as summ:
            self.tick()
        summ.assert_not_called()
        self.assertEqual(self.spec_keys(), set())

    def test_slug_repo_does_not_load_the_module_or_raise(self):
        self.add('workstreams', id=1, title='w', repo='example/payments', last_activity=TODAY)
        self.add('workstreams', id=2, title='n', last_activity=TODAY)
        with mock.patch.object(openspec, 'spec_root') as root:
            self.tick()
        root.assert_not_called()
        self.assertEqual(self.spec_keys(), set())

    def test_suggestion_expires_when_archived(self):
        self.add('workstreams', id=1, title='w', repo=self.repo, last_activity=TODAY)
        self.tick()
        self.assertEqual(len(self.spec_keys()), 1)
        arch = os.path.join(self.repo, 'openspec', 'changes', 'archive', '2026-12-02-add-login')
        os.rename(os.path.join(self.repo, 'openspec', 'changes', 'add-login'), arch)
        r = self.tick()
        self.assertEqual(self.spec_keys(), set())
        self.assertEqual(self.sql("SELECT status FROM suggestions WHERE kind='spec_ready'")[0]['status'], 'expired')
        self.assertEqual(r['expired'], 1)

    def test_suggestion_expires_when_tasks_reopened(self):
        self.add('workstreams', id=1, title='w', repo=self.repo, last_activity=TODAY)
        self.tick()
        write(os.path.join(self.repo, 'openspec', 'changes', 'add-login', 'tasks.md'), '- [x] a\n- [ ] b\n')
        self.tick()
        self.assertEqual(self.spec_keys(), set())
        write(os.path.join(self.repo, 'openspec', 'changes', 'add-login', 'tasks.md'), '- [x] a\n- [x] b\n')
        self.tick()
        self.assertEqual(self.spec_keys(), {'spec_ready:workstreams:1'})

    def test_parked_later_expires_it(self):
        self.add('workstreams', id=1, title='w', repo=self.repo, last_activity=TODAY)
        self.tick()
        self.sql("UPDATE workstreams SET status='parked' WHERE id=1")
        self.tick()
        self.assertEqual(self.spec_keys(), set())

    def test_a_broken_workstream_does_not_stop_the_others(self):
        self.add('workstreams', id=1, title='w1', repo='~/definitely/missing', last_activity=TODAY)
        self.add('workstreams', id=2, title='w2', repo=self.repo, last_activity=TODAY)
        self.tick()
        self.assertEqual(self.spec_keys(), {'spec_ready:workstreams:2'})

    def test_old_database_gets_the_new_kind_by_migration(self):
        db = cli.connect()
        db.execute('DROP TABLE suggestions')
        old = cli.suggestions_ddl('suggestions').replace(",'spec_ready'", '')
        self.assertNotIn('spec_ready', old)
        db.execute(old)
        db.execute("INSERT INTO suggestions(kind,title,dedupe_key,detail) VALUES('stale','keep me','stale:workstreams:9','d')")
        db.execute('PRAGMA user_version=3')
        db.close()
        db = cli.connect(create=True)
        self.assertEqual(cli.migrate(db), 3)
        db.close()
        rows = self.sql('SELECT kind, title, detail FROM suggestions')
        self.assertEqual(rows, [{'kind': 'stale', 'title': 'keep me', 'detail': 'd'}])
        self.assertEqual({r['name'] for r in self.sql("SELECT name FROM sqlite_master WHERE type='index' AND name LIKE 'ix_sg_%'")},
                         {'ix_sg_ws', 'ix_sg_item', 'ix_sg_msg', 'ix_sg_appr', 'ix_sg_status'})
        self.add('workstreams', id=1, title='w', repo=self.repo, last_activity=TODAY)
        self.tick()
        self.assertEqual(self.spec_keys(), {'spec_ready:workstreams:1'})


class TestApiWs(CliBase):
    def test_spec_field(self):
        self.add('workstreams', id=1, title='with', repo=self.repo)
        self.add('workstreams', id=2, title='slug', repo='example/payments')
        self.add('workstreams', id=3, title='none')
        self.add('workstreams', id=4, title='home', repo='~/nowhere/at-all')
        db = cli.connect()
        try:
            d1, d2, d3, d4 = (cli.api_ws(db, i) for i in (1, 2, 3, 4))
        finally:
            db.close()
        self.assertEqual(d1['spec']['root'], self.repo)
        self.assertEqual(d1['spec']['ready'], ['add-login'])
        self.assertEqual([c['name'] for c in d1['spec']['changes']], ['add-login', 'wip'])
        self.assertIsNone(d2['spec'])
        self.assertIsNone(d3['spec'])
        self.assertIsNone(d4['spec'])
        json.dumps(d1)

    def test_no_subprocess_from_api(self):
        self.add('workstreams', id=1, title='with', repo=self.repo)
        db = cli.connect()
        try:
            with mock.patch('subprocess.run') as run, mock.patch('subprocess.Popen') as popen:
                cli.api_ws(db, 1)
        finally:
            db.close()
        run.assert_not_called()
        popen.assert_not_called()

    def test_failure_in_spec_read_gives_none(self):
        self.add('workstreams', id=1, title='with', repo=self.repo)
        db = cli.connect()
        try:
            with mock.patch.object(openspec, 'summary', side_effect=RuntimeError('boom')):
                d = cli.api_ws(db, 1)
        finally:
            db.close()
        self.assertIsNone(d['spec'])
        self.assertEqual(d['workstream']['id'], 1)


if __name__ == '__main__':
    unittest.main()
