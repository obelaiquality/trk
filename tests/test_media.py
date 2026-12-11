"""Tests for pictures and videos: the path rule, GET /api/media, trk attach, lint missing_media and the board's cover.
Temp folders and invented data only. Run: python3 -m unittest tests.test_media"""
import contextlib, http.client, io, json, os, socket, sys, threading, unittest, urllib.parse

REAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REAL)
from tests import test_today_lint as T  # noqa: E402  (its Base sets up a temporary board)
from trk import media  # noqa: E402
cli = T.cli

PNG = b'\x89PNG\r\n\x1a\n' + bytes(range(256)) * 4
BAD = ['', 'media', 'media/', '/media/a.png', 'media/../a.png', '../media/a.png', 'media/./a.png', 'media//a.png', 'media/.a.png',
       'media/a.svg', 'media/a.html', 'media/a', 'media/a.png/', 'media/png', 'Media/a.png', 'me dia/a.png', 'media/a b.png', 'media/a\\b.png',
       'media/..\\a.png', 'media/a%2e.png', 'media/a"b.png', "media/a'b.png", 'media/a<b.png', 'media/a?.png', 'media/a#.png', 'media/a:b.png',
       'javascript:alert(1)/a.png', 'http://e.com/a.png', '//e.com/a.png', 'media/a\x00.png', 'media/a.png\n', 'media/a.png\x00',
       'media/é.png', 'x' * 31 + '/a.png', 'media/' + 'a' * 400 + '.png']


class Web(T.Base):
    """A board with a running web server: self.get(path), self.send(method, path, body)."""
    conf = {}

    def setUp(self):
        super().setUp()
        self.config(**self.conf)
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
        with contextlib.redirect_stdout(io.StringIO()):
            cli.serve(self.port)

    def config(self, **kw):
        with open(os.path.join(self.tmp, 'c.json'), 'w') as f:
            json.dump(dict({'me': 'Alex'}, **kw), f)
        cli._config_cache.clear()

    def raw(self, method, path, body=None, headers=None, cookie=True):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=8)
        h = {'Host': '127.0.0.1:%d' % self.port}
        if cookie:
            h['Cookie'] = self.cookie
        h.update(headers or {})
        c.request(method, path, body=body, headers=h)
        r = c.getresponse()
        out = r.status, dict(r.getheaders()), r.read()
        c.close()
        return out

    def get(self, path):
        return json.loads(self.raw('GET', path)[2])

    def send(self, method, path, body, **kw):
        st, _, out = self.raw(method, path, json.dumps(body).encode(), dict({'Content-Type': 'application/json', 'X-Trk': '1'}, **kw))
        return st, json.loads(out)

    def put(self, rel, data=PNG, root=None):
        p = os.path.join(root or os.path.join(self.tmp, 'media'), rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'wb') as f:
            f.write(data)
        return p

    def note(self, ws, text):
        return self.ins('events', ws_id=ws, kind='note', text=text)

    def lint(self, rule):
        return [(r['ws_id'], r['detail']) for r in json.loads(self.ok('lint', '--json')) if r['rule'] == rule]


class Path(unittest.TestCase):
    def test_good_and_bad(self):
        for p in ('media/a.png', 'media/7/Tiles_1-2.JPG', 'kitchen-2/x/y/z.webm', 'm/a..b.mov', 'm/a+b,c@2x=~1.gif'):
            self.assertTrue(media.valid(p), p)
        for p in BAD + [None, 3]:
            self.assertIsNone(media.valid(p), repr(p))

    def test_range(self):
        for h, want in (('bytes=0-0', (0, 0)), ('bytes=5-', (5, 9)), ('bytes=2-99', (2, 9)), ('bytes=-3', (7, 9)), ('bytes=-30', (0, 9)),
                        ('bytes=10-', False), ('bytes=-0', False), ('bytes=5-2', None), ('bytes=-', None), ('bytes=0-1,3-4', None),
                        ('items=0-1', None), ('', None), (None, None), ('bytes=a-b', None), ('bytes=' + '9' * 40 + '-', None)):
            self.assertEqual(media.byte_range(h, 10), want, h)

    def test_embeds_stay_linear(self):
        import time
        t = time.time()
        for s in ('![' * 60000, '![a](' * 40000, '![' + 'a' * 100000, '![a](' + 'b' * 100000):
            media.embeds(s)
        self.assertLess(time.time() - t, 2)


