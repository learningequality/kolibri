import uuid
from typing import ClassVar

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from kolibri.core.auth.test.helpers import provision_device
from kolibri.core.auth.test.test_api import FacilityFactory


class ExportLogsCommandErrorTestCase(TestCase):
    databases = "__all__"
    fixtures: ClassVar[list] = []

    @classmethod
    def setUpTestData(cls):
        cls.facility = FacilityFactory.create()
        provision_device()

    def test_rejects_a_malformed_facility_id(self):
        with self.assertRaises(CommandError):
            call_command("exportlogs", "--facility", "notauuid")

    def test_reports_an_unknown_facility(self):
        with self.assertRaisesRegex(CommandError, "does not exist"):
            call_command(
                "exportlogs",
                "--facility",
                uuid.uuid4().hex,
                "--start_date",
                "2020-01-01T00:00:00",
                "--end_date",
                "2020-01-02T00:00:00",
            )

    def test_requires_both_dates(self):
        with self.assertRaisesRegex(CommandError, "start_date"):
            call_command("exportlogs")

    def test_rejects_an_unparseable_date(self):
        with self.assertRaisesRegex(CommandError, "start_date"):
            call_command(
                "exportlogs",
                "--start_date",
                "99999999999999999999",
                "--end_date",
                "2020-01-02T00:00:00",
            )
