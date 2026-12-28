"""Exact wait evidence on a temporary board."""
import json

from tests.test_today_lint import Base
from trk.wait_review import review


class WaitReview(Base):
    def receipt(self, source, name='Build 35'):
        self.ins('events', ws_id=source, kind='delivery',
                 text=json.dumps({'key': name, 'proof': 'Package receipt'}))

    def test_delivery_needs_the_whole_current_key(self):
        source = self.ws(status='done')
        legacy = self.ws(status='waiting', waiting_on='  BUILD\t35 ')
        managed = self.ws(status='blocked', waiting_on='Build 35')
        self.ins('events', ws_id=managed, kind='wait_for', text='{"key":"Build 35"}')
        self.receipt(source)
        self.receipt(source, 'build  35')
        for other in ('Build 3', 'Build 350', 'Build 36', 'Build-35', 'Play Build 35', 'Build 35 and QA'):
            self.ws(status='waiting', waiting_on=other, waiting_reason='Build 35')
        self.ws(status='parked', waiting_on='Build 35')
        self.ws(status='waiting', parked=1, waiting_on='Build 35')
        self.ws(status='waiting', comms_rules='Private', waiting_on='Build 35')
        self.d.execute('pragma query_only=on')
        self.assertEqual(review(self.d), {'delivered_wait': [legacy, managed]})

    def test_only_proved_workstream_deliveries_count(self):
        source = self.ws(status='done')
        self.ws(status='waiting', waiting_on='Build 35')
        self.receipt(self.ws(status='done', comms_rules='Private'))
        self.receipt(self.ws(status='parked'))
        proof = json.dumps({'key': 'Build 35', 'proof': 'Receipt'})
        self.ins('events', kind='note', ws_id=source, text=proof)
        self.ins('events', kind='delivery', text=proof)
        self.ins('events', kind='delivery', ws_id=source, item_id=self.item(source), text=proof)
        for text in (None, 'Build 35', '[]', 'null', '{"key":"Build 35"}',
                     '{"key":"Build 35","proof":" "}', '{"key":"Build 35","proof":5}',
                     '{"key":["Build 35"],"proof":"Receipt"}'):
            self.ins('events', kind='delivery', ws_id=source, text=text)
        self.assertEqual(review(self.d), {})

    def test_replaced_wait_stops_matching(self):
        self.receipt(self.ws(status='done'), 'Straße 8')
        row = self.ws(waiting_on='STRASSE\u20038', next_step='Check the receipt')
        self.assertEqual(review(self.d), {'delivered_wait': [row]})
        self.ok('set', str(row), 'waiting_on=Validation')
        self.assertEqual(review(self.d), {})

    def test_finished_rows_keep_separate_wait_and_next_step_findings(self):
        done = self.ws(status='done', next_step='Run the check')
        closed = self.ws(status='closed', waiting_on='Build 35')
        self.receipt(done)
        self.ws(status='closed', waiting_on='\t', next_step='  \n')
        self.ws(status='done', next_step='Old step', parked=1)
        self.ws(status='closed', waiting_on='Name', comms_rules='Private')
        self.ws(next_step='Run the check')
        self.assertEqual(review(self.d), {'closed_with_wait': [closed], 'closed_with_next_step': [done]})

    def test_integration_needs_an_explicit_link_to_a_ready_card(self):
        def link(status, *rows):
            card = self.ins('playtests', status=status, build='Build 35')
            q = self.ins('play_questions', play_id=card, pos=1, ask='Can you finish?')
            for row in rows:
                self.ins('play_question_rows', question_id=q, ws_id=row)

        def staged(stage='integration', **fields):
            return self.ws(status='waiting', stage=stage, waiting_on='Play Build 35', **fields)

        found = staged()
        link('ready', found, staged('playtest'), staged(parked=1), staged(comms_rules='Private'))
        link('ready', found)
        draft, done, unlinked = staged(), staged(), staged()
        link('draft', draft)
        link('done', done)
        self.assertEqual(review(self.d), {'integration_with_ready_card': [found],
                                          'untracked_integration': [found, draft, done, unlinked]})

    def test_queue_order_and_limit_apply_after_matching(self):
        self.receipt(self.ws(status='done'))
        for _ in range(21):
            self.ws(status='waiting', priority='P1', waiting_on='Build 34')

        def held(priority, rank=None, target=None):
            return self.ws(status='waiting', priority=priority, queue_rank=rank, target_date=target,
                           waiting_on='Build 35')

        older = [held('P3') for _ in range(22)]
        unranked = held('P1')
        ranked = held('P1', 2)
        dated = held('P1', 2, '2027-03-02')
        first = held('P1', 1)
        expected = [first, dated, ranked, unranked] + older[:16]
        self.assertEqual(review(self.d), {'delivered_wait': expected})
