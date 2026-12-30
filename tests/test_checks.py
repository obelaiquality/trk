"""Tests for saved checks (`trk check`, ingest evidence with via, `trk q checks_due`) and recorded misses (`trk miss`,
`trk misses`), schema v10. Temp folders and synthetic data only. Run: python3 -m unittest tests.test_checks"""
import contextlib, io, json, os, shutil, sqlite3, sys, tempfile, unittest

REAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REAL)
os.environ['XDG_CONFIG_HOME'] = tempfile.mkdtemp(prefix='trk-xdg-')  # trk init records a default tracker: never the real one
__import__('atexit').register(shutil.rmtree, os.environ['XDG_CONFIG_HOME'], True)
os.environ.pop('TRK_DB', None)
from trk import cli  # noqa: E402

SOURCES = ['chat', 'me', {'name': 'tracker_a', 'roles': ['work_items'], 'state_map': {'In Progress': 'open', 'Closed': 'done'}},
           {'name': 'code_host', 'roles': ['changes'], 'state_map': {'merged': 'done', 'draft': 'in_review'}}]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix='trk-ck-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db_file = os.path.join(self.tmp, 't.db')
        self.cfg_file = os.path.join(self.tmp, 'c.json')
        self.config()
        keys = ('TRK_ACTOR', 'TRK_SESSION', 'TRK_ME', 'TRK_CONFIG', 'TRK_DB')
        saved = (cli.DB, cli.CONFIG_FILE, {k: os.environ.get(k) for k in keys})
        cli.DB, cli.CONFIG_FILE = self.db_file, self.cfg_file
        os.environ['TRK_ACTOR'] = 'tester'
        for k in keys[1:]:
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
        self.ok('init')
        self.ok('add', 'ws', 'Sample row one')
        self.ok('add', 'ws', 'Sample row two')

    def config(self, **extra):
        with open(self.cfg_file, 'w') as f:
            json.dump(dict(me='Alex', sources=SOURCES, **extra), f)
        cli._config_cache.clear()

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def ok(self, *args):
        code, out, err = self.cli(*args)
        self.assertEqual(code, 0, err)
        return out.strip()

    def refuse(self, words, *args, code=1):
        c, out, err = self.cli(*args)
        self.assertEqual(c, code, (out, err))
        self.assertIn(words, err)
        return err

    def q(self, sql, *p):
        db = sqlite3.connect(self.db_file)
        db.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in db.execute(sql, p)]
        finally:
            db.close()

    def run_sql(self, sql, *p):
        db = sqlite3.connect(self.db_file)
        try:
            db.execute(sql, p)
            db.commit()
        finally:
            db.close()

    def view(self, name):
        return json.loads(self.ok('q', name, '--json'))

    def check(self, ref='ABC-1', state='In Progress', ws=1, via='tracker_a get ABC-1', *extra):
        return self.ok('check', str(ws), ref, 'state=' + state, 'via=' + via, *extra)

    def add_ref(self, ref='ABC-1', ws=1):
        return self.check(ref, 'In Progress', ws, 'tracker_a get ' + ref, 'source=tracker_a', 'kind=work_item')

    def checks(self):
        return self.q('SELECT * FROM checks ORDER BY id')


class Schema(Base):
    def test_fresh_database_is_v14_with_both_tables(self):
        self.assertEqual(self.q('PRAGMA user_version')[0]['user_version'], cli.SCHEMA_VERSION)
        self.assertEqual(self.q('SELECT count(*) n FROM checks')[0]['n'], 0)
        self.assertEqual(self.q('SELECT count(*) n FROM misses')[0]['n'], 0)

    def test_checks_is_append_only(self):
        self.add_ref()
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'append-only'):
            self.run_sql("UPDATE checks SET via='x'")
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'append-only'):
            self.run_sql('DELETE FROM checks')
        self.assertEqual(len(self.checks()), 1)

    def test_the_log_tables_cannot_be_reached_by_add_or_set(self):
        self.add_ref()
        self.assertEqual(self.cli('add', 'check', '1', 'ref=X', 'via=y')[0], 64)
        self.assertEqual(self.cli('add', 'misses', '1', 'claim=a', 'truth=b')[0], 64)
        self.assertEqual(self.cli('set', 'check:1', 'via=z')[0], 64)
        self.assertEqual(self.checks()[0]['via'], 'tracker_a get ABC-1')

    def test_a_v9_database_upgrades_with_its_rows(self):
        self.add_ref()
        self.ok('add', 'item', '1', 'Keep this item')
        self.ok('add', 'msg', '2', 'to=Sam', 'channel=chat', 'subject=Hello')
        self.ok('add', 'ref', '2', 'ref=D-1', 'kind=doc', 'state=open', 'source=me')
        before = {t: self.q('SELECT count(*) n FROM %s' % t)[0]['n'] for t in ('workstreams', 'items', 'messages', 'refs', 'events')}
        # make it a v9 file: no checks or misses, version 9
        for t in ('checks', 'misses'):
            self.run_sql('DROP TABLE %s' % t)
        self.run_sql('PRAGMA user_version=9')
        cli._cols_cache.clear()
        self.refuse('schema is old', 'q', 'needs_me')              # the commands refuse until init runs
        self.refuse('schema is old', 'check', '1', 'ABC-1', 'state=open', 'via=x')
        out = self.ok('init')
        self.assertIn('was v9', out)
        self.assertIn('schema v%d' % cli.SCHEMA_VERSION, out)
        self.assertEqual({t: self.q('SELECT count(*) n FROM %s' % t)[0]['n'] for t in before}, before)  # nothing lost
        self.assertEqual(self.q('SELECT count(*) n FROM checks')[0]['n'], 0)
        self.assertIn('schema v%d' % cli.SCHEMA_VERSION, self.ok('init'))               # idempotent
        self.assertEqual(self.q('SELECT count(*) n FROM refs')[0]['n'], 2)
        # the upgraded file works, and an old ref reads as never checked
        self.assertEqual({r['ref'] for r in self.view('checks_due')}, {'ABC-1', 'D-1'})
        self.assertIn('(first)', self.check('ABC-1', 'Closed'))

    def test_init_twice_keeps_the_log_rows(self):
        self.add_ref()
        self.ok('miss', '1', 'A claim', 'truth=The truth', 'type=other', 'source=chat')
        self.ok('init')
        self.assertEqual((len(self.checks()), self.q('SELECT count(*) n FROM misses')[0]['n']), (1, 1))


