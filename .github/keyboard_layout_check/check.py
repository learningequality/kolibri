import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler
from http.server import ThreadingHTTPServer

CHARACTERS = "\u066a\u2212\u03c0\u00d7\u00f7:\u00b7\u221a\u2260\u2264\u2265\u03b8"
UNRESOLVED_KEYS = ("Dead", "Process", "Unidentified")

logger = logging.getLogger(__name__)

FIREFOX_PREFS = """
user_pref("browser.shell.checkDefaultBrowser", false);
user_pref("browser.startup.homepage_override.mstone", "ignore");
user_pref("browser.aboutwelcome.enabled", false);
user_pref("datareporting.policy.dataSubmissionEnabled", false);
user_pref("toolkit.telemetry.reportingpolicy.firstRun", false);
user_pref("browser.startup.firstrunSkipsHomepage", true);
user_pref("ui.key.menuAccessKeyFocuses", false);
user_pref("datareporting.policy.dataSubmissionPolicyBypassNotification", true);
user_pref("termsofuse.bypassNotification", true);
"""


def write_firefox_prefs(profile):
    with open(os.path.join(profile, "user.js"), "w") as f:
        f.write(FIREFOX_PREFS)


PAGE_TITLE = "keyboard layout check"
PAGE = """<!doctype html>
<meta charset="utf-8">
<title>PAGE_TITLE</title>
<style>html, body, textarea { margin: 0; width: 100%; height: 100%; font-size: 32px; }</style>
<textarea id="field" autofocus></textarea>
<script>
  const field = document.getElementById('field');
  let queue = Promise.resolve();
  function post(path, body) {
    queue = queue.then(() => fetch(path, { method: 'POST', body: JSON.stringify(body) })).catch(() => {});
  }
  field.addEventListener('keydown', event => {
    event.preventDefault();
    post('/event', {
      key: event.key,
      code: event.code,
      shiftKey: event.shiftKey,
      ctrlKey: event.ctrlKey,
      altKey: event.altKey,
      metaKey: event.metaKey,
      altGraph: event.getModifierState('AltGraph'),
    });
  });
  setInterval(() => {
    field.focus();
    post('/focus', { focused: document.hasFocus() && document.activeElement === field });
  }, 250);
</script>
""".replace("PAGE_TITLE", PAGE_TITLE)


class Recorder:
    def __init__(self):
        self.lock = threading.Lock()
        self.events = []
        self.focused = False
        self.focus_seen_at = 0.0

    def handler(self):
        recorder = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                body = PAGE.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                with recorder.lock:
                    if self.path == "/event":
                        recorder.events.append(data)
                    else:
                        recorder.focused = data["focused"]
                        recorder.focus_seen_at = time.monotonic()
                self.send_response(204)
                self.end_headers()

            def log_message(self, *args):
                pass

        return Handler

    def count(self):
        with self.lock:
            return len(self.events)

    def since(self, mark):
        with self.lock:
            return list(self.events[mark:])

    def is_focused(self):
        with self.lock:
            return self.focused and time.monotonic() - self.focus_seen_at < 1

    def forget_page(self):
        with self.lock:
            self.focused = False
            self.focus_seen_at = 0.0

    def has_loaded(self):
        with self.lock:
            return self.focus_seen_at > 0


def wait_for(predicate, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.2)
    return False


def focus_page(driver, recorder, browser, app):
    for attempt in range(6):
        if wait_for(
            lambda: driver.is_foreground(browser, app) and recorder.is_focused(), 5
        ):
            return None
        logger.info("%s not focused; foreground: %s", browser.name, driver.foreground())
        driver.activate(browser, app)
        if attempt % 2:
            driver.click_center()
    return "page not focused" if recorder.has_loaded() else "page never loaded"


def sent_keydowns(driver, events):
    sent = {code_name for code_name, _ in driver.keys}
    return [e for e in events if e["code"] in sent]


def run_batch(driver, recorder, modifiers):
    mark = recorder.count()
    driver.press_all(driver.keys, modifiers)
    escaped = wait_for(
        lambda: any(e["code"] == "Escape" for e in recorder.since(mark)), 20
    )
    return escaped, recorder.since(mark)


def record_browser(driver, recorder, browser, app, layouts, results):
    for layout_name, layout_id in layouts:
        error = focus_page(driver, recorder, browser, app)
        if error:
            return f"{error} before {layout_name}"
        active, selected = driver.select_layout(layout_id)
        for state, modifiers in driver.states:
            error = focus_page(driver, recorder, browser, app)
            if error:
                return f"{error} before {layout_name} {state}"
            escaped, events = run_batch(driver, recorder, modifiers)
            keydowns = sent_keydowns(driver, events)
            results.append(
                {
                    "browser": browser.name,
                    "layout": layout_name,
                    "layout_id": layout_id,
                    "active_layout": active,
                    "selected": selected,
                    "state": state,
                    "complete": escaped,
                    "events": events,
                }
            )
            logger.info(
                "%s %s %s: %d keydowns%s active=%s",
                browser.name,
                layout_name,
                state,
                len(keydowns),
                "" if escaped else " (no Escape seen)",
                active,
            )
            if not keydowns:
                return (
                    f"no keydowns reached the page under {layout_name} {state}; "
                    f"foreground: {driver.foreground()}"
                )
    return None


