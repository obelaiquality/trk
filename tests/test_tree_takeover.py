"""Claims must inspect the open worktrees that still exist when the claim is granted."""
import json
from pathlib import Path
from unittest import mock

from tests.test_claims import Claiming
from trk import wt


class TreeTakeover(Claiming):
    def test_restarted_name_cannot_assume_a_dirty_checkout_in_ticket_mode(self):
        from trk import cli
        cli.config()['claim_renewal'] = 'ticket'
        n = self.ws()
        self.claim(n, 'iris')
        self.register(n, self.checkout('own', dirty=True))
        self.lapse(n)
        self.assertIn('--take', self.bad('claim', str(n), '--as', 'iris'))
        self.assertEqual(self.claim(n, 'iris', '--take')['holder'], 'iris')

    def checkout(self, name, dirty=False):
        path = self.folder(name)
        self.git('init', '-q', path)
        if dirty:
            Path(path, 'work.txt').write_text('unfinished')
        return path

    def register(self, n, path, *args):
        self.ok('wt', 'add', str(n), path, '--as', 'observer', *args)

    def test_tree_changes_during_inspection(self):
        clean = self.checkout('initial')
        dirty = self.checkout('later', dirty=True)
        changes = wt.changes
        for change in ('new tree', 'same path new base'):
            for route in ('explicit', 'next'):
                n = self.ws('Import')
                self.claim(n, 'first')
                self.register(n, clean)
                self.lapse(n)
                seen = []

                def inspect(tree):
                    if not seen:
                        # Another connection can register work while the first one reads Git.
                        if change == 'new tree':
                            self.register(n, dirty)
                        else:
                            self.register(n, clean, '--base', 'missing')
                    seen.append(tree['path'])
                    return changes(tree)

                with self.subTest(change=change, route=route), mock.patch.object(wt, 'changes', inspect):
                    target = str(n) if route == 'explicit' else '--next'
                    code, out, err = self.cli('claim', target, '--as', 'second', '--json')
                    self.assertEqual(code, 1, 'granted a claim after its worktree snapshot changed')
                    self.assertIn('1 changed files' if change == 'new tree' else 'git cannot read it', err)
                    self.assertEqual(self.row(n)['holder'], 'first')
                self.ok('park', str(n), 'End this case')

    def test_stale_dirty_result_does_not_hold_a_kept_tree(self):
        for route in ('explicit', 'next'):
            n = self.ws('Import')
            self.claim(n, 'first')
            self.register(n, self.checkout(route, dirty=True))
            self.lapse(n)

            def keep(tree):
                self.ok('wt', 'keep', tree['path'], 'Retain this sample', '--as', 'observer')
                return '1 changed files'

            with self.subTest(route=route), mock.patch.object(wt, 'changes', keep):
                target = str(n) if route == 'explicit' else '--next'
                self.assertEqual(self.claim(target, 'second')['ws_id'], n)

    def test_released_or_unclaimed_dirty_tree(self):
        dirty = self.checkout('open', dirty=True)
        for state in ('released', 'never claimed'):
            for route in ('explicit', 'next', 'preview'):
                n = self.ws('Unfinished', priority='P1')
                self.register(n, dirty)
                if state == 'released':
                    self.claim(n, 'first', '--take')
                    self.lapse(n)
                    self.ok('release', str(n), '--as', 'second')
                fallback = self.ws('Free', priority='P3')
                with self.subTest(state=state, route=route):
                    if route == 'preview':
                        self.assertEqual(json.loads(self.ok('groom', '--suggest', '--json'))['first']['id'], fallback)
                    elif route == 'next':
                        code, out, err = self.cli('claim', '--next', '--as', 'second', '--json')
                        self.assertEqual((code, json.loads(out)['ws_id']), (0, fallback))
                        self.assertIn('passed over #%d' % n, err)
                    else:
                        self.assertIn('trk claim %d --take' % n, self.bad('claim', str(n), '--as', 'second'))
                    self.assertEqual(self.claim(n, 'second', '--take')['holder'], 'second')
                self.ok('park', str(n), 'End this case')
                self.ok('park', str(fallback), 'End this case')

    def test_clean_checkout_checked_once_and_current_holder_can_continue(self):
        n = self.ws('Import')
        self.register(n, self.checkout('clean'))
        with mock.patch.object(wt, 'changes', wraps=wt.changes) as inspect:
            self.assertEqual(json.loads(self.ok('groom', '--suggest', '--json'))['first']['id'], n)
            self.assertEqual(inspect.call_count, 1)
            self.assertEqual(self.claim('--next', 'first')['ws_id'], n)
            self.assertEqual(inspect.call_count, 2)
        self.register(n, self.checkout('work', dirty=True))
        with mock.patch.object(wt, 'changes', side_effect=AssertionError('unexpected inspection')):
            self.assertIn('first holds', self.bad('claim', str(n), '--as', 'second', '--take'))
            self.assertEqual(self.claim(n, 'first')['holder'], 'first')
            self.lapse(n)
            self.assertEqual(self.claim(n, 'first')['holder'], 'first')
            self.lapse(n)
            self.assertEqual(self.claim(n, 'second', '--take')['holder'], 'second')
