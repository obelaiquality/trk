"""Tests for `trk doctor` (tick check), `trk today`, `trk lint` and `trk sessions --unlinked`.
Temp folders and synthetic data only. Run: python3 -m unittest tests.test_today_lint"""
import contextlib, io, json, os, shutil, sqlite3, sys, tempfile, unittest

REAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REAL)
os.environ['XDG_CONFIG_HOME'] = tempfile.mkdtemp(prefix='trk-xdg-')  # trk init records a default tracker: never the real one
__import__('atexit').register(shutil.rmtree, os.environ['XDG_CONFIG_HOME'], True)
os.environ.pop('TRK_DB', None)
from trk import cli  # noqa: E402

TODAY = '2026-12-08'  # a Tuesday


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix='trk-tdl-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db_file = os.path.join(self.tmp, 't.db')
        with open(os.path.join(self.tmp, 'c.json'), 'w') as f:
            json.dump({'me': 'Alex'}, f)
        keys = ('TRK_ACTOR', 'TRK_SESSION', 'TRK_ME', 'TRK_CONFIG', 'TRK_DB', 'HOME')
        saved = (cli.DB, cli.CONFIG_FILE, {k: os.environ.get(k) for k in keys})
        cli.DB, cli.CONFIG_FILE = self.db_file, os.path.join(self.tmp, 'c.json')
        os.environ['TRK_ACTOR'] = 'tester'
        for k in ('TRK_SESSION', 'TRK_ME', 'TRK_CONFIG', 'TRK_DB'):
            os.environ.pop(k, None)
        os.environ['HOME'] = self.tmp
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
        self.d = sqlite3.connect(self.db_file)
        self.d.row_factory = sqlite3.Row
        self.addCleanup(self.d.close)

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def ok(self, *args):
        code, out, err = self.cli(*args)
        self.assertEqual(code, 0, err)
        return out

    def ins(self, table, **kw):
        cols = ','.join(kw)
        cur = self.d.execute('INSERT INTO %s(%s) VALUES(%s)' % (table, cols, ','.join('?' * len(kw))), list(kw.values()))
        self.d.commit()
        return cur.lastrowid

    def ws(self, title='Sample', **kw):
        kw.setdefault('status', 'in_progress')
        return self.ins('workstreams', title=title, **kw)

    def item(self, ws, title='Task', **kw):
        return self.ins('items', ws_id=ws, title=title, **kw)

    def msg(self, ws, **kw):
        return self.ins('messages', ws_id=ws, **kw)


