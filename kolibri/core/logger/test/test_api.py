"""
Tests that ensure the correct items are returned from api calls.
Also tests whether the users with permissions can create logs.
"""

import csv
import datetime
import os
import tempfile
import uuid
from typing import ClassVar
from unittest import mock

import pytz
from django.core.management import call_command
from django.core.management.base import CommandError
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from kolibri.core.auth.constants import user_kinds
from kolibri.core.auth.models import Classroom
from kolibri.core.auth.test.helpers import provision_device
from kolibri.core.auth.test.test_api import FacilityFactory
from kolibri.core.auth.utils.bulk_export import (
    CSV_EXPORT_FILENAMES as USER_CSV_EXPORT_FILENAMES,
)
from kolibri.core.content.models import ChannelMetadata
from kolibri.core.content.models import ContentNode
from kolibri.core.device.models import DevicePermissions
from kolibri.core.logger.csv_export import labels
from kolibri.core.logger.tasks import get_filepath
from kolibri.core.logger.tasks import log_exports_cleanup
from kolibri.core.storage import private_storage
from kolibri.core.utils.csv import open_csv_for_reading
from kolibri.utils.time_utils import local_now

from ..models import ContentSessionLog
from ..models import ContentSummaryLog
from ..models import GenerateCSVLogRequest
from ..models import MasteryLog
from ..viewsets.mastery_log import MasteryLogSerializer
from .factory_logger import ContentSessionLogFactory
from .factory_logger import ContentSummaryLogFactory
from .factory_logger import FacilityUserFactory
from .helpers import EvaluationMixin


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
        cls.end_date = local_now().isoformat()

    def test_csv_download(self):
        expected_count = ContentSummaryLog.objects.count()
        _, filepath = tempfile.mkstemp(suffix=".csv")
        call_command(
            "exportlogs",
            output_file=filepath,
            log_type="summary",
            overwrite=True,
            start_date=self.start_date,
            end_date=self.end_date,
        )
        with open_csv_for_reading(local_filepath=filepath) as f:
            results = list(csv.reader(f))
        for row in results[1:]:
            self.assertEqual(len(results[0]), len(row))
        self.assertEqual(len(results[1:]), expected_count)
        self.assertTrue(
            GenerateCSVLogRequest.objects.filter(
                log_type="summary", facility=self.facility.id
            ).exists()
        )

    def test_csv_write_error_hides_os_error(self):
        filepath = os.path.join(tempfile.mkdtemp(), "missing", "summary.csv")
        with self.assertRaises(CommandError) as error, self.assertLogs(
            "kolibri.core.logger.management.commands.exportlogs", "ERROR"
        ) as logs:
            call_command(
                "exportlogs",
                output_file=filepath,
                log_type="summary",
                overwrite=True,
                start_date=self.start_date,
                end_date=self.end_date,
            )
        self.assertEqual(str(error.exception), "Error trying to write csv file")
        self.assertIsInstance(logs.records[0].exc_info[1], OSError)

    def test_csv_download_deleted_content(self):
        expected_count = ContentSummaryLog.objects.count()
        ContentNode.objects.all().delete()
        ChannelMetadata.objects.all().delete()
        _, filepath = tempfile.mkstemp(suffix=".csv")
        call_command(
            "exportlogs",
            log_type="summary",
            output_file=filepath,
            overwrite=True,
            start_date=self.start_date,
            end_date=self.end_date,
        )
        with open_csv_for_reading(local_filepath=filepath) as f:
            results = list(csv.reader(f))
        for row in results[1:]:
            self.assertEqual(len(results[0]), len(row))
        self.assertEqual(len(results[1:]), expected_count)
        self.assertTrue(
            GenerateCSVLogRequest.objects.filter(
                log_type="summary", facility=self.facility.id
            ).exists()
        )

    def test_csv_download_unicode_username(self):
        user = FacilityUserFactory.create(
            facility=self.facility, username="كوليبري", full_name="كوليبري"
        )
        for _ in range(3):
            ContentSummaryLogFactory.create(
                user=user,
                content_id=uuid.uuid4().hex,
                channel_id="6199dde695db4ee4ab392222d5af1e5c",
            )

        expected_count = ContentSummaryLog.objects.count()
        _, filepath = tempfile.mkstemp(suffix=".csv")
        call_command(
            "exportlogs",
            log_type="summary",
            output_file=filepath,
            overwrite=True,
            start_date=self.start_date,
            end_date=self.end_date,
        )
        with open_csv_for_reading(local_filepath=filepath) as f:
            results = list(csv.reader(f))
        for row in results[1:]:
            self.assertEqual(len(results[0]), len(row))
        self.assertEqual(len(results[1:]), expected_count)
        self.assertTrue(
            GenerateCSVLogRequest.objects.filter(
                log_type="summary", facility=self.facility.id
            ).exists()
        )

    def test_csv_download_escapes_folder_titles(self):
        node = ContentNode.objects.filter(level=2).first()
        root, folder = node.get_ancestors()
        ContentNode.objects.filter(pk=node.pk).update(
            ancestors=[
                {"id": root.id, "title": root.title},
                {"id": folder.id, "title": "=1+1"},
            ]
        )
        ContentSummaryLogFactory.create(
            user=self.user1,
            content_id=node.content_id,
            channel_id=node.channel_id,
        )
        _, filepath = tempfile.mkstemp(suffix=".csv")
        call_command(
            "exportlogs",
            log_type="summary",
            output_file=filepath,
            overwrite=True,
            start_date=self.start_date,
            end_date=self.end_date,
        )
        with open_csv_for_reading(local_filepath=filepath) as f:
            rows = list(csv.DictReader(f))

        row = next(r for r in rows if r[str(labels["content_id"])] == node.content_id)
        self.assertEqual(row["Folder level 1"], "'=1+1")

    @mock.patch.object(log_exports_cleanup, "enqueue", return_value=None)
    def test_csv_cleanup(self, mock_enqueue):
        # generate summary csv
        log_type = "summary"
        start_date = "2023-03-05 00:00:00"
        end_date = "2023-03-10 00:00:00"
        filepath = get_filepath(log_type, self.facility.id, start_date, end_date)
        call_command(
            "exportlogs",
            log_type=log_type,
            use_storage=True,
            overwrite=True,
            start_date=start_date,
            end_date=end_date,
        )

        # generate another summary csv
        start_date_2 = "2023-03-11 00:00:00"
        end_date_2 = "2023-03-12 00:00:00"
        filepath_2 = get_filepath(log_type, self.facility.id, start_date_2, end_date_2)
        call_command(
            "exportlogs",
            log_type=log_type,
            use_storage=True,
            overwrite=True,
            start_date=start_date_2,
            end_date=end_date_2,
        )
        # generate users csv
        call_command(
            "bulkexportusers",
            facility=self.facility.id,
            use_storage=True,
            overwrite=True,
        )
        # execute cleanup
        # latest should persist and the old one should be deleted
        log_exports_cleanup()

        _, files_uploaded = private_storage.listdir("log_export/")

        # logs export and users csv export
        assert os.path.basename(filepath_2) in files_uploaded
        assert os.path.basename(filepath) not in files_uploaded

        # make sure the csv file for the record saved in the database exists
        log_request = GenerateCSVLogRequest.objects.get(log_type=log_type)
        date_format = "%Y-%m-%d"
        expected_file_path = get_filepath(
            log_request.log_type,
            log_request.facility_id,
            log_request.selected_start_date.strftime(date_format),
            log_request.selected_end_date.strftime(date_format),
        )
        expected_users_csv_file_path = USER_CSV_EXPORT_FILENAMES["user"].format(
            self.facility.name, self.facility.id[:4]
        )
        assert os.path.basename(expected_file_path) in files_uploaded
        assert os.path.basename(expected_users_csv_file_path) in files_uploaded
        assert mock_enqueue.call_count == 2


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
        cls.end_date = local_now().isoformat()

    def test_csv_download(self):
        expected_count = ContentSessionLog.objects.count()
        _, filepath = tempfile.mkstemp(suffix=".csv")
        call_command(
            "exportlogs",
            log_type="session",
            output_file=filepath,
            overwrite=True,
            start_date=self.start_date,
            end_date=self.end_date,
        )
        with open_csv_for_reading(local_filepath=filepath) as f:
            results = list(csv.reader(f))
        for row in results[1:]:
            self.assertEqual(len(results[0]), len(row))
        self.assertEqual(len(results[1:]), expected_count)
        self.assertTrue(
            GenerateCSVLogRequest.objects.filter(
                log_type="session", facility=self.facility.id
            ).exists()
        )

    def test_csv_download_deleted_content(self):
        expected_count = ContentSessionLog.objects.count()
        ContentNode.objects.all().delete()
        ChannelMetadata.objects.all().delete()
        _, filepath = tempfile.mkstemp(suffix=".csv")
        call_command(
            "exportlogs",
            log_type="session",
            output_file=filepath,
            overwrite=True,
            start_date=self.start_date,
            end_date=self.end_date,
        )
        with open_csv_for_reading(local_filepath=filepath) as f:
            results = list(csv.reader(f))
        for row in results[1:]:
            self.assertEqual(len(results[0]), len(row))
        self.assertEqual(len(results[1:]), expected_count)
        self.assertTrue(
            GenerateCSVLogRequest.objects.filter(
                log_type="session", facility=self.facility.id
            ).exists()
        )

    def test_csv_download_unicode_username(self):
        user = FacilityUserFactory.create(
            facility=self.facility, username="كوليبري", full_name="كوليبري"
        )
        for _ in range(3):
            ContentSessionLogFactory.create(
                user=user,
                content_id=uuid.uuid4().hex,
                channel_id="6199dde695db4ee4ab392222d5af1e5c",
            )

        expected_count = ContentSessionLog.objects.count()
        _, filepath = tempfile.mkstemp(suffix=".csv")
        call_command(
            "exportlogs",
            log_type="session",
            output_file=filepath,
            overwrite=True,
            start_date=self.start_date,
            end_date=self.end_date,
        )
        with open_csv_for_reading(local_filepath=filepath) as f:
            results = list(csv.reader(f))
        for row in results[1:]:
            self.assertEqual(len(results[0]), len(row))
        self.assertEqual(len(results[1:]), expected_count)
        self.assertTrue(
            GenerateCSVLogRequest.objects.filter(
                log_type="session", facility=self.facility.id
            ).exists()
        )

    def test_csv_download_no_completion_timestamp(self):
        _, filepath = tempfile.mkstemp(suffix=".csv")
        call_command(
            "exportlogs",
            log_type="session",
            overwrite=True,
            output_file=filepath,
            start_date=self.start_date,
            end_date=self.end_date,
        )
        with open_csv_for_reading(local_filepath=filepath) as f:
            results = list(csv.reader(f))
        for column_label in results[0]:
            self.assertNotEqual(column_label, labels["completion_timestamp"])
        self.assertTrue(
            GenerateCSVLogRequest.objects.filter(
                log_type="session", facility=self.facility.id
            ).exists()
        )

    @mock.patch.object(log_exports_cleanup, "enqueue", return_value=None)
    def test_csv_cleanup(self, mock_enqueue):
        # generate session csv
        log_type = "session"
        start_date = "2023-03-05 00:00:00"
        end_date = "2023-03-10 00:00:00"
        filepath = get_filepath(log_type, self.facility.id, start_date, end_date)
        call_command(
            "exportlogs",
            log_type=log_type,
            use_storage=True,
            overwrite=True,
            start_date=start_date,
            end_date=end_date,
        )

        # generate another session csv
        start_date_2 = "2023-03-11 00:00:00"
        end_date_2 = "2023-03-12 00:00:00"
        filepath_2 = get_filepath(log_type, self.facility.id, start_date_2, end_date_2)
        call_command(
            "exportlogs",
            log_type=log_type,
            use_storage=True,
            overwrite=True,
            start_date=start_date_2,
            end_date=end_date_2,
        )
        # generate users csv
        call_command(
            "bulkexportusers",
            facility=self.facility.id,
            use_storage=True,
            overwrite=True,
        )
        # execute cleanup
        # latest csv should persist and the old one should be deleted
        log_exports_cleanup()

        _, files_uploaded = private_storage.listdir("log_export/")
        # currently there are two file. logs export and users csv export
        assert os.path.basename(filepath_2) in files_uploaded
        assert os.path.basename(filepath) not in files_uploaded

        # make sure the csv file for the record saved in the database exists
        log_request = GenerateCSVLogRequest.objects.get(log_type=log_type)
        date_format = "%Y-%m-%d"
        expected_file_path = get_filepath(
            log_request.log_type,
            log_request.facility_id,
            log_request.selected_start_date.strftime(date_format),
            log_request.selected_end_date.strftime(date_format),
        )
        expected_users_csv_file_path = USER_CSV_EXPORT_FILENAMES["user"].format(
            self.facility.name, self.facility.id[:4]
        )
        assert os.path.basename(expected_file_path) in files_uploaded
        assert os.path.basename(expected_users_csv_file_path) in files_uploaded
        assert mock_enqueue.call_count == 2


