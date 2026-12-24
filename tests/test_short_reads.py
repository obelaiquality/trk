"""Short reads for agents: `trk facts`, `trk show --brief`, the list options, errors in a pipe, help, briefs, ended tickets and appends.
Sizes are characters / 4, a rough count of tokens. Temp folders and invented data only. Run: python3 -m unittest tests.test_short_reads"""
import json, os, subprocess, sys, unittest

REAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REAL)
from tests import test_today_lint as T  # noqa: E402  (its Base sets up a temporary board)
cli = T.cli

WORDS = ('amber basket copper delta ember fabric garnet harbor indigo juniper kettle linen marble nickel orchid pepper quartz ribbon '
         'saffron timber umber velvet walnut yarrow').split()
PARTS = ['%s desk' % w.capitalize() for w in WORDS]


def text(seed, n):
    """n invented words; the same seed gives the same text."""
    return ' '.join(WORDS[(seed * 7 + i * (seed % 5 + 3)) % len(WORDS)] for i in range(n))


def tokens(s):
    return len(s) // 4


class Base(T.Base):
    def config(self, **kw):
        with open(os.path.join(self.tmp, 'c.json'), 'w') as f:
            json.dump(dict({'me': 'Alex'}, **kw), f)
        cli._config_cache.clear()

    def bad(self, *args, code=1):
        c, out, err = self.cli(*args)
        self.assertEqual(c, code, (args, out, err))
        return err

    def js(self, *args):
        return json.loads(self.ok(*args, '--json'))


class Facts(Base):
    def setUp(self):
        super().setUp()
        self.config(parts=PARTS + ['Empty desk'])
        for i in range(240):  # 24 parts with 10 facts each
            self.ins('facts', part=PARTS[i % 24], kind='learned', text='note %d: %s' % (i, text(i, 18)), proof='run %d' % i)
        self.rare = self.ins('facts', part=PARTS[3], kind='decided', text='The zeppelin list opens on the second click', proof='trial', words='airship')
        for i in range(300):  # a busy log about the same word must not hide the fact
            self.ins('events', actor='tester', kind='note', text='zeppelin zeppelin zeppelin run %d' % i)

    def test_no_argument_names_the_parts_and_not_every_fact(self):
        out, whole = self.ok('facts'), self.ok('facts', '--all')
        self.assertGreater(tokens(whole), 6000)
        self.assertLess(tokens(out), 300)
        self.assertIn('Amber desk (10)', out)
        self.assertIn('Delta desk (11)', out)
        self.assertIn('no facts yet: Empty desk', out)
        self.assertIn('trk facts <word>', out)
        self.assertEqual(self.ok('facts', '--limit', '0'), whole)  # nothing is replaced here, so both are every current fact

    def test_groups_give_one_line_each(self):
        self.config(parts=PARTS, part_groups={'Front': PARTS[:3], 'Back': PARTS[3:]})
        self.assertIn('Front: Amber desk (10), Basket desk (10), Copper desk (10)\n', self.ok('facts'))

    def test_a_word_that_is_no_part_searches_the_facts(self):
        out = self.ok('facts', 'zeppelin')
        self.assertIn('f%d ' % self.rare, out)
        self.assertIn('Delta desk', out)
        self.assertEqual(len(out.splitlines()), 2, out)
        self.assertIn('f%d ' % self.rare, self.ok('facts', 'airship', 'list'))  # several words, and a search word
        self.assertEqual(self.ok('facts', 'delta desk').splitlines()[0], 'Delta desk (11)')  # a part wins

    def test_a_word_has_a_limit_and_says_what_is_left(self):
        out = self.ok('facts', 'garnet')
        rows = [ln for ln in out.splitlines() if ln.startswith('f')]
        self.assertEqual(len(rows), 10)
        self.assertRegex(out, r'\(\d+ more: --limit 0\)')
        self.assertIn('"Garnet desk" (10)', out.splitlines()[0])
        self.assertGreater(len(self.ok('facts', 'garnet', '--limit', '0').splitlines()), 40)

    def test_nothing_found_is_an_error_with_the_near_part(self):
        self.assertIn("no part 'xylophone'", self.bad('facts', 'xylophone'))
        self.assertIn('trk facts lists the 25 parts', self.bad('facts', 'xylophone'))
        self.assertIn('did you mean "Empty desk"', self.bad('facts', 'Emptydesk'))

    def test_json_stays_whole_and_a_word_has_the_same_shape(self):
        whole = self.js('facts')
        self.assertEqual((len(whole), sum(len(p['facts']) for p in whole)), (25, 241))
        hit = self.js('facts', 'zeppelin')
        self.assertEqual([(p['part'], [f['id'] for f in p['facts']], p['older']) for p in hit], [('Delta desk', [self.rare], [])])
        few = self.js('facts', 'garnet', '--limit', '3', '--fields', 'id,text')
        self.assertEqual({tuple(f) for p in few for f in p['facts']}, {('id', 'text')})
        self.assertEqual(sum(len(p['facts']) for p in few), 3)

    def test_older_facts_with_a_word_need_all(self):
        self.ok('fact', 'retire', str(self.rare), 'why=no longer true')
        self.bad('facts', 'zeppelin')
        self.assertIn('[retired: no longer true]', self.ok('facts', 'zeppelin', '--all'))


