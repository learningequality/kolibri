import os
import tempfile
import uuid

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from parameterized import parameterized

from kolibri.core.auth.models import Facility
from kolibri.core.logger.models import GenerateCSVLogRequest

UNKNOWN_ID = "0123456789abcdef0123456789abcdef"
START_DATE = "2020-01-01T00:00:00"
END_DATE = "2020-02-01T00:00:00"


class ExportLogsArgumentsTestCase(TestCase):
    databases = "__all__"

    def setUp(self):
        self.facility = Facility.objects.create(name="Facility")
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.output_file = os.path.join(directory.name, "logs.csv")

    def _export(self, *args):
        call_command("exportlogs", "--output-file", self.output_file, *args)

    def test_malformed_facility_id_is_rejected(self):
        with self.assertRaisesRegex(
            CommandError, "argument --facility: 'notauuid' is not a valid UUID"
        ):
            self._export(
                "--facility",
                "notauuid",
                "--start_date",
                START_DATE,
                "--end_date",
                END_DATE,
            )

    def test_unknown_facility_id_is_named(self):
        with self.assertRaisesRegex(CommandError, UNKNOWN_ID):
            self._export(
                "--facility",
                UNKNOWN_ID,
                "--start_date",
                START_DATE,
                "--end_date",
                END_DATE,
            )

    @parameterized.expand(
        [
            ([], "--start_date, --end_date"),
            (["--start_date", START_DATE], "--end_date"),
            (["--end_date", END_DATE], "--start_date"),
        ]
    )
    def test_missing_dates_are_named(self, date_args, missing):
        with self.assertRaisesRegex(
            CommandError, f"the following arguments are required: {missing}"
        ):
            self._export("--facility", self.facility.id, *date_args)

    @parameterized.expand(
        [
            ("start_date", "99999999999999999999", END_DATE),
            ("end_date", START_DATE, "99999999999999999999"),
            ("start_date", "garbage", END_DATE),
        ]
    )
    def test_invalid_date_is_named(self, option, start_date, end_date):
        value = start_date if option == "start_date" else end_date
        with self.assertRaisesRegex(
            CommandError, f"argument --{option}: '{value}' is not a valid date"
        ):
            self._export(
                "--facility",
                self.facility.id,
                "--start_date",
                start_date,
                "--end_date",
                end_date,
            )
        self.assertFalse(os.path.exists(self.output_file))

    def test_export_with_uppercase_hyphenated_facility_id(self):
        self._export(
            "--facility",
            str(uuid.UUID(self.facility.id)).upper(),
            "--start_date",
            START_DATE,
            "--end_date",
            END_DATE,
        )
        self.assertTrue(os.path.exists(self.output_file))
        self.assertTrue(
            GenerateCSVLogRequest.objects.filter(facility=self.facility).exists()
        )
