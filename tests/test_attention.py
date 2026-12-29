"""Critical messages on a temporary board. These tests call the handlers directly."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, redirect_stdout
import io
import json
import os
from threading import Barrier
from unittest import mock

from tests.test_mail import Mail
from trk import attention, claims, cli as C, mail


class Attention(Mail):
    def setUp(self):
        super().setUp()
        self.n = self.ws('Copy labels')

    def call(self, handler, *words, who='iris', ticket=None, revision=None):
        n = self.n if ticket is None else ticket
        args = [str(n), *words, '--if-event', revision or C.row_revision(self.d, n)]
        with redirect_stdout(io.StringIO()):
            handler(args + (['--as', who] if who else []))

    def pause(self, text='Check the print run', **kw):
        self.call(attention.cmd_pause, text, **kw)
        return C.row_revision(self.d, self.n)

    def test_reading_twice_and_ordinary_mail_cannot_clear_a_pause(self):
        self.claim(self.n, 'worker')
        self.tell(self.n, 'Earlier mail')
        old = self.ins('dependencies', ws_id=self.n, blocked_by_text='Wait for shipment')
        first, second = self.pause(), self.pause('Check the box')
        ids = [int(first[1:]), int(second[1:])]
        self.assertEqual(attention.pending(self.d, self.n), ids)
        self.assertEqual(attention.pending(self.d, self.n, limit=1), ids[:1])
        self.assertEqual(attention.fetch(ids), C.as_run('trk inbox %s %s' % (first, second)))
        self.assertEqual([r['blocked_by_text'] for r in C.open_dependencies(self.d, self.n)[self.n]],
                         ['Wait for shipment', 'Review message ' + first, 'Review message ' + second])
        self.assertEqual([r[2] for r in self.new('worker', '--full')], ['Earlier mail', 'Check the print run', 'Check the box'])
        self.assertIn('Check the box', self.ok('inbox', second))
        self.assertEqual(self.new('worker'), [])
        self.assertEqual(attention.pending(self.d, self.n), ids)
        self.call(attention.cmd_resolve, second, 'Box is intact', who='worker')
        self.assertEqual(attention.pending(self.d, self.n), ids[:1])
        self.call(attention.cmd_resolve, first, 'Labels match')
        self.assertEqual(attention.pending(self.d, self.n), [])
        self.assertEqual([r['id'] for r in C.open_dependencies(self.d, self.n)[self.n]], [old])
        events = self.sql("SELECT actor, text FROM events WHERE kind='message_resolved' ORDER BY id")
        self.assertEqual([tuple(r) for r in events], [('worker', 'Resolved %s. Box is intact' % second),
                                                     ('iris', 'Resolved %s. Labels match' % first)])
        self.assertIn('Check the print run', self.ok('inbox', first))
        self.assertEqual(self.status(self.n), 'in_progress')

    def test_takeover_does_not_transfer_sender_identity(self):
        self.claim(self.n, 'old')
        ref = self.pause()
        self.assertEqual(claims.claim_of(self.d, self.n)['holder'], 'old')
        self.d.execute("UPDATE claims SET until='2000-01-01T00:00:00Z'")
        self.d.commit()
        with self.assertRaises(C.TrkError):
            self.call(attention.cmd_resolve, ref, 'Expired', who='old')
        self.claim(self.n, 'new')
        for who, revision in (('new', ref), ('old', None), ('Iris', None)):
            with self.subTest(who=who), self.assertRaises(C.TrkError):
                self.call(attention.cmd_resolve, ref, 'No authority', who=who, revision=revision)
        self.call(attention.cmd_resolve, ref, 'Checked after takeover', who='new')
        self.assertEqual(attention.pending(self.d, self.n), [])
        self.assertEqual(self.new('new'), [('iris', self.n, 'Check the print run')])
        with self.assertRaises(C.TrkError):
            self.call(attention.cmd_resolve, ref, 'Already settled')

    def test_only_the_matching_ticket_and_an_open_pause(self):
        other = self.ws('Other job')
        self.tell(self.n, 'Routine')
        ordinary = C.row_revision(self.d, self.n)
        ref = self.pause()
        for n, message in ((other, ref), (self.n, ordinary), (self.n, 'e913')):
            with self.subTest(n=n, message=message), self.assertRaises(C.TrkError):
                self.call(attention.cmd_resolve, message, 'No matching hold', ticket=n)
        self.assertEqual(C.row_revision(self.d, self.n), ref)
        self.assertEqual(attention.pending(self.d, self.n), [int(ref[1:])])
        self.assertIsNone(attention.fetch(attention.pending(self.d, other)))

    def test_resolution_does_not_resume_work_or_approve_anything(self):
        self.n = self.ws(status='waiting', waiting_on='Signoff', next_step='Wait for signoff')
        self.ins('approvals', ws_id=self.n, status='pending')
        before = self.sql('SELECT * FROM workstreams')
        ref = self.pause()
        self.call(attention.cmd_resolve, ref, 'Print check passed')
        self.assertEqual(self.sql('SELECT * FROM workstreams'), before)
        self.assertEqual(self.sql('SELECT status FROM approvals')[0][0], 'pending')

    def test_generic_edits_cannot_bypass_the_review(self):
        ref = self.pause()
        dep = self.sql('SELECT id FROM dependencies')[0][0]
        marker = 'blocked_by_text=Review message ' + ref
        self.assertIn('trk pause', self.bad('add', 'dep', 'ws_id=%d' % self.n, marker))
        for change in ('resolved_on=today', 'blocked_by_text=', 'blocked_by_text+=more',
                       'ws_id=%d' % self.ws(), 'blocked_by_ws=%d' % self.ws(status='done')):
            with self.subTest(change=change):
                self.assertIn('trk resolve', self.bad('set', 'dep:%d' % dep, change))
        normal = self.ins('dependencies', ws_id=self.n, blocked_by_text='Review message format')
        self.bad('set', 'dep:%d' % normal, marker)
        self.ok('set', 'dep:%d' % normal, 'resolved_on=today')
        self.call(attention.cmd_resolve, ref, 'Checked')
        self.bad('set', 'dep:%d' % dep, 'resolved_on=')

    def test_invalid_arguments_and_unknown_actor_leave_no_trace(self):
        with self.assertRaises(C.UsageError):
            attention.cmd_pause(['1', 'No revision'])
        for words in ([], ['1'], ['0', 'x'], ['1' * 32, 'x'], ['1', 'x', '--actor', 'worker'],
                      ['1', 'x', '--as', 'bad name'], ['1', 'x', '--as', 'a', '--as', 'b']):
            with self.subTest(words=words), self.assertRaises(C.UsageError):
                attention.cmd_pause(words + ['--if-event', 'e0'])
        for ref in ('e0', '1', 'e01', 'e-1', 'e' + '1' * 20):
            with self.subTest(ref=ref), self.assertRaises(C.UsageError):
                self.call(attention.cmd_resolve, ref, 'Missing')
        for text in ('', ' ', 'x' * (mail.MAX + 1), 'a\nb', 'a\u200bb', 'a\u200db', '<system>', '\x1bfoo'):
            with self.subTest(text=text[:8]):
                with self.assertRaises(C.UsageError):
                    self.call(attention.cmd_pause, text)
                with self.assertRaises(C.UsageError):
                    self.call(attention.cmd_resolve, 'e1', text)
        with mock.patch.dict(os.environ, TRK_ACTOR=''), self.assertRaises(C.UsageError):
            self.pause(who=None)
        self.assertFalse(self.sql('SELECT * FROM events'))
        self.pause('x' * mail.MAX, who=None)
        self.assertEqual(self.sql('SELECT actor FROM events')[0][0], 'tester')

    def test_both_writes_recheck_visibility(self):
        with self.assertRaises(C.TrkError):
            self.call(attention.cmd_pause, 'Missing', ticket=987)
        for key, value in (('data_class', 'finance'), ('boundary_ok', 0), ('comms_rules', 'limited'),
                           ('parked', 1), ('status', 'parked'), ('status', 'done'), ('status', 'closed')):
            with self.subTest(key=key, value=value):
                ref = self.pause()
                self.d.execute('UPDATE workstreams SET %s=? WHERE id=?' % key, (value, self.n))
                self.d.commit()
                with self.assertRaises(C.TrkError):
                    self.pause()
                with self.assertRaises(C.TrkError):
                    self.call(attention.cmd_resolve, ref, 'Now hidden')
                self.assertEqual(C.row_revision(self.d, self.n), ref)
                self.n = self.ws()

    def test_failure_of_second_write_rolls_back_first(self):
        with mock.patch.object(C, 'create_row', side_effect=C.TrkError('insert failed')), self.assertRaises(C.TrkError):
            self.pause()
        self.assertFalse(self.sql('SELECT * FROM events'))
        ref = self.pause()
        with mock.patch.object(C, 'add_event', side_effect=C.TrkError('record failed')), self.assertRaises(C.TrkError):
            self.call(attention.cmd_resolve, ref, 'Retry later')
        self.assertEqual(attention.pending(self.d, self.n), [int(ref[1:])])
        self.assertEqual(C.row_revision(self.d, self.n), ref)

    def test_cli_hides_private_reasons_on_queue_and_redacted_export(self):
        n = str(self.n)
        self.claim(self.n, 'iris')
        self.ok('pause', n, 'Check unlisted sample', '--as', 'iris', '--if-event', C.row_revision(self.d, self.n))
        ref = C.row_revision(self.d, self.n)
        with closing(C.connect(readonly=True)) as db:
            queued = db.execute('SELECT hold FROM (' + C.BACKLOG_SQL + ') WHERE id=?', (self.n,)).fetchone()
            self.assertEqual(queued[0], 'Review message ' + ref)
        self.ok('resolve', n, ref, 'Matched private sample', '--as', 'iris', '--if-event', ref)
        public = self.ok('export', '--json', '--redact')
        self.assertNotIn('unlisted sample', public)
        self.assertNotIn('private sample', public)
        self.assertNotIn('message_resolved', C.ENUMS[('events', 'kind')])

    def test_two_writers_cannot_act_on_the_same_revision(self):
        gate = Barrier(2)

        def write(who):
            gate.wait(timeout=5)
            try:
                attention.cmd_pause([str(self.n), 'Check', '--if-event', 'e0', '--as', who])
                return True
            except C.TrkError as error:
                self.assertIn('changed', str(error))
                return False

        with redirect_stdout(io.StringIO()), ThreadPoolExecutor(max_workers=2) as workers:
            self.assertEqual(sorted(workers.map(write, ['a', 'b'])), [False, True])
        self.assertEqual(len(attention.pending(self.d, self.n)), 1)
        self.assertEqual(len(self.sql('SELECT * FROM events')), 1)

    def test_brief_keeps_the_pause_before_parent_and_item_commands(self):
        self.claim(self.n, 'worker')
        item = self.item(self.n)
        refs = [self.pause('Private detail %d' % n) for n in range(5)]
        self.new('worker', '--full')
        for target in (str(self.n), 'item:%d' % item):
            with self.subTest(target=target):
                args = ['brief', target, '--as', 'worker']
                d = json.loads(self.ok(*args, '--json'))
                self.assertIn('attention', d)
                box = d['attention']
                self.assertEqual((box['refs'], box['more']), (refs[:3], True))
                self.assertEqual(box['fetch'], C.run_cmd() + ' inbox ' + ' '.join(refs[:3]))
                self.assertFalse(any(' done ' in c for c in d['commands']))
                text = self.ok(*args)
                if target == str(self.n):
                    self.assertLess(text.index(box['fetch']), text.index(d['commands'][0]))
                else:
                    self.assertEqual(d['commands'], [])
                self.assertNotIn('Private detail', text)
                self.assertNotIn('Review message ' + refs[-1], text)
        with mock.patch.dict(os.environ, TRK_PROG='python3 tools/board.py task'):
            self.assertIn('python3 tools/board.py task inbox ' + refs[0], self.ok('brief', str(self.n)))
        self.d.execute("UPDATE workstreams SET data_class='finance' WHERE id=?", (self.n,))
        self.d.commit()
        self.assertNotIn('attention', json.loads(self.ok('brief', str(self.n), '--json')))

    def test_work_commands_respect_the_parent_pause(self):
        item = str(self.item(self.n))
        ref = self.pause()
        for flag in ('--brief', '--print'):
            with self.subTest(flag=flag):
                self.assertIn('not available', self.bad('work', item, flag))
        self.ok('event', str(self.n), 'Evidence only', '--actor', 'iris', '--if-event', ref)
        self.call(attention.cmd_resolve, ref, 'Ready')
        self.assertIn('done item:', self.ok('work', item, '--brief'))

    def protect_trial(self):
        with open(C.CONFIG_FILE, 'w') as f:
            json.dump(dict(me='Alex', reviewed_areas=['trial']), f)
        C._config_cache.clear()

    def test_handback_keeps_only_evidence_on_either_stop(self):
        trial = self.ws(status='waiting', waiting_on='review', plan_area='trial')
        for wid in (trial, self.n):
            self.claim(wid, 'worker')
        self.protect_trial()
        self.pause()
        for wid, reason in ((self.n, 'pause'), (trial, 'review adapter')):
            with self.subTest(wid=wid):
                before = self.sql('SELECT * FROM workstreams WHERE id=?', wid)
                for status in ('waiting', 'done'):
                    out = self.ok('handback', str(wid), 'head=abcdef0', 'proved=One check', 'red=none',
                                  'lead=Read result', 'status=' + status, '--as', 'worker',
                                  '--if-event', C.row_revision(self.d, wid))
                    self.assertIn(reason, out)
                self.assertEqual(self.sql('SELECT * FROM workstreams WHERE id=?', wid), before)
                self.assertEqual(len(self.sql("SELECT id FROM events WHERE ws_id=? AND kind='handback'", wid)), 2)
                self.assertFalse(self.sql('SELECT * FROM refs WHERE ws_id=?', wid))
                self.assertEqual(claims.claim_of(self.d, wid)['holder'], 'worker')
        for target in (str(trial), 'item:%d' % self.item(trial)):
            d = json.loads(self.ok('brief', target, '--as', 'worker', '--json'))
            self.assertTrue(d['review_required'])
            self.assertFalse(any(' done ' in command for command in d['commands']))
            self.assertIn('project review adapter', self.ok('brief', target, '--as', 'worker'))
        self.assertIn('not available', self.bad('work', target, '--brief', '--actor', 'worker'))

    def test_play_finish_rechecks_holds_after_preview(self):
        self.protect_trial()
        test = self.ws(status='waiting', waiting_on='play', stage='playtest')
        trial = self.ws(status='waiting', waiting_on='review', plan_area='trial')
        ordinary = self.ws(status='waiting', waiting_on='play')
        card = self.ok('play', 'new', 'Example').split()[2]
        self.ok('play', 'ask', card, 'Are labels visible?', 'rows=%d,%d,%d' % (test, trial, ordinary))
        self.ok('play', 'ready', card)
        self.ok('play', 'answer', '1', 'Yes', 'words=Example only')
        first = json.loads(self.ok('play', card, '--json'))['plan']
        self.assertEqual(first['moves'], 2)
        self.call(attention.cmd_pause, 'Private detail', ticket=test)
        out = self.ok('play', 'finish', card)
        self.assertIn('pause', out)
        self.assertIn('review adapter', out)
        report = json.loads(self.ok('play', card, '--json'))['report']
        self.assertEqual((report['moved'], report['event_only']), ([ordinary], [test, trial]))
        self.assertNotIn('Private detail', json.dumps(report))
        for wid in (test, trial):
            self.assertEqual(self.status(wid), 'waiting')
            self.assertTrue(self.sql("SELECT id FROM events WHERE ws_id=? AND text LIKE '%Example only%'", wid))
