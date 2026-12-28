"""Tests for reply tracking: expects_reply, next_chase, supersede, `trk nudge`, the tick rules and reply matching (schema v9).
Temp folders and synthetic data only. Run: python3 -m unittest tests.test_replies"""
import contextlib, io, json, os, shutil, sqlite3, sys, tempfile, unittest
from unittest import mock

REAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REAL)
os.environ['XDG_CONFIG_HOME'] = tempfile.mkdtemp(prefix='trk-xdg-')  # trk init records a default tracker: never the real one
__import__('atexit').register(shutil.rmtree, os.environ['XDG_CONFIG_HOME'], True)
os.environ.pop('TRK_DB', None)
from trk import cli  # noqa: E402

SENT = '2026-12-01T08:00:00Z'  # a Tuesday; two working days later is Thursday 2026-12-03
TODAY = '2026-12-08'           # a Tuesday


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix='trk-rp-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db_file = os.path.join(self.tmp, 't.db')
        self.cfg_file = os.path.join(self.tmp, 'c.json')
        self.config()
        keys = ('TRK_ACTOR', 'TRK_SESSION', 'TRK_ME', 'TRK_CONFIG', 'TRK_DB')
        saved = (cli.DB, cli.CONFIG_FILE, {k: os.environ.get(k) for k in keys})
        cli.DB, cli.CONFIG_FILE = self.db_file, self.cfg_file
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
        self.ok('init')
        self.ok('add', 'ws', 'Sample row one')
        self.ok('add', 'ws', 'Sample row two')

    def config(self, **extra):
        with open(self.cfg_file, 'w') as f:
            json.dump(dict(me='Alex', **extra), f)
        cli._config_cache.clear()

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def ok(self, *args):
        code, out, err = self.cli(*args)
        self.assertEqual(code, 0, err)
        return out

    def fails(self, *args):
        code, out, err = self.cli(*args)
        self.assertEqual(code, 1, out + err)
        return err

    def q(self, sql, *p):
        d = sqlite3.connect(self.db_file)
        d.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in d.execute(sql, p)]
        finally:
            d.close()

    def run_sql(self, sql, *p):
        with contextlib.closing(sqlite3.connect(self.db_file)) as d:
            with d:
                d.execute(sql, p)

    def msg(self, ws=1, to='Sam', status='sent', sent_at=SENT, **f):
        args = ['add', 'msg', str(ws), 'to=%s' % to, 'channel=email', 'status=%s' % status]
        if sent_at and status == 'sent':
            args.append('sent_at=%s' % sent_at)
        args += ['%s=%s' % kv for kv in f.items()]
        out = self.ok(*args)
        return int(out.split()[-1])

    def row(self, mid):
        return self.q('SELECT * FROM messages WHERE id=?', mid)[0]

    def events(self, ws=1, kind=None):
        sql = 'SELECT * FROM events WHERE ws_id=?' + (' AND kind=?' if kind else '') + ' ORDER BY id'
        return self.q(sql, *([ws, kind] if kind else [ws]))

    def suggestions(self, today_s=TODAY):
        d = cli.connect()
        try:
            got = cli.collect_suggestions(d, today_s, cli.autopilot_cfg(d))
            cli.tick(d, today_s)  # the real tick runs too
        finally:
            d.close()
        return {k for k in got if ':messages:' in k and k.split(':')[0] in ('nudge_due', 'no_reply')}


class Schema(Base):
    def test_v8_database_upgrades_with_the_three_columns(self):
        os.remove(self.db_file)
        with mock.patch.object(cli, 'SCHEMA_VERSION', 8):
            self.ok('init')
        cli._cols_cache.clear()
        names = [r['name'] for r in self.q('PRAGMA table_info(messages)')]
        for c in ('expects_reply', 'last_nudge_at', 'next_chase'):
            self.assertNotIn(c, names)
        self.run_sql("INSERT INTO workstreams(id, title, category) VALUES(1, 'Keep', 'Engineering')")
        self.run_sql("INSERT INTO messages(id, ws_id, to_person, status, sent_at) VALUES(5, 1, 'Sam', 'sent', ?)", SENT)
        out = self.ok('init')
        self.assertIn('was v8', out)
        self.assertIn('schema v%d' % cli.SCHEMA_VERSION, out)
        r = self.row(5)
        self.assertEqual((r['expects_reply'], r['last_nudge_at'], r['next_chase']), (1, None, None))
        with self.assertRaises(sqlite3.IntegrityError):
            self.run_sql('UPDATE messages SET expects_reply=2 WHERE id=5')
        self.assertIn('schema v%d' % cli.SCHEMA_VERSION, self.ok('init'))  # idempotent

    def test_a_fresh_database_has_the_columns(self):
        self.assertEqual(self.q('PRAGMA user_version')[0]['user_version'], cli.SCHEMA_VERSION)
        names = [r['name'] for r in self.q('PRAGMA table_info(messages)')]
        self.assertTrue({'expects_reply', 'last_nudge_at', 'next_chase'} <= set(names))


