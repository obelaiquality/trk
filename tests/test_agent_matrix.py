"""A09. Interoperability at the CLI boundary, on one synthetic board."""
import json
from pathlib import Path
from tests.test_ready import Ready


class AgentMatrix(Ready):
    def test_shared_board(self):
        w = self.ws('Document local build', priority='P1', next_step='Test launch')
        blocked = self.ws('Review', priority='P1', waiting_on='Owner')
        self.ok('sweep', '--enable')
        profiles = Path(self.tmp, 'profiles.json')
        agents = ['claude', 'codex', 'opencode', 'local']
        profiles.write_text(json.dumps([dict(name=a, roles=['builder'], capabilities=[a]) for a in agents]))
        snapshots = Path(self.tmp, 'input.json')
        for agent in agents:
            target = json.loads(self.ok('route','docs','--profiles',str(profiles),'--requires',agent,'--json'))
            self.assertEqual(target['target'], agent)
            self.assertEqual(self.ready_ids(), [w])
            self.ok('event', str(w), 'checked fixture', '--actor', agent, '--kind', 'status')
            snapshots.write_text(json.dumps([dict(provider=agent, session_id='same', ws_id=w,
                last_active='2026-12-17T01:00:00Z', tokens=12, cost_usd=None if agent=='local' else 0.1)]))
            for key in ['created','unchanged']:
                self.assertEqual(json.loads(self.ok('session-usage',str(snapshots),'--json'))[key], 1)
        report = json.loads(self.ok('session-usage','--json'))
        self.assertEqual(report['tokens'],48)
        self.assertIsNone(report['cost_usd'])
        self.assertAlmostEqual(report['known_cost_usd'],0.3)
        self.assertEqual(self.d.execute('select waiting_on from workstreams where id=?',(blocked,)).fetchone()[0], 'Owner')
