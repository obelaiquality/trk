"""Tests for facts: schema v11, `trk fact`, `trk facts`, search, the crowded_part lint, the redacted export and the two GET endpoints.
Temp folders and invented data only. Run: python3 -m unittest tests.test_facts"""
import http.client, json, os, socket, sqlite3, sys, threading, unittest
from contextlib import closing
from unittest import mock

REAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REAL)
from tests import test_today_lint as T  # noqa: E402  (its Base sets up a temporary board)
cli = T.cli
from trk import facts  # noqa: E402

PARTS = ['Checkout', 'Sync']


class Base(T.Base):
    def setUp(self):
        super().setUp()
        self.config(parts=PARTS)

    def config(self, **kw):
        with open(os.path.join(self.tmp, 'c.json'), 'w') as f:
            json.dump(dict({'me': 'Alex'}, **kw), f)
        cli._config_cache.clear()

    def n(self, table):
        return self.d.execute('SELECT count(*) FROM %s' % table).fetchone()[0]

    def add(self, text, part='Checkout', kind='decided', proof='a test run', *more):
        return self.cli('fact', 'add', text, 'part=' + part, 'kind=' + kind, 'proof=' + proof, *more)

    def save(self, text, *a, **k):
        code, out, err = self.add(text, *a, **k)
        self.assertEqual(code, 0, err)
        return int(out.split()[2])


class AcrossTasks(Base):
    def test_a_matching_worker_sees_the_source_and_its_counterexample_P1579(self):
        # Use the board format, so the same brief can be checked on older readers.
        for context, terms, observation, proof in (
            ('art', 'canopy,clock', 'One clock stood out under a short canopy', 'A single camera view'),
            ('software', 'retry,invoice', 'One invoice survived a delayed retry', 'A single network trace'),
        ):
            with self.subTest(context=context):
                source, past = self.ws('First test', status='done'), self.ws('A counterexample')
                target = self.ws('Check ' + terms.replace(',', ' and '))
                fact = self.save(observation, 'Sync', 'learned', proof, 'ws=%d' % source, 'words=' + terms)
                event = self.ins('events', actor='reviewer', ws_id=past, kind='lesson',
                                 text=json.dumps(dict(fact=fact, outcome='contradicted', proof='Second case')))
                ready = json.loads(self.ok('brief', str(target), '--json'))
                self.assertEqual([f['id'] for f in ready['facts']], [fact])
                self.assertEqual([(r['fact'], r.get('source'), r['proof'], r['last'], r['ref'])
                                  for r in ready.get('lessons', [])],
                                 [(fact, source, proof, 'contradicted on #%d' % past, 'e%d' % event)])
                text = self.ok('brief', str(target))
                self.assertIn('Evidence from #%d' % source, text)
                self.assertIn('lesson %d f%d ' % (target, fact), text)
                self.assertNotIn('applied|contradicted|unclear', text)


