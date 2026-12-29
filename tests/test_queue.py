import json
from contextlib import closing
from unittest import mock
from tests.test_ready import Ready
from trk import cli


class Groom(Ready):
    def test_order_and_holds(self):
        a = self.ws('First by date', priority='P1', target_date='2026-01-01')
        b = self.ws('First by rank', priority='P1')
        c = self.ws('Later', priority='P2')
        d = self.ws('Wait', priority='P1', waiting_on='Sam')
        self.dep(b, blocked_by_ws=a)
        self.ok('groom', str(c), str(b), str(d), str(a))
        self.assertEqual(self.ready_ids(), [a, c])
        rows = json.loads(self.ok('q','backlog','--json'))
        self.assertEqual([x['id'] for x in rows], [a,c,b,d])
        self.assertIn('#'+str(a), rows[2]['hold'])
        self.assertEqual(rows[3]['hold'], 'Sam')
        self.ok('set', str(a), 'status=done')
        self.assertEqual(self.ready_ids(), [b,c])
        self.assertEqual(json.loads(self.ok('q','brief','--json'))['ready'][0]['id'], b)
        with closing(cli.connect()) as db:
            ws = {w['id']:w for w in cli.api_board(db)['workstreams']}
            self.assertEqual(ws[b]['queue_position'],1)
            self.assertIsNone(ws[d]['queue_position'])

    def test_partial_atomic_and_no_activity(self):
        a,b,c = [self.ws(t, last_activity='2025-02-01') for t in 'ABC']
        self.ok('groom', str(c), str(b))
        for bad in (str(b), '990','-1'):
            self.assertNotEqual(self.cli('groom',str(b),bad)[0],0)
            self.assertEqual(self.ready_ids(), [c,b,a])
        self.ok('groom',str(a))
        self.assertEqual(self.ready_ids(), [a,c,b])
        self.assertEqual(self.d.execute('select distinct last_activity from workstreams').fetchall()[0][0], '2025-02-01')
        self.assertNotEqual(self.cli('set',str(a),'queue_rank=0')[0],0)
        self.ok('set',str(a),'queue_rank=')
        self.assertEqual(self.ready_ids(), [c,b,a])


