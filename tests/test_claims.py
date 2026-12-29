"""Tests for claims (docs/AGENT-BOARD.md): one winner, a lease that ends and that each write renews, no silent takeover, the ready list.
Temp folders, throw-away repositories and invented data only. Run: python3 -m unittest tests.test_claims"""
import json, os, subprocess, sys, unittest
from unittest import mock

REAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REAL)
from tests.test_worktrees import Board  # noqa: E402
from trk import claims, cli, wt  # noqa: E402

PAST, SOON = '2026-01-01T00:00:00Z', '2099-01-01T00:00:00Z'


class Claiming(Board):
    def claim(self, n, who='w1', *args):
        return json.loads(self.ok('claim', str(n), '--as', who, '--json', *args))

    def row(self, n):
        return dict(self.sql('SELECT * FROM claims WHERE ws_id=?', n)[0])

    def lapse(self, n):
        self.d.execute('UPDATE claims SET until=? WHERE ws_id=?', (PAST, n))
        self.d.commit()

    def left(self, n):
        """Minutes to the end of the lease."""
        import calendar
        return round((calendar.timegm(cli.time.strptime(self.row(n)['until'], '%Y-%m-%dT%H:%M:%SZ')) - cli.time.time()) / 60)

    def ready(self, who='somebody'):
        with mock.patch.dict(os.environ, {'TRK_ACTOR': who}):
            return [r['id'] for r in json.loads(self.ok('q', 'ready', '--json'))]

    def many(self, k, *args):
        """k processes run the same trk command at once, each with its own name -> [(exit code, output, error)]."""
        env = dict(os.environ, TRK_DB=self.db_file, TRK_CONFIG=os.path.join(self.tmp, 'c.json'))
        gate = os.path.join(self.tmp, 'go')
        code = ('import os,sys,time\nsys.path.insert(0,%r)\nfrom trk import cli\nopen(%r+sys.argv[1],"w").close()\n'
                'while not os.path.exists(%r): time.sleep(0.005)\nsys.exit(cli.main(sys.argv[2:]+["--as",sys.argv[1]]))' % (REAL, gate + '-', gate))
        ps = [subprocess.Popen([sys.executable, '-c', code, 'w%d' % i] + list(args), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE) for i in range(k)]
        while sum(f.startswith('go-') for f in os.listdir(self.tmp)) < k:
            cli.time.sleep(0.02)
        open(gate, 'w').close()
        return [(p.returncode, out.decode(), err.decode()) for p in ps for out, err in [p.communicate(timeout=90)]]


class Winner(Claiming):
    def test_twenty_processes_one_winner(self):
        n = self.ws('Fix the importer')
        said = self.many(20, 'claim', str(n))
        won = [x for x in said if x[0] == 0]
        self.assertEqual(len(won), 1, said)
        holder = self.row(n)['holder']
        self.assertIn('yours, %s, until' % holder, won[0][1])
        for code, _, err in said:
            if code:
                self.assertEqual(code, 1)
                self.assertIn('%s holds #%d until' % (holder, n), err)
        self.assertEqual(len(self.sql("SELECT * FROM events WHERE text LIKE 'claim: none -> %'")), 1)

    def test_twenty_processes_take_the_next_one(self):
        ids = {self.ws('Ticket %d' % i) for i in range(15)}
        said = self.many(20, 'claim', '--next', '--json')
        got = [json.loads(out)['ws_id'] for code, out, _ in said if code == 0]
        self.assertEqual((len(got), set(got)), (15, ids), said)
        self.assertEqual([out for code, out, _ in said if code], ['null\n'] * 5)


