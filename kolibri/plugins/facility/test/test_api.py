"""
Tests that ensure the correct items are returned from api calls.
Also tests whether the users with permissions can create logs.
"""

import datetime
import re
import uuid
from typing import ClassVar
from unittest import mock
from urllib.parse import unquote
from wsgiref.util import setup_testing_defaults

import pytz
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.urls import reverse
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
from kolibri.core.utils.csv import get_csv_export_filepath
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
        response.close()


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
        response.close()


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
        response.close()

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

        filename = get_csv_export_filepath(self.facility.name, self.facility.id, "user")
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
        filename = get_csv_export_filepath(
            self.facility.name,
            self.facility.id,
            "summary",
            log_request.selected_start_date,
            log_request.selected_end_date,
        )
        saved_filename = private_storage.save(filename, ContentFile(b""))
        self.addCleanup(private_storage.delete, saved_filename)

        self._login(self.admin)
        response = self._get("exportedcsvinfo", facility_id="")
        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(response.json()["summary"])


class CSVDownloadFilenameTestCase(APITestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        provision_device()

    @staticmethod
    def filename_from_disposition(disposition):
        # Django sends filename*=utf-8''... for non-ASCII names and a quoted
        # filename for ASCII ones (RFC 6266).
        match = re.search(r"filename\*=utf-8''([^;]+)", disposition)
        if match:
            return unquote(match.group(1))
        match = re.search(r'filename="([^"]*)"', disposition)
        return match.group(1) if match else None

    def create_facility_with_admin(self, name):
        facility = FacilityFactory.create(name=name)
        admin = FacilityUserFactory.create(facility=facility)
        facility.add_admin(admin)
        self.client.login(
            username=admin.username,
            password=DUMMY_PASSWORD,
            facility=facility,
        )
        return facility

    def download(self, csv_type, facility):
        return self.client.get(
            reverse(
                "kolibri:kolibri.plugins.facility:download_csv_file",
                kwargs={"csv_type": csv_type, "facility_id": facility.id},
            )
        )

    def test_user_csv_content_disposition(self):
        cases = [
            ("../../x", "x"),
            ("शाला", "शाला"),
            ("Semi; colon", "Semi; colon"),
            ("Two words", "Two words"),
            ("Line\nBreak", "LineBreak"),
        ]
        for facility_name, expected_name in cases:
            with self.subTest(facility_name=facility_name):
                facility = self.create_facility_with_admin(facility_name)
                call_command(
                    "bulkexportusers",
                    facility=facility.id,
                    use_storage=True,
                    overwrite=True,
                )
                exported = get_csv_export_filepath(facility.name, facility.id, "user")
                self.addCleanup(private_storage.delete, exported)

                response = self.download("user", facility)
                try:
                    self.assertEqual(response.status_code, 200)
                    disposition = response.headers["Content-Disposition"]
                    self.assertTrue(disposition.startswith("attachment;"))
                    self.assertEqual(
                        self.filename_from_disposition(disposition),
                        f"{expected_name}_{facility.id[:4]}_users.csv",
                    )
                finally:
                    response.close()

    @mock.patch.object(log_exports_cleanup, "enqueue", return_value=None)
    def test_log_csv_content_disposition_for_unsafe_facility_name(self, mock_enqueue):
        facility = self.create_facility_with_admin("../../x")
        start = datetime.datetime(2020, 10, 21, tzinfo=pytz.UTC).isoformat()
        end = utc_now().isoformat()
        call_command(
            "exportlogs",
            log_type="summary",
            facility=facility.id,
            use_storage=True,
            overwrite=True,
            start_date=start,
            end_date=end,
        )
        exported = get_csv_export_filepath(
            facility.name, facility.id, "summary", start, end
        )
        self.addCleanup(private_storage.delete, exported)

        response = self.download("summary", facility)
        try:
            self.assertEqual(response.status_code, 200)
            disposition = response.headers["Content-Disposition"]
            self.assertTrue(disposition.startswith("attachment;"))
            self.assertTrue(
                self.filename_from_disposition(disposition).startswith("x_")
            )
        finally:
            response.close()
