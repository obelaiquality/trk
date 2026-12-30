"""Check loopback port ownership with synthetic sockets and two temporary boards."""
import contextlib
import errno
import http.server
import io
import os
import signal
import socket
import tempfile
import unittest
from unittest import mock

from trk import cli


class WindowsPort(unittest.TestCase):
    def serve(self, sockets, port=0, system='nt'):
        with contextlib.ExitStack() as stack:
            def patch(*args, **kw):
                return stack.enter_context(mock.patch.object(*args, **kw))

            def listen(server):
                self.handler = server.RequestHandlerClass

            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            patch(cli, 'ui_token', return_value='fixture')
            patch(cli, 'ui_version', return_value='fixture')
            write = patch(cli, 'ui_addr_write')
            patch(cli, 'ui_addr_remove')
            patch(signal, 'signal')
            patch(socket, 'getfqdn', return_value='localhost')
            patch(socket, 'SO_EXCLUSIVEADDRUSE', -5, create=True)
            patch(socket, 'socket', side_effect=sockets)
            patch(http.server.ThreadingHTTPServer, 'serve_forever', listen)
            patch(os, 'name', system)
            cli.serve(port)
            return write.call_args.args[0]

    def test_windows_binds_exclusively_before_listening(self):
        listener = mock.Mock()
        listener.getsockname.return_value = ('127.0.0.1', cli.UI_PORT)
        self.assertEqual(self.serve([listener]), cli.UI_PORT)
        self.assertEqual(listener.method_calls[:2], [
            mock.call.setsockopt(socket.SOL_SOCKET, -5, 1),
            mock.call.bind(('127.0.0.1', cli.UI_PORT))])

    def test_only_an_automatic_port_moves_on_a_windows_bind_conflict(self):
        for winerror in (10013, 10048):
            with self.subTest(winerror=winerror):
                busy, free = mock.Mock(), mock.Mock()
                conflict = OSError(errno.EACCES, 'busy')
                conflict.winerror = winerror
                busy.bind.side_effect = conflict
                free.getsockname.return_value = ('127.0.0.1', cli.UI_PORT + 1)
                self.assertEqual(self.serve([busy, free]), cli.UI_PORT + 1)
                busy.close.assert_called_once_with()
                free.bind.assert_called_once_with(('127.0.0.1', cli.UI_PORT + 1))
                with self.assertRaisesRegex(cli.TrkError, 'port %d is in use' % cli.UI_PORT):
                    self.serve([busy], port=cli.UI_PORT)

    def test_other_errors_are_not_port_conflicts(self):
        for system, method, code in [('posix', 'bind', 10013), ('nt', 'bind', 10049),
                                     ('nt', 'setsockopt', 10013), ('nt', 'listen', 10013)]:
            with self.subTest(system=system, method=method):
                denied = PermissionError(errno.EACCES, 'denied')
                denied.winerror = code
                listener = mock.Mock()
                listener.getsockname.return_value = ('127.0.0.1', cli.UI_PORT)
                getattr(listener, method).side_effect = denied
                with self.assertRaises(PermissionError):
                    self.serve([listener], system=system)

    def test_only_a_reset_before_the_first_request_is_quiet(self):
        listener = mock.Mock()
        listener.getsockname.return_value = ('127.0.0.1', cli.UI_PORT)
        self.serve([listener])
        handler = self.handler.__new__(self.handler)
        handler.rfile = mock.Mock()
        handler.rfile.readline.side_effect = ConnectionResetError
        handler.handle()
        handler.rfile.readline.side_effect = OSError('read failed')
        with self.assertRaisesRegex(OSError, 'read failed'):
            handler.handle()
        handler.rfile.readline.side_effect = None
        handler.rfile.readline.return_value = b'GET / HTTP/1.1\r\n'
        handler.parse_request = mock.Mock(side_effect=ConnectionResetError)
        with self.assertRaises(ConnectionResetError):
            handler.handle()

    def test_two_local_boards_keep_separate_default_ports(self):
        # Hold both real listeners open while checking each address note. No request handler runs.
        ports = set()

        def first(server):
            port = server.server_address[1]
            ports.add(port)

            def second(other):
                ports.add(other.server_address[1])
                self.assertEqual(cli.ui_addr_read(), other.server_address[1])
                with mock.patch.object(cli, 'root_dir', return_value=a):
                    self.assertEqual(cli.ui_addr_read(), port)

            with mock.patch.object(cli, 'root_dir', return_value=b), \
                    mock.patch.object(http.server.ThreadingHTTPServer, 'serve_forever', second):
                cli.serve(0)

        with socket.socket() as choice:
            choice.bind(('127.0.0.1', 0))
            start = min(choice.getsockname()[1], 65536 - cli.UI_PORTS)
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b, \
                mock.patch.object(cli, 'UI_PORT', start), \
                contextlib.redirect_stdout(io.StringIO()), mock.patch.object(signal, 'signal'), \
                mock.patch.object(os, 'kill'), mock.patch.object(cli, 'root_dir', return_value=a), \
                mock.patch.object(http.server.ThreadingHTTPServer, 'serve_forever', first):
            cli.serve(0)
        self.assertEqual(len(ports), 2)
