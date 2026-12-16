import ctypes
import logging
import os
import subprocess
import time
from ctypes import wintypes

import check

logger = logging.getLogger(__name__)

user32 = ctypes.WinDLL("user32", use_last_error=True)

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
VK_MENU = 0x12
SW_RESTORE = 9
KEYEVENTF_EXTENDEDKEY = 0x1
KEYEVENTF_KEYUP = 0x2
KEYEVENTF_SCANCODE = 0x8
MOUSEEVENTF_LEFTDOWN = 0x2
MOUSEEVENTF_LEFTUP = 0x4
KLF_ACTIVATE = 0x1
WM_INPUTLANGCHANGEREQUEST = 0x50


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUTUNION(ctypes.Union):
    _fields_ = (("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT))


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.LoadKeyboardLayoutW.argtypes = [wintypes.LPCWSTR, wintypes.UINT]
user32.LoadKeyboardLayoutW.restype = ctypes.c_void_p
user32.GetForegroundWindow.restype = wintypes.HWND
user32.PostMessageW.argtypes = [
    wintypes.HWND,
    wintypes.UINT,
    wintypes.WPARAM,
    ctypes.c_void_p,
]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
user32.GetKeyboardLayout.argtypes = [wintypes.DWORD]
user32.GetKeyboardLayout.restype = ctypes.c_void_p
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]

# Scan code set 1, as a US 105-key keyboard sends them.
KEYS = [
    ("Backquote", 0x29),
    *[(f"Digit{n}", 0x01 + n) for n in range(1, 10)],
    ("Digit0", 0x0B),
    ("Minus", 0x0C),
    ("Equal", 0x0D),
    *[(f"Key{c}", 0x10 + i) for i, c in enumerate("QWERTYUIOP")],
    ("BracketLeft", 0x1A),
    ("BracketRight", 0x1B),
    ("Backslash", 0x2B),
    *[(f"Key{c}", 0x1E + i) for i, c in enumerate("ASDFGHJKL")],
    ("Semicolon", 0x27),
    ("Quote", 0x28),
    ("IntlBackslash", 0x56),
    *[(f"Key{c}", 0x2C + i) for i, c in enumerate("ZXCVBNM")],
    ("Comma", 0x33),
    ("Period", 0x34),
    ("Slash", 0x35),
]
SHIFT = (0x2A, False)
ALTGR = (0x38, True)
SPACE = (0x39, False)
ESCAPE = (0x01, False)

LAYOUTS = [
    ("Persian (Standard)", "00050429"),
    ("Persian", "00000429"),
    ("Pashto (Afghanistan)", "00000463"),
    ("Urdu", "00000420"),
    ("Arabic (101)", "00000401"),
    ("Greek", "00000408"),
]

SCREENSHOT_SCRIPT = """
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$bounds = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
$image = New-Object System.Drawing.Bitmap $bounds.Width, $bounds.Height
[System.Drawing.Graphics]::FromImage($image).CopyFromScreen(
  $bounds.Location, [System.Drawing.Point]::Empty, $bounds.Size)
$image.Save('PATH')
"""


def send(*inputs):
    array = (INPUT * len(inputs))(*inputs)
    if user32.SendInput(len(inputs), array, ctypes.sizeof(INPUT)) != len(inputs):
        raise ctypes.WinError(ctypes.get_last_error())
    time.sleep(0.01)


def scan(code, extended, up):
    flags = KEYEVENTF_SCANCODE
    if extended:
        flags |= KEYEVENTF_EXTENDEDKEY
    if up:
        flags |= KEYEVENTF_KEYUP
    return INPUT(
        type=INPUT_KEYBOARD, u=_INPUTUNION(ki=KEYBDINPUT(wScan=code, dwFlags=flags))
    )


def window_title(hwnd):
    buffer = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buffer, len(buffer))
    return buffer.value


