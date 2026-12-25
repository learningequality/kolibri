import ast
import csv
import io
import struct
import tempfile
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from django.core.files.base import ContentFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from kolibri.core.auth.constants import role_kinds
from kolibri.core.auth.models import Classroom
from kolibri.core.auth.models import Facility
from kolibri.core.auth.models import FacilityUser
from kolibri.core.auth.tasks import exportuserstocsv
from kolibri.core.auth.tasks import importusersfromcsv
from kolibri.core.auth.test.helpers import clear_process_cache
from kolibri.core.auth.test.helpers import create_superuser
from kolibri.core.auth.test.helpers import provision_device
from kolibri.core.auth.test.test_api import FacilityUserFactory
from kolibri.core.auth.utils.bulk_import import fieldnames
from kolibri.core.storage import private_storage
from kolibri.core.tasks.job import Job
from kolibri.core.tasks.job import State
from kolibri.core.tasks.main import job_storage

HEADER = ",".join(fieldnames) + "\n"
VALID_ROW = ",valid,pass,Valid,LEARNER,,,,,\n"
NEW_CLASS_ROW = ",valid,pass,Valid,LEARNER,,,,New Class,\n"
EMPTY_MESSAGE = "The selected file is empty. Select a CSV file that contains users."
WRITE_ERROR_MESSAGE = "Error trying to write csv file"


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

    def test_malformed_user_id_leaves_users_and_classes_unchanged(self):
        user = FacilityUser.objects.create(username="existing", facility=self.facility)
        classroom = Classroom.objects.create(name="Existing", parent=self.facility)
        classroom.add_member(user)
        self.path.write_text(HEADER + NEW_CLASS_ROW, encoding="utf-8")
        for flags in ([], ["--delete"]):
            with self.subTest(flags=flags), self.assertRaisesRegex(
                CommandError, "notauuid"
            ):
                call_command(
                    "bulkimportusers",
                    str(self.path),
                    "--userid",
                    "notauuid",
                    *flags,
                    facility=self.facility.id,
                )
            self.assertEqual(
                list(self.facility.facilityuser_set.values_list("id", flat=True)),
                [user.id],
            )
            self.assertEqual(
                list(Classroom.objects.filter(parent=self.facility)), [classroom]
            )
            self.assertTrue(user.is_member_of(classroom))

    def check_short_row(self, rows, columns, message):
        self.run_import(csv_text(rows), errorlines=str(self.report))
        self.assertEqual(
            self.report_errors(),
            [{"row": 1, "field": columns, "message": message, "value": None}],
        )
        self.assertSequenceEqual(
            self.facility.facilityuser_set.values_list("username", flat=True), ["valid"]
        )

    def test_row_without_username_cell_reports_row_error(self):
        columns = (
            "USERNAME, PASSWORD, FULL_NAME, USER_TYPE, IDENTIFIER, BIRTH_YEAR, GENDER"
        )
        self.check_short_row(
            [["only-uuid-cell"], next(csv.reader([VALID_ROW]))],
            columns,
            f"This row is missing cells for these columns: {columns}",
        )

    def test_row_without_user_type_cell_reports_row_error(self):
        columns = "USER_TYPE, IDENTIFIER, BIRTH_YEAR, GENDER"
        self.check_short_row(
            [["", "bob", "pass", "Bob"], next(csv.reader([VALID_ROW]))],
            columns,
            f"This row is missing cells for these columns: {columns}",
        )

    def test_row_missing_only_gender_reports_row_error(self):
        columns = [name for name in fieldnames if name != "GENDER"] + ["GENDER"]
        self.run_import(
            ",".join(columns) + "\n,short,*,Short,LEARNER,,,,\n" + VALID_ROW,
            errorlines=str(self.report),
        )
        self.assertEqual(
            self.report_errors(),
            [
                {
                    "row": 1,
                    "field": "GENDER",
                    "message": "The column 'GENDER' is required",
                    "value": None,
                }
            ],
        )
        self.assertSequenceEqual(
            self.facility.facilityuser_set.values_list("username", flat=True), ["valid"]
        )

    def test_missing_optional_trailing_cell_creates_user(self):
        values = next(csv.reader([VALID_ROW]))
        for field in ("ENROLLED_IN", "ASSIGNED_TO"):
            with self.subTest(field=field):
                columns = [name for name in fieldnames if name != field]
                row = [values[fieldnames.index(name)] for name in columns]
                row[columns.index("USERNAME")] = field.lower()
                self.run_import(
                    ",".join([*columns, field]) + "\n" + ",".join(row) + "\n",
                    errorlines=str(self.report),
                )
                self.assertEqual(self.report.read_text(encoding="utf-8"), "")
                self.assertTrue(
                    FacilityUser.objects.filter(username=field.lower()).exists()
                )

    def test_errorlines_path_from_cli(self):
        unknown = uuid4().hex
        self.path.write_text(
            HEADER
            + f"{unknown},bob,*,Bob,LEARNER,,,,,\n"
            + VALID_ROW
            + ",short,*,Short\n",
            encoding="utf-8",
        )
        call_command(
            "bulkimportusers",
            str(self.path),
            "--errorlines",
            str(self.report),
            facility=self.facility.id,
        )
        columns = "USER_TYPE, IDENTIFIER, BIRTH_YEAR, GENDER"
        self.assertEqual(
            self.report_errors(),
            [
                {
                    "row": 3,
                    "message": f"This row is missing cells for these columns: {columns}",
                    "field": columns,
                    "value": None,
                },
                {
                    "row": 1,
                    "username": "bob",
                    "message": f"Cannot update user with ID: '{unknown}' because no user with that database ID exists in this facility",
                    "field": "UUID",
                    "value": unknown,
                },
            ],
        )

    def test_errorlines_redacts_invalid_password(self):
        too_long = "x" * 150
        self.run_import(
            HEADER + f",bob,{too_long},Bob,LEARNER,,,,,\n",
            errorlines=str(self.report),
        )
        report = self.report.read_text(encoding="utf-8")
        self.assertNotIn(too_long, report)
        self.assertEqual(
            ast.literal_eval(report),
            {
                "row": 1,
                "field": "PASSWORD",
                "value": None,
                "message": "Value in column 'PASSWORD' has too many characters",
            },
        )

    def enqueue_csv_job(self, task, content=None, **kwargs):
        if content is not None:
            filepath = private_storage.save(
                "temp/review.csv", ContentFile(content.encode("utf-8"))
            )
            self.addCleanup(private_storage.delete, filepath)
            kwargs["filepath"] = filepath
        job_id = job_storage.enqueue_job(
            Job(task, kwargs={"facility": self.facility.id, **kwargs})
        )
        return job_storage.get_job(job_id)

    def test_deleted_facility_is_reported_in_queued_jobs(self):
        import_job = self.enqueue_csv_job(importusersfromcsv, HEADER + VALID_ROW)
        export_job = self.enqueue_csv_job(exportuserstocsv)
        facility_id = self.facility.id
        self.facility.delete()
        for job in (import_job, export_job):
            with self.subTest(task=job.func):
                job.execute()
                result = job_storage.get_job(job.job_id)
                self.assertEqual(result.state, State.FAILED)
                self.assertIn(facility_id, result.extra_metadata["overall_error"][0])
        self.assertFalse(private_storage.exists(import_job.kwargs["filepath"]))

    def test_unparseable_header_is_reported_in_queued_import(self):
        job = self.enqueue_csv_job(importusersfromcsv, '"UUID,USERNAME')
        job.execute()

        result = job_storage.get_job(job.job_id)
        self.assertEqual(result.state, State.FAILED)
        self.assertIn(
            "unexpected end of data", result.extra_metadata["overall_error"][0]
        )

    def test_export_write_error_hides_os_error(self):
        job = self.enqueue_csv_job(exportuserstocsv)
        disk_error = OSError("Disk error: /private/path")
        with patch.object(private_storage, "exists", side_effect=disk_error):
            with self.assertRaises(CommandError) as error, self.assertLogs(
                "kolibri.core.auth.utils.bulk_export", "ERROR"
            ) as logs:
                call_command(
                    "bulkexportusers", "--use-django-storage", facility=self.facility.id
                )
            job.execute()

        self.assertEqual(str(error.exception), WRITE_ERROR_MESSAGE)
        self.assertIs(logs.records[0].exc_info[1], disk_error)
        result = job_storage.get_job(job.job_id)
        self.assertEqual(result.state, State.FAILED)
        self.assertEqual(result.extra_metadata["overall_error"], [WRITE_ERROR_MESSAGE])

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

    def import_flags_own_demotion(
        self, importer, user, user_type, full_name=None, dryrun=True
    ):
        full_name = full_name or user.full_name
        job = self.enqueue_csv_job(
            importusersfromcsv,
            csv_text([[user.id, user.username, "*", full_name, user_type, *[""] * 5]]),
            userid=importer.id,
            dryrun=dryrun,
        )
        job.execute()
        result = job_storage.get_job(job.job_id)
        self.assertEqual(result.state, State.COMPLETED)
        self.assertEqual(result.extra_metadata["per_line_errors"], [])
        return result.extra_metadata["removes_own_admin_role"]

    def create_admin(self, username):
        admin = FacilityUserFactory.create(
            username=username, full_name=username, facility=self.facility
        )
        self.facility.add_role(admin, role_kinds.ADMIN)
        return admin

    def test_dryrun_flags_importing_admin_losing_admin_role(self):
        importer = self.create_admin("importer")
        for user_type in ("LEARNER", "CLASS_COACH", "FACILITY_COACH"):
            with self.subTest(user_type=user_type):
                self.assertIs(
                    self.import_flags_own_demotion(importer, importer, user_type),
                    True,
                )

    def test_saving_import_flags_importing_admin_losing_admin_role(self):
        importer = self.create_admin("importer")
        self.assertIs(
            self.import_flags_own_demotion(importer, importer, "LEARNER", dryrun=False),
            True,
        )

    def test_dryrun_does_not_flag_importing_user_who_keeps_access(self):
        importer = self.create_admin("importer")
        other_admin = self.create_admin("other")
        superuser = create_superuser(self.facility)
        self.facility.add_role(superuser, role_kinds.ADMIN)
        for name, args in (
            ("another admin's row", (importer, other_admin, "LEARNER")),
            ("own row stays admin", (importer, importer, "ADMIN", "New name")),
            ("super admin", (superuser, superuser, "LEARNER")),
        ):
            with self.subTest(name):
                self.assertIs(self.import_flags_own_demotion(*args), False)
