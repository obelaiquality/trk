"""Tests for the config key due_group_min: one due_soon suggestion for many rows of one category on one target date.
Temp folders and synthetic data only. Run: python3 -m unittest tests.test_due_group"""
import json, os, sys, unittest

REAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REAL)
from tests import test_today_lint as T  # noqa: E402  (its Base sets up a temporary board)
cli = T.cli
TODAY = T.TODAY  # Tuesday 2026-12-08: due_soon looks two working days ahead, to 2026-12-10
DUE = '2026-12-09'


class Group(T.Base):
    def config(self, **kw):
        with open(os.path.join(self.tmp, 'c.json'), 'w') as f:
            json.dump(dict({'me': 'Alex'}, **kw), f)
        cli._config_cache.clear()

    def tick(self):
        d = cli.connect()
        try:
            return cli.tick(d, TODAY)
        finally:
            d.close()

    def sugs(self, kind='due_soon', status='open'):
        rows = self.d.execute('SELECT * FROM suggestions WHERE kind=? AND status=? ORDER BY id', (kind, status)).fetchall()
        return rows

    def release(self, n, category='Website', date=DUE, **kw):
        return [self.ws('Page %d' % i, category=category, target_date=date, **kw) for i in range(n)]


class Off(Group):
    def test_default_is_one_suggestion_for_each_row(self):
        self.release(4)
        self.tick()
        self.assertEqual(len(self.sugs()), 4)

    def test_zero_is_off(self):
        self.config(due_group_min=0)
        self.release(4)
        self.tick()
        self.assertEqual(len(self.sugs()), 4)


class Config(Group):
    def test_values(self):
        for bad in (1, -1, 2.5, '3', True, None, [2]):
            self.config(due_group_min=bad)
            code, _, err = self.cli('q', 'needs_me')
            self.assertEqual(code, 1, bad)
            self.assertIn('config: due_group_min must be 0 (off) or a whole number of at least 2', err)
        for ok in (0, 2, 18):
            self.config(due_group_min=ok)
            self.assertEqual(self.cli('q', 'needs_me')[0], 0, ok)


class On(Group):
    def setUp(self):
        super().setUp()
        self.config(due_group_min=3)

    def test_rows_on_one_date_in_one_category_make_one_suggestion(self):
        self.release(18)
        r = self.tick()
        s = self.sugs()
        self.assertEqual(len(s), 1)
        self.assertEqual(s[0]['title'], '18 rows are due %s: Website' % DUE)
        self.assertEqual(s[0]['kind'], 'due_soon')
        self.assertIn('Page 0', s[0]['detail'])
        self.assertIn('and 13 more', s[0]['detail'])
        self.assertEqual(r['new'], 1)

    def test_other_categories_and_dates_stay_separate(self):
        self.release(3)
        self.release(2, category='Kitchen')
        self.release(2, date='2026-12-10')
        self.tick()
        titles = sorted(s['title'] for s in self.sugs())
        self.assertEqual(len(titles), 5)
        self.assertEqual(titles[0], '3 rows are due %s: Website' % DUE)
        self.assertEqual(titles[1:], ['Page 0', 'Page 0', 'Page 1', 'Page 1'])  # the Kitchen pair and the 12-10 pair, one each

    def test_below_the_number_stays_separate(self):
        self.release(2)
        self.tick()
        self.assertEqual(len(self.sugs()), 2)

    def test_repeated_ticks_keep_one_row_and_refresh_the_count(self):
        rows = self.release(3)
        self.tick()
        first = self.sugs()[0]['id']
        for _ in range(3):
            self.assertEqual(self.tick()['new'], 0)
        self.assertEqual(self.d.execute("SELECT count(*) FROM suggestions WHERE kind='due_soon'").fetchone()[0], 1)
        self.ws('Page 9', category='Website', target_date=DUE)
        self.tick()
        s = self.sugs()
        self.assertEqual([x['id'] for x in s], [first])
        self.assertEqual(s[0]['title'], '4 rows are due %s: Website' % DUE)
        self.assertEqual(len(rows), 3)

    def test_it_goes_back_to_separate_ones_when_the_count_falls(self):
        rows = self.release(3)
        self.tick()
        group = self.sugs()[0]['id']
        self.d.execute("UPDATE workstreams SET status='done' WHERE id=?", (rows[0],))
        self.d.commit()
        self.tick()
        open_ = self.sugs()
        self.assertEqual(sorted(s['title'] for s in open_), ['Page 1', 'Page 2'])
        self.assertEqual(self.d.execute('SELECT status FROM suggestions WHERE id=?', (group,)).fetchone()[0], 'expired')

    def test_separate_ones_expire_when_a_group_forms(self):
        self.release(2)
        self.tick()
        self.assertEqual(len(self.sugs()), 2)
        self.ws('Page 7', category='Website', target_date=DUE)
        self.tick()
        self.assertEqual([s['title'] for s in self.sugs()], ['3 rows are due %s: Website' % DUE])
        self.assertEqual(len(self.sugs(status='expired')), 2)

    def test_overdue_and_live_filters(self):
        self.release(3)
        self.release(3, date='2026-12-01')
        self.ws('Parked page', category='Website', target_date=DUE, parked=1, status='parked')
        self.ws('Done page', category='Website', target_date=DUE, status='done')
        self.tick()
        self.assertEqual([s['title'] for s in self.sugs()], ['3 rows are due %s: Website' % DUE])
        self.assertEqual(len(self.sugs('overdue')), 3)  # overdue stays one each

    def test_rows_without_a_category_group_together(self):
        for i in range(3):
            self.ws('Loose %d' % i, target_date=DUE)
        self.tick()
        self.assertEqual([s['title'] for s in self.sugs()], ['3 rows are due %s: no category' % DUE])

    def test_item_due_dates_are_not_grouped(self):
        w = self.ws('Site')
        for i in range(3):
            self.item(w, 'Task %d' % i, status='open', due=DUE)
        self.tick()
        self.assertEqual(len(self.sugs()), 3)


if __name__ == '__main__':
    unittest.main()
