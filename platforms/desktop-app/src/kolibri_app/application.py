import atexit
import json
import os
import time
import webbrowser
from urllib.parse import urlencode
from urllib.parse import urlsplit
from urllib.parse import urlunsplit

import wx

from kolibri.utils.conf import KOLIBRI_HOME
from kolibri.utils.conf import OPTIONS
from kolibri_app.constants import APP_NAME
from kolibri_app.constants import APP_USER_SUFFIX
from kolibri_app.constants import WINDOWS
from kolibri_app.logger import logging
from kolibri_app.view import KolibriView
from kolibri_app.view import ProjectorView

if WINDOWS:
    import ctypes

    import win32con
    import win32gui

    from kolibri_app.i18n import kolibri_language
    from kolibri_app.server_manager_windows import WindowsServerManager as ServerManager
    from kolibri_app.windows.taskbar_icon import KolibriTaskBarIcon
    from kolibri_app.windows_registry import get_installer_language
    from kolibri_app.windows_registry import is_webview2_installed
else:
    from kolibri.core.device.utils import app_initialize_url
    from kolibri_app.server_manager_posix import PosixKolibriProcess as ServerManager

STATE_FILE = f"app_state{APP_USER_SUFFIX}.json"

# State keys
URL = "URL"

# Custom Windows message for showing UI
WM_SHOW_KOLIBRI_UI = win32con.WM_USER + 1 if WINDOWS else None
RELAUNCH_REFUSED = 1

INSTANCE_RETRY_SECONDS = 0.5
INSTANCE_REPLY_TIMEOUT_MS = 1000
INSTANCE_EXIT_TIMEOUT = 60


def _show_running_instance_ui():
    hwnd = win32gui.FindWindow(None, f"{APP_NAME}_IPC_Window")
    if not hwnd:
        return False
    reply = ctypes.c_size_t()
    sent = ctypes.windll.user32.SendMessageTimeoutW(
        hwnd,
        WM_SHOW_KOLIBRI_UI,
        0,
        0,
        win32con.SMTO_ABORTIFHUNG,
        INSTANCE_REPLY_TIMEOUT_MS,
        ctypes.byref(reply),
    )
    return bool(sent) and reply.value != RELAUNCH_REFUSED


def _bring_to_front(frame):
    # If window is minimized, make it non-minimized.
    if frame.IsIconized():
        frame.Iconize(False)

    # If the window is hidden, show it. On Windows, closing the main window
    # only hides it.
    if not frame.IsShown():
        frame.Show()

    # Use the "wx.STAY_ON_TOP" to forcefully bring the window to the foreground
    style = frame.GetWindowStyle()
    frame.SetWindowStyle(style | wx.STAY_ON_TOP)
    frame.Raise()
    frame.SetWindowStyle(style)


def _projector_display(main_frame):
    """The lowest-numbered display not showing the main window, or None."""
    count = wx.Display.GetCount()
    if count < 2:
        return None
    main_display = wx.Display.GetFromWindow(main_frame) if main_frame else None
    return next(i for i in range(count) if i != main_display)


def _claim_single_instance(instance_name):
    """Return this instance's checker, or None if another instance is still running."""
    deadline = time.monotonic() + INSTANCE_EXIT_TIMEOUT
    while True:
        checker = wx.SingleInstanceChecker(instance_name)
        if not checker.IsAnotherRunning():
            return checker
        # IsAnotherRunning is fixed when the mutex is opened, and an open handle
        # keeps the mutex alive after the other instance exits.
        del checker
        if not WINDOWS:
            return None
        if _show_running_instance_ui():
            logging.info("Sent show UI message to existing instance")
            return None
        if time.monotonic() > deadline:
            logging.error("The running instance neither showed its UI nor exited")
            return None
        time.sleep(INSTANCE_RETRY_SECONDS)