class Lease(Claiming):
    def test_worker_finish_from_the_brief_keeps_identity_and_revision_P1596(self):
        import shlex
        with mock.patch.dict(os.environ, TRK_ACTOR='shell', TRK_PROG='python3 tools/board.py task'):
            for change in ('unchanged', 'message', 'reassignment'):
                with self.subTest(change=change):
                    n = self.ws('Deploy', next_step='Check this release')
                    brief = self.claim(n, 'artist', '--brief')
                    done, = [s for s in brief['commands'] if ' done ' in s]
                    command = shlex.split(done.replace('<the check that passed>', 'two checks passed'))
                    self.assertEqual(command[:3], ['python3', 'tools/board.py', 'task'])
                    if change == 'message':
                        self.ok('tell', str(n), 'Wait for the new asset', '--as', 'lead')
                    if change == 'reassignment':
                        self.ok('release', str(n), '--as', 'artist')
                        self.claim(n, 'editor')
                    if change == 'unchanged':
                        self.ok(*command[3:])
                        self.assertIsNotNone(self.row(n)['ended_at'])
                        row = self.sql('SELECT status, next_step, status_reason FROM workstreams WHERE id=?', n)[0]
                        self.assertEqual(tuple(row), ('done', None, 'two checks passed'))
                        actor, = self.sql("SELECT actor FROM events WHERE ws_id=? AND kind='status' ORDER BY id DESC LIMIT 1", n)[0]
                        self.assertEqual(actor, 'artist')
                    else:
                        self.bad(*command[3:])
                        self.assertEqual(self.status(n), 'in_progress')
                        self.assertIsNone(self.row(n)['ended_at'])
                        self.assertEqual(self.row(n)['holder'], 'editor' if change == 'reassignment' else 'artist')

    def test_the_guarded_finish_respects_the_owner_and_other_holds(self):
        for action in ('foreign', 'pending', 'items', 'hidden', 'decision', 'release'):
            with self.subTest(action=action):
                n = self.ws('Build', next_step='Check files')
                self.claim(n)
                if action == 'items':
                    i = self.item(n)
                if action == 'pending':
                    self.ins('decisions', ws_id=n, question='Use this?', status='open')
                if action == 'hidden':
                    self.ok('set', str(n), 'boundary_ok=0')
                if action in ('decision', 'release'):
                    self.ok('set', str(n), 'stage=decision' if action == 'decision' else 'stage=integration', 'waiting_on=player')
                event = cli.row_revision(self.d, n)
                opts = ('--actor', 'other' if action == 'foreign' else 'w1', '--if-event', event)
                self.bad('done', str(n), 'two checks', *opts)
                self.assertEqual(cli.row_revision(self.d, n), event)
                self.assertIsNone(self.row(n)['ended_at'])
                if action == 'items':
                    self.bad('done', str(n), 'two checks', *opts, '--items', 'move=99999')
                    self.assertEqual(cli.row_revision(self.d, n), event)
                    self.assertIsNone(self.row(n)['ended_at'])
                    self.usage('done', 'item:%d' % i, 'two checks', *opts)
                    self.usage('done', str(n), *opts)
                    self.ok('done', str(n), 'two checks', *opts, '--items', 'close')
                    self.assertIsNotNone(self.row(n)['ended_at'])
                    self.assertEqual(self.status(n), 'done')

    def test_progress_and_handoff_commands_use_only_the_readers_own_claim(self):
        import shlex
        with mock.patch.dict(os.environ, TRK_ACTOR='shell', TRK_PROG='python3 tools/board.py task'):
            n = self.ws('Review')
            claim = self.claim(n, 'artist', '--brief')
            note, hand, _ = claim['commands']
            for name in ('viewer', 'artist'):
                brief = json.loads(self.ok('brief', str(n), '--as', name, '--json'))
                self.assertEqual(any('--as artist' in s or '--actor artist' in s for s in brief['commands']), name == 'artist')
            self.ok(*shlex.split(note)[3:])
            self.assertEqual(self.sql('SELECT actor FROM events WHERE ws_id=? ORDER BY id DESC LIMIT 1', n)[0][0], 'artist')
            self.bad(*shlex.split(hand.replace('head=SHA', 'head=none'))[3:])
            fresh = json.loads(self.ok('brief', str(n), '--as', 'artist', '--json'))
            submit = fresh['commands'][1].replace('head=SHA', 'head=none')
            self.ok(*shlex.split(submit)[3:])
            self.assertIsNotNone(self.row(n)['ended_at'])
            self.assertEqual(self.status(n), 'waiting')

    def test_done_by_the_holder_never_revives_an_invisible_lease_P1590(self):
        for finish in ('plain', 'close items', 'move items'):
            with self.subTest(finish=finish):
                n, other = self.ws(), self.ws()
                self.claim(n)
                self.ok('handback', str(n), 'status=in_progress', 'head=none', 'proved=ok',
                        'red=none', 'lead=next', '--as', 'w1')
                options = []
                if finish != 'plain':
                    self.item(n)
                    options = ['--items', 'close' if finish == 'close items' else 'move=%d' % other]
                self.ok('done', str(n), 'verified', '--actor', 'w1', *options)
                self.ok('event', str(other), 'Another write', '--actor', 'w1')
                self.ok('set', str(n), 'status=in_progress', '--actor', 'w2')
                self.assertIsNotNone(self.row(n)['ended_at'])
                self.claim(n, 'w2')

    def test_done_does_not_release_a_different_owner_an_item_or_a_refused_finish(self):
        for action in ('another actor', 'item', 'rollback', 'set', 'retry'):
            with self.subTest(action=action):
                n = self.ws()
                self.claim(n)
                if action == 'another actor':
                    self.ok('done', str(n), 'checked', '--actor', 'w2')
                elif action == 'item':
                    self.ok('done', 'item:%d' % self.item(n), '--actor', 'w1')
                elif action == 'rollback':
                    self.item(n)
                    self.bad('done', str(n), 'checked', '--actor', 'w1', '--items', 'move=9999')
                else:
                    self.ok('set', str(n), 'status=done', '--actor', 'w1')
                    if action == 'retry':
                        self.ok('done', str(n), '--actor', 'w1', '--items', 'close')
                self.assertIsNone(self.row(n)['ended_at'])

    def test_claim_prints_what_the_agent_needs(self):
        n = self.ws('Fix the importer', next_step='Read the log')
        folder = self.folder('one')
        self.ok('wt', 'add', str(n), folder, '--branch', 'feat/a', '--as', 'w9')
        self.assertIn('git cannot read it', self.bad('claim', str(n), '--as', 'w1'))
        self.git('init', '-q', '-b', 'feat/a', folder)
        out = self.ok('claim', str(n), '--as', 'w1')
        self.assertRegex(out, r'^ok #%d is yours, w1, until \w+ \d+ \w+ [\d:]+: Fix the importer\n  next: Read the log\n  open worktree: .*/one \(feat/a, w9\)\n$' % n)
        self.assertEqual(self.left(n), 240)
        ev = self.sql("SELECT actor, kind, text FROM events WHERE text LIKE 'claim:%'")
        self.assertEqual([tuple(e) for e in ev], [('w1', 'field', 'claim: none -> w1')])

    def test_only_a_live_lease_holds(self):
        n = self.ws('A')
        self.claim(n)
        self.assertIn('w1 holds #%d until' % n, self.bad('claim', str(n), '--as', 'w2'))
        self.assertIn('w1 holds', self.bad('claim', str(n), '--as', 'w2', '--take'), 'nobody takes a live lease')
        self.lapse(n)
        out = self.ok('claim', str(n), '--as', 'w2')
        self.assertIn('before: w1, whose lease ended', out)
        self.assertEqual(self.row(n)['holder'], 'w2')
        self.assertIn('claim: w1 (lease ended) -> w2', self.sql('SELECT text FROM events ORDER BY id DESC')[0][0])

    def test_any_write_of_the_holder_renews_and_no_other(self):
        n, other = self.ws('A'), self.ws('B')
        self.claim(n, 'w1', '--for', '90m')
        for args in (('event', str(n), 'half done', '--actor', 'w1'), ('set', str(other), 'next_step=x', '--actor', 'w1'), ('wt', 'add', str(other), self.tmp, '--as', 'w1')):
            self.lapse(n)
            self.ok(*args)
            self.assertEqual(self.left(n), 90, args)
        self.lapse(n)
        self.ok('event', str(n), 'a note from the lead', '--actor', 'lead')
        self.ok('ls')
        self.assertEqual(self.row(n)['until'], PAST)
        self.ok('release', str(n), '--as', 'w1')
        self.lapse(n)
        self.ok('event', str(n), 'x', '--actor', 'w1')
        self.assertIsNotNone(self.row(n)['ended_at'], 'a write does not bring an ended claim back')
        self.assertEqual(self.row(n)['until'], PAST)

    def test_the_holder_of_a_worktree_renews_with_no_name_given(self):
        os.environ.pop('TRK_ACTOR')
        n = self.ws('A')
        os.chdir(self.tree(self.repo(), 'feat/a', 'import-1'))
        self.ok('claim', str(n))
        self.lapse(n)
        self.ok('event', str(n), 'half done')
        self.assertEqual((self.row(n)['holder'], self.left(n)), ('import-1', 240))

    def test_claim_again_renews(self):
        n = self.ws('A')
        self.claim(n)
        since = self.row(n)['claimed_at']
        self.claim(n, 'w1', '--for', '2d')
        self.assertEqual((self.left(n), self.row(n)['claimed_at']), (2880, since))
        self.assertEqual(len(self.sql("SELECT * FROM events WHERE text LIKE 'claim:%'")), 1)

    def test_release(self):
        n = self.ws('A')
        self.assertIn('nobody holds', self.bad('release', str(n), '--as', 'w1'))
        self.claim(n)
        self.assertIn('trk release %d --as w1' % n, self.bad('release', str(n), '--as', 'w2'))
        self.assertEqual(self.ok('release', str(n), '--as', 'w1'), 'ok #%d is free\n' % n)
        self.claim(n, 'w2')
        self.lapse(n)
        self.ok('release', str(n))
        self.assertEqual(json.loads(self.ok('claims', '--json')), [])

    def test_the_list(self):
        a, b, c = self.ws('A'), self.ws('B\x1b[2J <b>'), self.ws('C')
        self.assertEqual(self.ok('claims'), '(no claims)\n')
        for n in (a, b, c):
            self.claim(n, 'w%d' % n)
        self.ok('wt', 'add', str(b), self.folder('two'))
        self.lapse(b)
        self.ok('done', str(c))
        rows = json.loads(self.ok('claims', '--json'))
        self.assertEqual([(r['ws_id'], r['holder'], r['live'], len(r['worktrees'])) for r in rows], [(a, 'w%d' % a, True, 0), (b, 'w%d' % b, False, 1)])
        out = self.ok('claims').splitlines()
        self.assertRegex(out[0], r'^#%d w%d  until ' % (a, a))
        self.assertRegex(out[1], r'^#%d w%d  LEASE ENDED .*B\[2J \u2039b>.*/two$' % (b, b))

    def test_wrong_words(self):
        n = str(self.ws('A'))
        for args in ((), ('x',), (n, n), (n, '--next'), ('--next', '--take'), (n, '--for', '4'), (n, '--for', '1m'), (n, '--for', '8d'), (n, '--as', 'a b')):
            self.usage('claim', *(args + (() if '--as' in args else ('--as', 'w1'))))
        self.usage('release')
        self.usage('claims', 'x')
        os.environ.pop('TRK_ACTOR')
        self.assertIn('needs your name', self.usage('claim', n))
        self.assertEqual(self.sql('SELECT * FROM claims'), [])
        for kw in ({'status': 'done'}, {'status': 'closed'}, {'parked': 1}, {'status': 'parked'}):
            self.bad('claim', str(self.ws('X', **kw)), '--as', 'w1')
        self.assertIn('not found', self.bad('claim', '999', '--as', 'w1'))


