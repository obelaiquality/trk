"""Tests for return on attention (trk/roa.py, trk roa, trk learn, the over_limit tick rule, schema v6, the API).
Temp folders only. Run: python3 -m unittest tests.test_roa"""
import contextlib, io, json, os, shutil, sqlite3, sys, tempfile, unittest
from unittest import mock

REAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REAL)
os.environ['XDG_CONFIG_HOME'] = tempfile.mkdtemp(prefix='trk-xdg-')  # trk init records a default tracker: never the real one
__import__('atexit').register(shutil.rmtree, os.environ['XDG_CONFIG_HOME'], True)
os.environ.pop('TRK_DB', None)
from trk import cli, roa  # noqa: E402

OLD_KINDS = [k for k in cli.ENUMS[('suggestions', 'kind')] if k != 'over_limit']


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix='trk-roa-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db_file = os.path.join(self.tmp, 'r.db')
        with open(os.path.join(self.tmp, 'c.json'), 'w') as f:
            json.dump({'me': 'Alex'}, f)
        keys = ('TRK_ACTOR', 'TRK_SESSION', 'TRK_ME', 'TRK_CONFIG', 'TRK_DB')
        saved = (cli.DB, cli.CONFIG_FILE, {k: os.environ.get(k) for k in keys})
        cli.DB, cli.CONFIG_FILE = self.db_file, os.path.join(self.tmp, 'c.json')
        os.environ['TRK_ACTOR'] = 'tester'
        for k in keys[1:]:
            os.environ.pop(k, None)
        cli._cols_cache.clear()
        cli._config_cache.clear()

        def restore():
            cli.DB, cli.CONFIG_FILE = saved[0], saved[1]
            for k, v in saved[2].items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            cli._cols_cache.clear()
            cli._config_cache.clear()
        self.addCleanup(restore)

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def ok(self, *args):
        code, out, err = self.cli(*args)
        self.assertEqual(code, 0, err)
        return out

    def db(self):
        d = sqlite3.connect(self.db_file)
        d.row_factory = sqlite3.Row
        self.addCleanup(d.close)
        return d

    def ws(self, title='Alpha', category='Engineering'):
        return int(self.ok('add', 'ws', title, 'category=' + category).split()[-1])

    def item(self, ws, title, worth=None, chance=None, hours=None, **more):
        args = ['add', 'item', str(ws), title]
        for k, v in (('roa_worth', worth), ('roa_chance', chance), ('roa_hours', hours)):
            if v is not None:
                args.append('%s=%s' % (k, v))
        args += ['%s=%s' % kv for kv in more.items()]
        return int(self.ok(*args).split()[-1])

    def roa_json(self):
        return json.loads(self.ok('roa', '--json'))


class Formula(unittest.TestCase):
    def test_worth_10_likely_1h_and_20_dollars_is_5_3(self):
        s, cost, ret = roa.score(10, 'likely', 1, tokens_usd=20)
        self.assertEqual(roa.fmt(s), '5.3')
        self.assertAlmostEqual(cost, 1.2)
        self.assertAlmostEqual(ret, 8.0)

    def test_downside_option_and_feedback(self):
        # costly: P*V - (1-P)*0.3V = 0.5*10 - 0.5*3 = 3.5; week 0.8; 1 h -> 2.8
        self.assertAlmostEqual(roa.score(10, 'maybe', 1, undo='costly')[0], 2.8)
        # one-way: 5 - 5 = 0
        self.assertAlmostEqual(roa.score(10, 'maybe', 1, undo='one-way')[0], 0.0)
        # option value adds to V in the win branch only: 0.5*(10+10) = 10; day 1.0
        self.assertAlmostEqual(roa.score(10, 'maybe', 1, know='day', opens=10)[0], 10.0)
        self.assertAlmostEqual(roa.score(10, 'likely', 1, know='later')[0], 0.4 * 8)

    def test_estimate_factor_scales_hours(self):
        self.assertAlmostEqual(roa.score(10, 'likely', 1, factor=2.0)[0], 0.8 * 8 / 2)

    def test_fmt_never_prints_negative_zero(self):
        self.assertEqual(roa.fmt(-0.04), '0.0')
        self.assertEqual(roa.fmt(-0.6), '-0.6')


