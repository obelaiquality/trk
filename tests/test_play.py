"""Tests for the playtest card: schema v14, trk play, the rules of docs/PLAYTESTS.md, finish, the API and its guards, today, lint and the demo.
Temp folders and invented data only. Run: python3 -m unittest tests.test_play"""
import http.client, json, os, socket, sqlite3, sys, threading, unittest
from unittest import mock

REAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REAL)
from tests import test_today_lint as T  # noqa: E402  (its Base sets up a temporary board)
cli = T.cli
from trk import play  # noqa: E402

X = '<img src=x onerror=alert(1)>'


class Base(T.Base):
    def cli_db(self):
        db = cli.connect()
        self.addCleanup(db.close)
        return db

    def config(self, **kw):
        with open(os.path.join(self.tmp, 'c.json'), 'w') as f:
            json.dump(dict({'me': 'Alex'}, **kw), f)
        cli._config_cache.clear()

    def n(self, table):
        return self.d.execute('SELECT count(*) FROM %s' % table).fetchone()[0]

    def row(self, title='Jump feel', stage='playtest', **kw):
        if stage:
            kw.update(stage=stage, status='waiting', waiting_on=kw.get('waiting_on', 'Playtest'))
        else:
            kw.setdefault('status', 'waiting')
            kw.setdefault('waiting_on', 'Playtest')
        return self.ws(title, **kw)

    def card(self, build='Build 4', ready=True, rows=None, n=1, **opts):
        """A card with n questions about the given rows (one new staged row when none is given)."""
        out = self.ok('play', 'new', build)
        pid = int(out.split()[2])
        rows = rows or [self.row()]
        for i in range(n):
            self.ok('play', 'ask', str(pid), 'Question %d fine?' % (i + 1), 'rows=' + ','.join(map(str, rows)), *['%s=%s' % kv for kv in opts.items()])
        if ready:
            self.ok('play', 'ready', str(pid))
        return pid, rows

    def qids(self, pid):
        return [r[0] for r in self.d.execute('SELECT id FROM play_questions WHERE play_id=? ORDER BY pos', (pid,))]

    def relay(self, qid, answer='Yes', words='felt fine', *more):
        return self.cli('play', 'answer', str(qid), answer, 'words=' + words, *more)

    def refused(self, args, regex, code=None):
        before = [self.n(t) for t in ('playtests', 'play_questions', 'play_answers', 'events')]
        c, out, err = self.cli(*args)
        self.assertIn(c, (1, 64) if code is None else (code,), out)
        self.assertRegex(err, regex)
        self.assertEqual([self.n(t) for t in ('playtests', 'play_questions', 'play_answers', 'events')], before, 'a refusal writes nothing')


class Migration(Base):
    def test_v13_migrates_twice_without_loss(self):
        self.d.close()
        os.remove(self.db_file)
        with mock.patch.object(cli, 'SCHEMA_VERSION', 13):
            self.ok('init')
            db = sqlite3.connect(self.db_file)
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], 13)
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_master WHERE name='playtests'").fetchone())
            db.execute("INSERT INTO workstreams(title,status) VALUES('Old row','in_progress')")
            db.commit()
            db.close()
        self.d = sqlite3.connect(self.db_file)
        self.addCleanup(self.d.close)
        self.d.row_factory = sqlite3.Row
        self.assertIn('was v13', self.ok('init'))
        self.assertIn('schema v%d' % cli.SCHEMA_VERSION, self.ok('init'))  # the second time changes nothing
        self.assertEqual(self.d.execute('PRAGMA user_version').fetchone()[0], cli.SCHEMA_VERSION)
        for t in ('playtests', 'play_questions', 'play_question_rows', 'play_answers'):
            self.assertEqual(self.n(t), 0)
        self.assertEqual(self.d.execute('SELECT title FROM workstreams').fetchone()[0], 'Old row')

    def test_the_play_tables_are_not_reachable_by_set_or_add(self):
        pid, _ = self.card()
        self.assertEqual(self.cli('set', 'playtests:%d' % pid, 'status=done')[0], 64)
        self.assertEqual(self.cli('add', 'playtests', 'build=x')[0], 64)
        self.assertEqual(self.d.execute('SELECT status FROM playtests WHERE id=?', (pid,)).fetchone()[0], 'ready')


