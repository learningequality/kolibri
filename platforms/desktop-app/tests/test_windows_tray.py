import ctypes
import os
import time
import unittest
from unittest.mock import call
from unittest.mock import MagicMock
from unittest.mock import patch

from windows_stubs import application
from windows_stubs import taskbar_icon
from windows_stubs import wx
from wx import html2

from kolibri_app.webview_location import LastPage

KOLIBRI_URL = "http://localhost:8080/app/api/initialize/token"
TASKBAR_CREATED = 0xC123


class _FakeShell:
    """The notification area: icons keyed by (hWnd, uID)."""

    def __init__(self):
        self.icons = set()

    def __call__(self, message, nid_ref):
        nid = nid_ref._obj
        key = (nid.hWnd, nid.uID)
        if message == taskbar_icon.NIM_ADD:
            if key in self.icons:
                return False
            self.icons.add(key)
            return True
        if message == taskbar_icon.NIM_MODIFY:
            return key in self.icons
        if message == taskbar_icon.NIM_DELETE:
            self.icons.discard(key)
            return True
        return False


def _tray(app=None):
    tray = object.__new__(taskbar_icon.KolibriTaskBarIcon)
    tray.app = app or MagicMock()
    tray.frame = MagicMock()
    tray.hwnd = 1234
    tray._added = False
    tray._tray_hicon = None
    tray._balloon_hicon = None
    tray._old_wndproc = None
    tray._taskbar_created_msg = TASKBAR_CREATED
    return tray


class _ShellTestCase(unittest.TestCase):
    def setUp(self):
        self.shell = _FakeShell()
        patcher = patch.object(taskbar_icon, "_shell_notify_icon", self.shell)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.tray = _tray()
        self.tray._add_icon()

    def _shell_drops_the_icon(self):
        self.shell.icons.clear()

    def _icon_shown(self):
        return (self.tray.hwnd, taskbar_icon.TRAY_ICON_ID) in self.shell.icons


class TestTrayIconRecovery(_ShellTestCase):
    def test_adds_the_icon_back_when_explorer_restarts(self):
        self._shell_drops_the_icon()
        self.tray._wndproc(self.tray.hwnd, TASKBAR_CREATED, 0, 0)
        self.assertTrue(self._icon_shown())

    def test_adds_the_icon_back_before_showing_a_notification(self):
        self._shell_drops_the_icon()
        with patch.object(wx, "CallAfter") as call_after:
            self.tray.show_notification("Kolibri is ready", "Kolibri is running")
        self.assertTrue(self._icon_shown())
        call_after.assert_not_called()

    def test_restoring_a_shown_icon_keeps_it(self):
        self.tray.restore_icon()
        self.assertTrue(self._icon_shown())


class TestCloseStoppingTheLocalServer(_ShellTestCase):
    def test_nothing_is_on_screen_while_the_server_stops(self):
        window = MagicMock()
        self.tray.app.windows = [window]
        self.tray.app.view = window
        self.tray.app.server_manager.uses_service = False
        on_screen = []

        def stop_server():
            on_screen.append(self._icon_shown())
            on_screen.append(not window.view.Hide.called)

        self.tray.app.shutdown.side_effect = stop_server
        with patch.object(wx, "CallAfter"):
            self.tray.on_close(None)

        self.assertEqual(on_screen, [False, False])


def _app(**attributes):
    app = application.KolibriApp.__new__(application.KolibriApp)
    app.windows = []
    app.kolibri_url = None
    app.tray_only = True
    app.last_page = LastPage(os.devnull)
    for name, value in attributes.items():
        setattr(app, name, value)
    return app


class TestRelaunch(_ShellTestCase):
    def test_relaunching_brings_back_a_lost_tray_icon(self):
        app = _app(task_bar_icon=self.tray, kolibri_url=KOLIBRI_URL)
        self._shell_drops_the_icon()
        with patch.object(app, "create_kolibri_window"):
            app.on_relaunch()
        self.assertTrue(self._icon_shown())

    def test_relaunching_opens_the_kolibri_window(self):
        app = _app(task_bar_icon=self.tray, kolibri_url=KOLIBRI_URL)
        html2.WebView.New.reset_mock()
        app.on_relaunch()
        self.assertEqual(app.view.webview.LoadURL.call_args_list, [call(KOLIBRI_URL)])


