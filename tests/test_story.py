"""Tests for the story of a row: the answer to a question, what waits on me, and what is not clear.
Temp folders and invented data only. Run: python3 -m unittest tests.test_story"""
import json, os, sys, unittest

REAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REAL)
from tests import test_media as M  # noqa: E402  (its Web is a temporary board with a running web server)
cli = M.cli


class Answer(M.Web):
    def setUp(self):
        super().setUp()
        self.w = self.ws('Kitchen refit')
        self.q = self.ins('decisions', ws_id=self.w, question='Which tiles?', options='Green; grey')
        self.path = '/api/decisions/%d' % self.q

    def row(self):
        return dict(self.d.execute('SELECT * FROM decisions WHERE id=?', (self.q,)).fetchone())

    def test_an_answer_and_its_undo(self):
        st, out = self.send('PATCH', self.path, {'status': 'decided', 'quote': 'Green', 'decided_by': 'Alex', 'decided_on': '2026-12-08'})
        self.assertEqual((st, out['status'], out['quote']), (200, 'decided', 'Green'))
        r = self.row()
        self.assertEqual((r['status'], r['quote'], r['decided_by'], r['decided_on'], r['question']), ('decided', 'Green', 'Alex', '2026-12-08', 'Which tiles?'))
        e = self.d.execute('SELECT * FROM events ORDER BY id DESC LIMIT 1').fetchone()
        self.assertEqual((e['ws_id'], e['kind'], e['actor'], e['text']), (self.w, 'decision', 'ui', 'Decided: Which tiles? Answer: Green'))
        self.assertEqual(self.send('PATCH', self.path, {'status': 'open', 'quote': None, 'decided_by': None, 'decided_on': None})[0], 200)
        r = self.row()
        self.assertEqual((r['status'], r['quote'], r['decided_by'], r['decided_on']), ('open', None, None, None))
        self.assertEqual(self.d.execute('SELECT text FROM events ORDER BY id DESC LIMIT 1').fetchone()[0], 'Opened again: Which tiles?')

    def test_only_the_answer_can_be_written(self):
        for body in ({}, {'question': 'x'}, {'status': 'decided', 'options': 'x'}, {'ws_id': 1}, {'id': 9}, {'status': 'maybe'}, {'decided_on': 'soon'}, {'quote': ['x']}):
            self.assertEqual(self.send('PATCH', self.path, body)[0], 400, body)
        self.assertEqual(self.row()['status'], 'open')
        self.assertEqual(self.d.execute("SELECT count(*) FROM events WHERE kind='decision'").fetchone()[0], 0)

    def test_the_guards_of_every_write(self):
        body = {'status': 'decided', 'quote': 'Green'}
        self.assertEqual(self.send('PATCH', self.path, body, **{'X-Trk': '0'})[0], 403)
        self.assertEqual(self.send('PATCH', self.path, body, Origin='http://example.com')[0], 403)
        self.assertEqual(self.send('PATCH', self.path, body, Cookie='x=y')[0], 403)
        self.assertEqual(self.send('PATCH', self.path, body, **{'Content-Type': 'text/plain'})[0], 415)
        self.assertEqual(self.send('PATCH', '/api/decisions/99', body)[0], 404)
        self.assertEqual(self.send('PATCH', '/api/decisions/x', body)[0], 405)
        self.assertEqual(self.send('POST', '/api/decisions', body)[0], 405)
        self.assertEqual(self.row()['status'], 'open')

    def test_an_answer_is_proof_only_when_the_question_is_about_done(self):
        self.config(done_needs_proof=True)
        self.send('PATCH', self.path, {'status': 'decided', 'quote': 'Green'})
        self.assertEqual(self.cli('set', str(self.w), 'status=done')[0], 1)
        n = self.ins('decisions', ws_id=self.w, question='Done: is the wall painted?', status='open')
        self.send('PATCH', '/api/decisions/%d' % n, {'status': 'decided', 'quote': 'Yes'})
        self.ok('set', str(self.w), 'status=done')


class NeedsMe(M.Web):
    def view(self, name):
        return [(r['ws_id'], r['detail']) for r in json.loads(self.ok('q', name, '--json'))]

    def test_a_row_with_an_open_question_is_in_needs_me_once(self):
        quiet = self.ws('Quiet', waiting_on='Alex', priority='P3', next_step='Rest')
        asks = self.ws('Asks', waiting_on='Alex', priority='P3', next_step='Rest')
        hot = self.ws('Hot', waiting_on='Alex', priority='P1', next_step='Run')
        theirs = self.ws('Theirs', waiting_on='Sam', priority='P3')
        for w in (asks, hot, theirs):
            self.ins('decisions', ws_id=w, question='One?')
            self.ins('decisions', ws_id=w, question='Two?')
        self.assertEqual(sorted(self.view('needs_me')), [(asks, 'One?'), (hot, 'One?')])
        self.assertEqual(self.view('my_backlog'), [(quiet, 'Rest')])
        self.d.execute("UPDATE decisions SET status='decided'")
        self.d.commit()
        self.assertEqual(self.view('needs_me'), [(hot, 'Run')])

    def test_the_board_carries_the_first_open_question(self):
        w = self.ws()
        self.ins('decisions', ws_id=w, question='Old?', status='decided')
        self.ins('decisions', ws_id=w, question='One?')
        self.ins('decisions', ws_id=w, question='Two?')
        self.assertEqual(self.get('/api/board')['workstreams'][0]['question'], 'One?')