class CSVExportUserTypeTestCase(APITestCase):
    """
    Each log must appear once in the export, whatever roles its user holds.
    """

    databases = "__all__"

    fixtures: ClassVar[list] = ["content_test.json"]

    @classmethod
    def setUpTestData(cls):
        cls.facility = FacilityFactory.create()
        provision_device()
        classroom_a = Classroom.objects.create(name="A", parent=cls.facility)
        classroom_b = Classroom.objects.create(name="B", parent=cls.facility)

        learner = FacilityUserFactory.create(facility=cls.facility)
        admin = FacilityUserFactory.create(facility=cls.facility)
        cls.facility.add_admin(admin)
        # add_coach on a classroom gives a facility-level assignable coach role
        # plus a coach role for the classroom, so this user has three roles.
        coach = FacilityUserFactory.create(facility=cls.facility)
        classroom_a.add_coach(coach)
        classroom_b.add_coach(coach)
        admin_coach = FacilityUserFactory.create(facility=cls.facility)
        cls.facility.add_admin(admin_coach)
        classroom_a.add_coach(admin_coach)
        superuser = FacilityUserFactory.create(facility=cls.facility)
        DevicePermissions.objects.create(user=superuser, is_superuser=True)

        cls.users = [learner, admin, coach, admin_coach, superuser]
        cls.expected_user_types = {
            learner.username: user_kinds.labels[user_kinds.LEARNER],
            admin.username: user_kinds.labels[user_kinds.ADMIN],
            coach.username: user_kinds.labels[user_kinds.ASSIGNABLE_COACH],
            admin_coach.username: user_kinds.labels[user_kinds.ADMIN],
            superuser.username: user_kinds.labels[user_kinds.SUPERUSER],
        }
        for user in cls.users:
            ContentSummaryLogFactory.create(
                user=user,
                content_id=uuid.uuid4().hex,
                channel_id="6199dde695db4ee4ab392222d5af1e5c",
            )
            ContentSessionLogFactory.create(
                user=user,
                content_id=uuid.uuid4().hex,
                channel_id="6199dde695db4ee4ab392222d5af1e5c",
            )
        cls.start_date = datetime.datetime(2020, 10, 21, tzinfo=pytz.UTC).isoformat()
        cls.end_date = local_now().isoformat()

    def _export(self, log_type):
        _, filepath = tempfile.mkstemp(suffix=".csv")
        call_command(
            "exportlogs",
            output_file=filepath,
            log_type=log_type,
            overwrite=True,
            start_date=self.start_date,
            end_date=self.end_date,
        )
        with open_csv_for_reading(local_filepath=filepath) as f:
            return list(csv.DictReader(f))

    def _assert_one_row_per_log(self, log_type):
        rows = self._export(log_type)
        usernames = [row[str(labels["user__username"])] for row in rows]
        self.assertEqual(
            sorted(usernames), sorted(user.username for user in self.users)
        )
        user_types = {
            row[str(labels["user__username"])]: row[str(labels["user_type"])]
            for row in rows
        }
        for username, user_type in self.expected_user_types.items():
            self.assertEqual(user_types[username], user_type)

    def test_summary_logs_not_duplicated_per_role(self):
        self._assert_one_row_per_log("summary")

    def test_session_logs_not_duplicated_per_role(self):
        self._assert_one_row_per_log("session")


