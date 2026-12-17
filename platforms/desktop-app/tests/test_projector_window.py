import json
import unittest
from unittest.mock import MagicMock
from unittest.mock import patch

from windows_stubs import application
from windows_stubs import wx

import kolibri_app.view as view

ORIGIN = "http://localhost:8080"
PROJECTOR_URL = f"{ORIGIN}/en/coach/?kolibri_window=projector#/lesson/1"


def _app(**attributes):
    app = application.KolibriApp.__new__(application.KolibriApp)
    app.windows = []
    app.projector_window = None
    app.kolibri_origin = ORIGIN
    for name, value in attributes.items():
        setattr(app, name, value)
    return app


def _main_window():
    window = MagicMock()
    window.view = MagicMock(name="main frame")
    return window


class _FakeDisplays:
    """wx.Display over a fixed list of screens; the main window is on `main`."""

    def __init__(self, count, main=0):
        self.Display = MagicMock(side_effect=self._display)
        self.Display.GetCount = MagicMock(return_value=count)
        self.Display.GetFromWindow = MagicMock(return_value=main)

    def _display(self, index):
        display = MagicMock()
        display.GetGeometry.return_value.GetTopLeft.return_value = f"topleft-{index}"
        return display


def _request_new_window(url, kolibri_origin=ORIGIN):
    instance = view.KolibriView.__new__(view.KolibriView)
    instance.app = MagicMock()
    instance.app.kolibri_origin = kolibri_origin
    event = MagicMock()
    event.GetURL.return_value = url
    with patch.object(view.webbrowser, "open") as browser_open:
        instance.OnNewWindow(event)
    return instance.app, browser_open


class TestProjectorRequests(unittest.TestCase):
    def test_a_projector_url_on_kolibri_opens_a_projector_window(self):
        app, browser_open = _request_new_window(PROJECTOR_URL)
        app.open_projector_window.assert_called_once_with(PROJECTOR_URL)
        browser_open.assert_not_called()

    def test_a_projector_url_on_another_server_opens_in_the_browser(self):
        url = "http://192.168.1.5:8080/en/coach/?kolibri_window=projector"
        app, browser_open = _request_new_window(url)
        app.open_projector_window.assert_not_called()
        browser_open.assert_called_once_with(url)

    def test_the_marker_in_the_hash_route_does_not_count(self):
        url = f"{ORIGIN}/en/coach/#/lesson/1?kolibri_window=projector"
        app, browser_open = _request_new_window(url)
        app.open_projector_window.assert_not_called()
        browser_open.assert_called_once_with(url)

    def test_a_kolibri_url_without_the_marker_opens_in_the_browser(self):
        url = f"{ORIGIN}/en/learn/"
        app, browser_open = _request_new_window(url)
        app.open_projector_window.assert_not_called()
        browser_open.assert_called_once_with(url)


class _ProjectorAppTestCase(unittest.TestCase):
    def setUp(self):
        self.main = _main_window()
        self.app = _app(windows=[self.main])
        projector_class = patch.object(application, "ProjectorView")
        self.ProjectorView = projector_class.start()
        self.addCleanup(projector_class.stop)

    def _open_with_displays(self, count, main=0):
        displays = _FakeDisplays(count, main)
        with patch.object(application.wx, "Display", displays.Display):
            self.app.open_projector_window(PROJECTOR_URL)
        return self.ProjectorView.return_value


class TestOpenProjectorWindow(_ProjectorAppTestCase):
    def test_opens_one_projector_window(self):
        projector = self._open_with_displays(2)
        self.ProjectorView.assert_called_once_with(self.app, url=PROJECTOR_URL)
        projector.show.assert_called_once()
        self.assertIs(self.app.projector_window, projector)

    def test_keeps_the_main_window_list_unchanged(self):
        self._open_with_displays(2)
        self.assertEqual(self.app.windows, [self.main])

    def test_a_second_request_reuses_the_open_window(self):
        projector = self._open_with_displays(2)
        next_url = f"{ORIGIN}/en/coach/?kolibri_window=projector#/lesson/2"
        self.app.open_projector_window(next_url)
        self.ProjectorView.assert_called_once()
        projector.load_url.assert_called_once_with(next_url)
        projector.view.Raise.assert_called_once()


class TestProjectorPlacement(_ProjectorAppTestCase):
    def _placed_on(self, projector):
        projector.view.SetPosition.assert_called_once()
        return projector.view.SetPosition.call_args.args[0]

    def test_two_displays_go_fullscreen_on_the_other_display(self):
        projector = self._open_with_displays(2, main=0)
        self.assertEqual(self._placed_on(projector), "topleft-1")
        projector.set_fullscreen.assert_called_once_with(True)

    def test_the_window_moves_before_it_goes_fullscreen(self):
        # Fullscreen applies to the display the window is on when it's called.
        projector = self._open_with_displays(2, main=0)
        order = [
            name
            for name, _args, _kwargs in projector.mock_calls
            if name in ("view.SetPosition", "show", "set_fullscreen")
        ]
        self.assertEqual(order, ["view.SetPosition", "show", "set_fullscreen"])

    def test_three_displays_use_the_lowest_numbered_other_display(self):
        projector = self._open_with_displays(3, main=0)
        self.assertEqual(self._placed_on(projector), "topleft-1")

    def test_the_lowest_numbered_display_when_the_main_window_is_not_on_it(self):
        projector = self._open_with_displays(3, main=1)
        self.assertEqual(self._placed_on(projector), "topleft-0")

    def test_one_display_opens_a_normal_window(self):
        projector = self._open_with_displays(1)
        projector.view.SetPosition.assert_not_called()
        projector.set_fullscreen.assert_not_called()


