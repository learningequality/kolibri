"""
Permissions tests on the logging models.
"""

import uuid

from django.test import TestCase

from kolibri.core.auth.models import KolibriAnonymousUser
from kolibri.core.auth.test.helpers import assert_filter_matches_object_check
from kolibri.core.auth.test.helpers import create_dummy_facility_data

from ..models import ContentSessionLog
from .factory_logger import ContentSessionLogFactory
from .factory_logger import ContentSummaryLogFactory
from .factory_logger import GenerateCSVLogRequestFactory
from .factory_logger import UserSessionLogFactory


class ContentSessionLogPermissionsTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.data = create_dummy_facility_data()
        cls.data["interaction_log"] = ContentSessionLogFactory.create(
            user=cls.data["learners_one_group"][0][0],
            content_id=uuid.uuid4().hex,
            channel_id=uuid.uuid4().hex,
        )

    def test_facilityadmin_sessionlog_permissions(self):
        self.assertTrue(
            self.data["facility_admin"].can_create_instance(
                self.data["interaction_log"]
            )
        )
        self.assertTrue(
            self.data["facility_admin"].can_read(self.data["interaction_log"])
        )
        self.assertTrue(
            self.data["facility_admin"].can_update(self.data["interaction_log"])
        )
        self.assertTrue(
            self.data["facility_admin"].can_delete(self.data["interaction_log"])
        )

    def test_coach_sessionlog_permissions(self):
        self.assertFalse(
            self.data["facility_coach"].can_create_instance(
                self.data["interaction_log"]
            )
        )
        self.assertTrue(
            self.data["facility_coach"].can_read(self.data["interaction_log"])
        )
        self.assertFalse(
            self.data["facility_coach"].can_update(self.data["interaction_log"])
        )
        self.assertFalse(
            self.data["facility_coach"].can_delete(self.data["interaction_log"])
        )

    def test_learner_sessionlog_permissions(self):
        learner = self.data["learners_one_group"][0][0]
        self.assertTrue(learner.can_create_instance(self.data["interaction_log"]))
        self.assertTrue(learner.can_read(self.data["interaction_log"]))
        self.assertTrue(learner.can_update(self.data["interaction_log"]))
        self.assertTrue(learner.can_delete(self.data["interaction_log"]))


class ContentSummaryLogPermissionsTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.data = create_dummy_facility_data()
        cls.data["summary_log"] = ContentSummaryLogFactory.create(
            user=cls.data["learners_one_group"][0][1],
            content_id=uuid.uuid4().hex,
            channel_id=uuid.uuid4().hex,
        )

    def test_facilityadmin_summarylog_permissions(self):
        self.assertTrue(
            self.data["facility_admin"].can_create_instance(self.data["summary_log"])
        )
        self.assertTrue(self.data["facility_admin"].can_read(self.data["summary_log"]))
        self.assertTrue(
            self.data["facility_admin"].can_update(self.data["summary_log"])
        )
        self.assertTrue(
            self.data["facility_admin"].can_delete(self.data["summary_log"])
        )

    def test_coach_summarylog_permissions(self):
        self.assertFalse(
            self.data["facility_coach"].can_create_instance(self.data["summary_log"])
        )
        self.assertTrue(self.data["facility_coach"].can_read(self.data["summary_log"]))
        self.assertFalse(
            self.data["facility_coach"].can_update(self.data["summary_log"])
        )
        self.assertFalse(
            self.data["facility_coach"].can_delete(self.data["summary_log"])
        )

    def test_learner_summarylog_permissions(self):
        learner = self.data["learners_one_group"][0][1]
        self.assertTrue(learner.can_create_instance(self.data["summary_log"]))
        self.assertTrue(learner.can_read(self.data["summary_log"]))
        self.assertTrue(learner.can_update(self.data["summary_log"]))
        self.assertTrue(learner.can_delete(self.data["summary_log"]))


class UserSessionLogPermissionsTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.data = create_dummy_facility_data()
        cls.data["session_log"] = UserSessionLogFactory.create(
            user=cls.data["learners_one_group"][1][1]
        )

    def test_facilityadmin_sessionlog_permissions(self):
        self.assertTrue(
            self.data["facility_admin"].can_create_instance(self.data["session_log"])
        )
        self.assertTrue(self.data["facility_admin"].can_read(self.data["session_log"]))
        self.assertTrue(
            self.data["facility_admin"].can_update(self.data["session_log"])
        )
        self.assertTrue(
            self.data["facility_admin"].can_delete(self.data["session_log"])
        )

    def test_coach_sessionlog_permissions(self):
        self.assertFalse(
            self.data["facility_coach"].can_create_instance(self.data["session_log"])
        )
        self.assertTrue(self.data["facility_coach"].can_read(self.data["session_log"]))
        self.assertFalse(
            self.data["facility_coach"].can_update(self.data["session_log"])
        )
        self.assertFalse(
            self.data["facility_coach"].can_delete(self.data["session_log"])
        )

    def test_learner_sessionlog_permissions(self):
        learner = self.data["learners_one_group"][1][1]
        self.assertTrue(learner.can_create_instance(self.data["session_log"]))
        self.assertTrue(learner.can_read(self.data["session_log"]))
        self.assertTrue(learner.can_update(self.data["session_log"]))
        self.assertTrue(learner.can_delete(self.data["session_log"]))


class GenerateCSVLogRequestPermissionsTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.data = create_dummy_facility_data()
        cls.data["log_request"] = GenerateCSVLogRequestFactory.create(
            facility=cls.data["facility"],
            log_type="summary",
        )

    def test_facility_admin_and_superuser_generatecsvlogrequest_permissions(self):
        """Facility admins and superusers can create, read, update, or delete CSV Log Requests"""
        for user in [
            self.data["superuser"],
            self.data["facility_admin"],
        ]:
            self.assertTrue(user.can_create_instance(self.data["log_request"]))
            self.assertTrue(user.can_read(self.data["log_request"]))
            self.assertTrue(user.can_update(self.data["log_request"]))
            self.assertTrue(user.can_delete(self.data["log_request"]))

    def test_facility_users_generatecsvlogrequest_permissions(self):
        """Facility coaches and members cannot create, read, update, or delete CSV Log Requests"""
        for user in [
            self.data["facility_coach"],
            self.data["learners_one_group"][0][1],
        ]:
            self.assertFalse(user.can_create_instance(self.data["log_request"]))
            self.assertFalse(user.can_read(self.data["log_request"]))
            self.assertFalse(user.can_update(self.data["log_request"]))
            self.assertFalse(user.can_delete(self.data["log_request"]))


class ContentSessionLogWriteFilterTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.data = create_dummy_facility_data()
        other_data = create_dummy_facility_data()
        cls.users = {
            "anonymous": KolibriAnonymousUser(),
            "superuser": cls.data["superuser"],
            "facility admin": cls.data["facility_admin"],
            "other facility admin": other_data["facility_admin"],
            "facility coach": cls.data["facility_coach"],
            "classroom coach": cls.data["classroom_coaches"][0],
            "learner": cls.data["learners_one_group"][0][0],
        }
        ContentSessionLogFactory.create(
            user=None,
            dataset=cls.data["dataset"],
            content_id=uuid.uuid4().hex,
            channel_id=uuid.uuid4().hex,
        )
        log_owners = [
            cls.data["facility_admin"],
            cls.data["learners_one_group"][0][0],
            cls.data["learners_one_group"][1][0],
            other_data["learners_one_group"][0][0],
        ]
        for user in log_owners:
            ContentSessionLogFactory.create(
                user=user,
                content_id=uuid.uuid4().hex,
                channel_id=uuid.uuid4().hex,
            )

    def test_updatable_filter_matches_can_update_for_user_logs(self):
        assert_filter_matches_object_check(
            self,
            self.users,
            ContentSessionLog.objects.filter(user__isnull=False),
            "filter_updatable",
            "can_update",
        )

    def test_anonymous_logs_are_not_bulk_updatable_without_admin_role(self):
        anonymous_logs = ContentSessionLog.objects.filter(user__isnull=True)
        for name, user in self.users.items():
            if name in ("superuser", "facility admin"):
                continue
            with self.subTest(user=name):
                self.assertFalse(user.filter_updatable(anonymous_logs).exists())

    def test_deletable_filter_matches_can_delete_for_user_logs(self):
        assert_filter_matches_object_check(
            self,
            self.users,
            ContentSessionLog.objects.filter(user__isnull=False),
            "filter_deletable",
            "can_delete",
        )
