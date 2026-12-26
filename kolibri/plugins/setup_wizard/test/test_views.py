from unittest.mock import patch

from django.conf import settings
from django.test import TestCase
from django.urls import reverse

from kolibri.core.auth.test.helpers import clear_process_cache
from kolibri.core.test.helpers import connect_src


@patch("kolibri.core.webpack.hooks.WebpackBundleHook.get_by_unique_id")
@patch("kolibri.core.webpack.hooks.WebpackBundleHook.bundle", return_value=[])
@patch(
    "kolibri.core.content.hooks.SandboxedContentViewerHook.sandbox_handler_url",
    None,
)
class SetupWizardViewTestCase(TestCase):
    databases = "__all__"

    def setUp(self):
        clear_process_cache()

    def test_connect_src_allows_other_ports_of_request_host(self, *mocks):
        response = self.client.get(
            reverse("kolibri:kolibri.plugins.setup_wizard:setupwizard"),
            HTTP_HOST="[fe80::1]:8080",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            connect_src(response), [*settings.CSP_DEFAULT_SRC, "http://[fe80::1]:*"]
        )