class Defaults(Base):
    def test_broadcast_channel_defaults_to_no_reply_expected(self):
        self.config(broadcast_channels=['chat'])
        a = self.ok('add', 'msg', '1', 'to=Team', 'channel=chat', 'status=draft')
        b = self.ok('add', 'msg', '1', 'to=Sam', 'channel=email', 'status=draft')
        c = self.ok('add', 'msg', '1', 'to=Team', 'channel=chat', 'status=draft', 'expects_reply=1')
        d = self.ok('add', 'msg', '1', 'to=Sam', 'channel=email', 'status=draft', 'expects_reply=0')
        ids = [int(x.split()[-1]) for x in (a, b, c, d)]
        self.assertEqual([self.row(i)['expects_reply'] for i in ids], [0, 1, 1, 0])

    def test_default_is_reply_expected_without_config(self):
        self.assertEqual(self.row(self.msg(status='draft'))['expects_reply'], 1)

    def test_bad_broadcast_config_is_refused(self):
        self.config(broadcast_channels='chat')
        self.assertIn('broadcast_channels', self.fails('add', 'msg', '1', 'to=Sam', 'channel=email'))
        self.config(broadcast_channels=[])
        self.ok('add', 'msg', '1', 'to=Sam', 'channel=email')

    def test_create_as_sent_sets_next_chase(self):
        m = self.msg(sent_at='2026-12-04T08:00:00Z')  # Friday + 2 working days
        self.assertEqual(self.row(m)['next_chase'], '2026-12-08')

    def test_explicit_next_chase_wins(self):
        m = self.msg(next_chase='2026-12-20')
        self.assertEqual(self.row(m)['next_chase'], '2026-12-20')

    def test_update_to_sent_sets_next_chase(self):
        m = self.msg(status='approved')
        self.assertIsNone(self.row(m)['next_chase'])
        self.ok('set', 'msg:%d' % m, 'status=sent', 'sent_at=%s' % SENT)
        self.assertEqual(self.row(m)['next_chase'], '2026-12-03')

    def test_wait_days_from_the_autopilot_note(self):
        self.run_sql("INSERT INTO notes(key, body) VALUES('autopilot', '{\"wait_days\": 4}')")
        self.assertEqual(self.row(self.msg())['next_chase'], '2026-12-07')

    def test_no_chase_date_when_no_reply_is_expected(self):
        m = self.msg(expects_reply=0)
        self.assertIsNone(self.row(m)['next_chase'])
        d = self.msg(status='draft', expects_reply=0)
        self.ok('set', 'msg:%d' % d, 'status=sent')
        self.assertIsNone(self.row(d)['next_chase'])


