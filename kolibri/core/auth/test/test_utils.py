import random
import uuid
from unittest import mock

from django.core.management.base import CommandError
from django.test import override_settings
from django.test import TestCase
from morango.models import Store
from morango.registry import syncable_models
from morango.sync.context import CompositeSessionContext
from morango.sync.context import LocalSessionContext
from morango.sync.context import NetworkSessionContext
from morango.sync.controller import MorangoProfileController
from rest_framework.exceptions import AuthenticationFailed

from kolibri.core import error_constants
from kolibri.core.auth.constants.morango_sync import PROFILE_FACILITY_DATA
from kolibri.core.auth.management import utils
from kolibri.core.auth.models import AdHocGroup
from kolibri.core.auth.models import Classroom
from kolibri.core.auth.models import FacilityUser
from kolibri.core.auth.models import LearnerGroup
from kolibri.core.auth.models import Membership
from kolibri.core.auth.sync_event_hook_utils import _local_event_handler
from kolibri.core.auth.test.test_api import ClassroomFactory
from kolibri.core.auth.test.test_api import FacilityFactory
from kolibri.core.auth.test.test_api import FacilityUserFactory
from kolibri.core.auth.test.test_api import LearnerGroupFactory
from kolibri.core.auth.utils.delete import get_delete_group_for_facility
from kolibri.core.auth.utils.migrate import fork_facility
from kolibri.core.auth.utils.migrate import merge_users
from kolibri.core.auth.utils.users import get_remote_user_info
from kolibri.core.auth.utils.users import get_remote_users_info
from kolibri.core.auth.utils.users import set_adhoc_learners
from kolibri.core.discovery.utils.network.errors import NetworkLocationConnectionFailure
from kolibri.core.discovery.utils.network.errors import NetworkLocationResponseFailure
from kolibri.core.discovery.utils.network.errors import ResourceGoneError
from kolibri.core.lessons.models import Lesson
from kolibri.core.lessons.models import LessonAssignment
from kolibri.core.logger import models as log_models
from kolibri.core.test.model_factory import ModelFactory
from kolibri.core.test.model_factory import sequence
from kolibri.utils.time_utils import local_now

from ..models import Facility


class GetFacilityTestCase(TestCase):
    """
    Tests getting facility or by ID.
    """

    @classmethod
    def setUpTestData(cls):
        cls.facility = Facility.objects.create(name="facility")

    def test_get_facility_with_id(self):
        self.assertEqual(
            self.facility, utils.get_facility(facility_id=self.facility.id)
        )

    def test_get_facility_with_non_existent_id(self):
        with self.assertRaisesRegex(CommandError, "does not exist"):
            utils.get_facility(facility_id=uuid.uuid4().hex)

    def test_get_facility_with_no_id(self):
        self.assertEqual(self.facility, utils.get_facility())

    def test_get_facility_multiple_facilities_noninteractive(self):
        Facility.objects.create(name="facility2")
        with self.assertRaisesRegex(CommandError, "multiple facilities"):
            utils.get_facility(noninteractive=True)

    @mock.patch("kolibri.core.auth.management.utils.input", return_value="3")
    def test_get_facility_multiple_facilities_interactive(self, input_mock):
        # Desired facility should be third item
        Facility.objects.create(name="a_facility")
        Facility.objects.create(name="b_facility")
        self.assertEqual(self.facility, utils.get_facility())

    def test_get_facility_multiple_facilities_interactive_invalid_choice(self):
        Facility.objects.create(name="facility2")
        for answer in ("0", "3", "abc"):
            with self.subTest(answer=answer):
                with mock.patch(
                    "kolibri.core.auth.management.utils.input", return_value=answer
                ):
                    with self.assertRaisesRegex(CommandError, "is not in the range"):
                        utils.get_facility()


class GetFacilityFailureTestCase(TestCase):
    def test_get_facility_no_facilities(self):
        with self.assertRaisesRegex(CommandError, "no facilities"):
            utils.get_facility()


class ContentSessionLogFactory(ModelFactory):
    model = log_models.ContentSessionLog
    _start_timestamp = local_now()

    @classmethod
    def field_defaults(cls):
        return {
            "user": FacilityUserFactory.create,
            "start_timestamp": cls._start_timestamp,
            "content_id": lambda: uuid.uuid4().hex,
            "channel_id": lambda: uuid.uuid4().hex,
            "progress": random.random,
        }


