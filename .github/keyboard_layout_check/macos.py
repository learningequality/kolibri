import logging
import os
import subprocess
import tempfile

import check

logger = logging.getLogger(__name__)

HERE = os.path.dirname(os.path.abspath(__file__))
TIMEOUT = 60


def run(command, **kwargs):
    return subprocess.run(command, timeout=TIMEOUT, **kwargs)


# Virtual key codes from Carbon's HIToolbox/Events.h (kVK_ANSI_*, kVK_ISO_Section).
KEYS = [
    ("Backquote", 50),
    ("Digit1", 18),
    ("Digit2", 19),
    ("Digit3", 20),
    ("Digit4", 21),
    ("Digit5", 23),
    ("Digit6", 22),
    ("Digit7", 26),
    ("Digit8", 28),
    ("Digit9", 25),
    ("Digit0", 29),
    ("Minus", 27),
    ("Equal", 24),
    ("KeyQ", 12),
    ("KeyW", 13),
    ("KeyE", 14),
    ("KeyR", 15),
    ("KeyT", 17),
    ("KeyY", 16),
    ("KeyU", 32),
    ("KeyI", 34),
    ("KeyO", 31),
    ("KeyP", 35),
    ("BracketLeft", 33),
    ("BracketRight", 30),
    ("Backslash", 42),
    ("KeyA", 0),
    ("KeyS", 1),
    ("KeyD", 2),
    ("KeyF", 3),
    ("KeyG", 5),
    ("KeyH", 4),
    ("KeyJ", 38),
    ("KeyK", 40),
    ("KeyL", 37),
    ("Semicolon", 41),
    ("Quote", 39),
    ("IntlBackslash", 10),
    ("KeyZ", 6),
    ("KeyX", 7),
    ("KeyC", 8),
    ("KeyV", 9),
    ("KeyB", 11),
    ("KeyN", 45),
    ("KeyM", 46),
    ("Comma", 43),
    ("Period", 47),
    ("Slash", 44),
]

LAYOUT_NAMES = ("persian", "dari", "pashto", "urdu", "arabic", "greek")
EXCLUDED_LAYOUT_NAMES = ("mandaic", "syriac")


class Browser:
    def __init__(self, name, app, exe=None, args=(), process_name=None):
        self.name = name
        self.app = app
        self.exe = exe
        self.args = args
        self.process_name = process_name or name

    def available(self):
        return os.path.exists(self.app)

    def launch(self, url, profile):
        if self.name == "Firefox":
            check.write_firefox_prefs(profile)
        args = [arg.format(profile=profile) for arg in self.args]
        if self.exe is None:
            command = ["open", "-a", self.app, url]
            if args:
                command = ["open", "-n", "-a", self.app, "--args", *args, url]
            run(command, check=True)
            return None
        return subprocess.Popen([os.path.join(self.app, self.exe), *args, url])

    def close(self, process):
        if process is None:
            run(["killall", self.process_name], check=False)
            return
        process.terminate()
        try:
            process.wait(30)
        except subprocess.TimeoutExpired:
            process.kill()


class Driver:
    platform = "macOS"
    keys = KEYS
    states = (
        ("none", ("0", "0")),
        ("Shift", ("1", "0")),
        ("Option", ("0", "1")),
        ("Shift+Option", ("1", "1")),
    )

    def __init__(self):
        self.tool = os.path.join(tempfile.mkdtemp(), "keys")
        subprocess.run(
            ["swiftc", "-O", os.path.join(HERE, "keys.swift"), "-o", self.tool],
            check=True,
        )
        logger.info("Accessibility trusted: %s", self.run("trusted"))

    def run(self, *args):
        return run(
            [self.tool, *args], check=True, capture_output=True, text=True
        ).stdout.strip()

    def layouts(self):
        found = []
        for line in self.run("list").splitlines():
            source_id, name = line.split("\t")
            logger.info("Installed layout: %s %s", source_id, name)
            words = f"{source_id} {name}".lower()
            if source_id == "com.apple.keylayout.ABC" or (
                any(word in words for word in LAYOUT_NAMES)
                and not any(word in words for word in EXCLUDED_LAYOUT_NAMES)
            ):
                found.append((name, source_id))
        return found

    def browsers(self):
        return [
            Browser(
                "Google Chrome",
                "/Applications/Google Chrome.app",
                "Contents/MacOS/Google Chrome",
                [
                    "--user-data-dir={profile}",
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--disable-features=Translate,MediaRouter",
                    "--use-mock-keychain",
                    "--window-position=0,0",
                    "--window-size=4000,3000",
                ],
            ),
            Browser(
                "Firefox",
                "/Applications/Firefox.app",
                args=["-profile", "{profile}", "-no-remote"],
                process_name="firefox",
            ),
            Browser("Safari", "/Applications/Safari.app"),
        ]

    def press_all(self, keys, modifiers):
        self.run("press", *modifiers, *(str(code) for _, code in keys))

    def activate(self, browser, process):
        if process is None:
            run(["open", "-a", browser.app], check=False)
            return
        result = run(
            [self.tool, "activate", str(process.pid)], capture_output=True, text=True
        )
        logger.info("activate %s: %s", browser.name, result.stdout.strip())

    def is_foreground(self, browser, process):
        return os.path.realpath(self.run("frontmost-bundle")) == os.path.realpath(
            browser.app
        )

    def foreground(self):
        return self.run("frontmost")

    def screenshot(self, path):
        run(["screencapture", "-x", path], check=False)

    def click_center(self):
        self.run("click")

    def select_layout(self, source_id):
        active = self.run("select", source_id)
        return active, active == source_id


if __name__ == "__main__":
    check.main(Driver)