class Refusals(Base):
    def refused(self, args, regex, code=None):
        before = (self.n('facts'), self.n('events'))
        c, out, err = self.cli(*args)
        self.assertIn(c, (1, 64) if code is None else (code,), out)
        self.assertRegex(err, regex)
        self.assertEqual((self.n('facts'), self.n('events')), before, 'a refusal writes nothing')
        return err

    def test_part_not_in_config_names_the_allowed_parts(self):
        self.refused(['fact', 'add', 'x y', 'part=Other', 'kind=learned', 'proof=p'], r'Checkout, Sync.*add it to "parts"')

    def test_empty_parts_says_how_to_add(self):
        self.config()
        self.refused(['fact', 'add', 'x y', 'part=Any', 'kind=learned', 'proof=p'], r'no parts are set.*"parts"')

    def test_no_part_at_all(self):
        self.refused(['fact', 'add', 'x y', 'kind=learned', 'proof=p'], r'needs part=')

    def test_part_matches_without_case_and_stores_the_config_spelling(self):
        fid = self.save('Money is held in cents', part='cHECKOUT')
        self.assertEqual(self.d.execute('SELECT part FROM facts WHERE id=?', (fid,)).fetchone()[0], 'Checkout')

    def test_no_proof(self):
        self.refused(['fact', 'add', 'x y', 'part=Sync', 'kind=learned'], r'needs proof')
        self.refused(['fact', 'add', 'x y', 'part=Sync', 'kind=learned', 'proof=  '], r'needs proof')

    def test_no_kind_and_a_wrong_kind(self):
        self.refused(['fact', 'add', 'x y', 'part=Sync', 'proof=p'], r'needs kind=decided\|learned\|dropped')
        self.refused(['fact', 'add', 'x y', 'part=Sync', 'kind=guess', 'proof=p'], r'needs kind=')

    def test_text_over_25_words_says_the_count(self):
        self.refused(['fact', 'add', ' '.join(['word'] * 26), 'part=Sync', 'kind=learned', 'proof=p'], r'26 words; the limit is 25')
        self.save(' '.join('w%d' % i for i in range(25)), part='Sync')  # 25 is fine

    def test_empty_text(self):
        self.refused(['fact', 'add', '   ', 'part=Sync', 'kind=learned', 'proof=p'], r'needs its text')

    def test_more_than_8_search_words(self):
        self.refused(['fact', 'add', 'x y', 'part=Sync', 'kind=learned', 'proof=p', 'words=a,b,c,d,e,f,g,h,i'], r'9 search words; the limit is 8')
        self.save('x y', part='Sync', kind='learned', proof='p')
        self.assertEqual(self.add('another thing', 'Sync', 'learned', 'p', 'words=a, b, c, d, e, f, g, h')[0], 0)

    def test_picture_rules(self):
        self.refused(['fact', 'add', 'x y', 'part=Sync', 'kind=learned', 'proof=p', 'picture=../etc/passwd'], r'not a picture or video path')
        self.refused(['fact', 'add', 'x y', 'part=Sync', 'kind=learned', 'proof=p', 'picture=media/1/gone.png'], r'not in a media folder')
        self.refused(['fact', 'add', 'x y', 'part=Sync', 'kind=learned', 'proof=p', 'picture=media/1/doc.txt'], r'not a picture')
        os.makedirs(os.path.join(self.tmp, 'media', '1'))
        with open(os.path.join(self.tmp, 'media', '1', 'ok.png'), 'wb') as f:
            f.write(b'\x89PNG')
        code, out, err = self.add('a shown thing', 'Sync', 'learned', 'p', 'picture=media/1/ok.png')
        self.assertEqual(code, 0, err)

    def test_replaces_absent_replaced_and_other_part(self):
        a = self.save('Money is held in cents')
        b = self.save('Money is kept as whole cents, no decimals', 'Checkout', 'decided', 'p', 'replaces=%d' % a)
        self.refused(['fact', 'add', 'brand new idea here', 'part=Checkout', 'kind=learned', 'proof=p', 'replaces=99'], r'there is no fact 99')
        self.refused(['fact', 'add', 'brand new idea here', 'part=Checkout', 'kind=learned', 'proof=p', 'replaces=%d' % a],
                     r'already replaced by fact %d: use replaces=%d' % (b, b))
        self.refused(['fact', 'add', 'brand new idea here', 'part=Sync', 'kind=learned', 'proof=p', 'replaces=%d' % b],
                     r'in part Checkout, not Sync')
        self.refused(['fact', 'add', 'brand new idea here', 'part=Sync', 'kind=learned', 'proof=p', 'replaces=x'], r'not a fact id')

    def test_ws_and_date_and_unknown_field(self):
        self.refused(['fact', 'add', 'x y', 'part=Sync', 'kind=learned', 'proof=p', 'ws=999'], r'no such workstream')
        self.refused(['fact', 'add', 'x y', 'part=Sync', 'kind=learned', 'proof=p', 'on=2999-01-01'], r'in the future')
        self.refused(['fact', 'add', 'x y', 'part=Sync', 'kind=learned', 'proof=p', 'on=soon'], r'not a date')
        self.refused(['fact', 'add', 'x y', 'part=Sync', 'kind=learned', 'proof=p', 'color=red'], r'unknown field')

    def test_almost_the_same_names_the_fact_and_the_way_out(self):
        a = self.save('Prices are stored in whole cents')
        err = self.refused(['fact', 'add', 'Prices stored in cents always', 'part=Checkout', 'kind=decided', 'proof=p'],
                           r'almost the same as fact %d in Checkout: "Prices are stored in whole cents"' % a)
        self.assertIn('replaces=%d' % a, err)
        self.assertIn('--new', err)
        self.assertEqual(self.add('Prices stored in cents always', 'Checkout', 'decided', 'p', '--new')[0], 0)

    def test_same_words_in_another_part_are_fine(self):
        self.save('Prices are stored in whole cents')
        self.save('Prices are stored in whole cents', part='Sync')

    def test_a_replaced_fact_no_longer_counts_as_a_repeat(self):
        a = self.save('Prices are stored in whole cents')
        self.save('Amounts use decimal strings from now on', 'Checkout', 'decided', 'p', 'replaces=%d' % a)
        self.save('Prices are stored in whole cents')  # the old one is gone from the current set

    def test_retire_needs_why_and_a_current_fact(self):
        a = self.save('Money is held in cents')
        self.refused(['fact', 'retire', str(a)], r'needs why=')
        self.refused(['fact', 'retire', '99', 'why=gone'], r'there is no fact 99')
        self.assertEqual(self.cli('fact', 'retire', str(a), 'why=no longer true')[0], 0)
        self.refused(['fact', 'retire', str(a), 'why=again'], r'already retired')
        self.refused(['fact', 'add', 'brand new idea here', 'part=Checkout', 'kind=learned', 'proof=p', 'replaces=%d' % a], r'is retired')

    def test_text_with_an_equals_sign_survives(self):
        fid = self.save('Set mode=fast for the batch run')
        self.assertEqual(self.d.execute('SELECT text FROM facts WHERE id=?', (fid,)).fetchone()[0], 'Set mode=fast for the batch run')

    def test_usage_without_arguments(self):
        self.assertEqual(self.cli('fact')[0], 64)
        self.assertEqual(self.cli('fact', 'add')[0], 64)