class ContentSummaryLogFactory(ModelFactory):
    model = log_models.ContentSummaryLog
    _start_timestamp = local_now()

    @classmethod
    def field_defaults(cls):
        return {
            "user": FacilityUserFactory.create,
            "start_timestamp": cls._start_timestamp,
            "content_id": lambda: uuid.uuid4().hex,
            "channel_id": lambda: uuid.uuid4().hex,
            "progress": random.random,
        }


class UserSessionLogFactory(ModelFactory):
    model = log_models.UserSessionLog

    @classmethod
    def field_defaults(cls):
        return {"user": FacilityUserFactory.create}


class MasteryLogFactory(ModelFactory):
    model = log_models.MasteryLog
    _start_timestamp = local_now()

    @classmethod
    def field_defaults(cls):
        return {
            "user": FacilityUserFactory.create,
            "summarylog": ContentSummaryLogFactory.create,
            "start_timestamp": cls._start_timestamp,
            "mastery_level": lambda: random.randint(1, 10),
        }


class AttemptLogFactory(ModelFactory):
    model = log_models.AttemptLog
    _start_timestamp = local_now()
    _end_timestamp = local_now()

    @classmethod
    def field_defaults(cls):
        return {
            "user": FacilityUserFactory.create,
            "masterylog": MasteryLogFactory.create,
            "sessionlog": ContentSessionLogFactory.create,
            "start_timestamp": cls._start_timestamp,
            "end_timestamp": cls._end_timestamp,
            "correct": False,
            "time_spent": random.random,
        }


class TeleportUserTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.facility = FacilityFactory.create()
        user = FacilityUserFactory.create(facility=cls.facility)

        sess_logs = []
        summ_logs = []

        for _ in range(3):
            sess_logs.append(
                ContentSessionLogFactory.create(
                    user=user,
                )
            )

            summ_logs.append(
                ContentSummaryLogFactory.create(
                    user=user,
                )
            )
        ex_csessl = ContentSessionLogFactory.create(
            user=user,
        )

        ex_csmlog = ContentSummaryLogFactory.create(
            user=user,
        )
        masterylog = MasteryLogFactory.create(user=user, summarylog=ex_csmlog)
        attemptlog = AttemptLogFactory.create(
            user=user, masterylog=masterylog, sessionlog=ex_csessl
        )
        usersessionlog = UserSessionLogFactory.create(user=user)

        sess_logs.append(ex_csessl)
        summ_logs.append(ex_csmlog)

        cls.user_1 = user
        cls.user_1_sess_logs = sess_logs
        cls.user_1_summ_logs = summ_logs
        cls.user_1_masterylog = masterylog
        cls.user_1_attemptlog = attemptlog
        cls.user_1_usersessionlog = usersessionlog

        cls.user_1_id = cls.user_1.id

        cls.user_2 = FacilityUserFactory.create(facility=cls.facility)

        merge_users(cls.user_1, cls.user_2)

    def test_masterylogs(self):
        self.assertEqual(
            log_models.MasteryLog.objects.filter(user=self.user_2).count(), 1
        )
        log = self.user_1_masterylog
        self.assertTrue(
            log_models.MasteryLog.objects.filter(
                summarylog__progress=log.summarylog.progress,
                user=self.user_2,
                mastery_level=log.mastery_level,
                summarylog__channel_id=log.summarylog.channel_id,
                summarylog__content_id=log.summarylog.content_id,
            ).exists()
        )

    def test_usersessionlogs(self):
        self.assertEqual(
            log_models.UserSessionLog.objects.filter(user=self.user_2).count(), 1
        )

    def test_attemptlogs(self):
        self.assertEqual(
            log_models.AttemptLog.objects.filter(user=self.user_2).count(), 1
        )
        log = self.user_1_attemptlog
        self.assertTrue(
            log_models.AttemptLog.objects.filter(
                masterylog__summarylog__progress=log.masterylog.summarylog.progress,
                user=self.user_2,
                time_spent=log.time_spent,
                masterylog__summarylog__channel_id=log.masterylog.summarylog.channel_id,
                masterylog__summarylog__content_id=log.masterylog.summarylog.content_id,
            ).exists()
        )
        for attempt_log in log_models.AttemptLog.objects.filter(user=self.user_2):
            for json_field in ("answer", "interaction_history"):
                self.assertNotIsInstance(getattr(attempt_log, json_field), (str,))

    def test_contentsessionlogs(self):
        self.assertEqual(
            log_models.ContentSessionLog.objects.filter(user=self.user_2).count(),
            len(self.user_1_sess_logs),
        )
        for log in self.user_1_sess_logs:
            self.assertTrue(
                log_models.ContentSessionLog.objects.filter(
                    progress=log.progress,
                    user=self.user_2,
                    content_id=log.content_id,
                    channel_id=log.channel_id,
                ).exists()
            )

    def test_contentsummarylogs(self):
        self.assertEqual(
            log_models.ContentSummaryLog.objects.filter(user=self.user_2).count(),
            len(self.user_1_summ_logs),
        )
        for log in self.user_1_summ_logs:
            self.assertTrue(
                log_models.ContentSummaryLog.objects.filter(
                    progress=log.progress,
                    user=self.user_2,
                    content_id=log.content_id,
                    channel_id=log.channel_id,
                ).exists()
            )


class TeleportUserTwiceTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.facility = FacilityFactory.create()
        i = 1
        user = FacilityUserFactory.create(facility=cls.facility)

        sess_logs = []
        summ_logs = []

        for _ in range(3):
            sess_logs.append(
                ContentSessionLogFactory.create(
                    user=user,
                )
            )

            summ_logs.append(
                ContentSummaryLogFactory.create(
                    user=user,
                )
            )
        ex_csessl = ContentSessionLogFactory.create(
            user=user,
        )

        ex_csmlog = ContentSummaryLogFactory.create(
            user=user,
        )
        masterylog = MasteryLogFactory.create(user=user, summarylog=ex_csmlog)
        attemptlog = AttemptLogFactory.create(
            user=user, masterylog=masterylog, sessionlog=ex_csessl
        )
        usersessionlog = UserSessionLogFactory.create(user=user)

        sess_logs.append(ex_csessl)
        summ_logs.append(ex_csmlog)

        setattr(cls, f"user_{i}", user)
        setattr(cls, f"user_{i}_sess_logs", sess_logs)
        setattr(cls, f"user_{i}_summ_logs", summ_logs)
        setattr(cls, f"user_{i}_masterylog", masterylog)
        setattr(cls, f"user_{i}_attemptlog", attemptlog)
        setattr(cls, f"user_{i}_usersessionlog", usersessionlog)

        cls.user_1_id = cls.user_1.id

        cls.user_2 = FacilityUserFactory.create(facility=cls.facility)

        merge_users(cls.user_1, cls.user_2)
        merge_users(cls.user_1, cls.user_2)

    def test_masterylogs(self):
        self.assertEqual(
            log_models.MasteryLog.objects.filter(user=self.user_2).count(), 1
        )
        log = self.user_1_masterylog
        self.assertTrue(
            log_models.MasteryLog.objects.filter(
                summarylog__progress=log.summarylog.progress,
                user=self.user_2,
                mastery_level=log.mastery_level,
                summarylog__channel_id=log.summarylog.channel_id,
                summarylog__content_id=log.summarylog.content_id,
            ).exists()
        )

    def test_usersessionlogs(self):
        self.assertEqual(
            log_models.UserSessionLog.objects.filter(user=self.user_2).count(), 1
        )

    def test_attemptlogs(self):
        self.assertEqual(
            log_models.AttemptLog.objects.filter(user=self.user_2).count(), 1
        )
        log = self.user_1_attemptlog
        self.assertTrue(
            log_models.AttemptLog.objects.filter(
                masterylog__summarylog__progress=log.masterylog.summarylog.progress,
                user=self.user_2,
                time_spent=log.time_spent,
                masterylog__summarylog__channel_id=log.masterylog.summarylog.channel_id,
                masterylog__summarylog__content_id=log.masterylog.summarylog.content_id,
            ).exists()
        )

    def test_contentsessionlogs(self):
        self.assertEqual(
            log_models.ContentSessionLog.objects.filter(user=self.user_2).count(),
            len(self.user_1_sess_logs),
        )
        for log in self.user_1_sess_logs:
            self.assertTrue(
                log_models.ContentSessionLog.objects.filter(
                    progress=log.progress,
                    user=self.user_2,
                    content_id=log.content_id,
                    channel_id=log.channel_id,
                ).exists()
            )

    def test_contentsummarylogs(self):
        self.assertEqual(
            log_models.ContentSummaryLog.objects.filter(user=self.user_2).count(),
            len(self.user_1_summ_logs),
        )
        for log in self.user_1_summ_logs:
            self.assertTrue(
                log_models.ContentSummaryLog.objects.filter(
                    progress=log.progress,
                    user=self.user_2,
                    content_id=log.content_id,
                    channel_id=log.channel_id,
                ).exists()
            )


class MergeUsersTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.facility = FacilityFactory.create()
        content_identifiers = [(uuid.uuid4().hex, uuid.uuid4().hex) for i in range(3)]
        ex_identifiers = (uuid.uuid4().hex, uuid.uuid4().hex)
        for i in range(1, 3):
            user = FacilityUserFactory.create(facility=cls.facility)

            sess_logs = []
            summ_logs = []

            for channel_id, content_id in content_identifiers:
                sess_logs.append(
                    ContentSessionLogFactory.create(
                        user=user,
                        channel_id=channel_id,
                        content_id=content_id,
                    )
                )

                summ_logs.append(
                    ContentSummaryLogFactory.create(
                        user=user,
                        channel_id=channel_id,
                        content_id=content_id,
                    )
                )
            channel_id, content_id = ex_identifiers
            ex_csessl = ContentSessionLogFactory.create(
                user=user,
                channel_id=channel_id,
                content_id=content_id,
            )

            ex_csmlog = ContentSummaryLogFactory.create(
                user=user,
                channel_id=channel_id,
                content_id=content_id,
            )
            masterylog = MasteryLogFactory.create(
                user=user, summarylog=ex_csmlog, mastery_level=1
            )
            attemptlog = AttemptLogFactory.create(
                user=user, masterylog=masterylog, sessionlog=ex_csessl
            )
            usersessionlog = UserSessionLogFactory.create(user=user)

            sess_logs.append(ex_csessl)
            summ_logs.append(ex_csmlog)

            setattr(cls, f"user_{i}", user)
            setattr(cls, f"user_{i}_sess_logs", sess_logs)
            setattr(cls, f"user_{i}_summ_logs", summ_logs)
            setattr(cls, f"user_{i}_masterylog", masterylog)
            setattr(cls, f"user_{i}_attemptlog", attemptlog)
            setattr(cls, f"user_{i}_usersessionlog", usersessionlog)

        cls.user_1_id = cls.user_1.id
        cls.user_1.birth_year = "1984"
        cls.user_1.id_number = "101"
        cls.user_1.save()
        cls.user_2.id_number = "13"
        cls.user_2.save()
        merge_users(cls.user_1, cls.user_2)

    def test_user_data_after_merge(self):
        self.user_2.refresh_from_db()
        self.assertEqual(self.user_2.birth_year, "1984")
        self.assertEqual(self.user_2.id_number, "13")

    def test_masterylogs(self):
        self.assertEqual(
            log_models.MasteryLog.objects.filter(user=self.user_2).count(), 1
        )
        log = self.user_2_masterylog
        self.assertTrue(
            log_models.MasteryLog.objects.filter(
                summarylog__progress=log.summarylog.progress,
                user=self.user_2,
                mastery_level=log.mastery_level,
                summarylog__channel_id=log.summarylog.channel_id,
                summarylog__content_id=log.summarylog.content_id,
            ).exists()
        )

    def test_usersessionlogs(self):
        self.assertEqual(
            log_models.UserSessionLog.objects.filter(user=self.user_2).count(), 2
        )

    def test_attemptlogs(self):
        self.assertEqual(
            log_models.AttemptLog.objects.filter(user=self.user_2).count(), 2
        )
        log = self.user_1_attemptlog
        self.assertTrue(
            log_models.AttemptLog.objects.filter(
                masterylog__summarylog__progress=self.user_2_attemptlog.masterylog.summarylog.progress,
                user=self.user_2,
                time_spent=log.time_spent,
                masterylog__summarylog__channel_id=log.masterylog.summarylog.channel_id,
                masterylog__summarylog__content_id=log.masterylog.summarylog.content_id,
            ).exists()
        )

    def test_contentsessionlogs(self):
        self.assertEqual(
            log_models.ContentSessionLog.objects.filter(user=self.user_2).count(),
            len(self.user_1_sess_logs) + len(self.user_2_sess_logs),
        )
        for log in self.user_1_sess_logs:
            self.assertTrue(
                log_models.ContentSessionLog.objects.filter(
                    progress=log.progress,
                    user=self.user_2,
                    content_id=log.content_id,
                    channel_id=log.channel_id,
                ).exists()
            )

    def test_contentsummarylogs(self):
        self.assertEqual(
            log_models.ContentSummaryLog.objects.filter(user=self.user_2).count(),
            len(self.user_1_summ_logs),
        )
        for log in self.user_2_summ_logs:
            self.assertTrue(
                log_models.ContentSummaryLog.objects.filter(
                    progress=log.progress,
                    user=self.user_2,
                    content_id=log.content_id,
                    channel_id=log.channel_id,
                ).exists()
            )