class Portfolio(Base):
    def setUp(self):
        super().setUp()
        self.ok('init')
        self.w = self.ws()

    def test_set_and_score_through_the_cli(self):
        i = self.item(self.w, 'Draft the status')
        self.ok('set', 'item:%d' % i, 'roa_worth=10', 'roa_chance=likely', 'roa_hours=1')
        sid = 'a1'
        self.ok('add', 'session', 'session_id=' + sid, 'cost_usd=20', 'item_id=%d' % i)
        d = self.roa_json()
        self.assertEqual((d['rows'][0]['score'], d['rows'][0]['call']), (5.3, 'Fund'))
        self.assertEqual(d['rows'][0]['tokens_usd'], 20.0)
        self.assertEqual(d['rows'][0]['hours'], 1.2)

    def test_defaults_for_the_optional_answers(self):
        i = self.item(self.w, 'Plain')
        row = self.db().execute('SELECT roa_undo, roa_know, roa_opens, roa_worth FROM items WHERE id=?', (i,)).fetchone()
        self.assertEqual(tuple(row), ('easy', 'week', 0, None))

    def test_bad_values_are_rejected_cleanly(self):
        i = self.item(self.w, 'X')
        for f in ('roa_worth=7', 'roa_chance=sure', 'roa_hours=0', 'roa_hours=-1', 'roa_opens=5', 'roa_undo=never',
                  'roa_know=soon', 'actual_hours=-2'):
            code, out, err = self.cli('set', 'item:%d' % i, f)
            self.assertEqual(code, 1, f)
            self.assertIn(f.split('=')[0], err)
            self.assertNotIn('Traceback', err)
        self.ok('set', 'item:%d' % i, 'actual_hours=0')

    def test_check_constraints_hold_below_the_write_path(self):
        d = self.db()
        i = self.item(self.w, 'X')
        for sql in ('UPDATE items SET roa_worth=7', 'UPDATE items SET roa_chance=\'sure\'',
                    'UPDATE items SET roa_hours=0', 'UPDATE items SET actual_hours=-1'):
            with self.assertRaises(sqlite3.IntegrityError):
                d.execute(sql + ' WHERE id=%d' % i)

    def test_call_fund_later_cut_and_the_budget_line(self):
        # score 12.8 (1 h), 6.4 (2 h, week), 3.2 (4 h)... budget 20 h; the 18 h item scores above the hurdle but does not fit
        a = self.item(self.w, 'A fund', 30, 'likely', 1)       # 0.8*24/1 = 19.2
        b = self.item(self.w, 'B fund', 10, 'likely', 4)       # 0.8*8/4 = 1.6
        big = self.item(self.w, 'C later', 30, 'likely', 18)   # 0.8*24/18 = 1.07, 1+4+18 > 20
        small = self.item(self.w, 'D below', 3, 'likely', 1)   # 0.8*2.4/1 = 1.92 ranks above B and C
        cut = self.item(self.w, 'E cut', 3, 'unlikely', 8, roa_undo='one-way')  # negative return
        self.item(self.w, 'F unscored')
        d = self.roa_json()
        calls = {r['id']: r['call'] for r in d['rows']}
        self.assertEqual(calls, {a: 'Fund', small: 'Fund', b: 'Fund', big: 'Later', cut: 'Cut'})
        self.assertEqual([r['id'] for r in d['rows']], [a, small, b, big, cut])
        self.assertEqual(d['budget']['used'], 6.0)  # 1 + 1 + 4
        self.assertEqual(d['unscored'], 1)
        out = self.ok('roa')
        self.assertTrue(out.startswith('6.0 of 20 h used'))
        self.assertIn('---- 20 h this week ----', out)
        self.assertLess(out.index('item:%d ' % b), out.index('this week'))
        self.assertLess(out.index('this week'), out.index('item:%d ' % big))
        self.assertIn('1 open item is not scored yet.', out)

    def test_funding_stops_at_the_first_item_that_does_not_fit(self):
        a = self.item(self.w, 'A', 100, 'likely', 15)   # 0.8*80/15 = 4.3, fund
        b = self.item(self.w, 'B', 100, 'likely', 10)   # 6.4: ranks first, fund (10), then A (25 > 20) does not fit
        c = self.item(self.w, 'C', 10, 'likely', 1)     # 6.4... use a smaller one that would fit after A fails
        d = self.roa_json()
        by = {r['id']: r['call'] for r in d['rows']}
        self.assertEqual(by[b], 'Fund')
        self.assertEqual(by[a], 'Later')
        # a small item that ranks below the one that did not fit is Later too: the line is one straight cut
        e = self.item(self.w, 'E', 3, 'maybe', 1)       # 0.8*1.5 = 1.2 (>= hurdle), would fit in 9 h left
        by = {r['id']: r['call'] for r in self.roa_json()['rows']}
        self.assertEqual(by[e], 'Later')
        self.assertEqual(by[c], 'Fund')

    def test_hurdle_and_budget_come_from_config(self):
        with open(os.path.join(self.tmp, 'c.json'), 'w') as f:
            json.dump({'me': 'Alex', 'roa_budget_hours': 1, 'roa_hurdle': 5, 'roa_hour_value': 50}, f)
        cli._config_cache.clear()
        a = self.item(self.w, 'A', 10, 'likely', 1)     # 0.8*8/1 = 6.4: fund
        b = self.item(self.w, 'B', 10, 'likely', 2)     # 3.2 < hurdle 5: cut
        d = self.roa_json()
        self.assertEqual({r['id']: r['call'] for r in d['rows']}, {a: 'Fund', b: 'Cut'})
        self.assertEqual(d['budget']['limit'], 1.0)
        self.assertEqual(d['budget']['hour_value'], 50.0)

    def test_bad_config_value_is_an_error(self):
        with open(os.path.join(self.tmp, 'c.json'), 'w') as f:
            json.dump({'roa_budget_hours': 0}, f)
        cli._config_cache.clear()
        self.assertEqual(self.cli('roa')[0], 1)

    def test_closed_and_parked_items_are_left_out(self):
        a = self.item(self.w, 'Done', 10, 'likely', 1)
        self.ok('done', 'item:%d' % a, 'finished')
        w2 = self.ws('Beta')
        self.item(w2, 'Hidden', 10, 'likely', 1)
        self.ok('park', str(w2), 'later')
        self.assertEqual(self.roa_json()['rows'], [])
        for status in ('closed', 'done'):  # open items under a finished workstream are not on the portfolio either
            w3 = self.ws('Finished ' + status)
            self.item(w3, 'Left over', 10, 'likely', 1)
            self.ok('set', str(w3), 'status=' + status, 'status_reason=x')
        self.assertEqual(self.roa_json()['rows'], [])

    def test_one_decimal_everywhere_and_no_fund_line_position(self):
        with open(os.path.join(self.tmp, 'c.json'), 'w') as f:
            json.dump({'roa_budget_hours': 12.25}, f)
        cli._config_cache.clear()
        i = self.item(self.w, 'Big', 100, 'likely', 30)   # does not fit: no Fund row at all
        self.ok('set', 'item:%d' % i, 'actual_hours=1.26')
        d = self.roa_json()
        r = d['rows'][0]
        self.assertEqual((r['call'], r['actual_hours'], r['tokens_usd']), ('Later', 1.3, 0.0))
        self.assertNotIn('cost_hours', r)
        self.assertEqual(d['budget']['limit'], 12.2)
        out = self.ok('roa')
        self.assertIn('0.0 of 12.2 h used', out)
        self.assertLess(out.index('this week'), out.index('item:%d' % i))  # the line sits above the first row

    def test_text_in_a_real_column_cannot_break_the_tick_or_the_list(self):
        i = self.item(self.w, 'Crafted', 10, 'likely', 1)
        d = self.db()
        d.execute("UPDATE items SET actual_hours='abc' WHERE id=?", (i,))
        d.commit()
        self.assertEqual(self.roa_json()['rows'][0]['actual_hours'], None)
        self.ok('tick')
        d.execute("UPDATE items SET roa_hours='abc' WHERE id=?", (i,))
        d.commit()
        self.assertEqual(self.roa_json()['rows'], [])
        self.ok('tick')
        self.ok('learn')

    def test_empty_board_text(self):
        self.assertIn('no scored items', self.ok('roa'))