class Check(Base):
    def test_the_four_verdicts(self):
        self.assertEqual(self.add_ref(), 'ok check 1: ABC-1 new -> open [In Progress] (first)')
        self.assertEqual(self.check(state='In Progress'), 'ok check 2: ABC-1 open -> open [In Progress] (confirmed)')
        self.assertEqual(self.check(state='Closed'), 'ok check 3: ABC-1 open -> done [Closed] (changed)')
        self.assertEqual(self.check(state='Closed'), 'ok check 4: ABC-1 done -> done [Closed] (confirmed)')
        self.assertEqual(self.check(state='In Progress'), 'ok check 5: ABC-1 done -> open [In Progress] (reopened)')
        self.assertEqual([c['verdict'] for c in self.checks()], ['first', 'confirmed', 'changed', 'confirmed', 'reopened'])
        self.assertEqual([c['prev_state'] for c in self.checks()], [None, 'open', 'open', 'done', 'done'])

    def test_githubs_own_word_merged_reads_as_done_in_a_source_with_no_state_map(self):
        # P117: MERGED came out as unknown, so done_needs_proof refused a merged pull request
        out = self.check('PR-7', 'MERGED', 1, 'code_host get PR-7', 'source=chat', 'kind=change')
        self.assertIn('new -> done [MERGED]', out)
        self.assertEqual(self.q("SELECT state FROM refs WHERE ref='PR-7'")[0]['state'], 'done')

    def test_a_source_state_map_still_wins_over_the_plain_word(self):
        out = self.check('PR-8', 'merged', 1, 'code_host get PR-8', 'source=code_host', 'kind=change')
        self.assertIn('new -> done [merged]', out)

    def test_a_settled_ref_going_to_unknown_is_reopened(self):
        self.add_ref()
        self.check(state='Closed')
        self.assertIn('(reopened)', self.check(state='Triage'))           # not in the map: unknown, no longer finished
        self.assertEqual(self.q('SELECT state, raw_state FROM refs')[0], {'state': 'unknown', 'raw_state': 'Triage'})

    def test_cancelled_to_open_is_reopened_and_open_to_cancelled_is_changed(self):
        self.add_ref()
        self.assertIn('(changed)', self.check(state='cancelled'))
        self.assertIn('(reopened)', self.check(state='open'))

    def test_the_ref_row_is_written_through_the_normal_path(self):
        self.add_ref()
        self.run_sql("UPDATE refs SET checked_at='2026-01-01T00:00:00Z'")
        self.check(state='Closed', via='tracker_a get ABC-1')
        r = self.q('SELECT * FROM refs')[0]
        self.assertEqual((r['state'], r['raw_state'], r['source'], r['kind']), ('done', 'Closed', 'tracker_a', 'work_item'))
        self.assertGreater(r['checked_at'], '2026-01-01T00:00:00Z')
        c = self.checks()[-1]
        self.assertEqual((c['ws_id'], c['ref'], c['via'], c['actor'], c['raw_state']), (1, 'ABC-1', 'tracker_a get ABC-1', 'tester', 'Closed'))
        self.assertRegex(c['ts'], r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$')

    def test_source_and_kind_come_from_the_stored_row(self):
        self.add_ref()
        self.check(state='Closed')                     # no source=, no kind=: the row has them
        self.assertEqual(self.q('SELECT state FROM refs')[0]['state'], 'done')   # tracker_a's map was used

    def test_a_ref_added_by_hand_without_source_can_take_one(self):
        self.ok('add', 'ref', '1', 'ref=H-1', 'kind=doc', 'state=open')
        self.ok('check', '1', 'H-1', 'state=merged', 'via=read it', 'source=code_host', 'title=A title')
        r = self.q('SELECT * FROM refs')[0]
        self.assertEqual((r['source'], r['state'], r['kind'], r['title']), ('code_host', 'done', 'doc', 'A title'))
        self.assertEqual(self.checks()[0]['verdict'], 'first')    # the hand-set state was not a check

    def test_a_check_logs_one_event_with_no_free_text(self):
        self.add_ref()
        self.check(state='Closed', via='SECRET-VIA-TEXT')
        self.check(state='Closed', via='SECRET-VIA-TEXT')
        ev = self.q("SELECT kind, text FROM events WHERE text LIKE 'check %' ORDER BY id")
        self.assertEqual([e['kind'] for e in ev], ['note', 'note', 'field'])   # first, changed, confirmed (hidden in the timeline)
        self.assertEqual(ev[1]['text'], 'check ABC-1: open -> done (changed)')
        self.assertFalse([e for e in self.q('SELECT text FROM events') if 'SECRET-VIA' in e['text']])

    def test_session_and_actor_options(self):
        self.ok('check', '1', 'ABC-1', 'state=open', 'via=x', 'source=chat', 'kind=work_item', '--actor', 'sweeper', '--session', 's-9')
        c = self.checks()[0]
        self.assertEqual((c['actor'], c['session_id']), ('sweeper', 's-9'))

    def test_a_check_does_not_touch_the_workstream(self):
        before = self.q('SELECT status, last_activity, updated_at FROM workstreams WHERE id=1')
        self.add_ref()
        self.assertEqual(self.q('SELECT status, last_activity, updated_at FROM workstreams WHERE id=1'), before)

    def test_via_is_cleaned_to_one_line(self):
        self.ok('check', '1', 'ABC-1', 'state=open', 'via=a\nb\x1b[31m', 'source=chat', 'kind=work_item')
        self.assertEqual(self.checks()[0]['via'], 'a b[31m')

    # ---- bad input: nothing is written
    def test_refused_without_via(self):
        self.refuse('needs via', 'check', '1', 'ABC-1', 'state=open', 'source=chat', 'kind=work_item')
        self.refuse('needs via', 'check', '1', 'ABC-1', 'state=open', 'via=', 'source=chat', 'kind=work_item')
        self.refuse('needs via', 'check', '1', 'ABC-1', 'state=open', 'via=   ', 'source=chat', 'kind=work_item')
        self.assertEqual((self.checks(), self.q('SELECT * FROM refs')), ([], []))

    def test_refused_without_state(self):
        self.refuse('needs state', 'check', '1', 'ABC-1', 'via=x', 'source=chat', 'kind=work_item')
        self.refuse('needs state', 'check', '1', 'ABC-1', 'via=x', 'state= ', 'source=chat', 'kind=work_item')

    def test_unknown_workstream(self):
        self.refuse('workstream 99 not found', 'check', '99', 'ABC-1', 'state=open', 'via=x', 'source=chat', 'kind=work_item')
        self.refuse('usage: trk check', 'check', 'one', 'ABC-1', 'state=open', 'via=x', code=64)
        self.refuse('usage: trk check', 'check', '1', code=64)
        self.refuse('usage: trk check', 'check', code=64)
        self.assertEqual(self.checks(), [])

    def test_unknown_ref_needs_source_and_kind(self):
        self.refuse('is not on workstream 1 yet', 'check', '1', 'NEW-1', 'state=open', 'via=x')
        self.refuse('is not on workstream 1 yet', 'check', '1', 'NEW-1', 'state=open', 'via=x', 'source=chat')
        self.refuse('is not on workstream 1 yet', 'check', '1', 'NEW-1', 'state=open', 'via=x', 'kind=doc')
        self.assertEqual(self.q('SELECT * FROM refs'), [])

    def test_unknown_source_or_kind(self):
        self.refuse("source 'nowhere' is not in the config sources", 'check', '1', 'A-1', 'state=open', 'via=x', 'source=nowhere', 'kind=doc')
        self.refuse('kind', 'check', '1', 'A-1', 'state=open', 'via=x', 'source=chat', 'kind=spaceship')
        self.assertEqual((self.checks(), self.q('SELECT * FROM refs')), ([], []))

    def test_a_source_or_kind_that_differs_from_the_stored_ref_is_refused(self):
        self.add_ref()
        self.refuse('stored with source tracker_a, not chat', 'check', '1', 'ABC-1', 'state=open', 'via=x', 'source=chat')
        self.refuse('stored with kind work_item, not doc', 'check', '1', 'ABC-1', 'state=open', 'via=x', 'kind=doc')
        self.assertEqual(len(self.checks()), 1)
        self.ok('check', '1', 'ABC-1', 'state=open', 'via=x', 'source=tracker_a', 'kind=work_item')   # the same value is fine

    def test_unknown_field_and_overlong_text(self):
        self.refuse('unknown field', 'check', '1', 'A-1', 'state=open', 'via=x', 'checked_at=2020-01-01', code=64)
        self.refuse('unknown field', 'check', '1', 'A-1', 'state=open', 'via=x', 'verdict=first', code=64)
        self.refuse('too long', 'check', '1', 'A-1', 'state=open', 'via=' + 'v' * 201, 'source=chat', 'kind=doc')
        self.refuse('too long', 'check', '1', 'A-1', 'state=' + 's' * 101, 'via=x', 'source=chat', 'kind=doc')
        self.refuse('expected field=value', 'check', '1', 'A-1', 'oops', code=64)
        self.assertEqual(self.checks(), [])

    def test_crafted_values_are_stored_as_text(self):
        evil = "x'); DROP TABLE checks;--"
        self.ok('check', '1', evil, 'state=' + evil, 'via=' + evil, 'source=chat', 'kind=doc')
        c = self.checks()[0]
        self.assertEqual((c['ref'], c['via'], c['raw_state']), (evil, evil, evil))
        self.assertEqual(c['state'], 'unknown')

    def test_a_refused_check_leaves_no_ref_behind(self):
        self.refuse('workstream 99', 'check', '99', 'A-1', 'state=open', 'via=x', 'source=chat', 'kind=doc')
        self.refuse('is not on workstream 1 yet', 'check', '1', 'A-1', 'state=open', 'via=x')
        self.assertEqual((self.q('SELECT * FROM refs'), self.checks()), ([], []))


class GuardedCheck(Base):
    def revision(self):
        return json.loads(self.ok('brief', '1', '--json'))['revision']

    def snapshot(self):
        return [self.q('SELECT * FROM ' + t + ' ORDER BY id') for t in ('refs', 'checks', 'events', 'workstreams')]

    def command(self, state='open'):
        return ['check', '1', 'ABC-1', 'state=' + state, 'via=tracker_a get ABC-1', 'source=tracker_a',
                '--if-changed', '--if-event', self.revision()]

    def test_an_implicit_source_label_cannot_refresh_a_board(self):
        self.config(done_needs_proof=True)
        self.add_ref()
        self.check(state='Closed')
        self.ok('done', '1', 'Checked')
        self.add_ref(ws=2)
        self.ok('set', 'ref:2', 'state=cancelled')
        before = self.snapshot()
        # A legacy wrapper discarded its selection and sent one bare source name per row.
        # The source on a row can also change between the export and this request.
        for ws, state, via in [('1', 'open', 'tracker_a'), ('1', 'done', '  TRACKER_A '),
                               ('2', 'open', 'tracker_a'), ('2', 'done', 'code_host')]:
            self.refuse('read method', 'check', ws, 'ABC-1', 'state=' + state, 'via=' + via)
        self.refuse('is not on workstream', 'check', '1', 'MISSING', 'state=open', 'via=tracker_a')
        self.assertEqual(self.snapshot(), before)
        self.assertIn('(reopened)', self.ok(*self.command()))
        self.assertEqual(self.ok(*self.command()), 'no change')
        self.assertIn('(confirmed)', self.check())
        self.assertEqual(self.q('SELECT state FROM refs WHERE ws_id=2'), [{'state': 'cancelled'}])

    def test_a_connector_can_name_its_source_or_describe_the_read(self):
        with open(self.cfg_file, 'w') as f:
            json.dump({'sources': ['change log', 'code_host']}, f)
        cli._config_cache.clear()
        self.check('C-7', 'open', 1, 'change log', 'source=change log', 'kind=change')
        self.refuse('read method', 'check', '1', 'C-7', 'state=done', 'via=CHANGE   Log', 'source= ')
        self.assertIn('(confirmed)', self.check('C-7', 'open', 1, 'change log', 'source=change log'))
        self.assertIn('(changed)', self.check('C-7', 'done', 1, 'change log get C-7'))
        self.assertIn('(confirmed)', self.check('C-7', 'done', 1, 'git'))

    def test_distinct_proof_of_the_same_state_is_saved_once(self):
        self.add_ref()
        for n in (42, 45):
            for attempt in range(2):
                cmd = self.command()
                cmd[4] = 'via=verified result %s' % n
                self.assertIn('no change' if attempt else '(confirmed)', self.ok(*cmd))
        self.assertEqual([row['via'] for row in self.checks()],
                         ['tracker_a get ABC-1', 'verified result 42', 'verified result 45'])

    def test_first_check_retry_manual_change_and_reopen(self):
        self.config(done_needs_proof=True)
        self.ok('add', 'ref', '1', 'ref=ABC-1', 'source=tracker_a', 'kind=work_item', 'state=open')
        self.add_ref(ws=2)
        self.assertIn('(first)', self.ok(*self.command()))
        before = self.snapshot()
        self.assertEqual(self.ok(*self.command('In Progress')), 'no change')
        self.assertEqual(self.snapshot(), before)
        self.ok('set', 'ref:1', 'state=done')
        self.assertIn('(confirmed)', self.ok(*self.command('Closed')))
        self.ok('done', '1', 'Checked')
        self.assertIn('(reopened)', self.ok(*self.command()))
        self.assertEqual(self.q('SELECT status FROM workstreams WHERE id=1')[0]['status'], 'in_progress')
        self.assertEqual([c['ws_id'] for c in self.checks()], [2, 1, 1, 1])
        self.ok('set', 'ref:1', 'state=done')
        self.assertIn('(reopened)', self.ok(*self.command()))  # Only the last check matches.
        self.assertIn('(confirmed)', self.check())  # Ordinary checks still log every read.

    def test_guard_runs_before_a_no_op(self):
        self.add_ref()
        self.ok('claim', '1', '--as', 'iris')
        args = self.command()
        before = self.snapshot()
        self.refuse('iris holds #1', *args)
        self.refuse('changed since', *args[:-1], 'e0', '--actor', 'iris')
        self.assertEqual(self.ok(*args, '--actor', 'iris'), 'no change')
        self.assertEqual(self.snapshot(), before)

    def test_only_the_existing_source_and_ref_can_change(self):
        self.add_ref(ws=2)
        self.ok('add', 'ref', '1', 'ref=ABC-2', 'kind=doc')
        self.ok('add', 'ref', '1', 'ref=ABC-3', 'kind=doc', 'source=chat')
        args = self.command()
        before = self.snapshot()
        for ref in ('ABC-1', 'ABC-2', 'ABC-3'):
            self.refuse('existing ref', *args[:2], ref, *args[3:])
        for bad in (args[:-2], args[:6] + args[7:], args[:5] + args[6:], args[:5] + ['source= '] + args[6:],
                    args + ['source=chat'], args + ['--if-changed'], args[:2] + [' ABC-1'] + args[3:],
                    args + ['kind=doc'], args + ['url=here'], args + ['title=title']):
            self.refuse('--if-changed', *bad, code=64)
        self.assertEqual(self.snapshot(), before)


class Ingest(Base):
    def ingest(self, entries, code=0):
        path = os.path.join(self.tmp, 'ev.json')
        with open(path, 'w') as f:
            json.dump({'evidence': entries}, f)
        c, out, err = self.cli('ingest', path, '--no-render')
        self.assertEqual(c, code, err)
        return err

    def ev(self, **kw):
        d = {'ws': 1, 'role': 'work_items', 'source': 'tracker_a', 'ref': 'ABC-1', 'summary': 'Read it', 'proposed_state': 'In Progress'}
        d.update(kw)
        return d

    def test_with_via_a_check_is_saved(self):
        self.ingest([self.ev(via='tracker_a get ABC-1')])
        self.ingest([self.ev(via='tracker_a get ABC-1', proposed_state='Closed')])
        self.assertEqual([(c['verdict'], c['state'], c['via']) for c in self.checks()],
                         [('first', 'open', 'tracker_a get ABC-1'), ('changed', 'done', 'tracker_a get ABC-1')])
        self.assertEqual(self.q('SELECT kind, source, state FROM refs')[0], {'kind': 'work_item', 'source': 'tracker_a', 'state': 'done'})
        self.assertTrue([e for e in self.q('SELECT text FROM events') if e['text'].startswith('evidence (work_items, tracker_a) ABC-1: Read it [done, changed]')])

    def test_without_via_it_stays_a_proposal(self):
        self.ingest([self.ev()])
        self.assertEqual(self.checks(), [])
        r = self.q('SELECT * FROM refs')[0]
        self.assertEqual((r['state'], r['raw_state'], r['kind'], r['source']), ('open', 'In Progress', 'work_item', 'tracker_a'))
        self.assertTrue(r['checked_at'])                      # today's behaviour, unchanged
        self.assertEqual([e['text'] for e in self.q("SELECT text FROM events WHERE text LIKE 'evidence%'")],
                         ['evidence (work_items, tracker_a) ABC-1: Read it [open]'])
        self.assertEqual([r['ref'] for r in self.view('checks_due')], ['ABC-1'])   # a proposal does not clear the due list

    def test_via_needs_a_ref_and_a_state(self):
        for bad in (self.ev(via='x', ref=None), self.ev(via='x', proposed_state=None), self.ev(via='  '), self.ev(via=5)):
            self.ingest([bad], code=1)
        self.assertEqual((self.checks(), self.q('SELECT * FROM refs')), ([], []))

    def test_one_bad_entry_rejects_the_file(self):
        self.ingest([self.ev(via='x'), self.ev(via='x', ref='ABC-2', source='nowhere')], code=1)
        self.assertEqual((self.checks(), self.q('SELECT * FROM refs')), ([], []))

    def test_a_known_ref_keeps_its_kind_when_the_role_differs(self):
        self.add_ref()
        self.ingest([self.ev(via='x', role='changes', proposed_state='Closed')])
        self.assertEqual(self.q('SELECT kind, state FROM refs')[0], {'kind': 'work_item', 'state': 'done'})

    def test_ingest_takes_the_source_it_names_for_a_known_ref(self):
        self.ok('add', 'ref', '1', 'ref=ABC-1', 'kind=work_item', 'state=open', 'source=me')      # added by hand
        self.ingest([self.ev(via='x')])
        self.assertEqual(self.q('SELECT source, state FROM refs')[0], {'source': 'tracker_a', 'state': 'open'})
        self.assertEqual([c['verdict'] for c in self.checks()], ['first'])
        self.assertTrue([e for e in self.q('SELECT text FROM events') if '[open, first, source was me]' in e['text']])
        self.ingest([self.ev(via='x', source='code_host', proposed_state='merged')])               # normalised by the new source
        self.assertEqual(self.q('SELECT source, state FROM refs')[0], {'source': 'code_host', 'state': 'done'})
        self.assertEqual(len(self.checks()), 2)

    def test_url_and_title_are_kept_for_a_new_ref(self):
        self.ingest([self.ev(via='x', url='https://tracker.example.org/ABC-1', title='A title')])
        self.assertEqual(self.q('SELECT url, title FROM refs')[0], {'url': 'https://tracker.example.org/ABC-1', 'title': 'A title'})


class ChecksDue(Base):
    def set_check(self, ref_id, days):
        """Make the only check of a ref `days` old. The table is append-only, so a test drops the triggers first."""
        import time
        r = self.q('SELECT * FROM refs WHERE id=?', ref_id)[0]
        for t in ('update', 'delete'):
            self.run_sql('DROP TRIGGER IF EXISTS tg_checks_%s' % t)
        self.run_sql('DELETE FROM checks WHERE ref_id=?', ref_id)
        if days is not None:
            ts = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() - days * 86400))
            self.run_sql("INSERT INTO checks(ts, ws_id, ref_id, ref, state, verdict, via) VALUES(?,?,?,?,?,'confirmed','test')",
                         ts, r['ws_id'], ref_id, r['ref'], r['state'])

    def due(self):
        return [(r['ref'], r['limit_days']) for r in self.view('checks_due')]

    def test_a_fresh_check_is_not_due_and_a_never_checked_ref_is(self):
        self.add_ref('ABC-1')
        self.ok('add', 'ref', '1', 'ref=H-1', 'kind=doc', 'state=open', 'source=me')   # by hand: never checked
        self.assertEqual(self.due(), [('H-1', 7)])
        row = self.view('checks_due')[0]
        self.assertIsNone(row['last_checked'])
        self.assertIsNone(row['age_days'])

    def test_settled_refs_are_never_due(self):
        self.ok('add', 'ref', '1', 'ref=D-1', 'kind=doc', 'state=done', 'source=me')
        self.ok('add', 'ref', '1', 'ref=D-2', 'kind=doc', 'state=cancelled', 'source=me')
        self.assertEqual(self.due(), [])                                   # never checked, but settled
        self.set_check(1, 400)
        self.assertEqual(self.due(), [])                                   # an old check changes nothing

    def test_oldest_first_and_never_checked_before_all(self):
        for ref in ('A-1', 'A-2', 'A-3'):
            self.add_ref(ref)
        self.assertEqual(self.due(), [])
        self.set_check(1, 20)
        self.set_check(2, 40)
        self.assertEqual([r for r, _ in self.due()], ['A-2', 'A-1'])        # oldest first
        self.set_check(3, None)
        self.assertEqual([r for r, _ in self.due()], ['A-3', 'A-2', 'A-1'])  # never checked first
        self.assertEqual([r['age_days'] for r in self.view('checks_due')], [None, 40, 20])

    def test_limits_per_kind_and_default(self):
        self.config(check_days={'default': 10, 'change': 2})
        self.add_ref('A-1')
        self.ok('check', '1', '#7', 'state=draft', 'via=read', 'source=code_host', 'kind=change')
        self.ok('check', '1', 'D-1', 'state=open', 'via=read', 'source=me', 'kind=doc')
        for rid in (1, 2, 3):
            self.set_check(rid, 5)
        # 5 days old: over the change limit (2), under the default (10) for the work item and the doc
        self.assertEqual(self.due(), [('#7', 2)])
        self.config(check_days={'change': 9})
        self.assertEqual(self.due(), [])                                    # the default stays 7: 5 days is fresh
        self.config(check_days={'default': 3})
        self.assertEqual(sorted(self.due()), [('#7', 3), ('A-1', 3), ('D-1', 3)])

    def test_default_limit_is_review_days(self):
        self.assertEqual(cli.config()['check_days'], {k: cli.REVIEW_DAYS for k in ['default', 'work_item', 'change', 'doc', 'message', 'meeting']})

    def test_parked_closed_and_done_rows_are_left_out(self):
        for w in (1, 2):
            self.ok('add', 'ref', str(w), 'ref=R-%d' % w, 'kind=doc', 'state=open', 'source=me')
        self.assertEqual(len(self.due()), 2)
        self.ok('park', '1', 'on hold')
        self.assertEqual([r for r, _ in self.due()], ['R-2'])
        self.ok('set', '2', 'status=closed', 'status_reason=taken over')
        self.assertEqual(self.due(), [])

    def test_a_ref_with_no_kind_uses_the_default(self):
        self.ok('add', 'ref', '1', 'ref=N-1', 'state=open', 'source=me')
        self.assertEqual(self.due(), [('N-1', 7)])

    def test_bad_check_days_config(self):
        for bad in ({'default': 0}, {'default': 366}, {'default': True}, {'default': '7'}, {'default': 1.5}, {'weekly': 3}, [7], 7):
            self.config(check_days=bad)
            self.refuse('check_days must map', 'q', 'checks_due')
        self.config(check_days={})
        self.assertEqual(cli.config()['check_days']['default'], 7)           # an empty object keeps the defaults

    def test_the_commands_and_the_view_are_listed_in_help(self):
        c, out, err = self.cli('help')
        self.assertIn('checks_due', out)
        self.assertRegex(out, r'check <ws> <ref>')
        self.assertRegex(out, r'miss <ws>')
        self.assertIn('misses [--json]', out)