def page_window():
    found = []

    def visit(hwnd, _):
        if user32.IsWindowVisible(hwnd) and check.PAGE_TITLE in window_title(hwnd):
            found.append(hwnd)
        return True

    user32.EnumWindows(WNDENUMPROC(visit), 0)
    return found[0] if found else None


def tap(key, modifiers=()):
    for modifier in modifiers:
        send(scan(*modifier, up=False))
    send(scan(*key, up=False))
    send(scan(*key, up=True))
    for modifier in reversed(modifiers):
        send(scan(*modifier, up=True))


class Browser:
    def __init__(self, name, exe, args):
        self.name = name
        self.exe = exe
        self.args = args

    def available(self):
        return os.path.exists(self.exe)

    def launch(self, url, profile):
        if self.name == "Firefox":
            check.write_firefox_prefs(profile)
        args = [arg.format(profile=profile) for arg in self.args]
        return subprocess.Popen([self.exe, *args, url])

    def close(self, process):
        if process is None:
            return
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], check=False)
        process.wait(30)


class Driver:
    platform = "Windows"
    keys = KEYS
    states = (
        ("none", ()),
        ("Shift", (SHIFT,)),
        ("AltGr", (ALTGR,)),
        ("Shift+AltGr", (SHIFT, ALTGR)),
    )

    def layouts(self):
        return LAYOUTS

    def browsers(self):
        return [
            Browser(
                "Chrome",
                r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                [
                    "--user-data-dir={profile}",
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--start-maximized",
                    "--disable-features=Translate",
                ],
            ),
            Browser(
                "Firefox",
                r"C:\Program Files\Mozilla Firefox\firefox.exe",
                [
                    "-profile",
                    "{profile}",
                    "-no-remote",
                    "-new-instance",
                    "-wait-for-browser",
                ],
            ),
        ]

    def press_all(self, keys, modifiers):
        for _, code in keys:
            tap((code, False), modifiers)
            tap(SPACE)
        tap(ESCAPE)

    def activate(self, browser, process):
        hwnd = page_window()
        if hwnd is None:
            return
        user32.ShowWindow(hwnd, SW_RESTORE)
        # Windows lets a process take the foreground once it has sent the last input event.
        send(INPUT(type=INPUT_KEYBOARD, u=_INPUTUNION(ki=KEYBDINPUT(wVk=VK_MENU))))
        send(
            INPUT(
                type=INPUT_KEYBOARD,
                u=_INPUTUNION(ki=KEYBDINPUT(wVk=VK_MENU, dwFlags=KEYEVENTF_KEYUP)),
            )
        )
        if not user32.SetForegroundWindow(hwnd):
            logger.info("SetForegroundWindow refused for %s", browser.name)

    def is_foreground(self, browser, process):
        hwnd = page_window()
        return hwnd is not None and user32.GetForegroundWindow() == hwnd

    def foreground(self):
        hwnd = user32.GetForegroundWindow()
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return f"pid {pid.value} {window_title(hwnd)!r}"

    def screenshot(self, path):
        subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                SCREENSHOT_SCRIPT.replace("PATH", path.replace("'", "''")),
            ],
            check=False,
            timeout=60,
        )

    def click_center(self):
        hwnd = page_window()
        if hwnd is None:
            return
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        user32.SetCursorPos(
            (rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2
        )
        for flag in (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP):
            send(INPUT(type=INPUT_MOUSE, u=_INPUTUNION(mi=MOUSEINPUT(dwFlags=flag))))

    def select_layout(self, klid):
        hkl = user32.LoadKeyboardLayoutW(klid, KLF_ACTIVATE)
        hwnd = user32.GetForegroundWindow()
        user32.PostMessageW(hwnd, WM_INPUTLANGCHANGEREQUEST, 0, hkl)
        time.sleep(1)
        active = user32.GetKeyboardLayout(user32.GetWindowThreadProcessId(hwnd, None))
        return f"{active or 0:x}", active == hkl


if __name__ == "__main__":
    check.main(Driver)