class DoctorTick(Base):
    def setUp(self):
        super().setUp()
        os.makedirs(os.path.join(self.tmp, '.claude'))
        with open(os.path.join(self.tmp, '.claude', 'settings.json'), 'w') as f:
            json.dump({'hooks': {'SessionStart': [{'hooks': [{'type': 'command', 'command': 'trk hook'}]}]}}, f)

    def set_tick(self, ts):
        self.d.execute("INSERT OR REPLACE INTO notes(key, body, ord) VALUES('last_tick', ?, 96)", (ts,))
        self.d.commit()

    def tick_check(self, today_s):
        rep = cli.doctor_report(today_s)
        return rep, [c for c in rep['checks'] if c['name'] == 'tick'][0]

    def test_recent_tick_is_ok(self):
        self.set_tick('2026-12-07T08:00:00Z')
        rep, c = self.tick_check(TODAY)
        self.assertTrue(c['ok'])
        self.assertFalse(c['warn'])
        self.assertEqual(c['detail'], 'last tick 2026-12-07')
        self.assertEqual(rep['warnings'], [])

    def test_friday_tick_checked_on_monday_is_ok(self):
        self.set_tick('2026-12-04T17:00:00Z')
        self.assertFalse(self.tick_check('2026-12-07')[1]['warn'])
        self.assertTrue(self.tick_check('2026-12-09')[1]['warn'])

    def test_old_tick_warns_with_working_days(self):
        self.set_tick('2026-12-03T08:00:00Z')
        rep, c = self.tick_check(TODAY)
        self.assertTrue(c['warn'])
        self.assertTrue(c['ok'])
        self.assertEqual(c['detail'], 'last tick 2026-12-03, 3 working days ago: run trk tick or check its schedule')
        self.assertEqual(rep['warnings'], ['tick'])

    def test_missing_tick_warns(self):
        rep, c = self.tick_check(TODAY)
        self.assertTrue(c['warn'])
        self.assertEqual(c['detail'], 'never ran: run trk tick (see docs/AUTOPILOT.md for a schedule)')

    def test_warning_keeps_ok_and_exit_code(self):
        code, out, err = self.cli('doctor')
        self.assertEqual(code, 0, out)
        self.assertIn('warn tick: never ran', out)
        self.assertNotIn('FAIL', out)
        code, out, err = self.cli('doctor', '--json')
        rep = json.loads(out)
        self.assertEqual(code, 0)
        self.assertTrue(rep['ok'])
        self.assertEqual(rep['warnings'], ['tick'])

    def test_no_warnings_when_tick_is_fresh(self):
        self.set_tick(cli.now_ts())
        code, out, err = self.cli('doctor', '--json')
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)['warnings'], [])
        self.assertIn('ok   tick: last tick', self.cli('doctor')[1])

    def test_a_failure_still_fails_next_to_a_warning(self):
        os.remove(os.path.join(self.tmp, '.claude', 'settings.json'))
        code, out, err = self.cli('doctor')
        self.assertEqual(code, 1)
        self.assertIn('FAIL hook', out)
        self.assertIn('warn tick', out)