class Takeover(Claiming):
    def setUp(self):
        super().setUp()
        self.n = self.ws('Fix the importer', priority='P1')
        self.at = self.tree(self.repo(), 'feat/a')
        self.claim(self.n, 'w1')
        self.ok('wt', 'add', str(self.n), self.at, '--as', 'w1')
        self.lapse(self.n)

    def dirty(self):
        open(os.path.join(self.at, 'half.txt'), 'w').close()

    def test_a_clean_worktree_is_no_reason(self):
        self.assertEqual(self.claim(self.n, 'w2')['holder'], 'w2')

    def test_work_that_nobody_took_over_needs_take(self):
        self.dirty()
        err = self.bad('claim', str(self.n), '--as', 'w2')
        for part in ('the lease of w1', self.at, '1 changed files', 'trk claim %d --take' % self.n):
            self.assertIn(part, err)
        self.assertEqual(self.row(self.n)['holder'], 'w1')
        self.assertIn('before: w1', self.ok('claim', str(self.n), '--as', 'w2', '--take'))

    def test_the_same_agent_needs_no_take(self):
        self.dirty()
        self.assertEqual(self.claim(self.n, 'w1')['holder'], 'w1')

    def test_what_git_cannot_say_counts_as_work(self):
        with mock.patch.object(wt, 'git', lambda *a: None):
            self.assertIn('git cannot read it', self.bad('claim', str(self.n), '--as', 'w2'))

    def test_kept_and_gone_folders_are_no_reason(self):
        self.dirty()
        self.ok('wt', 'keep', self.at, 'a demo', '--as', 'lead')
        self.assertEqual(self.claim(self.n, 'w2')['holder'], 'w2')

    def test_next_passes_it_over_and_says_so(self):
        self.dirty()
        other = self.ws('B', priority='P3')
        code, out, err = self.cli('claim', '--next', '--as', 'w2', '--json')
        self.assertEqual((code, json.loads(out)['ws_id']), (0, other))
        self.assertIn('passed over #%d: the lease of w1 ended, but %s' % (self.n, self.at), err)
        code, out, err = self.cli('claim', '--next', '--as', 'w3')
        self.assertEqual((code, out), (1, '(no ready ticket is free)\n'))

    def test_git_never_runs_under_the_lock_and_a_change_meanwhile_counts(self):
        seen = []

        def slow(row):
            self.d.execute('BEGIN IMMEDIATE')  # fails if the claim holds the write lock now
            self.d.execute('UPDATE claims SET until=? WHERE ws_id=?', (SOON, self.n))  # the holder comes back
            self.d.commit()
            seen.append(row['path'])
        with mock.patch.object(wt, 'changes', slow):
            self.assertIn('w1 holds', self.bad('claim', str(self.n), '--as', 'w2'))
        self.assertEqual(seen, [self.at])

    def test_a_look_at_the_work_of_one_holder_does_not_count_for_the_next(self):
        seen = []

        def look(row):
            if not seen:  # meanwhile w3 took the ticket, and its lease ended too
                self.d.execute("UPDATE claims SET holder='w3' WHERE ws_id=?", (self.n,))
                self.d.commit()
            seen.append(row['path'])
            return '1 changed files' if len(seen) > 1 else None
        for args in ((str(self.n),), ('--next',)):
            del seen[:]
            self.d.execute("UPDATE claims SET holder='w1' WHERE ws_id=?", (self.n,))
            self.d.commit()
            with mock.patch.object(wt, 'changes', look):
                self.assertIn('the lease of w3', self.cli('claim', *args, '--as', 'w2')[2])
            self.assertEqual((len(seen), self.row(self.n)['holder']), (2, 'w3'))


