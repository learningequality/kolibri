"""Import the Windows-only kolibri_app modules with pywin32 stubbed out.

Shared by the Windows test modules: a module imported here keeps references to
these stubs, so a second, independent import would leave tests patching stubs
the code no longer uses.
"""

import ctypes
import importlib
import sys
from contextlib import contextmanager
from unittest.mock import MagicMock
from unittest.mock import patch

import kolibri_app.constants

# Load the view before WINDOWS is patched to True, or importing it pulls in
# Windows-only modules that fail on other platforms.
import kolibri_app.view  # noqa: F401


class Win32Error(Exception):
    def __init__(self, winerror):
        super().__init__(winerror)
        self.winerror = winerror


class _App:
    """Stands in for wx.App, which must be a real class to subclass."""

    def SetAppName(self, name):
        pass


class _ServiceFramework:
    """Stands in for ServiceFramework, which must be a real class to subclass."""

    def __init__(self, args):
        pass

    def ReportServiceStatus(self, status, waitHint=5000):
        pass


pywintypes = MagicMock()
pywintypes.error = Win32Error
win32service = MagicMock()
win32serviceutil = MagicMock()
win32serviceutil.ServiceFramework = _ServiceFramework

_windows_modules = {
    "pywintypes": pywintypes,
    "servicemanager": MagicMock(),
    "win32service": win32service,
    "win32serviceutil": win32serviceutil,
    "win32gui": MagicMock(),
    "ntsecuritycon": MagicMock(),
    "win32api": MagicMock(),
    "win32con": MagicMock(),
    "win32file": MagicMock(),
    "win32job": MagicMock(),
    "win32net": MagicMock(),
    "win32pipe": MagicMock(),
    "win32security": MagicMock(),
    "winerror": MagicMock(),
    "kolibri_app.windows_registry": MagicMock(),
}

_stubbed_imports = (
    "kolibri_app.server_manager_windows",
    "kolibri_app.windows.taskbar_icon",
    "kolibri_app.windows_utils",
    "kolibri_app.windows.stop_window",
    "kolibri_app.application",
)

wx = sys.modules["wx"]

_imported_before = {name: sys.modules.pop(name, None) for name in _stubbed_imports}
sys.modules.update(_windows_modules)
try:
    with (
        patch.object(ctypes, "windll", MagicMock(), create=True),
        patch.object(kolibri_app.constants, "WINDOWS", True),
        patch.object(wx, "App", _App),
    ):
        server_process_windows = importlib.import_module(
            "kolibri_app.server_process_windows"
        )
        server_manager_windows = importlib.import_module(
            "kolibri_app.server_manager_windows"
        )
        taskbar_icon = importlib.import_module("kolibri_app.windows.taskbar_icon")
        windows_utils = importlib.import_module("kolibri_app.windows_utils")
        service = importlib.import_module("kolibri_app.windows.service")
        application = importlib.import_module("kolibri_app.application")
finally:
    for _name in _windows_modules:
        del sys.modules[_name]
    for _name, _module in _imported_before.items():
        _parent_name, _, _child = _name.rpartition(".")
        _parent = sys.modules[_parent_name]
        if _module is None:
            sys.modules.pop(_name, None)
            if hasattr(_parent, _child):
                delattr(_parent, _child)
        else:
            sys.modules[_name] = _module
            setattr(_parent, _child, _module)


def single_instance_checker(another_running):
    checker = MagicMock()
    checker.IsAnotherRunning.return_value = another_running
    return checker


@contextmanager
def starting_app(app, checkers):
    with (
        patch.object(wx, "SingleInstanceChecker", side_effect=checkers),
        patch.object(application, "KolibriTaskBarIcon", create=True) as tray,
        patch.object(application, "WINDOWS", True),
        patch.object(application, "ServerManager"),
        patch.object(application.atexit, "register"),
        patch.object(app, "create_hidden_window", create=True),
        patch.object(app, "start_server"),
    ):
        yield tray
