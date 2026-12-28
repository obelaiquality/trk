"""Moving an item changes the work a reader is about to finish."""
import json

from tests.test_worktrees import Board
from trk import cli


class ItemTransfer(Board):
    def test_old_destination_brief_cannot_finish_incoming_work_P1624(self):
        for axis in ('set', 'close'):
            with self.subTest(axis=axis):
                source = self.ws('Original')
                target = self.ws('Destination')
                item = self.item(source, 'Original task')
                self.ok('event', str(target), 'Reviewed')
                before = json.loads(self.ok('brief', str(target), '--json'))['revision']
                if axis == 'set':
                    self.ok('set', 'item:%d' % item, 'ws_id=%d' % target, 'title=Updated task')
                else:
                    self.ok('done', str(source), 'Transferred', '--items', 'move=%d' % target)

                finish = ('done', str(target), 'Checked', '--items', 'close', '--if-event')
                self.assertIn('changed since', self.bad(*finish, before))
                self.assertEqual(self.status(target), 'in_progress')
                self.assertEqual(tuple(self.sql('SELECT ws_id,status FROM items WHERE id=?', item)[0]), (target, 'open'))
                current = json.loads(self.ok('brief', str(target), '--json'))
                self.assertNotEqual(current['revision'], before)
                self.assertEqual(current['open_items'], 1)
                events = self.sql('SELECT ws_id,kind,text FROM events WHERE item_id=? ORDER BY id', item)
                self.assertEqual([e['ws_id'] for e in events], [source, target])
                self.assertIn('ws_id: %d -> %d' % (source, target), events[0]['text'])
                self.assertEqual(events[1]['kind'], 'field')
                self.assertEqual(events[1]['text'], 'An item moved here.')
                self.ok(*finish, current['revision'])
                self.assertEqual(self.status(target), 'done')

    def test_edit_or_same_parent_records_just_the_usual_event(self):
        parent = self.ws()
        item = self.item(parent)
        for field in ('priority=P1', 'ws_id=%d' % parent):
            count = self.sql('SELECT count(*) FROM events')[0][0]
            self.ok('set', 'item:%d' % item, field)
            self.assertEqual(self.sql('SELECT count(*) FROM events')[0][0], count + 1)

    def test_assignment_from_no_parent_and_both_events_roll_back_together(self):
        parent = self.ws()
        item = self.item(None)
        cli.update_row(self.d, 'items', item, {'ws_id': parent})
        self.assertEqual([r[0] for r in self.sql('SELECT ws_id FROM events ORDER BY id')], [None, parent])
        self.d.rollback()
        self.assertIsNone(self.sql('SELECT ws_id FROM items WHERE id=?', item)[0][0])
        self.assertFalse(self.sql('SELECT id FROM events'))