class Supersede(Base):
    def test_a_newer_message_to_the_same_person_supersedes_the_older(self):
        old = self.msg(to='Sam')
        new = self.msg(to='Sam')
        self.assertEqual(self.row(old)['status'], 'superseded')
        self.assertEqual(self.row(new)['status'], 'sent')
        texts = [e['text'] for e in self.events()]
        self.assertIn('messages %d: superseded by msg %d (newer message to Sam)' % (old, new), texts)

    def test_name_match_ignores_case_and_spaces(self):
        old = self.msg(to='Jordan Lee')
        self.msg(to='  jordan LEE ')
        self.assertEqual(self.row(old)['status'], 'superseded')

    def test_other_row_other_person_and_replied_are_untouched(self):
        other_row = self.msg(ws=2, to='Sam')
        other_person = self.msg(to='Priya')
        replied = self.msg(to='Sam')
        self.run_sql("UPDATE messages SET status='replied', reply_at=? WHERE id=?", SENT, replied)
        draft = self.msg(to='Sam', status='draft')
        self.msg(to='Sam')
        for m, st in ((other_row, 'sent'), (other_person, 'sent'), (replied, 'replied'), (draft, 'draft')):
            self.assertEqual(self.row(m)['status'], st, m)

    def test_update_to_sent_supersedes_too(self):
        old = self.msg(to='Sam')
        new = self.msg(to='Sam', status='approved')
        self.assertEqual(self.row(old)['status'], 'sent')
        self.ok('set', 'msg:%d' % new, 'status=sent')
        self.assertEqual(self.row(old)['status'], 'superseded')

    def test_no_row_means_no_supersede(self):
        a = self.ok('add', 'msg', 'to=Sam', 'channel=email', 'status=sent')
        b = self.ok('add', 'msg', 'to=Sam', 'channel=email', 'status=sent')
        self.assertEqual({self.row(int(x.split()[-1]))['status'] for x in (a, b)}, {'sent'})

    def test_empty_recipient_is_never_matched(self):
        a = self.ok('add', 'msg', '1', 'channel=email', 'status=sent')
        self.ok('add', 'msg', '1', 'channel=email', 'status=sent')
        self.assertEqual(self.row(int(a.split()[-1]))['status'], 'sent')


class Nudge(Base):
    def test_records_a_nudge_and_moves_the_chase_date(self):
        m = self.msg()
        out = self.ok('nudge', 'msg:%d' % m, '--date', TODAY)
        self.assertEqual(out, 'ok msg:%d nudge 1, next chase Fri 11 Dec\n' % m)
        r = self.row(m)
        self.assertEqual((r['nudge_count'], r['next_chase'], r['status']), (1, '2026-12-11', 'sent'))
        self.assertRegex(r['last_nudge_at'], r'^\d{4}-\d\d-\d\dT')
        self.assertIn('ok msg:%d nudge 2' % m, self.ok('nudge', str(m), '--date', '2026-12-11'))  # a bare id works
        self.assertEqual(self.row(m)['next_chase'], '2026-12-16')
        ev = [e for e in self.events() if 'nudge' in e['text']]
        self.assertEqual([(e['kind'], e['text']) for e in ev],
                         [('sent', 'messages %d: nudge 1 recorded; next chase 2026-12-11' % m),
                          ('sent', 'messages %d: nudge 2 recorded; next chase 2026-12-16' % m)])

    def test_json(self):
        m = self.msg()
        d = json.loads(self.ok('nudge', 'msg:%d' % m, '--date', TODAY, '--json'))
        self.assertEqual((d['id'], d['nudge_count'], d['next_chase']), (m, 1, '2026-12-11'))

    def test_gap_comes_from_the_autopilot_note(self):
        self.run_sql("INSERT INTO notes(key, body) VALUES('autopilot', '{\"nudge_gap_days\": 1}')")
        m = self.msg()
        self.ok('nudge', 'msg:%d' % m, '--date', TODAY)
        self.assertEqual(self.row(m)['next_chase'], '2026-12-09')

    def test_refuses_a_draft_a_reply_and_a_broadcast(self):
        draft = self.msg(status='draft')
        self.assertIn('only a sent message', self.fails('nudge', 'msg:%d' % draft))
        replied = self.msg(to='Priya')
        self.run_sql("UPDATE messages SET status='replied', reply_at=? WHERE id=?", SENT, replied)
        self.assertIn('only a sent message', self.fails('nudge', 'msg:%d' % replied))
        sent_reply = self.msg(to='Alex')
        self.run_sql('UPDATE messages SET reply_at=? WHERE id=?', SENT, sent_reply)
        self.assertIn('only a sent message', self.fails('nudge', 'msg:%d' % sent_reply))
        bc = self.msg(to='Team', expects_reply=0)
        self.assertIn('expects no reply', self.fails('nudge', 'msg:%d' % bc))
        for m in (draft, replied, bc):
            self.assertEqual(self.row(m)['nudge_count'], 0)
        self.assertIn('not found', self.fails('nudge', 'msg:999'))

    def test_usage_and_bad_date(self):
        m = self.msg()
        self.assertEqual(self.cli('nudge')[0], 64)
        self.assertEqual(self.cli('nudge', 'item:1')[0], 64)
        self.assertIn('not a date', self.fails('nudge', 'msg:%d' % m, '--date', 'soon'))
        self.assertIn('nudge', self.ok('--help'))


