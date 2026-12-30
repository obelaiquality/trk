"""Copy the commands from disposable worker briefs into another terminal."""
import json
import os
import shlex
from unittest import mock

from tests.test_claims import Claiming
from trk import cli


class Access(Claiming):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, TRK_PROG='trk', TRK_ACTOR='terminal')
        env.start()
        self.addCleanup(env.stop)

    def read(self, target, name='worker'):
        opts = ['--as', name] if name else []
        return json.loads(self.ok('brief', str(target), '--json', *opts))

    def finish(self, target):
        line, = [s for s in self.read(target)['commands'] if ' done ' in s]
        return shlex.split(line)[1:]

    def test_worker_holds_respect_the_blocking_ticket_boundary_P1696(self):
        for restriction, fields in [('shared', {}), ('comms', dict(comms_rules='private')),
                                    ('parked', dict(parked=1)), ('status', dict(status='parked')),
                                    ('class', dict(data_class='finance')), ('boundary', dict(boundary_ok=0))]:
            with self.subTest(restriction=restriction):
                w = self.ws('Check sample')
                item = 'item:%d' % self.item(w, status='open')
                blocker = self.ws('Expected colour', **fields)
                self.ins('dependencies', ws_id=w, blocked_by_ws=blocker, blocked_by_person='Jasper',
                         blocked_by_text='Choose amber', since='2026-12-01')
                self.ins('dependencies', ws_id=w, blocked_by_text='Review the build')
                detail = 'ws #%d Expected colour [%s] / Jasper / Choose amber since 2026-12-01' % (blocker, self.status(blocker))
                self.assertIn(detail, self.ok('show', str(w), '--brief'))
                expected = (detail if not fields else 'Restricted dependency') + '; Review the build'
                for brief in (self.read(w), self.read(item), self.claim(w, 'worker', '--brief')):
                    self.assertEqual(brief['holds'], expected)
                    self.assertEqual('trk show %d --full' % w in brief['more'], not fields)
                for args in [('brief', str(w)), ('brief', item), ('claim', str(w), '--brief')]:
                    text = self.ok(*args, '--as', 'worker')
                    self.assertIn('holds: ' + expected, text)
                    if fields:
                        self.assertNotRegex(text, r'Expected colour|Jasper|Choose amber|ws #%d\b' % blocker)

    def test_copied_finish_is_safe_across_a_claim_P1604(self):
        for situation in ('already claimed', 'claimed later', 'child held', 'child claimed later', 'another terminal', 'restricted'):
            with self.subTest(situation=situation):
                w = self.ws()
                target = str(w)
                if situation.startswith('child'):
                    i = self.item(w, status='open')
                    target = 'item:%d' % i
                if situation.endswith('later'):
                    command = self.finish(target)
                    self.claim(w, 'artist')
                    rc, _, _ = self.cli(*command)
                    self.assertNotEqual(rc, 0, command)
                else:
                    if situation == 'restricted':
                        self.ok('set', str(w), 'boundary_ok=0')
                    else:
                        self.claim(w, 'artist')
                    with mock.patch.dict(os.environ, TRK_ACTOR='artist' if situation == 'another terminal' else 'terminal'):
                        brief = self.read(target)
                        self.assertEqual(brief['commands'], [])
                        self.assertNotIn('lesson_command', brief)
                self.assertEqual(self.status(w), 'in_progress')
                if target.startswith('item:'):
                    self.assertEqual(self.sql('SELECT status FROM items WHERE id=?', i)[0][0], 'open')

    def test_no_work_or_private_title_in_session_context_P1605(self):
        for restriction, fields in [('class', {'data_class': 'finance'}), ('boundary', {'boundary_ok': 0}),
                                    ('comms', {'comms_rules': 'private'}), ('parked', {'parked': 1})]:
            for source in ('key', 'repo'):
                with self.subTest(restriction=restriction, source=source):
                    w = self.ws('Private parent', **fields)
                    i = self.item(w, 'Private child', status='open')
                    msg = cli.hook_context(self.d, 'SessionStart', 's1', source, i, w)
                    self.assertNotRegex(json.dumps(msg), r'Private| done | event ')

    def test_a_holder_can_finish_a_child_without_finishing_or_releasing_its_parent(self):
        w = self.ws()
        i = self.item(w, status='open')
        self.claim(w, 'worker')
        t = 'item:%d' % i
        command = self.finish(t)
        self.ok('event', str(w), 'Another note')
        self.bad(*command)
        self.ok(*self.finish(t))
        self.assertEqual(self.status(w), 'in_progress')
        self.assertEqual(self.sql('SELECT status FROM items WHERE id=?', i)[0][0], 'done')
        self.assertEqual(self.sql('SELECT actor FROM events ORDER BY id DESC LIMIT 1')[0][0], 'worker')
        self.assertIsNone(self.row(w)['ended_at'])

    def test_no_start_or_session_on_a_restricted_or_held_item(self):
        for mode in ('class', 'held', 'closed'):
            w = self.ws(**({'data_class': 'hr'} if mode == 'class' else {'status': 'done'} if mode == 'closed' else {}))
            i = self.item(w, 'Private title', status='open')
            if mode == 'held':
                self.claim(w, 'artist')
            for flag in ('--print', '--brief'):
                with self.subTest(mode=mode, flag=flag):
                    code, out, err = self.cli('work', str(i), flag)
                    self.assertNotEqual(code, 0)
                    self.assertNotRegex(out + err, 'Private title| done | event ')
            self.assertFalse(self.sql('SELECT * FROM sessions WHERE ws_id=?', w))

    def test_unassigned_or_moved_item_cannot_use_an_old_instruction(self):
        for parent in (None, self.ws()):
            with self.subTest(parent=parent):
                i = self.item(parent, status='open')
                target = 'item:%d' % i
                command = self.finish(target)
                w = self.ws()
                self.ok('set', target, 'ws_id=%d' % w)
                self.claim(w, 'artist')
                self.bad(*command)
                self.assertEqual(self.sql('SELECT status FROM items WHERE id=?', i)[0][0], 'open')

    def test_hook_and_work_command_do_not_bypass_a_fresh_claim(self):
        for source in ('hook', 'work'):
            with self.subTest(source=source):
                w = self.ws()
                i = self.item(w, status='open')
                if source == 'hook':
                    text = cli.hook_context(self.d, 'SessionStart', 's1', 'key', i, w)['hookSpecificOutput']['additionalContext']
                else:
                    text = self.ok('work', str(i), '--brief')
                done = 'done ' + text.rsplit(' done ', 1)[1].split(' when ', 1)[0]
                self.claim(w, 'artist')
                self.bad(*shlex.split(done))

    def test_move_cannot_expose_changed_session_context(self):
        w = self.ws()
        new = self.ws('Private destination', data_class='hr')
        i = self.item(new, title='Private title', status='open')
        msg = cli.hook_context(self.d, 'SessionStart', 's1', 'key', i, w)
        self.assertNotRegex(json.dumps(msg), r'Private| done | event ')

    def test_anonymity_does_not_confer_the_lead_claim(self):
        w = self.ws()
        self.claim(w, 'orchestrator')
        os.environ.pop('TRK_ACTOR')
        self.assertEqual(self.read(w, name=None)['commands'], [])

    def test_anonymous_reports_cannot_revive_or_borrow_the_lead_lease_P1604(self):
        os.environ.pop('TRK_ACTOR')
        for renewal in ('same ticket', 'other ticket', 'changed terminal'):
            with self.subTest(renewal=renewal):
                w = self.ws()
                other = self.ws()
                i = self.item(w, status='open')
                self.claim(w, 'orchestrator')
                self.lapse(w)
                parent = self.read(w, name=None)
                child = self.read('item:%d' % i, name=None)
                revision = parent['revision']
                if renewal == 'same ticket':
                    self.claim(w, 'orchestrator')
                    # A new explicit grant invalidates the sleeping worker's revision, even under the same name.
                    self.bad('set', str(w), 'next_step=x', '--if-event', revision)
                    revision = cli.row_revision(self.d, w)
                    self.assertNotEqual(revision, parent['revision'])
                else:
                    self.ok('event', str(other), 'Still here', '--actor', 'orchestrator')
                self.assertEqual(cli.row_revision(self.d, w), revision)
                self.assertFalse(self.read(w, name=None)['commands'])
                self.bad('set', str(w), 'next_step=x', '--if-event', revision)
                env = {'TRK_ACTOR': 'orchestrator'} if renewal == 'changed terminal' else {}
                with mock.patch.dict(os.environ, env):
                    for command in child['commands'] + parent['commands']:
                        if ' handback ' not in command:
                            self.bad(*shlex.split(command)[1:])
                self.assertEqual(cli.row_revision(self.d, w), revision)
                self.assertIsNone(self.row(w)['ended_at'])
                self.assertEqual(self.status(w), 'in_progress')
                self.assertEqual(self.sql('SELECT status FROM items WHERE id=?', i)[0][0], 'open')

    def test_no_implicit_lease_renewal_by_anonymous_reporting(self):
        os.environ.pop('TRK_ACTOR')
        w, other = self.ws(), self.ws()
        self.claim(w, 'orchestrator')
        self.lapse(w)
        previous = self.row(w)['until']
        note = self.read(other, name=None)['commands'][0]
        self.ok(*shlex.split(note)[1:])
        self.assertEqual(self.row(w)['until'], previous)
        self.assertNotEqual(self.sql('SELECT actor FROM events ORDER BY id DESC LIMIT 1')[0][0], 'orchestrator')

    def test_single_active_show_points_workers_to_the_brief_without_polluting_exports(self):
        w = str(self.ws())
        other = str(self.ws())
        os.environ['TRK_PROG'] = 'python3 tools/board.py task'
        hint = 'python3 tools/board.py task brief %s --as NAME' % w
        self.assertIn(hint, self.ok('show', w))
        for args in (('--brief',), ('--full',), ('--json',), ('--fields', 'title'), (other,)):
            self.assertNotIn(hint, self.ok('show', w, *args))
        self.ok('set', w, 'boundary_ok=0')
        self.assertNotIn(hint, self.ok('show', w))
        self.ok('set', w, 'boundary_ok=1', 'status=done')
        self.assertNotIn(hint, self.ok('show', w))

    def test_new_claim_after_a_brief_blocks_the_handoff_too(self):
        w = self.ws()
        handoff, = [s for s in self.read(w)['commands'] if ' handback ' in s]
        self.claim(w, 'artist')
        self.bad(*shlex.split(handoff.replace('head=SHA', 'head=none'))[1:])
        self.assertIsNone(self.read(w, name='artist')['handback'])

    def test_a_report_cannot_go_to_the_wrong_ticket_or_a_new_holder(self):
        for change in ('move', 'claim', 'restriction', 'item revision', 'other note'):
            with self.subTest(change=change):
                w = self.ws()
                i = self.item(w, status='open')
                target = 'item:%d' % i if change in ('move', 'item revision') else str(w)
                command = shlex.split(self.read(target)['commands'][0])[1:]
                if change == 'move':
                    self.ok('set', target, 'ws_id=%d' % self.ws())
                elif change == 'claim':
                    self.claim(w, 'artist')
                elif change == 'restriction':
                    self.ok('set', str(w), 'boundary_ok=0')
                else:
                    self.ok('event', target, 'New information')
                self.bad(*command)
                self.assertFalse(self.sql('SELECT id FROM events WHERE text=?', '<what changed, and the proof>'))

    def test_guarded_progress_is_a_note_only_and_a_fresh_read_allows_a_finish(self):
        for parent in (None, self.ws()):
            with self.subTest(parent=parent):
                i = self.item(parent, status='open')
                t = 'item:%d' % i
                event = shlex.split(self.read(t)['commands'][0])[1:]
                self.bad(*event, '--kind', 'reply', code=64)
                self.bad(*event, '--decision', '7', code=64)
                stale = self.finish(t)
                self.ok(*event)
                self.bad(*stale)
                self.ok(*self.finish(t))
                self.assertEqual([tuple(row) for row in self.sql("SELECT actor,kind FROM events WHERE item_id=? AND kind='note'", i)],
                                 [('worker', 'note')])

    def test_work_keeps_the_known_worker_when_the_terminal_changes(self):
        for method in ('hook', 'work', 'session'):
            with self.subTest(method=method):
                w = self.ws()
                i = self.item(w, status='open')
                self.claim(w, 'worker')
                if method == 'hook':
                    with mock.patch.dict(os.environ, TRK_ACTOR='worker'):
                        msg = cli.hook_context(self.d, 'SessionStart', 's1', 'key', i, w)
                        text = msg['hookSpecificOutput']['additionalContext']
                elif method == 'session':
                    text = shlex.split(self.ok('work', str(i), '--print', '--actor', 'worker'))[-1]
                else:
                    text = self.ok('work', str(i), '--brief', '--actor', 'worker')
                self.assertIn('brief item:%d --as worker' % i, text)
                done = 'done ' + text.rsplit(' done ', 1)[1].split(' when ', 1)[0]
                self.ok(*shlex.split(done))
                self.assertEqual(self.sql('SELECT actor FROM events ORDER BY id DESC LIMIT 1')[0][0], 'worker')

    def test_unsafe_terminal_label_is_never_embedded_in_a_command(self):
        w = self.ws()
        i = self.item(w, status='open')
        with mock.patch.dict(os.environ, TRK_ACTOR='not a worker'):
            for context in (self.ok('work', str(i), '--brief'),
                            cli.hook_context(self.d, 'SessionStart', 's1', 'key', i, w),
                            self.read(w, None)['commands']):
                self.assertNotIn('not a worker', str(context))
            self.claim(w, 'worker')
            self.assertNotIn(' done ', str(cli.hook_context(self.d, 'SessionStart', 's1', 'key', i, w)))
            self.bad('work', str(i), '--brief')
