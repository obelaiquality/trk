"""Read-only folder review on an invented board and disposable local folders."""
import json
import os
from pathlib import Path
from unittest import mock

from tests.test_worktrees import Board, cli, wt


class Review(Board):
    def marked(self, name):
        folder = Path(self.folder(name))
        (folder / 'project.json').write_text('not parsed', encoding='utf-8')
        return str(folder)

    def review(self, *args):
        code, out, err = self.cli('wt', 'review', *args, '--json')
        self.assertEqual(code, 0, err)
        rows = json.loads(out)
        self.assertEqual([r['path'] for r in rows], sorted({r['path'] for r in rows}))
        return {r['path']: r for r in rows}

    def test_lead_can_find_copies_outside_git_P1585(self):
        repo = self.repo()
        root = self.folder('copies')
        linked = self.tree(repo, 'feature', 'copies/linked')
        known = self.marked('copies/known')
        extra = self.marked('copies/extra')
        returned = self.marked('copies/returned')
        gone = os.path.join(root, 'gone')
        active, expired = self.ws(), self.ws()
        self.ok('claim', str(active), '--as', 'builder')
        self.ins('claims', ws_id=expired, holder='earlier', lease_min=5, claimed_at='2001-01-01', until='2001-01-02')
        for ticket, path, state in [(active, known, 'open'), (expired, returned, 'removed'), (self.ws(), gone, 'removed')]:
            self.ins('worktrees', ws_id=ticket, path=path, state=state)

        # Use the inventory reads a lead can discover on this installation.
        # A command error cannot count as evidence of a missing copy.
        before = list(self.d.iterdump())
        help_text = self.ok('help', 'wt')
        claims = json.loads(self.ok('claims', '--json'))
        self.assertEqual({r['holder'] for r in claims if r['live']}, {'builder'})
        seen = {r['path']: r['state'] for r in self.trees()}
        self.assertEqual(seen, {known: 'open', returned: 'removed', gone: 'removed'})
        scanned = self.trees('scan', repo)
        self.assertIn(linked, [r['path'] for r in scanned if not r['missing']])
        seen.update((r['path'], 'unregistered') for r in scanned if not r['missing'])
        if 'wt review' in help_text:
            rows = self.review(root, '--marker', 'project.json')
            self.assertEqual(rows[known]['tickets'][0]['claim'], 'builder')
            if returned in rows:
                self.assertIsNone(rows[returned]['tickets'][0]['claim'])
            seen.update((path, row['finding']) for path, row in rows.items())
        self.assertEqual(before, list(self.d.iterdump()))
        self.assertEqual(seen[gone], 'removed')
        for path, expected in [(extra, 'unregistered'), (returned, 'returned')]:
            with self.subTest(copy=os.path.basename(path)):
                self.assertEqual(seen.get(path), expected)

    def test_shared_folder_and_latest_evidence_in_one_read_P1585(self):
        a, b = self.ws(), self.ws()
        path = self.marked('shared')
        self.ins('worktrees', ws_id=a, path=path, holder='former', landed_into='main')
        self.ins('worktrees', ws_id=b, path=path, state='kept')
        self.assertIn('git cannot read it', self.bad('claim', str(a), '--as', 'builder'))
        self.ok('claim', str(a), '--as', 'builder', '--take')
        self.ins('claims', ws_id=b, holder='expired', lease_min=5, claimed_at='2001-01-01', until='2001-01-02')
        self.ins('events', ws_id=a, kind='handback', text='old')
        latest = self.ins('events', ws_id=a, kind='handback', text='private prose')
        self.ins('events', ws_id=a, kind='note', text='newer')
        before = list(self.d.iterdump())
        for label, args in [('board', ()), ('marker', (self.tmp, '--marker', 'project.json'))]:
            with self.subTest(source=label):
                sql = []
                db = cli.connect(readonly=True)
                self.addCleanup(db.close)
                db.set_trace_callback(sql.append)
                with mock.patch.object(cli, 'connect', return_value=db) as connect, mock.patch.object(wt, 'git', side_effect=AssertionError):
                    row = self.review(*args)[path]
                connect.assert_called_once_with(readonly=True)
                self.assertEqual(len(sql), 1)
                self.assertEqual(row['finding'], 'present')
                one, two = row['tickets']
                self.assertEqual((one['ws_id'], one['claim'], one['handback'], one['landed']), (a, 'builder', 'e%d' % latest, True))
                self.assertEqual((two['ws_id'], two['state'], two['claim'], two['handback']), (b, 'kept', None, None))
                self.assertNotIn('private prose', str(row))
        self.assertEqual(list(self.d.iterdump()), before)

    def test_only_direct_real_folders_and_regular_markers_P1585(self):
        root = self.folder('copies')
        extra = self.marked('copies/extra')
        returned = self.marked('copies/returned')
        gone = os.path.join(root, 'gone')
        plain = self.folder('copies/plain')
        for path, state in ((returned, 'removed'), (gone, 'open'), (plain, 'kept'), (self.marked('outside'), 'open')):
            self.ins('worktrees', ws_id=self.ws(), path=path, state=state)
        self.marked('copies/plain/nested')
        os.symlink(extra, os.path.join(root, 'link'))
        os.symlink(os.path.join(extra, 'project.json'), os.path.join(self.folder('copies/alias'), 'project.json'))
        self.folder('copies/directory/project.json')
        rows = self.review(root, '--marker', 'project.json')
        self.assertEqual({k: v['finding'] for k, v in rows.items()},
                         {extra: 'unregistered', returned: 'returned', gone: 'missing', plain: 'no_marker'})
        self.assertFalse(rows[extra]['tickets'])
        self.assertNotIn(extra, self.review())
        text = self.ok('wt', 'review', root, '--marker', 'project.json')
        self.assertIn('Work not checked', text)
        self.assertIn('4 paths, 3 ticket records, 1 unregistered', text)

    def test_same_folder_under_different_case_P1585(self):
        path = self.marked('case/One')
        alias = os.path.join(self.tmp, 'CASE', 'one')
        self.ins('worktrees', ws_id=self.ws(), path=path)
        if not os.path.isdir(alias):  # A separate copy on a case-sensitive filesystem.
            self.marked('CASE/one')
            self.assertEqual(self.review('CASE', '--marker', 'project.json')[alias]['finding'], 'unregistered')
            return
        self.ins('worktrees', ws_id=self.ws(), path=alias)
        for args in ((), ('CASE', '--marker', 'project.json')):
            rows = self.review(*args)
            self.assertEqual([(row['finding'], len(row['tickets'])) for row in rows.values()], [('present', 2)])

    def test_restricted_owners_also_suppress_discovery_and_shared_paths_P1585(self):
        for i, fields in enumerate((dict(parked=1), dict(status='parked'), dict(comms_rules='restricted'),
                                    dict(data_class='finance'), dict(boundary_ok=0))):
            path = self.marked('hidden%d' % i)
            self.ins('worktrees', ws_id=self.ws(), path=path)
            self.ins('worktrees', ws_id=self.ws(**fields), path=path, state='removed')
        self.ins('worktrees', ws_id=self.ws(), path=self.marked('hidden0/nested'))
        for args in ((), (self.tmp, '--marker', 'project.json'), ('hidden0', '--marker', 'project.json'),
                     ('/' + self.tmp, '--marker', 'project.json')):
            self.assertEqual(self.review(*args), {})
            self.assertNotIn('hidden', self.ok('wt', 'review', *args))

    def test_symlink_ancestors_and_invalid_arguments_P1585(self):
        self.marked('real/inside')
        link = os.path.join(self.tmp, 'alias')
        os.symlink(os.path.join(self.tmp, 'real'), link)
        alias = os.path.join(link, 'inside')
        self.ins('worktrees', ws_id=self.ws(), path=alias)
        self.assertEqual(self.review()[alias]['finding'], 'unchecked')
        for path in (link, alias, os.path.join(self.tmp, 'missing')):
            self.bad('wt', 'review', path, '--marker', 'project.json')
        for args in [(self.tmp,), ('--marker', 'x'), (self.tmp, '--marker', '../x'), (self.tmp, '--marker', '.'),
                     (self.tmp, '--marker', ''), (self.tmp, '--marker', '/x'), ('--state', 'open')]:
            self.usage('wt', 'review', *args)
        self.assertIn('wt review', self.ok('wt', '--help'))
