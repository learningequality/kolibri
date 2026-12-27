import importlib
import unittest
from unittest.mock import MagicMock
from unittest.mock import patch

view = importlib.import_module("kolibri_app.view")


def _request_new_window(url):
    instance = view.KolibriView.__new__(view.KolibriView)
    event = MagicMock()
    event.GetURL.return_value = url
    with patch.object(view.webbrowser, "open") as browser_open:
        instance.OnNewWindow(event)
    return browser_open, event


class TestNewWindowLinks(unittest.TestCase):
    def test_opens_another_server_in_the_browser(self):
        url = "http://192.168.1.5:8080/"
        browser_open, event = _request_new_window(url)
        browser_open.assert_called_once_with(url)
        event.Veto.assert_called_once_with()

    def test_opens_an_external_site_in_the_browser(self):
        url = "https://learningequality.org/kolibri-privacy-policy/"
        browser_open, event = _request_new_window(url)
        browser_open.assert_called_once_with(url)
        event.Veto.assert_called_once_with()

    def test_ignores_a_blank_window(self):
        browser_open, event = _request_new_window("about:blank")
        browser_open.assert_not_called()
        event.Veto.assert_called_once_with()
