import ctypes
import importlib
import sys

import pytest


class FakeFunction:
    def __init__(self, result):
        self.result = result
        self.calls = []

    def __call__(self, *args):
        self.calls.append(args)
        return self.result(*args)


class FakeUser32:
    def __init__(self):
        self.SendInput = FakeFunction(lambda count, array, size: count)

    def __getattr__(self, name):
        function = FakeFunction(lambda *args: 0)
        setattr(self, name, function)
        return function


@pytest.fixture
def windows(monkeypatch):
    user32 = FakeUser32()
    monkeypatch.setattr(ctypes, "WinDLL", lambda *a, **k: user32, raising=False)
    monkeypatch.setattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE, raising=False)
    monkeypatch.delitem(sys.modules, "windows", raising=False)
    module = importlib.import_module("windows")
    monkeypatch.setattr(module.time, "sleep", lambda seconds: None)
    yield module
    sys.modules.pop("windows", None)


def sent_keys(windows):
    keys = []
    for count, array, _ in windows.user32.SendInput.calls:
        for event in array[:count]:
            keys.append((event.u.ki.wScan, event.u.ki.dwFlags))
    return keys


def test_press_all_holds_modifiers_around_each_key_then_escapes(windows):
    scancode = windows.KEYEVENTF_SCANCODE
    up = windows.KEYEVENTF_KEYUP
    extended = windows.KEYEVENTF_EXTENDEDKEY

    windows.Driver().press_all(
        [("KeyA", 0x1E), ("KeyS", 0x1F)], dict(windows.Driver.states)["Shift+AltGr"]
    )

    assert sent_keys(windows) == [
        (0x2A, scancode),
        (0x38, scancode | extended),
        (0x1E, scancode),
        (0x1E, scancode | up),
        (0x38, scancode | extended | up),
        (0x2A, scancode | up),
        (0x39, scancode),
        (0x39, scancode | up),
        (0x2A, scancode),
        (0x38, scancode | extended),
        (0x1F, scancode),
        (0x1F, scancode | up),
        (0x38, scancode | extended | up),
        (0x2A, scancode | up),
        (0x39, scancode),
        (0x39, scancode | up),
        (0x01, scancode),
        (0x01, scancode | up),
    ]


def test_close_without_a_process_does_nothing(windows, monkeypatch):
    commands = []
    monkeypatch.setattr(windows.subprocess, "run", lambda *a, **k: commands.append(a))

    windows.Browser("Edge", "msedge.exe", []).close(None)

    assert commands == []