class Miss(Base):
    def miss(self, claim='Said the reply was still owed', *extra, **kw):
        a = ['miss', '1', claim, 'truth=It was sent on Tuesday', 'type=already_done', 'source=chat'] + list(extra)
        return self.ok(*a)

    def test_record_a_miss(self):
        self.assertEqual(self.miss(), 'ok miss 1 (already_done)')
        m = self.q('SELECT * FROM misses')[0]
        self.assertEqual((m['ws_id'], m['claim'], m['truth'], m['type'], m['source'], m['caught_by'], m['actor']),
                         (1, 'Said the reply was still owed', 'It was sent on Tuesday', 'already_done', 'chat', 'user', 'tester'))
        self.assertIsNone(m['since'])
        self.assertIsNone(m['days_wrong'])

    def test_days_wrong_comes_from_since(self):
        import datetime
        since = (datetime.date.today() - datetime.timedelta(days=9)).isoformat()
        self.miss('A claim', 'since=' + since, 'caught_by=check')
        m = self.q('SELECT * FROM misses')[0]
        self.assertEqual((m['since'], m['days_wrong'], m['caught_by']), (since, 9, 'check'))
        self.miss('Same day', 'since=today')
        self.assertEqual(self.q('SELECT days_wrong FROM misses WHERE id=2')[0]['days_wrong'], 0)

    def test_the_row_gets_an_event_without_the_free_text(self):
        self.ok('add', 'item', '1', 'An item')
        self.miss('SECRET-CLAIM', 'item=1', 'since=2026-12-01')
        ev = self.q("SELECT * FROM events WHERE text LIKE 'miss %'")
        self.assertEqual(len(ev), 1)
        self.assertEqual((ev[0]['ws_id'], ev[0]['item_id'], ev[0]['kind']), (1, 1, 'note'))
        self.assertRegex(ev[0]['text'], r'^miss 1 \(already_done, source: chat, \d+ days wrong\)$')
        self.assertFalse([e for e in self.q('SELECT text FROM events') if 'SECRET' in e['text'] or 'Tuesday' in e['text']])
        self.assertEqual(self.q('SELECT item_id FROM misses')[0]['item_id'], 1)

    def test_every_type_and_caught_by_value_is_accepted(self):
        for t in ('already_done', 'missed_reply', 'stale_state', 'wrong_person', 'wrong_fact', 'other'):
            self.ok('miss', '1', 'c ' + t, 'truth=t', 'type=' + t, 'source=me')
        self.assertEqual(self.q('SELECT count(*) n FROM misses')[0]['n'], 6)

    def test_bad_input_writes_nothing(self):
        base = ['miss', '1', 'A claim', 'truth=T', 'type=other', 'source=chat']
        self.refuse('is not one of already_done', 'miss', '1', 'c', 'truth=t', 'type=bogus', 'source=chat')
        self.refuse('is not one of already_done', 'miss', '1', 'c', 'truth=t', "type=other'); DROP TABLE misses;--", 'source=chat')
        self.refuse('is not one of chat, me', 'miss', '1', 'c', 'truth=t', 'type=other', 'source=nowhere')
        self.refuse('is not one of user, check', *(base + ['caught_by=robot']))
        self.refuse('is not a date', *(base + ['since=yesterday']))
        self.refuse('is not a date', *(base + ['since=2026-02-30']))
        self.refuse('in the future', *(base + ['since=2999-01-01']))
        self.refuse('workstream 99 not found', 'miss', '99', 'c', 'truth=t', 'type=other', 'source=chat')
        self.refuse('is not an item of workstream 1', *(base + ['item=7']))
        self.refuse('is not an item of workstream 1', *(base + ['item=x']))
        self.refuse('claim is too long', 'miss', '1', 'c' * 501, 'truth=t', 'type=other', 'source=chat')
        self.refuse('truth is required', 'miss', '1', 'c', 'type=other', 'source=chat')
        self.refuse('truth is required', 'miss', '1', 'c', 'truth=', 'type=other', 'source=chat')
        self.refuse('claim is required', 'miss', '1', '   ', 'truth=t', 'type=other', 'source=chat')
        self.refuse('needs type=', 'miss', '1', 'c', 'truth=t', 'source=chat', code=64)
        self.refuse('needs source=', 'miss', '1', 'c', 'truth=t', 'type=other', code=64)
        self.refuse('unknown field', *(base + ['days_wrong=5']), code=64)
        self.refuse('usage: trk miss', 'miss', 'x', 'c', code=64)
        self.refuse('usage: trk miss', 'miss', '1', code=64)
        self.assertEqual(self.q('SELECT count(*) n FROM misses')[0]['n'], 0)

    def test_an_item_of_another_workstream_is_refused(self):
        self.ok('add', 'item', '2', 'Other row item')
        self.refuse('is not an item of workstream 1', 'miss', '1', 'c', 'truth=t', 'type=other', 'source=chat', 'item=1')


