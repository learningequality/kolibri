from unittest.mock import patch

from django.conf import settings
from django.test import TestCase
from django.urls import reverse

from kolibri.core.auth.test.helpers import clear_process_cache
from kolibri.core.auth.test.helpers import provision_device
from kolibri.core.test.helpers import connect_src


@patch("kolibri.core.webpack.hooks.WebpackBundleHook.get_by_unique_id")
@patch("kolibri.core.webpack.hooks.WebpackBundleHook.bundle", return_value=[])
@patch(
    "kolibri.core.content.hooks.SandboxedContentViewerHook.sandbox_handler_url",
    None,
)
class DeviceManagementViewTestCase(TestCase):
    databases = "__all__"

    def setUp(self):
        provision_device()
        clear_process_cache()

    def test_connect_src_allows_other_ports_of_request_host_on_cold_cached_and_304(
        self, *mocks
    ):
        url = reverse("kolibri:kolibri.plugins.device:device_management")
        cold = self.client.get(url, HTTP_HOST="192.168.1.5:8080")
        cached = self.client.get(url, HTTP_HOST="kolibri.local:8080")
        not_modified = self.client.get(
            url, HTTP_HOST="192.168.1.5", HTTP_IF_NONE_MATCH=cached["ETag"]
        )
        self.assertEqual(
            [r.status_code for r in (cold, cached, not_modified)], [200, 200, 304]
        )
        for response, host in (
            (cold, "192.168.1.5"),
            (cached, "kolibri.local"),
            (not_modified, "192.168.1.5"),
        ):
            self.assertEqual(
                connect_src(response), [*settings.CSP_DEFAULT_SRC, f"http://{host}:*"]
            )