class OneRowZeroEvents(Base):
    def test_save_replace_retire_write_no_event(self):
        ev, rows = self.n('events'), self.n('facts')
        a = self.save('Money is held in cents')
        self.assertEqual((self.n('facts'), self.n('events')), (rows + 1, ev))
        b = self.save('Totals are summed per basket before tax', 'Checkout', 'learned', 'p', 'replaces=%d' % a)
        self.assertEqual((self.n('facts'), self.n('events')), (rows + 2, ev))
        self.assertEqual(self.cli('fact', 'retire', str(b), 'why=superseded')[0], 0)
        self.assertEqual((self.n('facts'), self.n('events')), (rows + 2, ev))
        self.assertEqual(self.d.execute('SELECT replaced_by FROM facts WHERE id=?', (a,)).fetchone()[0], b)

    def test_a_fact_cannot_be_reached_by_add_or_set(self):
        self.assertEqual(self.cli('add', 'fact', 'x')[0], 64)
        self.assertEqual(self.cli('set', 'fact:1', 'text=x')[0], 64)

    def test_actor_session_and_date_are_stored(self):
        fid = self.save('Money is held in cents', 'Checkout', 'decided', 'p', 'on=2026-11-02')
        r = self.d.execute('SELECT * FROM facts WHERE id=?', (fid,)).fetchone()
        self.assertEqual((r['actor'], r['ts'][:10]), ('tester', '2026-11-02'))