class AdHocGroupFactory(ModelFactory):
    model = AdHocGroup
    _name = sequence("AdHoc Group #%d")

    @classmethod
    def field_defaults(cls):
        return {"name": cls._name}


class ForkFacilityTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.facility = FacilityFactory.create()
        content_identifiers = [(uuid.uuid4().hex, uuid.uuid4().hex) for i in range(3)]
        ex_identifiers = (uuid.uuid4().hex, uuid.uuid4().hex)
        cls.count = 2
        for _i in range(1, 1 + cls.count):
            user = FacilityUserFactory.create(facility=cls.facility)
            coach = FacilityUserFactory.create(facility=cls.facility)
            classroom = ClassroomFactory.create(parent=cls.facility)
            classroom.add_member(user)
            classroom.add_coach(coach)
            learnergroup = LearnerGroupFactory.create(parent=classroom)
            learnergroup.add_member(user)
            adhocgroup = AdHocGroupFactory.create(parent=classroom)
            adhocgroup.add_member(user)

            for channel_id, content_id in content_identifiers:
                ContentSessionLogFactory.create(
                    user=user,
                    channel_id=channel_id,
                    content_id=content_id,
                )

                ContentSummaryLogFactory.create(
                    user=user,
                    channel_id=channel_id,
                    content_id=content_id,
                )
            channel_id, content_id = ex_identifiers
            ex_csessl = ContentSessionLogFactory.create(
                user=user,
                channel_id=channel_id,
                content_id=content_id,
            )

            ex_csmlog = ContentSummaryLogFactory.create(
                user=user,
                channel_id=channel_id,
                content_id=content_id,
            )
            masterylog = MasteryLogFactory.create(
                user=user, summarylog=ex_csmlog, mastery_level=1
            )
            AttemptLogFactory.create(
                user=user, masterylog=masterylog, sessionlog=ex_csessl
            )
            UserSessionLogFactory.create(user=user)

        fork_facility(cls.facility)
        cls.new_facility = Facility.objects.exclude(id=cls.facility.id).get()
        cls.new_dataset_id = cls.new_facility.dataset_id

    def test_users_data_after_merge(self):
        self.assertEqual(
            FacilityUser.objects.filter(facility=self.new_facility).count(),
            self.count * 2,
        )
        for user in FacilityUser.objects.filter(facility=self.facility):
            self.assertTrue(
                FacilityUser.objects.filter(
                    facility=self.new_facility,
                    username=user.username,
                    full_name=user.full_name,
                ).exists()
            )

    def test_classrooms_after_merge(self):
        self.assertEqual(
            Classroom.objects.filter(dataset_id=self.new_dataset_id).count(), self.count
        )
        for classroom in Classroom.objects.filter(dataset_id=self.new_dataset_id):
            self.assertEqual(classroom.get_members().count(), 1)
            self.assertEqual(classroom.get_coaches().count(), 1)
            old_classroom = Classroom.objects.get(
                dataset_id=self.facility.dataset_id, name=classroom.name
            )
            self.assertEqual(
                old_classroom.get_members().first().username,
                classroom.get_members().first().username,
            )
            self.assertEqual(
                old_classroom.get_coaches().first().username,
                classroom.get_coaches().first().username,
            )

    def test_learnergroups_after_merge(self):
        self.assertEqual(
            LearnerGroup.objects.filter(dataset_id=self.new_dataset_id).count(),
            self.count,
        )
        for learnergroup in LearnerGroup.objects.filter(dataset_id=self.new_dataset_id):
            self.assertEqual(learnergroup.get_members().count(), 1)
            old_learnergroup = LearnerGroup.objects.get(
                dataset_id=self.facility.dataset_id, name=learnergroup.name
            )
            self.assertEqual(
                old_learnergroup.get_members().first().username,
                learnergroup.get_members().first().username,
            )

    def test_adhocgroups_after_merge(self):
        self.assertEqual(
            AdHocGroup.objects.filter(dataset_id=self.new_dataset_id).count(),
            self.count,
        )
        for adhocgroup in AdHocGroup.objects.filter(dataset_id=self.new_dataset_id):
            self.assertEqual(adhocgroup.get_members().count(), 1)
            old_adhocgroup = AdHocGroup.objects.get(
                dataset_id=self.facility.dataset_id, name=adhocgroup.name
            )
            self.assertEqual(
                old_adhocgroup.get_members().first().username,
                adhocgroup.get_members().first().username,
            )

    def test_masterylogs(self):
        self.assertEqual(
            log_models.MasteryLog.objects.filter(
                dataset_id=self.new_dataset_id
            ).count(),
            self.count,
        )

    def test_usersessionlogs(self):
        self.assertEqual(
            log_models.UserSessionLog.objects.filter(
                dataset_id=self.new_dataset_id
            ).count(),
            self.count,
        )

    def test_attemptlogs(self):
        self.assertEqual(
            log_models.AttemptLog.objects.filter(
                dataset_id=self.new_dataset_id
            ).count(),
            self.count,
        )
        for attempt_log in log_models.AttemptLog.objects.filter(
            dataset_id=self.new_dataset_id
        ):
            for json_field in ("answer", "interaction_history"):
                self.assertNotIsInstance(getattr(attempt_log, json_field), (str,))

    def test_contentsessionlogs(self):
        self.assertEqual(
            log_models.ContentSessionLog.objects.filter(
                dataset_id=self.new_dataset_id
            ).count(),
            self.count * 4,
        )

    def test_contentsummarylogs(self):
        self.assertEqual(
            log_models.ContentSummaryLog.objects.filter(
                dataset_id=self.new_dataset_id
            ).count(),
            self.count * 4,
        )


