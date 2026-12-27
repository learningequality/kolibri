import unittest
from unittest.mock import patch

import django

from kolibri_app import kolibri_process


def _bus_init(self, port=None, zip_port=None):
    self.port = port


class TestKolibriProcess(unittest.TestCase):
    def test_logs_the_morango_key_backend(self):
        with (
            patch.object(kolibri_process, "enable_plugin"),
            patch.object(kolibri_process, "initialize", side_effect=django.setup),
            patch.object(kolibri_process.KolibriProcessBus, "__init__", _bus_init),
            self.assertLogs("test_kolibri_app") as logs,
        ):
            kolibri_process.KolibriProcess(port=8080)
        self.assertIn(
            "Morango key backend: CryptographyKey",
            [r.getMessage() for r in logs.records],
        )