class Suggest(Ready):
    def read(self, *args):
        return json.loads(self.ok('groom', '--suggest', '--json', *args))

    def estimate(self, n, worth=10, hours=1, **fields):
        return self.item(n, 'Try the change', roa_worth=worth, roa_chance='likely', roa_hours=hours, **fields)

    def experiment(self, hours, **fields):
        n = self.ws('Try a cheaper approach', outcome='Decide whether to commission the full rig',
                    next_step='Check the silhouette in a still frame')
        self.item(n, 'Can a still rule out the rig?', effort='research: Stop the commission if the pose reads',
                  roa_hours=hours, **fields)
        return n

    def test_no_estimate_keeps_the_first_ticket_and_history(self):
        self.assertIsNone(self.read()['first'])
        a = self.ws('Fix an import')
        self.item(a)
        self.item(a)
        b = self.ws('Improve the export')
        self.estimate(b, 100)
        before = list(self.d.iterdump())
        result = self.read()
        self.assertEqual((result['first']['id'], result['unknown']), (a, 1))
        self.assertIsNone(result['first']['score'])
        self.assertIsNone(result['alternative'])
        self.assertIsNone(result['research'])
        self.assertIn('unknown', self.ok('groom', '--suggest').lower())
        self.assertEqual(before, list(self.d.iterdump()))
        self.assertEqual(self.ready_ids(), [a, b])

    def test_compare_peers_once_using_the_best_open_item_and_learned_hours(self):
        a = self.ws('Repair search', category='Search', priority='P2')
        b = self.ws('Preserve the import', priority='P2', outcome='Keep all rows on retry')
        self.ins('notes', key='roa', body=json.dumps({'factors': {'Search': 2.0}}))
        self.estimate(a)
        self.estimate(a)
        self.estimate(b, 3)
        best = self.estimate(b, 10, 1.5)
        self.estimate(b, 100, status='waiting')
        self.estimate(b, 100, status='done')
        self.estimate(self.ws('Lower priority', priority='P3'), 100)
        result = self.read()
        self.assertAlmostEqual(result['first']['score'], 3.2)
        alt = result['alternative']
        self.assertEqual((alt['id'], alt['item_id'], alt['hours']), (b, best, 1.5))
        self.assertIsNone(alt['cost_usd'])
        self.assertIsNone(alt['remaining_hours'])
        self.assertIn('time only', self.ok('groom', '--suggest'))
        self.assertEqual(self.ready_ids()[:2], [a, b])
        self.ok('groom', str(a))
        self.assertIsNone(self.read()['alternative'])
        self.ok('set', str(a), 'queue_rank=', 'target_date=2030-10-01')
        self.assertIsNone(self.read()['alternative'])
        self.ok('set', str(a), 'target_date=', 'priority=P1')
        self.ok('set', str(b), 'priority=P1')
        self.assertIsNone(self.read()['alternative'])

    def test_only_visible_claimable_work_contributes(self):
        first = self.ws('Visible')
        self.estimate(first)
        expected = self.read()
        for spec in ({'parked': 1}, {'status': 'done'}, {'data_class': 'hr'},
                     {'boundary_ok': 0}, {'comms_rules': 'private'}, {'waiting_on': 'Pat'}):
            n = self.ws('Secret', priority='P1', **spec)
            self.estimate(n, 100)
        blocked = self.ws('Blocked')
        self.estimate(blocked, 100)
        self.dep(blocked, blocked_by_ws=first)
        self.estimate(None, 100)
        for who in ('tester', 'other'):
            claimed = self.ws('Occupied', priority='P1')
            self.ok('claim', str(claimed), '--as', who)
        self.assertEqual(self.read(), expected)
        self.assertNotIn('Secret', self.ok('groom', '--suggest'))
        self.assertEqual(json.loads(self.ok('claim', '--next', '--as', 'third', '--json'))['ws_id'], first)
        self.assertIsNone(self.read()['first'])

    def test_expired_dirty_work_stays_with_its_owner(self):
        w = self.ws('In a worktree')
        other = self.ws('Free')
        self.ok('claim', str(w), '--as', 'artist')
        self.d.execute("UPDATE claims SET until='2000-01-01T00:00:00Z'")
        self.d.commit()
        with mock.patch('trk.claims.open_trees', side_effect=lambda db, n: [{'path': 'private'}] if n == w else []), \
                mock.patch('trk.claims.left_work', return_value=['dirty']):
            self.assertEqual(self.read()['first']['id'], other)
            self.assertEqual(json.loads(self.ok('claim', '--next', '--as', 'tester', '--json'))['ws_id'], other)

    def test_stale_spent_and_mixed_costs_do_not_beat_valid_work(self):
        first = self.ws('Keep')
        item = self.estimate(first)
        self.estimate(self.ws('Old'), 100, updated_at='2000-01-01T00:00:00Z')
        self.estimate(self.ws('At ceiling'), 100, actual_hours=1)
        other = self.ws('Another option')
        paid = self.estimate(other, 30)
        self.ins('sessions', session_id='cost-one', item_id=paid, ws_id=other, cost_usd=20)
        result = self.read()
        self.assertIsNone(result['alternative'])
        self.assertEqual(result['unknown'], 2)
        self.ins('sessions', session_id='cost-two', item_id=item, ws_id=first, cost_usd=0)
        alt = self.read()['alternative']
        self.assertEqual((alt['id'], alt['cost_usd']), (other, 20))
        self.ins('sessions', session_id='unknown', item_id=paid, ws_id=other, cost_usd=None)
        self.assertIsNone(self.read()['alternative'])

    def test_protect_a_bounded_question_under_load_even_without_a_score(self):
        urgent = self.ws('Repair lost work', priority='P1')
        self.experiment(.25)
        old = self.experiment(.5, created_at='2000-01-01T00:00:00Z')
        for _ in range(2):
            result = self.read()
            research = result['research']
            self.assertEqual((result['first']['id'], result['research_deferred']), (urgent, 2))
            self.assertEqual((research['id'], research['state']), (old, 'deferred'))
            self.assertGreater(research['age_days'], 1)
            self.assertIn('Stop the commission', research['stop'])
            self.assertIsNone(research['score'])
        result = self.read('--spare-hours', '0.5')
        self.assertEqual(result['first']['id'], urgent)
        self.assertEqual((result['research']['id'], result['research']['state']), (old, 'consider'))
        self.assertEqual(result['research_deferred'], 1)
        self.assertNotEqual(self.read('--spare-hours', '0.25')['research']['id'], old)
        self.assertEqual(self.read('--spare-hours', '0.1')['research']['state'], 'deferred')

    def test_protect_due_work_and_do_not_quote_hidden_evidence(self):
        first = self.ws('Keep the checkpoint visible')
        self.estimate(first, due='2030-01-01', actual_hours=.25, source_link='/private/frame')
        self.estimate(self.ws('Change the palette'), 100)
        n = self.experiment(.5)
        self.ok('set', str(n), 'data_class=finance')
        result = self.read('--spare-hours', '1')
        self.assertEqual(result['first']['remaining_hours'], .75)
        self.assertTrue(result['first']['has_source'])
        self.assertIsNone(result['alternative'])
        self.assertEqual((result['research'], result['research_deferred']), (None, 0))
        self.assertNotIn('/private', json.dumps(result))

    def test_research_without_a_stop_remains_a_question(self):
        self.ws('Fix the recording')
        n = self.ws('Check the rig', outcome='Make a first pass', next_step='Try one frame')
        self.item(n, 'Can one frame settle it?', effort='research', roa_hours=.5,
                  roa_worth=100, roa_chance='likely')
        result = self.read('--spare-hours', '2')
        self.assertEqual(result['research']['state'], 'deferred')
        self.assertIn('stop', result['research']['reason'])
        self.assertIsNone(result['alternative'])
        self.assertIn('groom --suggest', self.ok('help', 'groom'))

    def test_unpriced_research_stays_visible_but_cannot_take_capacity_P1728(self):
        self.ws('Restore a failed import', priority='P1')
        n = self.ws('Consider another route', next_step='Run one sample')
        item = self.item(n, 'Would a smaller change work?', effort='research: Stop after the first result')
        for axis in ('no time limit', 'no decision'):
            with self.subTest(axis=axis):
                if axis == 'no decision':
                    self.ok('set', 'item:%d' % item, 'roa_hours=0.5')
                report = self.read('--spare-hours', '2')
                self.assertIsNotNone(report['research'])
                self.assertEqual(report['research']['state'], 'deferred')
                self.assertEqual(report['research_deferred'], 1)
                self.assertIn('deferred', self.ok('groom', '--suggest'))
        self.ok('set', str(n), 'outcome=Choose between adapting the importer and rewriting it')
        self.assertEqual(self.read('--spare-hours', '.5')['research']['state'], 'consider')

    def test_an_old_limit_does_not_hide_a_current_experiment(self):
        self.ws('Restore the saved position')
        self.experiment(.5, created_at='2000-01-01T00:00:00Z', updated_at='2000-01-01T00:00:00Z')
        new = self.experiment(1, actual_hours=.5)
        self.assertEqual(self.read()['research']['id'], new)
        result = self.read('--spare-hours', '.5')
        self.assertEqual((result['research']['id'], result['research']['state']), (new, 'consider'))
        self.assertEqual(result['research_deferred'], 1)

    def test_a_negative_result_can_avoid_an_expense(self):
        self.ws('Fix the export')
        n = self.experiment(.5)
        choice = self.read('--spare-hours', '.5')['research']
        self.assertEqual(choice['id'], n)
        self.assertEqual(choice['state'], 'consider')
        self.ok('done', 'item:%d' % choice['item_id'], 'Both poses read. No commission needed.')
        self.assertIsNone(self.read()['research'])
        self.assertIn(n, self.ready_ids())

    def test_ambiguous_requests_never_write(self):
        n = str(self.ws('Keep the order'))
        for args in (('--suggest', n), ('--json', n), ('--spare-hours', '1', n),
                     ('--suggest', '--spare-hours', 'nan'), ('--suggest', '--spare-hours', '-1')):
            self.assertEqual(self.cli('groom', *args)[0], 64)
        self.assertIsNone(self.d.execute('SELECT queue_rank FROM workstreams').fetchone()[0])
