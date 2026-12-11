"""Tests for part_groups: the config check, `trk facts groups`, the suggestion, the ungrouped_parts lint and the API.
Temp folders and invented data only. Run: python3 -m unittest tests.test_groups"""
import json, unittest

from tests import test_facts as F
from trk import facts

cli = F.cli
# 12 invented parts in four obvious themes; the facts of a theme share words, the themes share none.
THEMES = {
    'money': ['Cart', 'Invoices', 'Refunds'],
    'maps': ['Routes', 'Waypoints', 'Tiles'],
    'sound': ['Music', 'Voices', 'Effects'],
    'login': ['Accounts', 'Passwords', 'Sessions'],
}
WORDS = {
    'money': 'price cents tax currency payment total',
    'maps': 'route distance bearing compass terrain elevation',
    'sound': 'audio volume speaker loudness frequency decibel',
    'login': 'password credential token username lockout identity',
}
PARTS = [p for ps in THEMES.values() for p in ps]


class Groups(F.Base):
    def setUp(self):
        super().setUp()
        self.config(parts=PARTS)

    def fill(self):
        for theme, ps in THEMES.items():
            w = WORDS[theme].split()
            for i, p in enumerate(ps):
                self.save('The %s and %s of %s are checked' % (w[i], w[i + 1], p.lower()), p, 'learned', 'p', 'words=%s, %s' % (w[0], w[1]))


class Config(Groups):
    def refused(self, groups, regex):
        self.config(parts=PARTS, part_groups=groups)
        code, _, err = self.cli('q', 'needs_me')
        self.assertEqual(code, 1, groups)
        self.assertRegex(err, regex)

    def test_a_good_value_keeps_its_order_and_the_config_spelling(self):
        self.config(parts=PARTS, part_groups={'Zeta': ['cart', 'INVOICES'], 'Alpha': ['Music']})
        self.assertEqual(list(cli.config()['part_groups'].items()), [('Zeta', ['Cart', 'Invoices']), ('Alpha', ['Music'])])

    def test_the_default_is_empty(self):
        self.assertEqual(cli.config()['part_groups'], {})

    def test_an_unknown_part(self):
        self.refused({'A': ['Cart', 'Nope']}, r'part_groups names the part .Nope.*add it there first')

    def test_a_part_in_two_groups(self):
        self.refused({'A': ['Cart'], 'B': ['cart']}, r'part Cart is in two groups \(A and B\)')

    def test_other_is_kept_and_names_do_not_repeat(self):
        self.refused({'other': ['Cart']}, r'"Other"')
        self.refused({'A': ['Cart'], 'a': ['Music']}, r'twice')

    def test_wrong_shapes(self):
        for bad in (['Cart'], {'A': 'Cart'}, {'A': []}, {'A': [1]}, {'': ['Cart']}):
            self.refused(bad, r'part_groups must map|group name')


class Listing(Groups):
    def test_groups_command_counts_and_puts_the_rest_under_other(self):
        self.fill()
        self.config(parts=PARTS, part_groups={'Cash': ['Cart', 'Invoices'], 'Sound': ['Music']})
        out = self.ok('facts', 'groups')
        self.assertIn('Cash (2 parts, 2 notes)', out)
        self.assertIn('  Cart (1)', out)
        self.assertIn('Other (9 parts, 9 notes)', out)
        d = json.loads(self.ok('facts', 'groups', '--json'))
        self.assertEqual([g['name'] for g in d], ['Cash', 'Sound', 'Other'])
        self.assertEqual(d[0]['parts'], [{'name': 'Cart', 'count': 1}, {'name': 'Invoices', 'count': 1}])

    def test_without_groups_every_part_is_other(self):
        out = self.ok('facts', 'groups')
        self.assertIn('no part_groups are set', out)
        self.assertIn('Other (12 parts, 0 notes)', out)

    def test_a_part_named_groups_still_reads_as_a_part_with_a_different_word(self):
        self.assertEqual(self.cli('facts', 'groups', 'x')[0], 64)
        self.assertEqual(self.cli('facts', '--n', '3')[0], 64)

    def test_the_api_lists_the_groups(self):
        self.config(parts=PARTS, part_groups={'Cash': ['Cart']})
        d = facts.api_facts(self.d, {})
        self.assertEqual([(g['name'], len(g['parts'])) for g in d['groups']], [('Cash', 1), ('Other', 11)])
        self.assertEqual(d['parts'][0]['words'], [])