class Today(Base):
    def actions(self, limit=50):
        return cli.today_actions(self.d, TODAY, limit)

    def refs(self, limit=50):
        return [a['ref'] for a in self.actions(limit)['actions']]

    def test_empty_board(self):
        rep = self.actions()
        self.assertEqual(rep, {'date': TODAY, 'total': 0, 'shown': 0, 'actions': []})
        self.assertEqual(self.ok('today'), '(none)\n')

    def test_tier_order(self):
        w = self.ws('Alpha', priority='P3')
        ask = self.item(w, 'Answer Sam', kind='ask', owner='Alex')
        blocked = self.ws('Beta', status='blocked', waiting_on='Alex', status_reason='needs a go')
        m_draft = self.msg(w, to_person='Priya', subject='Hello', status='draft')
        m_appr = self.msg(w, to_person='Sam', subject='Plan', status='approved')
        due_today = self.item(w, 'Today task', owner='Alex', due=TODAY)
        overdue = self.item(w, 'Late task', owner='Alex', due='2026-12-04')
        rep = self.actions()
        self.assertEqual([(a['rank'], a['tier'], a['ref']) for a in rep['actions']], [
            (1, 'overdue', 'item:%d' % overdue), (2, 'due today', 'item:%d' % due_today),
            (3, 'blocked on me', 'ws %d' % blocked), (4, 'ready draft', 'msg:%d' % m_appr),
            (5, 'ready draft', 'msg:%d' % m_draft), (6, 'reply owed', 'item:%d' % ask)])
        verbs = [a['verb'] for a in rep['actions']]
        self.assertEqual(verbs, ['Do or re-date', 'Finish', 'Decide or unblock', 'Send', 'Review', 'Answer'])

    def test_why_texts(self):
        w = self.ws('Alpha')
        self.item(w, 'Late task', owner='Alex', due='2026-12-04')
        blocked = self.ws('Beta', status='blocked', waiting_on='Alex', priority='P1', next_step='ship the fix')
        self.msg(w, to_person='Sam', subject='Plan', status='approved')
        why = {a['ref']: a['why'] for a in self.actions()['actions']}
        self.assertEqual(why['item:1'], 'due Fri 4 Dec, 2 working days late')
        self.assertEqual(why['ws %d' % blocked], 'P1, blocked on you: ship the fix')
        self.assertEqual(why['msg:1'], 'approved, not sent, to Sam')

    def test_one_object_once_at_its_highest_tier(self):
        w = self.ws('Alpha', status='blocked', waiting_on='Alex', target_date='2026-12-01')
        rep = self.actions()
        self.assertEqual([(a['ref'], a['tier']) for a in rep['actions']], [('ws %d' % w, 'overdue')])
        self.assertEqual(rep['total'], 1)
        # a ws with a target today and a review today is one action
        w2 = self.ws('Beta', waiting_on='Alex', target_date=TODAY, next_review=TODAY)
        self.assertEqual(self.refs().count('ws %d' % w2), 1)

    def test_me_only(self):
        w = self.ws('Alpha')
        self.item(w, 'Sam task', owner='Sam', due='2026-12-01')
        self.item(w, 'Unowned task', due='2026-12-01')
        self.item(w, 'Sam ask', kind='ask', owner='Sam')
        mine = self.item(w, 'My task', owner='Alex', due='2026-12-01')
        self.ws('Waiting on Sam', status='waiting', waiting_on='Sam', target_date='2026-12-01')
        free = self.ws('No one named', target_date='2026-12-01')
        self.ws('Blocked on Priya', status='blocked', waiting_on='Priya')
        self.assertEqual(sorted(self.refs()), sorted(['item:%d' % mine, 'ws %d' % free]))

    def test_workstream_waiting_on_me_matches_like(self):
        w = self.ws('Alpha', status='waiting', waiting_on='Sam and Alex')
        self.assertEqual(self.refs(), ['ws %d' % w])

    def test_parked_snoozed_done_left_out(self):
        pw = self.ws('Parked', parked=1, status='parked')
        self.item(pw, 'On parked', owner='Alex', due='2026-12-01')
        self.msg(pw, to_person='Sam', status='approved')
        sw = self.ws('Snoozed', status='blocked', waiting_on='Alex', next_review='2026-12-20')
        self.item(sw, 'On snoozed', owner='Alex', due='2026-12-01')
        dw = self.ws('Done', status='done', target_date='2026-12-01')
        self.item(dw, 'On done', owner='Alex', due='2026-12-01')
        w = self.ws('Alpha')
        self.item(w, 'Finished', owner='Alex', due='2026-12-01', status='done')
        self.item(w, 'Dropped', owner='Alex', due='2026-12-01', status='dropped')
        self.msg(w, to_person='Sam', status='parked')
        self.msg(w, to_person='Sam', status='sent')
        self.msg(w, to_person='Sam', status='superseded')
        self.assertEqual(self.refs(), [])

    def test_review_today_counts_for_waiting_on_me_only(self):
        a = self.ws('Mine', waiting_on='Alex', next_review=TODAY)
        self.ws('Theirs', waiting_on='Sam', next_review=TODAY)
        rep = self.actions()
        self.assertEqual([(x['ref'], x['tier'], x['why']) for x in rep['actions']], [('ws %d' % a, 'due today', 'review date today')])

    def test_sort_within_a_tier(self):
        w = self.ws('Alpha')
        i_null = self.item(w, 'null pri', owner='Alex', due='2026-12-01')
        i_p2 = self.item(w, 'p2', owner='Alex', due='2026-12-01', priority='P2')
        i_p1_late = self.item(w, 'p1 late', owner='Alex', due='2026-12-03', priority='P1')
        i_p1_early = self.item(w, 'p1 early', owner='Alex', due='2026-12-02', priority='P1')
        i_p3_same = self.item(w, 'p3 same date', owner='Alex', due='2026-12-01', priority='P3')
        self.assertEqual(self.refs(), ['item:%d' % x for x in (i_p1_early, i_p1_late, i_p2, i_null, i_p3_same)])

    def test_max_and_footer(self):
        w = self.ws('Alpha')
        for n in range(10):
            self.item(w, 'Task %d' % n, owner='Alex', due='2026-12-01')
        rep = cli.today_actions(self.d, TODAY, 3)
        self.assertEqual((rep['total'], rep['shown'], len(rep['actions'])), (10, 3, 3))
        out = self.ok('today', '--max', '2')
        self.assertIn('2 of 10 actions; trk q needs_me lists all', out)
        self.assertEqual(len(out.strip().split('\n')), 3)
        self.assertEqual(self.cli('today', '--max', '0')[0], 64)
        self.assertEqual(self.cli('today', '--max', 'x')[0], 64)
        self.assertEqual(self.cli('today', 'extra')[0], 64)

    def test_default_max_is_7(self):
        w = self.ws('Alpha')
        for n in range(9):
            self.item(w, 'Task %d' % n, owner='Alex', due='2026-12-01')
        self.assertEqual(self.actions(7)['shown'], 7)
        out = json.loads(self.ok('today', '--json'))
        self.assertEqual((out['total'], out['shown']), (9, 7))

    def test_json_shape_and_text_line(self):
        w = self.ws('Alpha')
        i = self.item(w, 'Late task', owner='Alex', due='2000-01-03')
        rep = json.loads(self.ok('today', '--json'))
        self.assertEqual(set(rep), {'date', 'total', 'shown', 'actions'})
        a = rep['actions'][0]
        self.assertEqual(set(a), {'rank', 'tier', 'verb', 'ref', 'ws_id', 'title', 'why'})
        self.assertEqual((a['rank'], a['tier'], a['ref'], a['ws_id'], a['title']), (1, 'overdue', 'item:%d' % i, w, 'Late task'))
        line = self.ok('today').split('\n')[0]
        self.assertEqual(line, '1. [overdue] Do or re-date  item:%d  Late task  (%s)' % (i, a['why']))

    def test_read_only(self):
        w = self.ws('Alpha')
        self.item(w, 'Late task', owner='Alex', due='2000-01-03')
        before = list(self.d.iterdump())
        self.ok('today')
        self.assertEqual(list(self.d.iterdump()), before)


