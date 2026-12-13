from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from parameterized import parameterized

from kolibri.core.auth.test.helpers import clear_process_cache
from kolibri.core.auth.test.helpers import setup_device
from kolibri.core.device.utils import get_device_setting


class DeviceSettingsCommandTestCase(TestCase):
    """
    Tests for the devicesettings command.
    """

    def setUp(self):
        clear_process_cache()
        setup_device()

    def test_set(self):
        call_command(
            "devicesettings",
            "set",
            "--disallow-guest-access",
            "--limit-for-autodownload",
            "1000",
        )
        self.assertFalse(get_device_setting("allow_guest_access"))
        self.assertEqual(get_device_setting("limit_for_autodownload"), 1000)

    @parameterized.expand(
        [
            (
                "negative_limit",
                ["--limit-for-autodownload", "-5"],
                "limit_for_autodownload",
            ),
            (
                "demographic_fields_not_objects",
                ["--default-demographic-field-schema", "abc"],
                "default_demographic_field_schema",
            ),
        ]
    )
    def test_set_invalid_value(self, _, args, field):
        with self.assertRaisesRegex(CommandError, field):
            call_command("devicesettings", "set", "--disallow-guest-access", *args)
        self.assertTrue(get_device_setting("allow_guest_access"))
        self.assertEqual(get_device_setting("limit_for_autodownload"), 0)
