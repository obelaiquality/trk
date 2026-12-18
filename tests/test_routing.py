"""Capability choices on a temporary board."""
import json
from pathlib import Path

from tests.test_ready import Ready
from trk import cli


class Routing(Ready):
    def setUp(self):
        super().setUp()
        self.profiles = [
            {'name': 'local', 'roles': ['reader', 'builder']},
            {'name': 'worker', 'roles': ['builder'], 'capabilities': ['python', 'sql']},
            {'name': 'audit', 'roles': ['reviewer', 'architect']},
        ]

    def configure(self):
        Path(cli.CONFIG_FILE).write_text(json.dumps({'capability_profiles': self.profiles}))

    def route(self, *args):
        return json.loads(self.ok('route', *args, '--json'))

    def test_default_and_config(self):
        self.assertEqual(set(self.route('docs')), {'model', 'reason', 'work_class', 'pri', 'attempt'})
        self.configure()
        self.assertEqual(self.route('docs')['target'], 'local')
        result = self.route('docs', '--requires', 'sql,python')
        self.assertEqual((result['role'], result['target'], result['model']), ('builder', 'worker', 'sonnet'))
        self.assertEqual(self.route('docs', '--attempt', '2')['role'], 'reviewer')
        self.assertEqual(self.route('docs', '--attempt', '3', '--pri', 'P1')['role'], 'architect')
        self.assertIsNone(self.route('docs', '--requires', 'graphics')['target'])

    def test_repeated_constraints_cannot_drop_a_requirement(self):
        self.configure()
        for args in [('--requires', 'unreal', '--requires=sql'),
                     ('--requires=unreal', '--requires', 'sql')]:
            with self.subTest(args=args):
                self.assertEqual(self.cli('route', 'docs', *args, '--json')[0], 64)
        result = self.route('docs', '--requires=unreal,sql')
        self.assertEqual(result['required'], ['unreal', 'sql'])
        self.assertIsNone(result['target'])

    def test_override_and_validation(self):
        self.configure()
        file = Path(self.tmp) / 'agents.json'
        args = ('docs', '--profiles', str(file))
        file.write_text(json.dumps(self.profiles[1:]))
        self.assertEqual(self.route(*args)['target'], 'worker')
        self.assertEqual(self.route('docs')['target'], 'local')
        for bad in ['{', '{}', '[null]', json.dumps(self.profiles * 2),
                    '[{"name":"abc","roles":["unknown"]}]', '[{"name":"abc","roles":["reader"],"capabilities":"abc"}]']:
            file.write_text(bad)
            self.assertNotEqual(self.cli('route', *args)[0], 0)

    def test_suggestions_keep_legacy_and_human_routes(self):
        self.configure()
        ws = self.ws(last_activity='2001-01-01')
        for model in ('haiku', None):
            self.ins('suggestions', ws_id=ws, kind='stale', title='Example', source='manual',
                     dedupe_key=str(model), route_model=model)
        rows = cli.api_suggestions(self.d, {})
        by_model = {row['route_model']: row for row in rows}
        self.assertEqual(by_model['haiku']['route_target'], 'local')
        self.assertNotIn('route_target', by_model[None])
        rows = json.loads(self.ok('tick', '--dry-run', '--json'))['suggestions']
        self.assertTrue(any(r.get('route_target') == 'local' for r in rows))
        self.assertEqual(self.d.execute("SELECT route_model FROM suggestions WHERE dedupe_key='haiku'").fetchone()[0], 'haiku')

    def test_missing_and_invalid_profiles_do_not_default_to_legacy_assignment(self):
        self.assertEqual(self.cli('route', 'docs', '--requires', 'sql')[0], 64)
        self.assertEqual(self.cli('route', 'docs', '--profiles', str(Path(self.tmp) / 'absent'))[0], 1)
        self.profiles = []
        self.configure()
        self.assertIsNone(self.route('docs')['target'])
        self.assertTrue(self.ok('route', 'docs').startswith('(no match)  builder'))
        self.assertEqual(self.cli('route', 'docs', '--requires', 'sql,')[0], 64)
        self.profiles = [{'name': 'local', 'roles': ['builder'], 'enabled': False}]
        self.configure()
        self.assertEqual(self.cli('route', 'docs')[0], 1)
