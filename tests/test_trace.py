"""Trace lookups on temporary boards. No real archives, providers or transcripts."""
import hashlib
import json
import os
import sqlite3
from pathlib import Path
from unittest.mock import patch

from tests.test_today_lint import Base, cli


class WriteReceipts(Base):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, TRK_TRACE_RECEIPT='1')
        env.start()
        self.addCleanup(env.stop)
        self.w = str(self.ws())

    def confirmed(self, output, event, verb, *args):
        anchors = json.loads(self.ok('trace', '--anchors', '--json'))['events']
        anchor, = [r['anchor'] for r in anchors if r['event'] == event and r['ticket'] == int(self.w)]
        raw = json.dumps([verb, self.w, *args], ensure_ascii=False, separators=(',', ':')).encode()
        digest = hashlib.sha256(b'trk.trace-receipt/2\0' + bytes.fromhex(anchor) + hashlib.sha256(raw).digest())
        self.assertEqual(output.splitlines()[-1], 'trk.trace-receipt/2 %s %d %s' % (self.w, event, digest.hexdigest()))
        self.assertEqual(output.count('trk.trace-receipt/'), 1)
        self.assertNotIn(anchor, output)
        return anchor

    def test_same_event_text_different_argument_boundaries(self):
        other = str(Path(self.tmp) / 'other.db')
        db = sqlite3.connect(other)
        self.addCleanup(db.close)
        self.d.backup(db)
        with patch.object(cli, 'now_ts', return_value='2026-12-10T09:00:00Z'):
            first = self.ok('event', self.w, '白猫 gate')
            with patch.object(cli, 'DB', other):
                second = self.ok('event', self.w, '白猫', 'gate')
                self.assertNotEqual(first, second)
                anchor = self.confirmed(second, 1, 'event', '白猫', 'gate')
        self.assertEqual(anchor, self.confirmed(first, 1, 'event', '白猫 gate'))
        self.assertNotIn('白猫', first + second)

    def test_direct_writes_use_the_committed_event_not_the_check_number(self):
        for verb, fields in (('event', ['one note']), ('set', ['priority=P1']), ('set', ['next_step+=one line']),
                             ('check', ['plan', 'state=done', 'via=test', 'source=tracker', 'kind=work_item']),
                             ('done', ['verified'])):
            with self.subTest(verb=verb, field=fields[0]):
                before = {r[0] for r in self.d.execute('SELECT id FROM events')}
                out = self.ok(verb, self.w, *fields)
                event, = {r[0] for r in self.d.execute('SELECT id FROM events')} - before
                self.confirmed(out, event, verb, *fields)

    def test_other_writer_after_commit_cannot_steal_the_ref(self):
        def interleave(db):
            self.ins('events', ws_id=int(self.w), text='another writer')
        with patch.object(cli, 'sweep_after_write', interleave), patch('trk.trace.MAX_ROWS', 0):
            out = self.ok('set', self.w, 'priority=P1')
        first, second = self.d.execute('SELECT id,text FROM events ORDER BY id')
        self.assertEqual(second['text'], 'another writer')
        self.confirmed(out, first['id'], 'set', 'priority=P1')

    def test_same_ticket_event_and_timestamp_on_another_board(self):
        other = str(Path(self.tmp) / 'other.db')
        db = sqlite3.connect(other)
        self.addCleanup(db.close)
        self.d.backup(db)
        with patch.object(cli, 'now_ts', return_value='2026-12-10T09:00:00Z'):
            first = self.ok('event', self.w, 'checked')
            self.confirmed(first, 1, 'event', 'checked')
            with patch.object(cli, 'DB', other):
                second = self.ok('event', self.w, 'deferred')
                self.confirmed(second, 1, 'event', 'deferred')
        self.assertEqual(first.split()[:-1], second.split()[:-1])
        self.assertNotEqual(first.split()[-1], second.split()[-1])

    def test_commit_failure_and_postcommit_visibility_change_withhold_receipts(self):
        def rollback(tx, *args):
            tx.db.execute('ROLLBACK')
            raise sqlite3.IntegrityError('cancelled')

        with patch.object(cli.Tx, '__exit__', rollback):
            code, out, _ = self.cli('event', self.w, 'rollback')
        self.assertEqual(code, 1)
        self.assertNotIn('trk.trace-', out)
        self.assertEqual(self.d.execute('SELECT count(*) FROM events').fetchone()[0], 0)

        def restrict(db):
            self.d.execute('UPDATE workstreams SET boundary_ok=0')
            self.d.commit()

        with patch.object(cli, 'sweep_after_write', restrict):
            self.assertEqual(self.ok('event', self.w, 'note'), 'ok e1\n')

    def test_no_receipt_for_restricted_visibility_at_either_boundary(self):
        for fields in (dict(parked=1), dict(status='parked'), dict(boundary_ok=0),
                       dict(data_class='finance'), dict(comms_rules='restricted')):
            with self.subTest(fields=fields):
                ticket = str(self.ws(**fields))
                self.assertNotIn('trk.trace-', self.ok('event', ticket, 'note'))
        self.assertEqual(self.ok('set', ticket, 'comms_rules='), 'ok\n')
        self.assertEqual(self.ok('set', self.w, 'boundary_ok=0'), 'ok\n')

    def test_no_receipt_on_noop_or_multi_target(self):
        self.assertEqual(self.ok('set', self.w, 'title=Sample'), 'ok\n')
        item = self.item(int(self.w))
        self.assertNotIn('trk.trace-', self.ok('event', 'item:%d' % item, 'note'))
        self.assertNotIn('trk.trace-', self.ok('done', self.w, '--items', 'close'))
        self.assertEqual(self.ok('done', self.w), 'ok\n')

    def test_guidance_precedes_receipt_and_auto_reopening_is_ambiguous(self):
        self.item(int(self.w))
        self.ok('check', self.w, 'plan', 'state=done', 'via=test', 'source=tracker', 'kind=work_item')
        done = self.ok('done', self.w, 'verified')
        self.assertIn('1 item is still open', done)
        self.confirmed(done, 2, 'done', 'verified')
        with patch.dict(cli.config(), done_needs_proof=True):
            out = self.ok('check', self.w, 'plan', 'state=open', 'via=test')
        self.assertEqual(self.d.execute('SELECT count(*) FROM events').fetchone()[0], 4)
        self.assertNotIn('trk.trace-', out)

    def test_opt_in_only_and_read_commands_unchanged(self):
        for flag in ('', '0', 'true'):
            with patch.dict(os.environ, TRK_TRACE_RECEIPT=flag):
                self.assertRegex(self.ok('event', self.w, 'note'), r'^ok e\d+\n$')
        self.assertEqual(json.loads(self.ok('trace', '--anchors', '--json'))['schema'], 'trk.trace-anchors/1')


