"""Read-only workstream detail with a synthetic private index."""
import json
import os
from pathlib import Path
import sqlite3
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
        self.path.write_text(json.dumps(self.row))
        with patch.object(trace, 'links', side_effect=cli.TrkError('oversized')):
            self.assertNotIn('traces', cli.api_ws(self.d, self.w))
        with patch.object(trace, 'links', side_effect=AssertionError('unnecessary lookup')):
            cli.api_board(self.d)
            cli.api_ws(self.d, self.w, history=False)

    def copied(self):
        self.path.write_text(json.dumps(self.row))
        detail = cli.api_ws(self.d, self.w)
        guard = detail.get('trace_context', '')
        self.assertRegex(guard, r'^[0-9a-f]{64}$')
        return ('trace', str(self.w), '--json', '--if-board', guard)

    def refused(self, args):
        code, out, err = self.cli(*args)
        self.assertEqual((code, out), (1, ''))
        self.assertIn('board or index', err)
        for token in (self.tmp, args[-1], self.row['session'], self.row['anchor']):
            self.assertNotIn(token, err)

    def test_copied_lookup_pins_the_open_board_even_with_identical_events(self):
        other = Path(self.tmp, 'other.db')
        db = sqlite3.connect(other)
        self.addCleanup(db.close)
        self.d.backup(db)
        with patch.object(cli, 'DB', str(other)):
            args = self.copied()  # preview uses self.d, not the next command's default
            self.assertEqual(json.loads(self.ok(*args[:3]))['links'], [self.row])
            with patch.object(trace, 'indexed', side_effect=AssertionError('read unrelated index')):
                self.refused(args)
        self.assertEqual(json.loads(self.ok(*args))['links'], [self.row])
        self.d.execute("UPDATE workstreams SET comms_rules='private'")
        self.d.commit()
        self.assertEqual(json.loads(self.ok(*args))['links'], [])

    def test_broken_nearest_cannot_fall_through_to_another_board(self):
        args = self.copied()
        other = Path(self.tmp, 'other.db')
        db = sqlite3.connect(other)
        self.addCleanup(db.close)
        self.d.backup(db)
        Path(self.tmp, 'tracker.db').symlink_to(Path(self.tmp, 'missing.db'))
        with patch.object(cli, 'DB', None), patch.object(os, 'getcwd', return_value=self.tmp), \
                patch.object(cli, 'read_default', return_value=str(other)):
            self.assertEqual(cli.db_resolve(), (str(other), 'default'))
            self.refused(args)

    def test_preview_never_pairs_an_open_connection_with_a_different_default_index(self):
        other = Path(self.tmp, 'other.db')
        db = sqlite3.connect(other)
        self.addCleanup(db.close)
        self.d.backup(db)
        Path(str(other) + '.traces.jsonl').write_text(json.dumps(self.row))
        with patch.dict(os.environ), patch.object(cli, 'DB', str(other)):
            del os.environ['TRK_TRACE_INDEX']
            self.assertNotIn('traces', cli.api_ws(self.d, self.w))

    def test_index_replacement_and_missing_board_do_not_expose_paths(self):
        args = self.copied()
        replacement = self.path.with_suffix('.new')
        replacement.write_text(json.dumps(self.row))
        replacement.replace(self.path)
        self.refused(args)
        with patch.object(cli, 'DB', str(Path(self.tmp, 'private.db'))):
            self.refused(args)
        with patch.dict(os.environ, TRK_TRACE_INDEX=str(Path(self.tmp, 'missing.jsonl'))):
            self.refused(args)

    def test_read_only_lookup_uses_one_index_read_and_rechecks_replacement(self):
        args = self.copied()
        alias = Path(self.tmp, 'alias.db')
        alias.symlink_to(self.db_file)
        with patch.object(cli, 'DB', str(alias)), patch.object(cli, 'connect', wraps=cli.connect) as connect, \
                patch.object(trace, 'open', wraps=open, create=True) as opened:
            self.assertEqual(json.loads(self.ok(*args))['links'], [self.row])
        connect.assert_called_once_with(readonly=True)
        opened.assert_called_once()
        replacement = self.path.with_suffix('.new')
        replacement.write_text(json.dumps(self.row))
        anchors = trace.anchors

        def rotate(ticket, db):
            replacement.replace(self.path)
            return anchors(ticket, db)

        with patch.object(trace, 'anchors', side_effect=rotate):
            self.refused(args)

    def test_board_guard_is_one_exact_value_on_ticket_lookups_only(self):
        ticket, good = str(self.w), 'a' * 64
        for axis, args in (('missing', [ticket, '--if-board']), ('upper', [ticket, '--if-board', good.upper()]),
                           ('duplicate', [ticket, '--if-board', good, '--if-board', good]),
                           ('anchors', ['--anchors', '--json', '--if-board', good])):
            with self.subTest(axis=axis):
                self.assertEqual(self.cli('trace', *args)[0], 64)