class Show(Base):
    def setUp(self):
        super().setUp()
        self.next = 'Open the ledger and ' + text(3, 90) + ' then stop'
        self.a = self.ws('Import runs twice', priority='P1', next_step=self.next, waiting_on='Sam', details=text(1, 200), outcome=text(2, 60))
        self.b = self.ws('Label printer', priority='P2')
        self.ins('dependencies', ws_id=self.a, blocked_by_ws=self.b, type='other')
        for i in range(12):
            self.ins('items', ws_id=self.a, title='Task %d %s' % (i, text(i, 20)), status='open', owner='Alex')
            self.ins('events', ws_id=self.a, actor='worker', kind='note', text='Result %d %s' % (i, text(i, 60)))
        self.ins('events', ws_id=self.a, actor='worker', kind='field', text='health: green -> amber')

    def test_brief_is_six_short_lines_with_the_whole_next_step(self):
        out, whole = self.ok('show', str(self.a), '--brief'), self.ok('show', str(self.a))
        self.assertLessEqual(len(out.splitlines()), 6)
        self.assertGreater(tokens(whole), 1200)
        self.assertLess(tokens(out), 260)
        self.assertEqual(out.splitlines()[0], '#%d Import runs twice [in_progress P1]' % self.a)
        for part in ('next: ' + self.next + '\n', 'waits on: Sam; ws #%d Label printer [in_progress]' % self.b, 'open items: 12', 'worker: Result 11'):
            self.assertIn(part, out)

    def test_several_ids_in_one_call(self):
        out = self.ok('show', str(self.a), '%d,#%d' % (self.b, self.a), '--brief')
        self.assertEqual([ln for ln in out.splitlines() if ln.startswith('#')],
                         ['#%d Import runs twice [in_progress P1]' % self.a, '#%d Label printer [in_progress P2]' % self.b])
        self.assertIn('\n\n#%d Label printer\n' % self.b, self.ok('show', str(self.a), str(self.b)))
        self.assertEqual([d['workstream']['id'] for d in self.js('show', str(self.a), str(self.b))], [self.a, self.b])
        self.assertEqual(self.js('show', str(self.a))['workstream']['id'], self.a)  # one id: the object as before

    def test_a_wrong_id_does_not_hide_the_others(self):
        for extra in ((), ('--brief',), ('--fields', 'title')):
            code, out, err = self.cli('show', '999', str(self.b), *extra)
            self.assertEqual((code, err), (1, 'trk: workstream 999 not found\n'))
            self.assertIn('Label printer', out)

    def test_a_cut_text_says_so_and_full_shows_it(self):
        out = self.ok('show', str(self.a))
        self.assertIn('  next_step      ' + self.next + '\n', out)
        for ln in out.splitlines():
            if '\u2026' in ln:
                self.assertRegex(ln, r'\u2026 \[\+\d+: --full\]$')
        self.assertGreater(out.count(': --full]'), 10)
        full = self.ok('show', str(self.a), '--full')
        self.assertNotIn('\u2026', full)
        self.assertIn(text(1, 200), full)

    def test_fields_are_whole_and_a_wrong_name_gets_the_right_one(self):
        self.assertEqual(self.ok('show', str(self.a), '--fields', 'next,open_items'),
                         '#%d next_step: %s\n#%d open_items: 12\n' % (self.a, self.next, self.a))
        self.assertEqual(self.js('show', str(self.a), '--fields', 'status'), {'id': self.a, 'status': 'in_progress'})
        self.assertIn("did you mean 'next_step'", self.bad('show', str(self.a), '--fields', 'nextstep', code=64))
        self.assertIn('trk brief item:4', self.bad('show', 'item:4', code=64))


if __name__ == '__main__':
    unittest.main()