class Traces(Base):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop('TRK_TRACE_INDEX', None)
        self.path = Path(self.db_file + '.traces.jsonl')
        self.w = self.ws('Private title')
        self.e = self.ins('events', ws_id=self.w, ts='2026-12-20T09:00:00Z', actor='private actor',
                          session_id='private id', kind='note', text='private contents')

    def anchors(self):
        return json.loads(self.ok('trace', '--anchors', '--json'))['events']

    def link(self, event, first=1):
        return dict(schema='trk.trace/1', ticket=event['ticket'], event=event['event'], anchor=event['anchor'],
                    provider='codex', session='a' * 64, version='b' * 64, first=first, last=first + 1)

    def links(self, ticket):
        result = json.loads(self.ok('trace', str(ticket), '--json'))
        self.assertEqual(result, dict(schema='trk.trace-links/1', ticket=ticket, links=result['links']))
        return result['links']

    def test_only_named_sources_can_supplement_a_link(self):
        event, = self.anchors()
        citation = dict(self.link(event, 2), basis='citation')
        legacy = dict(self.link(event, 4), basis='legacy')
        invalid = [dict(self.link(event), basis=b) for b in (None, '', False, [], 'confirmed', 'Citation', 'legacy ')]
        invalid.append(dict(citation, first=1, explanation='private'))
        self.path.write_text('\n'.join(map(json.dumps, invalid + [legacy, citation, legacy])))
        self.assertEqual(self.links(self.w), [citation, legacy])
        text = self.ok('trace', str(self.w))
        self.assertIn('[citation]', text)
        self.assertIn('[legacy]', text)
        self.assertNotIn('private', text)

    def test_one_selector_keeps_strongest_basis_in_either_order(self):
        direct = self.link(self.anchors()[0])
        citation, legacy = (dict(direct, basis=b) for b in ('citation', 'legacy'))
        for strongest, rest in ((direct, [legacy, citation]), (citation, [legacy])):
            for rows in ([strongest, *rest], [*rest, strongest]):
                with self.subTest(basis=strongest.get('basis'), first=rows[0].get('basis')):
                    self.path.write_text('\n'.join(map(json.dumps, rows)))
                    self.assertEqual(self.links(self.w), [strongest])

    def test_board_lookup_reuses_the_connection_and_skips_events_without_candidates(self):
        from trk import trace
        row = dict(self.link(self.anchors()[0]), basis='citation')
        self.path.write_text(json.dumps(row))
        with patch.object(cli, 'connect', side_effect=AssertionError('second connection')):
            with patch.object(trace, 'anchors', side_effect=AssertionError('no candidates')):
                self.assertEqual(trace.links(self.w + 1, self.d), [])
            self.assertEqual(trace.links(self.w, self.d), [row])
            self.d.execute('UPDATE workstreams SET parked=1')
            self.assertEqual(trace.links(self.w, self.d), [])

    def test_one_session_two_tickets_and_repeated_read_only_lookup(self):
        done = self.ws(status='done')
        self.ins('events', ws_id=done, text='second note')
        self.ins('events', text='no ticket')
        self.ins('events', ws_id=self.w, ts='private timestamp')
        before = list(self.d.iterdump())
        with patch.object(cli, 'connect', wraps=cli.connect) as connect:
            data = json.loads(self.ok('trace', '--anchors', '--json'))
            a, b = data['events']
            self.assertEqual(data, dict(schema='trk.trace-anchors/1', events=[a, b]))
            self.assertEqual(a, dict(event=self.e, ticket=self.w, ts='2026-12-20T09:00:00Z', anchor=a['anchor']))
            self.assertRegex(a['anchor'], r'^[0-9a-f]{64}$')
            self.assertNotIn('private', json.dumps(data))
            self.assertEqual(self.anchors(), [a, b])
            self.assertEqual(self.links(self.w), [])
            self.assertFalse(self.path.exists())
            one, two = self.link(a), self.link(b, 12)
            raw = '\n'.join((json.dumps(one), json.dumps(two), json.dumps(one, sort_keys=True))) + '\n'
            self.path.write_text(raw)
            self.assertEqual(self.links(self.w), [one])
            self.assertEqual(self.links(done), [two])
            self.assertIn('codex:%s:%s:12-13' % (two['session'], two['version']), self.ok('trace', str(done)))
            self.assertTrue(all(c.kwargs == {'readonly': True} for c in connect.call_args_list))
            self.assertEqual(self.path.read_text(), raw)
        self.assertEqual(list(self.d.iterdump()), before)

    def test_visibility_is_live_and_missing_is_unknown(self):
        self.path.write_text(json.dumps(self.link(self.anchors()[0])))
        for change in ("comms_rules='restricted'", "data_class='finance'", 'boundary_ok=0', 'parked=1', "status='parked'"):
            with self.subTest(change=change):
                self.d.execute('UPDATE workstreams SET ' + change)
                self.d.commit()
                self.assertEqual(self.anchors(), [])
                self.assertEqual(self.links(self.w), [])
                self.assertIn('unknown', self.ok('trace', str(self.w)).lower())
                self.d.execute("UPDATE workstreams SET comms_rules=NULL,data_class=NULL,boundary_ok=1,parked=0,status='done'")
                self.d.commit()
                self.assertEqual(len(self.links(self.w)), 1)
        self.d.execute('DELETE FROM workstreams')
        self.d.commit()
        self.assertEqual(self.anchors(), [])
        self.assertEqual(self.links(self.w), [])

    def test_other_board_with_same_ids_must_match_the_whole_event(self):
        self.path.write_text(json.dumps(self.link(self.anchors()[0])))
        target = str(Path(self.tmp) / 'another.db')
        other = sqlite3.connect(target)
        self.addCleanup(other.close)
        self.d.backup(other)
        with patch.object(cli, 'DB', target), patch.dict(os.environ, TRK_TRACE_INDEX=str(self.path)):
            self.assertEqual(len(self.links(self.w)), 1)
            for field, value in dict(ts='2026-12-20T09:00:01Z', actor='other', text='private contents ',
                                     session_id='other', item_id=4, kind='field').items():
                with self.subTest(field=field):
                    self.d.backup(other)
                    other.execute('UPDATE events SET ' + field + '=?', (value,))
                    other.commit()
                    self.assertEqual(self.links(self.w), [])

    def test_untrusted_rows_and_paths_never_escape(self):
        good = self.link(self.anchors()[0])
        bad = [dict(good, **change) for change in (
            dict(extra='/private/path'), dict(provider='https://private'), dict(provider='bad\nword'),
            dict(schema='trk.trace/2'), dict(session='../private'), dict(version='f' * 63), dict(event=True),
            dict(ticket=True), dict(first=True), dict(first=0), dict(first=2, last=1), dict(last=2.0),
            dict(anchor='0' * 64), dict(ticket=99), dict(event=99))]
        lines = [b'\xffprivate', b'{', b'[]', b'null', b' ' * 1024 + json.dumps(good).encode(),
                 b'{"provider":"private",' + json.dumps(good)[1:].encode()]
        lines.extend(json.dumps(row).encode() for row in bad)
        self.path.write_bytes(b'\n'.join(lines))
        self.assertEqual(self.links(self.w), [])
        self.assertEqual(self.links(99), [])
        self.assertNotIn('private', self.ok('trace', str(self.w)))
        with self.path.open('ab') as f:
            f.write(b'\n' + json.dumps(good).encode() + b'\n')
        self.assertEqual(self.links(self.w), [good])
        alias = Path(self.tmp) / 'private-alias'
        alias.symlink_to(self.path)
        with patch.dict(os.environ, TRK_TRACE_INDEX=str(alias)):
            self.assertEqual(self.links(self.w), [])
        for args in ((), ('--anchors',), ('--anchors', '1', '--json'), ('--/private/path',), ('0',), ('9' * 60,)):
            code, out, err = self.cli('trace', *args)
            self.assertEqual(code, 64)
            self.assertNotIn('private', out + err)

    def test_bounded_index_and_text_keep_json_complete(self):
        event, = self.anchors()
        links = [dict(self.link(event, i), provider='pi') for i in range(1, 33)]
        self.path.write_text('\n'.join(map(json.dumps, links)))
        self.assertEqual(self.links(self.w), links)
        self.assertIn('2 more', self.ok('trace', str(self.w)))
        with patch('trk.trace.MAX_BYTES', 100), self.subTest(limit='file'):
            self.assertEqual(self.links(self.w), [])
        with patch('trk.trace.MAX_ROWS', 1), self.subTest(limit='rows'):
            self.assertEqual(self.links(self.w), [])
            self.ins('events', ws_id=self.w, text='second')
            code, out, err = self.cli('trace', '--anchors', '--json')
            self.assertEqual(code, 1)
            self.assertIn('Too many', err)
            self.assertNotIn('private', out + err)

    def test_no_creation_or_migration(self):
        self.d.execute('PRAGMA user_version=14')
        self.assertEqual(self.cli('trace', '--anchors', '--json')[0], 1)
        self.assertEqual(self.d.execute('PRAGMA user_version').fetchone()[0], 14)
        with patch.object(cli, 'DB', str(Path(self.tmp) / 'private.db')):
            code, out, err = self.cli('trace', '1')
            self.assertEqual(code, 1)
            self.assertNotIn(self.tmp, out + err)
            self.assertFalse(os.path.exists(cli.DB))

    def test_link_after_fifteen_thousand_other_links(self):
        busy = self.ws()
        self.d.executemany("INSERT INTO events(ws_id,text) VALUES(?,?)", ((busy, str(n)) for n in range(15000)))
        self.d.commit()
        events = self.anchors()
        self.assertEqual(len(events), 15001)
        with self.path.open('w') as f:
            for event in reversed(events):
                f.write(json.dumps(self.link(event, event['event'])) + '\n')
        self.assertEqual(self.links(self.w), [self.link(events[0])])
