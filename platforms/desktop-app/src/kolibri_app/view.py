import base64
import ctypes
import ctypes.util
import json
import os
import subprocess
import uuid
import webbrowser
from importlib.resources import files

import wx
from wx import html2

from kolibri.utils.conf import LOG_ROOT
from kolibri_app.about_dialog import AboutDialog
from kolibri_app.constants import APP_NAME
from kolibri_app.constants import LINUX
from kolibri_app.constants import MAC
from kolibri_app.constants import TRAY_ICON_ICO
from kolibri_app.constants import WINDOWS
from kolibri_app.i18n import _
from kolibri_app.i18n import language
from kolibri_app.logger import logging

if WINDOWS:
    from kolibri_app import webview2_native

LOADER_PAGE = "loading.html"

# JS->Python bridge for the capabilities the hosted webview doesn't provide
# itself; see _setup_bridge. Messages are JSON objects keyed on "type".
BRIDGE_NAME = "kolibriBridge"
BRIDGE_MSG_PRINT = "print"
BRIDGE_MSG_DOWNLOAD = "download"
BRIDGE_MSG_LOCATION = "location"


def _bridge_script(source, message_type):
    # Plain replace: % and str.format both collide with JS braces.
    return source.replace("__BRIDGE__", BRIDGE_NAME).replace("__TYPE__", message_type)


# JS-initiated window.print() is a no-op in WebView2 hosted via wxPython's html2
# backend; intercept it and route to ICoreWebView2_16::ShowPrintUI via
# webview2_native.
PRINT_SCRIPT = _bridge_script(
    """
window.print = function () {
  window.__BRIDGE__.postMessage(JSON.stringify({ type: '__TYPE__' }));
};
""",
    BRIDGE_MSG_PRINT,
)

# The WebKit backends ignore an anchor's `download` attribute: the click navigates
# the webview to the file, or is dropped entirely for data: URLs. scripts/download.js
# fetches in the page — where the session cookie lives — and hands the bytes to Python.
DOWNLOAD_SCRIPT = _bridge_script(
    (files("kolibri_app") / "scripts" / "download.js").read_text(encoding="utf-8"),
    BRIDGE_MSG_DOWNLOAD,
)

# wx raises no event for same-document navigations.
LOCATION_SCRIPT = _bridge_script(
    (files("kolibri_app") / "scripts" / "location.js").read_text(encoding="utf-8"),
    BRIDGE_MSG_LOCATION,
)

_RESTORE_SOURCE = (files("kolibri_app") / "scripts" / "restore.js").read_text(
    encoding="utf-8"
)


def restore_script(origin, location):
    return (
        _RESTORE_SOURCE.replace("__ORIGIN__", json.dumps(origin))
        .replace("__TOKEN__", json.dumps(uuid.uuid4().hex))
        .replace("__LOCATION__", json.dumps(location))
    )


ZOOM_LEVELS = [
    html2.WEBVIEW_ZOOM_TINY,
    html2.WEBVIEW_ZOOM_SMALL,
    html2.WEBVIEW_ZOOM_MEDIUM,
    html2.WEBVIEW_ZOOM_LARGE,
    html2.WEBVIEW_ZOOM_LARGEST,
]


def _kolibri_home_readable():
    path = os.environ.get("KOLIBRI_HOME")
    return bool(path) and os.access(path, os.R_OK)


def get_loader_html():
    """
    Finds the correct localized loading.html file and returns its content.
    """
    lang_id = language
    asset_files = files("kolibri_app") / "assets"
    loader_page = asset_files / lang_id / LOADER_PAGE
    if not loader_page.is_file():
        lang_id = lang_id.split("-")[0]
        loader_page = asset_files / lang_id / LOADER_PAGE
    if not loader_page.is_file():
        # if we can't find anything in the given language, default to the English loading page.
        loader_page = asset_files / "en" / LOADER_PAGE
    with loader_page.open("r", encoding="utf-8") as f:
        return f.read()