class Tick(Base):
    def test_chase_date_in_the_future_gives_no_suggestion(self):
        self.msg(sent_at='2026-12-07T08:00:00Z')  # chase due Wed 2026-12-09
        self.assertEqual(self.suggestions(), set())

    def test_chase_date_reached_gives_nudge_due(self):
        m = self.msg()  # chase due 2026-12-03
        self.assertEqual(self.suggestions(), {'nudge_due:messages:%d' % m})
        self.assertEqual(self.suggestions('2026-12-03'), {'nudge_due:messages:%d' % m})
        self.assertEqual(self.suggestions('2026-12-02'), set())

    def test_a_nudge_pushes_the_chase_date_out(self):
        m = self.msg()
        self.ok('nudge', 'msg:%d' % m, '--date', TODAY)  # next chase Fri 2026-12-11
        self.assertEqual(self.suggestions('2026-12-10'), set())
        self.assertEqual(self.suggestions('2026-12-11'), {'nudge_due:messages:%d' % m})

    def test_no_reply_expected_gives_nothing(self):
        self.msg(expects_reply=0)
        self.msg(to='Priya', expects_reply=0, next_chase='2026-12-01')
        self.assertEqual(self.suggestions(), set())

    def test_max_nudges_reached_gives_no_reply(self):
        m = self.msg()
        self.run_sql('UPDATE messages SET nudge_count=3 WHERE id=?', m)
        self.assertEqual(self.suggestions(), {'no_reply:messages:%d' % m})
        self.run_sql("UPDATE messages SET next_chase='2026-12-20' WHERE id=?", m)
        self.assertEqual(self.suggestions(), set())  # not yet time to give up

    def test_old_rows_without_next_chase_use_the_last_nudge_date(self):
        m = self.msg()
        self.run_sql("UPDATE messages SET next_chase=NULL, nudge_count=1, last_nudge_at='2026-12-07T09:00:00Z', "
                     "updated_at='2026-11-20T09:00:00Z' WHERE id=?", m)
        self.assertEqual(self.suggestions(), {'no_reply:messages:%d' % m})  # nudged yesterday: the gap is too short
        self.run_sql("UPDATE messages SET last_nudge_at='2026-12-02T09:00:00Z' WHERE id=?", m)
        self.assertEqual(self.suggestions(), {'nudge_due:messages:%d' % m})
        self.run_sql('UPDATE messages SET last_nudge_at=NULL WHERE id=?', m)  # falls back to updated_at
        self.assertEqual(self.suggestions(), {'nudge_due:messages:%d' % m})
        self.run_sql("UPDATE messages SET updated_at='2026-12-07T09:00:00Z' WHERE id=?", m)
        self.assertEqual(self.suggestions(), {'no_reply:messages:%d' % m})

    def test_old_row_inside_the_wait_gives_nothing(self):
        m = self.msg(sent_at='2026-12-07T08:00:00Z')
        self.run_sql('UPDATE messages SET next_chase=NULL WHERE id=?', m)
        self.assertEqual(self.suggestions(), set())

    def test_sent_no_reply_view(self):
        a = self.msg()
        self.msg(to='Team', expects_reply=0)
        rows = json.loads(self.ok('q', 'sent_no_reply', '--json'))
        self.assertEqual([r['id'] for r in rows], [a])
        self.assertEqual(rows[0]['next_chase'], '2026-12-03')

    def test_approved_not_sent_still_shows_for_a_broadcast(self):
        m = self.msg(status='approved', expects_reply=0)
        d = cli.connect()
        self.addCleanup(d.close)
        got = cli.collect_suggestions(d, TODAY, cli.autopilot_cfg(d))
        self.assertIn('approved_not_sent:messages:%d' % m, got)