class MissesReport(Base):
    def add(self, n, type='stale_state', source='chat', caught_by='user'):
        for i in range(n):
            self.ok('miss', '1', 'claim %s %d' % (type, i), 'truth=t', 'type=' + type, 'source=' + source, 'caught_by=' + caught_by)

    def test_empty(self):
        out = self.ok('misses')
        self.assertIn('No misses recorded yet', out)
        self.assertEqual(json.loads(self.ok('misses', '--json')),
                         {'total': 0, 'ranked': False, 'min_for_ranking': 5, 'by_type': [], 'by_source': [], 'by_week': [], 'recent': []})

    def test_below_five_it_lists_the_claims_and_ranks_nothing(self):
        self.add(2)
        self.add(2, type='other', source='me')
        out = self.ok('misses')
        self.assertIn('4 misses recorded. Rankings start at 5', out)
        self.assertIn('claimed: claim stale_state 0', out)
        self.assertIn('truth:   t', out)
        for word in ('By type', 'By source', 'By week', 'Known blind spots'):
            self.assertNotIn(word, out)
        j = json.loads(self.ok('misses', '--json'))
        self.assertEqual((j['total'], j['ranked'], j['by_type'], j['by_source'], j['by_week']), (4, False, [], [], []))
        self.assertEqual(len(j['recent']), 4)
        self.assertEqual(j['recent'][0]['id'], 4)                           # newest first

    def test_one_miss_reads_in_the_singular(self):
        self.add(1)
        self.assertIn('1 miss recorded.', self.ok('misses'))

    def test_five_or_more_ranks_by_count_split_by_who_caught_it(self):
        self.add(3, 'stale_state', 'chat', 'user')
        self.add(1, 'stale_state', 'chat', 'check')
        self.add(2, 'already_done', 'me', 'user')
        self.add(1, 'wrong_fact', 'tracker_a', 'check')
        j = json.loads(self.ok('misses', '--json'))
        self.assertEqual((j['total'], j['ranked']), (7, True))
        self.assertEqual(j['by_type'], [{'key': 'stale_state', 'count': 4, 'user': 3, 'check': 1},
                                         {'key': 'already_done', 'count': 2, 'user': 2, 'check': 0},
                                         {'key': 'wrong_fact', 'count': 1, 'user': 0, 'check': 1}])
        self.assertEqual([(s['key'], s['count']) for s in j['by_source']], [('chat', 4), ('me', 2), ('tracker_a', 1)])
        self.assertEqual(len(j['by_week']), 1)
        self.assertEqual(j['by_week'][0]['count'], 7)
        self.assertRegex(j['by_week'][0]['key'], r'^\d{4}-\d\d-\d\d$')
        self.assertEqual(len(j['recent']), 5)
        out = self.ok('misses')
        self.assertIn('Known blind spots (7 misses)', out)
        self.assertRegex(out, r'stale_state\s+4\s+\(user 3, check 1\)')
        self.assertLess(out.index('stale_state'), out.index('already_done'))
        self.assertIn('Last 5:', out)

    def test_ties_are_listed_by_name_and_weeks_newest_first(self):
        self.add(3, 'other', 'me')
        self.add(3, 'already_done', 'chat')
        self.run_sql("UPDATE misses SET ts='2026-11-02T10:00:00Z' WHERE id<=2")      # a Monday
        self.run_sql("UPDATE misses SET ts='2026-11-12T10:00:00Z' WHERE id=3")       # the Thursday of the week after
        j = json.loads(self.ok('misses', '--json'))
        self.assertEqual([t['key'] for t in j['by_type']], ['already_done', 'other'])
        weeks = [(w['key'], w['count']) for w in j['by_week']]
        self.assertEqual(weeks[-2:], [('2026-11-09', 1), ('2026-11-02', 2)])
        self.assertEqual(weeks, sorted(weeks, reverse=True))

    def test_extra_arguments_are_a_usage_error(self):
        self.refuse('usage: trk misses', 'misses', 'now', code=64)
        self.refuse('unknown option', 'misses', '--all', code=64)


