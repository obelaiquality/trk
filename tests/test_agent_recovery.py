"""A failed batch or worker return must leave the live decision and the claim intact."""
import json
import os
from unittest import mock

from tests.test_worktrees import Board


class Recovery(Board):
    def test_conflicting_returns_keep_the_claim_and_proof_P1666(self):
        for repeated in ('red=none', 'head=1234567', 'proved=all passed', 'lead=merge', '--if-event=e0'):
            with self.subTest(repeated=repeated):
                n = str(self.ws('Time the signal ' + repeated))
                rev = json.loads(self.ok('claim', n, '--brief', '--as', 'iris', '--json'))['revision']
                cmd = ['handback', n, 'head=none', 'proved=12 checks', 'red=timing failed',
                       'lead=review', '--as', 'iris', '--if-event', rev]
                if repeated.startswith('--'):
                    self.usage('set', n, 'next_step=stale', '--actor', 'iris', repeated, '--if-event', rev)
                else:
                    self.usage(*cmd, repeated)
                self.assertEqual(json.loads(self.ok('brief', n, '--as', 'iris', '--json'))['revision'], rev)
                self.assertEqual(json.loads(self.ok('claims', '--json'))[0]['holder'], 'iris')
                self.assertFalse(self.sql("SELECT id FROM events WHERE ws_id=? AND kind='handback'", n))
                self.ok(*cmd)
                self.assertEqual(json.loads(self.ok('handbacks', '--json'))[0]['red'], 'timing failed')
                self.assertEqual(json.loads(self.ok('claims', '--json')), [])

    def test_reviewed_change_identifies_one_revision_and_one_holder(self):
        n = str(self.ws('Return'))
        rev = json.loads(self.ok('brief', n, '--json'))['revision']
        for field, value in [('actor', 'iris'), ('if-event', rev)]:
            with self.subTest(field=field):
                self.usage('set', n, 'next_step=stale', '--actor', 'iris', '--if-event', rev, '--' + field + '=' + value)
        for flag in ('bindings', 'reaffirm', 'parent', 'as'):
            with self.subTest(flag=flag):
                from trk import cli
                with self.assertRaises(cli.UsageError):
                    cli.parse(['--' + flag, 'first', '--' + flag + '=second'], vals=(flag,))
        self.assertEqual(json.loads(self.ok('brief', n, '--json'))['revision'], rev)

    @mock.patch.dict(os.environ, TRK_MANUAL_READY_AREAS='prototype,trial')
    def test_automatic_starts_respect_review_areas_P1665(self):
        held = self.ws('Hold', status='waiting', plan_area='trial')
        free = self.ws('Free', status='waiting')

        def batch(*rows):
            data = dict(events=[dict(ws_id=free, text='batch evidence')],
                        workstreams=[dict(id=n, set=fields) for n, fields in rows])
            with open('rows.json', 'w') as f:
                json.dump(data, f)
            return ('ingest', 'rows.json', '--no-render')

        attempts = {
            'implicit': ('add', 'ws', 'Implicit start', 'plan_area=trial'),
            'explicit': ('add', 'ws', 'Active proposal', 'stage=ready', 'plan_area=prototype'),
            'status': ((held, dict(status='in_progress')),),
            'stage': ((held, dict(stage='ready')),),
            'relabel': ((held, dict(plan_area='other')), (held, dict(stage='developing'))),
            'import': ((88, dict(title='Implicit start', plan_area='prototype')),),
            'promote': ((free, dict(status='in_progress')), (free, dict(plan_area='prototype'))),
        }
        for route, rows in attempts.items():
            with self.subTest(route=route):
                self.assertIn('manual review', self.bad(*(rows if rows[0] == 'add' else batch(*rows))))
                self.assertEqual(self.status(held), 'waiting')
                self.assertEqual(self.status(free), 'waiting')
                self.assertEqual(self.sql('SELECT id FROM events WHERE text=?', 'batch evidence'), [])
        self.ok('add', 'ws', 'New proposal', 'status=waiting', 'plan_area=trial')
        self.ok(*batch((free, dict(stage='ready')), (held, dict(next_step='review'))))
        self.assertEqual(self.status(free), 'in_progress')
        self.assertEqual(self.status(held), 'waiting')
        self.assertEqual(len(self.sql('SELECT id FROM events WHERE text=?', 'batch evidence')), 1)
