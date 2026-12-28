import json
from contextlib import closing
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