def _download_filename(filename):
    """
    Reduce a page-supplied download name to a bare filename: it must not be able to
    steer the write out of the directory the user picks.
    """
    name = os.path.basename((filename or "").replace("\\", "/").strip())
    return "download" if name in ("", ".", "..") else name


def _default_download_dir():
    # wx resolves this per-platform (XDG user-dirs, the Windows known folder), so a
    # localized install doesn't fall back to $HOME for want of a literal "Downloads".
    return wx.StandardPaths.Get().GetUserDir(wx.StandardPaths.Dir_Downloads)


def _open_in_file_manager(path):
    if WINDOWS:
        os.startfile(path)
    elif MAC:
        subprocess.call(["open", path])
    elif LINUX:
        subprocess.call(["xdg-open", path])


def _open_devtools_mac(native_ptr):
    libobjc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
    libobjc.sel_registerName.restype = ctypes.c_void_p
    libobjc.sel_registerName.argtypes = [ctypes.c_char_p]

    def msg(receiver, selector, restype=ctypes.c_void_p, argtypes=(), args=()):
        libobjc.objc_msgSend.restype = restype
        libobjc.objc_msgSend.argtypes = [ctypes.c_void_p, ctypes.c_void_p, *argtypes]
        sel = libobjc.sel_registerName(selector)
        return libobjc.objc_msgSend(ctypes.c_void_p(receiver), sel, *args)

    ptr = int(native_ptr)
    # preferences lives on WKWebViewConfiguration, not WKWebView itself.
    config = msg(ptr, b"configuration")
    prefs = msg(config, b"preferences") if config else None
    if prefs:
        # Enable developer extras — required for _inspector/show to have any effect.
        msg(prefs, b"_setDeveloperExtrasEnabled:", None, (ctypes.c_bool,), (True,))

    inspector = msg(ptr, b"_inspector")
    if inspector:
        msg(inspector, b"show", None)


def _open_devtools_linux(native_ptr):
    lib_name = ctypes.util.find_library("webkit2gtk-4.1") or ctypes.util.find_library(
        "webkit2gtk-4.0"
    )
    if not lib_name:
        logging.warning("Could not find WebKitGTK library; devtools unavailable")
        return
    webkit = ctypes.cdll.LoadLibrary(lib_name)
    webkit.webkit_web_view_get_settings.restype = ctypes.c_void_p
    webkit.webkit_web_view_get_settings.argtypes = [ctypes.c_void_p]
    webkit.webkit_settings_set_enable_developer_extras.restype = None
    webkit.webkit_settings_set_enable_developer_extras.argtypes = [
        ctypes.c_void_p,
        ctypes.c_bool,
    ]
    webkit.webkit_web_view_get_inspector.restype = ctypes.c_void_p
    webkit.webkit_web_view_get_inspector.argtypes = [ctypes.c_void_p]
    webkit.webkit_web_inspector_show.restype = None
    webkit.webkit_web_inspector_show.argtypes = [ctypes.c_void_p]
    native = ctypes.c_void_p(int(native_ptr))
    settings = webkit.webkit_web_view_get_settings(native)
    if settings:
        webkit.webkit_settings_set_enable_developer_extras(
            ctypes.c_void_p(settings), True
        )
    inspector = webkit.webkit_web_view_get_inspector(native)
    if inspector:
        webkit.webkit_web_inspector_show(ctypes.c_void_p(inspector))


