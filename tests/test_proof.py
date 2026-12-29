"""Tests for the config key done_needs_proof: a workstream becomes done only with a saved check or a quoted decision.
The gate is one function behind update_row and create_row, so each door gets a test: CLI, ingest, web API.
Temp folders and synthetic data only. Run: python3 -m unittest tests.test_proof"""
import http.client, json, os, socket, sys, threading, unittest

REAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REAL)
from tests import test_today_lint as T  # noqa: E402  (its Base sets up a temporary board)
cli = T.cli


class Proof(T.Base):
    def config(self, **kw):
        with open(os.path.join(self.tmp, 'c.json'), 'w') as f:
            json.dump(dict({'me': 'Alex'}, **kw), f)
        cli._config_cache.clear()

    def status(self, wid):
        return self.d.execute('SELECT status FROM workstreams WHERE id=?', (wid,)).fetchone()[0]

    def refused(self, *args):
        code, out, err = self.cli(*args)
        self.assertEqual(code, 1, out)
        self.assertRegex(err, r'done_needs_proof: .*cannot')
        return err

    def save_check(self, wid, ref, state, via='opened it'):
        self.ok('check', str(wid), ref, 'state=' + state, 'via=' + via, 'source=tracker', 'kind=work_item')

    def row(self):
        return self.ws('Kitchen refit')


class Config(Proof):
    def test_default_is_off_and_done_works(self):
        w = self.row()
        self.ok('set', str(w), 'status=done')
        self.assertEqual(self.status(w), 'done')

    def test_a_wrong_type_is_refused_like_other_keys(self):
        for bad in ('yes', 1, 0, None, [], 'true'):
            self.config(done_needs_proof=bad)
            code, _, err = self.cli('q', 'needs_me')
            self.assertEqual(code, 1, bad)
            self.assertIn('config: done_needs_proof must be true or false', err)

    def test_both_booleans_are_accepted(self):
        for ok in (True, False):
            self.config(done_needs_proof=ok)
            self.assertEqual(self.cli('q', 'needs_me')[0], 0)


