import json
from unittest.mock import MagicMock
from unittest.mock import patch
from urllib.parse import parse_qs
from urllib.parse import urlsplit

import pytest
from windows_stubs import application
from windows_stubs import single_instance_checker
from windows_stubs import starting_app
from windows_stubs import wx

from kolibri.utils.i18n import KOLIBRI_SUPPORTED_LANGUAGES
from kolibri_app.webview_location import LastPage

ROOT_URL = "http://localhost:8080/app/api/initialize/token?auth_token=abc"


def launch_next(tmp_path, saved_state, languages=KOLIBRI_SUPPORTED_LANGUAGES):
    state_path = tmp_path / "app_state.json"
    state_path.write_text(json.dumps(saved_state), encoding="utf-8")
    app = application.KolibriApp.__new__(application.KolibriApp)
    app.last_page = LastPage(str(state_path))
    app.server_start_timer = None
    app.task_bar_icon = MagicMock()
    app.windows = []
    app.tray_only = True
    with (
        patch.object(application, "get_installer_language", return_value="es-419"),
        patch.dict(application.OPTIONS["Deployment"], {"LANGUAGES": list(languages)}),
    ):
        app.load_kolibri(8080, root_url=ROOT_URL)
    return parse_qs(urlsplit(app.kolibri_url).query).get("next")


@pytest.mark.parametrize(
    ("display", "expected"), [(["ar-SA", "en-US"], "/ar/"), (["zh-CN"], "/zh-hans/")]
)
def test_launch_opens_kolibri_in_the_display_language(
    tmp_path, display_languages, display, expected
):
    display_languages.languages = display
    assert launch_next(tmp_path, {}) == [expected]


def test_launch_resumes_the_saved_page(tmp_path, display_languages):
    display_languages.languages = ["ar-SA"]
    assert launch_next(tmp_path, {"location": "/es-419/learn/"}) == ["/es-419/learn/"]


@pytest.mark.parametrize(
    ("display", "languages"),
    [(["cy-GB", "ar-SA"], KOLIBRI_SUPPORTED_LANGUAGES), (["ar-SA"], ["en", "fr-fr"])],
    ids=["unsupported", "disabled"],
)
def test_launch_without_an_enabled_display_language_opens_the_root(
    tmp_path, display_languages, display, languages
):
    display_languages.languages = display
    assert launch_next(tmp_path, {}, languages=languages) is None


def start_window_app():
    app = application.KolibriApp.__new__(application.KolibriApp)
    app.tray_only = False
    locale_at_window = []
    with (
        patch.object(wx, "Locale") as locale,
        starting_app(app, [single_instance_checker(False)]),
        patch.object(application, "is_webview2_installed", return_value=True),
        patch.object(
            app,
            "create_kolibri_window",
            side_effect=lambda: locale_at_window.extend(locale.call_args_list),
        ),
    ):
        app.OnInit()
    return app, locale, locale_at_window


@pytest.mark.parametrize("tag", ["fr-FR", "ha-Latn-NG"])
def test_selects_the_display_language_locale_before_the_window(display_languages, tag):
    display_languages.languages = [tag, "en-US"]
    app, locale, locale_at_window = start_window_app()
    assert [call.args for call in locale_at_window] == [(tag, tag, tag)]
    assert app.locale is locale.return_value


def test_selects_no_locale_without_a_display_language(display_languages):
    display_languages.languages = []
    assert start_window_app()[2] == []