class TestCloseProjectorWindow(unittest.TestCase):
    def test_closes_the_open_projector_window(self):
        projector = MagicMock()
        app = _app(projector_window=projector)
        app.close_projector_window()
        projector.close.assert_called_once()

    def test_does_nothing_without_a_projector_window(self):
        _app().close_projector_window()

    def test_forgetting_the_projector_window_clears_it(self):
        projector = MagicMock()
        app = _app(projector_window=projector)
        app.forget_projector_window(projector)
        self.assertIsNone(app.projector_window)

    def test_forgetting_another_window_keeps_the_projector_window(self):
        projector = MagicMock()
        app = _app(projector_window=projector)
        app.forget_projector_window(MagicMock())
        self.assertIs(app.projector_window, projector)


def _bare_projector():
    """A ProjectorView with none of the wx construction __init__ does."""
    instance = view.ProjectorView.__new__(view.ProjectorView)
    instance.app = MagicMock()
    instance.view = MagicMock()
    instance._print_pending = False
    return instance


def _message_event(message_type):
    event = MagicMock()
    event.GetString.return_value = json.dumps({"type": message_type})
    return event


class TestProjectorView(unittest.TestCase):
    def setUp(self):
        self.projector = _bare_projector()
        wx.CallAfter.reset_mock()

    def test_the_close_message_closes_the_window(self):
        self.projector.OnScriptMessage(_message_event(view.BRIDGE_MSG_CLOSE))
        wx.CallAfter.assert_called_once_with(self.projector.close)

    def test_other_bridge_messages_still_work(self):
        self.projector.OnScriptMessage(_message_event(view.BRIDGE_MSG_PRINT))
        wx.CallAfter.assert_called_once_with(self.projector.show_print_dialog)

    def test_closing_forgets_the_window_without_saving_or_quitting(self):
        event = MagicMock()
        self.projector.OnClose(event)
        self.projector.app.forget_projector_window.assert_called_once_with(
            self.projector
        )
        self.projector.app.save_state.assert_not_called()
        self.projector.app.shutdown.assert_not_called()
        event.Skip.assert_called_once()

    def test_f11_toggles_fullscreen(self):
        self.projector.view.IsFullScreen.return_value = False
        self.projector.on_toggle_fullscreen(None)
        self.projector.view.ShowFullScreen.assert_called_once_with(True)

        self.projector.view.ShowFullScreen.reset_mock()
        self.projector.view.IsFullScreen.return_value = True
        self.projector.on_toggle_fullscreen(None)
        self.projector.view.ShowFullScreen.assert_called_once_with(False)

    def test_the_close_script_is_fully_substituted(self):
        self.assertIn(view.BRIDGE_NAME, view.CLOSE_SCRIPT)
        self.assertNotIn("__BRIDGE__", view.CLOSE_SCRIPT)
        self.assertNotIn("__TYPE__", view.CLOSE_SCRIPT)


def _construct(window_class):
    """Build a window through its real __init__, with a fresh wx mock per menu."""
    menu_bar = MagicMock()
    webview = MagicMock()
    with (
        patch.object(wx, "Menu", side_effect=lambda: MagicMock()),
        patch.object(wx, "MenuBar", return_value=menu_bar),
        patch.object(view.html2.WebView, "New", return_value=webview),
    ):
        window = window_class(MagicMock(), url=PROJECTOR_URL)
    menus = {c.args[1]: c.args[0] for c in menu_bar.Append.call_args_list}
    scripts = [c.args[0] for c in webview.AddUserScript.call_args_list]
    return window, menus, scripts


def _item_titles(menu):
    return [c.args[1] for c in menu.Append.call_args_list]


class TestProjectorConstruction(unittest.TestCase):
    def test_the_view_menu_has_a_full_screen_item_on_f11(self):
        projector, menus, _scripts = _construct(view.ProjectorView)
        self.assertIn("Full Screen\tF11", _item_titles(menus["View"]))
        bound = [c.args[1] for c in projector.view.Bind.call_args_list]
        self.assertIn(projector.on_toggle_fullscreen, bound)

    def test_the_main_window_has_no_full_screen_item(self):
        _main, menus, _scripts = _construct(view.KolibriView)
        for menu in menus.values():
            self.assertNotIn("Full Screen\tF11", _item_titles(menu))

    def test_the_close_script_is_injected_alongside_the_existing_bridge(self):
        _main, _menus, main_scripts = _construct(view.KolibriView)
        _projector, _menus, projector_scripts = _construct(view.ProjectorView)
        self.assertNotIn(view.CLOSE_SCRIPT, main_scripts)
        self.assertEqual(projector_scripts, [*main_scripts, view.CLOSE_SCRIPT])


class TestMainWindowClose(unittest.TestCase):
    def test_closing_the_main_window_closes_the_projector_window(self):
        main = view.KolibriView.__new__(view.KolibriView)
        main.app = MagicMock()
        main.app.windows = [main]
        main.view = MagicMock()
        main.webview = MagicMock()
        main.OnClose(MagicMock())
        main.app.close_projector_window.assert_called_once()