class Listing(Base):
    def test_current_newest_first_and_all_marks_the_older(self):
        a = self.save('Money is held in cents', 'Checkout', 'decided', 'p', 'on=2026-11-01')
        b = self.save('Totals are summed per basket', 'Checkout', 'learned', 'p', 'on=2026-11-05')
        c = self.save('Totals are summed per line instead', 'Checkout', 'learned', 'p', 'replaces=%d' % b, '--new')
        out = self.ok('facts', 'Checkout')
        self.assertLess(out.index('f%d' % c), out.index('f%d' % a))
        self.assertNotIn('f%d ' % b, out)
        full = self.ok('facts', 'checkout', '--all')
        self.assertIn('[replaced by f%d]' % c, full)
        js = json.loads(self.ok('facts', 'Checkout', '--all', '--json'))
        self.assertEqual([x['id'] for x in js[0]['facts']], [c, a])
        self.assertEqual([x['id'] for x in js[0]['older']], [b])

    def test_unknown_part_and_empty_board(self):
        self.assertEqual(self.cli('facts', 'Nope')[0], 1)
        self.assertIn('(no facts)', self.ok('facts'))

    def test_show_follows_the_chain(self):
        a = self.save('Money is held in cents')
        b = self.save('Money is kept as integers only', 'Checkout', 'decided', 'p', 'replaces=%d' % a)
        out = self.ok('fact', 'show', str(b))
        self.assertIn('f%d' % a, out)
        self.assertIn('replaced by f%d' % b, out)
        js = json.loads(self.ok('fact', 'show', str(b), '--json'))
        self.assertEqual([x['id'] for x in js['replaced']], [a])
        self.assertEqual(self.cli('fact', 'show', '99')[0], 1)

    def test_a_part_that_left_the_config_still_lists(self):
        self.save('Money is held in cents')
        self.config(parts=['Sync'])
        self.assertIn('Checkout (1)', self.ok('facts'))


class Migration(Base):
    def v10_board(self):
        """A board that was made by v10 code, with rows in several tables."""
        self.d.close()
        os.remove(self.db_file)
        with mock.patch.object(cli, 'SCHEMA_VERSION', 10):
            self.ok('init')
            db = sqlite3.connect(self.db_file)
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], 10)
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_master WHERE name='facts'").fetchone())
            db.execute("INSERT INTO workstreams(title,status) VALUES('Old row','in_progress')")
            db.execute("INSERT INTO items(ws_id,title) VALUES(1,'Old item')")
            db.execute("INSERT INTO events(ws_id,kind,text) VALUES(1,'note','an old note')")
            db.commit()
            db.close()
        self.d = sqlite3.connect(self.db_file)
        self.addCleanup(self.d.close)
        self.d.row_factory = sqlite3.Row

    def snapshot(self):
        return {t: [tuple(r) for r in self.d.execute('SELECT * FROM %s ORDER BY rowid' % t)] for t in cli.ALL_TABLES if t != 'facts'}

    def test_v10_migrates_without_loss(self):
        self.v10_board()
        before = self.snapshot()
        before["workstreams"] = [row + (None, None) for row in before["workstreams"]]  # queue_rank and stage start unset
        search_before = self.d.execute('SELECT count(*) FROM search').fetchone()[0]
        out = self.ok('init')
        self.assertIn('schema v%d' % cli.SCHEMA_VERSION, out)
        self.assertIn('was v10', out)
        self.assertEqual(self.d.execute('PRAGMA user_version').fetchone()[0], cli.SCHEMA_VERSION)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.n('facts'), 0)
        self.assertEqual(self.d.execute('SELECT count(*) FROM search').fetchone()[0], search_before)
        self.assertEqual(self.save('Money is held in cents'), 1)
        self.assertIn('schema v%d' % cli.SCHEMA_VERSION, self.ok('init'))  # idempotent
        self.assertEqual(self.n('facts'), 1)

    def test_old_code_opens_a_newer_file(self):
        self.save('Money is held in cents')
        now = cli.SCHEMA_VERSION
        with mock.patch.object(cli, 'SCHEMA_VERSION', 10):
            self.ws('Old row')
            db = cli.connect()  # refuses only user_version < SCHEMA_VERSION
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], now)
            db.close()
            self.assertEqual(self.cli('q', 'needs_me')[0], 0)
            self.assertIn('Old row', self.ok('ls', '--all'))


