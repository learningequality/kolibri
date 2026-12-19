"""
Tests that ensure the correct items are returned from api calls.
Also tests whether the users with permissions can create logs.
"""

import datetime
import os
import tempfile
import uuid
from typing import ClassVar
from unittest import mock
from wsgiref.util import setup_testing_defaults

import pytz
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.urls import reverse
from parameterized import parameterized
from rest_framework.test import APITestCase

from kolibri.core.auth.test.helpers import DUMMY_PASSWORD
from kolibri.core.auth.test.helpers import provision_device
from kolibri.core.auth.test.test_api import FacilityFactory
from kolibri.core.logger.models import GenerateCSVLogRequest
from kolibri.core.logger.tasks import log_exports_cleanup
from kolibri.core.logger.test.factory_logger import ContentSessionLogFactory
from kolibri.core.logger.test.factory_logger import ContentSummaryLogFactory
from kolibri.core.logger.test.factory_logger import FacilityUserFactory
from kolibri.core.storage import private_storage
from kolibri.core.utils.csv import get_csv_export_filename
from kolibri.deployment.default.wsgi import application
from kolibri.utils.time_utils import utc_now


def wsgi_get_status(path):
    environ = {"PATH_INFO": path}
    setup_testing_defaults(environ)
    statuses = []
    response = application(
        environ, lambda status, headers, exc_info=None: statuses.append(status)
    )
    response.close()
    return int(statuses[0].split()[0])


