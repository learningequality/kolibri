from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from kolibri.core.auth.management.commands.fullfacilitysync import Command


class AuthCommandInputErrorTestCase(TestCase):
    databases = "__all__"

    def assert_command_error(self, *args):
        with self.assertRaises(CommandError):
            call_command(*args)

    def test_deletefacility_rejects_a_malformed_facility_id(self):
        self.assert_command_error("deletefacility", "--facility", "notauuid")

    def test_deleteuser_rejects_a_malformed_facility_id(self):
        self.assert_command_error("deleteuser", "user", "--facility", "notauuid")

    def test_recreatefacility_rejects_a_malformed_facility_id(self):
        self.assert_command_error("recreatefacility", "--facility", "notauuid")

    def test_registerfacility_rejects_a_malformed_facility_id(self):
        self.assert_command_error("registerfacility", "token", "--facility", "notauuid")

    def test_sync_rejects_a_malformed_facility_id(self):
        self.assert_command_error("sync", "--facility", "notauuid")

    def test_flushsyncsessions_rejects_a_malformed_date(self):
        self.assert_command_error(
            "flushsyncsessions", "--before-date", "garbage", "--noninteractive"
        )

    def test_fullfacilitysync_no_push_takes_no_value(self):
        with self.assertRaisesRegex(CommandError, "unrecognized arguments"):
            call_command("fullfacilitysync", "--no-push", "False")

    def test_fullfacilitysync_rejects_a_non_numeric_facility_choice(self):
        facilities = [{"name": "one", "dataset": "a"}, {"name": "two", "dataset": "b"}]
        with patch(
            "kolibri.core.auth.management.commands.fullfacilitysync.NetworkClient"
        ) as client_class, patch("builtins.input", return_value="abc"):
            client = client_class.discover_from_address.return_value
            client.get.return_value.json.return_value = facilities
            with self.assertRaisesRegex(CommandError, "Invalid facility selection"):
                Command().get_dataset_id("http://localhost", None)