class Rules(Base):
    def test_rule1_at_most_seven_questions(self):
        pid, rows = self.card(ready=False, n=7)
        self.refused(['play', 'ask', str(pid), 'One more fine?', 'rows=%d' % rows[0]], r'split the card or drop a question')
        self.assertEqual(self.n('play_questions'), 7)
        self.ok('play', 'drop', str(self.qids(pid)[0]))
        self.ok('play', 'ask', str(pid), 'One more fine?', 'rows=%d' % rows[0])  # a drop makes room

    def test_rule2_a_question_needs_an_open_row(self):
        done = self.ws('Finished row', status='done')
        pid = int(self.ok('play', 'new', 'B').split()[2])
        self.refused(['play', 'ask', str(pid), 'Is it fine?', 'rows=%d' % done], r'at least one open row')
        self.refused(['play', 'ask', str(pid), 'Is it fine?', 'rows=999'], r'no such row')
        self.refused(['play', 'ask', str(pid), 'Is it fine?'], r'rows=ID')
        self.refused(['play', 'ready', str(pid)], r'no question yet')
        self.ok('play', 'ask', str(pid), 'Is it fine?', 'rows=%d,%d' % (done, self.row()))  # one open row is enough

    def test_rule3_want_stays_hidden_until_done(self):
        pid, rows = self.card(want='Yes')
        q = self.qids(pid)[0]
        self.assertNotIn('want', json.dumps(play.card_json(self.cli_db(), pid)))
        out = self.ok('play', str(pid))
        self.assertNotIn('want', out)
        self.assertIn('want Yes', self.ok('play', str(pid), '--all'))
        self.assertNotIn('"want"', self.ok('play', str(pid), '--json'))
        self.assertIn('"want": "Yes"', self.ok('play', str(pid), '--json', '--all'))
        self.assertNotIn('want', json.dumps(play.for_ws(self.cli_db(), rows[0])))
        self.relay(q)
        self.ok('play', 'finish', str(pid))
        d = play.card_json(self.cli_db(), pid)
        self.assertEqual(d['questions'][0]['want'], 'Yes')
        self.assertTrue(d['questions'][0]['answers'][0]['as_hoped'])
        self.assertIn('want Yes', self.ok('play', str(pid)))

    def test_rule4_a_relayed_answer_needs_the_exact_words(self):
        pid, _ = self.card()
        q = self.qids(pid)[0]
        self.refused(['play', 'answer', str(q), 'Yes'], r'words=')
        self.refused(['play', 'answer', str(q), 'Yes', 'words=   '], r'words=')
        self.refused(['play', 'answer', str(q), 'Maybe', 'words=hm'], r'not one of')
        self.relay(q)
        a = self.d.execute('SELECT * FROM play_answers').fetchone()
        self.assertEqual((a['via'], a['words'], a['player']), ('relay', 'felt fine', 'me'))
        self.assertIn('via relay', self.ok('play', str(pid), '--all'))

    def test_rule5_a_done_card_takes_no_answer_until_it_is_reopened(self):
        pid, _ = self.card()
        q = self.qids(pid)[0]
        self.relay(q)
        self.ok('play', 'finish', str(pid))
        self.refused(['play', 'answer', str(q), 'No', 'words=changed my mind'], r'reopen')
        self.refused(['play', 'ask', str(pid), 'Another fine?', 'rows=1'], r'reopen')
        self.ok('play', 'reopen', str(pid))
        self.assertEqual(self.relay(q, 'No', 'changed my mind')[0], 0)
        self.refused(['play', 'reopen', str(pid)], r'only a done card')

    def test_rule6_several_players_show_counts_and_a_later_answer_replaces_the_earlier(self):
        pid, _ = self.card()
        q = self.qids(pid)[0]
        self.relay(q, 'Yes', 'good', 'player=P1')
        self.relay(q, 'No', 'bad', 'player=P2')
        self.relay(q, 'No', 'on second thought no', 'player=P1')
        d = play.card_json(self.cli_db(), pid)['questions'][0]
        self.assertEqual(d['counts'], {'No': 2})
        self.assertEqual(d['players'], 2)
        self.assertEqual(self.n('play_answers'), 3, 'the earlier answer stays stored')
        self.assertEqual(sorted(a['player'] for a in d['answers']), ['P1', 'P2'])

    def test_not_sure_is_neither_as_hoped_nor_not(self):
        pid, _ = self.card(want='Yes')
        q = self.qids(pid)[0]
        self.relay(q, 'Not sure', 'cannot tell')
        self.ok('play', 'finish', str(pid))
        a = play.card_json(self.cli_db(), pid)['questions'][0]['answers'][0]
        self.assertIsNone(a.get('as_hoped'))

    def test_the_same_answer_again_stores_nothing_new(self):
        pid, _ = self.card()
        q = self.qids(pid)[0]
        self.relay(q)
        self.relay(q)
        self.assertEqual(self.n('play_answers'), 1)

    def test_a_draft_card_takes_no_answer_and_a_question_with_an_answer_cannot_drop(self):
        pid, _ = self.card(ready=False)
        q = self.qids(pid)[0]
        self.refused(['play', 'answer', str(q), 'Yes', 'words=x'], r'draft')
        self.ok('play', 'ready', str(pid))
        self.refused(['play', 'ready', str(pid)], r'already ready')
        self.relay(q)
        self.refused(['play', 'drop', str(q)], r'has an answer')

    def test_question_checks(self):
        pid = int(self.ok('play', 'new', 'B').split()[2])
        r = self.row()
        base = ['play', 'ask', str(pid)]
        self.refused(base + ['Is it fine', 'rows=%d' % r], r'one question mark, at the end')
        self.refused(base + ['Is it fine? Really?', 'rows=%d' % r], r'one question mark')
        self.refused(base + ['x' * 120 + '?', 'rows=%d' % r], r'limit is 120')
        self.refused(base + ['Fine?', 'rows=%d' % r, 'look=' + 'x' * 161], r'limit is 160')
        self.refused(base + ['Fine?', 'rows=%d' % r, 'options=Only'], r'2 or 3')
        self.refused(base + ['Fine?', 'rows=%d' % r, 'options=A|B|C|D'], r'2 or 3')
        self.refused(base + ['Fine?', 'rows=%d' % r, 'options=A|a'], r'differ')
        self.refused(base + ['Fine?', 'rows=%d' % r, 'options=A|Not sure'], r'differ')
        self.refused(base + ['Fine?', 'rows=%d' % r, 'want=Maybe'], r'not one of the options')
        self.refused(base + ['Fine?', 'rows=%d' % r, 'at=3'], r'from 1 to 1')
        self.refused(base + ['Fine?', 'rows=%d' % r, 'picture=media/nowhere.png'], r'picture')
        self.ok(*base + ['a = b?', 'rows=%d' % r, 'options=Yes|Almost|No', 'want=almost'])  # an equals sign inside the text is fine
        self.ok(*base + ['First?', 'rows=%d' % r, 'at=1'])
        self.assertEqual([self.d.execute('SELECT ask FROM play_questions WHERE id=?', (q,)).fetchone()[0] for q in self.qids(pid)], ['First?', 'a = b?'])
        self.assertEqual(json.loads(self.d.execute('SELECT options FROM play_questions WHERE ask=?', ('a = b?',)).fetchone()[0]), ['Yes', 'Almost', 'No'])

    def test_a_picture_file_is_copied_into_media(self):
        pid = int(self.ok('play', 'new', 'B').split()[2])
        src = os.path.join(self.tmp, 'shot.png')
        with open(src, 'wb') as f:
            f.write(b'\x89PNG\r\n\x1a\n')
        self.ok('play', 'ask', str(pid), 'Do you see it?', 'rows=%d' % self.row(), 'picture=' + src)
        path = self.d.execute('SELECT picture FROM play_questions').fetchone()[0]
        self.assertRegex(path, r'^media/play/shot-[0-9a-f]{8}\.png$')
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, path)))

    def test_the_word_follows_the_profile(self):
        self.assertEqual(play.word(), 'Acceptance check')
        self.config(stage_profile='game')
        self.assertEqual(play.word(), 'Playtest')
        self.assertEqual(self.ok('init') and play.api_list(self.cli_db())['word'], 'Playtest')