class ReadyList(Claiming):
    def test_host_view_follows_the_actual_winner_P1688(self):
        other = self.ws('Already owned', priority='P1')
        self.claim(other, 'leader')
        n = self.ws('Review the change')
        with mock.patch.dict(os.environ, TRK_PROG='project tasks', TRK_BRIEF_VIEW='design %s %s' % (other, n)):
            for route in ('--next', str(n)):
                with self.subTest(route=route):
                    d = self.claim(route, 'reviewer', '--brief')
                    self.assertEqual(d['target'], str(n))
                    self.assertIn('project tasks design %s' % n, d['more'])
                    self.assertNotIn('project tasks design %s' % other, d['more'])
                    self.assertFalse(any(' design ' in c for c in d['commands']))
            text = self.ok('brief', str(n), '--as', 'reviewer')
            self.assertEqual(text.count('project tasks design %s' % n), 1)
            self.assertNotIn(' design ', self.ok('brief', str(n), '--as', 'other'))
            self.lapse(n)
            self.assertNotIn(' design ', self.ok('brief', str(n), '--as', 'reviewer'))

    def test_context_is_for_visible_claimed_rows_and_a_host_view_only(self):
        n = self.ws('Proposal')
        self.claim(n)
        for view in ('design 900', 'design;exit', 'done', 'close', 'help', 'design\nclose', 'design --write'):
            spec = view if view == 'design 900' else '%s %s' % (view, n)
            with self.subTest(view=view), mock.patch.dict(os.environ, TRK_PROG='tool', TRK_BRIEF_VIEW=spec):
                d = json.loads(self.ok('brief', str(n), '--as', 'w1', '--json'))
                self.assertEqual(d['more'], ['tool show %s --full' % n, 'tool timeline %s' % n])
        with mock.patch.dict(os.environ, TRK_PROG='', TRK_BRIEF_VIEW='design %s' % n):
            self.assertNotIn(' design ', self.ok('brief', str(n), '--as', 'w1'))
        self.ok('set', str(n), 'boundary_ok=0')
        with mock.patch.dict(os.environ, TRK_PROG='tool', TRK_BRIEF_VIEW='design %s' % n):
            self.assertNotIn(' design ', self.ok('brief', str(n), '--as', 'w1'))

    def test_auto_assignment_uses_the_same_visibility_as_the_worker_queue(self):
        for restriction, private in [('communications', dict(comms_rules='ask')), ('boundary', dict(boundary_ok=0)),
                                     ('classification', dict(data_class='finance'))]:
            with self.subTest(restriction=restriction):
                protected = self.ws('Restricted', priority='P1', **private)
                public = self.ws('Visible', priority='P2')
                self.assertEqual(self.claim_next('w1'), public)
                self.assertEqual(self.sql('SELECT * FROM claims WHERE ws_id=?', protected), [])

    def test_a_worker_brief_never_takes_a_restricted_row(self):
        n = self.ws('Private subject', comms_rules='Do not share')
        status, out, err = self.cli('claim', str(n), '--brief', '--as', 'w1', '--json')
        self.assertEqual((status, out), (1, ''))
        self.assertNotIn('Private subject', err)
        self.assertEqual(self.sql('SELECT * FROM claims'), [])
        self.claim(n, 'private-holder')
        self.assertNotIn('private-holder', self.bad('claim', str(n), '--brief', '--as', 'w1'))

    def test_failed_worker_brief_leaves_the_ticket_free(self):
        n = self.ws('Example')
        with mock.patch('trk.reads.brief_data', side_effect=cli.TrkError('brief unavailable')):
            self.assertIn('brief unavailable', self.bad('claim', '--next', '--brief', '--as', 'w1'))
        self.assertEqual(self.sql('SELECT * FROM claims'), [])
        self.assertEqual(self.claim_next('w2'), n)

    def test_claim_brief_keeps_the_queue_winner_and_conflict_rules(self):
        self.ws('Hidden candidate', priority='P1', boundary_ok=0)
        a, b = self.ws('A', priority='P2'), self.ws('B', priority='P3')
        result = self.many(4, 'claim', '--next', '--brief', '--json')
        winners = [json.loads(out) for rc, out, _ in result if rc == 0]
        self.assertEqual(sorted(row['workstream']['id'] for row in winners), [a, b])
        self.assertEqual(len({row['claim']['holder'] for row in winners}), 2)
        self.assertEqual([out.strip() for rc, out, _ in result if rc], ['null', 'null'])

    def test_a_ticket_of_another_agent_is_not_ready(self):
        a, b = self.ws('A'), self.ws('B')
        self.claim(a)
        self.assertEqual((self.ready('w1'), self.ready('w2')), ([a, b], [b]))
        self.assertEqual(self.claim_next('w2'), b)
        self.lapse(a)
        self.assertEqual((self.ready('w2'), self.ready('w3')), ([a, b], [a]))
        self.ok('release', str(b), '--as', 'w2')
        self.assertEqual(self.ready('w3'), [a, b])

    def claim_next(self, who):
        return json.loads(self.ok('claim', '--next', '--as', who, '--json'))['ws_id']

    def test_next_gives_the_first_of_the_queue_and_never_the_same_twice(self):
        c, b, a = self.ws('C', priority='P3'), self.ws('B', priority='P2'), self.ws('A', priority='P1')
        self.ws('Waits', priority='P1', waiting_on='Sam')
        self.assertEqual([self.claim_next('w1') for _ in range(3)], [a, b, c])

    def test_an_open_question_holds_its_ticket_until_the_answer(self):
        n = self.ws('A')
        self.ok('add', 'decision', str(n), 'question=Which format?')
        q = self.sql('SELECT id FROM decisions')[0][0]
        self.assertEqual(self.ready(), [])
        self.assertEqual(json.loads(self.ok('q', 'backlog', '--json'))[0]['hold'], 'an answer to decision %d' % q)
        self.assertEqual(self.cli('claim', '--next', '--as', 'w1')[0], 1)
        self.assertIn('it still waits for: an answer to decision %d' % q, self.ok('claim', str(n), '--as', 'w1'))
        self.ok('release', str(n), '--as', 'w1')
        self.ok('set', 'decision:%d' % q, 'status=decided', 'quote=Lines')
        self.assertEqual(self.ready(), [n], 'the answer alone sets it free')


if __name__ == '__main__':
    unittest.main()