class Get(Web):
    conf = {'media_dirs': {'shots': '~/shots'}}  # HOME is the temp folder

    def m(self, path, **headers):
        return self.raw('GET', '/api/media?path=' + urllib.parse.quote(path, safe=''), headers=headers)

    def test_a_picture_with_its_headers(self):
        self.put('7/a.png')
        st, h, body = self.m('media/7/a.png')
        self.assertEqual((st, body), (200, PNG))
        self.assertEqual((h['Content-Type'], h['X-Content-Type-Options'], h['Accept-Ranges'], h['Cache-Control']),
                         ('image/png', 'nosniff', 'bytes', 'private, max-age=0'))
        self.assertIn("default-src 'self'", h['Content-Security-Policy'])
        st, h2, body = self.m('media/7/a.png', **{'If-None-Match': h['ETag']})
        self.assertEqual((st, body), (304, b''))

    def test_a_configured_folder(self):
        self.put('b.MP4', root=os.path.join(self.tmp, 'shots'))
        st, h, _ = self.m('shots/b.MP4')
        self.assertEqual((st, h['Content-Type']), (200, 'video/mp4'))

    def test_needs_the_cookie(self):
        self.put('a.png')
        self.assertEqual(self.raw('GET', '/api/media?path=media/a.png', cookie=False)[0], 403)

    def test_one_range(self):
        self.put('a.mp4', b'0123456789')
        st, h, body = self.m('media/a.mp4', Range='bytes=2-4')
        self.assertEqual((st, body, h['Content-Range'], h['Content-Length']), (206, b'234', 'bytes 2-4/10', '3'))
        st, h, body = self.m('media/a.mp4', Range='bytes=-4')
        self.assertEqual((st, body), (206, b'6789'))
        st, h, body = self.m('media/a.mp4', Range='bytes=10-')
        self.assertEqual((st, body, h['Content-Range']), (416, b'', 'bytes */10'))
        self.assertEqual(self.m('media/a.mp4', Range='bytes=0-1,4-5')[2], b'0123456789')
        self.assertEqual(self.m('media/a.mp4', Range='bytes=2-4', **{'If-Range': '"old"'})[0], 200)

    def test_an_empty_file_and_a_big_one(self):
        self.put('a.mp4', b'')
        self.assertEqual(self.m('media/a.mp4')[::2], (200, b''))
        self.assertEqual(self.m('media/a.mp4', Range='bytes=0-')[0], 416)
        self.put('b.mp4', os.urandom(300000))
        self.assertEqual(len(self.m('media/b.mp4')[2]), 300000)
        with open(self.put('c.mp4', b''), 'r+b') as f:
            f.truncate(media.MAX_BYTES + 1)  # a sparse file
        self.assertEqual(self.m('media/c.mp4')[0], 413)

    def test_nothing_outside_the_folder(self):
        self.put('a.png')
        out = self.put('secret.png', root=self.tmp)
        os.symlink(out, os.path.join(self.tmp, 'media', 'link.png'))
        os.symlink(self.tmp, os.path.join(self.tmp, 'media', 'up'))
        os.symlink(os.path.join(self.tmp, 'media', 'a.png'), os.path.join(self.tmp, 'media', 'in.png'))
        os.symlink(self.put('a.txt'), os.path.join(self.tmp, 'media', 'text.png'))
        os.mkdir(os.path.join(self.tmp, 'media', 'dir.png'))
        for p in BAD + ['media/link.png', 'media/up/secret.png', 'media/text.png', 'media/dir.png', 'media/none.png', 'other/a.png', 'media/../secret.png']:
            self.assertEqual(self.m(p.encode('utf-8', 'surrogateescape').decode('utf-8'))[0], 404, repr(p))
        self.assertEqual(self.m('media/in.png')[0], 200)
        self.assertEqual(self.raw('GET', '/api/media')[0], 404)


