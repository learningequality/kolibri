"""Import the Windows-only kolibri_app modules with pywin32 stubbed out.

Shared by the Windows test modules: a module imported here keeps references to
these stubs, so a second, independent import would leave tests patching stubs
the code no longer uses.
"""

import ctypes
import importlib
import sys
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

wx = sys.modules["wx"]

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
