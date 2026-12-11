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

    def test_an_answer_is_proof(self):
        self.config(done_needs_proof=True)
        self.assertEqual(self.cli('set', str(self.w), 'status=done')[0], 1)
        self.send('PATCH', self.path, {'status': 'decided', 'quote': 'Green'})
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


if __name__ == '__main__':
    unittest.main()