class Lint(Base):
    def find(self, rule=None, draft_days=3):
        rows = cli.lint_findings(self.d, TODAY, draft_days)
        return [r for r in rows if rule is None or r['rule'] == rule]

    def refs(self, rule):
        return [r['ref'] for r in self.find(rule)]

    def set_created(self, table, rid, ts):
        self.d.execute('UPDATE %s SET created_at=? WHERE id=?' % table, (ts, rid))
        self.d.commit()

    def test_clean_board(self):
        self.ws('Alpha', next_step='Review the plan on 3 Dec', target_date=cli.add_days(10))  # `trk lint` below reads the real clock
        self.assertEqual(self.find(), [])
        self.assertEqual(self.ok('lint'), '(none)\n')
        self.assertEqual(json.loads(self.ok('lint', '--json')), [])

    def test_too_many_in_progress(self):
        for i in range(4):
            self.ws('Busy %d' % i)
        for i in range(5):
            self.ws('Waits %d' % i, status='waiting')
        self.assertEqual(self.refs('too_many_in_progress'), [])  # 9 live, 4 busy: not more than half
        self.ws('Busy 5')  # 10 live, 5 busy: exactly half
        self.assertEqual(self.refs('too_many_in_progress'), [])
        self.ws('Busy 6')  # 11 live, 6 busy
        f = self.find('too_many_in_progress')
        self.assertEqual([x['ref'] for x in f], ['board'])
        self.assertEqual(f[0]['detail'], '6 of 11 live workstreams are in progress: which really move this week? Set the others to waiting or park them')

    def test_too_many_in_progress_needs_more_than_8_live(self):
        for i in range(8):
            self.ws('Busy %d' % i)
        self.assertEqual(self.refs('too_many_in_progress'), [])  # 8 of 8 busy, but only 8 live
        self.ws('Busy 9', status='done')  # done rows are not live
        self.assertEqual(self.refs('too_many_in_progress'), [])
        self.ws('Busy 10')
        self.assertEqual(self.refs('too_many_in_progress'), ['board'])

    def test_multi_date_positive(self):
        a = self.ws('A', next_step='Thu 3 Dec: sent. Fri 4 Dec: reply')
        b = self.ws('B', next_step='2026-12-03 asked; 2026-12-05 chase')
        c = self.ws('C', next_step='Dec 4 call, then 03 Dec 2026 notes')
        d = self.ws('D', next_step='2026-12-03 done, 4 Dec next')
        self.assertEqual(self.refs('multi_date_next_step'), ['ws %d' % x for x in (a, b, c, d)])
        f = self.find('multi_date_next_step')[0]
        self.assertEqual(set(f), {'rule', 'ref', 'ws_id', 'detail'})
        self.assertEqual(f['ws_id'], a)
        self.assertEqual(f['detail'], 'next_step has 2 dates; move history to events (trk timeline)')

    def test_multi_date_negative(self):
        self.ws('one date', next_step='Call on Thu 3 Dec')
        self.ws('same date twice', next_step='3 Dec: sent. Chase on Dec 3 or 2026-12-03')
        self.ws('times only', next_step='Standup 11:14 SAST then 18:51 UTC')
        self.ws('date plus times', next_step='Thu 4 Dec 11:14 then 12:30')
        self.ws('year only', next_step='Plan for Dec 2026')
        self.ws('empty', next_step=None)
        self.ws('parked', next_step='3 Dec and 4 Dec', parked=1, status='parked')
        self.ws('done', next_step='3 Dec and 4 Dec', status='done')
        self.assertEqual(self.find('multi_date_next_step'), [])

    def test_past_target(self):
        a = self.ws('Late', target_date='2026-12-03')
        self.ws('Today', target_date=TODAY)
        self.ws('Future', target_date='2026-12-09')
        self.ws('None')
        self.ws('Late but done', target_date='2026-12-03', status='done')
        self.ws('Late but parked', target_date='2026-12-03', parked=1, status='parked')
        found = self.find('past_target')
        self.assertEqual([f['ref'] for f in found], ['ws %d' % a])
        self.assertEqual(found[0]['detail'], 'target_date 2026-12-03 has passed')

    def test_waiting_no_chase(self):
        a = self.ws('No date', status='waiting', waiting_on='Sam')
        b = self.ws('Old date', status='waiting', waiting_on='Priya', next_review='2026-12-01')
        self.ws('Future date', status='waiting', waiting_on='Sam', next_review=TODAY)
        self.ws('Blocked not waiting', status='blocked', waiting_on='Sam')
        self.ws('In progress', waiting_on='Sam')
        self.ws('Parked', status='waiting', parked=1)
        found = self.find('waiting_no_chase')
        self.assertEqual([f['ref'] for f in found], ['ws %d' % a, 'ws %d' % b])
        self.assertEqual(found[0]['detail'], 'waiting on Sam with no chase date: set next_review')

    def test_waiting_with_no_person_is_not_flagged(self):
        self.ws('Empty', status='waiting', waiting_on='')
        self.ws('Null', status='waiting')
        self.ws('Blank', status='waiting', waiting_on='   ')
        named = self.ws('Named', status='waiting', waiting_on='Sam')
        self.assertEqual(self.refs('waiting_no_chase'), ['ws %d' % named])

    def test_waiting_with_a_chase_date_on_a_sent_message(self):
        a = self.ws('Chased', status='waiting', waiting_on='Sam')
        self.msg(a, to_person='Sam', status='sent', sent_at='2026-12-04T09:00:00Z', next_chase='2026-12-09')
        b = self.ws('Chase passed', status='waiting', waiting_on='Sam')
        self.msg(b, to_person='Sam', status='sent', sent_at='2026-12-01T09:00:00Z', next_chase='2026-12-03')
        c = self.ws('Broadcast only', status='waiting', waiting_on='Sam')
        self.msg(c, to_person='Sam', status='sent', sent_at='2026-12-04T09:00:00Z', next_chase='2026-12-09', expects_reply=0)
        self.assertEqual(self.refs('waiting_no_chase'), ['ws %d' % b, 'ws %d' % c])

    def test_old_draft(self):
        w = self.ws('Alpha')
        old = self.msg(w, to_person='Sam', status='draft')
        self.set_created('messages', old, '2026-12-01T08:00:00Z')
        edge = self.msg(w, to_person='Priya', status='draft')
        self.set_created('messages', edge, '2026-12-05T08:00:00Z')  # exactly 3 days
        fresh = self.msg(w, to_person='Priya', status='draft')
        self.set_created('messages', fresh, '2026-12-07T08:00:00Z')
        sent = self.msg(w, to_person='Sam', status='sent')
        self.set_created('messages', sent, '2026-11-01T08:00:00Z')
        pw = self.ws('Parked', parked=1, status='parked')
        pm = self.msg(pw, to_person='Sam', status='draft')
        self.set_created('messages', pm, '2026-11-01T08:00:00Z')
        found = self.find('old_draft')
        self.assertEqual([f['ref'] for f in found], ['msg:%d' % old])
        self.assertEqual(found[0]['ws_id'], w)
        self.assertEqual(found[0]['detail'], 'draft to Sam is 7 days old: send, edit or drop')
        self.assertEqual(sorted(f['ref'] for f in self.find('old_draft', draft_days=1)), sorted(['msg:%d' % old, 'msg:%d' % edge]))

    def test_open_on_done_row(self):
        a = self.ws('Done with leftovers', status='done')
        self.item(a, 'Left open')
        self.item(a, 'Left waiting', status='waiting')
        self.item(a, 'Finished', status='done')
        self.msg(a, status='draft')
        self.msg(a, status='approved')
        self.msg(a, status='sent')
        b = self.ws('Closed with one item', status='closed')
        self.item(b, 'Left open')
        c = self.ws('Done and clean', status='done')
        self.item(c, 'Finished', status='done')
        self.item(c, 'Dropped', status='dropped')
        self.msg(c, status='sent')
        d = self.ws('Live with open items')
        self.item(d, 'Open')
        found = self.find('open_on_done_row')
        self.assertEqual([f['ref'] for f in found], ['ws %d' % a, 'ws %d' % b])
        self.assertEqual(found[0]['detail'], 'row is closed but has 2 open items and 2 unsent messages: close or move them (trk done %d --items close)' % a)
        self.assertIn('1 open item and 0 unsent messages', found[1]['detail'])

    # --- state_behind_notes: a note is not a state ---
    NOW = '2026-12-08T15:00:00Z'

    def stale_ws(self, status='in_progress', **kw):
        """A row created and last changed (status) at 09:00, as an event the CLI would write."""
        w = self.ws('Alpha', status=status, created_at='2026-12-08T09:00:00Z', **kw)
        self.ins('events', ws_id=w, kind='field', actor='tester', ts='2026-12-08T09:00:00Z', text='status: waiting -> %s' % status)
        return w

    def note(self, w, ts, text='done, pushed, tests pass'):
        self.ins('events', ws_id=w, kind='note', actor='tester', ts=ts, text=text)

    def behind(self, grace=None):
        from unittest import mock
        with mock.patch.object(cli, 'now_ts', return_value=self.NOW):
            rows = cli.lint_findings(self.d, TODAY) if grace is None else cli.lint_findings(self.d, TODAY, 3, grace)
        return [r for r in rows if r['rule'] == 'state_behind_notes']

    def test_state_behind_notes_flags_note_two_hours_after_state(self):
        w = self.stale_ws()
        self.note(w, '2026-12-08T11:00:00Z')
        f = self.behind()
        self.assertEqual([(x['ref'], x['ws_id']) for x in f], [('ws %d' % w, w)])
        self.assertEqual(f[0]['detail'], 'ws %d: a note at 2026-12-08T11:00:00Z is newer than its state (status last changed '
                         '2026-12-08T09:00:00Z): is the status and next step still true?' % w)

    def test_state_behind_notes_grace_period(self):
        w = self.stale_ws()
        self.note(w, '2026-12-08T09:30:00Z')  # 30 minutes: inside the default 60
        self.assertEqual(self.behind(), [])
        self.assertEqual(len(self.behind(grace=20)), 1)  # a shorter grace flags it
        self.note(w, '2026-12-08T10:00:00Z')  # exactly 60: not more than the grace
        self.assertEqual(self.behind(), [])
        self.note(w, '2026-12-08T10:01:00Z')
        self.assertEqual(len(self.behind()), 1)

    def test_state_behind_notes_skips_parked_done_and_closed(self):
        for status in ('done', 'closed', 'parked'):
            self.note(self.stale_ws(status=status), '2026-12-08T12:00:00Z')
        self.note(self.stale_ws(parked=1), '2026-12-08T12:00:00Z')
        self.assertEqual(self.behind(), [])
        w = self.stale_ws(status='waiting')  # waiting is live
        self.note(w, '2026-12-08T12:00:00Z')
        self.assertEqual([x['ws_id'] for x in self.behind()], [w])

    def test_state_behind_notes_cleared_by_each_state_field(self):
        w = self.stale_ws()
        self.note(w, '2026-12-08T11:00:00Z')
        self.assertEqual(len(self.behind()), 1)
        for field in ('next_step', 'waiting_on', 'status_text', 'status'):
            self.ins('events', ws_id=w, kind='field', actor='tester', ts='2026-12-08T11:30:00Z',
                     text='%s: a -> b' % field)
            self.assertEqual(self.behind(), [], field)
            self.d.execute("UPDATE events SET ts='2026-12-08T09:00:00Z' WHERE text LIKE ? AND ts='2026-12-08T11:30:00Z'", (field + ':%',))
            self.d.commit()
            self.assertEqual(len(self.behind()), 1, field)
        self.ins('events', ws_id=w, kind='field', actor='tester', ts='2026-12-08T11:30:00Z', text='priority: P2 -> P1')
        self.assertEqual(len(self.behind()), 1)  # a change to another field is not a state change

    def test_state_behind_notes_row_never_changed_counts_created(self):
        w = self.ws('Alpha', created_at='2026-12-08T09:00:00Z')
        self.assertEqual(self.behind(), [])
        self.note(w, '2026-12-08T11:00:00Z')
        f = self.behind()
        self.assertEqual(len(f), 1)
        self.assertIn('(row created 2026-12-08T09:00:00Z)', f[0]['detail'])

    def test_state_behind_notes_by_real_set_and_option(self):
        w = self.ws('Alpha', created_at='2026-12-08T09:00:00Z')
        self.ok('event', str(w), 'done, pushed')
        self.d.execute("UPDATE events SET ts='2026-12-08T11:00:00Z'")
        self.d.commit()
        self.assertEqual(len(self.behind()), 1)
        self.ok('set', str(w), 'next_step=Review the result')
        self.d.execute("UPDATE events SET ts='2026-12-08T11:30:00Z' WHERE kind='field'")
        self.d.commit()
        self.assertEqual(self.behind(), [])
        self.assertEqual(self.cli('lint', '--state-grace-min', 'x')[0], 64)

    def test_text_output_and_always_exit_0(self):
        self.ws('Late', target_date='2000-01-03')
        code, out, err = self.cli('lint')
        self.assertEqual(code, 0)
        lines = out.strip().split('\n')
        self.assertEqual(lines[0].split(), ['rule', 'ref', 'detail'])
        self.assertTrue(lines[1].startswith('past_target'))
        self.assertEqual(lines[-1], '1 finding')
        self.assertEqual(json.loads(self.ok('lint', '--json'))[0]['rule'], 'past_target')

    def test_usage_errors(self):
        self.assertEqual(self.cli('lint', 'x')[0], 64)
        self.assertEqual(self.cli('lint', '--draft-days', 'x')[0], 64)

    def test_read_only(self):
        self.ws('Late', target_date='2000-01-03')
        before = list(self.d.iterdump())
        self.ok('lint')
        self.assertEqual(list(self.d.iterdump()), before)


