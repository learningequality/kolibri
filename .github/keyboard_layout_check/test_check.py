import subprocess
import time

import check
import pytest


class FakeBrowser:
    name = "Browser"


class FakeDriver:
    keys = (("KeyA", 0),)
    states = (("none", ()),)

    def __init__(self, recorder, foreground_app):
        self.recorder = recorder
        self.foreground_app = foreground_app
        self.activated = []
        self.screenshots = []

    def screenshot(self, path):
        self.screenshots.append(path)

    def is_foreground(self, browser, app):
        return self.foreground_app == app

    def foreground(self):
        return self.foreground_app

    def activate(self, browser, app):
        self.activated.append(app)
        self.foreground_app = app

    def click_center(self):
        pass

    def select_layout(self, layout_id):
        return layout_id, True

    def press_all(self, keys, modifiers):
        with self.recorder.lock:
            self.recorder.events.append({"code": "Escape", "key": "Escape"})


def page_reports_focus():
    recorder = check.Recorder()
    recorder.focused = True
    recorder.focus_seen_at = time.monotonic() + 3600
    return recorder


def test_focus_page_activates_browser_whose_page_reports_focus_from_background():
    recorder = page_reports_focus()
    driver = FakeDriver(recorder, foreground_app="terminal")

    assert check.focus_page(driver, recorder, FakeBrowser(), "browser") is None
    assert driver.activated == ["browser"]


def test_no_keydowns_error_names_foreground_window():
    recorder = page_reports_focus()
    driver = FakeDriver(recorder, foreground_app="browser")

    error = check.record_browser(
        driver, recorder, FakeBrowser(), "browser", [("Layout", "id")], []
    )

    assert error == (
        "no keydowns reached the page under Layout none; foreground: browser"
    )


class LaunchingBrowser:
    def __init__(self, name, error=None):
        self.name = name
        self.error = error
        self.closed = False

    def available(self):
        return True

    def launch(self, url, profile):
        if self.error:
            raise self.error
        return self.name

    def close(self, app):
        self.closed = True


@pytest.mark.parametrize(
    "error, message",
    [
        (
            subprocess.TimeoutExpired(["open", "-a", "First"], 60),
            "timed out after 60 s: open -a First",
        ),
        (
            subprocess.CalledProcessError(1, ["open", "-n", "-a", "First"]),
            "CalledProcessError: Command '['open', '-n', '-a', 'First']' "
            "returned non-zero exit status 1.",
        ),
        (
            PermissionError(13, "Access is denied"),
            "PermissionError: [Errno 13] Access is denied",
        ),
    ],
)
def test_launch_failure_ends_only_that_browser(error, message, tmp_path):
    recorder = page_reports_focus()
    driver = FakeDriver(recorder, foreground_app="Second")
    first = LaunchingBrowser("First", error)
    first.close = lambda app: driver.screenshots.append("closed First")
    second = LaunchingBrowser("Second")
    driver.layouts = list
    driver.browsers = lambda: [first, second]
    results = []

    check.record(driver, recorder, "http://127.0.0.1/", results, str(tmp_path))

    assert results == [{"browser": "First", "error": message}]
    assert driver.screenshots == [str(tmp_path / "First error.png"), "closed First"]
    assert second.closed


def test_failed_screenshot_still_closes_browser_and_runs_the_next(tmp_path):
    recorder = page_reports_focus()
    driver = FakeDriver(recorder, foreground_app="Second")
    first = LaunchingBrowser("First", OSError("boom"))
    second = LaunchingBrowser("Second", OSError("boom"))
    driver.layouts = list
    driver.browsers = lambda: [first, second]

    def screenshot(path):
        raise subprocess.TimeoutExpired(["screencapture"], 60)

    driver.screenshot = screenshot
    results = []

    check.record(driver, recorder, "http://127.0.0.1/", results, str(tmp_path))

    assert results == [
        {"browser": "First", "error": "OSError: boom"},
        {"browser": "Second", "error": "OSError: boom"},
    ]
    assert first.closed and second.closed


def summary_cell(event):
    driver = FakeDriver(None, None)
    driver.platform = "Test"
    result = {
        "browser": "Browser",
        "layout": "Layout",
        "layout_id": "id",
        "active_layout": "id",
        "selected": True,
        "state": "AltGr",
        "complete": True,
        "events": [
            {
                "code": "Equal",
                "key": "÷",
                "metaKey": False,
                "ctrlKey": False,
                "altKey": False,
                "altGraph": False,
                **event,
            }
        ],
    }
    row = check.summarize(driver, [result]).splitlines()[-1]
    return row.split(" | ")[4 + check.CHARACTERS.index("÷")]


def test_summary_marks_events_the_keypad_handler_treats_as_shortcuts():
    assert summary_cell({"ctrlKey": True, "altKey": True}) == "AltGr+Equal shortcut"
    assert summary_cell({"metaKey": True}) == "AltGr+Equal shortcut"


def test_summary_does_not_mark_altgr_or_right_alt_events():
    assert (
        summary_cell({"ctrlKey": True, "altKey": True, "altGraph": True})
        == "AltGr+Equal"
    )
    assert summary_cell({"altKey": True}) == "AltGr+Equal"