class TestDeleteFacilityDeletesAllFacilityModels(TestCase):
    def test_deletion_inclusion(self):
        facility = FacilityFactory.create()
        all_facility_models = set(syncable_models.get_models("facilitydata"))
        delete_group = get_delete_group_for_facility(facility)
        all_deleted_models = {qs.model for qs in delete_group.get_querysets()}
        self.assertTrue(all_deleted_models.issuperset(all_facility_models))


class TestLocalEventHandler(TestCase):
    def setUp(self):
        self.mock_method = mock.Mock()

        # Wrap the mock method in a regular function to avoid functools complaining about
        # trying to wrap a mock object
        def method(*args, **kwargs):
            self.mock_method(*args, **kwargs)

        self.method = method

    def test_local_event_handler_local_context(self):
        """
        Test that the local event handler calls the wrapped method when there is a local session context
        """
        context = LocalSessionContext()
        context.sync_session = mock.Mock()
        _local_event_handler(self.method)(context)
        self.mock_method.assert_called_once()

    def test_local_event_handler_composite_context(self):
        """
        Test that the local event handler calls the wrapped method when there is a local session context
        """
        local_context = LocalSessionContext()
        network_context = NetworkSessionContext(mock.Mock())
        context = CompositeSessionContext([network_context, local_context])
        local_context.sync_session = mock.Mock()
        _local_event_handler(self.method)(context)
        self.mock_method.assert_called_once()

    def test_local_event_handler_composite_context_no_local_child(self):
        """
        Test that the local event handler calls the wrapped method when there is a local session context
        """
        network_context1 = NetworkSessionContext(mock.Mock())
        network_context2 = NetworkSessionContext(mock.Mock())
        context = CompositeSessionContext([network_context1, network_context2])
        _local_event_handler(self.method)(context)
        self.mock_method.assert_not_called()