class Search(Base):
    def test_a_plain_question_finds_a_fact(self):
        fid = self.save('Prices are stored in whole cents', 'Checkout', 'decided', 'p', 'words=money, rounding')
        for q in ('how are prices stored?', 'what is the rule for money', 'Why do we round?'.replace('round', 'rounding')):
            rows = json.loads(self.ok('search', q, '--json'))
            self.assertIn(('fact', str(fid)), [(r['kind'], r['ref']) for r in rows], q)

    def test_and_comes_first_and_facts_before_the_rest_and_events_last(self):
        self.ws('Zebra crossing plan')
        self.ok('event', '1', 'zebra crossing was painted')
        fid = self.save('The zebra crossing needs paint twice', 'Sync', 'learned', 'p')
        kinds = [r['kind'] for r in json.loads(self.ok('search', 'zebra crossing', '--json'))]
        self.assertEqual(kinds[0], 'fact')
        self.assertEqual(kinds[-1], 'event')
        self.assertIn('ws', kinds)
        rows = json.loads(self.ok('search', 'zebra crossing', '--json'))
        self.assertEqual(len({(r['kind'], r['ref']) for r in rows}), len(rows), 'no duplicates')
        self.assertEqual(rows[0]['ref'], str(fid))

    def test_the_or_fill_adds_after_the_and_rows(self):
        self.ws('Alpha launch plan')
        self.ws('Beta only here')
        rows = json.loads(self.ok('search', 'alpha beta', '--json'))
        self.assertEqual({r['title'] for r in rows if r['kind'] == 'ws'}, {'Alpha launch plan', 'Beta only here'})

    def test_odd_input_never_raises(self):
        self.save('Money is held in cents')
        for q in ('"', '""', '*', '^', '-', 'NEAR', 'NEAR(a b)', ':', 'a:b', '\U0001F600', 'the of and', 'AND OR NOT', '(', ')', '"a', "a'b",
                  'title:x', '{', '}', 'kind:fact', '-x', 'x*', '\x00', 'a ' * 200):
            code, out, err = self.cli('search', q, '--json')
            self.assertEqual(code, 0, (q, err))
            json.loads(out)
            with closing(cli.connect()) as db:
                self.assertIsInstance(cli.do_search(db, q), list)

    def test_a_board_without_facts_loses_no_result(self):
        self.ws('Billing revamp plan')
        self.ws('Billing wording')
        self.ok('event', '1', 'billing note about the plan')
        self.item(1, 'Billing check')
        qs = ('billing', 'billing plan', 'plan', 'bill*', 'wording billing', 'zzz')
        db = cli.connect()
        self.addCleanup(db.close)
        for q in qs:
            old = {(r['kind'], r['ref']) for r in db.execute(
                "SELECT kind, ref FROM search WHERE search MATCH ? ORDER BY rank LIMIT 30", (cli.fts_query(q),))}
            new = {(r['kind'], r['ref']) for r in cli.do_search(db, q)}
            self.assertTrue(old <= new, (q, old - new))

    def test_limit(self):
        for i in range(5):
            self.ws('Crowd %d' % i)
        self.assertEqual(len(json.loads(self.ok('search', 'crowd', '--limit', '2', '--json'))), 2)
        self.assertGreater(len(json.loads(self.ok('search', 'crowd', '--limit', '0', '--json'))), 2)  # 0 = all
        self.assertEqual(self.cli('search', 'crowd', '--limit', '1001')[0], 64)
        self.assertEqual(self.cli('search', 'crowd', '--limit', 'x')[0], 64)

    def test_replaced_and_retired_facts_leave_the_index(self):
        a = self.save('Quokka rule one')
        b = self.save('Quokka rule two is different now', 'Checkout', 'decided', 'p', 'replaces=%d' % a, '--new')
        refs = lambda: [r['ref'] for r in json.loads(self.ok('search', 'quokka', '--json')) if r['kind'] == 'fact']
        self.assertEqual(refs(), [str(b)])
        self.ok('fact', 'retire', str(b), 'why=wrong')
        self.assertEqual(refs(), [])

    def test_a_fact_is_in_the_index_once(self):
        a = self.save('Quokka rule one')
        self.assertEqual(self.d.execute("SELECT count(*) FROM search WHERE kind='fact'").fetchone()[0], 1)
        self.d.execute('UPDATE facts SET text=? WHERE id=?', ('Quokka rule edited', a))
        self.d.commit()
        self.assertEqual(self.d.execute("SELECT count(*) FROM search WHERE kind='fact'").fetchone()[0], 1)