class Config(Web):
    def test_a_wrong_value_is_refused(self):
        for bad in ([], 'x', None, {'Media': '/tmp'}, {'a b': '/tmp'}, {'': '/tmp'}, {'x' * 31: '/tmp'}, {'a': 'rel/path'}, {'a': ''}, {'a': 3}, {'a\n': '/tmp'}):
            self.config(media_dirs=bad)
            code, _, err = self.cli('q', 'needs_me')
            self.assertEqual(code, 1, bad)
            self.assertIn('config: media_dirs must map names', err)

    def test_a_good_one_keeps_media(self):
        self.config(media_dirs={'shots-2': '/tmp/x'})
        self.assertEqual(cli.media_dirs(), {'media': os.path.join(self.tmp, 'media'), 'shots-2': '/tmp/x'})


class Attach(Web):
    def test_copies_and_adds_a_note(self):
        w = self.ws('Kitchen refit')
        src = self.put('My Tiles (final).PNG', root=self.tmp)
        out = self.ok('attach', str(w), src, 'Grey [matt] tiles\nwith white grout')
        path = out.split()[2]
        self.assertRegex(path, r'^media/%d/my-tiles-final-[0-9a-f]{8}\.png$' % w)
        with open(os.path.join(self.tmp, path), 'rb') as f:
            self.assertEqual(f.read(), PNG)
        e = self.d.execute('SELECT * FROM events ORDER BY id DESC LIMIT 1').fetchone()
        self.assertEqual((e['kind'], e['ws_id'], e['text']), ('note', w, '![Grey (matt) tiles with white grout](%s)' % path))
        self.assertEqual(out.split()[1], 'e%d' % e['id'])

    def test_the_same_name_never_overwrites(self):
        w = self.ws()
        a = self.ok('attach', str(w), self.put('a.png', b'one', self.tmp), 'one').split()[2]
        b = self.ok('attach', str(w), self.put('a.png', b'two', self.tmp), 'two', '--as', 'a.png').split()[2]
        self.assertEqual(self.ok('attach', str(w), self.put('a.png', b'one', self.tmp), 'again').split()[2], a)
        self.assertNotEqual(a, b)
        with open(os.path.join(self.tmp, a), 'rb') as f:
            self.assertEqual(f.read(), b'one')
        self.assertEqual(len(os.listdir(os.path.join(self.tmp, 'media', str(w)))), 2)

    def test_as_gives_the_name(self):
        w = self.ws()
        src = self.put('a.png', root=self.tmp)
        self.assertIn('/before-', self.ok('attach', str(w), src, 'x', '--as', '../../Before'))
        self.assertRegex(self.ok('attach', str(w), src, 'x', '--as', '???'), r'/picture-\w{8}\.png')

    def test_refusals(self):
        w = self.ws()
        txt, png = self.put('a.txt', root=self.tmp), self.put('a.png', root=self.tmp)
        for args in ((str(w), txt, 'x'), (str(w), os.path.join(self.tmp, 'no.png'), 'x'), ('99', png, 'x')):
            code, _, err = self.cli('attach', *args)
            self.assertEqual(code, 1, args)
            self.assertTrue(err.startswith('trk: '), err)
        self.assertEqual(self.cli('attach', str(w), png)[0], 64)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'media', '99')))


class Lint(Web):
    def test_missing_media(self):
        self.put('a.png')
        ok = self.ws(problem='![x](media/a.png) and ![web](https://example.com/x.png)')
        bad = self.ws(details='![x](media/none.png)')
        note = self.ws()
        self.note(note, '![x](shots/b.png)')
        ask = self.ws()
        self.ins('decisions', ws_id=ask, question='Which?', options='A ![a](media/a.png)\nB ![b](media/../b.png)')
        done = self.ws(status='done', problem='![x](media/none.png)')
        self.assertEqual(self.lint('missing_media'), [(bad, 'no such picture or video: media/none.png'), (note, 'no such picture or video: shots/b.png'),
                                                      (ask, 'no such picture or video: media/../b.png')])
        self.assertTrue(ok and done)


if __name__ == '__main__':
    unittest.main()
