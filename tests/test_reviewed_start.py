"""A review applies to one deliverable. No provider, network or game required."""
import json
from unittest import mock

from tests.test_worktrees import Board
from trk import cli as C


class ReviewedStart(Board):
    def setUp(self):
        super().setUp()
        self.w = self.ws('Stage the importer', status='waiting', plan_area='trial', waiting_on='review')
        self.n = str(self.w)

    def test_ordinary_changes_cannot_authorise_a_trial(self):
        settings = dict(C.config(), reviewed_areas=['trial'])
        with mock.patch.object(C, 'config', return_value=settings):
            for fields in [('stage=ready',), ('status=in_progress',), ('status=stale',),
                           ('plan_area=ordinary',), ('status=done',)]:
                with self.subTest(fields=fields):
                    self.assertIn('review', self.bad('set', self.n, *fields))
                    self.assertEqual(self.status(self.w), 'waiting')
            self.assertIn('review', self.bad('claim', self.n, '--as', 'reader'))
            self.assertIn('review', self.bad('add', 'ws', 'title=Build', 'plan_area=trial'))
            self.ok('set', self.n, 'status=closed', 'status_reason=withdrawn')
            self.assertEqual(self.status(self.w), 'closed')

    def policy(self, value=None):
        with open(C.CONFIG_FILE, 'w') as f:
            json.dump({'me': 'Alex', 'reviewed_areas': ['Trial'] if value is None else value}, f)
        C._config_cache.clear()

    def start(self, **overrides):
        from trk import reviews
        fields = dict(expected=C.row_revision(self.d, self.w), actor='reader', area='trial',
                      ref='choice-2/key', version='c' * 64, review='d' * 64)
        fields.update(overrides)
        return reviews.start(self.d, self.w, **fields)

    def test_restart_does_not_reuse_approval(self):
        from trk import reviews
        self.policy()
        for state in ('done', 'park', 'decision', 'blocked'):
            with self.subTest(state=state):
                self.w = self.ws('Try ' + state, plan_area='trial', status='waiting', waiting_on='review')
                n = str(self.w)
                self.start()
                if state == 'park':
                    self.ok('park', n, 'move later')
                    self.ok('unpark', n)
                    self.assertEqual(self.status(self.w), 'waiting')
                elif state == 'decision':
                    self.ok('set', n, 'stage=integration', 'waiting_on=release')
                    self.assertIsNotNone(reviews.latest(self.d, self.w))
                    self.ok('set', n, 'stage=decision', 'waiting_on=review')
                elif state == 'done':
                    self.ok('set', n, 'outcome=Checked', 'stage=verified', 'status_reason=compared')
                else:
                    self.ok('set', n, 'status=blocked')
                self.assertIsNone(reviews.latest(self.d, self.w))
                self.assertIn('review', self.bad('set', n, 'stage=ready'))

    def test_start_checks_both_review_and_revision_then_persists_the_pair(self):
        from trk import reviews
        self.policy()
        before = C.row_revision(self.d, self.w)
        self.ok('event', self.n, 'review observations')
        for key, value in (('ref', 'x/../a'), ('version', 'other'), ('area', 'other'),
                           ('review', ''), ('expected', None), ('expected', before)):
            with self.subTest(key=key):
                with self.assertRaises(C.TrkError):
                    self.start(**{key: value})
                self.assertEqual(self.status(self.w), 'waiting')
        receipt = self.start()
        self.assertEqual(reviews.latest(self.d, self.w), receipt)
        view = json.loads(self.ok('brief', self.n, '--json'))
        self.assertEqual(view['review'], receipt)
        self.assertEqual(view['revision'], receipt['event'])
        self.assertNotIn('review_required', view)
        self.assertEqual(self.status(self.w), 'in_progress')
        with self.assertRaises(C.TrkError):
            self.start()
        self.ok('claim', self.n, '--as', 'iris')
        self.assertIn('review', self.bad('set', self.n, 'plan_area=ordinary'))
        self.ok('set', self.n, 'comms_rules=private')
        private = self.ok('brief', self.n, '--json')
        self.assertNotIn(receipt['version'], private)
        self.assertNotIn(receipt['ref'], private)

    def test_an_old_active_row_does_not_take_the_next_slot(self):
        self.policy()
        stale = self.ws('Legacy', plan_area=' trial ', priority='P1')
        ordinary = self.ws('Simple fix', priority='P2')
        self.assertIn('review', self.bad('claim', str(stale), '--as', 'worker'))
        self.assertIn('review', self.bad('set', str(stale), 'status=done'))
        self.assertIn('review', self.bad('add', 'ws', 'Shortcut', 'plan_area=TRIAL', 'stage=ready'))
        self.assertEqual(json.loads(self.ok('claim', '--next', '--as', 'worker', '--json'))['ws_id'], ordinary)
        self.assertIn('review', self.bad('set', str(ordinary), 'plan_area=trial'))
        self.ok('set', str(stale), 'status=waiting', 'waiting_on=review')

    def test_raw_readers_can_reuse_the_queue_with_unfinished_queries(self):
        self.policy()
        unreviewed = self.ws('Unreviewed', plan_area='trial')
        ordinary = self.ws('Normal')
        self.assertEqual([r['id'] for r in C.run_view(self.d, 'ready')], [ordinary])
        pending = self.d.execute('SELECT id FROM workstreams ORDER BY id')
        self.assertEqual([r['id'] for r in C.run_view(self.d, 'ready')], [ordinary])
        C.sweep_report(self.d)
        self.assertEqual([r[0] for r in pending], [self.w, unreviewed, ordinary])

    def test_starts_respect_other_holds_and_never_consume_feedback(self):
        self.policy()
        self.ins('decisions', ws_id=self.w, question='Which scope?')
        with self.assertRaisesRegex(C.TrkError, 'decision'):
            self.start()
        self.w = self.ws('Old setup', plan_area='trial', status='waiting', waiting_on='review')
        self.ok('pause', str(self.w), 'late change', '--as', 'owner', '--if-event', C.row_revision(self.d, self.w))
        with self.assertRaisesRegex(C.TrkError, 'paused'):
            self.start()
        self.w = self.ws('Waiting for someone', plan_area='trial', status='waiting', waiting_on='other release')
        with self.assertRaisesRegex(C.TrkError, 'review'):
            self.start()

    def test_check_live_board_evidence_under_the_same_lock(self):
        # A linked fact can be retired without changing the ticket revision.
        latest = self.ins('facts', ws_id=self.w, kind='decided', part='input',
                          text='Selection', proof='Reviewer confirmed', actor='tester')
        self.policy()
        before = C.row_revision(self.d, self.w)
        def review(db):
            self.assertTrue(db.in_transaction)
            self.assertEqual(db, self.d)
            if db.execute('SELECT retired_why FROM facts WHERE id=?', (latest,)).fetchone()[0]:
                raise C.TrkError('selection changed')
            return 'b' * 64
        self.ok('fact', 'retire', str(latest), 'why=Changed direction')
        self.assertEqual(C.row_revision(self.d, self.w), before)
        with self.assertRaisesRegex(C.TrkError, 'selection changed'):
            self.start(review=review)
        self.assertEqual(C.row_revision(self.d, self.w), before)
        self.assertEqual(self.status(self.w), 'waiting')

    def test_invalid_config_and_forged_event(self):
        from trk import reviews
        for invalid in ('single', [''], [1], ['hidden\nline']):
            self.policy(invalid)
            with self.assertRaisesRegex(C.TrkError, 'reviewed_areas'):
                C.config()
        self.policy()
        self.bad('event', self.n, 'fake', '--kind', 'reviewed_start')
        self.assertTrue(reviews.blocked(self.d, self.w))

    def test_import_cannot_rename_or_skip_a_review_and_rolls_back_as_a_unit(self):
        self.policy()
        peer = self.ws('Ordinary')
        for change in ({'stage': 'ready'}, {'plan_area': 'other'}, {'status': 'stale'}):
            with self.subTest(change=change):
                with open('update.json', 'w') as f:
                    json.dump({'workstreams': [{'id': peer, 'set': {'status': 'blocked'}},
                                               {'id': self.w, 'set': change}]}, f)
                self.assertIn('review', self.bad('ingest', 'update.json'))
                self.assertEqual(self.status(peer), 'in_progress')
                self.assertEqual(self.status(self.w), 'waiting')
