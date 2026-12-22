import os
import tempfile
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from kolibri.core.auth.models import Facility
from kolibri.core.auth.models import FacilityUser
from kolibri.core.logger.models import GenerateCSVLogRequest
from kolibri.core.logger.tasks import ExportLogCSVValidator
from kolibri.core.logger.tasks import exportsummarylogcsv
from kolibri.core.storage import private_storage
from kolibri.core.tasks.job import Job
from kolibri.core.tasks.job import State
from kolibri.core.tasks.main import job_storage


class StartExportLogCSVTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.facility = Facility.objects.create(name="pytest_facility")
        cls.facility_user = FacilityUser.objects.create(
            username="pytest_user", facility=cls.facility
        )
        cls.start_date = "2020-01-21T00:00:00"
        cls.end_date = "2021-01-21T00:00:00"

    def test_validator_sets_right_metadata(self):
        validator = ExportLogCSVValidator(
            data={
                "type": "kolibri.core.logger.tasks.exportsummarylogcsv",
                "start_date": "2020-01-21T00:00:00",
                "end_date": "2021-01-21T00:00:00",
            },
            context={"user": self.facility_user},
        )
        validator.is_valid(raise_exception=True)
        self.assertEqual(
            validator.validated_data,
            {
                "facility_id": self.facility.id,
                "enqueue_args": {},
                "kwargs": {
                    "facility": self.facility.id,
                    "start_date": self.start_date,
                    "end_date": self.end_date,
                    "locale": None,
                },
                "args": [self.facility.id],
                "extra_metadata": {
                    "started_by": self.facility_user.id,
                    "started_by_username": self.facility_user.username,
                },
            },
        )


class ExportLogCSVJobTestCase(TestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        cls.facility = Facility.objects.create(name="pytest_facility")

    def run_job(self):
        job_id = job_storage.enqueue_job(
            Job(
                exportsummarylogcsv,
                args=[self.facility.id],
                kwargs={
                    "start_date": "2020-01-21T00:00:00",
                    "end_date": "2021-01-21T00:00:00",
                },
            )
        )
        job_storage.get_job(job_id).execute()
        return job_storage.get_job(job_id)

    def test_write_error_fails_job_with_overall_error(self):
        with patch.object(private_storage, "exists", side_effect=OSError("disk")):
            result = self.run_job()
        self.assertEqual(result.state, State.FAILED)
        self.assertEqual(
            result.extra_metadata["overall_error"], ["Error trying to write csv file"]
        )
        self.assertFalse(GenerateCSVLogRequest.objects.exists())

    def test_successful_job_has_no_overall_error(self):
        result = self.run_job()
        self.assertEqual(result.state, State.COMPLETED)
        self.assertEqual(result.extra_metadata["overall_error"], [])


class ExportLogsCommandErrorTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.facility = Facility.objects.create(name="pytest_facility")

    def assert_command_error(self, message, **options):
        options = {
            "log_type": "summary",
            "output_file": os.path.join(tempfile.mkdtemp(), "summary.csv"),
            "start_date": "2020-01-21T00:00:00",
            "end_date": "2021-01-21T00:00:00",
            **options,
        }
        with self.assertRaises(CommandError) as error:
            call_command("exportlogs", **options)
        self.assertEqual(str(error.exception), message)

    def test_no_default_facility(self):
        self.assert_command_error(
            "No default facility exists. Make sure to set up a facility on the device before running this command"
        )

    def test_invalid_start_date(self):
        self.assert_command_error(
            "Content of cell 'start_date' is not valid",
            facility=self.facility.id,
            start_date="not a date",
        )

    def test_invalid_end_date(self):
        self.assert_command_error(
            "Content of cell 'end_date' is not valid",
            facility=self.facility.id,
            end_date="not a date",
        )

    def test_write_error(self):
        self.assert_command_error(
            "Error trying to write csv file",
            facility=self.facility.id,
            output_file=os.path.join(tempfile.mkdtemp(), "missing", "summary.csv"),
        )