class Suggest(Groups):
    def cfgtext(self):
        with open(cli.CONFIG_FILE) as f:
            return f.read()

    def clusters(self, *extra):
        out = self.ok('facts', 'groups', '--suggest', '--json', *extra)
        return json.loads(out)

    def test_the_themes_come_out_as_the_groups(self):
        self.fill()
        d = self.clusters('--n', '4')
        got = sorted(sorted(ps) for ps in d['part_groups'].values())
        self.assertEqual(got, sorted(sorted(ps) for ps in THEMES.values()))
        for name, ws in d['name_words'].items():
            self.assertEqual(len(ws), 2)
            self.assertTrue(name.lower().startswith(ws[0]))

    def test_the_same_input_gives_the_same_output(self):
        self.fill()
        a = self.ok('facts', 'groups', '--suggest')
        self.assertEqual(a, self.ok('facts', 'groups', '--suggest'))
        self.assertEqual(self.ok('facts', 'groups', '--suggest', '--json'), self.ok('facts', 'groups', '--suggest', '--json'))

    def test_default_count_is_the_rounded_square_root(self):
        self.fill()
        self.assertEqual(len(self.clusters()['part_groups']), 3)  # round(sqrt(12))
        names = ['p%d' % i for i in range(25)]
        docs = {p: ['t%d' % (i // 5)] * 2 + ['u%d' % i] for i, p in enumerate(names)}
        self.assertEqual(len(facts.suggest_groups(docs, names)['groups']), 5)  # round(sqrt(25))
        self.assertEqual(len(facts.suggest_groups(docs, names, 2)['groups']), 2)

    def test_it_never_writes_the_config_or_the_log(self):
        self.fill()
        before = (self.n('facts'), self.n('events'), self.cfgtext())
        self.ok('facts', 'groups', '--suggest')
        self.assertEqual(before, (self.n('facts'), self.n('events'), self.cfgtext()))

    def test_the_text_is_json_a_person_can_paste(self):
        self.fill()
        code, out, err = self.cli('facts', 'groups', '--suggest', '--n', '4')
        self.assertEqual(code, 0)
        pasted = json.loads(out)['part_groups']
        self.config(parts=PARTS, part_groups=pasted)  # the config check accepts it as it stands
        self.assertEqual(cli.config()['part_groups'], pasted)
        self.assertIn('nothing is written', err)

    def test_bad_counts(self):
        for n, regex in (('0', r'whole number'), ('x', r'whole number'), ('13', r'more than the 12 parts')):
            code, _, err = self.cli('facts', 'groups', '--suggest', '--n', n)
            self.assertEqual(code, 64, n)
            self.assertRegex(err, regex)

    def test_n_without_suggest(self):
        self.assertEqual(self.cli('facts', 'groups', '--n', '3')[0], 64)

    def test_a_part_with_no_word_in_common_is_left_out_and_stays_under_other(self):
        d = self.clusters('--n', '2')  # no facts: the names share nothing
        self.assertEqual((d['part_groups'], sorted(d['left_out'])), ({}, sorted(PARTS)))
        self.fill()
        self.config(parts=PARTS + ['Zebra'])
        d = self.clusters('--n', '4')
        self.assertEqual(d['left_out'], ['Zebra'])
        self.assertEqual(sum(len(ps) for ps in d['part_groups'].values()), 12)
        code, _, err = self.cli('facts', 'groups', '--suggest')
        self.assertIn('Left out', err)
        self.assertIn('Zebra', err)

    def test_common_words_do_not_chain_most_parts_into_one_group(self):
        """P115: 17 short notes with a few topic words and some words that many parts share. Average-link alone put 12 parts in one group."""
        topics = [w.split() for w in ('price cents tax payment', 'route distance bearing terrain', 'audio volume speaker decibel',
                                      'password token username lockout')]
        common = 'check saved shown value list rule update screen handle store'.split()
        state = [12]

        def roll(n):  # a fixed pseudo-random run, the same on every machine
            state[0] = (state[0] * 1103515245 + 12345) % 2 ** 31
            return (state[0] >> 16) % n
        names, docs = [], {}
        for i in range(17):
            names.append('P%02d' % i)
            docs[names[-1]] = [topics[i % 4][roll(4)] for _ in range(2)] + [common[roll(10)] for _ in range(4)]
        groups = facts.suggest_groups(docs, names)['groups']
        sizes = [len(g['parts']) for g in groups]
        self.assertEqual(len(groups), 4)
        self.assertLessEqual(max(sizes), 8, sizes)  # at most half the parts, twice the average of 17 / 4
        self.assertEqual(sorted(p for g in groups for p in g['parts']), names)
        self.assertEqual(groups, facts.suggest_groups(docs, names)['groups'])

    def test_average_link_cap(self):
        sim = [[1, .9, .8, .1], [.9, 1, .8, .1], [.8, .8, 1, .1], [.1, .1, .1, 1]]
        self.assertEqual(facts.average_link(sim, 2, 2), [[0, 1], [2, 3]])  # 0, 1, 2 would be one chain; the cap stops it at 2
        self.assertEqual(facts.average_link(sim, 1, 2), [[0, 1, 2, 3]])  # no pair fits the cap: the two smallest still merge, so k is reached

    def test_average_link_alone(self):
        sim = [[1, .9, .1, .1], [.9, 1, .1, .1], [.1, .1, 1, .8], [.1, .1, .8, 1]]
        self.assertEqual(facts.average_link(sim, 2), [[0, 1], [2, 3]])
        self.assertEqual(facts.average_link(sim, 4), [[0], [1], [2], [3]])
        self.assertEqual(facts.average_link(sim, 1), [[0, 1, 2, 3]])


class Lint(Groups):
    def rules(self):
        return [f for f in json.loads(self.ok('lint', '--json')) if f['rule'] == 'ungrouped_parts']

    def test_more_than_8_parts_with_some_in_no_group(self):
        self.assertEqual(len(self.rules()), 1)
        self.assertIn('parts in no group (12): Cart, Invoices, Refunds, Routes, Waypoints and 7 more', self.rules()[0]['detail'])
        self.config(parts=PARTS, part_groups={'All': PARTS[:11]})
        self.assertIn('parts in no group (1): Sessions', self.rules()[0]['detail'])
        self.config(parts=PARTS, part_groups={'All': PARTS})
        self.assertEqual(self.rules(), [])

    def test_8_parts_or_fewer_never_fire(self):
        self.config(parts=PARTS[:8])
        self.assertEqual(self.rules(), [])


if __name__ == '__main__':
    unittest.main()
