"""A receipt can change the specific wait it proves. It cannot accept the work."""
import json
import os
from unittest import mock

from tests.test_worktrees import Board
from trk import cli


class Release(Board):
    def setUp(self):
        super().setUp()
        self.source = self.ws('Deploy')
        self.n = self.ws('Check images', priority='P1', queue_rank=7, outcome='Inspect at normal size')

    def wait(self, n=None, after='ready', ref='abc1', key='rc 35', extra=()):
        args = ['wait', str(n or self.n), 'source=%s' % self.source, 'key=' + key, 'ref=' + ref,
                'then=' + after, 'next=Inspect at normal size', '--json']
        return json.loads(self.ok(*args, *extra))

    def deliver(self, *extra, source=None, key='rc 35', refs='abc1', apply=True, proof='release manifest at 51'):
        args = ['deliver', str(source or self.source), 'key=' + key, '--json']
        if apply:
            args += ['--apply']
        if refs:
            args += ['refs=' + refs]
        if proof:
            args += ['proof=' + proof]
        return json.loads(self.ok(*args, *extra))

    def row(self, n=None):
        return dict(self.sql('SELECT * FROM workstreams WHERE id=?', n or self.n)[0])

    def count(self):
        return self.sql('SELECT COUNT(*) FROM events')[0][0]

    def replacement(self, first, destination, actor='iris', key='rc 36', ref='abc2'):
        n, old = first['ticket'], first['source']
        args = ['wait', str(n), 'source=%d' % destination, 'key=' + key, 'ref=' + ref,
                '--replace', first['event'], '--if-event', cli.row_revision(self.d, n),
                '--if-source', cli.row_revision(self.d, old), '--as', actor, '--json']
        if destination != old:
            args += ['--if-destination', cli.row_revision(self.d, destination)]
        return args

    def test_keep_the_review_and_history_on_replace_wait_P1725(self):
        for axis in ('same source', 'new source and holder'):
            with self.subTest(axis=axis):
                self.source = self.ws('First release')
                destination = self.source if axis == 'same source' else self.ws('Second release')
                n = self.ws('Review images', priority='P1', queue_rank=7, outcome='Inspect both edges')
                self.ok('event', str(n), 'Evidence from the earlier check')
                first = self.wait(n, after='decision', extra=('on=Reviewer', '--as', 'iris'))
                actor, step = 'iris', self.row(n)['next_step']
                if destination != self.source:
                    actor, step = 'sam', 'Inspect both images again'
                    self.ok('claim', str(n), '--as', actor)
                args = self.replacement(first, destination, actor)
                if actor == 'sam':
                    args.append('next=' + step)
                history = self.sql('SELECT * FROM events ORDER BY id')
                second = json.loads(self.ok(*args))
                self.assertNotEqual(first['event'], second['event'])
                self.assertEqual((second['ticket'], second['source'], second['key'], second['ref']),
                                 (n, destination, 'rc 36', 'abc2'))
                self.assertEqual((second['then'], second['on']), ('decision', 'Reviewer'))
                self.assertEqual(self.sql('SELECT * FROM events ORDER BY id')[:len(history)], history)
                row = self.row(n)
                self.assertEqual((row['status'], row['stage'], row['waiting_on'], row['next_step']),
                                 ('waiting', 'integration', 'rc 36', step))
                self.assertEqual((row['priority'], row['queue_rank'], row['outcome']), ('P1', 7, 'Inspect both edges'))
                if actor == 'sam':
                    self.assertEqual(self.deliver(source=destination, key='rc 36', refs='abc2', apply=False)['pending'][0]['reason'], 'claimed')
                    self.ok('release', str(n), '--as', actor)
                self.assertEqual(self.deliver()['advanced'], [])
                self.assertEqual(self.deliver(source=destination, key='rc 36', refs='abc1')['advanced'], [])
                self.assertEqual(self.row(n), row)
                self.assertEqual(self.deliver(source=destination, key='rc 36', refs='abc2')['advanced'], [n])
                final = self.row(n)
                self.assertEqual((final['status'], final['stage'], final['waiting_on'], final['next_step']),
                                 ('waiting', 'decision', 'Reviewer', step))

    def test_wait_replacement_rechecks_each_ticket_and_both_receipts(self):
        for axis in ('target', 'source', 'destination', 'target holder', 'source holder', 'destination holder',
                     'wrong registrant', 'binding', 'same plan', 'edited step', 'changed hold', 'old receipt', 'new receipt'):
            with self.subTest(axis=axis):
                self.source, destination, n = self.ws('Old'), self.ws('New'), self.ws('Check')
                first = self.wait(n, extra=('--as', 'iris'))
                ids = {'target': n, 'source': self.source, 'destination': destination}
                args = self.replacement(first, destination)
                if axis in ids:
                    self.ok('event', str(ids[axis]), 'New evidence since review')
                elif axis.endswith(' holder'):
                    self.ok('claim', str(ids[axis.split()[0]]), '--as', 'sam')
                    args = self.replacement(first, destination)
                elif axis == 'wrong registrant':
                    args = self.replacement(first, destination, actor='sam')
                elif axis == 'binding':
                    self.ok('event', str(n), 'Reviewed without changing the instructions')
                    self.ok('wait', str(n), 'source=%d' % self.source, 'key=rc 35', 'ref=abc1',
                            '--reaffirm', first['event'], '--if-event', cli.row_revision(self.d, n), '--as', 'iris')
                    args = self.replacement(first, destination)  # Fresh revisions, superseded binding on this ticket.
                elif axis == 'same plan':
                    args = self.replacement(first, self.source, key='RC  35', ref='abc1')
                elif axis in ('edited step', 'changed hold'):
                    self.ok('set', str(n), 'next_step=Check the caption' if axis == 'edited step' else 'waiting_on=Reviewer')
                    args = self.replacement(first, destination)
                else:
                    # A receipt on a source does not change the target's revision.
                    self.ok('claim', str(n), '--as', 'iris')
                    revision = cli.row_revision(self.d, n)
                    receipt = self.deliver() if axis == 'old receipt' else self.deliver(source=destination, key='rc 36', refs='abc2')
                    self.assertTrue(receipt['receipt'])
                    self.assertEqual(cli.row_revision(self.d, n), revision)
                    args = self.replacement(first, destination)
                before = list(self.d.iterdump())
                self.bad(*args)
                self.assertEqual(list(self.d.iterdump()), before)

    def test_wait_replacement_requires_unique_guards_and_keeps_the_reviewer(self):
        first = self.wait(after='decision', extra=('on=Reviewer', '--as', 'iris'))
        args = self.replacement(first, self.ws('New release'))
        before = list(self.d.iterdump())
        for flag in ('--replace', '--if-event', '--if-source', '--if-destination', '--as'):
            with self.subTest(flag=flag):
                i = args.index(flag)
                self.usage(*args, flag + '=' + args[i + 1])
                if flag != '--as':
                    self.usage(*args[:i], *args[i + 2:])
        for extra in ('then=ready', 'on=Other', 'key=other', '--reaffirm=' + first['event']):
            with self.subTest(extra=extra):
                self.usage(*args, extra)
        self.assertEqual(list(self.d.iterdump()), before)

    def test_wait_replacement_rolls_back_if_the_new_binding_fails(self):
        from trk import waits
        first = self.wait(extra=('--as', 'iris'))
        args = self.replacement(first, self.ws('New release'))
        before = list(self.d.iterdump())
        with mock.patch.object(waits, 'bind', side_effect=cli.TrkError('interrupted')):
            self.assertIn('interrupted', self.bad(*args))
        self.assertEqual(list(self.d.iterdump()), before)

    def test_only_the_current_reviewer_can_reaffirm_the_same_wait(self):
        n = str(self.n)
        first = self.wait(after='decision', extra=('on=@artist', '--as', 'iris'))
        action = ['wait', n, 'source=%d' % self.source, 'key=rc 35', 'ref=abc1', '--reaffirm', first['event']]

        def guard():
            return ['--if-event', json.loads(self.ok('brief', n, '--json'))['revision']]

        self.usage(*action)
        self.usage(*action, *guard(), 'then=ready')
        self.usage(*action, *guard(), 'next=Approve')
        self.usage(*action, *guard(), 'on=@other')
        self.bad(*action, *guard(), '--as', 'iris')  # no change to review
        self.ok('event', n, 'Retested')
        with mock.patch.dict(os.environ, TRK_ACTOR=''):
            self.usage(*action, *guard())
        self.bad(*action, *guard(), '--as', 'other')
        self.ok('claim', n, '--as', 'other')
        before, count = self.row(), self.count()
        self.bad(*action, *guard(), '--as', 'iris')
        self.assertEqual(self.count(), count)
        with mock.patch.dict(os.environ, TRK_ACTOR='other'):
            second = json.loads(self.ok(*action, *guard(), '--json'))
        self.assertNotEqual(first['event'], second['event'])
        self.assertEqual(second, dict(first, event=second['event']))
        self.assertEqual((self.row(), self.count()), (before, count + 1))
        self.assertEqual(self.deliver(apply=False)['pending'][0]['reason'], 'claimed')
        self.ok('event', n, 'Another check')
        self.bad(*action, *guard(), '--as', 'other')  # superseded binding
        action[-1] = second['event']
        self.ok(*action, *guard(), '--as', 'other')
        self.ok('release', n, '--as', 'other')
        self.assertEqual(self.deliver()['advanced'], [self.n])
        self.assertEqual((self.row()['stage'], self.row()['waiting_on']), ('decision', '@artist'))
        self.assertEqual(len(json.loads(self.ok('inbox', '--as', 'artist', '--peek', '--json'))['mail']), 1)

    def test_reaffirmation_leaves_a_different_hold_or_source_alone(self):
        for axis in ('source', 'key', 'ref', 'private source', 'ended source', 'private ticket', 'legacy',
                     'open decision', 'approval', 'worktree', 'dependency', 'plan edit', 'replaced hold'):
            with self.subTest(axis=axis):
                self.source = self.ws('Release')
                n = self.ws('Check')
                reg = self.wait(n, extra=('--as', 'iris'))
                self.ok('event', str(n), 'Check again')
                if axis == 'private source':
                    self.ok('set', str(self.source), 'comms_rules=ask')
                elif axis == 'ended source':
                    self.ok('done', str(self.source), 'Published')
                elif axis == 'private ticket':
                    self.ok('set', str(n), 'boundary_ok=0')
                elif axis == 'legacy':
                    n = self.ws('Manual', stage='integration', status='waiting', waiting_on='rc 35')
                elif axis == 'open decision':
                    self.ins('decisions', ws_id=n, question='Go?', status='open')
                elif axis == 'approval':
                    self.ins('approvals', ws_id=n, item='Review', status='pending')
                elif axis == 'worktree':
                    self.ins('worktrees', ws_id=n, path='/tmp/dev', holder='agent', branch='dev', state='open')
                elif axis == 'dependency':
                    self.ins('dependencies', ws_id=n, blocked_by_ws=self.ws('Open'))
                elif axis == 'plan edit':
                    self.ok('set', str(n), 'next_step=Check a second release')
                elif axis == 'replaced hold':
                    self.ok('set', str(n), 'waiting_on=Someone')
                source = self.ws('Other') if axis == 'source' else self.source
                key = 'rc 350' if axis == 'key' else 'rc 35'
                ref = 'ABC1' if axis == 'ref' else 'abc1'
                revision = cli.row_revision(self.d, n)
                before = list(self.d.iterdump())
                error = self.bad('wait', str(n), 'source=%d' % source, 'key=' + key, 'ref=' + ref,
                                 '--reaffirm', reg['event'], '--if-event', revision, '--as', 'iris')
                self.assertNotIn('abc1', error)
                self.assertEqual(list(self.d.iterdump()), before)

    def test_receipt_only_does_not_widen_the_reviewed_set_on_release_P1594(self):
        self.wait()
        preview = self.deliver(apply=False)
        self.ok('claim', str(self.n), '--as', 'artist')
        # The last claimant leaves while the adapter checks the commit. The
        # release contents are known but nobody approved moving this ticket.
        self.ok('release', str(self.n), '--as', 'artist')
        late = self.ws('Another review')
        self.wait(late)
        before = [self.row(n) for n in (self.n, late)]
        held = self.deliver('--if-event', preview['revision'], '--bindings', 'none')
        self.assertTrue(held['receipt'])
        self.assertEqual((held['eligible'], held['advanced'], held['bindings']), ([], [], []))
        self.assertEqual([self.row(n) for n in (self.n, late)], before)
        self.assertEqual(set(json.loads(self.ok('q', 'brief', '--json'))['release_review']), {self.n, late})
        count = self.count()
        replay = self.deliver('--if-event', held['revision'], '--bindings', 'none')
        self.assertEqual((replay['receipt'], self.count()), (held['receipt'], count))
        released = self.deliver('--if-event', held['revision'], '--bindings', preview['bindings'][0])
        self.assertEqual(released['advanced'], [self.n])
        self.assertEqual(self.row(late), before[1])

    def test_receipt_only_needs_proof_of_the_refs_and_an_unchanged_source(self):
        self.wait()
        preview = self.deliver(apply=False)
        self.ok('event', str(self.source), 'The candidate changed')
        before = self.count()
        base = ['deliver', str(self.source), 'key=rc 35', 'proof=verified', '--bindings', 'none', '--apply']
        self.usage(*base, 'refs=abc1')
        self.bad(*base, '--if-event', preview['revision'], 'refs=abc1')
        self.usage(*base, '--if-event', self.deliver(apply=False)['revision'])
        self.assertEqual(self.count(), before)

    def test_late_report_preserves_the_person_and_action_after_delivery_P1595(self):
        for review in ('playtest', 'decision'):
            with self.subTest(review=review):
                n = self.ws('Human review')
                self.wait(n, after=review, ref=review, extra=('on=@artist',))
                self.assertIn(n, self.deliver(refs=review)['advanced'])
                before = self.row(n)
                out = self.ok('handback', str(n), 'head=none', 'proved=one check', 'red=broken',
                              'lead=look here', '--as', 'late-worker')
                self.assertEqual(self.row(n), before)
                self.assertIn('on record', out)
                self.assertEqual(json.loads(self.ok('brief', str(n), '--json'))['handback']['red'], 'broken')

    def test_a_late_handback_cannot_erase_a_registered_release_P1595(self):
        for report in ('late result', 'progress', 'closed'):
            with self.subTest(report=report):
                n = self.ws('Dependent')
                registered = self.wait(n, after='playtest', extra=('on=@artist',))
                before, count = self.row(n), self.count()
                options = [] if report == 'late result' else ['status=' + ('in_progress' if report == 'progress' else 'closed')]
                out = self.ok('handback', str(n), 'head=bb22222222', 'proved=four cases', 'red=none',
                              'lead=review the change', '--as', 'other', *options)
                self.assertEqual(self.row(n), before)
                self.assertIn('release wait', out)
                self.assertEqual(self.count(), count + 1)
                self.assertEqual(self.sql('SELECT * FROM refs WHERE ws_id=?', n), [])
                brief = json.loads(self.ok('brief', str(n), '--json'))
                self.assertEqual(brief['releases'][0]['binding'], registered['event'])
                self.assertEqual(brief['handback']['proved'], 'four cases')
                plan = self.deliver(apply=False)
                self.assertEqual(next(r['reason'] for r in plan['pending'] if r['ticket'] == n), 'ticket changed')

    def test_open_queue_calls_out_a_leftover_hold_P1578(self):
        # A close and a receipt held by a later edit are both reasons to look,
        # neither one gives the worker permission to change the ticket.
        for trigger in ('source ended', 'receipt held'):
            with self.subTest(trigger=trigger):
                self.source = self.ws('Rollout')
                n = self.ws('Check ' + trigger, priority='P1')
                self.wait(n)
                if trigger == 'source ended':
                    self.ok('set', str(self.source), 'status=closed', 'status_reason=Cancelled')
                else:
                    self.ok('event', str(n), 'A late failure')
                    self.assertEqual(self.deliver()['advanced'], [])
                count = self.count()
                report = json.loads(self.ok('q', 'brief', '--json'))
                self.assertEqual((self.count(), self.row(n)['stage']), (count, 'integration'))
                self.assertIn(n, report.get('release_review', []))
                record = json.loads(self.ok('brief', str(n), '--json'))['releases'][0]
                self.assertEqual((record['source'], record['ticket'], record['state']), (self.source, n, trigger))
                self.assertIn(trigger, self.ok('brief', str(n)))

    def test_queue_and_both_worker_briefs_show_only_live_public_links(self):
        bound = self.wait(ref='branch/rc5')
        brief = lambda n: json.loads(self.ok('brief', str(n), '--json')).get('releases', [])
        cue = lambda: json.loads(self.ok('q', 'brief', '--json')).get('release_review', [])
        link = dict(source=self.source, ticket=self.n, binding=bound['event'], state='awaiting receipt')
        for w in (self.n, self.source):
            self.assertEqual(brief(w), [link])
            self.assertNotIn('branch/rc5', self.ok('brief', str(w)))
        for source, key, ref in ((self.ws(), 'rc 35', 'branch/rc5'), (self.source, 'rc 350', 'branch/rc5'),
                                 (self.source, 'rc 35', 'branch/RC5')):
            self.deliver(source=source, key=key, refs=ref)
            self.assertEqual(cue(), [])
        self.ok('claim', str(self.n), '--as', 'busy')
        self.assertEqual(self.deliver(refs='branch/rc5')['advanced'], [])
        for w in (self.n, self.source):
            self.ok('set', str(w), 'comms_rules=private')
            self.assertEqual((cue(), brief(self.n), brief(self.source)), ([], [], []))
            self.ok('set', str(w), 'comms_rules=')
        self.assertEqual(cue(), [self.n])
        self.ok('set', str(self.n), 'waiting_on=Another build')
        self.assertEqual((cue(), brief(self.source)), ([], []))

    def test_bounded_review_keeps_queue_order_and_ignores_changed_or_bogus_plans(self):
        rows = [self.ws(priority='P1', queue_rank=rank) for rank in (22, 17, 4, 13, 2, 33)]
        for n in rows:
            self.wait(n)
        self.ins('events', ws_id=rows[4], kind='wait_for', text='{"source":true,"key":"rc 35","ref":"abc1"}')
        self.ins('events', ws_id=rows[3], kind='wait_for', text='not a plan')
        legacy = self.ws(status='waiting', stage='integration', waiting_on='rc 35', priority='P1', queue_rank=1)
        self.ok('set', str(self.source), 'status=closed', 'status_reason=No rollout')
        self.assertEqual(json.loads(self.ok('q', 'brief', '--json'))['release_review'], rows[2::-1])
        self.assertNotIn('releases', json.loads(self.ok('brief', str(legacy), '--json')))
        self.assertNotIn('releases', json.loads(self.ok('brief', str(self.source), '--json')))

    def test_delivery_suppresses_the_cue_unless_a_registered_hold_survives(self):
        self.wait(after='playtest', extra=('on=reader',))
        self.assertEqual(self.deliver()['advanced'], [self.n])
        self.assertNotIn('release_review', json.loads(self.ok('q', 'brief', '--json')))
        for n in (self.n, self.source):
            self.assertNotIn('releases', json.loads(self.ok('brief', str(n), '--json')))

    def handoff(self, head='b' * 40, red='none'):
        return ['handback', str(self.n), 'head=' + head, 'proved=two tests passed', 'red=' + red,
                'lead=Inspect the deployment', 'next=Read the labels', 'source=%d' % self.source,
                'key=rc 35', 'then=decision', 'on=@iris', '--as', 'worker']

    def test_registered_handoff_reports_and_releases_in_one_transaction(self):
        self.ok('claim', str(self.n), '--as', 'worker')
        revision = json.loads(self.ok('brief', str(self.n), '--json'))['revision']
        self.assertIn('release #%d' % self.source, self.ok(*self.handoff(), '--if-event', revision))
        brief = json.loads(self.ok('brief', str(self.n), '--json'))
        self.assertEqual(brief['handback']['proved'], 'two tests passed')
        self.assertEqual(brief['releases'][0]['binding'], brief['revision'])
        self.assertEqual(brief['next_step'], 'Read the labels')
        self.assertEqual(self.row()['stage'], 'integration')
        self.assertEqual(self.sql("SELECT ref FROM refs WHERE ws_id=?", self.n)[0][0], 'b' * 40)
        self.ok('claim', str(self.n), '--as', 'next')
        self.assertEqual(self.deliver(refs='b' * 40)['advanced'], [])
        self.ok('release', str(self.n), '--as', 'next')
        self.assertEqual(self.deliver(refs='b' * 40)['advanced'], [self.n])
        self.assertEqual((self.row()['stage'], self.row()['waiting_on']), ('decision', '@iris'))
        self.assertIn('Review #%d' % self.n, self.ok('inbox', '--as', 'iris', '--peek', '--full'))

    def test_guarded_wait_and_handoff_roll_back_reports_and_leases(self):
        self.ok('claim', str(self.n), '--as', 'worker')
        before = self.count(), self.row()
        for args in [self.handoff('a' * 12), self.handoff(red='a failing test'),
                     self.handoff() + ['status=in_progress'], self.handoff() + ['then=ready'],
                     self.handoff() + ['on=someone else'], self.handoff() + ['key=wrong']]:
            self.usage(*args)
            self.assertEqual((self.count(), self.row()), before)
        self.ins('decisions', ws_id=self.n, question='Approve?', status='open')
        self.bad(*self.handoff())
        self.assertEqual((self.count(), self.row()), before)
        self.assertEqual(self.sql('SELECT * FROM refs WHERE ws_id=?', self.n), [])
        self.assertIsNone(self.sql('SELECT ended_at FROM claims WHERE ws_id=?', self.n)[0][0])
        self.bad('claim', str(self.n), '--as', 'someone')

    def test_new_instructions_between_brief_and_handoff_come_first(self):
        self.ok('claim', str(self.n), '--as', 'worker')
        revision = json.loads(self.ok('brief', str(self.n), '--json'))['revision']
        self.ok('event', str(self.n), 'Please investigate one more issue')
        before = self.count(), self.row()
        for args in (self.handoff(), ['wait', str(self.n), 'source=%d' % self.source, 'key=rc 35',
                                     'ref=abc1', 'then=ready', 'next=Inspect', '--as', 'worker']):
            self.assertIn('changed since', self.bad(*args, '--if-event', revision))
            self.assertEqual((self.count(), self.row()), before)
        self.bad('claim', str(self.n), '--as', 'someone')

    def test_resuming_after_handoff_clears_its_generated_reason_only_P1578(self):
        for hold in ('waiting', 'blocked'):
            with self.subTest(hold=hold):
                n = self.ws()
                self.ok('handback', str(n), 'head=none', 'proved=ok', 'red=none', 'lead=review',
                        'to=lead', 'status=' + hold, '--as', 'worker')
                reason = self.row(n)['waiting_reason']
                self.assertTrue(reason.startswith('hand-back e'))
                self.ok('set', str(n), 'status=in_progress', 'waiting_on=', '--actor', 'lead')
                self.assertFalse(self.row(n)['waiting_reason'])
                self.wait(n)
                for why in ('Investigate the crash', reason):
                    m = self.ws(status='waiting', waiting_on='lead', waiting_reason=why)
                    self.ok('set', str(m), 'status=in_progress', 'waiting_on=')
                    self.assertEqual(self.row(m)['waiting_reason'], why)
                    self.bad('wait', str(m), 'source=%d' % self.source, 'key=rc', 'ref=a',
                             'then=ready', 'next=Check')

    def test_deliver_only_the_declared_transition_P1578(self):
        for stage, who in [('ready', None), ('playtest', 'Reviewer'), ('decision', 'Owner')]:
            with self.subTest(stage=stage):
                n = self.ws('Inspect ' + stage, priority='P1', queue_rank=100 + len(stage))
                self.wait(n, stage, stage, extra=('on=' + who,) if who else ())
                count, w = self.count(), self.row(n)
                self.assertEqual((w['stage'], w['waiting_on']), ('integration', 'rc 35'))
                preview = self.deliver(refs=stage, apply=False)
                self.assertEqual(self.count(), count)
                self.assertEqual(preview['eligible'], [n])
                self.assertEqual(self.deliver(refs=stage)['advanced'], [n])
                now = self.row(n)
                self.assertEqual((now['stage'], now['waiting_on'], now['status']),
                                 (stage, who, 'waiting' if who else 'in_progress'))
                self.assertEqual(now['next_step'], 'Inspect at normal size')
                self.assertEqual((now['priority'], now['queue_rank']), ('P1', w['queue_rank']))
                self.assertEqual(now['outcome'], w['outcome'])
                count = self.count()
                self.assertEqual(self.deliver(refs=stage)['advanced'], [])
                self.assertEqual(self.count(), count, 'a retry has no side effects')

    def test_exact_source_key_and_reference_including_missed_receipts(self):
        self.wait()
        self.assertEqual(self.deliver(source=self.ws('Other'))['advanced'], [])
        self.assertNotIn('delivered_wait', json.loads(self.ok('sweep', '--json'))['review'])
        self.assertEqual(self.deliver(key='rc 350')['advanced'], [])
        self.assertEqual(self.deliver(refs='abc10')['advanced'], [])
        self.assertEqual(self.deliver(refs=None)['advanced'], [])
        self.assertNotIn('delivered_wait', json.loads(self.ok('sweep', '--json'))['review'])
        self.assertEqual(self.row()['stage'], 'integration')
        self.assertEqual(self.deliver(key=' RC   35 ')['advanced'], [self.n])
        self.assertIn(self.n, [r['id'] for r in json.loads(self.ok('q', 'ready', '--json'))])
        self.assertFalse(self.row()['waiting_reason'])

    def test_manual_holds_and_concurrent_work_win(self):
        prior = {}
        for reason in ('claimed', 'decision', 'approval', 'parked', 'worktree', 'dependency', 'user edit', 'private', 'human'):
            with self.subTest(reason=reason):
                n = self.ws(reason)
                self.wait(n)
                if reason == 'claimed':
                    self.ok('claim', str(n), '--as', 'elsewhere')
                elif reason == 'parked':
                    self.ok('park', str(n), 'Pause')
                elif reason == 'approval':
                    self.ins('approvals', ws_id=n, item='Release', status='pending')
                elif reason == 'decision':
                    self.ins('decisions', ws_id=n, question='Go?', status='open')
                elif reason == 'worktree':
                    self.ins('worktrees', ws_id=n, path='/tmp/dev', holder='agent', branch='dev', state='open')
                elif reason == 'dependency':
                    self.ins('dependencies', ws_id=n, blocked_by_ws=self.ws('Still working'))
                else:
                    self.ok('set', str(n), {'user edit': 'next_step=Investigate crash', 'private': 'comms_rules=ask',
                                           'human': 'stage=decision'}[reason])
                prior[n] = self.row(n)
        self.assertEqual(self.deliver()['advanced'], [])
        for n, before in prior.items():
            self.assertEqual(self.row(n), before)
        self.ok('release', str(self.n + 1), '--as', 'elsewhere')
        self.assertIn(self.n + 1, self.deliver()['advanced'])

    def test_unguarded_legacy_wait_is_reviewed_only(self):
        self.ok('set', str(self.n), 'stage=integration', 'waiting_on=rc 35')
        self.assertEqual(self.deliver()['advanced'], [])
        self.assertEqual(self.row()['stage'], 'integration')
        self.assertFalse(self.sql("SELECT 1 FROM events WHERE kind='wait_for'"))
        self.assertTrue(self.sql("SELECT 1 FROM events WHERE kind='delivery'"))

    def test_a_reverted_edit_or_new_failure_invalidates_an_old_binding(self):
        for kind in ('reverted', 'decision', 'failure note', 'deploy', 'review'):
            with self.subTest(edit=kind):
                n = self.ws('Check ' + kind)
                ref = 'commit-%s' % n
                self.wait(n, ref=ref)
                if kind == 'reverted':
                    for text in ['Changed', 'Inspect at normal size']:
                        self.ok('set', str(n), 'next_step=' + text)
                elif kind == 'decision':
                    self.ok('set', str(n), 'stage=decision', 'waiting_on=Reviewer')
                    self.ok('set', str(n), 'stage=integration', 'waiting_on=rc 35')
                elif kind == 'failure note':
                    self.ok('event', str(n), 'The reproduction still fails')
                else:
                    self.ok('set', str(n), 'last_deploy_sha=other' if kind == 'deploy' else 'security_review=waiting')
                self.assertEqual(self.deliver(refs=ref)['advanced'], [])
                self.assertEqual(self.row(n)['stage'], 'integration')

    def test_internal_references_are_never_projected_on_other_rows(self):
        ref = 'local/range-822'
        self.wait(ref=ref)
        self.ok('set', str(self.source), 'comms_rules=private')
        self.assertNotIn(ref, self.ok('brief', str(self.n)))
        self.assertNotIn(ref, self.ok('export', '--json', '--redact'))
        self.bad('deliver', str(self.source), 'key=rc 35', 'proof=log', 'refs=' + ref, '--apply')
        self.assertNotIn('delivered_wait', json.loads(self.ok('sweep', '--json'))['review'])

    def test_an_unregistered_wait_or_finished_source_is_visible_without_a_receipt(self):
        self.wait()
        old = self.ws('Legacy', status='waiting', stage='integration', waiting_on='Earlier release')
        self.ws('Private', status='waiting', stage='integration', waiting_on='Secret', boundary_ok=0)
        report = lambda: json.loads(self.ok('sweep', '--json'))['review']
        self.assertEqual(report()['untracked_integration'], [old])
        self.assertNotIn('source_ended', report())
        self.ok('set', str(self.source), 'status=closed', 'status_reason=Cancelled')
        self.assertEqual(report()['source_ended'], [self.n])
        self.assertEqual(self.row()['stage'], 'integration')

    def test_newer_ticket_changes_and_redacted_delivery_exports(self):
        self.wait(ref='unique-revision')
        self.ok('set', str(self.n), 'next_step=A new issue')
        self.assertEqual(self.deliver(refs='unique-revision', proof='sensitive local path')['advanced'], [])
        self.assertNotIn('sensitive local path', self.ok('export', '--json', '--redact'))
        self.assertEqual(self.row()['next_step'], 'A new issue')
        self.assertIn(self.n, json.loads(self.ok('sweep', '--json'))['review']['delivered_wait'])

    def test_claimed_release_owner_and_target_rechecks(self):
        self.wait()
        other = self.ws('Second')
        self.wait(other, ref='abc2')
        self.ok('claim', str(self.source), '--as', 'lead')
        self.ok('claim', str(self.n), '--as', 'editor')
        self.bad('deliver', str(self.source), 'key=rc 35', 'refs=abc1,abc2', 'proof=rc', '--apply')
        self.assertEqual(self.deliver('--as', 'lead', refs='abc1,abc2')['advanced'], [other])
        self.ok('release', str(self.n), '--as', 'editor')
        self.assertEqual(self.deliver('--as', 'lead')['advanced'], [self.n])
        self.assertEqual(len(self.sql("SELECT * FROM events WHERE kind='delivery'")), 1)

    def test_a_receipt_cannot_launder_an_older_decision_or_reuse_another_proof(self):
        self.wait()
        self.deliver()
        self.bad('deliver', str(self.source), 'key=rc 35', 'proof=changed', 'refs=abc1', '--apply')
        self.bad('wait', str(self.n), 'source=%d' % self.source, 'key=rc 35', 'ref=abc1', 'then=ready', 'next=Later')
        self.ok('set', str(self.n), 'stage=decision', 'waiting_on=Owner')
        self.bad('wait', str(self.n), 'source=%d' % self.source, 'key=Owner', 'ref=something', 'then=ready', 'next=Later')
        self.assertEqual(self.row()['stage'], 'decision')

    def test_no_proof_or_recipient_or_malformed_fields(self):
        for args in (('deliver', str(self.source), 'key=a', '--apply'),
                     ('wait', str(self.n), 'source=1', 'key=a', 'ref=x', 'then=playtest', 'next=Review'),
                     ('wait', str(self.n), 'source=1', 'key=a', 'ref=x', 'then=verified', 'next=Ship'),
                     ('wait', str(self.n), 'source=1', 'key=a', 'ref=x', 'then=ready', 'next=x', 'status=done'),
                     ('wait', str(self.n), 'source=1', 'key=a', 'ref=x', 'then=ready', 'next=x', 'next=y'),
                     ('event', str(self.source), 'a', '--kind', 'delivery')):
            with self.subTest(args=args):
                self.assertNotEqual(self.cli(*args)[0], 0)
        self.assertEqual(self.count(), 0)

    def test_a_completed_source_has_a_scoped_inbox_for_a_held_receipt_P1649(self):
        source, target = str(self.source), str(self.n)
        binding = self.wait()['event']
        self.ok('claim', target, '--as', 'inspector')
        held = self.deliver('--as', 'lead', '--if-event', self.deliver(apply=False)['revision'],
                            '--bindings', 'none')
        self.ok('tell', source, 'Check the draft', '--as', 'checker')
        self.ok('tell', '@lead', 'Other review', '--as', 'checker')
        # An old board has a finished, unclaimed source with unread mail.
        self.ok('set', source, 'status=done', 'status_reason=Released')
        self.ok('release', target, '--as', 'inspector')
        plan = self.deliver('--as', 'lead', apply=False)
        self.assertEqual(plan['receipt'], held['receipt'])
        apply = ['deliver', source, 'key=rc 35', 'proof=release manifest at 51', 'refs=abc1',
                 '--apply', '--if-event', plan['revision'], '--bindings', binding, '--as', 'lead']
        self.assertIn('inbox --finished', self.bad(*apply))
        self.assertEqual(plan.get('source_mail'), dict(finished=self.source, reader='lead'))
        self.assertIn('inbox --finished', self.ok('deliver', source, 'key=rc 35', '--as', 'lead'))
        review = ['inbox', '--finished', source, '--full']
        self.assertIn('Check the draft', self.ok(*review, '--peek', '--as', 'lead'))
        self.assertIn('Check the draft', self.ok(*review, '--as', 'someone-else'))
        self.assertIn('unread', self.bad(*apply))
        self.assertEqual(self.row()['stage'], 'integration')
        page = json.loads(self.ok(*review, '--as', 'lead', '--json'))
        self.assertEqual([item['text'] for item in page['mail']], ['Check the draft'])
        self.assertEqual(json.loads(self.ok(*review, '--as', 'lead', '--json'))['mail'], [])
        self.assertIn('Other review', self.ok('inbox', '--as', 'lead'))
        result = json.loads(self.ok(*apply, '--json'))
        self.assertEqual((result['receipt'], result['advanced']), (held['receipt'], [self.n]))
        self.assertEqual(self.status(self.source), 'done')
        self.assertEqual(self.sql('SELECT 1 FROM claims WHERE ws_id=?', self.source), [])

    def test_recover_mail_with_or_without_past_holders_P1649(self):
        for history in ('never claimed', 'returned to queue', 'expired claim'):
            with self.subTest(history=history):
                n = str(self.ws('Release'))
                if history != 'never claimed':
                    self.ok('claim', n, '--as', 'maker')
                    self.ok('tell', n, 'Already read', '--as', 'reviewer')
                    self.ok('inbox', '--as', 'maker', '--full')
                    if history == 'returned to queue':
                        self.ok('release', n, '--as', 'maker')
                    else:
                        self.d.execute("UPDATE claims SET until='2022-01-01T00:00:00Z' WHERE ws_id=?", (n,))
                        self.d.commit()
                self.ok('tell', n, 'Review the manifest', '--as', 'reviewer')
                self.ok('set', n, 'status=done', 'status_reason=Already shipped')
                self.assertIn('--finished', self.bad('deliver', n, 'key=batch', 'proof=manifest',
                                                      'refs=abc', '--apply', '--as', 'lead'))
                rows = json.loads(self.ok('inbox', '--finished', n, '--full', '--as', 'lead', '--json'))
                self.assertEqual([row['text'] for row in rows['mail']], ['Review the manifest'])
                self.assertTrue(self.deliver('--as', 'lead', source=n, key='batch', refs='abc',
                                             proof='manifest')['receipt'])

    def test_finished_mail_reads_each_page_in_full_and_keeps_the_old_chain_closed(self):
        from trk import mail
        n = str(self.source)
        for text in ('first', 'second'):
            self.ok('tell', n, text, '--as', 'iris')
        self.ok('set', n, 'status=done', 'status_reason=Released')
        read = ['inbox', '--finished', n, '--as', 'lead']
        self.usage(*read)
        self.usage(*read, 'e7', '--full')
        self.usage('inbox', '--finished', '42' * 100, '--full', '--as', 'lead')
        read.extend(['--full', '--json'])
        with mock.patch.object(mail, 'PAGE', 1):
            self.assertEqual([r['text'] for r in json.loads(self.ok(*read))['mail']], ['first'])
            self.assertIn('unread', self.bad('deliver', n, 'key=rc 35', 'proof=manifest', '--apply', '--as', 'lead'))
            self.assertEqual([r['text'] for r in json.loads(self.ok(*read))['mail']], ['second'])
        self.assertNotIn('source_mail', self.deliver('--as', 'lead', apply=False))
        self.assertEqual(json.loads(self.ok(*read))['mail'], [])
        self.assertEqual(self.status(self.source), 'done')

    def test_finished_mail_respects_visibility_and_a_reopen(self):
        for restriction in ('status=closed', 'status=in_progress', 'data_class=customer_pii', 'comms_rules=No copies'):
            with self.subTest(restriction=restriction):
                n = str(self.ws('Draft'))
                self.ok('tell', n, 'unpublished', '--as', 'iris')
                self.ok('set', n, 'status=done', 'status_reason=Reviewed')
                self.ok('set', n, restriction, 'status_reason=Changed')
                error = self.bad('inbox', '--finished', n, '--as', 'lead', '--full')
                self.assertNotIn('unpublished', error)
                if restriction == 'status=closed':
                    self.assertIn('@NAME', self.bad('tell', n, 'Late', '--as', 'iris'))
                if restriction == 'status=in_progress':
                    self.ok('claim', n, '--as', 'iris-two')
                    self.assertIn('unpublished', self.ok('inbox', '--as', 'iris-two', '--full'))

    def test_a_failed_display_does_not_take_a_finished_message(self):
        from trk import mail
        n = str(self.source)
        self.ok('tell', n, 'Confirm delivery', '--as', 'iris')
        self.ok('set', n, 'status=done', 'status_reason=Reviewed')
        read = ['inbox', '--finished', n, '--full', '--as', 'lead']
        with mock.patch.object(mail, 'show', side_effect=cli.TrkError('interrupted')):
            self.assertIn('interrupted', self.bad(*read))
        self.assertIn('Confirm delivery', self.ok(*read))

    def test_read_before_guarded_finish_and_address_late_mail_by_name_P1649(self):
        n = str(self.source)
        self.ok('claim', n, '--as', 'lead')
        self.ok('tell', n, 'Review this', '--as', 'checker')
        self.bad('inbox', '--finished', n, '--full', '--as', 'lead')
        done = ['done', n, 'Manifest passed', '--actor', 'lead', '--if-event',
                json.loads(self.ok('brief', n, '--as', 'lead', '--json'))['revision']]
        self.assertIn('unread', self.bad(*done))
        self.assertIn('Review this', self.ok('inbox', '--full', '--as', 'lead'))
        self.ok(*done)
        self.assertIn('@NAME', self.bad('tell', n, 'One more check', '--as', 'checker'))
        self.assertNotIn('Review this', self.ok('inbox', '--finished', n, '--full', '--as', 'lead'))
        self.ok('tell', '@lead', 'One more check', '--as', 'checker')
        self.assertIn('One more check', self.ok('inbox', '--as', 'lead'))

    def test_source_revision_and_unread_stop_message_both_guard_apply(self):
        self.wait()
        self.ok('claim', str(self.source), '--as', 'lead')
        seen = self.deliver(apply=False)
        self.assertIn('revision', seen)
        self.ok('tell', str(self.source), 'Stop release', '--as', 'worker')
        args = ['deliver', str(self.source), 'key=rc 35', 'proof=ok', 'refs=abc1', '--apply', '--as', 'lead']
        count = self.count()
        self.assertIn('changed', self.bad(*args, '--if-event', seen['revision']))
        self.assertIn('unread', self.bad(*args))
        self.assertEqual(self.count(), count)
        self.assertEqual(self.row()['stage'], 'integration')
        self.assertIn('Stop release', self.ok('inbox', '--as', 'lead', '--full'))
        latest = self.deliver(apply=False)['revision']
        self.assertEqual(self.deliver('--as', 'lead', '--if-event', latest)['advanced'], [self.n])

    def test_new_wait_on_same_ref_cannot_join_an_already_reviewed_delivery(self):
        known = self.wait()
        preview = self.deliver(apply=False)
        self.assertEqual(preview.get('bindings'), [known['event']])
        later = self.ws('Registered later')
        self.wait(later)
        committed = self.deliver('--if-event', preview['revision'], '--bindings', known['event'])
        self.assertEqual(committed['advanced'], [self.n])
        self.assertEqual(committed['pending'][0]['reason'], 'not in preview')
        self.assertEqual(self.row(later)['stage'], 'integration')
        self.assertEqual(self.deliver()['advanced'], [later])

    def test_unread_source_mail_survives_a_missing_claim_P1578(self):
        for state in ('unclaimed', 'released'):
            with self.subTest(source=state):
                self.source = self.ws('Ship ' + state)
                source, target = str(self.source), self.ws('Inspect ' + state)
                binding = self.wait(target)['event']
                if state == 'released':
                    self.ok('claim', source, '--as', 'lead')
                    self.ok('claim', str(target), '--as', 'tester')
                    previous = self.deliver('--as', 'lead', proof='ok')
                    self.assertEqual(previous['advanced'], [])
                    self.ok('release', str(target), '--as', 'tester')
                self.ok('tell', source, 'Stop release', '--as', 'worker')
                if state == 'released':
                    self.ok('release', source, '--as', 'lead')
                preview = self.deliver(apply=False, proof='ok')
                count = self.count()
                args = ['deliver', source, 'key=rc 35', 'refs=abc1', 'proof=ok', '--apply', '--as', 'lead']
                self.assertIn('unread', self.bad(*args, '--if-event', preview['revision'], '--bindings', binding))
                self.assertEqual((self.count(), self.row(target)['stage']), (count, 'integration'))
                assignment = json.loads(self.ok('claim', source, '--as', 'lead', '--brief', '--json'))
                self.assertIn('Stop release', self.ok('inbox', '--as', 'lead', '--peek'))
                self.assertIn('unread', self.bad(*args))
                self.ok('inbox', '--as', 'lead', '--full')
                if state == 'released':
                    self.assertIn('reused name', self.bad('release', source, '--as', 'lead'))
                self.ok('release', source, '--as', 'lead', '--if-event', assignment['revision'])
                self.ok('tell', source, 'My own note', '--as', 'lead')
                retry = self.deliver('--as', 'lead', proof='ok')
                self.assertEqual(retry['advanced'], [target])
                if state == 'released':
                    self.assertEqual(retry['receipt'], previous['receipt'])

    def test_an_open_source_dependency_blocks_only_until_resolved_P1578(self):
        blocker = self.ws('Release prerequisite')
        self.ok('add', 'dep', str(self.source), 'blocked_by_ws=' + str(blocker))
        self.wait()
        count = self.count()
        self.assertIn('dependency', self.bad('deliver', str(self.source), 'key=rc 35',
                                              'refs=abc1', 'proof=ok', '--apply'))
        self.assertEqual((self.count(), self.row()['stage']), (count, 'integration'))
        self.ok('done', str(blocker), 'Passed')
        self.assertEqual(self.deliver()['advanced'], [self.n])

    def test_unresolved_source_decision_blocks_release(self):
        self.wait()
        self.ins('approvals', ws_id=self.source, item='Ship it', status='pending')
        self.assertIn('approval', self.bad('deliver', str(self.source), 'key=rc 35',
                                          'refs=abc1', 'proof=ok', '--apply'))
        self.assertEqual(self.row()['stage'], 'integration')

    def test_manual_areas_cannot_be_auto_started_P1578(self):
        with mock.patch.dict(os.environ, TRK_MANUAL_READY_AREAS='prototype,trial'):
            for area in ('prototype', 'trial'):
                with self.subTest(area=area):
                    n = self.ws('Approval first', plan_area=area)
                    self.wait(n, ref=area)
                    self.assertEqual(self.deliver(refs=area)['advanced'], [])
                    self.assertEqual(self.row(n)['stage'], 'integration')
                    self.assertIn('manual', next(v['reason'] for v in self.deliver(refs=area)['pending'] if v['ticket'] == n))
            self.wait()
            self.assertEqual(self.deliver()['advanced'], [self.n])
            review = self.ws('Return for review', plan_area='prototype')
            self.wait(review, 'decision', 'review', extra=('on=Person',))
            self.assertEqual(self.deliver(refs='review')['advanced'], [review])

    def test_only_an_explicit_board_address_requests_a_message(self):
        self.wait(after='playtest', extra=('on=@Reviewer',))
        self.wait(self.ws('Person'), 'decision', 'person', extra=('on=Person',))
        for apply in (False, True, True):
            self.deliver(refs='abc1,person', apply=apply)
            view = self.ok('inbox', '--as', 'Reviewer', '--peek', '--json')
            self.assertEqual(len(json.loads(view)['mail']), int(apply))
            if apply:
                self.assertIn('#%d' % self.n, view)
            self.assertNotIn('release manifest', view)
            self.assertEqual(json.loads(self.ok('inbox', '--as', 'Person', '--peek', '--json'))['mail'], [])
        self.assertNotIn('release manifest', self.ok('export', '--redact'))
        self.usage('wait', str(self.ws('Invalid')), 'source=%d' % self.source, 'key=other', 'ref=jj',
                   'then=playtest', 'on=@not valid', 'next=Inspect')

    def test_apply_is_atomic(self):
        self.wait()
        n = self.ws('Second')
        self.wait(n)
        before = self.count()
        update = cli.update_row

        def fail(db, table, rid, *args, **kw):
            if table == 'workstreams' and rid == n:
                raise cli.TrkError('injected')
            return update(db, table, rid, *args, **kw)
        with mock.patch.object(cli, 'update_row', side_effect=fail):
            self.assertIn('injected', self.bad('deliver', str(self.source), 'key=rc 35', 'refs=abc1', 'proof=log', '--apply'))
        self.assertEqual(self.count(), before)
        self.assertEqual(self.row()['stage'], 'integration')
        self.assertEqual(self.deliver()['advanced'], [self.n, n])
