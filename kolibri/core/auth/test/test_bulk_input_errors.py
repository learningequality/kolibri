import ast
import csv
import io
import struct
import tempfile
from pathlib import Path
from uuid import uuid4

from django.core.files.base import ContentFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from kolibri.core.auth.models import Facility
from kolibri.core.auth.models import FacilityUser
from kolibri.core.auth.tasks import importusersfromcsv
from kolibri.core.auth.test.helpers import clear_process_cache
from kolibri.core.auth.test.helpers import provision_device
from kolibri.core.auth.utils.bulk_import import fieldnames
from kolibri.core.storage import private_storage
from kolibri.core.tasks.job import Job
from kolibri.core.tasks.job import State
from kolibri.core.tasks.main import job_storage

HEADER = ",".join(fieldnames) + "\n"
VALID_ROW = ",valid,pass,Valid,LEARNER,,,,,\n"
EMPTY_MESSAGE = "The selected file is empty. Select a CSV file that contains users."


BOB_ROW = ["", "bob", "pass", "Bob", "LEARNER", "", "", "", "", ""]


def csv_text(rows):
    text = io.StringIO()
    writer = csv.writer(text)
    writer.writerow(fieldnames)
    writer.writerows(rows)
    return text.getvalue()


class BulkInputErrorsTest(TestCase):
    databases = "__all__"

    def setUp(self):
        self.facility = Facility.objects.create(name="Import")
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "users.csv"
        self.report = self.path.with_name("errors.txt")

    def run_import(self, content, **options):
        self.path.write_text(content, encoding="utf-8")
        call_command(
            "bulkimportusers", str(self.path), facility=self.facility.id, **options
        )

    def report_errors(self):
        return [
            ast.literal_eval(line)
            for line in self.report.read_text(encoding="utf-8").splitlines()
        ]

    def french_catalog(self, messages):
        entries = {"": "Content-Type: text/plain; charset=UTF-8\n", **messages}
        original, translated = zip(*sorted(entries.items()))
        count = len(entries)
        offset = 28 + count * 16
        tables = bytearray()
        strings = bytearray()
        for group in (original, translated):
            for text in group:
                encoded = text.encode("utf-8")
                tables.extend(struct.pack("<2I", len(encoded), offset + len(strings)))
                strings.extend(encoded + b"\0")
        locales = self.path.parent / "locale"
        catalog = locales / "fr_FR" / "LC_MESSAGES" / "django.mo"
        catalog.parent.mkdir(parents=True)
        header = struct.pack("<7I", 0x950412DE, 0, count, 28, 28 + count * 8, 0, 0)
        catalog.write_bytes(header + tables + strings)
        return self.settings(LOCALE_PATHS=[str(locales)])

    def test_empty_csv_reports_error(self):
        with self.assertRaisesRegex(CommandError, "file is empty"):
            self.run_import("")

    def test_unparseable_header_reports_error(self):
        with self.assertRaisesRegex(CommandError, "unexpected end of data"):
            self.run_import('"UUID,USERNAME\n')

    def check_facility_error(self, command, facility):
        provision_device(default_facility=self.facility)
        self.addCleanup(clear_process_cache)
        self.path.write_text(csv_text([BOB_ROW]), encoding="utf-8")
        if command == "bulkimportusers":
            args = [str(self.path)]
        else:
            args = ["--output-file", str(self.path), "--overwrite"]
        with self.assertRaisesRegex(CommandError, f"Facility with ID '{facility}'"):
            call_command(command, *args, facility=facility)

    def test_unknown_facility_import_reports_error(self):
        self.check_facility_error("bulkimportusers", uuid4().hex)

    def test_malformed_facility_import_reports_error(self):
        self.check_facility_error("bulkimportusers", "notauuid")

    def test_unknown_facility_export_reports_error(self):
        self.check_facility_error("bulkexportusers", uuid4().hex)

    def test_malformed_facility_export_reports_error(self):
        self.check_facility_error("bulkexportusers", "notauuid")

    def test_empty_facility_does_not_fall_back_to_default(self):
        provision_device(default_facility=self.facility)
        self.addCleanup(clear_process_cache)
        self.path.write_text(HEADER + VALID_ROW, encoding="utf-8")
        output = self.path.with_name("export.csv")
        for command, args in (
            ("bulkimportusers", [str(self.path)]),
            ("bulkexportusers", ["--output-file", str(output)]),
        ):
            with self.subTest(command=command), self.assertRaisesRegex(
                CommandError, "Facility with ID ''"
            ):
                call_command(command, *args, "--facility", "")
        self.assertFalse(FacilityUser.objects.filter(username="valid").exists())
        self.assertFalse(output.exists())

    def test_errorlines_path_from_cli(self):
        unknown = uuid4().hex
        self.path.write_text(
            HEADER + f"{unknown},bob,*,Bob,LEARNER,,,,,\n" + VALID_ROW,
            encoding="utf-8",
        )
        call_command(
            "bulkimportusers",
            str(self.path),
            "--errorlines",
            str(self.report),
            facility=self.facility.id,
        )
        self.assertEqual(
            self.report_errors(),
            [
                {
                    "row": 1,
                    "username": "bob",
                    "message": f"Cannot update user with ID: '{unknown}' because no user with that database ID exists in this facility",
                    "field": "UUID",
                    "value": unknown,
                },
            ],
        )

    def enqueue_csv_job(self, task, content=None, **kwargs):
        if content is not None:
            filepath = private_storage.save("temp/review.csv", ContentFile(content))
            self.addCleanup(private_storage.delete, filepath)
            kwargs["filepath"] = filepath
        job_id = job_storage.enqueue_job(
            Job(task, kwargs={"facility": self.facility.id, **kwargs})
        )
        return job_storage.get_job(job_id)

    def test_unparseable_header_is_reported_in_queued_import(self):
        job = self.enqueue_csv_job(importusersfromcsv, '"UUID,USERNAME')
        job.execute()

        result = job_storage.get_job(job.job_id)
        self.assertEqual(result.state, State.FAILED)
        self.assertIn(
            "unexpected end of data", result.extra_metadata["overall_error"][0]
        )

    def test_empty_file_job_translates_message_but_cli_does_not(self):
        job = self.enqueue_csv_job(importusersfromcsv, "\ufeff", locale="fr-fr")
        translated = "Le fichier sélectionné est vide."
        with self.french_catalog({EMPTY_MESSAGE: translated}):
            job.execute()
            with self.assertRaisesMessage(CommandError, EMPTY_MESSAGE):
                self.run_import("\ufeff", locale="fr-fr")
        result = job_storage.get_job(job.job_id)
        self.assertEqual(result.state, State.FAILED)
        self.assertEqual(result.extra_metadata["overall_error"], [translated])
