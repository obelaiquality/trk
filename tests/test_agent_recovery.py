"""A failed batch or worker return must leave the live decision and the claim intact."""
import json
import os
from unittest import mock

from tests.test_worktrees import Board


class Recovery(Board):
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