class Finish(Base):
    def setUp(self):
        super().setUp()
        self.staged = self.row('Staged row')
        self.unstaged = self.row('Unstaged row', stage=None)
        self.other = self.ws('In development', status='in_progress', stage='developing')
        self.closed = self.ws('Closed row', status='closed')
        self.silent = self.row('Row with an unanswered question')
        self.pid = int(self.ok('play', 'new', 'Build 9').split()[2])
        ask = lambda t, rows: self.ok('play', 'ask', str(self.pid), t, 'rows=' + ','.join(map(str, rows)))
        ask('First fine?', [self.staged, self.unstaged, self.other, self.closed])
        ask('Second fine?', [self.silent])
        self.ok('play', 'ready', str(self.pid))
        self.q1, self.q2 = self.qids(self.pid)
        self.relay(self.q1, 'No', 'the jump was short')

    def state(self, wid):
        return dict(self.d.execute('SELECT status, stage, waiting_on, next_step FROM workstreams WHERE id=?', (wid,)).fetchone())

    def test_finish_moves_and_writes_events(self):
        silent_before = self.state(self.silent)
        out = self.ok('play', 'finish', str(self.pid))
        self.assertIn('2 rows moved, 2 with an event only, 1 questions with no answer', out)
        step = 'Act on the playtest answer: "First fine?" No'
        self.assertEqual(self.state(self.staged), {'status': 'in_progress', 'stage': 'ready', 'waiting_on': None, 'next_step': step})
        self.assertEqual(self.state(self.unstaged), {'status': 'in_progress', 'stage': None, 'waiting_on': None, 'next_step': step})
        self.assertEqual(self.state(self.other)['status'], 'in_progress')
        self.assertIsNone(self.state(self.other)['next_step'])
        self.assertEqual(self.state(self.silent), silent_before, 'a row with no answer stays as it is')
        self.assertEqual(self.d.execute('SELECT 1 FROM events WHERE ws_id=? AND text LIKE ?', (self.silent, '%Build 9%')).fetchone(), None)
        for w in (self.staged, self.unstaged, self.other, self.closed):
            ev = [r[0] for r in self.d.execute("SELECT text FROM events WHERE ws_id=? AND kind='note'", (w,))]
            self.assertEqual(len(ev), 1)
            self.assertIn('Build 9', ev[0])
            self.assertIn('"First fine?" No ("the jump was short")', ev[0])
        # the old values stay in the history
        old = self.d.execute("SELECT text FROM events WHERE ws_id=? AND kind='status'", (self.staged,)).fetchone()[0]
        self.assertIn('stage: playtest -> ready', old)
        self.assertEqual(self.d.execute('SELECT status FROM playtests').fetchone()[0], 'done')
        self.assertIn('done', self.ok('play'))

    def test_the_preview_and_the_finish_agree(self):
        d = play.card_json(self.cli_db(), self.pid)
        self.assertEqual(d['plan'], {'moves': 2, 'event_only': 2, 'open_questions': 1})
        out = self.ok('play', str(self.pid))
        self.assertIn('finish would move 2 rows, write an event on 2, and leave 1 questions open', out)
        rep = play.tx(self.cli_db(), play.do_finish, self.pid, 'tester')
        self.assertEqual((len(rep['moved']), len(rep['event_only']), rep['unanswered']), (2, 2, 1))

    def test_a_row_that_another_open_card_asks_about_gets_the_event_only(self):
        pid2 = int(self.ok('play', 'new', 'Build 10').split()[2])
        self.ok('play', 'ask', str(pid2), 'Still fine?', 'rows=%d' % self.staged)
        before = self.state(self.staged)
        self.ok('play', 'finish', str(self.pid))
        self.assertEqual(self.state(self.staged), before)
        self.assertEqual(self.d.execute("SELECT count(*) FROM events WHERE ws_id=? AND kind='note'", (self.staged,)).fetchone()[0], 1)

    def test_finish_is_one_transaction(self):
        snap = lambda: ([tuple(r) for r in self.d.execute('SELECT * FROM workstreams ORDER BY id')], self.n('events'),
                        tuple(self.d.execute('SELECT status, done_at, report FROM playtests').fetchone()))
        before = snap()
        real = cli.update_row
        calls = []

        def flaky(*a, **k):
            calls.append(a[1])
            if len(calls) == 2:
                raise cli.TrkError('a fault in the middle')
            return real(*a, **k)
        with mock.patch.object(cli, 'update_row', flaky):
            c, out, err = self.cli('play', 'finish', str(self.pid))
        self.assertEqual(c, 1)
        self.assertIn('a fault in the middle', err)
        self.assertGreaterEqual(len(calls), 2)
        self.assertEqual(snap(), before, 'a fault in the middle changes nothing')
        self.assertEqual(self.ok('play', 'finish', str(self.pid)).count('card'), 1)  # and finish still works afterwards

    def test_finish_needs_one_answer_and_a_ready_card(self):
        pid, _ = self.card(build='Empty')
        self.refused(['play', 'finish', str(pid)], r'no answer yet')
        draft, _ = self.card(build='Draft', ready=False)
        self.refused(['play', 'finish', str(draft)], r'only a ready card')

    def test_reopen_then_finish_again_leaves_moved_rows_alone(self):
        self.ok('play', 'finish', str(self.pid))
        self.ok('play', 'reopen', str(self.pid))
        self.ok('play', 'finish', str(self.pid))
        self.assertEqual(self.state(self.staged)['stage'], 'ready')

    def test_several_players_make_a_summary_next_step(self):
        pid, rows = self.card(build='Two players')
        q = self.qids(pid)[0]
        self.relay(q, 'Yes', 'a', 'player=P1')
        self.relay(q, 'No', 'b', 'player=P2')
        self.relay(q, 'No', 'c', 'player=P3')
        self.ok('play', 'finish', str(pid))
        self.assertEqual(self.state(rows[0])['next_step'], 'Act on the playtest answer: "Question 1 fine?" No 2, Yes 1')


