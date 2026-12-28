"""Read-only workstream detail with a synthetic private index."""
import json
import os
from pathlib import Path
from unittest.mock import patch

from tests.test_today_lint import Base, cli
from trk import trace


class TracePanel(Base):
    def setUp(self):
        super().setUp()
        self.path = Path(self.tmp, 'history.jsonl')
        env = patch.dict(os.environ, TRK_TRACE_INDEX=str(self.path))
        env.start()
        self.addCleanup(env.stop)
        self.w = self.ws(status='done')
        self.e = self.ins('events', ws_id=self.w, ts='2026-12-20T09:00:00Z', kind='note', text='sample')
        anchor, = trace.anchors(self.w, self.d)
        self.row = dict(schema='trk.trace/1', ticket=self.w, event=self.e, anchor=anchor['anchor'],
                        provider='local', session='a' * 64, version='b' * 64, first=1, last=2)

    def test_only_bounded_metadata_and_exact_ordinals_in_detail(self):
        self.assertNotIn('traces', cli.api_ws(self.d, self.w))
        rows = [dict(self.row, first=i, last=i + 1) for i in range(1, 8)]
        rows[1]['basis'] = 'citation'
        rows[2]['basis'] = 'legacy'
        rows[3]['last'] = 2**63 - 1
        rows.extend([dict(self.row, title='hidden'), dict(self.row, provider='https://invalid')])
        self.path.write_text(''.join(json.dumps(r) + '\n' for r in rows))
        before = self.d.total_changes
        with patch.object(cli, 'connect', side_effect=AssertionError('second connection')):
            detail = cli.api_ws(self.d, self.w)
        self.assertEqual(self.d.total_changes, before)
        self.assertFalse(self.d.in_transaction)
        self.assertEqual(detail.get('traces'), dict(count=7, rows=[
            dict(event=str(self.e), provider='local', first=str(r['first']), last=str(r['last']), basis=basis)
            for r, basis in zip(rows, ['receipt', 'citation', 'legacy', 'receipt', 'receipt'])]))

    def test_current_transaction_can_hide_a_cached_link(self):
        self.path.write_text(json.dumps(self.row))
        self.assertIn('traces', cli.api_ws(self.d, self.w))
        for sql in ("UPDATE workstreams SET comms_rules='restricted'", "UPDATE events SET text='changed'"):
            with self.subTest(sql=sql):
                self.d.execute(sql)
                self.assertNotIn('traces', cli.api_ws(self.d, self.w))
                self.assertTrue(self.d.in_transaction)
                self.d.rollback()
                self.assertIn('traces', cli.api_ws(self.d, self.w))

    def test_optional_index_error_and_no_scans_for_board(self):
        with patch.object(trace, 'links', side_effect=cli.TrkError('oversized')):
            self.assertNotIn('traces', cli.api_ws(self.d, self.w))
        with patch.object(trace, 'links', side_effect=AssertionError('unnecessary lookup')):
            cli.api_board(self.d)
            cli.api_ws(self.d, self.w, history=False)
