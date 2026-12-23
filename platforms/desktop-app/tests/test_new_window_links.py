import importlib
import unittest
from unittest.mock import MagicMock
from unittest.mock import patch

view = importlib.import_module("kolibri_app.view")

ORIGIN = "http://localhost:8080"


def _request_new_window(url):
    instance = view.KolibriView.__new__(view.KolibriView)
    instance.app = MagicMock()
    instance.app.kolibri_origin = ORIGIN
    event = MagicMock()
    event.GetURL.return_value = url
    with patch.object(view.webbrowser, "open") as browser_open:
        instance.OnNewWindow(event)
    return instance.app, browser_open


class TestNewWindowLinks(unittest.TestCase):
    def test_opens_another_server_in_the_browser(self):
        url = "http://192.168.1.5:8080/"
        _app, browser_open = _request_new_window(url)
        browser_open.assert_called_once_with(url)

    def test_opens_an_external_site_in_the_browser(self):
        url = "https://learningequality.org/kolibri-privacy-policy/"
        _app, browser_open = _request_new_window(url)
        browser_open.assert_called_once_with(url)

    def test_ignores_a_blank_window(self):
        _app, browser_open = _request_new_window("about:blank")
        browser_open.assert_not_called()


class TestProjectorRequests(unittest.TestCase):
    def test_a_projector_url_on_kolibri_opens_a_projector_window(self):
        url = f"{ORIGIN}/en/coach/?kolibri_window=projector#/lesson/1"
        app, browser_open = _request_new_window(url)
        app.open_projector_window.assert_called_once_with(url)
        browser_open.assert_not_called()

    def test_a_projector_url_on_another_server_opens_in_the_browser(self):
        url = "http://192.168.1.5:8080/en/coach/?kolibri_window=projector"
        app, browser_open = _request_new_window(url)
        app.open_projector_window.assert_not_called()
        browser_open.assert_called_once_with(url)

    def test_the_marker_in_the_hash_route_does_not_count(self):
        url = f"{ORIGIN}/en/coach/#/lesson/1?kolibri_window=projector"
        app, browser_open = _request_new_window(url)
        app.open_projector_window.assert_not_called()
        browser_open.assert_called_once_with(url)

    def test_a_kolibri_url_without_the_marker_opens_in_the_browser(self):
        url = f"{ORIGIN}/en/learn/"
        app, browser_open = _request_new_window(url)
        app.open_projector_window.assert_not_called()
        browser_open.assert_called_once_with(url)
