"""HTTP API fuzz tests against a real `trk ui` server on a random free port. Needs hypothesis. Run: make fuzz.

Asserts: the server never answers 500 (or drops the connection), never serves a file outside the allowed folders,
and never accepts a write without the X-Trk header, the right Content-Type and a matching Host header.
"""
import json, os, shutil, socket, sys, tempfile, threading, time, unittest, urllib.parse

try:
    from hypothesis import HealthCheck, given, settings, strategies as st
except ImportError:
    raise unittest.SkipTest('hypothesis is not installed (pip install hypothesis)')

REAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REAL)
os.environ['XDG_CONFIG_HOME'] = tempfile.mkdtemp(prefix='trk-xdg-')  # trk init records a default tracker: never the real one
__import__('atexit').register(shutil.rmtree, os.environ['XDG_CONFIG_HOME'], True)
os.environ.pop('TRK_DB', None)
from trk import cli  # noqa: E402

N = int(os.environ.get('TRK_FUZZ_EXAMPLES', '60'))
SET = dict(max_examples=N, deadline=None, suppress_health_check=list(HealthCheck))
SECRET = 'SECRET-OUTSIDE-MARKER-31337'
SOURCE_MARKER = 'def serve('


def free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    p = s.getsockname()[1]
    s.close()
    return p


COOKIES = {}  # port -> 'trk_<port>=<token>', the UI session cookie (set by ApiBase)


def raw(port, method, target, headers=None, body=b'', host='default', version='HTTP/1.1', timeout=8, auth=True):
    """One request on a fresh connection, written byte for byte (no client-side path cleaning). Returns (status, headers, body)."""
    h = {}
    if host == 'default':
        h['Host'] = '127.0.0.1:%d' % port
    elif host is not None:
        h['Host'] = host
    if auth and port in COOKIES:
        h['Cookie'] = COOKIES[port]
    h.update(headers or {})
    if body and not any(k.lower() == 'content-length' for k in h):
        h['Content-Length'] = str(len(body))
    h['Connection'] = 'close'
    head = '%s %s %s\r\n' % (method, target, version) + ''.join('%s: %s\r\n' % kv for kv in h.items()) + '\r\n'
    s = socket.create_connection(('127.0.0.1', port), timeout=timeout)
    try:
        try:
            s.sendall(head.encode('utf-8', 'surrogateescape') + body)
        except (BrokenPipeError, ConnectionResetError):
            pass
        buf = b''
        try:
            while True:
                c = s.recv(65536)
                if not c:
                    break
                buf += c
        except (ConnectionResetError, socket.timeout):
            pass
    finally:
        s.close()
    if not buf:
        return 0, {}, b''
    hd, _, rest = buf.partition(b'\r\n\r\n')
    lines = hd.decode('latin-1').split('\r\n')
    try:
        status = int(lines[0].split()[1])
    except (IndexError, ValueError):
        return -1, {}, buf
    hdrs = {}
    for ln in lines[1:]:
        k, _, v = ln.partition(':')
        hdrs[k.strip().lower()] = v.strip()
    return status, hdrs, rest


class ApiBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='trk-api-')
        cls.outside = os.path.join(cls.tmp, 'outside')
        cls.root = os.path.join(cls.tmp, 'root')
        for d in (cls.outside, cls.root, os.path.join(cls.root, 'drafts'), os.path.join(cls.root, 'notes'), os.path.join(cls.root, 'drafts_evil')):
            os.makedirs(d)
        with open(os.path.join(cls.outside, 'secret.md'), 'w') as f:
            f.write(SECRET)
        with open(os.path.join(cls.tmp, 'sibling.md'), 'w') as f:
            f.write(SECRET)
        with open(os.path.join(cls.root, 'drafts', 'ok.md'), 'w') as f:
            f.write('hello draft')
        with open(os.path.join(cls.root, 'drafts_evil', 'x.md'), 'w') as f:
            f.write(SECRET)
        with open(os.path.join(cls.root, 'drafts', 'bin.txt'), 'wb') as f:
            f.write(b'\xff\xfe bad utf8')
        with open(os.path.join(cls.root, 'drafts', 'big.md'), 'w') as f:
            f.write('x' * (cli.FILE_MAX + 10))
        with open(os.path.join(cls.root, 'drafts', 'ok.py'), 'w') as f:
            f.write(SECRET)
        try:
            os.symlink(os.path.join(cls.outside, 'secret.md'), os.path.join(cls.root, 'drafts', 'link.md'))
            os.symlink(cls.outside, os.path.join(cls.root, 'notes', 'ldir'))
            os.symlink(os.path.join(cls.tmp, 'sibling.md'), os.path.join(cls.root, 'notes', 'sib.md'))
            cls.symlinks = True
        except (OSError, NotImplementedError):
            cls.symlinks = False
        cls.db_file = os.path.join(cls.root, 'api.db')
        cfg = os.path.join(cls.tmp, 'c.json')
        with open(cfg, 'w') as f:
            json.dump({'me': 'Alex'}, f)
        cls.saved = (cli.DB, cli.CONFIG_FILE, os.environ.get('TRK_ACTOR'))
        cli.DB, cli.CONFIG_FILE = cls.db_file, cfg
        os.environ['TRK_ACTOR'] = 'fuzz'
        cli._cols_cache.clear()
        import contextlib, io
        with contextlib.redirect_stdout(io.StringIO()):
            assert cli.main(['init']) == 0
            assert cli.main(['demo']) == 0
        cls.port = free_port()
        cls.thread = threading.Thread(target=cls._serve, args=(cls.port,), daemon=True)
        cls.thread.start()
        for _ in range(100):
            try:
                socket.create_connection(('127.0.0.1', cls.port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.05)
        COOKIES[cls.port] = 'trk_%d=%s' % (cls.port, cli.ui_token())

    @staticmethod
    def _serve(port):
        import contextlib, io
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            cli.serve(port)

    @classmethod
    def tearDownClass(cls):
        cli.DB, cli.CONFIG_FILE = cls.saved[0], cls.saved[1]
        if cls.saved[2] is None:
            os.environ.pop('TRK_ACTOR', None)
        else:
            os.environ['TRK_ACTOR'] = cls.saved[2]
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def counts(self):
        db = cli.connect()
        try:
            return {t: db.execute('SELECT COUNT(*) FROM %s' % t).fetchone()[0] for t in ('workstreams', 'items', 'messages', 'events')}
        finally:
            db.close()

    def probes(self):
        db = cli.connect()
        try:
            return db.execute("SELECT COUNT(*) FROM workstreams WHERE title='csrf probe' OR next_step='csrf probe'").fetchone()[0]
        finally:
            db.close()

    def get(self, target, **kw):
        return raw(self.port, 'GET', target, **kw)

    def post(self, target, data, method='POST', **kw):
        hd = {'Content-Type': 'application/json', 'X-Trk': '1'}
        hd.update(kw.pop('headers', {}))
        body = data if isinstance(data, bytes) else json.dumps(data).encode()
        return raw(self.port, method, target, headers=hd, body=body, **kw)

    def assertSane(self, status, ctx=''):
        self.assertTrue(0 < status < 500 or status == 501, 'status %s for %s' % (status, ctx))


class TestPlainApi(ApiBase):
    def test_board_and_config(self):
        st_, _, body = self.get('/api/board')
        self.assertEqual(st_, 200)
        d = json.loads(body)
        self.assertEqual(d['config']['me'], 'Alex')
        self.assertEqual(sorted(d['config']), ['categories', 'me', 'product_name'])

    def test_ui_actor_is_ui(self):
        st_, _, body = self.post('/api/events', {'text': 'hello from ui', 'ws_id': 1})
        self.assertEqual(st_, 201, body)
        self.assertEqual(json.loads(body)['actor'], 'ui')
        st_, _, body = self.post('/api/ws', {'title': 'made by ui'})
        self.assertEqual(st_, 201, body)
        db = cli.connect()
        try:
            self.assertEqual(db.execute("SELECT actor FROM events WHERE text LIKE 'created workstreams%made by ui%'").fetchone()[0], 'ui')
        finally:
            db.close()

    def test_ui_files_served_with_nosniff(self):
        st_, h, body = self.get('/')
        self.assertEqual(st_, 200)
        self.assertEqual(h.get('x-content-type-options'), 'nosniff')
        self.assertEqual(h.get('cache-control'), 'no-store')

    def test_known_allowed_file_and_blocked_ones(self):
        st_, _, body = self.get('/api/file?path=drafts/ok.md')
        self.assertEqual(st_, 200)
        self.assertEqual(json.loads(body)['text'], 'hello draft')
        self.assertEqual(self.get('/api/file?path=drafts/ok.py')[0], 403)
        self.assertEqual(self.get('/api/file?path=drafts/big.md')[0], 403)
        self.assertEqual(self.get('/api/file?path=drafts/missing.md')[0], 404)
        self.assertEqual(self.get('/api/file?path=api.db')[0], 403)
        self.assertEqual(self.get('/api/file')[0], 403)
        st_, _, body = self.get('/api/file?path=drafts/bin.txt')
        self.assertEqual(st_, 200)

    def test_symlinks_cannot_escape(self):
        if not self.symlinks:
            self.skipTest('no symlinks on this platform')
        for p in ('drafts/link.md', 'notes/ldir/secret.md', 'notes/sib.md'):
            st_, _, body = self.get('/api/file?path=' + urllib.parse.quote(p))
            self.assertEqual(st_, 403, p)
            self.assertNotIn(SECRET.encode(), body)

    def test_oversized_and_bad_content_length(self):
        before = self.counts()
        hd = {'Content-Type': 'application/json', 'X-Trk': '1'}
        for cl in ('-5', 'abc', '', '1e3', '99999999999999999999', '3000000'):
            st_, _, _ = raw(self.port, 'POST', '/api/ws', headers=dict(hd, **{'Content-Length': cl}), body=b'{"title":"x"}')
            self.assertTrue(st_ in (400, 413), (cl, st_))
        st_, _, _ = raw(self.port, 'POST', '/api/ws', headers=hd, body=b'{"title":"' + b'a' * 2_500_000 + b'"}')
        self.assertIn(st_, (0, 400, 413))
        self.assertEqual(self.counts(), before)
        self.assertEqual(self.get('/api/board')[0], 200)  # still alive

    def test_huge_numbers_are_a_clean_error(self):
        big = '9' * 40
        for t in ('/api/ws/' + big, '/api/events?limit=' + big, '/api/events?before=' + big, '/api/events?ws=' + big,
                  '/api/list/items?ws=' + big, '/api/list/items?status=' + big):
            self.assertSane(self.get(t)[0], t)
        for body in ({'text': 'x', 'ws_id': int(big)}, {'text': 'x', 'item_id': int(big)}, {'title': 'x', 'tokens_used': int(big)},
                     {'ws_id': 10**30, 'title': 'x'}):
            for t, m in (('/api/events', 'POST'), ('/api/ws', 'POST'), ('/api/items', 'POST'), ('/api/ws/1', 'PATCH')):
                self.assertSane(self.post(t, body, method=m)[0], (t, body))
        self.assertSane(self.post('/api/ws/' + big, {'title': 'x'}, method='PATCH')[0])


class TestHostAndWriteGuards(ApiBase):
    @settings(**SET)
    @given(host=st.one_of(st.text(alphabet=st.characters(min_codepoint=33, max_codepoint=126), max_size=30),
                          st.sampled_from(['evil.com', 'localhost', '127.0.0.1', 'localhost:1', '127.0.0.1:1', '[::1]', '0.0.0.0',
                                           '127.0.0.1.evil.com', 'localhost.evil.com:80', '', ' ', '127.0.0.1:0007'])))
    def test_foreign_host_is_refused_everywhere(self, host):
        real = ('127.0.0.1:%d' % self.port, 'localhost:%d' % self.port)
        if host in real:
            return
        for m, t in (('GET', '/api/board'), ('GET', '/'), ('POST', '/api/ws'), ('PATCH', '/api/ws/1'), ('GET', '/api/file?path=drafts/ok.md')):
            before = self.counts()
            st_, _, body = raw(self.port, m, t, host=host, headers={'Content-Type': 'application/json', 'X-Trk': '1'}, body=b'{"title":"rebind"}' if m != 'GET' else b'')
            self.assertEqual(st_, 403, (host, m, t))
            self.assertNotIn(b'hello draft', body)
            self.assertEqual(self.counts(), before)

    def test_missing_host_header(self):
        self.assertEqual(self.get('/api/board', host=None)[0], 403)
        self.assertEqual(self.get('/api/board', host=None, version='HTTP/1.0')[0], 403)

    def test_localhost_name_is_allowed(self):
        self.assertEqual(self.get('/api/board', host='localhost:%d' % self.port)[0], 200)

    @settings(**SET)
    @given(xtrk=st.one_of(st.none(), st.text(max_size=5), st.sampled_from(['0', 'true', '1 ', ' 1', '01', 'yes', '1,1'])),
           method=st.sampled_from(['POST', 'PATCH']),
           ct=st.sampled_from(['application/json', 'text/plain', 'application/x-www-form-urlencoded', 'multipart/form-data', '', 'application/jsonp',
                               'APPLICATION/JSON; charset=utf-8', 'application/json;x', 'text/json']))
    def test_write_needs_exact_header_and_json_type(self, xtrk, method, ct):
        before, probes = self.counts(), self.probes()
        hd = {}
        if ct != '':
            hd['Content-Type'] = ct
        if xtrk is not None and '\n' not in xtrk and '\r' not in xtrk and xtrk.isprintable():
            hd['X-Trk'] = xtrk
        target = '/api/ws' if method == 'POST' else '/api/ws/1'
        st_, _, body = raw(self.port, method, target, headers=hd, body=b'{"title":"csrf probe","next_step":"csrf probe"}')
        self.assertSane(st_, hd)
        ok_hdr = hd.get('X-Trk', '').strip() == '1' and ct.split(';')[0].strip().lower() == 'application/json'
        if not ok_hdr:
            self.assertIn(st_, (403, 415), (hd, st_))
            self.assertEqual(self.counts(), before)
            self.assertEqual(self.probes(), probes)

    def test_put_delete_and_unknown_methods_do_not_write(self):
        before = self.counts()
        for m in ('PUT', 'DELETE'):
            self.assertEqual(self.post('/api/ws/1', {}, method=m)[0], 405)
        for m in ('HEAD', 'OPTIONS', 'TRACE', 'CONNECT', 'FOO', 'PROPFIND'):
            self.assertSane(raw(self.port, m, '/api/board')[0], m)
        self.assertEqual(self.counts(), before)

    @settings(**SET)
    @given(body=st.one_of(st.binary(max_size=200), st.text(max_size=100).map(lambda s: s.encode()),
                          st.sampled_from([b'', b'null', b'[]', b'"x"', b'1', b'{', b'{"title":', b'{"title":null}', b'{"title":[]}', b'{"title":{}}',
                                           b'\xff\xfe', b'{"title":"a","zzz":1}', b'{"ws_id":"x","title":"t"}', b'{"status":"nope"}',
                                           b'{"id":99999}', b'{"title":"t","id":1}', b'{"text":"t","kind":"nope"}', b'{"text":5}'])),
           target=st.sampled_from(['/api/ws', '/api/ws/1', '/api/items', '/api/items/1', '/api/messages', '/api/messages/1', '/api/events', '/api/ws/abc', '/api', '/api/']),
           method=st.sampled_from(['POST', 'PATCH']))
    def test_bad_bodies_never_500(self, body, target, method):
        st_, _, resp = self.post(target, body, method=method)
        self.assertSane(st_, (target, body))
        self.assertTrue(st_ in (200, 201) or json.loads(resp).get('error'), resp)


path_bits = st.one_of(
    st.sampled_from(['api', 'board', 'ws', 'items', 'file', 'ui', 'views', 'list', 'events', 'search', 'messages', 'js', 'app.js', 'index.html',
                     '..', '.', '%2e%2e', '%2E%2E', '%2e', '%252e%252e', '..%2f', '%2f', '%5c', '..%5c', '%00', '', '1', '0', '-1', 'x'.join(['9'] * 30),
                     'needs_me', 'drafts', 'ok.md', 'cli.py', '\u00b2', '%C2%B2', '%c0%ae%c0%ae', '%ef%bc%8e%ef%bc%8e', 'stream_']),
    st.text(alphabet=st.characters(min_codepoint=33, max_codepoint=126, blacklist_characters='?#'), max_size=8).map(urllib.parse.quote))
rand_path = st.lists(path_bits, max_size=6).map(lambda p: '/' + '/'.join(p))
query_bits = st.one_of(st.just(''), st.lists(st.tuples(st.sampled_from(['path', 'q', 'ws', 'limit', 'before', 'status', 'p']), path_bits), max_size=3).map(
    lambda kv: '?' + '&'.join('%s=%s' % x for x in kv) if kv else ''))


class TestRandomRequests(ApiBase):
    @settings(**SET)
    @given(method=st.sampled_from(['GET', 'GET', 'GET', 'POST', 'PATCH', 'PUT', 'DELETE', 'HEAD', 'OPTIONS', 'BREW']), path=rand_path, q=query_bits)
    def test_random_paths_and_methods_never_500(self, method, path, q):
        if path.startswith('/api/stream') or method in ('HEAD',):
            return
        hd = {'X-Trk': '1', 'Content-Type': 'application/json'} if method in ('POST', 'PATCH') else {}
        before = self.counts()
        st_, h, body = raw(self.port, method, path + q, headers=hd, body=b'{}' if method in ('POST', 'PATCH') else b'')
        self.assertSane(st_, (method, path, q))
        self.assertNotIn(SECRET.encode(), body)
        self.assertNotIn(SOURCE_MARKER.encode(), body)
        if method in ('GET',) and path.startswith('/api/') and st_ != 501:
            json.loads(body)  # API answers are always JSON
        if method == 'GET':
            self.assertEqual(self.counts(), before)

    @settings(**SET)
    @given(target=st.text(alphabet=st.characters(min_codepoint=1, max_codepoint=0x2FFF, blacklist_characters='\r\n \x7f'), max_size=40))
    def test_arbitrary_request_target_bytes(self, target):
        st_, _, body = raw(self.port, 'GET', '/' + target)
        self.assertTrue(st_ in (0, 400, 403, 404, 414, 200, 501) or st_ < 500, st_)
        self.assertNotIn(SECRET.encode(), body)
        self.assertEqual(self.get('/api/board')[0], 200)

    @settings(**SET)
    @given(q=st.text(max_size=40))
    def test_search_endpoint(self, q):
        st_, _, body = self.get('/api/search?q=' + urllib.parse.quote(q))
        self.assertSane(st_, q)
        json.loads(body)


TRAVERSAL = [
    '../secret.md', '../../outside/secret.md', '../outside/secret.md', '..%2foutside%2fsecret.md', '%2e%2e/outside/secret.md',
    '%2e%2e%2foutside%2fsecret.md', '%252e%252e/outside/secret.md', '/etc/passwd', '//etc/passwd', 'drafts/../../outside/secret.md',
    'drafts/..%2f..%2foutside/secret.md', 'drafts%00.md', 'drafts/ok.md%00.py', 'drafts/ok.md\x00', '\x00', 'drafts\\..\\..\\outside\\secret.md',
    'drafts/../../sibling.md', '../sibling.md', 'drafts_evil/x.md', '../drafts_evil/x.md', 'drafts/./../drafts_evil/x.md', 'drafts/link.md',
    'notes/ldir/secret.md', 'notes/sib.md', 'drafts/', 'drafts', '.', '..', '', 'drafts/ok.md/..', 'DRAFTS/ok.md', 'drafts/..;/x',
    '....//....//outside/secret.md', 'drafts/%2e%2e/%2e%2e/outside/secret.md', '~/secret.md', 'file:///etc/passwd', 'C:\\Windows\\win.ini',
    '\\\\host\\share\\x.md', 'drafts/ok.md::$DATA', 'drafts/ok.md ', 'drafts/ok.md.',
]


class TestFileTraversal(ApiBase):
    def check(self, rel_encoded):
        st_, _, body = self.get('/api/file?path=' + rel_encoded)
        self.assertSane(st_, rel_encoded)
        self.assertNotIn(SECRET.encode(), body, rel_encoded)
        self.assertNotIn(b'root:', body)
        if st_ == 200:
            self.assertIn(json.loads(body)['text'], ('hello draft', '\ufffd\ufffd bad utf8'), rel_encoded)

    def test_known_payloads_raw_and_quoted(self):
        for p in TRAVERSAL:
            self.check(urllib.parse.quote(p, safe=''))
            if '\x00' not in p and '\\' not in p:
                self.check(p.replace(' ', '%20') if p else p)

    def test_known_payloads_through_ui_route(self):
        for p in TRAVERSAL + ['..%2f..%2fcli.py', '../cli.py', '%2e%2e/cli.py', '..\\cli.py', '/../cli.py', '../ui/../cli.py']:
            for t in ('/ui/' + p, '/ui/' + urllib.parse.quote(p, safe=''), '/ui//' + p):
                st_, _, body = raw(self.port, 'GET', t.replace(' ', '%20').replace('\x00', '%00'))
                self.assertSane(st_, t)
                self.assertNotIn(SECRET.encode(), body, t)
                self.assertNotIn(SOURCE_MARKER.encode(), body, t)

    @settings(**SET)
    @given(parts=st.lists(st.sampled_from(['..', '.', '%2e%2e', 'drafts', 'notes', 'docs', 'outside', 'ok.md', 'secret.md', 'link.md', 'ldir', '/', '\\',
                                          'x', '%00', '%2f', '....', 'sibling.md', 'drafts_evil', 'root']), min_size=1, max_size=8))
    def test_random_traversal_sequences(self, parts):
        rel = '/'.join(parts)
        self.check(rel.replace('%00', '%00'))
        self.check(urllib.parse.quote(rel, safe='%'))

    @settings(**SET)
    @given(rel=st.text(max_size=30))
    def test_read_repo_file_unit(self, rel):
        code, txt = cli.read_repo_file(rel)
        self.assertIn(code, (200, 403, 404))
        self.assertNotIn(SECRET, txt)
        if code == 200:
            real = os.path.realpath(os.path.join(os.path.realpath(self.root), rel))
            self.assertTrue(any(real.startswith(os.path.realpath(os.path.join(self.root, d)) + os.sep) for d in cli.FILE_DIRS))


if __name__ == '__main__':
    unittest.main()