class Reports(Base):
    def test_gaps_and_the_single_lint_line(self):
        a, b = self.row('A'), self.row('B')
        self.ws('Not waiting', status='in_progress')
        self.assertEqual([r['id'] for r in play.gaps(self.cli_db())], [a, b])
        findings = [f for f in cli.lint_findings(self.cli_db(), T.TODAY) if f['rule'] == 'play_gap']
        self.assertEqual(len(findings), 1)
        self.assertIn('2 rows wait for play', findings[0]['detail'])
        self.card(rows=[a], ready=False)  # a draft card already asks about A
        self.assertEqual([r['id'] for r in play.gaps(self.cli_db())], [b])
        self.assertIn('1 row wait', [f for f in cli.lint_findings(self.cli_db(), T.TODAY) if f['rule'] == 'play_gap'][0]['detail'])
        self.assertIn(str(b), self.ok('play', 'gaps'))
        self.assertEqual(json.loads(self.ok('play', 'gaps', '--json'))[0]['id'], b)

    def test_no_lint_line_when_nothing_waits(self):
        self.assertEqual([f for f in cli.lint_findings(self.cli_db(), T.TODAY) if f['rule'] == 'play_gap'], [])

    def test_today_shows_a_ready_card_as_one_action(self):
        r1, r2 = self.row('A'), self.row('B')
        pid, _ = self.card(build='Build 5', rows=[r1, r2], n=3)
        acts = cli.today_actions(self.cli_db(), T.TODAY)['actions']
        a = [x for x in acts if x['ref'] == 'play:%d' % pid][0]
        self.assertEqual((a['verb'], a['title'], a['why']), ('Check', 'Build 5', '3 questions (2 rows wait)'))
        self.config(stage_profile='game')
        self.assertEqual([x for x in cli.today_actions(self.cli_db(), T.TODAY)['actions'] if x['ref'] == 'play:%d' % pid][0]['verb'], 'Play')
        for q in self.qids(pid):
            self.relay(q)
        a = [x for x in cli.today_actions(self.cli_db(), T.TODAY)['actions'] if x['ref'] == 'play:%d' % pid][0]
        self.assertEqual(a['verb'], 'Finish')

    def test_the_row_panel_data_lists_the_questions_of_a_row(self):
        pid, rows = self.card()
        q = self.qids(pid)[0]
        self.assertEqual(cli.api_ws(self.cli_db(), rows[0])['play'][0]['answer'], None)
        self.relay(q, 'No', 'too short')
        p = cli.api_ws(self.cli_db(), rows[0])['play'][0]
        self.assertEqual((p['play_id'], p['ask'], p['answer'], p['words']), (pid, 'Question 1 fine?', 'No', 'too short'))
        self.assertEqual(cli.api_ws(self.cli_db(), self.ws('No play'))['play'], [])

    def test_the_demo_has_a_ready_card_and_a_done_card(self):
        self.d.close()
        os.remove(self.db_file)
        self.ok('demo')
        d = sqlite3.connect(self.db_file)
        self.addCleanup(d.close)
        self.assertEqual(d.execute("SELECT status FROM playtests ORDER BY id").fetchall(), [('done',), ('ready',)])
        self.assertEqual(d.execute("SELECT count(*) FROM play_questions WHERE play_id=2").fetchone()[0], 4)
        self.assertEqual(d.execute("SELECT count(*) FROM play_answers WHERE question_id IN (SELECT id FROM play_questions WHERE play_id=2)").fetchone()[0], 0)
        pic = d.execute('SELECT picture FROM play_questions WHERE picture IS NOT NULL').fetchone()[0]
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, pic)))
        self.d = d
        d.row_factory = sqlite3.Row
        self.assertNotRegex(json.dumps([list(r) for r in d.execute('SELECT build, intro, ask FROM playtests, play_questions')]), r'[^\x00-\x7f]')
        self.assertNotIn('play_gap', self.ok('lint'))

    def test_the_board_config_names_the_word_for_a_game(self):
        self.assertNotIn('play_word', cli.api_board(self.cli_db())['config'])
        self.config(stage_profile='game')
        self.assertEqual(cli.api_board(self.cli_db())['config']['play_word'], 'Playtest')