class KolibriApp(wx.App):
    def __init__(self, tray_only=False):
        self.tray_only = tray_only
        self.closing = False
        self.hidden_window = None  # IPC window for single-instance messaging
        self.server_start_timer = None  # Timer to show "server starting" notifications
        super(KolibriApp, self).__init__()

    def OnInit(self):
        """
        Start your UI and app run loop here.
        """

        self.SetAppName(APP_NAME)

        self._checker = _claim_single_instance(f"{APP_NAME}_{wx.GetUserId()}")
        if self._checker is None:
            return False

        # We are the first/only instance
        if WINDOWS:
            self.task_bar_icon = KolibriTaskBarIcon(self)
            # Create a hidden window to receive messages
            self.create_hidden_window()

        self.windows = []
        self.projector_window = None
        self.kolibri_origin = None
        self.kolibri_url = None

        self.server_manager = ServerManager(self)

        # Only create main window if not in tray-only mode and WebView2 is available
        if not self.tray_only:
            if WINDOWS and not is_webview2_installed():
                logging.info(
                    "WebView2 not available, browser will open when server is ready"
                )
            else:
                self.create_kolibri_window()

        atexit.register(self.cleanup_on_exit)
        self.start_server()

        return True

    def create_hidden_window(self):
        """Create a hidden window to receive IPC messages on Windows."""
        # Create a hidden frame for IPC
        self.hidden_window = wx.Frame(None, -1, f"{APP_NAME}_IPC_Window")
        self.hidden_window.Show(False)

        # Allow lower-privilege processes to send WM_SHOW_KOLIBRI_UI to this window.
        # This is necessary to prevent "Access is denied" errors,
        # when the main process is running with elevated privileges.
        ctypes.windll.user32.ChangeWindowMessageFilterEx(
            self.hidden_window.GetHandle(), WM_SHOW_KOLIBRI_UI, 1, None
        )

        # Replace the window's default message handler with our custom one
        win32gui.SetWindowLong(
            self.hidden_window.GetHandle(), win32con.GWL_WNDPROC, self._ipc_wndproc
        )

    def _ipc_wndproc(self, hwnd, msg, wparam, lparam):
        """Let new instances ask this one to show its UI."""
        if msg == WM_SHOW_KOLIBRI_UI:
            if self.closing:
                return RELAUNCH_REFUSED
            wx.CallAfter(self.on_relaunch)
            return 0
        return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

    def on_relaunch(self):
        """Handle the user launching the app again while it is running."""
        # Relaunching is how the user gets a lost tray icon back.
        self.task_bar_icon.restore_icon()
        self.show_or_create_ui()

    def show_or_create_ui(self):
        """Show existing UI window or create a new one."""
        if self.windows and self.windows[0]:
            # We have an existing window, handle it
            _bring_to_front(self.windows[0].view)
        else:
            # No window exists, create one
            if self.kolibri_url:
                # Server is ready, create window with URL
                self.create_kolibri_window(url=self.kolibri_url)
            else:
                # Server not ready yet, create window with loading screen
                self.create_kolibri_window()

    @property
    def view(self):
        if self.windows:
            return self.windows[0]
        return None

    def start_server(self):
        """Start the server and show notification if on Windows."""
        if WINDOWS:
            # Show "server starting" notification immediately
            self.task_bar_icon.notify_server_starting()

            # Set up a timer to show the notification again if server takes too long
            self.server_start_timer = wx.Timer(self)
            self.Bind(wx.EVT_TIMER, self.on_server_start_timer, self.server_start_timer)
            self.server_start_timer.Start(5000)

        self.server_manager.start()

    def on_server_start_timer(self, event):
        """Called periodically while server is starting."""
        # Only show notification again if server is still not ready
        if WINDOWS and not self.kolibri_url:
            self.task_bar_icon.notify_server_starting()

    def shutdown(self):
        """Shutdown the server."""
        if self.server_start_timer:
            self.server_start_timer.Stop()
            self.server_start_timer = None

        self.server_manager.shutdown()

    def cleanup_on_exit(self):
        """Cleanup function called on app exit."""
        self.shutdown()

    def create_kolibri_window(self, url=None):
        # On Windows, check if WebView2 is available
        if WINDOWS and not is_webview2_installed():
            # WebView2 not available, open in browser instead
            if url:
                webbrowser.open(url)
            elif self.kolibri_url:
                webbrowser.open(self.kolibri_url)
            else:
                logging.warning(
                    "Cannot open UI: WebView2 not available and no URL ready yet"
                )
            return None

        window = KolibriView(self, url=url)

        self.windows.append(window)
        window.show()
        return window

    def open_projector_window(self, url):
        if self.projector_window:
            self.projector_window.load_url(url)
            _bring_to_front(self.projector_window.view)
            return

        # Kept out of self.windows, whose first entry is the main window.
        self.projector_window = ProjectorView(self, url=url)
        main_frame = self.view.view if self.view else None
        display = _projector_display(main_frame)
        if display is not None:
            self.projector_window.view.SetPosition(
                wx.Display(display).GetGeometry().GetTopLeft()
            )
        self.projector_window.show()
        if display is not None:
            self.projector_window.set_fullscreen(True)

    def close_projector_window(self):
        if self.projector_window:
            self.projector_window.close()

    def forget_projector_window(self, window):
        if self.projector_window is window:
            self.projector_window = None

    def should_load_url(self, url):
        if (
            url is not None
            and url.startswith("http")
            and not url.startswith("http://localhost")
        ):
            webbrowser.open(url)
            return False

        return True

    def get_state(self):
        try:
            with open(os.path.join(KOLIBRI_HOME, STATE_FILE), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, PermissionError, ValueError):
            return {}

    def save_state(self, view=None):
        try:
            state = {}
            if view and view.get_url():
                state[URL] = view.get_url()
            with open(
                os.path.join(KOLIBRI_HOME, STATE_FILE), "w", encoding="utf-8"
            ) as f:
                return json.dump(state, f)
        except (OSError, ValueError):
            return {}

    def load_kolibri(self, listen_port, root_url=None):
        self.kolibri_origin = f"http://localhost:{listen_port}"

        if self.server_start_timer:
            self.server_start_timer.Stop()
            self.server_start_timer = None

        # Check for saved URL, which exists when the app was put to sleep last time it ran
        saved_state = self.get_state()
        logging.debug(f"Persisted State: {saved_state}")

        # activate app mode
        next_url = None
        # Match the path only: the Windows service binds a new port on every start.
        saved_url = urlsplit(saved_state.get(URL, ""))
        if saved_url.hostname == "localhost" and saved_url.path:
            next_url = urlunsplit(
                ("", "", saved_url.path, saved_url.query, saved_url.fragment)
            )
        elif WINDOWS:
            language = kolibri_language(
                OPTIONS["Deployment"]["LANGUAGES"], get_installer_language()
            )
            if language:
                next_url = f"/{language}/"

        if root_url:
            # On Windows, root_url is provided by the server process, and
            # always carries an auth_token query parameter
            final_url = (
                f"{root_url}&{urlencode({'next': next_url})}" if next_url else root_url
            )
        else:
            # On other platforms, we construct the URL ourselves
            final_url = self.kolibri_origin + app_initialize_url(
                auth_token=self.server_manager.auth_token, next_url=next_url
            )
        self.kolibri_url = final_url
        logging.info(f"Loading Kolibri at: {self.kolibri_origin}")

        # Show notification that server is ready
        if WINDOWS:
            self.task_bar_icon.notify_server_ready(final_url)

        # Handle UI loading based on WebView2 availability
        if self.view:
            # We have a WebView window, load URL in it
            wx.CallAfter(self.view.load_url, final_url)
        elif not self.tray_only:
            # Not in tray-only mode but no view (likely WebView2 unavailable), open in browser
            if WINDOWS and not is_webview2_installed():
                logging.info("WebView2 not available, opening in browser")
                webbrowser.open(final_url)
            else:
                logging.info("No main window available to load URL")
        else:
            logging.info("Running in tray-only mode, URL ready for when UI is opened")

    def notify_server_failed(self):
        """Called when server fails to start."""
        if self.server_start_timer:
            self.server_start_timer.Stop()
            self.server_start_timer = None

        # Show failure notification
        if WINDOWS:
            self.task_bar_icon.notify_server_failed()
