"""A result belongs to one task and one version of a fact. Temporary boards only."""
import json
import shlex

from tests.test_facts import Base, cli
from trk import learning, reads


class Lessons(Base):
    def setUp(self):
        super().setUp()
        self.source = self.ws('Checkout formats')
        self.target = self.ws('Checkout retries')
        self.fact = self.save('A repeated payment needs a stable key', 'Checkout', 'learned', 'Replay 7', 'ws=%d' % self.source)

    def record(self, target, outcome='applied', proof='Trial 9', fact=None):
        return json.loads(self.ok('lesson', str(target), 'f%d' % (fact or self.fact), outcome, 'proof=' + proof, '--as', 'worker', '--json'))

    def summary(self, *ids):
        return json.loads(self.ok('lesson', 'summary', *map(str, ids), '--json'))['lessons']

    def report(self, target, name='worker', outcome='applied', proof='First try'):
        brief = json.loads(self.ok('brief', str(target), '--as', name, '--json'))
        line = brief['lesson_command'].replace('<outcome>', outcome).replace('<observation and evidence>', proof)
        words = shlex.split(line)
        return words[words.index('lesson'):] + ['--json']

    def test_late_reports_do_not_replace_a_current_contradiction_P1606(self):
        for change in ('new holder', 'owner correction', 'other note'):
            with self.subTest(change=change):
                target = self.ws('Checkout revision')
                stale = self.report(target)
                holder = 'reviewer' if change == 'new holder' else 'worker'
                if change == 'new holder':
                    self.ok('claim', str(target), '--as', holder)
                bad = self.report(target, holder, 'contradicted', 'Two charges')
                receipt = json.loads(self.ok(*bad))
                if change == 'other note':
                    self.ok('event', str(target), 'Further test')
                self.assertEqual(self.cli(*stale)[0], 1)
                row, = [r for r in self.summary(self.fact)[0]['results'] if r['target'] == target]
                self.assertEqual((row['outcome'], row['ref']), ('contradicted', receipt['ref']))
                self.assertTrue(json.loads(self.ok(*bad))['duplicate'])
                confirmed = self.report(target, holder, 'applied', 'Second try after repair')
                self.assertFalse(json.loads(self.ok(*confirmed))['duplicate'])
                self.assertTrue(json.loads(self.ok(*bad))['duplicate'])
                row, = [r for r in self.summary(self.fact)[0]['results'] if r['target'] == target]
                self.assertEqual(row['proof'], 'Second try after repair')

    def test_lessons_check_ownership_even_with_a_fresh_revision(self):
        self.ok('claim', str(self.target), '--as', 'worker')
        wrong = self.report(self.target)
        wrong[wrong.index('worker')] = 'other'
        self.assertEqual(self.cli(*wrong)[0], 1)
        self.assertFalse(self.summary())
        self.assertEqual(self.cli('lesson', 'summary', '--if-event', 'e1')[0], 64)
        self.assertIn('--if-event', self.report(self.target))

    def test_worker_claim_returns_the_existing_brief_with_pending_mail_and_learnings(self):
        self.record(self.ws('Checkout cache'), 'contradicted', 'A stale key failed')
        self.ok('tell', str(self.target), 'A new checkout case', '--as', 'lead')
        claimed = json.loads(self.ok('claim', str(self.target), '--as', 'worker', '--brief', '--json'))
        fresh = json.loads(self.ok('brief', str(self.target), '--as', 'worker', '--json'))
        self.assertEqual(claimed, fresh)
        self.assertEqual(claimed['claim']['holder'], 'worker')
        self.assertEqual(claimed['lessons'][0]['source'], self.source)
        self.assertIn('lesson %d f%d ' % (self.target, self.fact), claimed['lesson_command'])
        self.assertTrue(claimed['lesson_command'].endswith('--as worker'))
        self.assertIn('contradicted', claimed['lessons'][0]['last'])
        self.assertIn('A new checkout case', claimed['inbox']['mail'][0]['preview'])
        self.ok('release', str(self.target), '--as', 'worker')
        self.ok('set', str(self.target), 'priority=P1')
        text = self.ok('claim', '--next', '--brief', '--as', 'new-worker')
        self.assertIn('A new checkout case', text)
        self.assertIn('claim: new-worker', text)
        self.assertIn('Replay 7', text)

    def test_distinct_targets_and_corrections_keep_their_evidence(self):
        first = self.record(self.target)
        self.assertEqual(self.record(self.target)['ref'], first['ref'])
        changed = self.record(self.target, 'contradicted', 'Retry created two charges')
        self.assertEqual(self.record(self.target)['ref'], first['ref'], 'an old replay must not undo the correction')
        self.record(self.source)
        self.record(self.ws('Checkout cache'), 'unclear', 'Clock stopped')
        events = self.d.execute("SELECT * FROM events WHERE kind='lesson'").fetchall()
        self.assertEqual(len(events), 4)
        self.assertEqual((events[0]['actor'], events[0]['ws_id']), ('worker', self.target))
        self.assertEqual(json.loads(events[0]['text'])['fact'], self.fact)
        row, = self.summary()
        self.assertEqual(row['other_targets'], {'applied': 0, 'contradicted': 1, 'unclear': 1})
        self.assertEqual(row['source_result'], 'applied')
        results = self.summary(self.fact)[0]['results']
        self.assertEqual({x['ref'] for x in results}, {changed['ref'], 'e%d' % events[2]['id'], 'e%d' % events[3]['id']})
        self.assertIn('Retry created two charges', self.ok('lesson', 'summary', 'f%d' % self.fact))
        self.assertEqual(self.n('facts'), 1)
        self.assertEqual(self.n('events'), 4)
        self.assertEqual(json.loads(self.ok('learn', '--json')), {'proposals': []})

    def test_one_brief_shows_only_its_current_learned_facts_and_bounded_proof(self):
        ref = self.record(self.target, 'contradicted', 'Different result')['ref']
        self.save('Menus use short labels', 'Checkout', 'decided', 'Do not include')
        self.save('Backups need space', 'Sync', 'learned', 'Unrelated')
        self.save('A refund needs the original receipt', 'Checkout', 'learned', '<tag>\n' + 'a' * 180)
        w = self.d.execute('SELECT * FROM workstreams WHERE id=?', (self.target,)).fetchone()
        few, _ = reads.strong_facts(self.d, w)
        rows = learning.for_brief(self.d, self.target, few)
        self.assertEqual(len(rows), 2)
        selected = next(x for x in rows if x['fact'] == self.fact)
        self.assertEqual((selected['ref'], selected['proof']), (ref, 'Replay 7'))
        self.assertIn('contradicted', selected['last'])
        self.assertNotIn('<tag>', str(rows))
        self.assertLessEqual(max(len(x['proof']) for x in rows), 120)
        actual = json.loads(self.ok('brief', str(self.target), '--json'))
        self.assertEqual(actual['lessons'], rows)
        self.assertNotIn('lesson', [e['kind'] for e in actual['notes']])
        text = self.ok('brief', str(self.target))
        self.assertIn('contradicted', text)
        self.assertIn('Replay 7', text)
        self.assertNotIn('Do not include', text)
        self.assertNotIn('Different result', self.ok('export', '--redact', '--json'))
        self.ok('fact', 'retire', str(self.fact), 'why=updated')
        self.assertEqual(len(learning.for_brief(self.d, self.target, few)), 1)

    def test_replacement_cannot_inherit_a_result_or_accept_a_stale_write(self):
        self.record(self.target)
        new = self.save('Use a stable payment key', 'Checkout', 'learned', 'New trial', 'replaces=%d' % self.fact)
        self.assertEqual(self.summary(), [])
        self.assertEqual(self.summary(new)[0]['results'], [])
        self.assertEqual(self.cli('lesson', str(self.target), str(self.fact), 'applied', 'proof=old')[0], 1)
        self.ok('fact', 'retire', str(new), 'why=gone')
        self.assertEqual(self.cli('lesson', str(self.target), str(new), 'applied', 'proof=gone')[0], 1)

    def test_private_sources_and_targets_cannot_leak_or_give_credit(self):
        self.record(self.target, proof='Withdrawn evidence')
        rows = [dict(r) for r in self.d.execute('SELECT * FROM facts')]
        self.ok('set', str(self.target), 'comms_rules=restricted')
        self.assertEqual(self.summary(), [])
        self.assertIsNone(learning.for_brief(self.d, self.source, rows)[0]['last'])
        self.assertEqual(learning.for_brief(self.d, self.target, rows), [])
        for private in [self.target, self.ws(parked=1), self.ws(status='parked'), self.ws(boundary_ok=0), self.ws(data_class='hr'),
                        self.ws(status='done'), self.ws(status='closed')]:
            self.assertEqual(self.cli('lesson', str(private), str(self.fact), 'applied', 'proof=trial')[0], 1)
        self.ok('set', str(self.source), 'comms_rules=restricted')
        self.assertEqual(learning.visible_facts(self.d, rows), [])
        hidden = json.loads(self.ok('brief', str(self.target), '--json'))
        self.assertNotIn('lessons', hidden)
        self.assertNotIn('lesson_command', hidden)
        self.assertEqual(learning.for_brief(self.d, self.ws(), rows), [])
        self.assertEqual(self.cli('lesson', 'summary', str(self.fact))[0], 1)
        self.assertEqual(self.cli('lesson', str(self.ws()), str(self.fact), 'applied', 'proof=trial')[0], 1)

    def test_completed_source_and_a_new_target_remain_distinct(self):
        self.ok('done', str(self.source), 'Tested')
        self.record(self.target)
        another = self.ws('Checkout totals')
        self.record(another, 'contradicted', 'Net total wrong')
        self.record(self.target, 'applied', 'Confirmation run')
        row, = self.summary()
        self.assertEqual(row['other_targets'], dict(applied=1, contradicted=1, unclear=0))
        facts = list(self.d.execute('SELECT * FROM facts'))
        self.assertIn('contradicted', learning.for_brief(self.d, self.target, facts)[0]['last'])

    def test_worker_brief_shows_one_visible_counterexample_P1619(self):
        art = self.save('A short canopy frames the clock', 'Sync', 'learned', 'Station pair 3',
                        'ws=%d' % self.ws('Station design'))
        for axis, fact, title, original, proof in (
            ('lighting', art, 'Check the canopy and clock', 'Station pair 3', 'Clock lost at dusk. Camera also moved.'),
            ('retry', self.fact, 'Checkout timeout', 'Replay 7', 'Two charges after timeout. Token changed.'),
        ):
            with self.subTest(axis=axis):
                reader = str(self.ws(title))
                past = self.ws('Second trial')
                bad = self.record(past, 'contradicted', proof, fact)
                good = self.record(self.ws('Third trial'), 'applied', 'Separate success', fact)
                before = list(self.d.iterdump())
                row, = json.loads(self.ok('brief', reader, '--json'))['lessons']
                text = self.ok('brief', reader)
                self.assertEqual((row['proof'], row['ref']), (original, good['ref']))
                self.assertEqual(row.get('counterexample'), dict(target=past, ref=bad['ref'], proof=proof))
                for word in (original, good['ref'], 'contradicted on #%d' % past, bad['ref'], proof):
                    self.assertIn(word, text)
                self.assertEqual(list(self.d.iterdump()), before)
                self.ok('set', str(past), 'comms_rules=restricted')
                for args in ((), ('--json',)):
                    hidden = self.ok('brief', reader, *args)
                    self.assertNotIn(proof, hidden)
                    self.assertNotIn('contradicted on', hidden)
                    self.assertIn(good['ref'], hidden)

    def test_clipped_counterexample_points_to_review_before_reuse(self):
        witness = self.ws('Timing check')
        proof = 'Side view. ' + 'Early press. ' * 10 + 'Overhead shows the turn began before the signal.'
        self.record(witness, 'contradicted', proof)
        target, command = str(self.target), 'lesson summary f%d' % self.fact
        brief = json.loads(self.ok('brief', target, '--json'))
        pointers = [c for c in brief['more'] if c.endswith(command)]
        self.assertEqual(len(pointers), 1)
        pointer, = pointers
        self.assertIn(pointer, self.ok('brief', target))
        self.assertNotIn('Overhead', str(brief))
        self.assertIn('Overhead', self.ok(*shlex.split(command)))
        self.record(witness, 'contradicted', 'Short result')
        self.assertNotIn(command, self.ok('brief', target))
        self.record(witness, 'contradicted', proof + ' Check twice.')
        self.ok('park', str(witness), 'paused')
        self.assertNotIn(command, self.ok('brief', target, '--json'))

    def test_only_the_latest_current_counterexample_is_visible(self):
        reader = str(self.target)
        first, second = self.ws('First trial'), self.ws('Second trial')
        self.record(first, 'contradicted', 'Earlier evidence')
        self.record(second, 'contradicted', '<tag>\n' + 'x' * 180)
        row, = json.loads(self.ok('brief', reader, '--json'))['lessons']
        self.assertEqual(row.get('counterexample', {}).get('proof'), '‹tag> ' + 'x' * 113 + '…')
        self.assertNotIn('Earlier evidence', self.ok('brief', reader))
        self.record(second, 'unclear', 'Clock stopped')
        self.assertIn('Earlier evidence', self.ok('brief', reader))
        self.ok('park', str(first), 'paused')
        for fields in (dict(data_class='hr'), dict(boundary_ok=0), dict(status='parked')):
            hidden = self.ws(**fields)
            self.ins('events', kind='lesson', ws_id=hidden,
                     text=json.dumps(dict(fact=self.fact, outcome='contradicted', proof='Hidden evidence')))
        self.ins('events', kind='lesson', ws_id=99999,
                 text=json.dumps(dict(fact=self.fact, outcome='contradicted', proof='Missing ticket')))
        row, = json.loads(self.ok('brief', reader, '--json'))['lessons']
        self.assertNotIn('counterexample', row)
        self.assertIn('unclear', row['last'])
        self.assertNotIn('contradicted on', self.ok('brief', reader))

    def test_require_proof_and_ignore_ordinary_or_malformed_events(self):
        self.assertEqual(self.summary(), [])
        text = json.dumps(dict(fact=self.fact, outcome='applied', proof='copied'))
        self.ok('event', str(self.target), text)
        self.assertEqual(self.cli('event', str(self.target), text, '--kind', 'lesson')[0], 1)
        for data in ['{', '[]', '{"fact": true, "outcome": "applied", "proof": "fake"}']:
            self.ins('events', kind='lesson', ws_id=self.target, text=data)
        self.assertEqual(self.summary(), [])
        decided = self.save('Items use metric units')
        before = self.n('events')
        for args in [(str(self.fact), 'unknown', 'proof=trial'), (str(self.fact), 'applied', 'proof= '),
                     (str(self.fact), 'applied'), (str(decided), 'applied', 'proof=trial')]:
            self.assertNotEqual(self.cli('lesson', str(self.target), *args)[0], 0)
        self.assertEqual(self.n('events'), before)

    def test_unlinked_fact_does_not_prove_transfer(self):
        fid = self.save('Events arrive out of order', 'Sync', 'learned', 'Test 8')
        self.record(self.target, fact=fid)
        row, = self.summary()
        self.assertEqual(row['unlinked'], 1)
        self.assertEqual(sum(row['other_targets'].values()), 0)
        self.assertIn('applied 1', self.ok('lesson', 'summary'))