def _checker(another_running):
    checker = MagicMock()
    checker.IsAnotherRunning.return_value = another_running
    return checker


class _FakeInstanceWindow:
    """The running instance's IPC window, answering sent messages with `replies`.

    None stands for a reply that times out.
    """

    def __init__(self, *replies):
        self.replies = list(replies)
        self.messages = []
        self.windll = MagicMock()
        self.windll.user32.SendMessageTimeoutW.side_effect = self._send

    def _send(self, hwnd, msg, wparam, lparam, flags, timeout, result_ref):
        self.messages.append((hwnd, msg))
        reply = self.replies.pop(0)
        if reply is None:
            return 0
        result_ref._obj.value = reply
        return 1


class TestSecondInstance(unittest.TestCase):
    def _launch(self, checkers, find_window, instance_window):
        app = _app()
        with (
            patch.object(wx, "SingleInstanceChecker", side_effect=checkers),
            patch.object(application, "KolibriTaskBarIcon", create=True) as tray,
            patch.object(application, "WINDOWS", True),
            patch.object(application.win32gui, "FindWindow", side_effect=find_window),
            patch.object(ctypes, "windll", instance_window.windll, create=True),
            patch.object(application, "ServerManager"),
            patch.object(application.atexit, "register"),
            patch.object(app, "create_hidden_window", create=True),
            patch.object(app, "start_server"),
            patch.object(time, "sleep"),
        ):
            started = app.OnInit()
        self.tray_created = tray.called
        return started

    def test_does_not_create_a_tray_icon(self):
        started = self._launch([_checker(True)], [42], _FakeInstanceWindow(0))
        self.assertFalse(started)
        self.assertFalse(self.tray_created)

    def test_asks_an_instance_that_is_still_starting_to_show_the_ui(self):
        instance_window = _FakeInstanceWindow(0)
        self._launch([_checker(True)] * 2, [0, 42], instance_window)
        self.assertEqual(
            instance_window.messages, [(42, application.WM_SHOW_KOLIBRI_UI)]
        )

    def test_starts_once_a_closing_instance_has_exited(self):
        closing_instance = _FakeInstanceWindow(None, application.RELAUNCH_REFUSED)
        started = self._launch(
            [_checker(True), _checker(True), _checker(False)],
            [42, 42],
            closing_instance,
        )
        self.assertTrue(started)
        self.assertTrue(self.tray_created)


class TestRelaunchWhileClosing(_ShellTestCase):
    def test_refuses_to_show_the_ui_once_closing(self):
        app = _app(task_bar_icon=self.tray, server_manager=MagicMock())
        app.server_manager.uses_service = False
        self.tray.app = app
        with (
            patch.object(app, "shutdown"),
            patch.object(app, "ExitMainLoop", create=True),
            patch.object(wx, "CallAfter") as call_after,
        ):
            self.tray.on_close(None)
            reply = app._ipc_wndproc(0, application.WM_SHOW_KOLIBRI_UI, 0, 0)
        self.assertEqual(reply, application.RELAUNCH_REFUSED)
        self.assertNotIn(
            app.on_relaunch, [c.args[0] for c in call_after.call_args_list]
        )


class TestCloseWithAWindowOpen(_ShellTestCase):
    def test_exits_the_main_loop(self):
        app = _app(
            windows=[MagicMock()],
            task_bar_icon=self.tray,
            server_manager=MagicMock(uses_service=True),
        )
        self.tray.app = app
        with (
            patch.object(app, "ExitMainLoop", create=True) as exit_main_loop,
            patch.object(wx, "CallAfter"),
        ):
            self.tray.on_close(None)
        exit_main_loop.assert_called_once_with()


class TestOpenFromTray(unittest.TestCase):
    def test_the_window_opened_from_the_tray_loads_kolibri(self):
        app = _app(kolibri_url=KOLIBRI_URL)
        html2.WebView.New.reset_mock()
        with patch.object(taskbar_icon, "is_webview2_installed", return_value=True):
            _tray(app).on_open_ui(None)
        self.assertEqual(app.view.webview.LoadURL.call_args_list, [call(KOLIBRI_URL)])