class KolibriView(object):
    def __init__(self, app, url=None, size=(1024, 768)):
        self.app = app

        self.is_showing_loader = False

        self.view = wx.Frame(None, -1, APP_NAME, size=size)
        self.view.SetMinSize((350, 400))

        # Set the window icon
        if WINDOWS:
            try:
                icon_path = files("kolibri_app") / TRAY_ICON_ICO
                self.view.SetIcon(wx.Icon(str(icon_path), wx.BITMAP_TYPE_ICO))
            except (FileNotFoundError, wx.wxAssertionError, OSError) as e:
                logging.warning(f"Failed to set window icon: {e}")

        if WINDOWS:
            backend = html2.WebViewBackendEdge
        else:
            backend = html2.WebViewBackendDefault

        self.webview = html2.WebView.New(self.view, backend=backend)
        self.webview.Bind(html2.EVT_WEBVIEW_NAVIGATING, self.OnBeforeLoad)
        self.webview.Bind(html2.EVT_WEBVIEW_LOADED, self.OnLoadComplete)
        self.webview.Bind(html2.EVT_WEBVIEW_TITLE_CHANGED, self.OnTitleChanged)
        # wx 3.3 backends open a child WebView for target="_blank" and
        # window.open() unless the handler vetoes this event.
        self.webview.Bind(html2.EVT_WEBVIEW_NEWWINDOW, self.OnNewWindow)

        self._print_pending = False

        self._setup_bridge()

        if url is None:
            # If no URL is provided, show the loading screen directly.
            self.webview.SetPage(get_loader_html(), "")
            self.is_showing_loader = True
        else:
            # Otherwise, load the given URL.
            self._add_restore_script()
            self.webview.LoadURL(url)

        self.view.Bind(wx.EVT_CLOSE, self.OnClose)

        menu_bar = wx.MenuBar()

        primary_menu = wx.Menu()
        self.add_menu_item(
            primary_menu,
            _("Open Kolibri in Browser"),
            handler=self.on_open_in_browser,
        )
        kolibri_home_readable = _kolibri_home_readable()
        open_home_item = self.add_menu_item(
            primary_menu,
            _("Open Kolibri Home Folder"),
            handler=self.on_open_kolibri_home,
        )
        open_home_item.Enable(kolibri_home_readable)

        if MAC:
            self.add_menu_item(
                primary_menu,
                _("About Kolibri…"),
                handler=self.on_about,
                item_id=wx.ID_ABOUT,
            )

            # Items in a menu named with the app name appear in the macOS
            # Application menu, before wx-provided Services / Hide / Quit.
            menu_bar.Append(primary_menu, APP_NAME)

            edit_menu = wx.Menu()
            self.add_menu_item(edit_menu, _("Cut\tCtrl+X"), item_id=wx.ID_CUT)
            self.add_menu_item(edit_menu, _("Copy\tCtrl+C"), item_id=wx.ID_COPY)
            self.add_menu_item(edit_menu, _("Paste\tCtrl+V"), item_id=wx.ID_PASTE)
            self.add_menu_item(
                edit_menu, _("Select All\tCtrl+A"), item_id=wx.ID_SELECTALL
            )
            menu_bar.Append(edit_menu, _("Edit"))
        else:
            menu_bar.Append(primary_menu, _("File"))

        view_menu = wx.Menu()
        self.add_menu_item(
            view_menu, _("Reload"), handler=self.on_reload, item_id=wx.ID_REFRESH
        )
        self.add_menu_item(
            view_menu,
            _("Actual Size\tCtrl+0"),
            handler=self.on_actual_size,
            item_id=wx.ID_ZOOM_100,
        )
        self.add_menu_item(
            view_menu,
            _("Zoom In\tCtrl++"),
            handler=self.on_zoom_in,
            item_id=wx.ID_ZOOM_IN,
        )
        self.add_menu_item(
            view_menu,
            _("Zoom Out\tCtrl+-"),
            handler=self.on_zoom_out,
            item_id=wx.ID_ZOOM_OUT,
        )
        menu_bar.Append(view_menu, _("View"))

        help_menu = wx.Menu()
        self.add_menu_item(
            help_menu,
            _("Documentation"),
            handler=self.on_documentation,
            item_id=wx.ID_HELP,
        )
        self.add_menu_item(
            help_menu,
            _("Community Forums"),
            handler=self.on_forums,
            item_id=wx.ID_HELP_SEARCH,
        )
        troubleshooting_menu = wx.Menu()
        show_logs_item = self.add_menu_item(
            troubleshooting_menu, _("Show Logs"), handler=self.on_show_logs
        )
        show_logs_item.Enable(kolibri_home_readable)
        self.add_menu_item(
            troubleshooting_menu,
            _("Open Developer Tools"),
            handler=self.on_open_devtools,
        )
        help_menu.AppendSubMenu(troubleshooting_menu, _("Troubleshooting"))
        if not MAC:
            self.add_menu_item(
                help_menu,
                _("About Kolibri…"),
                handler=self.on_about,
            )
        menu_bar.Append(help_menu, _("Help"))

        self.view.SetMenuBar(menu_bar)

    def _setup_bridge(self):
        if not self.webview.AddScriptMessageHandler(BRIDGE_NAME):
            logging.warning(f"Failed to register {BRIDGE_NAME} script handler")
            return
        self.webview.Bind(
            html2.EVT_WEBVIEW_SCRIPT_MESSAGE_RECEIVED,
            self.OnScriptMessage,
        )
        # Each backend is missing exactly one of the two: WebView2 has downloads
        # but not window.print(), the WebKit backends the other way around.
        self.webview.AddUserScript(
            PRINT_SCRIPT if WINDOWS else DOWNLOAD_SCRIPT,
            injectionTime=html2.WEBVIEW_INJECT_AT_DOCUMENT_START,
        )
        self.webview.AddUserScript(
            LOCATION_SCRIPT,
            injectionTime=html2.WEBVIEW_INJECT_AT_DOCUMENT_START,
        )

    def _add_restore_script(self):
        origin = self.app.last_page.origin
        location = self.app.last_page.location
        if origin and location:
            self.webview.AddUserScript(
                restore_script(origin, location),
                injectionTime=html2.WEBVIEW_INJECT_AT_DOCUMENT_START,
            )

    def add_menu_item(self, menu, title, handler=None, item_id=None):
        item_id = item_id or wx.NewId()
        item = menu.Append(item_id, title)
        if handler:
            self.view.Bind(wx.EVT_MENU, handler, item)
        return item

    def show(self):
        self.view.Show()

    def close(self):
        self.view.Close()

    def set_fullscreen(self, enable=True):
        self.view.ShowFullScreen(enable)

    def load_url(self, url):
        self._add_restore_script()
        wx.CallAfter(self.webview.LoadURL, url)

    def zoom(self, zoom_in):
        index_change = 1 if zoom_in else -1
        current_zoom = self.webview.GetZoom()
        current_index = ZOOM_LEVELS.index(current_zoom)
        new_index = current_index + index_change
        if new_index < 0 or new_index >= len(ZOOM_LEVELS):
            return
        self.webview.SetZoom(ZOOM_LEVELS[new_index])

    def get_url(self):
        return self.webview.GetCurrentURL()

    def clear_history(self):
        self.webview.ClearHistory()

    def OnClose(self, event):
        if WINDOWS:
            # On Windows, just hide the window.
            self.view.Hide()
        else:
            self.shutdown()
            event.Skip()

    def OnBeforeLoad(self, event):
        # wxWidgets 3.3's Edge backend raises this event for sub-frames, which
        # 3.2's did not; the WebKit backend always has.
        if WINDOWS and not event.IsTargetMainFrame():
            return
        if not self.app.should_load_url(event.URL):
            event.Veto()

    def OnNewWindow(self, event):
        event.Veto()
        url = event.GetURL()
        if url.startswith("http"):
            webbrowser.open(url)

    def OnScriptMessage(self, event):
        raw = event.GetString()
        try:
            message = json.loads(raw)
            message_type = message["type"]
        except (ValueError, TypeError, KeyError):
            logging.warning(f"Unparseable {BRIDGE_NAME} message: {raw!r}")
            return
        if message_type == BRIDGE_MSG_PRINT:
            logging.info("Print requested")
            # Defer so we leave the WebView2 message callback before re-entering
            # the COM object. Coalesce rapid-fire calls (e.g. JS in a loop) so
            # we only enqueue one dialog.
            if self._print_pending:
                return
            self._print_pending = True
            wx.CallAfter(self.show_print_dialog)
        elif message_type == BRIDGE_MSG_DOWNLOAD:
            wx.CallAfter(
                self.save_download, message.get("filename"), message.get("data")
            )
        elif message_type == BRIDGE_MSG_LOCATION:
            self.app.last_page.save(message.get("url"))
        else:
            logging.warning(f"Unhandled {BRIDGE_NAME} message: {message_type!r}")

    def save_download(self, filename, data):
        try:
            content = base64.b64decode(data or "", validate=True)
        except (TypeError, ValueError):
            logging.warning(f"Discarding undecodable download: {filename!r}")
            return
        with wx.FileDialog(
            self.view,
            _("Save file"),
            defaultDir=_default_download_dir(),
            defaultFile=_download_filename(filename),
            style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT,
        ) as dialog:
            if dialog.ShowModal() == wx.ID_CANCEL:
                return
            path = dialog.GetPath()
        try:
            with open(path, "wb") as f:
                f.write(content)
        except OSError as e:
            logging.warning(f"Failed to save download to {path}: {e}")

    def show_print_dialog(self):
        self._print_pending = False
        if WINDOWS:
            logging.info("Opening the WebView2 print UI")
            try:
                webview2_native.show_print_ui(
                    self.webview.GetNativeBackend(),
                    webview2_native.PRINT_DIALOG_KIND_BROWSER,
                )
            except OSError as e:
                logging.warning(f"Native ShowPrintUI failed: {e}")
        else:
            self.webview.Print()

    def OnLoadComplete(self, event):
        # Make sure that any attempts to use back functionality don't take us back to the loading screen
        # For more info, see: https://stackoverflow.com/questions/8103532/how-to-clear-webview-history-in-android
        if self.is_showing_loader:
            self.clear_history()
            self.is_showing_loader = False

        self.app.last_page.save(event.GetURL())

    def OnTitleChanged(self, event):
        self.view.SetTitle(event.GetString())

    def on_documentation(self, event):
        webbrowser.open("https://kolibri.readthedocs.io/en/latest/")

    def on_forums(self, event):
        webbrowser.open("https://community.learningequality.org/")

    def on_about(self, event):
        dlg = AboutDialog(self.view)
        dlg.ShowModal()
        dlg.Destroy()

    def on_open_in_browser(self, event):
        url = self.get_url()
        # The loading screen is about:blank, which no browser is registered for.
        if not url.startswith("http"):
            url = self.app.kolibri_url
        if url:
            webbrowser.open(url)

    def on_open_kolibri_home(self, event):
        _open_in_file_manager(os.environ["KOLIBRI_HOME"])

    def on_show_logs(self, event):
        _open_in_file_manager(LOG_ROOT)

    def on_open_devtools(self, event):
        if WINDOWS:
            opener = webview2_native.open_devtools_window
        elif MAC:
            opener = _open_devtools_mac
        elif LINUX:
            opener = _open_devtools_linux
        else:
            return
        try:
            opener(self.webview.GetNativeBackend())
        except Exception as e:
            logging.warning(f"DevTools open failed: {e}")

    def on_reload(self, event):
        self.webview.Reload()

    def on_actual_size(self, event):
        self.webview.SetZoom(html2.WEBVIEW_ZOOM_MEDIUM)

    def on_zoom_in(self, event):
        self.zoom(True)

    def on_zoom_out(self, event):
        self.zoom(False)

    def shutdown(self):
        if self in self.app.windows:
            self.app.windows.remove(self)
        if not self.app.windows:
            # No more open windows, run shutdown
            wx.CallAfter(self.app.shutdown)
