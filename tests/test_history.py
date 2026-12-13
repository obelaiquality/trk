"""P208: the event text cuts an old value to 40 characters; the whole value must stay restorable (trk history).
Synthetic data only. Run: python3 -m unittest tests.test_history"""
import json, os, sys, unittest

REAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REAL)
from tests import test_today_lint as T  # noqa: E402


class History(T.Base):
    LONG = 'Waiting on the supplier quote; the second site visit is booked for the 14th and the permit is filed. ' * 3

    def test_long_status_text_is_restorable_after_an_overwrite(self):
        w = self.ws('Kitchen refit')
        self.ok('set', str(w), 'status_text=' + self.LONG)
        self.ok('set', str(w), 'status_text=done soon')
        rows = json.loads(self.ok('history', str(w), 'status_text', '--json'))
        self.assertEqual(rows[0]['old'], self.LONG)
        self.assertEqual(rows[0]['new'], 'done soon')
        self.ok('set', str(w), 'status_text=' + rows[0]['old'])  # the restore
        self.assertEqual(self.d.execute('SELECT status_text FROM workstreams WHERE id=?', (w,)).fetchone()[0], self.LONG)

    def test_short_values_cost_nothing(self):
        w = self.ws('Kitchen refit')
        self.ok('set', str(w), 'next_step=call them')
        self.ok('set', str(w), 'next_step=call again')
        self.assertIn('no cut values', self.ok('history', str(w)))
        self.assertEqual(self.d.execute("SELECT count(*) FROM sqlite_master WHERE name='event_values'").fetchone()[0], 0)

    def test_export_keeps_them_and_redacted_export_drops_them(self):
        w = self.ws('Kitchen refit')
        self.ok('set', str(w), 'status_text=' + self.LONG)
        self.ok('set', str(w), 'status_text=x')
        self.assertIn(self.LONG, [r['old'] for r in json.loads(self.ok('export', '--json'))['event_values']])
        self.assertNotIn('event_values', json.loads(self.ok('export', '--json', '--redact')))


if __name__ == '__main__':
    unittest.main()