class GetRemoteUserInfoErrorPathsTestCase(TestCase):
    """
    Tests error handling in get_remote_user_info for different failure types.
    """

    def setUp(self):
        self.client = mock.Mock()
        self.facility_id = "test-facility-id"
        self.admin_username = "admin"
        self.admin_password = "password"
        self.user_id = "test-user-id"

    def _call(self):
        return get_remote_user_info(
            self.client,
            self.facility_id,
            self.admin_username,
            self.admin_password,
            self.user_id,
        )

    def test_connection_failure_raises_resource_gone(self):
        self.client.get.side_effect = NetworkLocationConnectionFailure("unreachable")
        with self.assertRaises(ResourceGoneError):
            self._call()

    def test_response_failure_401_raises_authentication_failed(self):
        response = mock.Mock(status_code=401)
        self.client.get.side_effect = NetworkLocationResponseFailure(
            "auth failed", response=response
        )
        with self.assertRaises(AuthenticationFailed):
            self._call()

    def test_response_failure_403_raises_authentication_failed(self):
        response = mock.Mock(status_code=403)
        self.client.get.side_effect = NetworkLocationResponseFailure(
            "forbidden", response=response
        )
        with self.assertRaises(AuthenticationFailed):
            self._call()

    def test_response_failure_500_raises_resource_gone(self):
        response = mock.Mock(status_code=500)
        self.client.get.side_effect = NetworkLocationResponseFailure(
            "server error", response=response
        )
        with self.assertRaises(ResourceGoneError):
            self._call()


class GetRemoteUsersInfoErrorPathsTestCase(TestCase):
    """
    Tests error handling in get_remote_users_info for different failure types.
    """

    def setUp(self):
        self.client = mock.Mock()
        self.facility_id = "test-facility-id"
        self.username = "testuser"

    def _call(self, password="testpassword"):
        return get_remote_users_info(
            "http://test.example.com",
            self.facility_id,
            self.username,
            password,
            client=self.client,
        )

    def _remote_user(self, username):
        return {
            "id": uuid.uuid4().hex,
            "username": username,
            "full_name": username.title(),
            "facility": uuid.uuid4().hex,
            "is_superuser": False,
            "id_number": "",
            "gender": "",
            "birth_year": "",
            "roles": [],
        }

    def _set_response(self, payload):
        self.client.get.return_value.json.return_value = payload

    def test_connection_failure_raises_resource_gone(self):
        self.client.get.side_effect = NetworkLocationConnectionFailure("unreachable")
        with self.assertRaises(ResourceGoneError):
            self._call()

    def test_response_failure_with_password_raises_authentication_failed(self):
        response = mock.Mock(status_code=401)
        self.client.get.side_effect = NetworkLocationResponseFailure(
            "auth failed", response=response
        )
        with self.assertRaises(AuthenticationFailed):
            self._call(password="wrongpassword")

    def test_empty_remote_user_list_raises_authentication_failed(self):
        self._set_response([])
        with self.assertRaises(AuthenticationFailed) as cm:
            self._call()
        self.assertEqual(cm.exception.detail.code, error_constants.INVALID_USERNAME)

    def test_username_is_matched_case_insensitively(self):
        user = self._remote_user(self.username.upper())
        self._set_response([user, self._remote_user("bob")])
        self.assertEqual(self._call()["user"], user)

    def test_invalid_entry_is_dropped_from_the_user_list(self):
        user = self._remote_user(self.username)
        self._set_response([user, "not a dict"])
        info = self._call()
        self.assertEqual(info["users"], [user])
        self.assertEqual(info["user"], user)


@override_settings(MORANGO_TEST_POSTGRESQL=True)
class SetAdhocLearnersSyncTestCase(TestCase):
    def setUp(self):
        facility = FacilityFactory.create()
        classroom = ClassroomFactory.create(parent=facility)
        self.coach = FacilityUserFactory.create(facility=facility)
        self.learner = FacilityUserFactory.create(facility=facility)
        self.other_learner = FacilityUserFactory.create(facility=facility)
        self.lesson = Lesson.objects.create(
            title="Lesson", collection=classroom, created_by=self.coach
        )
        self.set_learners(self.learner, self.other_learner)
        self.other_membership_id = Membership.objects.get(user=self.other_learner).id
        MorangoProfileController(PROFILE_FACILITY_DATA).serialize_into_store()
        self.set_learners(self.learner)

    def set_learners(self, *learners):
        set_adhoc_learners(
            self.lesson, learners, LessonAssignment, "lesson", self.coach
        )

    def test_removed_membership_serializes_as_deleted(self):
        MorangoProfileController(PROFILE_FACILITY_DATA).serialize_into_store()
        self.assertTrue(Store.objects.get(id=self.other_membership_id).deleted)

    def test_readded_membership_serializes_as_present(self):
        self.set_learners(self.learner, self.other_learner)
        MorangoProfileController(PROFILE_FACILITY_DATA).serialize_into_store()
        self.assertFalse(Store.objects.get(id=self.other_membership_id).deleted)
