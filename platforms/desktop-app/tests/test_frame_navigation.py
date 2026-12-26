import importlib
import unittest
from unittest.mock import MagicMock
from unittest.mock import patch

view = importlib.import_module("kolibri_app.view")

EXTERNAL_URL = "https://example.org/embed"


def _navigate(windows, main_frame):
    instance = view.KolibriView.__new__(view.KolibriView)
    instance.app = MagicMock()
    instance.app.should_load_url.return_value = False
    event = MagicMock()
    event.URL = EXTERNAL_URL
    event.IsTargetMainFrame.return_value = main_frame
    with patch.object(view, "WINDOWS", windows):
        instance.OnBeforeLoad(event)
    return instance.app, event


class TestFrameNavigation(unittest.TestCase):
    def test_windows_loads_a_sub_frame_without_asking_the_app(self):
        app, event = _navigate(windows=True, main_frame=False)
        app.should_load_url.assert_not_called()
        event.Veto.assert_not_called()

    def test_windows_vetoes_a_main_frame_the_app_refuses(self):
        app, event = _navigate(windows=True, main_frame=True)
        app.should_load_url.assert_called_once_with(EXTERNAL_URL)
        event.Veto.assert_called_once_with()

    def test_other_platforms_veto_a_sub_frame_the_app_refuses(self):
        app, event = _navigate(windows=False, main_frame=False)
        app.should_load_url.assert_called_once_with(EXTERNAL_URL)
        event.Veto.assert_called_once_with()
