"""Exercise Windows UI discovery without opening a port or signalling a process."""
import ctypes
import json
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from trk import cli


class WindowsUi(unittest.TestCase):
    def test_an_old_note_never_signals_a_reused_pid(self):
        with tempfile.TemporaryDirectory() as root, mock.patch.object(cli, 'root_dir', return_value=root):
            with open(os.path.join(root, cli.UI_ADDR_FILE), 'w', encoding='ascii') as f:
                json.dump({'port': 7531, 'pid': 4512}, f)
            with mock.patch.object(os, 'name', 'nt'), mock.patch.object(os, 'kill') as signal, \
                    mock.patch.object(socket, 'create_connection') as probe:
                port = cli.ui_addr_read()
                signal.assert_not_called()
                self.assertIsNone(port)
                probe.assert_not_called()

    def test_only_the_original_live_process_can_supply_the_port(self):
        def times(handle, start, end, kernel, user):
            start.dwHighDateTime, start.dwLowDateTime = 2, 17
            return True

        api = mock.Mock()
        api.OpenProcess.return_value = 2**33 + 1
        api.GetProcessTimes.side_effect = times
        api.WaitForSingleObject.return_value = 258
        with tempfile.TemporaryDirectory() as root, mock.patch.object(cli, 'root_dir', return_value=root), \
                mock.patch.object(ctypes, 'WinDLL', create=True, return_value=api), \
                mock.patch.object(os, 'name', 'nt'), mock.patch.object(os, 'kill') as signal, \
                mock.patch.object(socket, 'create_connection') as probe:
            cli.ui_addr_write(7531)
            with open(os.path.join(root, cli.UI_ADDR_FILE), encoding='ascii') as f:
                self.assertEqual(json.load(f)['started'], (2 << 32) + 17)
            self.assertEqual(cli.ui_addr_read(), 7531)
            probe.assert_called_once_with(('127.0.0.1', 7531), timeout=0.5)
            probe.return_value.close.assert_called_once_with()
            api.OpenProcess.assert_called_with(0x101000, False, os.getpid())
            api.WaitForSingleObject.assert_called_with(2**33 + 1, 0)
            self.assertEqual(api.CloseHandle.call_args_list, [mock.call(2**33 + 1)] * 2)
            probe.side_effect = OSError()
            self.assertIsNone(cli.ui_addr_read())  # process still alive, page gone
            probe.reset_mock()
            for case, handle, read, wait in [('exited', 73, times, 0), ('wait error', 73, times, 0xffffffff),
                                            ('no times', 73, None, 258), ('denied', 73, PermissionError(), 258),
                                            ('no handle', None, times, 258)]:
                with self.subTest(case=case):
                    api.OpenProcess.return_value = handle
                    api.GetProcessTimes.side_effect = read
                    api.GetProcessTimes.return_value = False
                    api.WaitForSingleObject.return_value = wait
                    api.CloseHandle.reset_mock()
                    self.assertIsNone(cli.ui_addr_read())
                    self.assertEqual(api.CloseHandle.call_args_list, [mock.call(handle)] if handle else [])
            with mock.patch.object(cli, '_windows_started', return_value=(2 << 32) + 18):
                self.assertIsNone(cli.ui_addr_read())  # the PID now belongs to a different process
            probe.assert_not_called()
            signal.assert_not_called()

    def test_invalid_values_never_reach_the_process_api(self):
        with tempfile.TemporaryDirectory() as root, mock.patch.object(cli, 'root_dir', return_value=root), \
                mock.patch.object(os, 'name', 'nt'), mock.patch.object(os, 'kill') as signal, \
                mock.patch.object(cli, '_windows_started') as started:
            for pid, stamp in [(0, 1), (-1, 1), (True, 1), (2**32 + 1, 1), (1, None), (1, True), (1, 0)]:
                with open(os.path.join(root, cli.UI_ADDR_FILE), 'w', encoding='ascii') as f:
                    json.dump({'pid': pid, 'port': 7531, 'started': stamp}, f)
                self.assertIsNone(cli.ui_addr_read())
            started.assert_not_called()
            signal.assert_not_called()

    @unittest.skipUnless(os.name == 'nt', 'requires native Windows process handles')
    def test_native_windows_child_exits_only_when_its_input_closes(self):
        command = [sys.executable, '-I', '-c', 'import sys; sys.stdin.read()']
        with subprocess.Popen(command, stdin=subprocess.PIPE) as child, mock.patch.object(os, 'kill') as signal:
            created = cli._windows_started(child.pid)
            self.assertGreater(created, 0)
            self.assertEqual(cli._windows_started(child.pid), created)
            self.assertIsNone(child.poll())
            child.stdin.close()
            self.assertEqual(child.wait(timeout=15), 0)
            self.assertIsNone(cli._windows_started(child.pid))
            signal.assert_not_called()
