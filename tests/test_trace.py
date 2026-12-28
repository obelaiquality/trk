"""Trace lookups on temporary boards. No real archives, providers or transcripts."""
import json
import os
import sqlite3
from pathlib import Path
from unittest.mock import patch

from tests.test_today_lint import Base, cli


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
