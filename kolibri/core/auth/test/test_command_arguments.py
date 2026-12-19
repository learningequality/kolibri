import uuid
from typing import ClassVar
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from parameterized import parameterized

from kolibri.core.auth.management.commands.fullfacilitysync import (
    Command as FullFacilitySyncCommand,
)
from kolibri.core.auth.models import Facility
from kolibri.core.auth.models import FacilityUser


class FacilityArgumentTestCase(TestCase):
    databases = "__all__"

    def setUp(self):
        self.facility = Facility.objects.create(name="Facility")
        FacilityUser.objects.create(username="user", facility=self.facility)

    @parameterized.expand(
        [
            ("deletefacility", ["--noninteractive"]),
            ("deleteuser", ["user"]),
            ("recreatefacility", ["--noninteractive"]),
            ("sync", ["--noninteractive"]),
            ("registerfacility", ["token", "--noninteractive"]),
        ]
    )
    def test_malformed_facility_id_is_rejected(self, command, args):
        with self.assertRaisesRegex(
            CommandError, "argument --facility: 'notauuid' is not a valid UUID"
        ):
            call_command(command, *args, "--facility", "notauuid")
        self.assertTrue(FacilityUser.objects.filter(username="user").exists())

    @patch("builtins.input", return_value="yes")
    def test_deleteuser_accepts_hyphenated_facility_id(self, mock_input):
        call_command(
            "deleteuser", "user", "--facility", str(uuid.UUID(self.facility.id))
        )
        self.assertFalse(FacilityUser.objects.exists())

    @patch("kolibri.core.auth.management.commands.sync.InteractiveSyncManager")
    @patch("kolibri.core.auth.management.commands.sync.SyncManager")
    def test_sync_rejects_malformed_facility_id_before_connecting(
        self, sync_manager_mock, interactive_sync_manager_mock
    ):
        for args in (["--noninteractive"], []):
            with self.subTest(args=args):
                with self.assertRaisesRegex(CommandError, "'notauuid'"):
                    call_command("sync", *args, "--facility", "notauuid")
        sync_manager_mock.assert_not_called()
        interactive_sync_manager_mock.assert_not_called()

    @patch("kolibri.core.auth.management.commands.sync.SyncManager")
    def test_sync_passes_hex_facility_id(self, sync_manager_mock):
        call_command(
            "sync",
            "--noninteractive",
            "--facility",
            str(uuid.UUID(self.facility.id)).upper(),
        )
        self.assertEqual(
            sync_manager_mock.call_args.kwargs["facility_id"], self.facility.id
        )


class FullFacilitySyncArgumentsTestCase(TestCase):
    def _parse(self, *args):
        parser = FullFacilitySyncCommand().create_parser("kolibri", "fullfacilitysync")
        return parser.parse_args(args)

    def test_push_and_pull_by_default(self):
        options = self._parse()
        self.assertFalse(options.no_push)
        self.assertFalse(options.no_pull)

    def test_no_push_and_no_pull_are_flags(self):
        options = self._parse("--no-push", "--no-pull")
        self.assertTrue(options.no_push)
        self.assertTrue(options.no_pull)

    @parameterized.expand([("--no-push",), ("--no-pull",)])
    def test_flag_value_is_rejected(self, flag):
        with self.assertRaisesRegex(CommandError, "unrecognized arguments: False"):
            self._parse(flag, "False")


@patch(
    "kolibri.core.auth.management.commands.fullfacilitysync.NetworkClient.discover_from_address"
)
class FullFacilitySyncFacilityPromptTestCase(TestCase):
    facilities: ClassVar[list] = [
        {"name": "First", "dataset": "first_dataset"},
        {"name": "Second", "dataset": "second_dataset"},
    ]

    def _get_dataset_id(self, discover_mock, answer):
        discover_mock.return_value.get.return_value.json.return_value = self.facilities
        with patch("builtins.input", return_value=answer):
            return FullFacilitySyncCommand().get_dataset_id("http://server", None)

    def test_selected_facility(self, discover_mock):
        self.assertEqual(self._get_dataset_id(discover_mock, "2"), "second_dataset")

    @parameterized.expand([("abc",), ("0",), ("3",)])
    def test_invalid_selection_is_rejected(self, discover_mock, answer):
        with self.assertRaisesRegex(
            CommandError, f"{answer} is not in the range of \\(1, 2\\)"
        ):
            self._get_dataset_id(discover_mock, answer)


class FlushSyncSessionsArgumentsTestCase(TestCase):
    databases = "__all__"

    def test_malformed_before_date_is_rejected(self):
        with self.assertRaisesRegex(CommandError, "'garbage'"):
            call_command(
                "flushsyncsessions", "--noninteractive", "--before-date", "garbage"
            )

    def test_before_date_accepts_now(self):
        call_command("flushsyncsessions", "--noninteractive", "--before-date", "now")

    def test_before_date_accepts_iso_timestamp(self):
        call_command(
            "flushsyncsessions",
            "--noninteractive",
            "--before-date",
            "2020-01-01T00:00:00+00:00",
        )