class NamesPerson(unittest.TestCase):
    def test_whole_words_only(self):
        n = cli.names_person
        self.assertTrue(n('Sam replied: fine', 'Sam'))
        self.assertTrue(n('sam replied', 'Sam Okafor'))
        self.assertTrue(n('Jordan Lee agreed', 'Jordan Lee'))
        self.assertTrue(n('Replied (Sam).', 'Sam'))
        self.assertFalse(n('Samuel replied', 'Sam'))
        self.assertFalse(n('Also fine', 'Al'))
        self.assertTrue(n('Al replied', 'Al'))
        self.assertFalse(n('Al replied', 'Al Bo'))  # the first word has 2 letters: only the full name counts
        self.assertFalse(n('anything', ''))
        self.assertFalse(n('anything', None))
        self.assertFalse(n('', 'Sam'))
        self.assertTrue(n('a.b+c replied', 'a.b+c'))  # regex characters are escaped


class ReplyMatching(Base):
    def test_a_reply_event_closes_the_message(self):
        m = self.msg(to='Sam')
        other = self.msg(to='Priya')
        out = self.ok('event', '1', 'Sam replied: ok', '--kind', 'reply')
        self.assertRegex(out, r'^ok e\d+ \(closed msg:%d as replied\)\n$' % m)
        r = self.row(m)
        self.assertEqual((r['status'], r['reply_summary']), ('replied', 'Sam replied: ok'))
        self.assertIsNotNone(r['reply_at'])
        self.assertEqual(self.row(other)['status'], 'sent')

    def test_full_name_and_first_name_match(self):
        a = self.msg(to='Jordan Lee')
        self.ok('event', '1', 'Jordan answered by chat', '--kind', 'reply')
        self.assertEqual(self.row(a)['status'], 'replied')

    def test_two_recipients_named_close_two_messages(self):
        a, b = self.msg(to='Sam'), self.msg(to='Priya')
        out = self.ok('event', '1', 'Sam and Priya both replied', '--kind', 'reply')
        self.assertIn('closed msg:%d, msg:%d as replied' % (a, b), out)

    def test_an_item_event_uses_the_item_row(self):
        m = self.msg(to='Sam')
        self.ok('add', 'item', '1', 'Check the answer')
        self.ok('event', 'item:1', 'Sam replied: ok', '--kind', 'reply')
        self.assertEqual(self.row(m)['status'], 'replied')

    def test_a_note_does_not_close_it(self):
        m = self.msg(to='Sam')
        out = self.ok('event', '1', 'Sam replied: ok')
        self.assertNotIn('closed', out)
        self.assertEqual(self.row(m)['status'], 'sent')

    def test_name_inside_another_word_does_not_match(self):
        a, b = self.msg(to='Al'), self.msg(to='Sam')
        self.ok('event', '1', 'Also, Samuel replied: ok', '--kind', 'reply')
        self.assertEqual((self.row(a)['status'], self.row(b)['status']), ('sent', 'sent'))

    def test_a_reply_on_another_row_does_not_match(self):
        m = self.msg(ws=1, to='Sam')
        self.ok('event', '2', 'Sam replied: ok', '--kind', 'reply')
        self.assertEqual(self.row(m)['status'], 'sent')

    def test_a_reply_older_than_the_send_does_not_match(self):
        m = self.msg(to='Sam', sent_at='2999-01-01T08:00:00Z')
        out = self.ok('event', '1', 'Sam replied: ok', '--kind', 'reply')  # the event is dated now, before the send
        self.assertNotIn('closed', out)
        self.assertEqual(self.row(m)['status'], 'sent')

    def test_a_broadcast_is_not_closed(self):
        m = self.msg(to='Team', expects_reply=0)
        self.ok('event', '1', 'Team replied: ok', '--kind', 'reply')
        self.assertEqual(self.row(m)['status'], 'sent')

    def test_a_draft_is_not_closed(self):
        m = self.msg(to='Sam', status='draft')
        self.ok('event', '1', 'Sam replied: ok', '--kind', 'reply')
        self.assertEqual(self.row(m)['status'], 'draft')

    def test_no_loop_and_one_extra_event_only(self):
        self.msg(to='Sam')
        self.ok('event', '1', 'Sam replied: ok', '--kind', 'reply')
        self.assertEqual(len(self.events(kind='reply')), 2)  # the user's event and the status change that closed the message

    def test_ingest_reply_event_closes_the_message(self):
        m = self.msg(to='Sam')
        path = os.path.join(self.tmp, 'in.json')
        with open(path, 'w') as f:
            json.dump({'events': [{'ws_id': 1, 'kind': 'reply', 'text': 'Sam replied: ok'}]}, f)
        self.ok('ingest', path)
        self.assertEqual(self.row(m)['status'], 'replied')

    def test_ingest_note_and_other_row_do_not_close_it(self):
        m = self.msg(to='Sam')
        path = os.path.join(self.tmp, 'in.json')
        with open(path, 'w') as f:
            json.dump({'events': [{'ws_id': 1, 'text': 'Sam replied: ok'}, {'ws_id': 2, 'kind': 'reply', 'text': 'Sam replied'},
                                  {'kind': 'reply', 'text': 'Sam replied'}]}, f)
        self.ok('ingest', path)
        self.assertEqual(self.row(m)['status'], 'sent')

    def test_api_reply_event_closes_the_message(self):
        m = self.msg(to='Sam')
        d = cli.connect()
        self.addCleanup(d.close)
        d.execute('BEGIN IMMEDIATE')
        eid = cli.add_event(d, 1, None, 'ui', None, 'reply', 'Sam replied: ok')
        ts = d.execute('SELECT ts FROM events WHERE id=?', (eid,)).fetchone()['ts']
        self.assertEqual(cli.match_reply(d, 1, 'Sam replied: ok', ts, 'ui'), [m])
        d.execute('COMMIT')
        self.assertEqual(self.row(m)['status'], 'replied')

    def test_add_event_alone_never_closes(self):
        m = self.msg(to='Sam')
        d = cli.connect()
        self.addCleanup(d.close)
        cli.add_event(d, 1, None, 'ui', None, 'reply', 'Sam replied: ok')
        self.assertEqual(self.row(m)['status'], 'sent')

    def test_match_reply_returns_the_ids_and_skips_old_sends(self):
        a = self.msg(to='Sam', sent_at='2026-12-01T08:00:00Z')
        d = cli.connect()
        self.addCleanup(d.close)
        d.execute('BEGIN IMMEDIATE')
        self.assertEqual(cli.match_reply(d, 1, 'Sam replied', '2026-11-30T08:00:00Z'), [])
        self.assertEqual(cli.match_reply(d, None, 'Sam replied', '2026-12-02T08:00:00Z'), [])
        self.assertEqual(cli.match_reply(d, 1, 'Sam replied', '2026-12-02T08:00:00Z'), [a])
        d.execute('COMMIT')