def screenshot(driver, path):
    try:
        driver.screenshot(path)
    except (subprocess.SubprocessError, OSError) as e:
        logger.warning("Screenshot %s failed: %s", path, e)


def record(driver, recorder, url, results, out_dir):
    layouts = driver.layouts()
    logger.info("Layouts: %s", ", ".join(name for name, _ in layouts))
    for browser in driver.browsers():
        if not browser.available():
            results.append({"browser": browser.name, "error": "not installed"})
            continue
        recorder.forget_page()
        profile = tempfile.mkdtemp()
        app = None
        error = None
        try:
            app = browser.launch(url, profile)
            error = record_browser(driver, recorder, browser, app, layouts, results)
        except subprocess.TimeoutExpired as e:
            error = f"timed out after {e.timeout} s: {' '.join(map(str, e.cmd))}"
        except (subprocess.SubprocessError, OSError) as e:
            error = f"{type(e).__name__}: {e}"
        finally:
            if error:
                screenshot(driver, os.path.join(out_dir, f"{browser.name} error.png"))
            browser.close(app)
            shutil.rmtree(profile, ignore_errors=True)
        if error:
            results.append({"browser": browser.name, "error": error})


class Results(list):
    def __init__(self, driver, out_dir):
        super().__init__()
        self.driver = driver
        self.out_dir = out_dir

    def append(self, result):
        super().append(result)
        with open(
            os.path.join(self.out_dir, "events.json"), "w", encoding="utf-8"
        ) as f:
            json.dump(self, f, ensure_ascii=False, indent=1)
        with open(os.path.join(self.out_dir, "summary.md"), "w", encoding="utf-8") as f:
            f.write(summarize(self.driver, self))


def check(driver, out_dir):
    recorder = Recorder()
    server = ThreadingHTTPServer(("127.0.0.1", 0), recorder.handler())
    threading.Thread(target=server.serve_forever, daemon=True).start()
    results = Results(driver, out_dir)
    try:
        record(
            driver,
            recorder,
            f"http://127.0.0.1:{server.server_port}/",
            results,
            out_dir,
        )
    finally:
        server.shutdown()
    return results


def summarize(driver, results):
    title = f"## {driver.platform}: keydown `key` per layout and browser"
    header = (
        "| Layout | Browser | Layout active | Keydowns | "
        + " | ".join(CHARACTERS)
        + " | Dead, Process or Unidentified |"
    )
    lines = [
        title,
        "",
        "Each cell: the keys that reported the character. `shortcut`: "
        "`metaKey`, or `ctrlKey` without `getModifierState('AltGraph')`. "
        "Every keydown is in `events.json`.",
        "",
        header,
        "|" + " --- |" * (5 + len(CHARACTERS)),
    ]
    errors = [r for r in results if "error" in r]
    rows = {}
    for result in results:
        if "error" in result:
            continue
        row = rows.setdefault(
            (result["layout"], result["browser"]),
            {
                "active": set(),
                "selected": True,
                "keydowns": 0,
                "incomplete": False,
                "cells": {c: [] for c in CHARACTERS},
                "unresolved": [],
            },
        )
        row["active"].add(str(result["active_layout"]))
        row["selected"] &= result["selected"]
        row["keydowns"] += len(sent_keydowns(driver, result["events"]))
        row["incomplete"] |= not result["complete"]
        for event in result["events"]:
            press = f"{result['state']}+{event['code']}".removeprefix("none+")
            if event["metaKey"] or (event["ctrlKey"] and not event["altGraph"]):
                press += " shortcut"
            if event["key"] in row["cells"]:
                row["cells"][event["key"]].append(press)
            elif event["key"] in UNRESOLVED_KEYS:
                row["unresolved"].append(f"{press} {event['key']}")
    expected = len(driver.keys) * len(driver.states)
    for (layout, browser), row in rows.items():
        keydowns = f"{row['keydowns']}/{expected}" + (
            " (incomplete)" if row["incomplete"] else ""
        )
        cells = [", ".join(row["cells"][c]) for c in CHARACTERS]
        cells.append(", ".join(row["unresolved"]))
        active = " ".join(sorted(row["active"]))
        if not row["selected"]:
            active += " (not the requested layout)"
        lines.append(
            f"| {layout} | {browser} | {active} "
            f"| {keydowns} | " + " | ".join(cells) + " |"
        )
    for error in errors:
        lines.append(f"\n- {error['browser']}: {error['error']}")
    return "\n".join(lines) + "\n"


def main(driver_class):
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    out_dir = sys.argv[1]
    os.makedirs(out_dir, exist_ok=True)
    results = check(driver_class(), out_dir)
    if any("error" in result for result in results):
        sys.exit(1)