class SearchRanking(Base):
    def found(self, q):
        return [(r['kind'], r['ref']) for r in json.loads(self.ok('search', q, '--json'))]

    def test_the_or_stage_matches_whole_words_not_prefixes(self):
        windy = self.save('Wind gusts snap the mast', 'Sync', 'learned', 'p')
        self.ws('Goldfish pond')
        got = self.found('does the team win much')
        self.assertNotIn(('fact', str(windy)), got)
        self.assertEqual(self.found('does the team go far'), [])  # "go" is not "goldfish"

    def test_the_and_stage_still_matches_prefixes(self):
        windy = self.save('Wind gusts snap the mast', 'Sync', 'learned', 'p')
        self.assertIn(('fact', str(windy)), self.found('win'))

    def test_endings_still_match_in_the_or_stage(self):
        fid = self.save('Masts are lowered before a storm', 'Sync', 'learned', 'p')
        self.assertIn(('fact', str(fid)), self.found('when should the mast be lowered at sea'))

    def test_more_different_words_beat_one_rare_word(self):
        many = self.save('The mast rope and knot are tied first', 'Sync', 'learned', 'p')
        rare = self.save('Quasar quasar quasar', 'Sync', 'learned', 'p', '--new')
        got = self.found('mast rope knot quasar')
        self.assertEqual([r for r in got if r[0] == 'fact'], [('fact', str(many)), ('fact', str(rare))])

    def test_a_fact_found_by_or_stands_before_an_event_found_by_and(self):
        self.ws('Harbour')
        self.ok('event', '1', 'mast rope knot')
        fid = self.save('The mast is old', 'Sync', 'learned', 'p')
        got = self.found('mast rope knot')
        self.assertEqual(got[0], ('fact', str(fid)))
        self.assertEqual(got[-1][0], 'event')


class PartWords(Base):
    def setUp(self):
        super().setUp()
        self.config(parts=PARTS, part_words={'checkout': ['till', 'Baskets', 'pay']})
        self.fid = self.save('Money is held in cents', 'Checkout', 'decided', 'p')
        self.other = self.save('The till drawer sticks', 'Sync', 'learned', 'p')

    def found(self, q):
        return [(r['kind'], r['ref']) for r in json.loads(self.ok('search', q, '--json'))]

    def test_another_word_for_a_part_finds_its_facts(self):
        self.assertIn(('fact', str(self.fid)), self.found('what about the basket'))  # stem of Baskets
        self.config(parts=PARTS)
        self.assertNotIn(('fact', str(self.fid)), self.found('what about the basket'))

    def test_a_direct_match_ranks_before_a_part_word_match(self):
        got = self.found('how does the till work')
        self.assertEqual([x for x in got if x[0] == 'fact'], [('fact', str(self.other)), ('fact', str(self.fid))])

    def test_the_part_name_is_stored_in_the_config_spelling(self):
        self.assertEqual(cli.config()['part_words'], {'Checkout': ['till', 'Baskets', 'pay']})

    def test_config_refusals(self):
        for bad, regex in (({'Nope': ['x']}, r'part_words names the part .Nope.*add it there first'),
                           ({'Checkout': ['w%d' % i for i in range(21)]}, r'21 words; the limit is 20'),
                           ({'Checkout': 'till'}, r'part_words must map'), (['x'], r'part_words must map'),
                           ({'Checkout': [1]}, r'part_words must map')):
            self.config(parts=PARTS, part_words=bad)
            code, _, err = self.cli('q', 'needs_me')
            self.assertEqual(code, 1, bad)
            self.assertRegex(err, regex)
        self.config(parts=PARTS, part_words={'Checkout': ['w%d' % i for i in range(20)]})
        self.assertEqual(self.cli('q', 'needs_me')[0], 0)