class Api(Base):
    def setUp(self):
        super().setUp()
        s = socket.socket()
        s.bind(('127.0.0.1', 0))
        self.port = s.getsockname()[1]
        s.close()
        threading.Thread(target=self.serve, daemon=True).start()
        for _ in range(200):
            try:
                socket.create_connection(('127.0.0.1', self.port), timeout=0.2).close()
                break
            except OSError:
                threading.Event().wait(0.02)
        self.cookie = 'trk_%d=%s' % (self.port, cli.ui_token())
        self.pid, self.rows = self.card(want='No')
        self.q = self.qids(self.pid)[0]

    def serve(self):
        import contextlib, io
        with contextlib.redirect_stdout(io.StringIO()):
            cli.serve(self.port)

    def req(self, method, path, body=None, cookie=True, host=None, headers=None):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=8)
        h = {'Host': host or '127.0.0.1:%d' % self.port}
        if cookie:
            h['Cookie'] = self.cookie
        if body is not None:
            h.update({'Content-Type': 'application/json', 'X-Trk': '1'})
        h.update(headers or {})
        c.request(method, path, body=json.dumps(body).encode() if body is not None else None, headers=h)
        r = c.getresponse()
        out = r.read().decode()
        c.close()
        return r.status, out

    def post(self, body, **kw):
        return self.req('POST', '/api/play/answers', body, **kw)

    def test_reads_list_and_card_without_want(self):
        st, out = self.req('GET', '/api/play')
        d = json.loads(out)
        self.assertEqual((st, d['word'], d['open_questions'], d['playtests'][0]['questions']), (200, 'Acceptance check', 1, 1))
        st, out = self.req('GET', '/api/play/%d' % self.pid)
        self.assertEqual(st, 200)
        self.assertNotIn('"want"', out)
        self.assertEqual(json.loads(out)['questions'][0]['rows'][0]['id'], self.rows[0])
        self.assertEqual(self.req('GET', '/api/play/999')[0], 404)
        self.assertEqual(self.req('GET', '/api/play/abc')[0], 404)

    def test_the_page_writes_via_ui_and_the_card_finishes_then_shows_want(self):
        st, out = self.post({'question_id': self.q, 'answer': 'No', 'words': X})
        self.assertEqual(st, 201)
        a = self.d.execute('SELECT * FROM play_answers').fetchone()
        self.assertEqual((a['via'], a['words'], a['actor']), ('ui', X, 'ui'))
        self.assertNotIn('"want"', out)
        self.assertEqual(json.loads(out)['questions'][0]['answers'][0]['words'], X, 'stored text comes back as it is; the page escapes it')
        st, out = self.req('PATCH', '/api/play/%d' % self.pid, {'status': 'done'})
        d = json.loads(out)
        self.assertEqual((st, d['status'], d['finished']['moved'], d['questions'][0]['want']), (200, 'done', self.rows, 'No'))
        self.assertTrue(d['questions'][0]['answers'][0]['as_hoped'])
        self.assertEqual(self.post({'question_id': self.q, 'answer': 'Yes'})[0], 400, 'a done card takes no answer')
        st, out = self.req('PATCH', '/api/play/%d' % self.pid, {'status': 'ready'})
        self.assertEqual((st, json.loads(out)['status']), (200, 'ready'))

    def test_bad_bodies(self):
        for body in ({'question_id': self.q, 'answer': 'Yes', 'via': 'relay'}, {'question_id': self.q, 'answer': 'Yes', 'extra': 1},
                     {'question_id': '1', 'answer': 'Yes'}, {'question_id': True, 'answer': 'Yes'}, {'question_id': self.q, 'answer': 5},
                     {'question_id': self.q, 'answer': 'Maybe'}, {'question_id': 999, 'answer': 'Yes'}, {'question_id': self.q, 'answer': 'Yes', 'words': 5},
                     {'question_id': self.q, 'answer': 'Yes', 'words': 'x' * 1001}):
            self.assertEqual(self.post(body)[0], 400, body)
        self.assertEqual(self.n('play_answers'), 0)
        for body in ({}, {'status': 'draft'}, {'status': 'done', 'x': 1}, {'status': 'archived'}):
            self.assertEqual(self.req('PATCH', '/api/play/%d' % self.pid, body)[0], 400, body)
        self.assertEqual(self.req('PATCH', '/api/play/%d' % self.pid, {'status': 'done'})[0], 400, 'nothing answered yet')
        self.assertEqual(self.req('PATCH', '/api/play/999', {'status': 'done'})[0], 404)

    def test_every_write_endpoint_holds_the_guards(self):
        for method, path, body in (('POST', '/api/play/answers', {'question_id': self.q, 'answer': 'Yes'}),
                                   ('PATCH', '/api/play/%d' % self.pid, {'status': 'done'})):
            self.assertEqual(self.req(method, path, body, cookie=False)[0], 403, 'no cookie')
            self.assertEqual(self.req(method, path, body, host='evil.example')[0], 403, 'bad Host')
            self.assertEqual(self.req(method, path, body, headers={'Origin': 'http://evil.example'})[0], 403, 'bad Origin')
            self.assertEqual(self.req(method, path, body, headers={'X-Trk': '0'})[0], 403, 'missing X-Trk')
            self.assertEqual(self.req(method, path, body, headers={'Content-Type': 'text/plain'})[0], 415, 'wrong content type')
        self.assertEqual(self.n('play_answers'), 0)
        self.assertEqual(self.d.execute('SELECT status FROM playtests').fetchone()[0], 'ready')
        for path in ('/api/play', '/api/play/%d' % self.pid):
            self.assertEqual(self.req('GET', path, cookie=False)[0], 403)
            self.assertEqual(self.req('GET', path, host='evil.example')[0], 403)

    def test_a_wrong_method_is_405(self):
        for method, path in (('PUT', '/api/play/%d' % self.pid), ('DELETE', '/api/play/%d' % self.pid), ('POST', '/api/play'), ('POST', '/api/play/%d' % self.pid),
                             ('PATCH', '/api/play/answers'), ('PATCH', '/api/play'), ('PUT', '/api/play/answers'), ('DELETE', '/api/play/answers')):
            self.assertEqual(self.req(method, path, {} if method not in ('DELETE',) else None)[0], 405, (method, path))

    def test_stored_text_comes_back_verbatim_for_the_page_to_escape(self):
        pid = int(self.ok('play', 'new', X, 'start=' + X, 'intro=' + X).split()[2])
        self.ok('play', 'ask', str(pid), X + '?', 'rows=%d' % self.rows[0], 'place=' + X, 'look=' + X, 'options=<b>x</b>|b')
        d = json.loads(self.req('GET', '/api/play/%d' % pid)[1])
        self.assertEqual((d['build'], d['start'], d['intro']), (X, X, X))
        self.assertEqual((d['questions'][0]['ask'], d['questions'][0]['place'], d['questions'][0]['look']), (X + '?', X, X))
        self.assertEqual(d['questions'][0]['options'][0], '<b>x</b>')


if __name__ == '__main__':
    unittest.main()
