"""A read of one run through the CLI, on a disposable board."""
from unittest import mock

from tests.test_short_reads import Base, cli


class Run(Base):
    def test_one_read_only_lookup_for_the_exact_id(self):
        # P1588. A train or preflight must not need an export of unrelated work.
        connect = cli.connect

        def traced(*args, **kwargs):
            db = connect(*args, **kwargs)
            db.set_trace_callback(queries.append)
            return db

        for job in ('train', 'preflight'):
            with self.subTest(job=job):
                key = job + ":blue:1'_%"
                expected = dict(run_id=key, name=job + ' blue: #2', attempt=3, outcome='fail')
                self.ins('runs', **expected, result_path='local report', status='private', tokens=55)
                self.ins('runs', run_id=key + 'x', name='unrelated')
                before, queries = list(self.d.iterdump()), []
                with mock.patch.object(cli, 'connect', side_effect=traced) as opened:
                    self.assertEqual(self.js('q', 'run:' + key), expected)
                opened.assert_called_once_with(readonly=True)
                self.assertEqual(len(queries), 1)
                self.assertEqual(list(self.d.iterdump()), before)

    def test_visible_ticket_and_missing_or_restricted_ticket(self):
        self.ins('runs', run_id='x', ws_id=self.ws(status='done'), name='visible')
        self.assertEqual(self.js('q', 'run:x')['name'], 'visible')
        missing = self.ok('q', 'run:missing', '--json')
        self.assertEqual(missing.strip(), '{}')
        for i, fields in enumerate([dict(comms_rules='restricted'), dict(parked=1), dict(status='parked'),
                                    dict(data_class='finance'), dict(boundary_ok=0)]):
            with self.subTest(fields=fields):
                key = 'train:%d' % i
                self.ins('runs', run_id=key, ws_id=self.ws(**fields), name='withheld')
                self.assertEqual(self.ok('q', 'run:' + key, '--json'), missing)

    def test_fixed_json_projection(self):
        self.assertIn('trk q run:ID --json', self.ok('q', '--help'))
        for args in [('run:', '--json'), ('run:ab',), ('run:ab', '--json', '--fields', 'result_path')]:
            self.bad('q', *args, code=64)