class Lint(Base):
    def put(self, n, part='Checkout'):
        for i in range(n):
            self.ins('facts', part=part, kind='learned', text='fact number %d' % i, proof='p')

    def rules(self):
        return [f for f in json.loads(self.ok('lint', '--json')) if f['rule'] == 'crowded_part']

    def test_26_current_facts_fire_and_25_do_not(self):
        self.put(25)
        self.assertEqual(self.rules(), [])
        self.put(1)
        r = self.rules()
        self.assertEqual(len(r), 1)
        self.assertIn('26 current facts: merge some, or split the part', r[0]['detail'])

    def test_replaced_and_retired_do_not_count(self):
        self.put(26)
        self.d.execute("UPDATE facts SET retired_why='old' WHERE id<=3")
        self.d.commit()
        self.assertEqual(self.rules(), [])

    def test_other_parts_do_not_add_up(self):
        self.put(20)
        self.put(20, 'Sync')
        self.assertEqual(self.rules(), [])


class Export(Base):
    def test_redacted_export_drops_the_rows_and_the_full_export_keeps_them(self):
        self.save('Money is held in cents', 'Checkout', 'decided', 'secret proof words')
        full = json.loads(self.ok('export', '--json'))
        self.assertEqual(len(full['facts']), 1)
        red = json.loads(self.ok('export', '--json', '--redact'))
        self.assertEqual(red['facts'], [])
        self.assertNotIn('secret proof words', json.dumps(red))
        self.assertIn('facts', json.loads(self.ok('stats', '--json'))['counts'])


class Config(Base):
    def test_parts_must_be_a_list_of_names_without_repeats(self):
        for bad in ('x', 3, [1], [''], ['A', 'a'], None):
            self.config(parts=bad)
            code, _, err = self.cli('q', 'needs_me')
            self.assertEqual(code, 1, bad)
            self.assertIn('config: parts', err)
        self.config(parts=[])
        self.assertEqual(self.cli('q', 'needs_me')[0], 0)


class Demo(T.Base):
    def test_demo_has_three_parts_and_facts_but_no_events_for_them(self):
        self.ok('demo', '--force')
        rows = self.d.execute('SELECT part, count(*) c FROM facts GROUP BY part').fetchall()
        self.assertEqual(len(rows), 3)
        self.assertGreaterEqual(self.d.execute('SELECT count(*) FROM facts').fetchone()[0], 6)
        self.assertEqual(self.d.execute("SELECT count(*) FROM events WHERE text LIKE '%fact%'").fetchone()[0], 0)
        self.assertIn('Sync', self.ok('facts'))
        self.assertEqual(self.d.execute('SELECT count(*) FROM facts WHERE replaced_by IS NOT NULL').fetchone()[0], 1)