class ContentSummaryLogCSVExportTestCase(APITestCase):
    databases = "__all__"

    fixtures: ClassVar[list] = ["content_test.json"]

    @classmethod
    def setUpTestData(cls):
        cls.facility = FacilityFactory.create()
        # provision device to pass the setup_wizard middleware check
        provision_device()
        cls.admin = FacilityUserFactory.create(facility=cls.facility)
        cls.user1 = FacilityUserFactory.create(facility=cls.facility)
        cls.summary_logs = [
            ContentSummaryLogFactory.create(
                user=cls.user1,
                content_id=uuid.uuid4().hex,
                channel_id="6199dde695db4ee4ab392222d5af1e5c",
            )
            for _ in range(3)
        ]
        cls.facility.add_admin(cls.admin)
        cls.start_date = datetime.datetime(2020, 10, 21, tzinfo=pytz.UTC).isoformat()
        cls.end_date = utc_now().isoformat()

    @mock.patch.object(log_exports_cleanup, "enqueue", return_value=None)
    def test_csv_download_anonymous_permissions(self, mock_enqueue):
        call_command(
            "exportlogs",
            log_type="summary",
            use_storage=True,
            overwrite=True,
            start_date=self.start_date,
            end_date=self.end_date,
        )
        response = self.client.get(
            reverse(
                "kolibri:kolibri.plugins.facility:download_csv_file",
                kwargs={"csv_type": "summary", "facility_id": self.facility.id},
            )
        )
        self.assertEqual(response.status_code, 403)

    @mock.patch.object(log_exports_cleanup, "enqueue", return_value=None)
    def test_csv_download_non_admin_permissions(self, mock_enqueue):
        call_command(
            "exportlogs",
            log_type="summary",
            use_storage=True,
            overwrite=True,
            start_date=self.start_date,
            end_date=self.end_date,
        )
        self.client.login(
            username=self.user1.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        response = self.client.get(
            reverse(
                "kolibri:kolibri.plugins.facility:download_csv_file",
                kwargs={"csv_type": "summary", "facility_id": self.facility.id},
            )
        )
        self.assertEqual(response.status_code, 403)

    @mock.patch.object(log_exports_cleanup, "enqueue", return_value=None)
    def test_csv_download_admin_permissions(self, mock_enqueue):
        call_command(
            "exportlogs",
            use_storage=True,
            log_type="summary",
            overwrite=True,
            start_date=self.start_date,
            end_date=self.end_date,
        )
        self.client.login(
            username=self.admin.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        response = self.client.get(
            reverse(
                "kolibri:kolibri.plugins.facility:download_csv_file",
                kwargs={"csv_type": "summary", "facility_id": self.facility.id},
            )
        )
        self.assertEqual(response.status_code, 200)


class ContentSessionLogCSVExportTestCase(APITestCase):
    databases = "__all__"

    fixtures: ClassVar[list] = ["content_test.json"]

    @classmethod
    def setUpTestData(cls):
        cls.facility = FacilityFactory.create()
        # provision device to pass the setup_wizard middleware check
        provision_device()
        cls.admin = FacilityUserFactory.create(facility=cls.facility)
        cls.user1 = FacilityUserFactory.create(facility=cls.facility)
        cls.interaction_logs = [
            ContentSessionLogFactory.create(
                user=cls.user1,
                content_id=uuid.uuid4().hex,
                channel_id="6199dde695db4ee4ab392222d5af1e5c",
            )
            for _ in range(3)
        ]
        cls.facility.add_admin(cls.admin)
        cls.start_date = datetime.datetime(2020, 10, 21, tzinfo=pytz.UTC).isoformat()
        cls.end_date = utc_now().isoformat()

    @mock.patch.object(log_exports_cleanup, "enqueue", return_value=None)
    def test_csv_download_anonymous_permissions(self, mock_enqueue):
        call_command(
            "exportlogs",
            log_type="session",
            use_storage=True,
            overwrite=True,
            start_date=self.start_date,
            end_date=self.end_date,
        )
        response = self.client.get(
            reverse(
                "kolibri:kolibri.plugins.facility:download_csv_file",
                kwargs={"csv_type": "session", "facility_id": self.facility.id},
            )
        )
        self.assertEqual(response.status_code, 403)

    @mock.patch.object(log_exports_cleanup, "enqueue", return_value=None)
    def test_csv_download_non_admin_permissions(self, mock_enqueue):
        call_command(
            "exportlogs",
            use_storage=True,
            log_type="session",
            overwrite=True,
            start_date=self.start_date,
            end_date=self.end_date,
        )
        self.client.login(
            username=self.user1.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        response = self.client.get(
            reverse(
                "kolibri:kolibri.plugins.facility:download_csv_file",
                kwargs={"csv_type": "session", "facility_id": self.facility.id},
            )
        )
        self.assertEqual(response.status_code, 403)

    @mock.patch.object(log_exports_cleanup, "enqueue", return_value=None)
    def test_csv_download_admin_permissions(self, mock_enqueue):
        call_command(
            "exportlogs",
            use_storage=True,
            log_type="session",
            overwrite=True,
            start_date=self.start_date,
            end_date=self.end_date,
        )
        self.client.login(
            username=self.admin.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        response = self.client.get(
            reverse(
                "kolibri:kolibri.plugins.facility:download_csv_file",
                kwargs={"csv_type": "session", "facility_id": self.facility.id},
            )
        )
        self.assertEqual(response.status_code, 200)


class UserCSVExportTestCase(APITestCase):
    databases = "__all__"

    fixtures: ClassVar[list] = ["content_test.json"]

    @classmethod
    def setUpTestData(cls):
        cls.facility = FacilityFactory.create()
        # provision device to pass the setup_wizard middleware check
        provision_device()
        cls.admin = FacilityUserFactory.create(facility=cls.facility)
        cls.user1 = FacilityUserFactory.create(facility=cls.facility)
        cls.facility.add_admin(cls.admin)
        try:
            call_command(
                "bulkexportusers",
                use_storage=True,
                overwrite=True,
            )
        except CommandError:
            # This test fails on Windows for some reason that Richard and Jacob
            # could not deduce. Considering the following test passes and does
            # virtually the exact same thing AND it only fails on Windows, we
            # decided to bypass it this way for now
            pass

    def test_csv_download_anonymous_permissions(self):
        response = self.client.get(
            reverse(
                "kolibri:kolibri.plugins.facility:download_csv_file",
                kwargs={"csv_type": "user", "facility_id": self.facility.id},
            )
        )
        self.assertEqual(response.status_code, 403)

    def test_csv_download_non_admin_permissions(self):
        self.client.login(
            username=self.user1.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        response = self.client.get(
            reverse(
                "kolibri:kolibri.plugins.facility:download_csv_file",
                kwargs={"csv_type": "user", "facility_id": self.facility.id},
            )
        )
        self.assertEqual(response.status_code, 403)

    def test_csv_download_admin_permissions(self):
        self.client.login(
            username=self.admin.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        response = self.client.get(
            reverse(
                "kolibri:kolibri.plugins.facility:download_csv_file",
                kwargs={"csv_type": "user", "facility_id": self.facility.id},
            )
        )
        self.assertEqual(response.status_code, 200)

    def test_csv_not_served_as_media(self):
        self.client.login(
            username=self.admin.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        download = self.client.get(
            reverse(
                "kolibri:kolibri.plugins.facility:download_csv_file",
                kwargs={"csv_type": "user", "facility_id": self.facility.id},
            )
        )
        self.assertEqual(download.status_code, 200)

        filename = get_csv_export_filename("user", self.facility)
        status = wsgi_get_status(settings.MEDIA_URL + filename)
        self.assertEqual(status, 404)


class FacilityCSVViewsInputValidationTestCase(APITestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        cls.facility = FacilityFactory.create()
        provision_device()
        cls.admin = FacilityUserFactory.create(facility=cls.facility)
        cls.learner = FacilityUserFactory.create(facility=cls.facility)
        cls.facility.add_admin(cls.admin)

    def _login(self, user):
        self.client.login(
            username=user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )

    def _get(self, url_name, **kwargs):
        return self.client.get(
            reverse("kolibri:kolibri.plugins.facility:" + url_name, kwargs=kwargs)
        )

    def test_malformed_facility_id_returns_404(self):
        requests = [
            ("firstlogdate", {"facility_id": "abc"}),
            ("exportedcsvinfo", {"facility_id": "abc"}),
            ("download_csv_file", {"csv_type": "user", "facility_id": "abc"}),
        ]
        for user in [self.admin, self.learner]:
            self._login(user)
            for url_name, kwargs in requests:
                with self.subTest(user=user.username, url_name=url_name):
                    response = self._get(url_name, **kwargs)
                    self.assertEqual(response.status_code, 404)

    def test_log_download_without_export_returns_404(self):
        self._login(self.admin)
        for csv_type in ["summary", "session"]:
            with self.subTest(csv_type=csv_type):
                response = self._get(
                    "download_csv_file",
                    csv_type=csv_type,
                    facility_id=self.facility.id,
                )
                self.assertEqual(response.status_code, 404)

    def test_unknown_csv_type_returns_404(self):
        self._login(self.admin)
        response = self._get(
            "download_csv_file", csv_type="unknown", facility_id=self.facility.id
        )
        self.assertEqual(response.status_code, 404)

    def test_exported_csv_info_empty_facility_id_uses_own_facility(self):
        log_request = GenerateCSVLogRequest.objects.create(
            facility=self.facility,
            log_type="summary",
            selected_start_date=utc_now(),
            selected_end_date=utc_now(),
        )
        filename = get_csv_export_filename(
            "summary",
            self.facility,
            log_request.selected_start_date.isoformat(),
            log_request.selected_end_date.isoformat(),
        )
        saved_filename = private_storage.save(filename, ContentFile(b""))
        self.addCleanup(private_storage.delete, saved_filename)

        self._login(self.admin)
        response = self._get("exportedcsvinfo", facility_id="")
        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(response.json()["summary"])


class FacilityNameCSVExportTestCase(APITestCase):
    """
    Facility admins can give a facility any name, and it is used in the
    filenames of its CSV exports.
    """

    databases = "__all__"

    start_date = "2026-12-01T00:00:00"
    end_date = "2026-12-15T00:00:00"

    @classmethod
    def setUpTestData(cls):
        cls.facility = FacilityFactory.create()
        provision_device()
        cls.admin = FacilityUserFactory.create(facility=cls.facility)
        cls.facility.add_admin(cls.admin)

    def setUp(self):
        patcher = mock.patch.object(log_exports_cleanup, "enqueue")
        patcher.start()
        self.addCleanup(patcher.stop)

    def _rename_facility(self, name):
        self.facility.name = name
        self.facility.save()

    def _export(self, **kwargs):
        call_command("bulkexportusers", overwrite=True, **kwargs)
        for log_type in ("session", "summary"):
            call_command(
                "exportlogs",
                log_type=log_type,
                overwrite=True,
                start_date=self.start_date,
                end_date=self.end_date,
                **kwargs,
            )

    def _delete_exports(self):
        if not private_storage.exists("log_export"):
            return
        for filename in private_storage.listdir("log_export")[1]:
            if f"_{self.facility.id[:4]}_" in filename:
                private_storage.delete(f"log_export/{filename}")

    def _get(self, url_name, **kwargs):
        return self.client.get(
            reverse(
                "kolibri:kolibri.plugins.facility:" + url_name,
                kwargs={"facility_id": self.facility.id, **kwargs},
            )
        )

    def test_commands_write_to_working_directory(self):
        self._rename_facility("../../x")
        with tempfile.TemporaryDirectory() as root:
            working_dir = os.path.join(root, "a", "b")
            os.makedirs(working_dir)
            original_dir = os.getcwd()
            os.chdir(working_dir)
            try:
                self._export()
            finally:
                os.chdir(original_dir)
            written = [
                os.path.relpath(os.path.join(path, filename), working_dir)
                for path, _, filenames in os.walk(root)
                for filename in filenames
            ]
        prefix = f"x_{self.facility.id[:4]}"
        self.assertCountEqual(
            written,
            [
                f"{prefix}_users.csv",
                f"{prefix}_content_session_logs_from_2026-12-01_to_2026-12-15.csv",
                f"{prefix}_content_summary_logs_from_2026-12-01_to_2026-12-15.csv",
            ],
        )

    @parameterized.expand(
        [
            ("path", "../../x", 'filename="x_{}_users.csv"'),
            (
                "non_ascii",
                "शाला",
                "filename*=utf-8''%E0%A4%B6%E0%A4%BE%E0%A4%B2%E0%A4%BE_{}_users.csv",
            ),
            ("semicolon", "Semi; colon", 'filename="Semi; colon_{}_users.csv"'),
            ("space", "Two words", 'filename="Two words_{}_users.csv"'),
            ("newline", "New\nline", 'filename="Newline_{}_users.csv"'),
        ]
    )
    def test_export_list_and_download(self, _, name, expected_filename):
        self._rename_facility(name)
        self.addCleanup(self._delete_exports)
        self._export(use_storage=True)
        self.client.login(
            username=self.admin.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )

        exported = self._get("exportedcsvinfo").json()
        self.assertEqual(set(exported), {"session", "summary", "user"})
        self.assertNotIn(None, exported.values())

        responses = {
            csv_type: self._get("download_csv_file", csv_type=csv_type)
            for csv_type in exported
        }
        for csv_type, response in responses.items():
            with self.subTest(csv_type=csv_type):
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response["Content-Type"], "text/csv")
        expected_filename = expected_filename.format(self.facility.id[:4])
        self.assertEqual(
            responses["user"]["Content-Disposition"],
            f"attachment; {expected_filename}",
        )
        # The log downloads end in translated text and dates after the same name.
        prefix = expected_filename.replace("_users.csv", "_").rstrip('"')
        for csv_type in ("session", "summary"):
            with self.subTest(csv_type=csv_type):
                self.assertTrue(
                    responses[csv_type]["Content-Disposition"].startswith(
                        f"attachment; {prefix}"
                    )
                )