class ExportAndStats(Base):
    def setUp(self):
        super().setUp()
        self.add_ref()
        self.check(state='Closed', via='SECRET-VIA tracker_a get ABC-1')
        self.ok('miss', '1', 'SECRET-CLAIM', 'truth=SECRET-TRUTH', 'type=stale_state', 'source=chat')

    def test_export_includes_the_tables(self):
        d = json.loads(self.ok('export', '--json'))
        self.assertEqual([c['via'] for c in d['checks']][-1], 'SECRET-VIA tracker_a get ABC-1')
        self.assertEqual((d['misses'][0]['claim'], d['misses'][0]['truth']), ('SECRET-CLAIM', 'SECRET-TRUTH'))
        self.assertEqual(sorted(d), sorted(['generated_at', 'redacted'] + cli.ALL_TABLES))

    def test_redact_drops_the_free_text_everywhere(self):
        text = self.ok('export', '--json', '--redact')
        for secret in ('SECRET-VIA', 'SECRET-CLAIM', 'SECRET-TRUTH'):
            self.assertNotIn(secret, text)
        d = json.loads(text)
        self.assertEqual(len(d['checks']), 2)
        self.assertEqual(len(d['misses']), 1)
        for c in d['checks']:
            self.assertNotIn('via', c)
        for m in d['misses']:
            self.assertEqual({'claim', 'truth'} & set(m), set())
        self.assertEqual((d['misses'][0]['type'], d['misses'][0]['source']), ('stale_state', 'chat'))

    def test_redact_drops_the_rows_of_a_parked_workstream(self):
        self.ok('park', '1', 'hold')
        d = json.loads(self.ok('export', '--json', '--redact'))
        self.assertEqual((d['checks'], d['misses']), ([], []))

    def test_stats_counts_both(self):
        j = json.loads(self.ok('stats', '--json'))
        self.assertEqual((j['counts']['checks'], j['counts']['misses']), (2, 1))
        self.assertIn('checks', self.ok('stats'))

    def test_the_new_text_is_not_searchable_through_events(self):
        self.assertEqual(self.ok('search', 'SECRET').count('SECRET-CLAIM'), 0)


if __name__ == '__main__':
    unittest.main()