class OverLimit(Base):
    def setUp(self):
        super().setUp()
        self.ok('init')
        self.w = self.ws()

    def keys(self):
        r = json.loads(self.ok('tick', '--json'))
        return [x for x in r['suggestions'] if x['kind'] == 'over_limit']

    def test_fires_above_one_and_a_half_times_the_estimate(self):
        i = self.item(self.w, 'Slow one', 10, 'likely', 2)
        self.ok('set', 'item:%d' % i, 'actual_hours=3')
        self.assertEqual(self.keys(), [])  # exactly 1.5x is not over
        self.ok('set', 'item:%d' % i, 'actual_hours=3.1')
        rows = self.keys()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['item_id'], i)
        self.assertIn('3.1 of 2 h', rows[0]['detail'])
        self.ok('set', 'item:%d' % i, 'actual_hours=1')
        self.assertEqual(self.keys(), [])  # the suggestion expires when the condition clears

    def test_roa_json_flags_it_and_a_closed_item_is_quiet(self):
        i = self.item(self.w, 'Slow', 10, 'likely', 2, actual_hours=5)
        self.assertTrue(self.roa_json()['rows'][0]['over_limit'])
        self.ok('done', 'item:%d' % i, 'ok')
        self.assertEqual(self.keys(), [])


class Learn(Base):
    def setUp(self):
        super().setUp()
        self.ok('init')
        self.w = self.ws()

    def closed(self, n, est, act, ws=None):
        for k in range(n):
            i = self.item(ws or self.w, 'c%d-%s-%s' % (k, est, act), 10, 'likely', est)
            self.ok('set', 'item:%d' % i, 'actual_hours=%s' % act)
            self.ok('done', 'item:%d' % i, 'x')

    def learn(self):
        return json.loads(self.ok('learn', '--json'))['proposals']

    def test_needs_five_closed_items_with_both_hours(self):
        self.closed(4, 1, 2)
        self.assertEqual(self.learn(), [])
        self.assertIn('no estimate note', self.ok('learn'))
        i = self.item(self.w, 'no actual', 10, 'likely', 1)  # closed without hours does not count
        self.ok('done', 'item:%d' % i, 'x')
        self.assertEqual(self.learn(), [])
        self.closed(1, 1, 2)
        p = self.learn()
        self.assertEqual(len(p), 1)
        self.assertEqual((p[0]['category'], p[0]['factor'], p[0]['n']), ('Engineering', 2.0, 5))
        self.assertIn('2.0× longer than you guessed (5 items)', p[0]['text'])

    def test_closed_workstream_is_not_delivered_work(self):
        gone = self.ws('Taken over', 'Product')
        self.closed(5, 1, 3, gone)
        self.ok('set', str(gone), 'status=closed', 'status_reason=Another team took it over')
        self.assertEqual(self.learn(), [])  # done items under a closed workstream do not count
        shipped = self.ws('Shipped', 'Product')
        self.closed(5, 1, 3, shipped)
        self.ok('done', str(shipped), 'Released')
        p = self.learn()
        self.assertEqual([(x['category'], x['n'], x['factor']) for x in p], [('Product', 5, 3.0)])  # done counts

    def test_median_not_mean(self):
        self.closed(3, 1, 1.5)   # 1.5
        self.closed(2, 1, 20)    # outliers
        self.assertEqual(self.learn()[0]['factor'], 1.5)

    def test_clamped_to_half_and_three(self):
        self.closed(5, 1, 10)
        self.assertEqual(self.learn()[0]['factor'], 3.0)
        w2 = self.ws('Beta', 'Product')
        self.closed(5, 10, 1, w2)
        by = {p['category']: p['factor'] for p in self.learn()}
        self.assertEqual(by['Product'], 0.5)
        self.assertIn('as long as you guessed', [p for p in self.learn() if p['category'] == 'Product'][0]['text'])

    def test_quiet_band_shows_nothing(self):
        for act in (0.8, 1.0, 1.25):
            w = self.ws('W%s' % act, 'Admin')
            self.closed(5, 1, act, w)
        self.assertEqual(self.learn(), [])

    def test_accept_stores_the_factor_and_scores_use_it(self):
        self.closed(5, 1, 2)
        db = cli.connect()
        with cli.Tx(db):
            text = roa.answer(db, 'Engineering', 'accept')
        self.assertIn('accepted', text)
        db.close()
        self.assertEqual(self.learn(), [])  # answered: quiet until five more items close
        i = self.item(self.w, 'New', 10, 'likely', 1)
        row = [r for r in self.roa_json()['rows'] if r['id'] == i][0]
        self.assertEqual(row['factor'], 2.0)
        self.assertEqual(row['hours'], 2.0)
        self.assertEqual(row['score'], 3.2)  # 0.8*8/2
        self.closed(5, 1, 2)
        self.assertEqual(len(self.learn()), 1)  # five more closed: asks again

    def test_dismiss_changes_no_factor(self):
        self.closed(5, 1, 2)
        db = cli.connect()
        with cli.Tx(db):
            roa.answer(db, 'Engineering', 'dismiss')
        db.close()
        self.assertEqual(self.learn(), [])
        i = self.item(self.w, 'New', 10, 'likely', 1)
        self.assertEqual([r for r in self.roa_json()['rows'] if r['id'] == i][0]['factor'], 1.0)

    def test_answer_rejects_unknown_category_and_action(self):
        self.closed(5, 1, 2)
        db = cli.connect()
        self.addCleanup(db.close)
        with self.assertRaises(ValueError):
            roa.answer(db, 'Nope', 'accept')
        with self.assertRaises(ValueError):
            roa.answer(db, 'Engineering', 'maybe')

    def test_api_post_logs_an_event(self):
        self.closed(5, 1, 2)
        db = cli.connect()
        self.addCleanup(db.close)
        d = cli.post_roa_learn(db, {'category': 'Engineering', 'action': 'accept'}, 'ui')
        self.assertEqual(d['learn'], [])
        ev = db.execute("SELECT kind, text FROM events WHERE text LIKE 'roa learn:%'").fetchall()
        self.assertEqual([(e['kind']) for e in ev], ['note'])
        with self.assertRaises(cli.TrkError):
            cli.post_roa_learn(db, {'category': 'Engineering', 'action': 'accept', 'x': 1}, 'ui')


