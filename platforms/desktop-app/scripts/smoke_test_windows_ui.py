import ctypes
import glob
import json
import logging
import os
import re
import subprocess
import time
import urllib.request
import winreg
from urllib.parse import urlparse

from PIL import ImageGrab
from playwright.sync_api import sync_playwright

logger = logging.getLogger(__name__)

APP_EXE = r"C:\Program Files\Kolibri\KolibriApp.exe"
APP_EXE_NAME = os.path.basename(APP_EXE)
WEBVIEW2_ARGUMENTS_KEY = (
    r"Software\Policies\Microsoft\Edge\WebView2\AdditionalBrowserArguments"
)
LOG_DIR = r"C:\ProgramData\kolibri\logs"
SERVER_LOG = "kolibri-app-server.txt"
DEBUGGING_PORT_SWITCH = "--remote-debugging-port="
STARTUP_TIMEOUT = 120  # seconds
MUI_LANGUAGE_NAME = 0x8
# Match kolibri_app.view.KolibriView.OnScriptMessage and show_print_dialog.
PRINT_REQUEST_LOG = "Print requested"
PRINT_UI_LOG = "Opening the WebView2 print UI"
SCREENSHOT_PATH = os.environ.get("SCREENSHOT_PATH", "screenshot.png")
CURRENT_USER = f"{os.environ['USERDOMAIN']}\\{os.environ['USERNAME']}"
UI_LOG_ERRORS = (
    "Native ShowPrintUI failed",
    "Failed to register kolibriBridge script handler",
    "Shell_NotifyIcon NIM_ADD failed",
    "Failed to show notification",
    # Begins every exception wxPython prints from an event handler.
    "Traceback (most recent call last):",
)


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def wait_until(probe, what, interval=1, sleep=time.sleep):
    deadline = time.monotonic() + STARTUP_TIMEOUT
    while time.monotonic() < deadline:
        result = probe()
        if result:
            return result
        sleep(interval)
    raise TimeoutError(f"{what} within {STARTUP_TIMEOUT}s")


def ui_log_paths():
    return [
        path
        for path in glob.glob(os.path.join(LOG_DIR, "kolibri-app-*.txt"))
        if os.path.basename(path) != SERVER_LOG
    ]


def ui_log_sizes():
    return {path: os.path.getsize(path) for path in ui_log_paths()}


def read_ui_log_since(sizes):
    text = ""
    for path in ui_log_paths():
        with open(path, encoding="utf-8", errors="replace") as f:
            f.seek(sizes.get(path, 0))
            text += f.read()
    return text


