"""Tests: the stream names the version of the page's files first, and `trk ui --url` prints the address of the page that
runs for this tracker. Temporary folders and invented data only. Run: python3 -m unittest tests.test_page_renews"""
import contextlib, io, json, os, shutil, socket, stat, subprocess, sys, tempfile, threading, time, unittest

REAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REAL)
from tests import test_today_lint as T  # noqa: E402  (its Base sets up a temporary board)
cli = T.cli


def free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    p = s.getsockname()[1]
    s.close()
    return p


def read_events(port, cookie, want=1, timeout=6):
    """Open /api/stream and return the first `want` events as (name, data) pairs."""
    s = socket.create_connection(('127.0.0.1', port), timeout=timeout)
    try:
        s.sendall(('GET /api/stream HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nCookie: %s\r\nConnection: close\r\n\r\n' % (port, cookie)).encode())
        buf, end = b'', time.time() + timeout
        while time.time() < end:
            body = buf.split(b'\r\n\r\n', 1)[1] if b'\r\n\r\n' in buf else b''
            if sum(1 for b in body.split(b'\n\n') if b.strip() and not b.startswith(b':') and b'event:' in b) >= want:
                break
            c = s.recv(4096)
            if not c:
                break
            buf += c
    finally:
        s.close()
    out = []
    for block in buf.split(b'\r\n\r\n', 1)[1].decode().split('\n\n'):
        ev = {}
        for line in block.split('\n'):
            if ': ' in line and not line.startswith(':'):
                k, v = line.split(': ', 1)
                ev[k] = v
        if 'event' in ev:
            out.append((ev['event'], ev.get('data')))
    return out


class Stream(T.Base):
    def setUp(self):
        super().setUp()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(['init']), 0)
        self.port = free_port()
        threading.Thread(target=self._serve, daemon=True).start()
        for _ in range(100):
            try:
                socket.create_connection(('127.0.0.1', self.port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.05)
        self.cookie = 'trk_%d=%s' % (self.port, cli.ui_token())

    def _serve(self):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            cli.serve(self.port)

    def test_the_first_event_is_the_version_of_the_page_files(self):
        ev = read_events(self.port, self.cookie)
        self.assertEqual(ev[0][0], 'version')
        v = json.loads(ev[0][1])['version']
        self.assertRegex(v, r'^[0-9a-f]{12}$')
        self.assertEqual(v, cli.ui_version())
        self.assertEqual(json.loads(read_events(self.port, self.cookie)[0][1])['version'], v)  # same on every connection

    def test_the_version_follows_the_content_of_the_files(self):
        d = tempfile.mkdtemp(prefix='trk-ver-')
        self.addCleanup(shutil.rmtree, d, True)
        os.makedirs(os.path.join(d, 'js'))
        for rel, txt in (('a.js', 'one'), ('js/b.js', 'two')):
            with open(os.path.join(d, rel), 'w') as f:
                f.write(txt)
        v1 = cli.ui_version(d)
        self.assertEqual(cli.ui_version(d), v1)
        with open(os.path.join(d, 'js/b.js'), 'w') as f:
            f.write('three')
        self.assertNotEqual(cli.ui_version(d), v1)


class Url(unittest.TestCase):
    """Real servers in child processes, each with its own tracker folder."""
    def start(self, port=None):
        tmp = os.path.realpath(tempfile.mkdtemp(prefix='trk-url-'))
        self.addCleanup(shutil.rmtree, tmp, True)
        env = dict(os.environ, TRK_DB=os.path.join(tmp, 't.db'), XDG_CONFIG_HOME=os.path.join(tmp, 'x'), HOME=tmp)
        env.pop('TRK_CONFIG', None)
        run = lambda *a: subprocess.run([sys.executable, os.path.join(REAL, 'bin', 'trk')] + list(a), env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(run('init').returncode, 0)
        return tmp, env, run

    def serve(self, env, port):
        p = subprocess.Popen([sys.executable, os.path.join(REAL, 'bin', 'trk'), 'ui', '--port', str(port)], env=env,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(lambda: (p.poll() is None and p.terminate(), p.wait(10)))
        p.stdout.readline()  # "trk ui listening on ..."
        return p

    def test_url_names_the_port_of_this_trackers_page(self):
        a, env_a, run_a = self.start()
        b, env_b, run_b = self.start()
        pa, pb = free_port(), free_port()
        while pb == pa:
            pb = free_port()
        sa, sb = self.serve(env_a, pa), self.serve(env_b, pb)
        ua, ub = run_a('ui', '--url'), run_b('ui', '--url')
        self.assertIn('127.0.0.1:%d/?t=' % pa, ua.stdout)
        self.assertIn('127.0.0.1:%d/?t=' % pb, ub.stdout)
        self.assertNotEqual(ua.stdout.split('?t=')[1], ub.stdout.split('?t=')[1])  # each tracker has its own token
        self.assertIn('127.0.0.1:%d/?t=' % pb, run_a('ui', '--url', '--port', str(pb)).stdout)  # --port wins
        mode = stat.S_IMODE(os.stat(os.path.join(a, cli.UI_ADDR_FILE)).st_mode)
        self.assertEqual(mode, 0o600)

    def test_the_file_goes_when_the_page_stops(self):
        a, env, run = self.start()
        port = free_port()
        s = self.serve(env, port)
        f = os.path.join(a, cli.UI_ADDR_FILE)
        self.assertTrue(os.path.exists(f))
        s.terminate()
        s.wait(10)
        self.assertFalse(os.path.exists(f))

    def test_no_page_running_says_so_and_prints_the_default(self):
        a, env, run = self.start()
        r = run('ui', '--url')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('127.0.0.1:%d/?t=' % cli.UI_PORT, r.stdout)
        self.assertIn('no trk ui is running', r.stderr)

    def test_a_stale_file_is_ignored(self):
        a, env, run = self.start()
        dead = subprocess.Popen([sys.executable, '-c', 'pass'])
        dead.wait()
        for rec in ({'port': free_port(), 'pid': dead.pid}, {'port': free_port(), 'pid': os.getpid()}):  # dead pid; live pid, nothing listens
            with open(os.path.join(a, cli.UI_ADDR_FILE), 'w') as f:
                json.dump(rec, f)
            os.chmod(os.path.join(a, cli.UI_ADDR_FILE), 0o600)
            r = run('ui', '--url')
            self.assertIn('127.0.0.1:%d/?t=' % cli.UI_PORT, r.stdout)
            self.assertIn('no trk ui is running', r.stderr)
        with open(os.path.join(a, cli.UI_ADDR_FILE), 'w') as f:
            f.write('not json')
        self.assertIn('no trk ui is running', run('ui', '--url').stderr)


if __name__ == '__main__':
    unittest.main()