class TickGuard(Base):
    def reply_event(self, ws, text, ts):
        d = cli.connect()
        d.execute('INSERT INTO events(ts, ws_id, actor, kind, text) VALUES(?,?,?,?,?)', (ts, ws, 'tester', 'reply', text))
        d.close()

    def test_an_earlier_reply_event_that_names_the_recipient_silences_the_tick(self):
        m = self.msg(to='Sam')
        self.reply_event(1, 'Sam replied: ok', '2026-12-02T10:00:00Z')  # logged by hand, never matched
        self.assertEqual(self.row(m)['status'], 'sent')
        self.assertEqual(self.suggestions(), set())

    def test_the_guard_ignores_old_events_other_names_and_other_rows(self):
        m = self.msg(to='Sam')
        self.reply_event(1, 'Sam replied: ok', '2026-11-30T10:00:00Z')  # before the send
        self.reply_event(1, 'Samuel replied: ok', '2026-12-02T10:00:00Z')
        self.reply_event(1, 'Priya replied: ok', '2026-12-02T10:00:00Z')
        self.reply_event(2, 'Sam replied: ok', '2026-12-02T10:00:00Z')
        self.assertEqual(self.suggestions(), {'nudge_due:messages:%d' % m})

    def test_the_guard_applies_to_old_rows_too(self):
        m = self.msg(to='Priya')
        self.run_sql('UPDATE messages SET next_chase=NULL WHERE id=?', m)
        self.reply_event(1, 'priya replied by chat', '2026-12-02T10:00:00Z')
        self.assertEqual(self.suggestions(), set())


if __name__ == '__main__':
    unittest.main()