class MasteryLogViewSetTestCase(EvaluationMixin, APITestCase):
    databases = "__all__"

    def test_summary(self):
        for content_index, content_id in enumerate(self.content_ids):
            content_mod = content_index % 2
            for user_index, user in enumerate(self.users):
                self.client.force_login(user)
                response = self.client.get(
                    reverse("kolibri:core:masterylog-list"),
                    data={
                        "content": content_id,
                        "user": user.id,
                        "complete": True,
                        "quiz": True,
                    },
                )
                user_mod = user_index % 2
                tries_count = (
                    len(self.user_tries[user_index]) if content_mod == user_mod else 0
                )
                self.assertEqual(tries_count, len(response.data))
                for try_index, mastery_log in enumerate(response.data):
                    self.assertEqual(
                        self.user_tries[user_index][try_index].id, mastery_log["id"]
                    )

    def test_list_response_fields(self):
        """Assert the list endpoint returns exactly the documented fields."""
        # user 2 has two complete tries for content_ids[0] (2 % 2 == 0)
        user = self.users[2]
        content_id = self.content_ids[0]
        self.client.force_login(user)
        response = self.client.get(
            reverse("kolibri:core:masterylog-list"),
            data={
                "content": content_id,
                "user": user.id,
                "complete": True,
                "quiz": True,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertGreater(len(response.data), 0)
        expected_fields = set(MasteryLogSerializer.Meta.fields)
        self.assertEqual(set(response.data[0].keys()), expected_fields)
        self.assertIsInstance(response.data[0]["correct"], float)

    def test_diff(self):
        for user_index, user_tries in enumerate(self.user_tries):
            for try_index, user_try in enumerate(user_tries):
                self.client.force_login(self.users[user_index])
                response = self.client.get(
                    reverse("kolibri:core:masterylog-diff", kwargs={"pk": try_index}),
                    data={
                        "content": user_try.summarylog.content_id,
                        "user": user_try.user_id,
                        "complete": True,
                        "quiz": True,
                    },
                )
                diff = response.data.get("diff")
                if try_index > 0 or user_index in (0, 1):
                    self.assertIsNone(diff)
                elif user_index == 2:
                    self.assertEqual(
                        diff,
                        {
                            "correct": 0.0,
                            "time_spent": -30 * 60,
                        },
                    )
                elif user_index == 3:
                    self.assertEqual(
                        diff,
                        {
                            "correct": -3.0,
                            "time_spent": -30 * 60,
                        },
                    )
                elif user_index == 4:
                    self.assertEqual(
                        diff,
                        {
                            "correct": 3.0,
                            "time_spent": -30 * 60,
                        },
                    )
                elif user_index == 5:
                    self.assertEqual(
                        diff,
                        {
                            "correct": 0.0,
                            "time_spent": -30 * 60,
                        },
                    )
                if try_index == 0:
                    self.assertAttemptDiffs(response.data.get("attemptlogs"))
                else:
                    for attempt_log in response.data.get("attemptlogs"):
                        self.assertEqual(attempt_log["diff"], {"correct": None})

    def test_diff_no_attempts_first_try(self):
        user_index = 2
        try_index = 0
        user_try = self.user_tries[user_index][try_index]
        user_try.attemptlogs.all().delete()
        self.client.force_login(self.users[user_index])
        response = self.client.get(
            reverse("kolibri:core:masterylog-diff", kwargs={"pk": try_index}),
            data={
                "content": user_try.summarylog.content_id,
                "user": user_try.user_id,
                "complete": True,
                "quiz": True,
            },
        )
        diff = response.data.get("diff")
        self.assertEqual(diff["correct"], -3.0)

    def test_diff_no_attempts_second_try(self):
        user_index = 2
        try_index = 0
        user_try = self.user_tries[user_index][try_index + 1]
        user_try.attemptlogs.all().delete()
        self.client.force_login(self.users[user_index])
        response = self.client.get(
            reverse("kolibri:core:masterylog-diff", kwargs={"pk": try_index}),
            data={
                "content": user_try.summarylog.content_id,
                "user": user_try.user_id,
                "complete": True,
                "quiz": True,
            },
        )
        diff = response.data.get("diff")
        self.assertEqual(diff["correct"], 3.0)

    def _get_diff_with_null_time_spent(self, null_try_index):
        user_index = 2
        user_tries = self.user_tries[user_index]
        # Tries recorded before logger migration 0011 have a null time_spent
        MasteryLog.objects.filter(id=user_tries[null_try_index].id).update(
            time_spent=None
        )
        self.client.force_login(self.users[user_index])
        return self.client.get(
            reverse("kolibri:core:masterylog-diff", kwargs={"pk": 0}),
            data={
                "content": user_tries[0].summarylog.content_id,
                "user": user_tries[0].user_id,
                "complete": True,
                "quiz": True,
            },
        )

    def test_diff_previous_try_null_time_spent(self):
        response = self._get_diff_with_null_time_spent(null_try_index=1)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["diff"], {"correct": 0.0, "time_spent": None})

    def test_diff_target_try_null_time_spent(self):
        response = self._get_diff_with_null_time_spent(null_try_index=0)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["diff"], {"correct": 0.0, "time_spent": None})

    def test_diff_malformed_index_negative(self):
        user_tries = self.user_tries[2]
        self.client.force_login(self.users[2])
        response = self.client.get(
            reverse("kolibri:core:masterylog-diff", kwargs={"pk": -1}),
            data={
                "content": user_tries[0].summarylog.content_id,
                "user": user_tries[0].user_id,
                "complete": True,
                "quiz": True,
            },
        )
        self.assertEqual(response.status_code, 404)

    def test_diff_malformed_index_overflow(self):
        user_tries = self.user_tries[2]
        self.client.force_login(self.users[2])
        response = self.client.get(
            reverse(
                "kolibri:core:masterylog-diff",
                kwargs={"pk": "99999999999999999999"},
            ),
            data={
                "content": user_tries[0].summarylog.content_id,
                "user": user_tries[0].user_id,
                "complete": True,
                "quiz": True,
            },
        )
        self.assertEqual(response.status_code, 404)

    def test_diff_malformed_index_non_integer(self):
        user_tries = self.user_tries[2]
        self.client.force_login(self.users[2])
        response = self.client.get(
            reverse("kolibri:core:masterylog-diff", kwargs={"pk": "abc"}),
            data={
                "content": user_tries[0].summarylog.content_id,
                "user": user_tries[0].user_id,
                "complete": True,
                "quiz": True,
            },
        )
        self.assertEqual(response.status_code, 404)


