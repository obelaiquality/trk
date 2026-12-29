"""Exact wait evidence on a temporary board."""
import json
from unittest.mock import patch

from tests.test_today_lint import Base, cli
from trk import wait_review
from trk.wait_review import review


class WaitReview(Base):
    def read(self, *words):
        return json.loads(self.ok(*words, '--json'))

    def register(self):
        source = self.ws('Release', next_step='Publish')
        target = self.ws('Verify')
        self.ok('wait', str(target), 'source=%d' % source, 'key=Package', 'ref=rev1',
                'then=ready', 'next=Check the copy', '--as', 'worker')
        return source, target

    def test_wait_change_agrees_with_delivery_preview_and_preserves_the_hold(self):
        for axis in ('note', 'late handback', 'claim-release'):
            with self.subTest(axis=axis):
                source, target = self.register()
                n = str(target)
                if axis == 'note':
                    self.ok('event', n, 'A new failure')
                elif axis == 'late handback':
                    self.ok('handback', n, 'head=none', 'proved=new test', 'red=failed', 'lead=inspect', '--as', 'second')
                else:
                    self.ok('claim', n, '--as', 'second')
                    self.ok('release', n, '--as', 'second')
                before = list(self.d.iterdump())
                preview = self.read('deliver', str(source), 'key=Package', 'refs=rev1')
                changed = axis != 'claim-release'
                self.assertEqual(preview['eligible'], [] if changed else [target])
                state = preview['pending'][0]['reason'] if changed else 'awaiting receipt'
                for ticket in (source, target):
                    row, = self.read('brief', str(ticket))['releases']
                    self.assertEqual(row['state'], state)
                    self.assertIn(state, self.ok('brief', str(ticket)))
                self.assertEqual(target in self.read('q', 'brief').get('release_review', []), changed)
                self.assertEqual(target in self.read('sweep')['review'].get('changed_wait', []), changed)
                self.assertEqual(list(self.d.iterdump()), before)

    def test_last_rechecks_saved_links_when_only_the_source_is_restricted(self):
        for axis in ('source_ended', 'delivered_wait', 'changed_wait'):
            with self.subTest(axis=axis):
                source, target = self.register()
                if axis == 'source_ended':
                    self.ok('done', str(source), 'Published')
                else:
                    self.ok('event', str(target), 'Review another change')
                    if axis == 'delivered_wait':
                        self.ok('deliver', str(source), 'key=Package', 'refs=rev1', 'proof=Receipt', '--apply', '--as', 'lead')
                saved = self.read('sweep', '--enable')
                self.assertIn(target, saved['review'].get(axis, []))
                self.assertIn(target, self.read('sweep', '--last')['review'][axis])
                self.ok('set', str(source), 'boundary_ok=0')
                before = list(self.d.iterdump())
                with patch.object(cli, 'sweep_report', side_effect=AssertionError('unexpected full sweep')):
                    last = self.read('sweep', '--last')
                self.assertEqual(last['event'], saved['event'])
                self.assertTrue(last['stale'])
                for report in (last, self.read('sweep')):
                    self.assertNotIn(target, report['review'].get(axis, []))
                self.assertNotIn('releases', self.read('brief', str(target)))
                self.assertEqual(list(self.d.iterdump()), before)

    def receipt(self, source, name='Build 35'):
        self.ins('events', ws_id=source, kind='delivery',
                 text=json.dumps({'key': name, 'proof': 'Package receipt'}))

    def test_past_registrations_do_not_trigger_receipt_reads_in_a_brief(self):
        source, _ = self.register()
        self.ok('deliver', str(source), 'key=Package', 'refs=rev1', 'proof=Receipt', '--apply', '--as', 'lead')
        with patch.object(wait_review, '_deliveries', side_effect=AssertionError('unexpected receipt lookup')):
            self.assertNotIn('releases', self.read('brief', str(source)))
            self.assertNotIn('release_review', self.read('q', 'brief'))

    def test_last_checks_only_the_bound_source_receipts(self):
        source, target = self.register()
        self.ok('event', str(target), 'Recheck')
        self.ok('deliver', str(source), 'key=Package', 'refs=rev1', 'proof=Receipt', '--apply', '--as', 'lead')
        self.receipt(self.ws(status='done'), 'Other delivery')
        self.read('sweep', '--enable')
        with patch.object(wait_review, 'decode', wraps=wait_review.decode) as decoded:
            self.assertIn(target, self.read('sweep', '--last')['review']['delivered_wait'])
        self.assertFalse(any('Other delivery' in (call.args[0] or '') for call in decoded.call_args_list))

    def test_last_rechecks_a_legacy_name_only_delivery_without_a_new_event(self):
        source = self.ws(status='done')
        target = self.ws(status='waiting', waiting_on='Build 35')
        self.receipt(source)
        saved = self.read('sweep', '--enable')
        self.assertEqual(self.read('sweep', '--last')['review']['delivered_wait'], [target])
        self.d.execute("UPDATE workstreams SET comms_rules='Private' WHERE id=?", (source,))
        self.d.commit()
        last = self.read('sweep', '--last')
        self.assertEqual(last['event'], saved['event'])
        self.assertTrue(last['stale'])
        self.assertNotIn('delivered_wait', last['review'])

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
        target = self.ws(status='waiting', waiting_on='Build 35')
        self.receipt(self.ws(status='done', comms_rules='Private'))
        self.receipt(self.ws(status='parked'))
        proof = json.dumps({'key': 'Build 35', 'proof': 'Receipt'})
        self.ins('events', kind='note', ws_id=source, text=proof)
        self.ins('events', kind='delivery', text=proof)
        item = self.item(source)
        self.ins('events', kind='delivery', ws_id=source, item_id=item, text=proof)
        for text in (None, 'Build 35', '[]', 'null', '{"key":"Build 35"}',
                     '{"key":"Build 35","proof":" "}', '{"key":"Build 35","proof":5}',
                     '{"key":["Build 35"],"proof":"Receipt"}'):
            self.ins('events', kind='delivery', ws_id=source, text=text)
        # The open item needs attention. Its receipt cannot resolve a ticket's wait.
        self.assertEqual(review(self.d), {'open_on_done_row': [source]})
        self.d.execute("UPDATE items SET status='done' WHERE id=?", (item,))
        self.assertEqual(review(self.d), {})
        self.ins('events', kind='delivery', ws_id=source, text=proof)
        self.assertEqual(review(self.d), {'delivered_wait': [target]})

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
