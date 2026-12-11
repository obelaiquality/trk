"""Tests for the port of `trk ui`: a second board on the same computer gets the next free port, and a port that the
user named is never changed. Run: python3 -m unittest tests.test_ui_port"""
import http.server, os, socket, sys, unittest

REAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REAL)
from tests import test_today_lint as T  # noqa: E402  (its Base sets up a temporary board)
cli = T.cli


class Port(T.Base):
    def setUp(self):
        super().setUp()
        # A real listener on a port of the system's choice, and a server that binds but does not stay.
        self.busy = socket.create_server(('127.0.0.1', 0))
        self.addCleanup(self.busy.close)
        self.taken = self.busy.getsockname()[1]
        real = http.server.ThreadingHTTPServer.serve_forever
        http.server.ThreadingHTTPServer.serve_forever = lambda srv, *a: None
        self.addCleanup(setattr, http.server.ThreadingHTTPServer, 'serve_forever', real)

    def test_a_named_port_in_use_is_one_sentence(self):
        code, out, err = self.cli('ui', '--port', str(self.taken))
        self.assertEqual(code, 1, out + err)
        self.assertIn('port %d is in use' % self.taken, err)
        self.assertNotIn('Traceback', err)

    def test_without_a_port_the_next_free_one(self):
        self.addCleanup(setattr, cli, 'UI_PORT', getattr(cli, 'UI_PORT', None))
        cli.UI_PORT = self.taken
        code, out, err = self.cli('ui')
        self.assertEqual(code, 0, out + err)
        port = int(out.split('127.0.0.1:')[1].split('/')[0])
        self.assertTrue(self.taken < port < self.taken + cli.UI_PORTS, port)


if __name__ == '__main__':
    unittest.main()