class MasteryLogRepeatedAttemptsQuizTestCase(EvaluationMixin, APITestCase):
    databases = "__all__"
    QUIZ = True
    MASTERY_LEVELS = (-1, -2)

    def setUp(self):
        self.user = self.users[0]
        self.try_items = self.items[self.content_ids[0]]
        now = timezone.now()
        self.previous_try = self._create_try(
            0,
            True,
            now + datetime.timedelta(hours=1),
            mastery_level=self.MASTERY_LEVELS[0],
        )
        self._create_attempt_before(self.previous_try, self.try_items[0], 0)
        self.current_try = self._create_try(
            0,
            True,
            now + datetime.timedelta(hours=3),
            mastery_level=self.MASTERY_LEVELS[1],
        )
        self._create_attempt_after(self.current_try, self.try_items[0], 0)
        self.client.force_login(self.user)

    def _get(self, url):
        return self.client.get(
            url,
            data={
                "content": self.content_ids[0],
                "user": self.user.id,
                "complete": True,
                "quiz": self.QUIZ,
            },
        )

    def test_list_counts_each_item_once(self):
        response = self._get(reverse("kolibri:core:masterylog-list"))
        self.assertEqual(
            [
                (self.current_try.id, 2),
                (self.previous_try.id, 3),
            ],
            [(log["id"], log["correct"]) for log in response.data[:2]],
        )

    def test_diff_counts_each_item_once(self):
        response = self._get(reverse("kolibri:core:masterylog-diff", kwargs={"pk": 0}))
        self.assertEqual(2, response.data["correct"])
        self.assertEqual(-1, response.data["diff"]["correct"])

    def test_list_adds_partial_credit(self):
        self._create_attempt_after(self.current_try, self.try_items[1], 0.5)
        response = self._get(reverse("kolibri:core:masterylog-list"))
        self.assertEqual(1.5, response.data[0]["correct"])