class Cover(M.Web):
    def covers(self):
        return {w['id']: w['cover'] for w in self.get('/api/board')['workstreams']}

    def test_the_first_picture_of_a_row(self):
        none = self.ws('None', problem='No picture. ![x](https://example.com/a.png) ![y](../a.png)')
        own = self.ws('Own', problem='Text', details='![a](media/d.png)\n![b](media/e.png)')
        first = self.ws('First', problem='![a](media/p.mp4)', details='![a](media/d.png)')
        asks = self.ws('Asks')
        self.ins('decisions', ws_id=asks, question='Which?', options='A ![a](media/o.png)')
        notes = self.ws('Notes')
        for t in ('![a](media/old.png)', '![a](media/new.png)', 'no picture'):
            self.ok('event', str(notes), t)
        for w in (own, asks):
            self.ok('event', str(w), '![a](media/note.png)')
        self.assertEqual(self.covers(), {none: None, own: 'media/d.png', first: 'media/p.mp4', asks: 'media/o.png', notes: 'media/new.png'})

    def test_one_board_takes_the_same_queries_for_any_number_of_rows(self):
        def queries():
            db = cli.connect()
            seen = []
            db.set_trace_callback(seen.append)
            cli.api_board(db)
            db.close()
            return len(seen)
        for i in range(2):
            self.ws('R%d' % i, problem='![a](media/a.png)')
        queries()  # the first call may fill a cache
        few = queries()
        for i in range(30):
            self.ins('decisions', ws_id=self.ws('S%d' % i, problem='![a](media/a.png)'), question='?')
        self.assertEqual(queries(), few)



class Hide(M.Web):
    def test_hidden_pages_reach_the_page(self):
        self.assertNotIn('hide', self.get('/api/board')['config'])
        self.config(hide=['drafts', 'waiting on others', 'drafts'])
        self.assertEqual(self.get('/api/board')['config']['hide'], ['drafts', 'waiting on others'])

    def test_the_names_are_checked(self):
        for bad in ('drafts', ['Drafts'], ['needs me'], ['overview'], ['nothing'], [1], {'drafts': True}):
            self.config(hide=bad)
            rc, _, err = self.cli('q', 'needs_me')
            self.assertEqual(rc, 1, bad)
            self.assertIn('config: hide must be', err)
        self.config(hide=list(cli.HIDE_NAMES))
        self.ok('q', 'needs_me')

    def test_every_name_is_the_title_of_a_page_or_tab(self):
        src = ''
        for f in ('js/state.js', 'js/panel.js', 'js/list.js'):
            with open(os.path.join(REAL, 'trk', 'ui', f), encoding='utf-8') as fh:
                src += fh.read().lower().replace(',', '')
        for n in cli.HIDE_NAMES:
            self.assertIn("'%s'" % n, src)

    def test_the_user_guide_lists_them(self):
        with open(os.path.join(REAL, 'docs', 'USER-GUIDE.md'), encoding='utf-8') as f:
            text = f.read()
        for n in cli.HIDE_NAMES:
            self.assertIn('`%s`' % n, text)


class Unclear(M.Web):
    def rows(self):
        return [(r['ws_id'], r['text']) for r in json.loads(self.ok('q', 'unclear', '--json'))]

    def test_until_a_newer_cleared_note(self):
        a, b = self.ws('A'), self.ws('B')
        self.ok('event', str(a), 'Not clear: what is a riser?')
        self.ok('event', str(a), 'It is Not clear: to me')
        self.ok('event', str(b), 'Not clear: who pays?')
        self.assertEqual(self.rows(), [(b, 'who pays?'), (a, 'what is a riser?')])
        self.ok('event', str(a), 'Cleared: a riser is the upright board of a stair')
        self.assertEqual(self.rows(), [(b, 'who pays?')])
        self.ok('event', str(a), 'Not clear: how many?')
        self.assertEqual(self.rows(), [(a, 'how many?'), (b, 'who pays?')])

    def test_a_note_from_the_page(self):
        w = self.ws('Stairs')
        st, _ = self.send('POST', '/api/events', {'ws_id': w, 'kind': 'note', 'text': 'Not clear: what is a riser?'})
        self.assertIn(st, (200, 201))
        row = self.get('/api/views/unclear')[0]
        self.assertEqual((row['ws_id'], row['title'], row['text'], len(row['date'])), (w, 'Stairs', 'what is a riser?', 10))
        self.assertEqual(self.d.execute('SELECT actor FROM events WHERE id=?', (row['id'],)).fetchone()[0], 'ui')


class Story(M.Web):
    def found(self):
        return sorted((f['rule'], f['ws_id']) for f in json.loads(self.cli('lint', '--json')[1]) if f['rule'] in ('thin_row', 'no_question'))

    def test_only_when_the_config_asks(self):
        thin = self.ws('Thin')
        self.ws('Done', status='done')
        self.ws('Full', problem='It leaks.')
        self.ws('Long', details='We tried.')
        asks = self.ws('Asks', problem='x', waiting_on='Alex')
        waits = self.ws('Waits', problem='x', waiting_on='Alex (tiles), Sam')
        signs = self.ws('Signs', problem='x', waiting_on='Alex')
        self.ws('Theirs', problem='x', waiting_on='Alexandra')
        q = self.ins('decisions', ws_id=asks, question='Which?')
        self.ins('approvals', ws_id=signs, item='Paint', status='pending')
        self.assertEqual(self.found(), [])
        self.config(story_required=True)
        self.assertEqual(self.found(), [('no_question', waits), ('thin_row', thin)])
        self.d.execute("UPDATE decisions SET status='decided' WHERE id=?", (q,))
        self.d.commit()
        self.assertEqual(self.found(), [('no_question', asks), ('no_question', waits), ('thin_row', thin)])

    def test_the_key_is_checked(self):
        self.config(story_required='yes')
        rc, _, err = self.cli('lint')
        self.assertEqual(rc, 1)
        self.assertIn('story_required must be true or false', err)


if __name__ == '__main__':
    unittest.main()