class Gate(Proof):
    def setUp(self):
        super().setUp()
        self.config(done_needs_proof=True)
        self.w = self.row()

    def test_reopened_work_returns_to_queue(self):
        for mode in ('normal', 'signed', 'closed', 'parked', 'disabled'):
            w = self.row()
            self.save_check(w, 'issue', 'done')
            if mode == 'signed':
                self.ins('decisions', ws_id=w, question='Done: reviewed?', status='decided', quote='Yes')
            status = 'closed' if mode == 'closed' else 'done'
            self.ok('set', str(w), 'status=' + status, 'queue_rank=20')
            if mode == 'parked':
                self.d.execute('UPDATE workstreams SET parked=1 WHERE id=?', (w,))
                self.d.commit()
            if mode == 'disabled':
                self.config(done_needs_proof=False)
            self.save_check(w, 'issue', 'open')
            self.assertEqual(self.status(w), 'in_progress' if mode == 'normal' else status, mode)
            if mode == 'normal':
                row = self.d.execute('SELECT closed_on, queue_rank FROM workstreams WHERE id=?', (w,)).fetchone()
                self.assertEqual(tuple(row), (None, 20))
                self.assertIn(w, [r['id'] for r in json.loads(self.ok('q', 'ready', '--json'))])

    def test_refusal_names_what_is_missing_and_the_command(self):
        err = self.refused('set', str(self.w), 'status=done')
        self.assertEqual(err.strip(), 'trk: done_needs_proof: workstream %d cannot be done because no ref has a saved check that says done; '
                         'read the ref at its source and run: trk check %d <ref> state="<its word>" via="<how you read it>" '
                         '(or record the user\'s decision: trk add decision %d question="Done: <what>" status=decided quote="<their words>")'
                         % (self.w, self.w, self.w))
        self.assertEqual(self.status(self.w), 'in_progress')
        self.assertEqual(self.d.execute('SELECT count(*) FROM events WHERE kind=\'status\'').fetchone()[0], 0)

    def test_trk_done_is_gated_too(self):
        self.refused('done', str(self.w), 'shipped')

    def test_a_ref_whose_newest_check_is_done_is_proof(self):
        self.save_check(self.w, 'ABC-1', 'Done')
        self.ok('set', str(self.w), 'status=done')
        self.assertEqual(self.status(self.w), 'done')

    def test_a_ref_that_is_still_open_is_not_proof(self):
        self.save_check(self.w, 'ABC-1', 'open')
        err = self.refused('set', str(self.w), 'status=done')
        self.assertIn('ref ABC-1 is still unsettled', err)
        self.assertIn('trk check %d ABC-1 state=' % self.w, err)

    def test_one_unsettled_ref_blocks_even_with_a_done_one(self):
        self.save_check(self.w, 'ABC-1', 'Done')
        self.save_check(self.w, 'ABC-2', 'open')
        self.assertIn('ref ABC-2 is still unsettled', self.refused('set', str(self.w), 'status=done'))

    def test_a_cancelled_ref_is_settled(self):
        self.save_check(self.w, 'ABC-1', 'Done')
        self.save_check(self.w, 'ABC-2', 'cancelled')
        self.ok('set', str(self.w), 'status=done')

    def test_only_cancelled_refs_are_not_proof(self):
        self.save_check(self.w, 'ABC-1', 'cancelled')
        self.refused('set', str(self.w), 'status=done')

    def test_the_newest_check_decides(self):
        self.save_check(self.w, 'ABC-1', 'Done')
        self.save_check(self.w, 'ABC-1', 'open')
        self.refused('set', str(self.w), 'status=done')

    def test_a_state_set_by_hand_is_not_a_saved_check(self):
        self.ok('add', 'ref', str(self.w), 'ref=ABC-1', 'kind=work_item', 'state=done', 'source=tracker')
        self.refused('set', str(self.w), 'status=done')

    def test_a_decided_decision_with_a_quote_is_proof(self):
        self.ins('decisions', ws_id=self.w, question='Done: the tiles are shipped?', status='decided', quote='Yes, they are')
        self.ok('set', str(self.w), 'status=done')

    def test_a_decision_without_a_quote_or_not_decided_is_not_proof(self):
        self.ins('decisions', ws_id=self.w, question='Ship?', status='decided', quote='   ')
        self.ins('decisions', ws_id=self.w, question='Paint?', status='open', quote='Maybe')
        self.ins('decisions', ws_id=self.w, question='Floor?', status='reversed', quote='No')
        other = self.row()
        self.ins('decisions', ws_id=other, question='Other row', status='decided', quote='Yes')
        self.refused('set', str(self.w), 'status=done')

    def test_a_quote_about_the_plan_is_not_proof_that_the_work_is_finished(self):
        self.ins('decisions', ws_id=self.w, question='Which tiles? Done in blue or red?', status='decided', quote='The blue ones')
        self.refused('set', str(self.w), 'status=done')

    def test_a_decision_is_proof_even_with_an_unsettled_ref(self):
        self.save_check(self.w, 'ABC-1', 'open')
        self.ins('decisions', ws_id=self.w, question='done: shipped?', status='decided', quote='Yes')
        self.ok('set', str(self.w), 'status=done')

    def test_closed_items_and_other_statuses_are_not_gated(self):
        self.ok('set', str(self.w), 'status=waiting', 'waiting_on=Sam')
        self.ok('set', str(self.w), 'status=closed', 'status_reason=superseded')
        w2 = self.row()
        i = self.item(w2)
        self.ok('done', 'item:%d' % i, 'finished')
        self.ok('park', str(w2), 'later')

    def test_a_row_already_done_can_be_edited(self):
        self.d.execute("UPDATE workstreams SET status='done' WHERE id=?", (self.w,))
        self.d.commit()
        self.ok('set', str(self.w), 'next_step=Archive the photos')

    def test_cli_add_as_done_is_refused(self):
        err = self.refused('add', 'ws', 'Garden shed', 'status=done')
        self.assertIn('a new workstream cannot start as done', err)
        self.assertEqual(self.d.execute("SELECT count(*) FROM workstreams WHERE title='Garden shed'").fetchone()[0], 0)

    def test_the_demo_still_fills_a_board(self):
        self.ok('demo', '--force')
        self.assertGreater(self.d.execute("SELECT count(*) FROM workstreams WHERE status='done'").fetchone()[0], 0)


class Ingest(Proof):
    def setUp(self):
        super().setUp()
        self.config(done_needs_proof=True)
        self.w = self.row()

    def ingest(self, doc):
        path = os.path.join(self.tmp, 'in.json')
        with open(path, 'w') as f:
            json.dump(doc, f)
        return self.cli('ingest', path)

    def test_ingest_cannot_set_done_without_proof_and_rolls_back(self):
        n = self.d.execute('SELECT count(*) FROM events').fetchone()[0]
        code, _, err = self.ingest({'events': [{'ws_id': self.w, 'text': 'would roll back'}],
                                    'workstreams': [{'id': self.w, 'set': {'status': 'done'}}]})
        self.assertEqual(code, 1)
        self.assertRegex(err, r'done_needs_proof: .*cannot')
        self.assertEqual(self.status(self.w), 'in_progress')
        self.assertEqual(self.d.execute('SELECT count(*) FROM events').fetchone()[0], n)

    def test_ingest_may_set_done_with_proof(self):
        self.save_check(self.w, 'ABC-1', 'Done')
        code, _, err = self.ingest({'workstreams': [{'id': self.w, 'set': {'status': 'done'}}]})
        self.assertEqual(code, 0, err)
        self.assertEqual(self.status(self.w), 'done')

    def test_ingest_cannot_create_a_done_row(self):
        code, _, err = self.ingest({'workstreams': [{'id': 99, 'set': {'title': 'Garden shed', 'status': 'done'}}]})
        self.assertEqual(code, 1)
        self.assertRegex(err, r'done_needs_proof: .*cannot')