class Api(Base):
    def setUp(self):
        super().setUp()
        s = socket.socket()
        s.bind(('127.0.0.1', 0))
        self.port = s.getsockname()[1]
        s.close()
        threading.Thread(target=self.serve, daemon=True).start()
        for _ in range(200):
            try:
                socket.create_connection(('127.0.0.1', self.port), timeout=0.2).close()
                break
            except OSError:
                threading.Event().wait(0.02)
        self.cookie = 'trk_%d=%s' % (self.port, cli.ui_token())

    def serve(self):
        import contextlib, io
        with contextlib.redirect_stdout(io.StringIO()):
            cli.serve(self.port)

    def req(self, path, method='GET', cookie=True, host=None):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=8)
        h = {'Host': host or '127.0.0.1:%d' % self.port}
        if cookie:
            h['Cookie'] = self.cookie
        c.request(method, path, headers=h)
        r = c.getresponse()
        body = r.read().decode()
        c.close()
        return r.status, body

    def get(self, path):
        st, body = self.req(path)
        return st, json.loads(body)

    def test_parts_in_config_order_with_count_and_cover(self):
        os.makedirs(os.path.join(self.tmp, 'media', '1'))
        for name in ('a.png', 'b.png'):
            with open(os.path.join(self.tmp, 'media', '1', name), 'wb') as f:
                f.write(b'\x89PNG')
        self.save('Money is held in cents', 'Sync', 'decided', 'p', 'picture=media/1/a.png', 'on=2026-11-01')
        self.save('Totals are summed per basket', 'Sync', 'learned', 'p', 'picture=media/1/b.png', 'on=2026-11-09')
        self.save('A later fact with no picture', 'Sync', 'learned', 'p', 'on=2026-11-20')
        st, d = self.get('/api/facts')
        self.assertEqual(st, 200)
        self.assertEqual([(p['name'], p['count'], p['cover']) for p in d['parts']], [('Checkout', 0, None), ('Sync', 3, 'media/1/b.png')])
        self.assertIsNone(d['parts'][0]['newest'])
        self.assertEqual(d['parts'][1]['newest']['text'], 'A later fact with no picture')
        self.assertEqual(d['groups'], [])

    def test_one_part_has_facts_older_and_tasks(self):
        w = self.ws('Fix the card form')
        a = self.save('Money is held in cents', 'Checkout', 'decided', 'p', 'ws=%d' % w)
        b = self.save('Money is kept as whole integers', 'Checkout', 'decided', 'p', 'replaces=%d' % a)
        st, d = self.get('/api/facts?part=checkout')
        self.assertEqual(st, 200)
        self.assertEqual(d['part'], 'Checkout')
        self.assertEqual([f['id'] for f in d['facts']], [b])
        self.assertEqual([f['id'] for f in d['older']], [a])
        self.assertEqual(d['tasks'], [{'id': w, 'title': 'Fix the card form', 'status': 'in_progress'}])

    def test_unknown_part_is_404(self):
        self.assertEqual(self.req('/api/facts?part=Nope')[0], 404)
        self.assertEqual(self.get('/api/facts?part=')[0], 200)

    def test_the_guards(self):
        self.assertEqual(self.req('/api/facts', cookie=False)[0], 403)
        self.assertEqual(self.req('/api/facts?part=Sync', cookie=False)[0], 403)
        self.assertEqual(self.req('/api/facts', host='evil.example')[0], 403)
        self.assertEqual(self.req('/api/facts?part=Sync', host='evil.example')[0], 403)

    def test_a_write_method_is_refused(self):
        st, _ = self.req('/api/facts', method='POST')
        self.assertIn(st, (403, 404, 405))
        st, _ = self.req('/api/facts', method='DELETE')
        self.assertIn(st, (403, 404, 405))
        self.assertEqual(self.n('facts'), 0)


class Dupes(Base):
    def test_workstreams_and_facts_that_say_nearly_the_same(self):
        a = self.ws('Paint the hall ceiling')
        b = self.ws('Paint the hall ceiling again')
        self.ws('Order new windows')
        self.ws('Paint the hall ceiling', status='done')  # not live: left out
        f1 = self.save('The cart total is held in whole cents')
        f2 = self.save_new('The cart total is held as whole cents')
        self.save('Sync runs every five minutes', 'Sync')
        out = self.ok('dupes')
        self.assertIn('workstreams %d and %d' % (a, b), out)
        self.assertEqual(out.count('workstreams '), 1)
        self.assertIn('Checkout: facts f%d and f%d' % (f1, f2), out)
        self.assertNotIn('Sync', out)
        found = json.loads(self.ok('dupes', '--json'))
        self.assertEqual(found['workstreams'][0]['ids'], [a, b])
        self.assertEqual(found['workstreams'][0]['shared'], ['ceiling', 'hall', 'paint'])
        self.assertEqual(found['facts'][0]['part'], 'Checkout')

    def save_new(self, text):
        code, out, err = self.add(text, 'Checkout', 'decided', 'a test run', '--new')
        self.assertEqual(code, 0, err)
        return int(out.split()[2])

    def test_it_only_prints(self):
        self.ws('Paint the hall ceiling')
        self.ws('Paint the hall ceiling again')
        before = (self.n('workstreams'), self.n('events'))
        self.ok('dupes')
        self.assertEqual((self.n('workstreams'), self.n('events')), before)

    def test_nothing_alike(self):
        self.ws('Order new windows')
        self.ws('Plan the garden')
        self.assertEqual(self.ok('dupes'), '(no near copies)\n')
        self.assertEqual(self.cli('dupes', 'x')[0], 64)


if __name__ == '__main__':
    unittest.main()