class MasteryLogRepeatedAttemptsExerciseTestCase(
    MasteryLogRepeatedAttemptsQuizTestCase
):
    QUIZ = False
    MASTERY_LEVELS = (1, 2)


class TotalContentProgressViewSetTest(APITestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        cls.facility = FacilityFactory.create()
        # provision device to pass the setup_wizard middleware check
        provision_device()
        cls.user1 = FacilityUserFactory.create(facility=cls.facility)
        cls.summary_logs = [
            ContentSummaryLogFactory.create(
                user=cls.user1,
                content_id=uuid.uuid4().hex,
                channel_id="6199dde695db4ee4ab392222d5af1e5c",
            )
            for _ in range(3)
        ]

    def test_summary_logs_only_no_complete(self):
        self.client.force_login(self.user1)
        response = self.client.get(
            reverse("kolibri:core:userprogress-detail", kwargs={"pk": self.user1.id}),
        )
        self.assertEqual(response.data["progress"], 0)

    def test_summary_logs_only_some_complete(self):
        log = self.summary_logs[0]
        log.progress = 1.0
        log.save()
        self.client.force_login(self.user1)
        response = self.client.get(
            reverse("kolibri:core:userprogress-detail", kwargs={"pk": self.user1.id}),
        )
        self.assertEqual(response.data["progress"], 1)

    def test_summary_logs_all_some_complete(self):
        ContentSummaryLog.objects.all().update(progress=1.0)
        self.client.force_login(self.user1)
        response = self.client.get(
            reverse("kolibri:core:userprogress-detail", kwargs={"pk": self.user1.id}),
        )
        self.assertEqual(response.data["progress"], 3)

    def test_mastery_logs_no_complete(self):
        MasteryLog.objects.create(
            summarylog=self.summary_logs[0],
            mastery_level=1,
            user=self.user1,
            start_timestamp=local_now(),
        )
        self.client.force_login(self.user1)
        response = self.client.get(
            reverse("kolibri:core:userprogress-detail", kwargs={"pk": self.user1.id}),
        )
        self.assertEqual(response.data["progress"], 0)

    def test_mastery_logs_no_complete_conflict_with_summarylog(self):
        MasteryLog.objects.create(
            summarylog=self.summary_logs[0],
            mastery_level=1,
            user=self.user1,
            start_timestamp=local_now(),
        )
        self.summary_logs[0].complete = True
        self.summary_logs[0].save()
        self.client.force_login(self.user1)
        response = self.client.get(
            reverse("kolibri:core:userprogress-detail", kwargs={"pk": self.user1.id}),
        )
        self.assertEqual(response.data["progress"], 0)

    def test_mastery_log_complete_conflict_with_summarylog(self):
        MasteryLog.objects.create(
            summarylog=self.summary_logs[0],
            mastery_level=1,
            user=self.user1,
            start_timestamp=local_now(),
            complete=True,
        )
        self.client.force_login(self.user1)
        response = self.client.get(
            reverse("kolibri:core:userprogress-detail", kwargs={"pk": self.user1.id}),
        )
        self.assertEqual(response.data["progress"], 1)

    def test_mastery_logs_all_summarylog_complete_one_masterylog_complete(self):
        MasteryLog.objects.create(
            summarylog=self.summary_logs[0],
            mastery_level=1,
            user=self.user1,
            start_timestamp=local_now(),
            complete=True,
        )
        ContentSummaryLog.objects.all().update(progress=1.0)
        self.client.force_login(self.user1)
        response = self.client.get(
            reverse("kolibri:core:userprogress-detail", kwargs={"pk": self.user1.id}),
        )
        self.assertEqual(response.data["progress"], 3)

    def test_mastery_logs_all_summarylog_complete_three_masterylog_complete_one_incomplete(
        self,
    ):
        MasteryLog.objects.create(
            summarylog=self.summary_logs[0],
            mastery_level=1,
            user=self.user1,
            start_timestamp=local_now(),
        )
        for i in range(2, 5):
            MasteryLog.objects.create(
                summarylog=self.summary_logs[0],
                mastery_level=i,
                user=self.user1,
                start_timestamp=local_now(),
                complete=True,
            )
        ContentSummaryLog.objects.all().update(progress=1.0)
        self.client.force_login(self.user1)
        response = self.client.get(
            reverse("kolibri:core:userprogress-detail", kwargs={"pk": self.user1.id}),
        )
        self.assertEqual(response.data["progress"], 5)


class GenerateCSVLogRequestViewSetTestCase(APITestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        cls.facility = FacilityFactory.create()
        provision_device()
        cls.admin = FacilityUserFactory.create(facility=cls.facility)
        cls.facility.add_admin(cls.admin)

    def setUp(self):
        self.client.force_login(self.admin)
        self.url = reverse("kolibri:core:generatecsvlogrequest-list")

    def test_retrieve_out_of_range_id_returns_404(self):
        response = self.client.get(
            reverse(
                "kolibri:core:generatecsvlogrequest-detail",
                kwargs={"pk": "99999999999999999999"},
            )
        )
        self.assertEqual(response.status_code, 404)

    def test_update_out_of_range_id_returns_404(self):
        response = self.client.patch(
            reverse(
                "kolibri:core:generatecsvlogrequest-detail",
                kwargs={"pk": "99999999999999999999"},
            ),
            {},
            format="json",
        )
        self.assertEqual(response.status_code, 404)

    def test_destroy_out_of_range_id_returns_404(self):
        response = self.client.delete(
            reverse(
                "kolibri:core:generatecsvlogrequest-detail",
                kwargs={"pk": "99999999999999999999"},
            )
        )
        self.assertEqual(response.status_code, 404)

    def test_valid_request_with_dates(self):
        response = self.client.post(
            self.url,
            data={
                "facility": self.facility.id,
                "log_type": "summary",
                "selected_start_date": "2020-01-01T00:00:00Z",
                "selected_end_date": "2020-01-02T00:00:00Z",
            },
        )
        self.assertEqual(response.status_code, 201)
        log_request = GenerateCSVLogRequest.objects.get(
            log_type="summary", facility=self.facility
        )
        self.assertEqual(
            log_request.selected_start_date,
            datetime.datetime(2020, 1, 1, tzinfo=datetime.timezone.utc),
        )
        self.assertEqual(
            log_request.selected_end_date,
            datetime.datetime(2020, 1, 2, tzinfo=datetime.timezone.utc),
        )

    def test_valid_request_omitted_dates(self):
        response = self.client.post(
            self.url,
            data={
                "facility": self.facility.id,
                "log_type": "summary",
            },
        )
        self.assertEqual(response.status_code, 201)

    def test_valid_request_null_dates(self):
        response = self.client.post(
            self.url,
            data={
                "facility": self.facility.id,
                "log_type": "summary",
                "selected_start_date": None,
                "selected_end_date": None,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)

    def test_malformed_selected_start_date_garbage(self):
        response = self.client.post(
            self.url,
            data={
                "facility": self.facility.id,
                "log_type": "summary",
                "selected_start_date": "garbage",
            },
        )
        self.assertEqual(response.status_code, 400)

    def test_malformed_selected_start_date_integer(self):
        response = self.client.post(
            self.url,
            data={
                "facility": self.facility.id,
                "log_type": "summary",
                "selected_start_date": 5,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_malformed_selected_start_date_invalid_timezone(self):
        response = self.client.post(
            self.url,
            data={
                "facility": self.facility.id,
                "log_type": "summary",
                "selected_start_date": "2020-01-01 00:00:00(Mars/Base)",
            },
        )
        self.assertEqual(response.status_code, 400)

    def test_malformed_selected_start_date_date_only(self):
        response = self.client.post(
            self.url,
            data={
                "facility": self.facility.id,
                "log_type": "summary",
                "selected_start_date": "2020-01-01",
            },
        )
        self.assertEqual(response.status_code, 400)

    def test_malformed_selected_end_date_garbage(self):
        response = self.client.post(
            self.url,
            data={
                "facility": self.facility.id,
                "log_type": "summary",
                "selected_end_date": "garbage",
            },
        )
        self.assertEqual(response.status_code, 400)

    def test_malformed_selected_end_date_integer(self):
        response = self.client.post(
            self.url,
            data={
                "facility": self.facility.id,
                "log_type": "summary",
                "selected_end_date": 5,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_malformed_selected_end_date_invalid_timezone(self):
        response = self.client.post(
            self.url,
            data={
                "facility": self.facility.id,
                "log_type": "summary",
                "selected_end_date": "2020-01-01 00:00:00(Mars/Base)",
            },
        )
        self.assertEqual(response.status_code, 400)

    def test_malformed_selected_end_date_date_only(self):
        response = self.client.post(
            self.url,
            data={
                "facility": self.facility.id,
                "log_type": "summary",
                "selected_end_date": "2020-01-01",
            },
        )
        self.assertEqual(response.status_code, 400)