class Api(Proof):
    def setUp(self):
        super().setUp()
        self.config(done_needs_proof=True)
        self.w = self.row()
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

    def serve(self):
        import contextlib, io
        with contextlib.redirect_stdout(io.StringIO()):
            cli.serve(self.port)

    def req(self, method, path, body):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=8)
        c.request(method, path, body=json.dumps(body).encode(), headers={
            'Host': '127.0.0.1:%d' % self.port, 'Cookie': self.cookie, 'Content-Type': 'application/json', 'X-Trk': '1'})
        r = c.getresponse()
        out = r.read().decode()
        c.close()
        return r.status, out

    def test_the_web_api_is_gated_for_patch_and_post(self):
        st, out = self.req('PATCH', '/api/ws/%d' % self.w, {'status': 'done'})
        self.assertEqual(st, 400)
        self.assertRegex(out, r'done_needs_proof: .*cannot')
        self.assertEqual(self.status(self.w), 'in_progress')
        st, out = self.req('POST', '/api/ws', {'title': 'Garden shed', 'status': 'done'})
        self.assertEqual(st, 400)
        self.assertRegex(out, r'done_needs_proof: .*cannot')
        self.save_check(self.w, 'ABC-1', 'Done')
        st, _ = self.req('PATCH', '/api/ws/%d' % self.w, {'status': 'done'})
        self.assertEqual(st, 200)
        self.assertEqual(self.status(self.w), 'done')

    def test_api_cannot_skip_project_review_or_complete_paused_work(self):
        self.config(reviewed_areas=['trial'])
        n = self.ws('Import', status='waiting', waiting_on='review', plan_area='trial')
        self.ok('pause', str(self.w), 'check samples', '--as', 'lead', '--if-event', cli.row_revision(self.d, self.w))
        for method, endpoint, fields, reason in (
                ('PATCH', '/api/ws/%d' % n, {'stage': 'ready'}, 'review'),
                ('POST', '/api/ws', {'title': 'Copy', 'plan_area': 'trial'}, 'review'),
                ('PATCH', '/api/ws/%d' % self.w, {'status': 'done'}, 'paused')):
            with self.subTest(method=method, endpoint=endpoint):
                status, body = self.req(method, endpoint, fields)
                self.assertEqual(status, 400)
                self.assertIn(reason, body)
        self.assertEqual((self.status(n), self.status(self.w)), ('waiting', 'in_progress'))


if __name__ == '__main__':
    unittest.main()


class ReviewLinks(Proof):
    def test_unlinked_finding_needs_review(self):
        self.config(sources=['improve record', 'tracker'], done_needs_proof=True)
        w = self.ws(details='See P123 and P123. Priority P1.')
        self.save_check(w, 'change', 'done')
        self.assertIn('P123', self.ok('lint'))
        self.assertIn('P123', self.refused('set', str(w), 'status=done'))
        other = self.ws('Separate follow-up')
        self.ok('check', str(other), 'P123', 'state=open', 'source=improve record', 'via=read', 'kind=work_item')
        self.assertNotIn('P123', self.ok('lint'))
        self.ok('set', str(w), 'status=done')
        self.assertNotEqual(self.status(other), 'done')

    def test_summary(self):
        for n in range(12):
            self.ws(str(n))
        out = json.loads(self.ok('q','brief','--json'))
        self.assertEqual(out['ready'], json.loads(self.ok('q','ready','--json'))[:7])
        self.assertEqual(out['decisions'], [])
        self.assertNotIn('events', out)

    def test_summary_owner_and_feedback(self):
        w = self.ws(status='waiting', waiting_on='Alex', priority='P1')
        self.ins('decisions', ws_id=w, question='Which?', status='decided', quote='Blue')
        self.ins('decisions', ws_id=self.ws(), question='Unrelated', status='open')
        self.ok('event', str(w), 'Not clear: why wait?')
        out = json.loads(self.ok('q', 'brief', '--json'))
        self.assertEqual(out['needs_me'], json.loads(self.ok('q', 'needs_me', '--json')))
        self.assertEqual([d['quote'] for d in out['decisions']], ['Blue'])
        self.assertEqual(out['unclear'][0]['text'], 'why wait?')