class SessionsUnlinked(Base):
    def sess(self, sid, last='2026-12-01', **kw):
        return self.ins('sessions', session_id=sid, uuid=sid, state='active', last_active=last, **kw)

    def ids(self, *args):
        return [r['session_id'] for r in json.loads(self.ok('sessions', '--json', *args))]

    def test_unlinked_means_no_item_and_no_workstream(self):
        w = self.ws('Alpha')
        i = self.item(w, 'Task')
        self.sess('s-none', last='2026-12-05')
        self.sess('s-ws', last='2026-12-04', ws_id=w)
        self.sess('s-item', last='2026-12-03', ws_id=w, item_id=i)
        self.assertEqual(self.ids('--unlinked'), ['s-none'])
        self.assertEqual(self.ids(), ['s-none', 's-ws', 's-item'])

    def test_no_silent_cap_in_the_cli(self):
        for n in range(120):
            self.sess('s-%03d' % n, last='2026-11-%02d' % (n % 28 + 1))
        self.assertEqual(len(self.ids()), 120)
        self.assertEqual(len(self.ids('--unlinked')), 120)
        out = self.ok('sessions', '--unlinked')
        self.assertTrue(out.endswith('showing 120 of 120 sessions\n'), out[-80:])

    def test_limit_and_footer(self):
        w = self.ws('Alpha')
        for n in range(5):
            self.sess('s-%d' % n, last='2026-12-0%d' % (n + 1))
        self.sess('s-linked', ws_id=w)
        out = self.ok('sessions', '--limit', '2')
        self.assertTrue(out.endswith('showing 2 of 6 sessions\n'), out)
        self.assertEqual(self.ids('--limit', '2'), ['s-4', 's-3'])
        out = self.ok('sessions', '--unlinked', '--limit', '2')
        self.assertTrue(out.endswith('showing 2 of 5 sessions\n'), out)
        self.assertEqual(self.cli('sessions', '--limit', '0')[0], 64)
        self.assertEqual(self.cli('sessions', '--limit', 'x')[0], 64)

    def test_json_stays_a_plain_list(self):
        self.sess('s-1')
        rows = json.loads(self.ok('sessions', '--json'))
        self.assertIsInstance(rows, list)
        self.assertEqual(rows[0]['session_id'], 's-1')
        self.assertIn('candidates', rows[0])

    def test_api_keeps_item_only_meaning_and_its_cap_of_100(self):
        w = self.ws('Alpha')
        self.sess('s-ws', ws_id=w)
        for n in range(120):
            self.sess('s-%03d' % n)
        rows = cli.api_sessions(self.d, {'unlinked': ['1']})
        self.assertEqual(len(rows), 100)
        self.assertEqual(len(cli.api_sessions(self.d, {})), 100)
        self.d.execute('DELETE FROM sessions WHERE session_id LIKE ?', ('s-0%',))
        self.d.execute('DELETE FROM sessions WHERE session_id LIKE ?', ('s-1%',))
        self.d.commit()
        self.assertEqual([r['session_id'] for r in cli.api_sessions(self.d, {'unlinked': ['1']})], ['s-ws'])  # a workstream does not link an item


if __name__ == '__main__':
    unittest.main()
