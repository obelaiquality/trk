"""A brief shows pending mail without moving any reader's place. Temporary boards only."""
import json
import os
import shlex
from unittest import mock

from tests.test_mail import EVIL, Mail
from trk import mail


class BriefMail(Mail):
    def brief(self, target, *args):
        return json.loads(self.ok('brief', str(target), *args, '--json'))

    def places(self):
        return (self.sql('SELECT * FROM cursors ORDER BY name, box'), self.sql('SELECT * FROM claims ORDER BY ws_id'),
                self.sql('SELECT count(*) FROM events'))

    def test_preview_and_full_reads_keep_each_place_until_the_reader_advances(self):
        w, other = self.ws('Import'), self.ws('Export')
        self.claim(w, 'tester')
        self.tell(w, 'earlier')
        self.tell('@tester', 'earlier')
        self.back(other, 'exporter', 'to=tester')
        self.assertEqual(len(self.new('tester')), 3)
        self.tell('@tester', 'new question')
        self.tell(w, 'my own update', 'tester')
        self.back(other, 'exporter', 'to=tester', 'red=one failure', 'lead=check the retry')
        self.tell(w, 'new request')
        before = self.places()
        d = self.brief(w)
        self.assertIn('inbox', d)
        box = d['inbox']
        self.assertEqual((box['for'], box['read_only'], box['more']), ('tester', True, False))
        self.assertEqual([(e['kind'], e['ws_id']) for e in box['mail']], [('tell', w), ('handback', other), ('tell', None)])
        self.assertIn('one failure', box['mail'][1]['preview'])
        self.assertIn('check the retry', box['mail'][1]['preview'])
        self.assertEqual(d['notes'], [], 'a ticket message must not reappear as an unbounded note')
        out = self.ok('brief', str(w), '--as', 'tester')
        self.assertIn('read-only', out)
        self.assertIn('advances', out)
        for row in box['mail']:
            self.assertEqual(row['ref'], 'e%d' % row['id'])
            self.assertIn(row['preview'], out)
        for key in ('fetch', 'peek', 'advance'):
            self.assertIn(box[key], out)
            self.assertTrue(box[key].startswith('TRK_DB=' + self.db_file + ' '))
        self.assertTrue(box['fetch'].endswith(' inbox ' + ' '.join(e['ref'] for e in box['mail'])))
        self.assertIn('inbox --as tester --peek --full', box['peek'])
        self.assertIn('inbox --as tester --full', box['advance'])
        for key in ('fetch', 'peek', 'advance'):
            self.assertEqual(self.places(), before)
            args = shlex.split(box[key])
            self.assertIn('new request', self.ok(*args[args.index('inbox'):]))
        self.assertNotIn('inbox', self.brief(w))
        self.assertEqual(self.new('tester', '--peek'), [])

    def test_explicit_name_environment_and_worktree_never_default_to_the_lead(self):
        w = self.ws()
        target = 'item:%d' % self.item(w)
        for name in ('orchestrator', 'tester', 'builder'):
            self.tell('@' + name, 'for ' + name)
        self.back(self.ws(), 'worker', 'lead=for the lead')
        self.assertEqual(self.brief(target, '--as', 'builder')['inbox']['for'], 'builder')
        self.assertEqual(self.brief(target)['inbox']['for'], 'tester')
        self.usage('brief', str(w), '--as', 'bad name')
        with mock.patch.dict(os.environ, {'TRK_ACTOR': 'tester && echo unsafe'}):
            self.assertNotIn('inbox', self.brief(target))
        os.environ.pop('TRK_ACTOR')
        self.assertNotIn('inbox', self.brief(target))
        self.assertNotIn('for the lead', self.ok('brief', str(w)))
        self.assertEqual(len(self.brief(w, '--as', 'orchestrator')['inbox']['mail']), 2)
        os.chdir(self.folder('builder'))
        with open('.git', 'w') as f:
            f.write('gitdir: /example/worktrees/builder\n')
        with mock.patch.dict(os.environ, {'TRK_PROG': 'python3 tools/board.py task'}):
            box = self.brief(target)['inbox']
            self.assertEqual([e['preview'] for e in box['mail']], ['for builder'])
            self.assertEqual(box['peek'], 'python3 tools/board.py task inbox --as builder --peek --full')

    def test_hidden_sources_and_hidden_targets_do_not_share_mail(self):
        visible = self.ws()
        self.tell('@tester', 'addressed to me')
        for fields in ({'comms_rules': 'internal'}, {'parked': 1}, {'status': 'parked'}, {'status': 'closed'},
                       {'status': 'done'}, {'boundary_ok': 0}, {'data_class': 'finance'}):
            w = self.ws('Reserved')
            self.claim(w, 'tester')
            self.tell(w, 'hidden message')
            self.back(w, 'writer', 'to=tester', 'lead=hidden hand-back')
            self.ok('set', str(w), *['%s=%s' % p for p in fields.items()], 'status_reason=reserved')
            self.assertNotIn('inbox', self.brief(w))
            self.assertNotIn('addressed to me', self.ok('brief', 'item:%d' % self.item(w)))
        self.assertIn('addressed to me', self.ok('brief', str(visible)))
        box = self.brief(visible)['inbox']
        self.assertEqual([e['preview'] for e in box['mail']], ['addressed to me'])
        self.assertFalse(box['more'])
        self.assertGreater(len(self.new('tester', '--peek')), 5)

    def test_ticket_first_even_beyond_the_first_page_and_safe_short_previews(self):
        w = self.ws()
        self.claim(w, 'tester')
        for i in range(mail.PAGE + 1):
            self.tell('@tester', 'interruption %d' % i)
        self.tell(w, EVIL + 'x' * 800 + 'end of message')
        self.tell('@tester', 'another interruption')
        self.assertNotIn('end of message', self.ok('inbox', '--peek', '--full'))
        d = self.brief(w)
        self.assertIn('inbox', d)
        box = d['inbox']
        self.assertTrue(box['more'])
        self.assertEqual(len(box['mail']), 3)
        first = box['mail'][0]
        self.assertEqual(first['ws_id'], w)
        self.assertTrue(first['preview'].endswith('\u2026'))
        self.assertLessEqual(len(first['preview']), mail.SHORT)
        self.assertNotRegex(first['preview'], '[\n<\x1b\u202e]')
        self.assertNotIn('end of message', json.dumps(d))
        self.assertIn('end of message', self.ok('inbox', first['ref']))
        self.assertIn('more pending', self.ok('brief', str(w)))
        self.assertEqual(len(self.new('tester')), mail.PAGE)
        self.assertEqual(len(self.new('tester')), 3)

    def test_handback_recipient_matches_the_exact_name(self):
        w, other = self.ws(), self.ws()
        self.back(other, 'writer', 'to=Tester', 'lead=for another reader')
        self.assertNotIn('inbox', self.brief(w))
        self.assertEqual(self.new('tester', '--peek'), [])
        self.assertEqual(len(self.new('Tester', '--peek')), 1)