class Migration(Base):
    def old_db(self, version):
        kinds = {('suggestions', 'kind'): OLD_KINDS}
        with mock.patch.object(cli, 'SCHEMA_VERSION', version), mock.patch.dict(cli.ENUMS, kinds):
            self.ok('init')
        cli._cols_cache.clear()
        d = sqlite3.connect(self.db_file)
        self.assertNotIn('roa_worth', [r[1] for r in d.execute('PRAGMA table_info(items)')])
        self.assertEqual(d.execute('PRAGMA user_version').fetchone()[0], version)
        d.execute("INSERT INTO workstreams(id, title, category) VALUES(1, 'Keep', 'Engineering')")
        d.execute("INSERT INTO items(id, ws_id, title) VALUES(7, 1, 'Old item')")
        d.execute("INSERT INTO suggestions(kind, title, dedupe_key, item_id) VALUES('stale', 'Old row', 'k1', 7)")
        d.commit()
        return d

    def check_upgraded(self, d):
        d.close()
        out = self.ok('init')
        self.assertIn('schema v%d' % cli.SCHEMA_VERSION, out)
        d = self.db()
        self.assertEqual(d.execute('PRAGMA user_version').fetchone()[0], cli.SCHEMA_VERSION)
        r = d.execute('SELECT roa_worth, roa_chance, roa_hours, roa_undo, roa_know, roa_opens, actual_hours FROM items WHERE id=7').fetchone()
        self.assertEqual(tuple(r), (None, None, None, 'easy', 'week', 0, None))
        self.assertEqual(d.execute("SELECT title FROM suggestions WHERE dedupe_key='k1'").fetchone()[0], 'Old row')
        d.execute("INSERT INTO suggestions(kind, title, dedupe_key) VALUES('over_limit', 'New kind', 'k2')")  # CHECK now allows it
        with self.assertRaises(sqlite3.IntegrityError):
            d.execute('UPDATE items SET roa_worth=7 WHERE id=7')
        d.rollback()
        d.close()
        self.ok('set', 'item:7', 'roa_worth=10', 'roa_chance=likely', 'roa_hours=1')
        self.assertEqual(self.roa_json()['rows'][0]['score'], 6.4)
        self.assertEqual(self.ok('init').count('schema v%d' % cli.SCHEMA_VERSION), 1)  # idempotent

    def test_v5_upgrades_to_v6(self):
        d = self.old_db(5)
        with self.assertRaises(sqlite3.IntegrityError):  # the old CHECK refuses the new kind
            d.execute("INSERT INTO suggestions(kind, title, dedupe_key) VALUES('over_limit', 'x', 'kk')")
        self.assertIn('was v5', (lambda: (d.close(), self.ok('init'))[1])())
        d = sqlite3.connect(self.db_file)
        self.check_upgraded(d)

    def test_v3_upgrades_to_v6(self):
        d = self.old_db(3)
        self.check_upgraded(d)

    def test_a_fresh_database_is_current(self):
        self.ok('init')
        self.assertEqual(self.db().execute('PRAGMA user_version').fetchone()[0], cli.SCHEMA_VERSION)
        self.assertIn('actual_hours', [r[1] for r in self.db().execute('PRAGMA table_info(items)')])

    def test_old_databases_are_refused_until_init(self):
        self.old_db(5).close()
        self.assertEqual(self.cli('roa')[0], 1)


class Api(Base):
    def test_api_roa_has_the_portfolio_and_the_note(self):
        self.ok('init')
        w = self.ws()
        self.item(w, 'A', 10, 'likely', 1)
        db = cli.connect()
        self.addCleanup(db.close)
        d = cli.api_roa(db)
        self.assertEqual(set(d), {'rows', 'budget', 'unscored', 'learn'})
        self.assertEqual(d['rows'][0]['score'], 6.4)

    def test_demo_has_scored_items(self):
        self.ok('demo')
        self.assertTrue(self.roa_json()['rows'])


if __name__ == '__main__':
    unittest.main()