def user_webview_running():
    output = subprocess.run(
        [
            "tasklist",
            "/NH",
            "/FI",
            f"USERNAME eq {CURRENT_USER}",
            "/FI",
            "IMAGENAME eq msedgewebview2.exe",
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return "msedgewebview2.exe" in output.lower()


def stop_user_app():
    # taskkill exits non-zero when no process matches.
    subprocess.run(
        [
            "taskkill",
            "/F",
            "/T",
            "/FI",
            f"USERNAME eq {CURRENT_USER}",
            "/IM",
            APP_EXE_NAME,
        ],
        check=False,
    )
    wait_until(
        lambda: not user_webview_running(),
        "msedgewebview2.exe did not exit",
    )


def enable_debugging_port():
    # From WebView2 Runtime 150, an elevated host ignores WEBVIEW2_* variables
    # and HKCU policy, and honours only HKLM policy (WebView2Feedback #5645).
    with winreg.CreateKey(winreg.HKEY_LOCAL_MACHINE, WEBVIEW2_ARGUMENTS_KEY) as key:
        # Port 0 makes Chromium bind a free port and write it to
        # DevToolsActivePort.
        winreg.SetValueEx(
            key, APP_EXE_NAME, 0, winreg.REG_SZ, f"{DEBUGGING_PORT_SWITCH}0"
        )


def disable_debugging_port():
    with winreg.OpenKey(
        winreg.HKEY_LOCAL_MACHINE, WEBVIEW2_ARGUMENTS_KEY, 0, winreg.KEY_SET_VALUE
    ) as key:
        winreg.DeleteValue(key, APP_EXE_NAME)


def start_app():
    return subprocess.Popen([APP_EXE])


def check_running(process):
    ret = process.poll()
    if ret is not None:
        raise RuntimeError(f"{APP_EXE_NAME} exited with code {ret}")


def user_data_dir(command_line):
    match = re.search(r'--user-data-dir=(?:"([^"]*)"|(\S+))', command_line)
    return match and (match.group(1) or match.group(2))


def devtools_url(data_dir, started):
    # Chromium writes the bound port as the first line of
    # <user data dir>\DevToolsActivePort once DevTools is listening.
    path = os.path.join(data_dir, "DevToolsActivePort")
    try:
        if os.path.getmtime(path) < started:
            return None
        with open(path, encoding="utf-8") as f:
            port = f.readline().strip()
    except OSError:
        return None
    return f"http://127.0.0.1:{port}" if port else None


def has_page(cdp_url):
    # The browser serves DevTools before WebView2 creates the page target, and
    # Playwright's sync Browser.contexts does not pick up pages created after
    # connect_over_cdp while the script polls.
    try:
        return any(target["type"] == "page" for target in cdp_targets(cdp_url))
    except OSError:
        return False


def cdp_targets(cdp_url):
    with urllib.request.urlopen(f"{cdp_url}/json/list", timeout=5) as response:
        return json.load(response)


def first_page(browser):
    pages = [page for context in browser.contexts for page in context.pages]
    return pages[0] if pages else None


def is_kolibri_url(url):
    parsed = urlparse(url)
    return parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1")


# Matches kolibri_app.i18n.windows_display_language.
def windows_display_language():
    get_languages = ctypes.windll.kernel32.GetUserPreferredUILanguages
    count = ctypes.c_ulong()
    size = ctypes.c_ulong()
    get_languages(MUI_LANGUAGE_NAME, ctypes.byref(count), None, ctypes.byref(size))
    buffer = ctypes.create_unicode_buffer(size.value)
    check(
        get_languages(
            MUI_LANGUAGE_NAME, ctypes.byref(count), buffer, ctypes.byref(size)
        ),
        "GetUserPreferredUILanguages failed",
    )
    return buffer[: size.value].split("\0")[0]


def webview_browser_command_lines():
    # The browser process is the msedgewebview2.exe with no --type= switch.
    query = (
        "Get-CimInstance Win32_Process -Filter \"Name = 'msedgewebview2.exe'\" | "
        "Where-Object { $_.CommandLine -notlike '*--type=*' } | "
        "Select-Object -ExpandProperty CommandLine"
    )
    return subprocess.run(
        ["powershell", "-NoProfile", "-Command", query],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()


def webview_browser_command_line():
    return next(
        (
            line.strip()
            for line in webview_browser_command_lines()
            if DEBUGGING_PORT_SWITCH in line and user_data_dir(line)
        ),
        None,
    )


def browser_command_line(process):
    check_running(process)
    return webview_browser_command_line()


def first_language_tag(accept_language):
    return accept_language.split(",")[0].split(";")[0].strip()


# "On my own" and English are the wizard's pre-selected answers.
SETUP_WIZARD_STEPS = (
    "How are you using Kolibri?",
    "Please select the default language for Kolibri",
    "Welcome to Kolibri!",
)


def complete_setup_wizard(page, display_language):
    check(
        display_language.lower().startswith("en"),
        f"The setup wizard is matched by its English text, but the Windows "
        f"display language is {display_language}",
    )
    for step in SETUP_WIZARD_STEPS:
        page.get_by_text(step).wait_for(timeout=STARTUP_TIMEOUT * 1000)
        page.get_by_role("button", name="Continue").click()
        logger.info("Clicked Continue: %s", step)
    page.get_by_text(SETUP_WIZARD_STEPS[-1]).wait_for(state="hidden")
    page.get_by_role(
        "heading", name=re.compile(r"^(Your library|No resources available)$")
    ).first.wait_for()
    logger.info("Setup complete, landed on: %s", page.url)


def capture_desktop():
    try:
        ImageGrab.grab().save(SCREENSHOT_PATH)
        logger.info("Desktop capture saved to %s", SCREENSHOT_PATH)
    except Exception:
        logger.exception("Desktop capture failed")


def check_page(page, command_line, display_language):
    page.wait_for_url(is_kolibri_url, timeout=STARTUP_TIMEOUT * 1000)
    page.wait_for_function("document.readyState === 'complete'")
    logger.info("Page URL: %s", page.url)

    bridge_type = page.evaluate("typeof window.kolibriBridge?.postMessage")
    print_source = page.evaluate("window.print.toString()")
    logger.info("typeof kolibriBridge.postMessage: %s", bridge_type)
    logger.info("window.print: %s", print_source)
    check(bridge_type == "function", "window.kolibriBridge.postMessage is missing")
    check("kolibriBridge" in print_source, "window.print is not the bridge override")

    expected = display_language.lower()
    navigator_language = page.evaluate("navigator.language")
    logger.info("Windows display language: %s", display_language)
    logger.info("navigator.language: %s", navigator_language)
    logger.info("navigator.languages: %s", page.evaluate("navigator.languages"))
    logger.info("msedgewebview2.exe browser command line: %s", command_line)
    check(
        f"--lang={expected}" in command_line.lower(),
        f"WebView2 was not started with --lang={display_language}",
    )
    check(
        navigator_language.lower() == expected,
        f"navigator.language {navigator_language!r} is not {display_language!r}",
    )

    response = page.reload()
    accept_language = response.request.all_headers().get("accept-language", "")
    logger.info("accept-language: %s", accept_language)
    check(
        first_language_tag(accept_language).lower() == expected,
        f"accept-language {accept_language!r} does not start with {display_language!r}",
    )


def watch_print_previews(browser):
    previews = {}

    # Chromium's print preview is the WebUI page chrome://print (edge://print
    # in Edge), a DevTools target that may get its URL after it is created.
    def on_target(event):
        info = event["targetInfo"]
        if "://print" in info["url"]:
            logger.info("Print preview opened: %s", info["url"])
            previews[info["targetId"]] = info["url"]

    def on_destroyed(event):
        if previews.pop(event["targetId"], None):
            logger.info("Print preview closed")

    session = browser.new_browser_cdp_session()
    session.on("Target.targetCreated", on_target)
    session.on("Target.targetInfoChanged", on_target)
    session.on("Target.targetDestroyed", on_destroyed)
    session.send("Target.setDiscoverTargets", {"discover": True})
    return previews


def check_print_preview(page, previews):
    log_sizes = ui_log_sizes()
    logger.info("Printing: %s", page.url)
    page.evaluate("window.print()")

    def wait_for(probe, what):
        # Playwright's sync API dispatches CDP events only inside its own calls.
        wait_until(probe, what, sleep=lambda s: page.wait_for_timeout(s * 1000))

    def logged(text):
        return lambda: text in read_ui_log_since(log_sizes)

    wait_for(logged(PRINT_REQUEST_LOG), "The app received no print request")
    wait_for(logged(PRINT_UI_LOG), "The app did not open the print UI")
    wait_for(lambda: previews, "No print preview opened")


def log_devtools_state(cdp_url):
    logger.info("Elevated: %s", bool(ctypes.windll.shell32.IsUserAnAdmin()))
    logger.info(
        "msedgewebview2.exe browser command lines:\n%s",
        "\n".join(webview_browser_command_lines()),
    )
    if cdp_url:
        try:
            logger.info("DevTools targets: %s", cdp_targets(cdp_url))
        except OSError as e:
            logger.info("DevTools endpoint %s: %r", cdp_url, e)


def run_smoke_test():
    stop_user_app()
    log_sizes = ui_log_sizes()
    started = time.time()
    enable_debugging_port()
    cdp_url = None
    try:
        process = start_app()
        command_line = wait_until(
            lambda: browser_command_line(process),
            f"No msedgewebview2.exe browser process with {DEBUGGING_PORT_SWITCH}",
            2,
        )
        cdp_url = wait_until(
            lambda: devtools_url(user_data_dir(command_line), started),
            "WebView2 wrote no DevToolsActivePort",
        )
        logger.info("DevTools endpoint: %s", cdp_url)
        wait_until(lambda: has_page(cdp_url), "No WebView2 DevTools page", 2)
        with sync_playwright() as p:
            browser = p.chromium.connect_over_cdp(cdp_url)
            page = wait_until(lambda: first_page(browser), "WebView2 opened no page")
            display_language = windows_display_language()
            check_page(page, command_line, display_language)
            complete_setup_wizard(page, display_language)
            capture_desktop()
            check_print_preview(page, watch_print_previews(browser))
        ui_log = read_ui_log_since(log_sizes)
        errors = [
            line
            for line in ui_log.splitlines()
            if any(e in line for e in UI_LOG_ERRORS)
        ]
        check(not errors, "UI log has errors:\n" + "\n".join(errors))
    except Exception:
        capture_desktop()
        logger.info("=== UI log since restart ===\n%s", read_ui_log_since(log_sizes))
        log_devtools_state(cdp_url)
        raise
    finally:
        disable_debugging_port()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    run_smoke_test()
