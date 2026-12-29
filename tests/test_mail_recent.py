"""A read-only view of new arrivals behind an older inbox page. Temporary boards only."""
import json

from tests.test_mail import Mail


class Recent(Mail):
    def places(self):
        return (self.sql('SELECT * FROM cursors ORDER BY name, box'),
                self.sql('SELECT * FROM claims ORDER BY ws_id'), self.sql('SELECT count(*) FROM events'))

    def test_pending_beyond_first_page(self):
        ticket, review = self.ws('Import'), self.ws('Review')
        self.claim(ticket, 'first')
        self.tell(ticket, 'already read')
        self.new('first')
        oldest = [self.tell('@iris', 'old %d' % i).split()[1] for i in range(50)]
        direct = self.tell('@iris', 'check the build').split()[1]
        self.back(review, 'writer', 'to=iris', 'lead=review the fix')
        report = 'e%d' % self.sql("SELECT max(id) FROM events WHERE kind='handback'")[0][0]
        urgent = self.tell(ticket, 'stop the release').split()[1]
        self.ok('release', str(ticket), '--as', 'first')
        self.claim(ticket, 'iris')
        self.tell(ticket, 'my own update', 'iris')
        self.tell('@Iris', 'different case')
        self.back(review, 'writer', 'to=iris2')
        for restriction in ({'comms_rules': 'ask'}, {'boundary_ok': 0}, {'data_class': 'hr'}, {'parked': 1}):
            hidden = self.ws('Reserved', **restriction)
            self.back(hidden, 'writer', 'to=iris', 'lead=restricted answer')

        peek = ('inbox', '--as', 'iris', '--peek')
        before = self.places()
        tail = self.ok(*peek, '--full').splitlines()[-1]
        self.assertIn(urgent, tail.split(), 'the newest pending ticket message is invisible after the first 50')
        with self.subTest(axis='oldest page with references only'):
            self.assertIn('--recent --peek', tail)
            page = json.loads(self.ok(*peek, '--json'))
            self.assertEqual([r['ref'] for r in page['mail']], oldest)
            self.assertEqual(page['recent_refs'], [urgent, report, direct])
            self.assertTrue(page['more'])
            self.assertNotIn('stop the release', json.dumps(page))
        with self.subTest(axis='new holder and exact address'):
            recent = json.loads(self.ok(*peek, '--recent', '--json'))
            self.assertEqual(recent['for'], 'iris')
            self.assertTrue(recent['more'])
            expected = [urgent, report, direct] + oldest[::-1]
            self.assertEqual([r['ref'] for r in recent['mail']], expected[:50])
            self.assertEqual([(r['from'], r['ws_id']) for r in recent['mail'][:3]],
                             [('lead', ticket), ('writer', review), ('lead', None)])
            full = self.ok(*peek, '--recent', '--full')
            self.assertIn('stop the release', full)
            self.assertNotIn('restricted answer', full)
            self.assertEqual(self.new('first', '--recent', '--peek'), [])
            self.assertEqual(self.new('Iris', '--recent', '--peek'), [('lead', None, 'different case')])
        with self.subTest(axis='no acknowledgment or history lookup'):
            self.usage('inbox', '--recent', '--as', 'iris')
            self.usage(*peek, '--recent', urgent)
            self.usage(*peek, '--recent', '--finished', str(ticket), '--full')
            self.usage(*peek, '--recent', '--as', 'Iris')
            self.usage('inbox', '--recent', '--peek', '--as', 'iris\nto: first')
            self.assertEqual(self.places(), before)
        with self.subTest(axis='advance only the oldest page'):
            self.assertEqual([m[2] for m in self.new('iris')], ['old %d' % i for i in range(50)])
            left = json.loads(self.ok(*peek, '--recent', '--json'))
            self.assertEqual([r['ref'] for r in left['mail']], [urgent, report, direct])
            self.assertFalse(left['more'])
            self.assertEqual([m[1] for m in self.new('iris')[:3]], [None, review, ticket])
            self.assertEqual(self.new('iris', '--recent', '--peek'), [])

    def test_exact_page_has_no_more_mail(self):
        for i in range(50):
            self.tell('@iris', 'message %d' % i)
        for flags in (('--peek',), ('--peek', '--recent'), ()):
            with self.subTest(flags=flags):
                page = json.loads(self.ok('inbox', '--as', 'iris', '--json', *flags))
                self.assertEqual(len(page['mail']), 50)
                self.assertFalse(page['more'])
                self.assertNotIn('recent_refs', page)
        self.assertEqual(self.new('iris'), [])

    def test_only_restricted_mail_beyond_the_page(self):
        from unittest import mock
        from trk import mail
        ticket = self.ws('Reserved')
        self.claim(ticket, 'iris')
        self.tell('@iris', 'ordinary note')
        self.tell(ticket, 'restricted message')
        self.ok('set', str(ticket), 'comms_rules=ask')
        before = self.places()
        with mock.patch.object(mail, 'PAGE', 1):
            peek = ('inbox', '--as', 'iris', '--peek', '--json')
            page = json.loads(self.ok(*peek))
            recent = json.loads(self.ok(*peek, '--recent'))
        self.assertTrue(page['more'])
        self.assertNotIn('recent_refs', page)
        self.assertFalse(recent['more'])
        self.assertEqual([e['text'] for e in recent['mail']], ['ordinary note'])
        self.assertEqual(self.places(), before)
