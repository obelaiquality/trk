"""Recover one open item on an ended workstream."""
import json
import shlex
from unittest.mock import patch

from tests.test_claims import Claiming
from trk import cli, wait_review


class Carry(Claiming):
    def brief(self, target):
        return json.loads(self.ok('brief', str(target), '--as', 'iris', '--json'))

    def review(self, *options):
        return json.loads(self.ok('sweep', *options, '--json'))['review'].get('open_on_done_row', [])

    def command(self, item, source, dest=None, revision=None):
        guard = ['--parent', str(source), '--if-event', revision or cli.row_revision(self.d, source), '--actor', 'iris']
        if dest is None:
            return ['done', item, 'Checked the release', '--ended-parent', *guard]
        return ['set', item, 'ws_id=%s' % dest, *guard, '--if-destination', cli.row_revision(self.d, dest)]

    def test_item_only_note_invalidates_copied_commands_P1715(self):
        for action in ('move', 'finish', 'event', 'done'):
            with self.subTest(axis=action):
                ended = action in ('move', 'finish')
                source = self.ws(status='closed' if ended else 'in_progress')
                dest = self.ws() if action == 'move' else None
                iid = self.item(source, kind='review', status='waiting')
                item = 'item:%d' % iid
                self.ok('event', str(source), 'First review')

                def command():
                    brief = self.brief(item)
                    if ended:
                        return self.command(item, source, dest, brief['revision'])
                    line, = [s for s in brief['commands'] if ' %s %s ' % (action, item) in s]
                    words = shlex.split(line)
                    return [action, item, 'Second review passed', *words[words.index(action) + 3:]]

                old = command()
                cli.do_ingest(self.d, {'events': [{'item_id': iid, 'text': 'Review failed. Recheck.'}]})
                self.assertIn('changed since', self.bad(*old))
                self.assertEqual(tuple(self.sql('SELECT ws_id,status FROM items WHERE id=?', iid)[0]), (source, 'waiting'))
                self.assertEqual(len(self.sql('SELECT id FROM events WHERE item_id=?', iid)), 1)
                self.ok(*command())
                expected = 'done' if action in ('finish', 'done') else 'waiting'
                self.assertEqual(tuple(self.sql('SELECT ws_id,status FROM items WHERE id=?', iid)[0]), (dest or source, expected))
                if not ended:
                    self.assertIn('Second review passed', self.ok('timeline', str(source)))

    def test_item_only_note_scope_and_ticket_lesson(self):
        w, private = self.ws(), self.ws(data_class='hr')
        item, sibling, restricted, free = [self.item(parent) for parent in (w, w, private, None)]
        self.ins('facts', ws_id=w, text='Check both routes', part='Routes', kind='learned', proof='Trial 1')
        self.ok('event', str(w), 'First review')
        ticket = self.brief(w)['revision']
        before = self.brief('item:%d' % free)['revision']
        cli.do_ingest(self.d, {'events': [{'item_id': i, 'text': 'Unscoped note'} for i in (item, free, restricted)]})
        latest = cli.event_ref(self.sql('SELECT max(id) FROM events WHERE item_id=?', item)[0][0])
        self.ins('events', ws_id=private, item_id=item, kind='note', text='Restricted note')
        brief = self.brief('item:%d' % item)
        self.assertEqual(brief['revision'], latest)
        self.assertNotIn('Restricted note', str(brief))
        self.assertNotIn('Unscoped note', str(brief))
        self.assertEqual(self.brief(w)['revision'], ticket)
        self.assertEqual(self.brief('item:%d' % sibling)['revision'], ticket)
        self.assertNotIn('revision', self.brief('item:%d' % restricted))
        self.assertNotEqual(self.brief('item:%d' % free)['revision'], before)
        line = brief['lesson_command'].replace('<outcome>', 'applied').replace('<observation and evidence>', 'Trial 2')
        words = shlex.split(line)
        self.ok(*words[words.index('lesson'):])

    def test_open_children_on_ended_tickets_P1707(self):
        for action in ('sweep', 'finish', 'move'):
            with self.subTest(action=action):
                source = self.ws(status='done' if action == 'finish' else 'closed', status_reason='Joined')
                item = 'item:%d' % self.item(source)
                if action == 'sweep':
                    self.assertEqual(self.review(), [source])
                    continue
                dest = None
                if action == 'move':
                    dest = self.ws(owner='iris')
                    self.claim(dest, 'iris')
                    answer = self.ins('decisions', ws_id=dest, question='Which gate?', quote='West',
                                      decided_on='2026-01-01', status='decided')
                    self.ok('event', str(dest), 'Decision recorded', '--actor', 'lead')
                    previous = self.brief(dest)['revision']
                self.ins('approvals', ws_id=source, item='Colour', status='pending')
                before = self.brief(item)['revision']
                self.ok(*self.command(item, source, dest))
                self.assertNotEqual(self.brief(source)['revision'], before)
                self.assertEqual(self.sql('SELECT status_reason FROM workstreams WHERE id=?', source)[0][0], 'Joined')
                self.assertEqual(self.sql('SELECT status FROM approvals WHERE ws_id=?', source)[0][0], 'pending')
                self.assertNotIn(source, self.review())
                if dest:
                    self.assertEqual(self.status(source), 'closed')
                    self.assertEqual(self.brief(item)['workstream']['id'], dest)
                    self.assertEqual(self.brief(item)['item']['status'], 'open')
                    ticket = self.brief(dest)
                    self.assertNotEqual(ticket['revision'], previous)
                    self.assertEqual(ticket['unapplied_decision'], answer)
                    self.assertEqual(ticket['claim']['holder'], 'iris')
                    self.assertTrue(ticket['claim']['live'])
                else:
                    self.assertEqual(self.status(source), 'done')
                    self.assertEqual(tuple(self.sql('SELECT status,closed_reason FROM items WHERE ws_id=?', source)[0]),
                                     ('done', 'Checked the release'))

    def test_sweep_is_bounded_and_saved_ids_disappear_on_resolution(self):
        draft = self.ws(status='closed')
        self.msg(draft, status='draft')
        self.item(draft, status='dropped')
        self.item(self.ws())
        for private in (dict(parked=1), dict(boundary_ok=0), dict(data_class='hr'), dict(comms_rules='hold')):
            self.item(self.ws('Private', status='done', **private))
        others = [self.ws(status='closed') for _ in range(22)]
        for n in others:
            self.item(n)
        old = self.ws(status='done', priority='P1')
        item = 'item:%d' % self.item(old, status='waiting', kind='review', due='2027-01-01', owner='Jo')
        dest = self.ws(status='waiting', waiting_on='Review')
        self.item(dest, status='done')
        expected = [old] + others[:19]
        with patch.object(cli, 'lint_findings', side_effect=AssertionError('full lint')):
            self.assertEqual(self.review('--enable'), expected)
            self.assertEqual(self.review(), expected)
        self.assertIn(draft, [r['ws_id'] for r in json.loads(self.ok('lint', '--json')) if r['rule'] == 'open_on_done_row'])
        self.ok(*self.command(item, old, dest))
        self.assertEqual(tuple(self.sql('SELECT status,kind,due,owner FROM items WHERE ws_id=? AND status<>?', dest, 'done')[0]),
                         ('waiting', 'review', '2027-01-01', 'Jo'))
        self.ok('set', str(others[0]), 'boundary_ok=0')
        with patch.object(cli, 'sweep_report', side_effect=AssertionError('full scan')):
            self.assertEqual(self.review('--last'), others[1:19])
        self.assertEqual(self.review(), others[1:21])

    def test_guarded_maintenance_rejects_stale_or_unavailable_parents(self):
        for side in ('source', 'destination'):
            for reason in ('claim', 'stale', 'private', 'status', 'parked', 'reassigned'):
                with self.subTest(side=side, reason=reason):
                    source, dest = self.ws(), self.ws()
                    item = 'item:%d' % self.item(source)
                    target = source if side == 'source' else dest
                    if reason == 'claim':
                        self.claim(target, 'reed')
                    self.ok('set', str(source), 'status=closed')
                    old = self.command(item, source, dest)
                    if reason == 'stale':
                        self.ok('event', str(target), 'Updated')
                    elif reason == 'private':
                        self.ok('set', str(target), 'comms_rules=restricted')
                    elif reason == 'status':
                        self.ok('set', str(target), 'status=' + ('in_progress' if target == source else 'done'))
                    elif reason == 'parked':
                        self.ok('park', str(target), 'On hold')
                    elif reason == 'reassigned':
                        self.ok('set', item, 'ws_id=%d' % self.ws(status='closed'))
                    move = old if reason == 'stale' else self.command(item, source, dest)
                    self.bad(*move)
                    if target == source and reason != 'stale':
                        self.bad(*self.command(item, source))
                    self.assertEqual(self.brief(item)['item']['status'], 'open')
                    self.assertFalse(self.sql('SELECT id FROM items WHERE ws_id=?', dest))

    def test_check_one_saved_parent_and_skip_the_finished_archive(self):
        source = self.ws(status='done')
        self.item(source)
        self.d.executemany("INSERT INTO workstreams(title,status) VALUES(?, 'closed')",
                           [('Old report',)] * 1000)
        self.d.commit()
        # Count SQLite work, independent of machine speed. A scan costs over 10,000 steps.
        for saved in ((), (source,)):
            with self.subTest(saved=bool(saved)):
                statements, steps = [], []
                self.d.set_trace_callback(statements.append)
                self.d.set_progress_handler(lambda: steps.append(1) or 0, 1000)
                try:
                    self.assertEqual(wait_review._open_on_done(self.d, saved), [source])
                finally:
                    self.d.set_progress_handler(None, 0)
                    self.d.set_trace_callback(None)
                self.assertEqual(len(statements), 1)
                self.assertNotRegex(statements[0].lower(), 'events|messages')
                self.assertLess(len(steps), 10)

    def test_another_item_stays_open_and_needs_a_fresh_read(self):
        source = self.ws()
        self.claim(source, 'iris')
        self.ok('set', str(source), 'status=closed')
        a, b = ('item:%d' % self.item(source) for _ in range(2))
        stale = self.command(b, source)
        self.ok(*self.command(a, source))
        self.assertIn('changed since', self.bad(*stale))
        self.assertEqual(self.brief(b)['item']['status'], 'open')
        self.assertEqual(self.review(), [source])
        self.assertIsNone(self.row(source)['ended_at'])
        self.bad(*self.command(a, source))

    def test_move_leaves_the_answer_on_a_reopened_source_unapplied(self):
        source, dest = self.ws(status='closed', owner='iris'), self.ws()
        item = 'item:%d' % self.item(source)
        decision = self.ins('decisions', ws_id=source, question='Which way?', quote='South',
                            decided_on='2026-01-01', status='decided')
        self.ok(*self.command(item, source, dest))
        self.ok('set', str(source), 'status=in_progress', '--actor', 'lead')
        self.assertEqual(self.brief(source).get('unapplied_decision'), decision)

    def test_invalid_options_and_failed_second_event_leave_both_tickets_alone(self):
        src, dst = self.ws(status='closed'), self.ws()
        item = 'item:%d' % self.item(src)
        move, done = self.command(item, src, dst), self.command(item, src)
        for args in (move[:-2], move + ['status=done'], move + move[-2:], move[:3] + move[-2:],
                     done[:2] + done[3:], done[:4], done + ['--ended-parent']):
            self.usage(*args)
        self.bad(*[x for x in done if x != '--ended-parent'])
        event = cli.add_event

        def interrupted(db, wid, *args):
            if wid == dst:
                raise cli.TrkError('Failed destination event')
            return event(db, wid, *args)

        with patch.object(cli, 'add_event', side_effect=interrupted):
            self.assertIn('Failed destination event', self.bad(*move))
        self.assertEqual(self.brief(item)['workstream']['id'], src)
        self.assertEqual(self.command(item, src, dst), move)
