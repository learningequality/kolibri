import sqlite3
import uuid
from datetime import timedelta
from unittest.mock import patch

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from le_utils.constants import content_kinds
from le_utils.constants import exercises
from le_utils.constants import modalities
from rest_framework.test import APITestCase

from kolibri.core.auth.test.helpers import create_superuser
from kolibri.core.auth.test.helpers import DUMMY_PASSWORD
from kolibri.core.auth.test.helpers import provision_device
from kolibri.core.auth.test.test_api import ClassroomFactory
from kolibri.core.auth.test.test_api import FacilityFactory
from kolibri.core.auth.test.test_utils import AttemptLogFactory
from kolibri.core.auth.test.test_utils import MasteryLogFactory
from kolibri.core.content.models import ContentNode
from kolibri.core.courses.models import CourseSession
from kolibri.core.courses.models import CourseSessionAssignment
from kolibri.core.courses.models import TestType
from kolibri.core.courses.models import UnitTestAssignment
from kolibri.core.exams.models import Exam
from kolibri.core.exams.models import ExamAssignment
from kolibri.core.lessons.models import Lesson
from kolibri.core.lessons.models import LessonAssignment
from kolibri.core.logger.models import AttemptLog
from kolibri.core.logger.models import ContentSummaryLog
from kolibri.core.logger.models import ExamAttemptLog
from kolibri.core.logger.models import ExamLog
from kolibri.core.logger.models import MasteryLog
from kolibri.core.logger.test.factory_logger import ContentSessionLogFactory
from kolibri.core.logger.test.factory_logger import ContentSummaryLogFactory
from kolibri.core.logger.test.factory_logger import FacilityUserFactory
from kolibri.core.logger.utils.exam_log_migration import migrate_from_exam_logs
from kolibri.core.logger.utils.pre_post_test import get_synthetic_content_id
from kolibri.core.notifications.api import _get_coach_lesson_dict
from kolibri.core.notifications.api import batch_process_attemptlogs
from kolibri.core.notifications.api import batch_process_examlogs
from kolibri.core.notifications.api import batch_process_masterylogs_for_quizzes
from kolibri.core.notifications.api import batch_process_summarylogs
from kolibri.core.notifications.api import create_examlog
from kolibri.core.notifications.api import create_notification
from kolibri.core.notifications.api import create_summarylog
from kolibri.core.notifications.api import exist_exam_completed_notification
from kolibri.core.notifications.api import exist_exam_notification
from kolibri.core.notifications.api import exist_examattempt_notification
from kolibri.core.notifications.api import finish_lesson_resource
from kolibri.core.notifications.api import get_assignments
from kolibri.core.notifications.api import get_course_session_context
from kolibri.core.notifications.api import NEEDS_HELP_NOTIFICATION_THRESHOLD
from kolibri.core.notifications.api import parse_attemptslog
from kolibri.core.notifications.api import parse_examlog
from kolibri.core.notifications.api import parse_summarylog
from kolibri.core.notifications.api import quiz_answered_notification
from kolibri.core.notifications.api import quiz_completed_notification
from kolibri.core.notifications.api import quiz_started_notification
from kolibri.core.notifications.api import start_lesson_resource
from kolibri.core.notifications.models import HelpReason
from kolibri.core.notifications.models import LearnerProgressNotification
from kolibri.core.notifications.models import NotificationEventType
from kolibri.core.notifications.models import NotificationObjectType
from kolibri.utils.time_utils import local_now


class NotificationsAPITestCase(APITestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(self):
        provision_device()
        self.facility = FacilityFactory.create()
        self.superuser = create_superuser(self.facility)
        _get_coach_lesson_dict.cache_clear()
        exist_exam_notification.cache_clear()
        exist_exam_completed_notification.cache_clear()
        exist_examattempt_notification.cache_clear()
        self.user1 = FacilityUserFactory.create(facility=self.facility)
        self.user2 = FacilityUserFactory.create(facility=self.facility)
        # create classroom, learner group, add user1
        self.classroom = ClassroomFactory.create(parent=self.facility)
        self.classroom.add_member(self.user1)

        self.channel_id = "15f32edcec565396a1840c5413c92450"
        self.lesson_id = "15f32edcec565396a1840c5413c92452"
        self.content_ids = [
            "15f32edcec565396a1840c5413c92451",
            "15f32edcec565396a1840c5413c92452",
        ]
        self.contentnode_ids = [
            "25f32edcec565396a1840c5413c92451",
            "25f32edcec565396a1840c5413c92452",
        ]
        self.node_1 = ContentNode.objects.create(
            title="Node 1",
            available=True,
            id=self.contentnode_ids[0],
            content_id=self.content_ids[0],
            channel_id=self.channel_id,
            kind=content_kinds.EXERCISE,
        )
        self.node_2 = ContentNode.objects.create(
            title="Node 2",
            available=True,
            id=self.contentnode_ids[1],
            content_id=self.content_ids[1],
            channel_id=self.channel_id,
            kind=content_kinds.EXERCISE,
        )
        self.lesson = Lesson.objects.create(
            id=self.lesson_id,
            title="My Lesson",
            is_active=True,
            created_by=self.superuser,
            collection=self.classroom,
            resources=[
                {
                    "contentnode_id": self.node_1.id,
                    "content_id": self.node_1.content_id,
                    "channel_id": self.channel_id,
                },
                {
                    "contentnode_id": self.node_2.id,
                    "content_id": self.node_2.content_id,
                    "channel_id": self.channel_id,
                },
            ],
        )

        self.assignment_1 = LessonAssignment.objects.create(
            lesson=self.lesson, assigned_by=self.superuser, collection=self.classroom
        )

        self.exam = Exam.objects.create(
            title="title",
            question_count=1,
            active=True,
            collection=self.classroom,
            creator=self.superuser,
        )
        self.assignment = ExamAssignment.objects.create(
            exam=self.exam, collection=self.classroom, assigned_by=self.superuser
        )
        self.summarylog1 = ContentSummaryLogFactory.create(
            user=self.user1,
            content_id=self.node_1.content_id,
            channel_id=self.channel_id,
        )

        self.summarylog2 = ContentSummaryLogFactory.create(
            user=self.user1,
            content_id=self.node_2.content_id,
            channel_id=self.channel_id,
            kind=content_kinds.EXERCISE,
        )

    def _create_mock_attemptlog(self, sessionlog=None, masterylog=None):
        if sessionlog is None:
            sessionlog = ContentSessionLogFactory(
                user=self.user1,
                content_id=uuid.uuid4().hex,
                channel_id=uuid.uuid4().hex,
            )

        now = local_now()
        if masterylog is None:
            masterylog = MasteryLog.objects.create(
                summarylog=self.summarylog1,
                user=self.user1,
                start_timestamp=now,
                mastery_level=1,
                complete=True,
            )

        return AttemptLog.objects.create(
            masterylog=masterylog,
            sessionlog=sessionlog,
            user=self.user1,
            start_timestamp=now,
            end_timestamp=now + timedelta(seconds=10),
            time_spent=1.0,
            complete=True,
            correct=1,
            hinted=False,
            error=False,
            interaction_history=[{"type": "answer", "correct": 0}],
        )

    def test_get_assignments(self):
        # user2 has no classroom assigned, thus no lessons:
        summarylog = ContentSummaryLogFactory.create(
            user=self.user2,
            content_id=self.node_1.content_id,
            channel_id=self.channel_id,
        )
        lessons = get_assignments(self.user2, summarylog, attempt=False)
        assert lessons == []
        # user1 has one lesson:
        lessons = get_assignments(self.user1, self.summarylog1, attempt=False)
        assert len(lessons) > 0
        assert isinstance(lessons[0][0], dict)
        assert "assignment_collections" in lessons[0][0]
        # being the node an Exercise, it should be available for attempts:
        lessons = get_assignments(self.user1, self.summarylog1, attempt=True)
        assert len(lessons) > 0

    def test_create_notification(self):
        notification = create_notification(
            NotificationObjectType.Quiz,
            NotificationEventType.Completed,
            self.user1.id,
            self.classroom.id,
        )
        assert str(notification) == "Quiz - Completed"
        assert notification.user_id == self.user1.id

    @patch("kolibri.core.notifications.api.save_notifications")
    def test_parse_summarylog_doesnt_save_notifications(self, save_notifications):
        # Test not save notifications if progress is less than 1
        self.summarylog1.progress = 0
        parse_summarylog(self.summarylog1)
        assert save_notifications.called is False

    @patch("kolibri.core.notifications.api.create_notification")
    @patch("kolibri.core.notifications.api.save_notifications")
    def test_parse_summarylog_save_completed_resource_notification(
        self, save_notifications, create_notification
    ):
        # Test save notifications if progress is 1
        self.summarylog1.progress = 1.0
        self.summarylog1.completion_timestamp = local_now()
        parse_summarylog(self.summarylog1)
        assert save_notifications.called
        create_notification.assert_called_once_with(
            NotificationObjectType.Resource,
            NotificationEventType.Completed,
            self.user1.id,
            self.classroom.id,
            assignment_collections=[self.classroom.id],
            contentnode_id=self.node_1.id,
            lesson_id=self.lesson.id,
            timestamp=self.summarylog1.completion_timestamp,
            course_session_id=None,
        )

    @patch("kolibri.core.notifications.api.create_notification")
    def test_parse_summarylog_not_save_completed_lesson_notification(
        self, create_notification
    ):
        self.summarylog1.progress = 1.0
        parse_summarylog(self.summarylog1)

        # dont save completed lesson if there are more resources to complete
        notifications = create_notification.call_args_list
        assert not any(
            (
                call[1] == NotificationEventType.Completed
                and call[0] == NotificationObjectType.Lesson
            )
            for call in notifications
        )

    @patch("kolibri.core.notifications.api.create_notification")
    @patch("kolibri.core.notifications.api.save_notifications")
    def test_parse_summarylog_save_completed_lesson_notification(
        self, save_notifications, create_notification
    ):
        self.summarylog1.progress = 1.0
        self.summarylog1.completion_timestamp = local_now() + timedelta(seconds=2)
        self.summarylog1.end_timestamp = local_now() + timedelta(seconds=5)
        self.summarylog1.save()
        parse_summarylog(self.summarylog1)

        self.summarylog2.progress = 1.0
        self.summarylog2.completion_timestamp = local_now() + timedelta(seconds=7)
        self.summarylog2.end_timestamp = local_now() + timedelta(seconds=10)
        self.summarylog2.save()
        parse_summarylog(self.summarylog2)

        assert save_notifications.called
        create_notification.assert_any_call(
            NotificationObjectType.Lesson,
            NotificationEventType.Completed,
            self.user1.id,
            self.classroom.id,
            assignment_collections=[self.classroom.id],
            lesson_id=self.lesson.id,
            # End timestamp should be the latest completion time
            timestamp=self.summarylog2.completion_timestamp,
            course_session_id=None,
        )

    @patch("kolibri.core.notifications.api.create_notification")
    @patch("kolibri.core.notifications.api.save_notifications")
    def test_parse_summarylog_save_completed_lesson_notification_with_retry(
        self, save_notifications, create_notification
    ):
        self.summarylog1.progress = 1.0
        self.summarylog1.completion_timestamp = local_now() + timedelta(seconds=2)
        self.summarylog1.end_timestamp = local_now() + timedelta(seconds=5)
        self.summarylog1.save()
        MasteryLogFactory.create(
            summarylog=self.summarylog1,
            start_timestamp=self.summarylog1.start_timestamp,
            completion_timestamp=self.summarylog1.completion_timestamp,
            end_timestamp=self.summarylog1.end_timestamp,
            user=self.user1,
            mastery_level=1,
            complete=True,
        )
        parse_summarylog(self.summarylog1)

        # Student retried the exercise, and even with progress = 0, this should
        # be considered as completed
        self.summarylog1.progress = 0
        MasteryLogFactory.create(
            summarylog=self.summarylog1,
            start_timestamp=self.summarylog1.start_timestamp,
            user=self.user1,
            mastery_level=2,
            complete=False,
        )
        self.summarylog1.save()

        self.summarylog2.progress = 1.0
        self.summarylog2.completion_timestamp = local_now() + timedelta(seconds=7)
        self.summarylog2.end_timestamp = local_now() + timedelta(seconds=10)
        self.summarylog2.save()
        parse_summarylog(self.summarylog2)

        assert save_notifications.called
        create_notification.assert_any_call(
            NotificationObjectType.Lesson,
            NotificationEventType.Completed,
            self.user1.id,
            self.classroom.id,
            assignment_collections=[self.classroom.id],
            lesson_id=self.lesson.id,
            # End timestamp should be the latest completion time
            timestamp=self.summarylog2.completion_timestamp,
            course_session_id=None,
        )

    def test_parse_retry_summarylog_dont_update_resource_completed_notification(self):
        self.summarylog1.progress = 1.0
        self.summarylog1.completion_timestamp = local_now() + timedelta(seconds=2)
        self.summarylog1.end_timestamp = local_now() + timedelta(seconds=5)
        self.summarylog1.save()
        masterylog1 = MasteryLogFactory.create(
            summarylog=self.summarylog1,
            start_timestamp=self.summarylog1.start_timestamp,
            completion_timestamp=self.summarylog1.completion_timestamp,
            end_timestamp=self.summarylog1.end_timestamp,
            user=self.user1,
            mastery_level=1,
            complete=True,
        )

        parse_summarylog(self.summarylog1)

        # User tried again
        self.summarylog1.progress = 1.0
        self.summarylog1.completion_timestamp = local_now() + timedelta(seconds=2)
        self.summarylog1.end_timestamp = local_now() + timedelta(seconds=5)
        self.summarylog1.save()
        MasteryLogFactory.create(
            summarylog=self.summarylog1,
            start_timestamp=self.summarylog1.start_timestamp,
            completion_timestamp=self.summarylog1.completion_timestamp,
            end_timestamp=self.summarylog1.end_timestamp,
            user=self.user1,
            mastery_level=2,
            complete=True,
        )

        parse_summarylog(self.summarylog1)

        # Only one notification should be created with the first masterylog completion timestamp
        notifications = LearnerProgressNotification.objects.filter(
            notification_object=NotificationObjectType.Resource,
            notification_event=NotificationEventType.Completed,
            user_id=self.user1.id,
            classroom_id=self.classroom.id,
            assignment_collections=[self.classroom.id],
            contentnode_id=self.node_1.id,
            lesson_id=self.lesson.id,
        )
        assert notifications.count() == 1
        assert notifications[0].timestamp == masterylog1.completion_timestamp

    def test_parse_retry_summarylog_dont_update_lesson_completed_notification(self):
        self.summarylog1.progress = 1.0
        self.summarylog1.completion_timestamp = local_now() + timedelta(seconds=2)
        self.summarylog1.end_timestamp = local_now() + timedelta(seconds=5)
        self.summarylog1.save()
        MasteryLogFactory.create(
            summarylog=self.summarylog1,
            start_timestamp=self.summarylog1.start_timestamp,
            completion_timestamp=self.summarylog1.completion_timestamp,
            end_timestamp=self.summarylog1.end_timestamp,
            user=self.user1,
            complete=True,
        )

        parse_summarylog(self.summarylog1)

        self.summarylog2.progress = 1.0
        self.summarylog2.completion_timestamp = local_now() + timedelta(seconds=2)
        self.summarylog2.end_timestamp = local_now() + timedelta(seconds=5)
        self.summarylog2.save()
        masterylog2 = MasteryLogFactory.create(
            id=uuid.uuid4().hex,
            summarylog=self.summarylog2,
            start_timestamp=self.summarylog2.start_timestamp,
            completion_timestamp=self.summarylog2.completion_timestamp,
            end_timestamp=self.summarylog2.end_timestamp,
            user=self.user1,
            complete=True,
        )

        # Lesson completed with timestamp of summarylog2.completion_timestamp
        parse_summarylog(self.summarylog2)

        # User retried 2nd resource
        self.summarylog2.progress = 1.0
        self.summarylog2.completion_timestamp = local_now() + timedelta(seconds=2)
        self.summarylog2.end_timestamp = local_now() + timedelta(seconds=5)
        self.summarylog2.save()
        MasteryLogFactory.create(
            summarylog=self.summarylog2,
            start_timestamp=self.summarylog2.start_timestamp,
            completion_timestamp=self.summarylog2.completion_timestamp,
            end_timestamp=self.summarylog2.end_timestamp,
            user=self.user1,
            complete=True,
        )

        parse_summarylog(self.summarylog2)

        # Only one lesson completed notification should be created with the first masterylog completion timestamp
        # of the last resource completed
        notifications = LearnerProgressNotification.objects.filter(
            notification_object=NotificationObjectType.Lesson,
            notification_event=NotificationEventType.Completed,
            user_id=self.user1.id,
            classroom_id=self.classroom.id,
            assignment_collections=[self.classroom.id],
            lesson_id=self.lesson.id,
        )
        assert notifications.count() == 1
        assert notifications[0].timestamp == masterylog2.completion_timestamp

    @patch("kolibri.core.notifications.api.save_notifications")
    def test_finish_lesson_resource_doesnt_save_notifications(self, save_notifications):
        self.summarylog1.progress = 0
        finish_lesson_resource(self.summarylog1, self.node_1.id, self.lesson.id)
        assert save_notifications.called is False

    @patch("kolibri.core.notifications.api.save_notifications")
    def test_finish_lesson_resource_save_completed_notifications(
        self, save_notifications
    ):
        self.summarylog1.progress = 1.0
        self.summarylog1.save()
        finish_lesson_resource(self.summarylog1, self.node_1.id, self.lesson.id)
        assert save_notifications.called
        notification = save_notifications.call_args[0][0][0]
        assert notification.notification_object == NotificationObjectType.Resource
        assert notification.notification_event == NotificationEventType.Completed
        assert notification.lesson_id == self.lesson.id
        assert notification.contentnode_id == self.node_1.id

    @patch("kolibri.core.notifications.api.save_notifications")
    def test_create_summarylog(self, save_notifications):
        create_summarylog(self.summarylog1)
        assert save_notifications.called is True
        notification = save_notifications.call_args[0][0][0]
        assert notification.notification_object == NotificationObjectType.Resource
        assert notification.notification_event == NotificationEventType.Started

    @patch("kolibri.core.notifications.api.save_notifications")
    def test_create_summarylog_doesnt_save_notifications_if_exercise(
        self, save_notifications
    ):
        # Dont save notifications if the summarylog is an exercise
        self.summarylog2.kind = content_kinds.EXERCISE
        self.summarylog2.save()
        create_summarylog(self.summarylog2)
        assert save_notifications.called is False

    @patch("kolibri.core.notifications.api.create_notification")
    @patch("kolibri.core.notifications.api.save_notifications")
    def test_create_1st_resource_summarylog_create_lesson_started_notification(
        self, save_notifications, create_notification
    ):
        self.summarylog1.kind = content_kinds.DOCUMENT
        create_summarylog(self.summarylog1)

        assert save_notifications.called is True
        create_notification.assert_any_call(
            NotificationObjectType.Resource,
            NotificationEventType.Started,
            self.user1.id,
            self.classroom.id,
            assignment_collections=[self.classroom.id],
            contentnode_id=self.node_1.id,
            lesson_id=self.lesson.id,
            timestamp=self.summarylog1.start_timestamp,
            course_session_id=None,
        )
        create_notification.assert_any_call(
            NotificationObjectType.Lesson,
            NotificationEventType.Started,
            self.user1.id,
            self.classroom.id,
            assignment_collections=[self.classroom.id],
            lesson_id=self.lesson.id,
            timestamp=self.summarylog1.start_timestamp,
            course_session_id=None,
        )

    def test_create_2nd_resource_summarylog_doesnt_update_lesson_started_notification(
        self,
    ):
        self.summarylog1.start_timestamp = local_now()
        self.summarylog1.kind = content_kinds.DOCUMENT
        self.summarylog1.save()
        create_summarylog(self.summarylog1)

        self.summarylog2.start_timestamp = local_now() + timedelta(seconds=20)
        self.summarylog2.kind = content_kinds.DOCUMENT
        self.summarylog2.save()
        create_summarylog(self.summarylog2)

        # Only one lesson started notification should be created
        notifications = LearnerProgressNotification.objects.filter(
            notification_object=NotificationObjectType.Lesson,
            notification_event=NotificationEventType.Started,
            user_id=self.user1.id,
            classroom_id=self.classroom.id,
            assignment_collections=[self.classroom.id],
            lesson_id=self.lesson.id,
        )
        assert notifications.count() == 1
        # It should keep the timestamp of the first resource started
        assert notifications[0].timestamp == self.summarylog1.start_timestamp

    @patch("kolibri.core.notifications.api.save_notifications")
    def test_start_lesson_resource(self, save_notifications):
        start_lesson_resource(self.summarylog1, self.node_1.id, self.lesson.id)
        assert save_notifications.called is True

        # Check resource started
        notification = save_notifications.call_args[0][0][0]
        assert notification.notification_object == NotificationObjectType.Resource
        assert notification.notification_event == NotificationEventType.Started
        assert notification.timestamp == self.summarylog1.start_timestamp

        # As is the first started resource, it should create a lesson started notification
        notification = save_notifications.call_args[0][0][1]
        assert notification.notification_object == NotificationObjectType.Lesson
        assert notification.notification_event == NotificationEventType.Started
        assert notification.timestamp == self.summarylog1.start_timestamp

    @patch("kolibri.core.notifications.api.save_notifications")
    def test_parse_examlog(self, save_notifications):
        examlog = ExamLog.objects.create(exam=self.exam, user=self.user1)
        parse_examlog(examlog, local_now())
        assert save_notifications.called is False
        examlog.closed = True
        parse_examlog(examlog, local_now())
        assert save_notifications.called
        notification = save_notifications.call_args[0][0][0]
        assert notification.notification_object == NotificationObjectType.Quiz
        assert notification.notification_event == NotificationEventType.Completed

    @patch("kolibri.core.notifications.api.save_notifications")
    def test_quiz_completed_notification(self, save_notifications):
        summarylog_quiz = ContentSummaryLogFactory.create(
            user=self.user1,
            content_id=self.exam.id,
            channel_id=None,
            kind=content_kinds.QUIZ,
        )

        sessionlog_quiz = ContentSessionLogFactory.create(
            user=self.user1,
            content_id=self.exam.id,
            channel_id=None,
            kind=content_kinds.QUIZ,
        )

        masterylog_quiz = MasteryLog.objects.create(
            summarylog=summarylog_quiz,
            start_timestamp=local_now(),
            user=self.user1,
            mastery_level=-1,
        )
        # Make sure we test with greater than 2 attempts
        # as otherwise a regression is possible where
        # the unique values of correct are counted
        # rather than the unique attempt items.
        AttemptLog.objects.create(
            masterylog=masterylog_quiz,
            sessionlog=sessionlog_quiz,
            item="test",
            start_timestamp=local_now(),
            end_timestamp=local_now(),
            user=self.user1,
            correct=0,
        )
        AttemptLog.objects.create(
            masterylog=masterylog_quiz,
            sessionlog=sessionlog_quiz,
            item="test1",
            start_timestamp=local_now(),
            end_timestamp=local_now(),
            user=self.user1,
            correct=1,
        )
        AttemptLog.objects.create(
            masterylog=masterylog_quiz,
            sessionlog=sessionlog_quiz,
            item="test2",
            start_timestamp=local_now(),
            end_timestamp=local_now(),
            user=self.user1,
            correct=1,
        )
        quiz_completed_notification(masterylog_quiz, self.exam.id)
        assert save_notifications.called is False
        masterylog_quiz.complete = True
        masterylog_quiz.save()
        quiz_completed_notification(masterylog_quiz, self.exam.id)
        assert save_notifications.called
        notification = save_notifications.call_args[0][0][0]
        assert notification.notification_object == NotificationObjectType.Quiz
        assert notification.notification_event == NotificationEventType.Completed
        assert notification.quiz_num_answered == 3
        assert notification.quiz_num_correct == 2

    def test_quiz_completed_notification_stores_partial_credit(self):
        summarylog_quiz = ContentSummaryLogFactory.create(
            user=self.user1,
            content_id=self.exam.id,
            channel_id=None,
            kind=content_kinds.QUIZ,
        )
        sessionlog_quiz = ContentSessionLogFactory.create(
            user=self.user1,
            content_id=self.exam.id,
            channel_id=None,
            kind=content_kinds.QUIZ,
        )
        masterylog_quiz = MasteryLog.objects.create(
            summarylog=summarylog_quiz,
            start_timestamp=local_now(),
            completion_timestamp=local_now(),
            user=self.user1,
            mastery_level=-1,
            complete=True,
        )
        for item, correct in (("test", 0.5), ("test1", 1), ("test2", 0)):
            AttemptLog.objects.create(
                masterylog=masterylog_quiz,
                sessionlog=sessionlog_quiz,
                item=item,
                start_timestamp=local_now(),
                end_timestamp=local_now(),
                user=self.user1,
                correct=correct,
            )
        quiz_completed_notification(masterylog_quiz, self.exam.id)
        notification = LearnerProgressNotification.objects.get(
            quiz_id=self.exam.id,
            notification_event=NotificationEventType.Completed,
        )
        assert notification.quiz_num_correct == 1.5

    @patch("kolibri.core.notifications.api.save_notifications")
    def test_quiz_started_notification(self, save_notifications):
        summarylog_quiz = ContentSummaryLogFactory.create(
            user=self.user1,
            content_id=self.exam.id,
            channel_id=None,
            kind=content_kinds.QUIZ,
        )

        ContentSessionLogFactory.create(
            user=self.user1,
            content_id=self.exam.id,
            channel_id=None,
            kind=content_kinds.QUIZ,
        )

        masterylog_quiz = MasteryLog.objects.create(
            summarylog=summarylog_quiz,
            start_timestamp=local_now(),
            user=self.user1,
            mastery_level=-1,
            complete=True,
        )
        quiz_started_notification(masterylog_quiz, self.exam.id)
        assert save_notifications.called
        notification = save_notifications.call_args[0][0][0]
        assert notification.notification_object == NotificationObjectType.Quiz
        assert notification.notification_event == NotificationEventType.Started

    @patch("kolibri.core.notifications.api.save_notifications")
    def test_create_examlog(self, save_notifications):
        examlog = ExamLog.objects.create(exam=self.exam, user=self.user1)
        create_examlog(examlog, local_now())
        assert save_notifications.called
        notification = save_notifications.call_args[0][0][0]
        assert notification.notification_object == NotificationObjectType.Quiz
        assert notification.notification_event == NotificationEventType.Started

    @patch("kolibri.core.notifications.api.create_notification")
    @patch("kolibri.core.notifications.api.save_notifications")
    def test_parse_attemptslog_create_on_new_attempt_with_no_notification(
        self, save_notifications, create_notification
    ):
        attemptlog1 = self._create_mock_attemptlog()
        parse_attemptslog(attemptlog1)
        # If no notification has already been created, then create it with
        # the first attempt
        assert save_notifications.called
        create_notification.assert_any_call(
            NotificationObjectType.Resource,
            NotificationEventType.Started,
            attemptlog1.user_id,
            self.classroom.id,
            assignment_collections=[self.classroom.id],
            lesson_id=self.lesson_id,
            contentnode_id=self.node_1.id,
            timestamp=attemptlog1.start_timestamp,
            course_session_id=None,
        )

        create_notification.assert_any_call(
            NotificationObjectType.Lesson,
            NotificationEventType.Started,
            attemptlog1.user_id,
            self.classroom.id,
            assignment_collections=[self.classroom.id],
            lesson_id=self.lesson_id,
            timestamp=attemptlog1.start_timestamp,
            course_session_id=None,
        )

    @patch("kolibri.core.notifications.api.create_notification")
    def test_parse_attemptslog_create_on_new_attempt_with_notification(
        self, create_notification
    ):
        attemptlog1 = self._create_mock_attemptlog()
        LearnerProgressNotification.objects.create(
            notification_object=NotificationObjectType.Resource,
            notification_event=NotificationEventType.Started,
            user_id=attemptlog1.user_id,
            classroom_id=self.classroom.id,
            lesson_id=self.lesson_id,
            contentnode_id=self.node_1.id,
            timestamp=attemptlog1.start_timestamp,
        )

        LearnerProgressNotification.objects.create(
            notification_object=NotificationObjectType.Lesson,
            notification_event=NotificationEventType.Started,
            user_id=attemptlog1.user_id,
            classroom_id=self.classroom.id,
            lesson_id=self.lesson_id,
            timestamp=attemptlog1.start_timestamp,
        )

        attemptlog2 = self._create_mock_attemptlog(
            sessionlog=attemptlog1.sessionlog, masterylog=attemptlog1.masterylog
        )
        parse_attemptslog(attemptlog2)
        notifications = create_notification.call_args_list
        assert not any(call[1] == NotificationEventType.Help for call in notifications)

    @patch("kolibri.core.notifications.api.create_notification")
    @patch("kolibri.core.notifications.api.save_notifications")
    def test_parse_attemptslog_update_attempt_with_needs_help(
        self, save_notifications, create_notification
    ):
        # 1 wrong interaction til now
        attemptlog1 = self._create_mock_attemptlog()

        attemptlog2 = self._create_mock_attemptlog(
            sessionlog=attemptlog1.sessionlog, masterylog=attemptlog1.masterylog
        )
        attemptlog2.interaction_history = [
            {"type": "answer", "correct": 0}
            for _ in range(NEEDS_HELP_NOTIFICATION_THRESHOLD - 1)
        ]
        attemptlog2.save()

        LearnerProgressNotification.objects.create(
            notification_object=NotificationObjectType.Resource,
            notification_event=NotificationEventType.Started,
            user_id=attemptlog2.user_id,
            classroom_id=self.classroom.id,
            lesson_id=self.lesson_id,
            contentnode_id=self.node_1.id,
            timestamp=attemptlog2.start_timestamp,
        )

        LearnerProgressNotification.objects.create(
            notification_object=NotificationObjectType.Lesson,
            notification_event=NotificationEventType.Started,
            user_id=attemptlog2.user_id,
            classroom_id=self.classroom.id,
            lesson_id=self.lesson_id,
            timestamp=attemptlog2.start_timestamp,
        )
        parse_attemptslog(attemptlog2)
        assert save_notifications.called
        create_notification.assert_any_call(
            NotificationObjectType.Resource,
            NotificationEventType.Help,
            attemptlog2.user_id,
            self.classroom.id,
            assignment_collections=[self.classroom.id],
            lesson_id=self.lesson_id,
            contentnode_id=self.node_1.id,
            reason=HelpReason.Multiple,
            timestamp=attemptlog2.end_timestamp,
            course_session_id=None,
        )

    @patch("kolibri.core.notifications.api.create_notification")
    @patch("kolibri.core.notifications.api.save_notifications")
    def test_parse_attemptslog_update_attempt_with_needs_help_on_one_attempt(
        self, save_notifications, create_notification
    ):
        attemptlog = self._create_mock_attemptlog()
        interactions = [
            {"type": "answer", "correct": 0}
            for _ in range(NEEDS_HELP_NOTIFICATION_THRESHOLD)
        ]
        attemptlog.interaction_history = interactions
        attemptlog.save()

        LearnerProgressNotification.objects.create(
            notification_object=NotificationObjectType.Resource,
            notification_event=NotificationEventType.Started,
            user_id=attemptlog.user_id,
            classroom_id=self.classroom.id,
            lesson_id=self.lesson_id,
            contentnode_id=self.node_1.id,
            timestamp=attemptlog.start_timestamp,
        )

        LearnerProgressNotification.objects.create(
            notification_object=NotificationObjectType.Lesson,
            notification_event=NotificationEventType.Started,
            user_id=attemptlog.user_id,
            classroom_id=self.classroom.id,
            lesson_id=self.lesson_id,
            timestamp=attemptlog.start_timestamp,
        )
        parse_attemptslog(attemptlog)
        assert save_notifications.called

        create_notification.assert_any_call(
            NotificationObjectType.Resource,
            NotificationEventType.Help,
            attemptlog.user_id,
            self.classroom.id,
            assignment_collections=[self.classroom.id],
            lesson_id=self.lesson_id,
            contentnode_id=self.node_1.id,
            reason=HelpReason.Multiple,
            timestamp=attemptlog.end_timestamp,
            course_session_id=None,
        )

    @patch("kolibri.core.notifications.api.create_notification")
    @patch("kolibri.core.notifications.api.save_notifications")
    def test_parse_attemptslog_update_attempt_with_needs_help_no_started(
        self, save_notifications, create_notification
    ):
        attemptlog = self._create_mock_attemptlog()
        interactions = [
            {"type": "answer", "correct": 0}
            for _ in range(NEEDS_HELP_NOTIFICATION_THRESHOLD)
        ]
        attemptlog.interaction_history = interactions
        attemptlog.save()

        parse_attemptslog(attemptlog)
        assert save_notifications.called
        create_notification.assert_any_call(
            NotificationObjectType.Resource,
            NotificationEventType.Help,
            attemptlog.user_id,
            self.classroom.id,
            assignment_collections=[self.classroom.id],
            lesson_id=self.lesson_id,
            contentnode_id=self.node_1.id,
            reason=HelpReason.Multiple,
            timestamp=attemptlog.end_timestamp,
            course_session_id=None,
        )

        create_notification.assert_any_call(
            NotificationObjectType.Resource,
            NotificationEventType.Started,
            attemptlog.user_id,
            self.classroom.id,
            assignment_collections=[self.classroom.id],
            lesson_id=self.lesson_id,
            contentnode_id=self.node_1.id,
            timestamp=attemptlog.start_timestamp,
            course_session_id=None,
        )

    @patch("kolibri.core.notifications.api.create_notification")
    def test_parse_attemptlog_with_wrong_interactions_without_needs_help(
        self, create_notification
    ):
        attemptlog = self._create_mock_attemptlog()
        interactions = [
            {"type": "answer", "correct": 0}
            for _ in range(NEEDS_HELP_NOTIFICATION_THRESHOLD - 1)
        ]
        attemptlog.interaction_history = interactions
        attemptlog.save()

        parse_attemptslog(attemptlog)

        notifications = create_notification.call_args_list
        assert not any(call[1] == NotificationEventType.Help for call in notifications)

    def test_parse_attemptlog_updates_needs_help_notification_if_user_keeps_failing(
        self,
    ):
        attemptlog1 = self._create_mock_attemptlog()
        interactions = [
            {"type": "answer", "correct": 0}
            for _ in range(NEEDS_HELP_NOTIFICATION_THRESHOLD)
        ]
        attemptlog1.interaction_history = interactions
        attemptlog1.save()

        parse_attemptslog(attemptlog1)

        notification1 = LearnerProgressNotification.objects.get(
            notification_object=NotificationObjectType.Resource,
            notification_event=NotificationEventType.Help,
            user_id=attemptlog1.user_id,
            classroom_id=self.classroom.id,
            lesson_id=self.lesson_id,
            contentnode_id=self.node_1.id,
        )
        assert notification1.timestamp == attemptlog1.end_timestamp

        attemptlog2 = self._create_mock_attemptlog(
            sessionlog=attemptlog1.sessionlog, masterylog=attemptlog1.masterylog
        )
        interactions = [{"type": "answer", "correct": 0}]
        attemptlog2.interaction_history = interactions
        attemptlog2.end_timestamp = attemptlog1.end_timestamp + timedelta(seconds=10)
        attemptlog2.save()

        parse_attemptslog(attemptlog2)

        notification2 = LearnerProgressNotification.objects.get(
            notification_object=NotificationObjectType.Resource,
            notification_event=NotificationEventType.Help,
            user_id=attemptlog2.user_id,
            classroom_id=self.classroom.id,
            lesson_id=self.lesson_id,
            contentnode_id=self.node_1.id,
        )

        # Test that notification has updated with latest attemptlog
        assert notification1.id == notification2.id
        assert notification2.timestamp == attemptlog2.end_timestamp

    def test_parse_attemptlog_doesnt_update_needs_help_notification_if_user_didnt_fail_again(
        self,
    ):
        attemptlog1 = self._create_mock_attemptlog()
        interactions = [
            {"type": "answer", "correct": 0}
            for _ in range(NEEDS_HELP_NOTIFICATION_THRESHOLD)
        ]
        attemptlog1.interaction_history = interactions
        attemptlog1.save()

        parse_attemptslog(attemptlog1)

        attemptlog2 = self._create_mock_attemptlog(
            sessionlog=attemptlog1.sessionlog, masterylog=attemptlog1.masterylog
        )
        # This time the student gets it right, so the notification shouldnt be updated
        interactions = [{"type": "answer", "correct": 1}]
        attemptlog2.interaction_history = interactions
        attemptlog2.end_timestamp = attemptlog1.end_timestamp + timedelta(seconds=10)
        attemptlog2.save()

        parse_attemptslog(attemptlog2)

        notification = LearnerProgressNotification.objects.get(
            notification_object=NotificationObjectType.Resource,
            notification_event=NotificationEventType.Help,
            user_id=attemptlog2.user_id,
            classroom_id=self.classroom.id,
            lesson_id=self.lesson_id,
            contentnode_id=self.node_1.id,
        )

        # Keeps the timestamp of the first failed attempt
        assert notification.timestamp == attemptlog1.end_timestamp

    def test_batch_process_attemptlogs_needs_help_timestamp_is_failed_attempt_when_correct_attempt_has_lower_id(
        self,
    ):
        attemptlog1 = self._create_mock_attemptlog()
        attemptlog1.interaction_history = [
            {"type": "answer", "correct": 0}
            for _ in range(NEEDS_HELP_NOTIFICATION_THRESHOLD)
        ]
        attemptlog1.save()

        attemptlog2 = self._create_mock_attemptlog(
            sessionlog=attemptlog1.sessionlog, masterylog=attemptlog1.masterylog
        )
        attemptlog2.interaction_history = [{"type": "answer", "correct": 1}]
        attemptlog2.end_timestamp = attemptlog1.end_timestamp + timedelta(seconds=10)
        attemptlog2.save()
        AttemptLog.objects.filter(id=attemptlog1.id).update(id="f" * 32)
        AttemptLog.objects.filter(id=attemptlog2.id).update(id="0" * 32)
        attemptlog1.id = "f" * 32

        batch_process_attemptlogs(["0" * 32, "f" * 32])

        notification = LearnerProgressNotification.objects.get(
            notification_object=NotificationObjectType.Resource,
            notification_event=NotificationEventType.Help,
            user_id=attemptlog1.user_id,
            classroom_id=self.classroom.id,
            lesson_id=self.lesson_id,
            contentnode_id=self.node_1.id,
        )
        assert notification.timestamp == attemptlog1.end_timestamp

    def test_parse_attemptslog_no_needs_help_when_exercise_already_completed(self):
        # Mark the exercise as completed before any attempts
        self.summarylog1.progress = 1.0
        self.summarylog1.completion_timestamp = local_now()
        self.summarylog1.save()

        attemptlog = self._create_mock_attemptlog()
        attemptlog.interaction_history = [
            {"type": "answer", "correct": 0}
            for _ in range(NEEDS_HELP_NOTIFICATION_THRESHOLD)
        ]
        attemptlog.save()

        parse_attemptslog(attemptlog)

        assert not LearnerProgressNotification.objects.filter(
            notification_event=NotificationEventType.Help,
            user_id=attemptlog.user_id,
            lesson_id=self.lesson_id,
            contentnode_id=self.node_1.id,
        ).exists()


class BulkNotificationsAPITestCase(APITestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        provision_device()
        cls.facility = FacilityFactory.create()
        cls.superuser = create_superuser(cls.facility)

        cls.user1 = FacilityUserFactory.create(facility=cls.facility)
        cls.user2 = FacilityUserFactory.create(facility=cls.facility)
        # create classroom, learner group, add user1
        cls.classroom = ClassroomFactory.create(parent=cls.facility)
        cls.classroom.add_member(cls.user1)

        cls.channel_id = "15f32edcec565396a1840c5413c92450"
        cls.lesson_id = "15f32edcec565396a1840c5413c92452"
        cls.content_ids = [
            "15f32edcec565396a1840c5413c92451",
            "15f32edcec565396a1840c5413c92452",
        ]
        cls.contentnode_ids = [
            "25f32edcec565396a1840c5413c92451",
            "25f32edcec565396a1840c5413c92452",
        ]
        cls.node_1 = ContentNode.objects.create(
            title="Node 1",
            available=True,
            id=cls.contentnode_ids[0],
            content_id=cls.content_ids[0],
            channel_id=cls.channel_id,
            kind=content_kinds.EXERCISE,
        )
        cls.node_2 = ContentNode.objects.create(
            title="Node 2",
            available=True,
            id=cls.contentnode_ids[1],
            content_id=cls.content_ids[1],
            channel_id=cls.channel_id,
            kind=content_kinds.DOCUMENT,
        )
        cls.lesson = Lesson.objects.create(
            id=cls.lesson_id,
            title="My Lesson",
            is_active=True,
            created_by=cls.superuser,
            collection=cls.classroom,
            resources=[
                {
                    "contentnode_id": cls.node_1.id,
                    "content_id": cls.node_1.content_id,
                    "channel_id": cls.channel_id,
                },
                {
                    "contentnode_id": cls.node_2.id,
                    "content_id": cls.node_2.content_id,
                    "channel_id": cls.channel_id,
                },
            ],
        )

        cls.lesson_assignment = LessonAssignment.objects.create(
            lesson=cls.lesson, assigned_by=cls.superuser, collection=cls.classroom
        )

        cls.exam1 = Exam.objects.create(
            title="title1",
            question_count=1,
            active=True,
            collection=cls.classroom,
            creator=cls.superuser,
        )
        cls.exam1_assignment = ExamAssignment.objects.create(
            exam=cls.exam1, collection=cls.classroom, assigned_by=cls.superuser
        )
        cls.examlog1 = ExamLog.objects.create(
            exam=cls.exam1,
            user=cls.user1,
            closed=True,
            completion_timestamp=local_now(),
        )
        cls.examattemptlog1 = ExamAttemptLog.objects.create(
            examlog=cls.examlog1,
            user=cls.user1,
            start_timestamp=local_now(),
            end_timestamp=local_now() + timedelta(seconds=10),
            complete=False,
            correct=0.0,
            content_id=uuid.uuid4(),
        )

        cls.exam2 = Exam.objects.create(
            title="title2",
            question_count=1,
            active=True,
            collection=cls.classroom,
            creator=cls.superuser,
        )
        cls.exam2_assignment = ExamAssignment.objects.create(
            exam=cls.exam2, collection=cls.classroom, assigned_by=cls.superuser
        )
        cls.examlog2 = ExamLog.objects.create(
            exam=cls.exam2,
            user=cls.user1,
            closed=False,
        )

        cls.summarylog1 = ContentSummaryLogFactory.create(
            user=cls.user1,
            content_id=cls.node_1.content_id,
            channel_id=cls.channel_id,
        )

        cls.summarylog2 = ContentSummaryLogFactory.create(
            user=cls.user1,
            content_id=cls.node_2.content_id,
            channel_id=cls.channel_id,
            kind=content_kinds.DOCUMENT,
        )

        cls.sessionlog = ContentSessionLogFactory(
            user=cls.user1,
            content_id=cls.summarylog1.content_id,
            channel_id=cls.summarylog1.channel_id,
        )

        cls.mlog = masterylog = MasteryLog.objects.create(
            summarylog=cls.summarylog1,
            user=cls.user1,
            start_timestamp=local_now(),
            mastery_level=1,
            complete=True,
            completion_timestamp=local_now() + timedelta(seconds=1),
        )
        interactions = [{"type": "answer", "correct": 0}]
        cls.attemptlog1 = AttemptLog.objects.create(
            masterylog=masterylog,
            sessionlog=cls.sessionlog,
            user=cls.user1,
            start_timestamp=local_now(),
            end_timestamp=local_now() + timedelta(seconds=10),
            time_spent=1.0,
            complete=True,
            correct=0,
            hinted=False,
            error=False,
            interaction_history=interactions,
        )

        cls.attemptlog2 = AttemptLog.objects.create(
            masterylog=masterylog,
            sessionlog=cls.sessionlog,
            user=cls.user1,
            start_timestamp=local_now(),
            end_timestamp=local_now() + timedelta(seconds=10),
            time_spent=1.0,
            complete=True,
            correct=0,
            hinted=False,
            error=False,
            interaction_history=interactions,
        )

    def _create_mock_attemptlog(self, sessionlog=None, masterylog=None):
        if sessionlog is None:
            sessionlog = ContentSessionLogFactory(
                user=self.user1,
                content_id=uuid.uuid4().hex,
                channel_id=uuid.uuid4().hex,
            )

        now = local_now()
        if masterylog is None:
            masterylog = MasteryLog.objects.create(
                summarylog=self.summarylog1,
                user=self.user1,
                start_timestamp=now,
                mastery_level=1,
                complete=True,
            )

        return AttemptLog.objects.create(
            masterylog=masterylog,
            sessionlog=sessionlog,
            user=self.user1,
            start_timestamp=now,
            end_timestamp=now + timedelta(seconds=10),
            time_spent=1.0,
            complete=True,
            correct=1,
            hinted=False,
            error=False,
            interaction_history=[{"type": "answer", "correct": 0}],
        )

    def _assert_call_contains(self, call, *args, **kwargs):
        # Check args that are [1] in the call
        for actual, expected in zip(call[1], args):
            self.assertEqual(actual, expected)
        # Check kwargs that are [2] in the call
        for key, actual in call[2].items():
            if key in kwargs:
                expected = kwargs[key]
                self.assertEqual(actual, expected)

    @patch("kolibri.core.notifications.api.create_notification")
    @patch("kolibri.core.notifications.api.save_notifications")
    def test_batch_summarylog_notifications(
        self, save_notifications, create_notification
    ):
        LearnerProgressNotification.objects.all().delete()
        batch_process_summarylogs([self.summarylog1.id, self.summarylog2.id])
        assert save_notifications.called
        create_notification.assert_any_call(
            NotificationObjectType.Resource,
            NotificationEventType.Started,
            self.attemptlog1.user_id,
            self.classroom.id,
            assignment_collections=[self.classroom.id],
            lesson_id=self.lesson_id,
            contentnode_id=self.node_1.id,
            timestamp=self.summarylog1.start_timestamp,
            course_session_id=None,
        )
        create_notification.assert_any_call(
            NotificationObjectType.Resource,
            NotificationEventType.Started,
            self.attemptlog1.user_id,
            self.classroom.id,
            assignment_collections=[self.classroom.id],
            lesson_id=self.lesson_id,
            contentnode_id=self.node_2.id,
            timestamp=self.summarylog2.start_timestamp,
            course_session_id=None,
        )
        create_notification.assert_any_call(
            NotificationObjectType.Lesson,
            NotificationEventType.Started,
            self.attemptlog1.user_id,
            self.classroom.id,
            assignment_collections=[self.classroom.id],
            lesson_id=self.lesson_id,
            timestamp=self.summarylog1.start_timestamp,
            course_session_id=None,
        )

    def test_batch_summarylog_lesson_started_notifications_timestamp(self):
        self.summarylog1.start_timestamp = local_now() - timedelta(days=1)
        self.summarylog1.kind = content_kinds.DOCUMENT
        self.summarylog1.save()
        self.summarylog2.start_timestamp = local_now() - timedelta(days=2)
        self.summarylog2.kind = content_kinds.DOCUMENT
        self.summarylog2.save()

        batch_process_summarylogs([self.summarylog1.id, self.summarylog2.id])

        notification = LearnerProgressNotification.objects.get(
            notification_object=NotificationObjectType.Lesson,
            notification_event=NotificationEventType.Started,
            user_id=self.attemptlog1.user_id,
            classroom_id=self.classroom.id,
            lesson_id=self.lesson_id,
        )

        # It should keep the timestamp of the first resource started independent of
        # the order of the summarylogs
        assert notification.timestamp == self.summarylog2.start_timestamp

    @patch("kolibri.core.notifications.api.create_notification")
    @patch("kolibri.core.notifications.api.save_notifications")
    def test_batch_summarylog_dont_save_excercise_notifications(
        self, save_notifications, create_notification
    ):
        self.summarylog1.kind = content_kinds.EXERCISE
        self.summarylog1.save()
        self.summarylog2.kind = content_kinds.EXERCISE
        self.summarylog2.save()

        batch_process_summarylogs([self.summarylog1.id, self.summarylog2.id])

        assert not save_notifications.called
        assert not create_notification.called

    def test_batch_summarylog_lesson_completed_notifications_timestamp(self):
        # ignore masterylog
        self.mlog.complete = False
        self.mlog.save()

        self.summarylog1.progress = 1.0
        self.summarylog1.completion_timestamp = local_now() + timedelta(seconds=3)
        self.summarylog1.end_timestamp = local_now() + timedelta(seconds=1)
        self.summarylog1.kind = content_kinds.DOCUMENT
        self.summarylog1.save()

        self.summarylog2.progress = 1.0
        self.summarylog2.completion_timestamp = local_now() + timedelta(seconds=5)
        self.summarylog2.end_timestamp = local_now() + timedelta(seconds=7)
        self.summarylog2.kind = content_kinds.DOCUMENT
        self.summarylog2.save()

        batch_process_summarylogs([self.summarylog1.id, self.summarylog2.id])

        notifications = LearnerProgressNotification.objects.filter(
            notification_object=NotificationObjectType.Lesson,
            notification_event=NotificationEventType.Completed,
            user_id=self.attemptlog1.user_id,
            classroom_id=self.classroom.id,
            lesson_id=self.lesson_id,
        )

        # It should keep the timestamp of the last resource completion_timestamp independent of
        # the order of the summarylogs
        assert notifications.count() == 1
        assert notifications[0].timestamp == self.summarylog2.completion_timestamp

    def test_batch_summarylog_lesson_with_retries_completed_notifications_timestamp(
        self,
    ):
        # ignore masterylog
        self.mlog.complete = False
        self.mlog.save()

        self.summarylog1.progress = 1.0
        self.summarylog1.completion_timestamp = local_now() + timedelta(seconds=3)
        self.summarylog1.end_timestamp = local_now() + timedelta(seconds=1)
        self.summarylog1.kind = content_kinds.DOCUMENT
        self.summarylog1.save()

        # User retried it
        self.summarylog1.progress = 0
        self.summarylog1.save()

        self.summarylog2.completion_timestamp = local_now() + timedelta(seconds=5)
        self.summarylog2.end_timestamp = local_now() + timedelta(seconds=7)
        self.summarylog2.kind = content_kinds.DOCUMENT
        self.summarylog2.save()

        batch_process_summarylogs([self.summarylog1.id, self.summarylog2.id])

        notifications = LearnerProgressNotification.objects.filter(
            notification_object=NotificationObjectType.Lesson,
            notification_event=NotificationEventType.Completed,
            user_id=self.attemptlog1.user_id,
            classroom_id=self.classroom.id,
            lesson_id=self.lesson_id,
        )

        # It should keep the timestamp of the last resource completion_timestamp independent of
        # the order of the summarylogs
        assert notifications.count() == 1
        assert notifications[0].timestamp == self.summarylog2.completion_timestamp

    def test_batch_summarylog_exercise_resource_completed_notifications_timestamp(self):
        # ignore previously created masterylog
        self.mlog.complete = False
        self.mlog.save()

        masterylog1 = MasteryLogFactory.create(
            id=uuid.uuid4().hex,
            summarylog=self.summarylog1,
            start_timestamp=self.summarylog1.start_timestamp,
            completion_timestamp=local_now() + timedelta(seconds=1),
            end_timestamp=local_now() + timedelta(seconds=1),
            user=self.user1,
            complete=True,
        )
        masterylog2 = MasteryLogFactory.create(
            id=uuid.uuid4().hex,
            summarylog=self.summarylog1,
            start_timestamp=self.summarylog1.start_timestamp,
            completion_timestamp=local_now() + timedelta(seconds=3),
            end_timestamp=local_now() + timedelta(seconds=3),
            user=self.user1,
            complete=True,
        )

        # Summarylog completion_timestamp is the latest masterylog completion timestamp
        self.summarylog1.completion_timestamp = masterylog2.completion_timestamp
        self.summarylog1.end_timestamp = local_now() + timedelta(seconds=10)
        self.summarylog1.kind = content_kinds.EXERCISE
        self.summarylog1.save()

        batch_process_summarylogs([self.summarylog1.id])

        notifications = LearnerProgressNotification.objects.filter(
            notification_object=NotificationObjectType.Resource,
            notification_event=NotificationEventType.Completed,
            user_id=self.attemptlog1.user_id,
            classroom_id=self.classroom.id,
            lesson_id=self.lesson_id,
            contentnode_id=self.node_1.id,
        )

        # The resource completion notification should be the first completion attempt
        # that means, the earliest masterylog completion timestamp
        assert notifications.count() == 1
        assert notifications[0].timestamp == masterylog1.completion_timestamp

    def test_batch_summarylog_exercise_lesson_completed_notifications_timestamp(self):
        # ignore previously created masterylog
        self.mlog.complete = False
        self.mlog.save()

        masterylog1 = MasteryLogFactory.create(
            id=uuid.uuid4().hex,
            summarylog=self.summarylog1,
            start_timestamp=self.summarylog1.start_timestamp,
            completion_timestamp=local_now() + timedelta(seconds=1),
            end_timestamp=local_now() + timedelta(seconds=1),
            user=self.user1,
            complete=True,
        )
        self.summarylog1.completion_timestamp = masterylog1.completion_timestamp
        self.summarylog1.end_timestamp = local_now() + timedelta(seconds=3)
        self.summarylog1.kind = content_kinds.EXERCISE
        self.summarylog1.save()

        masterylog2_1 = MasteryLogFactory.create(
            id=uuid.uuid4().hex,
            summarylog=self.summarylog2,
            start_timestamp=self.summarylog1.start_timestamp,
            completion_timestamp=local_now() + timedelta(seconds=4),
            end_timestamp=local_now() + timedelta(seconds=4),
            user=self.user1,
            complete=True,
        )
        masterylog2_2 = MasteryLogFactory.create(
            id=uuid.uuid4().hex,
            summarylog=self.summarylog2,
            start_timestamp=self.summarylog1.start_timestamp,
            completion_timestamp=local_now() + timedelta(seconds=10),
            end_timestamp=local_now() + timedelta(seconds=10),
            user=self.user1,
            complete=True,
        )
        # Summarylog completion_timestamp is the latest masterylog completion timestamp
        self.summarylog2.completion_timestamp = masterylog2_2.completion_timestamp
        self.summarylog2.end_timestamp = local_now() + timedelta(seconds=12)
        self.summarylog2.kind = content_kinds.EXERCISE
        self.summarylog2.save()

        batch_process_summarylogs([self.summarylog1.id, self.summarylog2.id])

        notifications = LearnerProgressNotification.objects.filter(
            notification_object=NotificationObjectType.Lesson,
            notification_event=NotificationEventType.Completed,
            user_id=self.attemptlog1.user_id,
            classroom_id=self.classroom.id,
            lesson_id=self.lesson_id,
        )

        # It should keep the timestamp of the last resource completion_timestamp, which should be
        # the first completion_timestamp of the masterylog related to that summarylog, independent of
        # the order of the summarylogs
        assert notifications.count() == 1
        assert notifications[0].timestamp == masterylog2_1.completion_timestamp

    @patch("kolibri.core.notifications.api.create_notification")
    @patch("kolibri.core.notifications.api.save_notifications")
    def test_batch_examlog_notifications(self, save_notifications, create_notification):
        LearnerProgressNotification.objects.all().delete()
        batch_process_examlogs(
            [self.examlog1.id, self.examlog2.id], [self.examattemptlog1.id]
        )
        assert save_notifications.called
        self._assert_call_contains(
            create_notification.mock_calls[0],
            NotificationObjectType.Quiz,
            NotificationEventType.Started,
            self.user1.id,
            self.classroom.id,
            assignment_collections=[self.classroom.id],
            quiz_id=self.exam1.id,
            timestamp=self.examattemptlog1.start_timestamp,
        )
        self._assert_call_contains(
            create_notification.mock_calls[1],
            NotificationObjectType.Quiz,
            NotificationEventType.Answered,
            self.user1.id,
            self.classroom.id,
            assignment_collections=[self.classroom.id],
            quiz_id=self.exam1.id,
            timestamp=self.examattemptlog1.start_timestamp,
        )
        self._assert_call_contains(
            create_notification.mock_calls[2],
            NotificationObjectType.Quiz,
            NotificationEventType.Completed,
            self.user1.id,
            self.classroom.id,
            assignment_collections=[self.classroom.id],
            quiz_id=self.exam1.id,
            timestamp=self.examlog1.completion_timestamp,
        )

    @patch("kolibri.core.notifications.api.create_notification")
    @patch("kolibri.core.notifications.api.save_notifications")
    def test_batch_attemptlog_notifications(
        self, save_notifications, create_notification
    ):
        LearnerProgressNotification.objects.all().delete()
        batch_process_attemptlogs([self.attemptlog1.id, self.attemptlog2.id])
        assert save_notifications.called
        create_notification.assert_any_call(
            NotificationObjectType.Resource,
            NotificationEventType.Answered,
            self.attemptlog1.user_id,
            self.classroom.id,
            assignment_collections=[self.classroom.id],
            lesson_id=self.lesson_id,
            contentnode_id=self.node_1.id,
            timestamp=self.attemptlog1.end_timestamp,
            course_session_id=None,
        )
        create_notification.assert_any_call(
            NotificationObjectType.Resource,
            NotificationEventType.Answered,
            self.attemptlog2.user_id,
            self.classroom.id,
            assignment_collections=[self.classroom.id],
            lesson_id=self.lesson_id,
            contentnode_id=self.node_1.id,
            timestamp=self.attemptlog2.end_timestamp,
            course_session_id=None,
        )

    def test_batch_attemptlog_resource_started_notifications(self):
        self.attemptlog1.start_timestamp = local_now() + timedelta(minutes=10)
        self.attemptlog1.save()

        attemptlog2 = self._create_mock_attemptlog(
            sessionlog=self.attemptlog1.sessionlog,
            masterylog=self.attemptlog1.masterylog,
        )
        attemptlog2.start_timestamp = local_now()
        attemptlog2.save()

        batch_process_attemptlogs([self.attemptlog1.id, attemptlog2.id])

        notifications = LearnerProgressNotification.objects.filter(
            notification_object=NotificationObjectType.Resource,
            notification_event=NotificationEventType.Started,
            user_id=self.attemptlog1.user_id,
            classroom_id=self.classroom.id,
            lesson_id=self.lesson_id,
            contentnode_id=self.node_1.id,
        )

        # It should keep the timestamp of the earliest attempt independent of the order of the attemptlogs
        assert notifications.count() == 1
        assert notifications[0].timestamp == attemptlog2.start_timestamp

    @patch("kolibri.core.notifications.api.create_notification")
    @patch("kolibri.core.notifications.api.save_notifications")
    def test_batch_attemptlog_with_needs_help_notification(
        self, save_notifications, create_notification
    ):
        LearnerProgressNotification.objects.all().delete()
        self.attemptlog1.interaction_history = [{"type": "answer", "correct": 0}]
        self.attemptlog1.save()

        self.attemptlog2.interaction_history = []
        self.attemptlog2.save()

        interactions = [{"type": "answer", "correct": 0}] * (
            NEEDS_HELP_NOTIFICATION_THRESHOLD - 1
        )
        attemptlog3 = AttemptLog.objects.create(
            masterylog=self.mlog,
            sessionlog=self.sessionlog,
            user=self.user1,
            start_timestamp=local_now(),
            end_timestamp=local_now() + timedelta(seconds=10),
            time_spent=1.0,
            complete=True,
            correct=0,
            hinted=False,
            error=False,
            interaction_history=interactions,
        )
        batch_process_attemptlogs(
            [self.attemptlog1.id, self.attemptlog2.id, attemptlog3.id]
        )
        assert save_notifications.called
        create_notification.assert_any_call(
            NotificationObjectType.Resource,
            NotificationEventType.Answered,
            attemptlog3.user_id,
            self.classroom.id,
            assignment_collections=[self.classroom.id],
            lesson_id=self.lesson_id,
            contentnode_id=self.node_1.id,
            timestamp=attemptlog3.end_timestamp,
            course_session_id=None,
        )
        create_notification.assert_any_call(
            NotificationObjectType.Resource,
            NotificationEventType.Help,
            attemptlog3.user_id,
            self.classroom.id,
            assignment_collections=[self.classroom.id],
            lesson_id=self.lesson_id,
            contentnode_id=self.node_1.id,
            reason=HelpReason.Multiple,
            timestamp=attemptlog3.end_timestamp,
            course_session_id=None,
        )

    def test_batch_attemptlog_needs_help_with_correct_attempts(self):
        LearnerProgressNotification.objects.all().delete()
        interactions = [
            {"type": "answer", "correct": 0}
        ] * NEEDS_HELP_NOTIFICATION_THRESHOLD
        attemptlog3 = self._create_mock_attemptlog(
            sessionlog=self.attemptlog1.sessionlog,
            masterylog=self.attemptlog1.masterylog,
        )
        attemptlog3.interaction_history = interactions
        attemptlog3.end_timestamp = local_now() + timedelta(seconds=10)
        attemptlog3.save()

        interactions = [{"type": "answer", "correct": 1}]
        attemptlog4 = self._create_mock_attemptlog(
            sessionlog=attemptlog3.sessionlog, masterylog=attemptlog3.masterylog
        )
        attemptlog4.interaction_history = interactions
        attemptlog4.end_timestamp = local_now() + timedelta(seconds=20)
        attemptlog4.save()

        batch_process_attemptlogs(
            [self.attemptlog1.id, self.attemptlog2.id, attemptlog3.id]
        )

        # Even though there is an attempt 4, the notification should be created with the
        # timestamp of the last attempt with failed interactions
        notifications = LearnerProgressNotification.objects.filter(
            notification_object=NotificationObjectType.Resource,
            notification_event=NotificationEventType.Help,
            user_id=attemptlog3.user_id,
            classroom_id=self.classroom.id,
            lesson_id=self.lesson_id,
            contentnode_id=self.node_1.id,
            reason=HelpReason.Multiple,
        )
        assert notifications.count() == 1
        assert notifications[0].timestamp == attemptlog3.end_timestamp

    @patch("kolibri.core.notifications.api.create_notification")
    @patch("kolibri.core.notifications.api.save_notifications")
    def test_batch_masterylog_from_examlog_notifications(
        self, save_notifications, create_notification
    ):
        LearnerProgressNotification.objects.all().delete()
        migrate_from_exam_logs(ExamLog.objects.all())
        batch_process_masterylogs_for_quizzes(
            MasteryLog.objects.filter(summarylog__content_id=self.exam1.id)
            .values_list("id", flat=True)
            .order_by("complete"),
            AttemptLog.objects.all().values_list("id", flat=True),
        )
        assert save_notifications.called
        self._assert_call_contains(
            create_notification.mock_calls[0],
            NotificationObjectType.Quiz,
            NotificationEventType.Answered,
            self.user1.id,
            self.classroom.id,
            assignment_collections=[self.classroom.id],
            quiz_id=self.exam1.id,
            timestamp=self.examattemptlog1.start_timestamp,
        )
        self._assert_call_contains(
            create_notification.mock_calls[1],
            NotificationObjectType.Quiz,
            NotificationEventType.Started,
            self.user1.id,
            self.classroom.id,
            assignment_collections=[self.classroom.id],
            quiz_id=self.exam1.id,
            timestamp=self.examattemptlog1.start_timestamp,
        )
        self._assert_call_contains(
            create_notification.mock_calls[2],
            NotificationObjectType.Quiz,
            NotificationEventType.Completed,
            self.user1.id,
            self.classroom.id,
            assignment_collections=[self.classroom.id],
            quiz_id=self.exam1.id,
            timestamp=self.examlog1.completion_timestamp,
        )


class CourseSessionNotificationsTestCase(APITestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        provision_device()
        cls.facility = FacilityFactory.create()
        cls.superuser = create_superuser(cls.facility)
        _get_coach_lesson_dict.cache_clear()
        exist_exam_notification.cache_clear()
        exist_exam_completed_notification.cache_clear()
        exist_examattempt_notification.cache_clear()
        cls.user1 = FacilityUserFactory.create(facility=cls.facility)
        cls.classroom = ClassroomFactory.create(parent=cls.facility)
        cls.classroom.add_member(cls.user1)

        cls.channel_id = "15f32edcec565396a1840c5413c92450"

        # Course content node hierarchy: course > unit (lesson) > resource
        cls.course_node = ContentNode.objects.create(
            title="Course",
            available=True,
            id=uuid.uuid4().hex,
            content_id=uuid.uuid4().hex,
            channel_id=cls.channel_id,
            kind=content_kinds.TOPIC,
        )
        cls.lesson_node = ContentNode.objects.create(
            title="Lesson Node",
            available=True,
            id=uuid.uuid4().hex,
            content_id=uuid.uuid4().hex,
            channel_id=cls.channel_id,
            kind=content_kinds.TOPIC,
            parent=cls.course_node,
        )
        cls.resource_node = ContentNode.objects.create(
            title="Resource Node",
            available=True,
            id=uuid.uuid4().hex,
            content_id=uuid.uuid4().hex,
            channel_id=cls.channel_id,
            kind=content_kinds.DOCUMENT,
            parent=cls.lesson_node,
        )
        cls.exercise_node = ContentNode.objects.create(
            title="Exercise Node",
            available=True,
            id=uuid.uuid4().hex,
            content_id=uuid.uuid4().hex,
            channel_id=cls.channel_id,
            kind=content_kinds.EXERCISE,
            parent=cls.lesson_node,
        )

        cls.course_session = CourseSession.objects.create(
            title="Test Course Session",
            course=cls.course_node.id,
            collection=cls.classroom,
            created_by=cls.superuser,
            is_active=True,
        )
        cls.course_assignment = CourseSessionAssignment.objects.create(
            course_session=cls.course_session,
            collection=cls.classroom,
            assigned_by=cls.superuser,
        )

    def test_get_course_session_context(self):
        result = get_course_session_context(self.user1, self.course_session.id)
        assert result is not None
        assert result["classroom_id"] == self.classroom.id
        assert self.classroom.id in result["assignment_collections"]

    def test_get_course_session_context_invalid_id(self):
        result = get_course_session_context(self.user1, uuid.uuid4().hex)
        assert result is None

    @patch("kolibri.core.notifications.api.save_notifications")
    def test_course_content_started_creates_resource_and_lesson_started(
        self, mock_save
    ):
        summarylog = ContentSummaryLogFactory.create(
            user=self.user1,
            content_id=self.resource_node.content_id,
            channel_id=self.channel_id,
            kind=content_kinds.DOCUMENT,
        )
        start_lesson_resource(
            summarylog,
            self.resource_node.id,
            course_session_id=self.course_session.id,
        )
        assert mock_save.called
        notifications = mock_save.call_args[0][0]
        resource_started = [
            n
            for n in notifications
            if n
            and n.notification_object == NotificationObjectType.Resource
            and n.notification_event == NotificationEventType.Started
        ]
        assert len(resource_started) == 1
        assert resource_started[0].contentnode_id == self.resource_node.id
        assert resource_started[0].lesson_id == self.lesson_node.id
        assert resource_started[0].course_session_id == self.course_session.id
        assert resource_started[0].classroom_id == self.classroom.id
        # Should also create a Lesson Started notification
        lesson_started = [
            n
            for n in notifications
            if n
            and n.notification_object == NotificationObjectType.Lesson
            and n.notification_event == NotificationEventType.Started
        ]
        assert len(lesson_started) == 1
        assert lesson_started[0].lesson_id == self.lesson_node.id
        assert lesson_started[0].course_session_id == self.course_session.id

    @patch("kolibri.core.notifications.api.save_notifications")
    def test_course_content_completed_creates_resource_completed(self, mock_save):
        summarylog = ContentSummaryLogFactory.create(
            user=self.user1,
            content_id=self.resource_node.content_id,
            channel_id=self.channel_id,
            kind=content_kinds.DOCUMENT,
        )
        summarylog.progress = 1.0
        summarylog.completion_timestamp = local_now()
        summarylog.save()
        finish_lesson_resource(
            summarylog,
            self.resource_node.id,
            course_session_id=self.course_session.id,
        )
        assert mock_save.called
        notifications = mock_save.call_args[0][0]
        resource_completed = [
            n
            for n in notifications
            if n
            and n.notification_object == NotificationObjectType.Resource
            and n.notification_event == NotificationEventType.Completed
        ]
        assert len(resource_completed) == 1
        assert resource_completed[0].contentnode_id == self.resource_node.id
        assert resource_completed[0].lesson_id == self.lesson_node.id
        assert resource_completed[0].course_session_id == self.course_session.id

    def test_course_content_completed_not_created_if_incomplete(self):
        summarylog = ContentSummaryLogFactory.create(
            user=self.user1,
            content_id=self.resource_node.content_id,
            channel_id=self.channel_id,
            kind=content_kinds.DOCUMENT,
        )
        summarylog.progress = 0.5
        summarylog.save()
        finish_lesson_resource(
            summarylog,
            self.resource_node.id,
            course_session_id=self.course_session.id,
        )
        assert not LearnerProgressNotification.objects.filter(
            course_session_id=self.course_session.id,
            notification_event=NotificationEventType.Completed,
        ).exists()

    def _create_course_exercise_attemptlog(self, num_failed_interactions=0):
        summarylog = ContentSummaryLogFactory.create(
            user=self.user1,
            content_id=self.exercise_node.content_id,
            channel_id=self.channel_id,
            kind=content_kinds.EXERCISE,
        )
        sessionlog = ContentSessionLogFactory.create(
            user=self.user1,
            content_id=self.exercise_node.content_id,
            channel_id=self.channel_id,
        )
        now = local_now()
        masterylog = MasteryLog.objects.create(
            summarylog=summarylog,
            user=self.user1,
            start_timestamp=now,
            mastery_level=1,
            complete=False,
        )
        interaction_history = [
            {"type": "answer", "correct": 0} for _ in range(num_failed_interactions)
        ]
        return AttemptLog.objects.create(
            masterylog=masterylog,
            sessionlog=sessionlog,
            user=self.user1,
            start_timestamp=now,
            end_timestamp=now + timedelta(seconds=10),
            time_spent=1.0,
            complete=True,
            correct=0,
            hinted=False,
            error=False,
            interaction_history=interaction_history,
        )

    def test_course_content_attempt_creates_help_notification(self):
        attemptlog = self._create_course_exercise_attemptlog(
            num_failed_interactions=NEEDS_HELP_NOTIFICATION_THRESHOLD
        )
        parse_attemptslog(
            attemptlog,
            self.exercise_node.id,
            course_session_id=self.course_session.id,
        )
        help_notifications = LearnerProgressNotification.objects.filter(
            user_id=self.user1.id,
            notification_object=NotificationObjectType.Resource,
            notification_event=NotificationEventType.Help,
            course_session_id=self.course_session.id,
            contentnode_id=self.exercise_node.id,
            lesson_id=self.lesson_node.id,
            reason=HelpReason.Multiple,
        )
        assert help_notifications.count() == 1

    def test_course_content_attempt_no_help_below_threshold(self):
        attemptlog = self._create_course_exercise_attemptlog(
            num_failed_interactions=NEEDS_HELP_NOTIFICATION_THRESHOLD - 1
        )
        parse_attemptslog(
            attemptlog,
            self.exercise_node.id,
            course_session_id=self.course_session.id,
        )
        help_notifications = LearnerProgressNotification.objects.filter(
            notification_object=NotificationObjectType.Resource,
            notification_event=NotificationEventType.Help,
            course_session_id=self.course_session.id,
        )
        assert help_notifications.count() == 0


class PrePostTestNotificationsTestCase(APITestCase):
    databases = "__all__"

    def setUp(self):
        exist_exam_notification.cache_clear()
        exist_exam_completed_notification.cache_clear()
        exist_examattempt_notification.cache_clear()

    @classmethod
    def setUpTestData(cls):
        provision_device()
        cls.facility = FacilityFactory.create()
        cls.superuser = create_superuser(cls.facility)
        _get_coach_lesson_dict.cache_clear()
        exist_exam_notification.cache_clear()
        exist_exam_completed_notification.cache_clear()
        exist_examattempt_notification.cache_clear()
        cls.user1 = FacilityUserFactory.create(facility=cls.facility)
        cls.classroom = ClassroomFactory.create(parent=cls.facility)
        cls.classroom.add_member(cls.user1)

        cls.course_node = ContentNode.objects.create(
            title="Course",
            available=True,
            id=uuid.uuid4().hex,
            content_id=uuid.uuid4().hex,
            channel_id=uuid.uuid4().hex,
            kind=content_kinds.TOPIC,
        )
        cls.unit_node = ContentNode.objects.create(
            title="Unit",
            available=True,
            id=uuid.uuid4().hex,
            content_id=uuid.uuid4().hex,
            channel_id=uuid.uuid4().hex,
            kind=content_kinds.TOPIC,
            parent=cls.course_node,
        )

        cls.course_session = CourseSession.objects.create(
            title="Test Course Session",
            course=cls.course_node.id,
            collection=cls.classroom,
            created_by=cls.superuser,
            is_active=True,
        )
        cls.course_assignment = CourseSessionAssignment.objects.create(
            course_session=cls.course_session,
            collection=cls.classroom,
            assigned_by=cls.superuser,
        )

        cls.synthetic_content_id = get_synthetic_content_id(
            cls.course_session.id, cls.unit_node.id, "pre"
        )
        cls.unit_test_assignment = UnitTestAssignment.objects.create(
            course_session=cls.course_session,
            unit_contentnode_id=cls.unit_node.id,
            collection=cls.classroom,
            test_type=TestType.Pre,
            activated_by=cls.superuser,
        )

    def _create_prepost_masterylog(self, complete=False):
        summarylog = ContentSummaryLogFactory.create(
            user=self.user1,
            content_id=self.synthetic_content_id,
            channel_id=None,
            kind=content_kinds.QUIZ,
        )
        now = local_now()
        return MasteryLog.objects.create(
            summarylog=summarylog,
            user=self.user1,
            start_timestamp=now,
            mastery_level=-1,
            complete=complete,
            completion_timestamp=now if complete else None,
            mastery_criterion={
                "type": exercises.PRE_POST_TEST,
                "version": "A",
                "test_type": "pre",
            },
        )

    @patch("kolibri.core.notifications.api.save_notifications")
    def test_prepost_test_started_notification(self, mock_save):
        masterylog = self._create_prepost_masterylog()
        quiz_started_notification(
            masterylog, self.synthetic_content_id, self.course_session.id
        )
        assert mock_save.called
        notification = mock_save.call_args[0][0][0]
        assert notification.notification_object == NotificationObjectType.Quiz
        assert notification.notification_event == NotificationEventType.Started
        assert notification.quiz_id == self.synthetic_content_id
        assert notification.course_session_id == self.course_session.id
        assert notification.classroom_id == self.classroom.id
        assert notification.quiz_num_correct == 0
        assert notification.quiz_num_answered == 0

    def test_prepost_test_started_not_duplicated(self):
        masterylog = self._create_prepost_masterylog()
        quiz_started_notification(
            masterylog, self.synthetic_content_id, self.course_session.id
        )
        assert (
            LearnerProgressNotification.objects.filter(
                quiz_id=self.synthetic_content_id,
                notification_event=NotificationEventType.Started,
                course_session_id=self.course_session.id,
            ).count()
            == 1
        )
        # Call again — should not create a duplicate
        quiz_started_notification(
            masterylog, self.synthetic_content_id, self.course_session.id
        )
        assert (
            LearnerProgressNotification.objects.filter(
                quiz_id=self.synthetic_content_id,
                notification_event=NotificationEventType.Started,
                course_session_id=self.course_session.id,
            ).count()
            == 1
        )

    @patch("kolibri.core.notifications.api.save_notifications")
    def test_prepost_test_answered_notification(self, mock_save):
        masterylog = self._create_prepost_masterylog()
        sessionlog = ContentSessionLogFactory.create(
            user=self.user1,
            content_id=self.synthetic_content_id,
            channel_id=None,
            kind=content_kinds.QUIZ,
        )
        now = local_now()
        attemptlog = AttemptLog.objects.create(
            masterylog=masterylog,
            sessionlog=sessionlog,
            user=self.user1,
            item="test_item",
            start_timestamp=now,
            end_timestamp=now + timedelta(seconds=5),
            time_spent=5.0,
            complete=True,
            correct=1,
        )
        quiz_answered_notification(
            attemptlog, self.synthetic_content_id, self.course_session.id
        )
        assert mock_save.called
        notification = mock_save.call_args[0][0][0]
        assert notification.notification_object == NotificationObjectType.Quiz
        assert notification.notification_event == NotificationEventType.Answered
        assert notification.quiz_id == self.synthetic_content_id
        assert notification.course_session_id == self.course_session.id

    def test_prepost_test_answered_not_duplicated(self):
        masterylog = self._create_prepost_masterylog()
        sessionlog = ContentSessionLogFactory.create(
            user=self.user1,
            content_id=self.synthetic_content_id,
            channel_id=None,
            kind=content_kinds.QUIZ,
        )
        now = local_now()
        attemptlog = AttemptLog.objects.create(
            masterylog=masterylog,
            sessionlog=sessionlog,
            user=self.user1,
            item="test_item",
            start_timestamp=now,
            end_timestamp=now + timedelta(seconds=5),
            time_spent=5.0,
            complete=True,
            correct=1,
        )
        quiz_answered_notification(
            attemptlog, self.synthetic_content_id, self.course_session.id
        )
        assert (
            LearnerProgressNotification.objects.filter(
                quiz_id=self.synthetic_content_id,
                notification_event=NotificationEventType.Answered,
                course_session_id=self.course_session.id,
            ).count()
            == 1
        )
        # Call again — should not create a duplicate
        quiz_answered_notification(
            attemptlog, self.synthetic_content_id, self.course_session.id
        )
        assert (
            LearnerProgressNotification.objects.filter(
                quiz_id=self.synthetic_content_id,
                notification_event=NotificationEventType.Answered,
                course_session_id=self.course_session.id,
            ).count()
            == 1
        )

    @patch("kolibri.core.notifications.api.save_notifications")
    def test_prepost_test_completed_notification(self, mock_save):
        masterylog = self._create_prepost_masterylog(complete=True)
        sessionlog = ContentSessionLogFactory.create(
            user=self.user1,
            content_id=self.synthetic_content_id,
            channel_id=None,
            kind=content_kinds.QUIZ,
        )
        now = local_now()
        AttemptLog.objects.create(
            masterylog=masterylog,
            sessionlog=sessionlog,
            user=self.user1,
            item="test_item_1",
            start_timestamp=now,
            end_timestamp=now + timedelta(seconds=5),
            time_spent=5.0,
            complete=True,
            correct=1,
        )
        AttemptLog.objects.create(
            masterylog=masterylog,
            sessionlog=sessionlog,
            user=self.user1,
            item="test_item_2",
            start_timestamp=now,
            end_timestamp=now + timedelta(seconds=5),
            time_spent=5.0,
            complete=True,
            correct=0,
        )
        quiz_completed_notification(
            masterylog, self.synthetic_content_id, self.course_session.id
        )
        assert mock_save.called
        notification = mock_save.call_args[0][0][0]
        assert notification.notification_object == NotificationObjectType.Quiz
        assert notification.notification_event == NotificationEventType.Completed
        assert notification.quiz_id == self.synthetic_content_id
        assert notification.course_session_id == self.course_session.id
        assert notification.quiz_num_correct is not None
        assert notification.quiz_num_answered is not None

    @patch("kolibri.core.notifications.api.save_notifications")
    def test_prepost_test_not_completed_if_incomplete(self, mock_save):
        masterylog = self._create_prepost_masterylog(complete=False)
        quiz_completed_notification(
            masterylog, self.synthetic_content_id, self.course_session.id
        )
        assert not mock_save.called

    def test_prepost_test_completed_not_duplicated(self):
        masterylog = self._create_prepost_masterylog(complete=True)
        quiz_completed_notification(
            masterylog, self.synthetic_content_id, self.course_session.id
        )
        assert (
            LearnerProgressNotification.objects.filter(
                quiz_id=self.synthetic_content_id,
                notification_event=NotificationEventType.Completed,
                course_session_id=self.course_session.id,
            ).count()
            == 1
        )
        # Call again — should not create a duplicate
        quiz_completed_notification(
            masterylog, self.synthetic_content_id, self.course_session.id
        )
        assert (
            LearnerProgressNotification.objects.filter(
                quiz_id=self.synthetic_content_id,
                notification_event=NotificationEventType.Completed,
                course_session_id=self.course_session.id,
            ).count()
            == 1
        )

    def test_batch_process_masterylogs_for_quizzes_creates_prepost_notifications(self):
        """
        Regression test: the sync-time batch processor (used by the morango
        post-transfer hook to regenerate notifications for an LOD sync) used
        to filter on mastery_criterion__contains="coach_assigned", which
        pre/post-test masterylogs never have, silently dropping them. It
        should now recover the course_session_id via UnitTestAssignment
        reverse-matching and create correctly-tagged notifications.
        """
        masterylog = self._create_prepost_masterylog(complete=True)
        batch_process_masterylogs_for_quizzes([masterylog.id], [])

        started = LearnerProgressNotification.objects.filter(
            quiz_id=self.synthetic_content_id,
            notification_event=NotificationEventType.Started,
        )
        assert started.count() == 1
        assert started[0].course_session_id == self.course_session.id
        assert started[0].classroom_id == self.classroom.id

        completed = LearnerProgressNotification.objects.filter(
            quiz_id=self.synthetic_content_id,
            notification_event=NotificationEventType.Completed,
        )
        assert completed.count() == 1
        assert completed[0].course_session_id == self.course_session.id
        assert completed[0].classroom_id == self.classroom.id

    def test_batch_process_masterylogs_for_quizzes_no_notification_without_assignment(
        self,
    ):
        """
        If no UnitTestAssignment matches the synthetic content_id (e.g. the
        assignment was deleted, or this isn't actually a course pre/post
        test), no course_session_id can be recovered - no notification
        should be created rather than one with a broken/empty classroom_id.
        """
        self.unit_test_assignment.delete()
        masterylog = self._create_prepost_masterylog(complete=True)
        batch_process_masterylogs_for_quizzes([masterylog.id], [])

        assert not LearnerProgressNotification.objects.filter(
            quiz_id=self.synthetic_content_id,
        ).exists()

    def test_batch_process_masterylogs_for_quizzes_creates_prepost_answered(self):
        masterylog = self._create_prepost_masterylog()
        sessionlog = ContentSessionLogFactory.create(
            user=self.user1,
            content_id=self.synthetic_content_id,
            channel_id=None,
            kind=content_kinds.QUIZ,
        )
        now = local_now()
        attemptlog = AttemptLog.objects.create(
            masterylog=masterylog,
            sessionlog=sessionlog,
            user=self.user1,
            item="test_item",
            start_timestamp=now,
            end_timestamp=now + timedelta(seconds=5),
            time_spent=5.0,
            complete=True,
            correct=1,
        )
        batch_process_masterylogs_for_quizzes([], [attemptlog.id])

        answered = LearnerProgressNotification.objects.filter(
            quiz_id=self.synthetic_content_id,
            notification_event=NotificationEventType.Answered,
        )
        assert answered.count() == 1
        assert answered[0].course_session_id == self.course_session.id
        assert answered[0].classroom_id == self.classroom.id

    def test_batch_process_masterylogs_for_quizzes_reuses_course_session_lookup(self):
        masterylog = self._create_prepost_masterylog()
        sessionlog = ContentSessionLogFactory.create(
            user=self.user1,
            content_id=self.synthetic_content_id,
            channel_id=None,
            kind=content_kinds.QUIZ,
        )
        now = local_now()
        attemptlogs = [
            AttemptLog.objects.create(
                masterylog=masterylog,
                sessionlog=sessionlog,
                user=self.user1,
                item=f"test_item_{i}",
                start_timestamp=now,
                end_timestamp=now + timedelta(seconds=5),
                time_spent=5.0,
                complete=True,
                correct=1,
            )
            for i in range(3)
        ]

        with CaptureQueriesContext(connection) as ctx:
            batch_process_masterylogs_for_quizzes([], [a.id for a in attemptlogs])

        unit_test_assignment_queries = [
            q
            for q in ctx.captured_queries
            if "courses_unittestassignment" in q["sql"].lower()
        ]
        assert len(unit_test_assignment_queries) == 1


class CourseSessionRegressionTestCase(APITestCase):
    """
    Verify that course session notifications and lesson notifications
    create separate records and do not interfere with each other.
    """

    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        provision_device()
        cls.facility = FacilityFactory.create()
        cls.superuser = create_superuser(cls.facility)
        _get_coach_lesson_dict.cache_clear()
        exist_exam_notification.cache_clear()
        exist_exam_completed_notification.cache_clear()
        exist_examattempt_notification.cache_clear()
        cls.user1 = FacilityUserFactory.create(facility=cls.facility)
        cls.classroom = ClassroomFactory.create(parent=cls.facility)
        cls.classroom.add_member(cls.user1)

        cls.channel_id = "15f32edcec565396a1840c5413c92450"

        cls.course_node = ContentNode.objects.create(
            title="Course",
            available=True,
            id=uuid.uuid4().hex,
            content_id=uuid.uuid4().hex,
            channel_id=cls.channel_id,
            kind=content_kinds.TOPIC,
        )
        cls.lesson_node = ContentNode.objects.create(
            title="Lesson Node",
            available=True,
            id=uuid.uuid4().hex,
            content_id=uuid.uuid4().hex,
            channel_id=cls.channel_id,
            kind=content_kinds.TOPIC,
            parent=cls.course_node,
        )
        cls.resource_node = ContentNode.objects.create(
            title="Resource Node",
            available=True,
            id=uuid.uuid4().hex,
            content_id=uuid.uuid4().hex,
            channel_id=cls.channel_id,
            kind=content_kinds.DOCUMENT,
            parent=cls.lesson_node,
        )

        cls.course_session = CourseSession.objects.create(
            title="Test Course Session",
            course=cls.course_node.id,
            collection=cls.classroom,
            created_by=cls.superuser,
            is_active=True,
        )
        cls.course_assignment = CourseSessionAssignment.objects.create(
            course_session=cls.course_session,
            collection=cls.classroom,
            assigned_by=cls.superuser,
        )

    def test_course_content_started_does_not_affect_lesson_notifications(self):
        # Create a coach-created lesson containing the resource
        lesson = Lesson.objects.create(
            title="Coach Lesson",
            is_active=True,
            created_by=self.superuser,
            collection=self.classroom,
            resources=[
                {
                    "contentnode_id": self.resource_node.id,
                    "content_id": self.resource_node.content_id,
                    "channel_id": self.channel_id,
                },
            ],
        )
        LessonAssignment.objects.create(
            lesson=lesson,
            assigned_by=self.superuser,
            collection=self.classroom,
        )
        summarylog = ContentSummaryLogFactory.create(
            user=self.user1,
            content_id=self.resource_node.content_id,
            channel_id=self.channel_id,
            kind=content_kinds.DOCUMENT,
        )

        # First: existing lesson notification path
        create_summarylog(summarylog)

        lesson_notifications = LearnerProgressNotification.objects.filter(
            lesson_id=lesson.id,
            notification_object=NotificationObjectType.Resource,
            notification_event=NotificationEventType.Started,
        )
        assert lesson_notifications.count() == 1

        # Second: course session notification path (separate notifications)
        start_lesson_resource(
            summarylog,
            self.resource_node.id,
            course_session_id=self.course_session.id,
        )

        # Lesson notifications unchanged
        assert lesson_notifications.count() == 1

        # Course session notifications are separate (have course_session_id set)
        # Includes both Resource Started and Lesson Started
        course_notifications = LearnerProgressNotification.objects.filter(
            course_session_id=self.course_session.id,
            notification_event=NotificationEventType.Started,
        )
        assert course_notifications.count() == 2

        # They are distinct records
        assert not lesson_notifications.filter(
            course_session_id=self.course_session.id
        ).exists()


class CourseSessionSyncNotificationsTestCase(APITestCase):
    databases = "__all__"

    def setUp(self):
        get_assignments.cache_clear()
        _get_coach_lesson_dict.cache_clear()
        # Progress tracking queues notification calls to run after the request
        # has saved its logs; hold them so each request can run them after.
        self.queued_notifications = []
        save_queue = patch(
            "kolibri.core.logger.viewsets.progress_tracking.wrap_to_save_queue",
            lambda fn, *args, **kwargs: self.queued_notifications.append(
                lambda: fn(*args, **kwargs)
            ),
        )
        save_queue.start()
        self.addCleanup(save_queue.stop)
        self.client.login(
            username=self.user1.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )

    @classmethod
    def setUpTestData(cls):
        provision_device()
        cls.facility = FacilityFactory.create()
        cls.superuser = create_superuser(cls.facility)
        cls.user1 = FacilityUserFactory.create(facility=cls.facility)
        cls.classroom = ClassroomFactory.create(parent=cls.facility)
        cls.classroom.add_member(cls.user1)

        cls.channel_id = uuid.uuid4().hex
        cls.course_node = cls._create_node(modality=modalities.COURSE)
        cls.unit_node = cls._create_node(
            parent=cls.course_node, modality=modalities.UNIT
        )
        cls.lesson_node = cls._create_node(
            parent=cls.unit_node, modality=modalities.LESSON
        )
        cls.resource_node = cls._create_node(
            parent=cls.lesson_node, kind=content_kinds.DOCUMENT
        )
        cls.exercise_node = cls._create_node(
            parent=cls.lesson_node, kind=content_kinds.EXERCISE
        )

        cls.course_session = cls._create_course_session(cls.classroom)

    @classmethod
    def _create_node(cls, parent=None, kind=content_kinds.TOPIC, modality=None):
        return ContentNode.objects.create(
            id=uuid.uuid4().hex,
            content_id=uuid.uuid4().hex,
            channel_id=cls.channel_id,
            parent=parent,
            available=True,
            title="Node",
            kind=kind,
            modality=modality,
        )

    @classmethod
    def _create_course_session(cls, classroom):
        course_session = CourseSession.objects.create(
            title="Course Session",
            course=cls.course_node.id,
            collection=classroom,
            created_by=cls.superuser,
            is_active=True,
        )
        CourseSessionAssignment.objects.create(
            course_session=course_session,
            collection=classroom,
            assigned_by=cls.superuser,
        )
        return course_session

    def _create_sessionlog(
        self, node, start_timestamp=None, user=None, progress=0, **context
    ):
        start_timestamp = start_timestamp or local_now()
        return ContentSessionLogFactory.create(
            user=user or self.user1,
            content_id=node.content_id,
            channel_id=self.channel_id,
            kind=node.kind,
            progress=progress,
            start_timestamp=start_timestamp,
            end_timestamp=start_timestamp + timedelta(minutes=10),
            extra_fields={"context": {"node_id": node.id, **context}},
        )

    def _create_course_sessionlog(self, node, course_session=None, **kwargs):
        return self._create_sessionlog(
            node,
            course_session_id=(course_session or self.course_session).id,
            **kwargs,
        )

    def _create_course_summarylog(
        self, node, complete=False, course_session=None, user=None
    ):
        # The full device stamps the summary log's start with the creating
        # session's start, and its completion with the completing session's end.
        sessionlog = self._create_course_sessionlog(
            node, course_session, user=user, progress=1.0 if complete else 0.5
        )
        return self._create_summarylog(
            node,
            user=user,
            start_timestamp=sessionlog.start_timestamp,
            completion_timestamp=sessionlog.end_timestamp if complete else None,
        )

    def _create_summarylog(
        self,
        node,
        start_timestamp=None,
        completion_timestamp=None,
        user=None,
    ):
        return ContentSummaryLogFactory.create(
            user=user or self.user1,
            content_id=node.content_id,
            channel_id=self.channel_id,
            kind=node.kind,
            progress=1.0 if completion_timestamp else 0.5,
            start_timestamp=start_timestamp or local_now(),
            completion_timestamp=completion_timestamp,
        )

    def _create_classic_lesson(self, node):
        lesson = Lesson.objects.create(
            title="Coach Lesson",
            is_active=True,
            created_by=self.superuser,
            collection=self.classroom,
            resources=[
                {
                    "contentnode_id": node.id,
                    "content_id": node.content_id,
                    "channel_id": self.channel_id,
                },
            ],
        )
        LessonAssignment.objects.create(
            lesson=lesson, assigned_by=self.superuser, collection=self.classroom
        )
        return lesson

    def _create_failing_course_attemptlog(self):
        now = local_now()
        return AttemptLogFactory.create(
            masterylog=MasteryLogFactory.create(
                user=self.user1, summarylog=self._create_summarylog(self.exercise_node)
            ),
            sessionlog=self._create_course_sessionlog(self.exercise_node),
            user=self.user1,
            item="item",
            start_timestamp=now,
            end_timestamp=now + timedelta(seconds=10),
            interaction_history=[{"type": "answer", "correct": 0}]
            * NEEDS_HELP_NOTIFICATION_THRESHOLD,
        )

    def _course_rows(self, event):
        return set(
            LearnerProgressNotification.objects.filter(
                course_session_id__isnull=False, notification_event=event
            ).values_list(
                "notification_object",
                "course_session_id",
                "lesson_id",
                "contentnode_id",
            )
        )

    def _track_course_progress(self, node, *updates, repeat=False):
        return self._track_progress(
            node, *updates, repeat=repeat, course_session_id=self.course_session.id
        )

    def _track_progress(self, node, *updates, repeat=False, **context):
        data = {
            "node_id": node.id,
            "content_id": node.content_id,
            "channel_id": self.channel_id,
            "kind": node.kind,
            "repeat": repeat,
            **context,
        }
        if node.kind == content_kinds.EXERCISE:
            data["mastery_model"] = {"type": "m_of_n", "m": 5, "n": 5}
        response = self.client.post(
            reverse("kolibri:core:trackprogress-list"), data, format="json"
        )
        self._run_queued_notifications()
        for update in updates:
            self._update_progress(response.data["session_id"], update)
        return response.data["session_id"]

    def _update_progress(self, session_id, update):
        self.client.put(
            reverse("kolibri:core:trackprogress-detail", kwargs={"pk": session_id}),
            update,
            format="json",
        )
        self._run_queued_notifications()

    def _run_queued_notifications(self):
        while self.queued_notifications:
            self.queued_notifications.pop(0)()

    def _attempt(self, item, correct):
        return {
            "interactions": [
                {
                    "item": item,
                    "correct": correct,
                    "answer": {"response": "right" if correct else "wrong"},
                    "time_spent": 5,
                }
            ]
        }

    def _failed_attempt(self, item):
        return self._attempt(item, 0)

    def _correct_attempt(self, item):
        return self._attempt(item, 1)

    def _all_rows(self, **filters):
        return list(
            LearnerProgressNotification.objects.filter(**filters)
            .order_by(
                "notification_object",
                "notification_event",
                "lesson_id",
                "contentnode_id",
                "course_session_id",
                "timestamp",
            )
            .values_list(
                "notification_object",
                "notification_event",
                "lesson_id",
                "contentnode_id",
                "course_session_id",
                "classroom_id",
                "assignment_collections",
                "timestamp",
                "reason",
            )
        )

    def _assert_sync_recreates_full_device_rows(self, **filters):
        full_device_rows = self._all_rows(**filters)
        LearnerProgressNotification.objects.all().delete()
        get_assignments.cache_clear()
        _get_coach_lesson_dict.cache_clear()

        self._sync()
        assert self._all_rows(**filters) == full_device_rows

        self._sync()
        assert self._all_rows(**filters) == full_device_rows

    def _sync(self):
        batch_process_summarylogs(
            ContentSummaryLog.objects.values_list("id", flat=True)
        )
        batch_process_attemptlogs(AttemptLog.objects.values_list("id", flat=True))

    def test_sync_recreates_full_device_rows_for_completed_course_lesson(self):
        self._track_course_progress(self.resource_node, {"progress": 1.0})
        self._track_course_progress(
            self.exercise_node, self._failed_attempt("item"), {"progress": 1.0}
        )
        assert self._course_rows(NotificationEventType.Completed) == {
            (
                NotificationObjectType.Resource,
                self.course_session.id,
                self.lesson_node.id,
                self.resource_node.id,
            ),
            (
                NotificationObjectType.Resource,
                self.course_session.id,
                self.lesson_node.id,
                self.exercise_node.id,
            ),
            (
                NotificationObjectType.Lesson,
                self.course_session.id,
                self.lesson_node.id,
                None,
            ),
        }

        self._assert_sync_recreates_full_device_rows()

    def test_sync_recreates_full_device_rows_for_course_exercise_needing_help(self):
        self._track_course_progress(
            self.exercise_node,
            *(
                self._failed_attempt(f"item{i}")
                for i in range(NEEDS_HELP_NOTIFICATION_THRESHOLD)
            ),
        )
        assert self._course_rows(NotificationEventType.Help)

        self._assert_sync_recreates_full_device_rows()

    def _fail_then_complete(self, node, failures, **context):
        return self._track_progress(
            node,
            *(self._failed_attempt(f"item{i}") for i in range(failures)),
            {**self._correct_attempt("last"), "progress": 1.0},
            **context,
        )

    def test_sync_recreates_full_device_help_row_for_course_exercise_completed_after_failing(
        self,
    ):
        self._fail_then_complete(
            self.exercise_node,
            NEEDS_HELP_NOTIFICATION_THRESHOLD,
            course_session_id=self.course_session.id,
        )
        assert self._course_rows(NotificationEventType.Help)

        self._assert_sync_recreates_full_device_rows()

    def test_sync_recreates_full_device_help_row_for_classic_lesson_exercise_completed_after_failing(
        self,
    ):
        lesson = self._create_classic_lesson(self.exercise_node)
        self._fail_then_complete(
            self.exercise_node, NEEDS_HELP_NOTIFICATION_THRESHOLD, lesson_id=lesson.id
        )
        assert LearnerProgressNotification.objects.filter(
            lesson_id=lesson.id, notification_event=NotificationEventType.Help
        ).exists()

        self._assert_sync_recreates_full_device_rows()

    def test_help_row_for_failures_outside_lesson_is_stamped_at_lesson_attempt(self):
        lesson = self._create_classic_lesson(self.exercise_node)
        self._track_progress(
            self.exercise_node,
            *(
                self._failed_attempt(f"item{i}")
                for i in range(NEEDS_HELP_NOTIFICATION_THRESHOLD)
            ),
        )
        self._track_progress(
            self.exercise_node, self._correct_attempt("last"), lesson_id=lesson.id
        )
        help_notification = LearnerProgressNotification.objects.get(
            lesson_id=lesson.id, notification_event=NotificationEventType.Help
        )
        lesson_attempt = AttemptLog.objects.get(item="last")
        assert help_notification.timestamp == lesson_attempt.end_timestamp

    def test_help_timestamp_moves_to_completion_when_completing_answer_replaces_failure(
        self,
    ):
        lesson = self._create_classic_lesson(self.exercise_node)
        session_id = self._track_progress(
            self.exercise_node,
            *(
                self._failed_attempt(f"item{i}")
                for i in range(NEEDS_HELP_NOTIFICATION_THRESHOLD)
            ),
            lesson_id=lesson.id,
        )
        completing_answer = self._correct_attempt(
            f"item{NEEDS_HELP_NOTIFICATION_THRESHOLD - 1}"
        )
        completing_answer["interactions"][0]["replace"] = True
        self._update_progress(session_id, {**completing_answer, "progress": 1.0})
        help_notification = LearnerProgressNotification.objects.get(
            lesson_id=lesson.id, notification_event=NotificationEventType.Help
        )
        assert (
            help_notification.timestamp
            == ContentSummaryLog.objects.get().completion_timestamp
        )

        self._assert_sync_recreates_full_device_rows(
            notification_event=NotificationEventType.Help
        )

    def test_sync_creates_no_help_row_for_failures_after_completion(self):
        session_id = self._fail_then_complete(
            self.exercise_node,
            NEEDS_HELP_NOTIFICATION_THRESHOLD - 1,
            course_session_id=self.course_session.id,
        )
        self._update_progress(session_id, self._failed_attempt("after"))
        assert not self._course_rows(NotificationEventType.Help)

        self._assert_sync_recreates_full_device_rows()

    def test_sync_creates_no_help_row_for_failures_in_repeat_after_completion(self):
        lesson = self._create_classic_lesson(self.exercise_node)
        self._fail_then_complete(self.exercise_node, 0, lesson_id=lesson.id)
        self._track_progress(
            self.exercise_node,
            *(
                self._failed_attempt(f"item{i}")
                for i in range(NEEDS_HELP_NOTIFICATION_THRESHOLD)
            ),
            {**self._correct_attempt("last"), "progress": 1.0},
            repeat=True,
            lesson_id=lesson.id,
        )
        assert not LearnerProgressNotification.objects.filter(
            notification_event=NotificationEventType.Help
        ).exists()

        self._assert_sync_recreates_full_device_rows()

    def test_sync_recreates_full_device_rows_after_repeat_outside_course(self):
        lesson = self._create_classic_lesson(self.exercise_node)
        self._track_course_progress(self.resource_node, {"progress": 1.0})
        self._track_progress(self.resource_node, {"progress": 1.0}, repeat=True)
        self._track_course_progress(self.exercise_node, {"progress": 1.0})
        self._track_progress(
            self.exercise_node, {"progress": 1.0}, repeat=True, lesson_id=lesson.id
        )
        assert len(self._course_rows(NotificationEventType.Completed)) == 3

        self._assert_sync_recreates_full_device_rows()

    def test_sync_recreates_full_device_rows_after_repeat_in_course(self):
        self._track_course_progress(self.resource_node, {"progress": 1.0})
        self._track_course_progress(self.resource_node, {"progress": 1.0}, repeat=True)
        assert len(self._course_rows(NotificationEventType.Completed)) == 1

        self._assert_sync_recreates_full_device_rows()

    def test_sync_recreates_full_device_rows_for_course_review_after_library(self):
        self._track_progress(self.resource_node, {"progress": 1.0})
        self._track_course_progress(
            self.resource_node, {"time_spent_delta": 5, "progress_delta": 1.0}
        )
        assert not self._course_rows(NotificationEventType.Completed)

        self._assert_sync_recreates_full_device_rows()

    def test_sync_recreates_full_device_rows_for_library_completion_during_course(
        self,
    ):
        session_id = self._track_course_progress(self.resource_node)
        self._track_progress(self.resource_node, {"progress": 1.0})
        self._update_progress(session_id, {"time_spent_delta": 5})
        assert not self._course_rows(NotificationEventType.Completed)

        self._assert_sync_recreates_full_device_rows()

    def test_sync_recreates_full_device_rows_for_course_completion_over_three_sessions(
        self,
    ):
        self._track_course_progress(self.resource_node, {"progress_delta": 0.7})
        self._track_course_progress(self.resource_node, {"progress_delta": 0.2})
        self._track_course_progress(self.resource_node, {"progress_delta": 0.1})
        self._track_progress(self.resource_node, {"progress": 1.0}, repeat=True)
        assert self._course_rows(NotificationEventType.Completed)

        self._assert_sync_recreates_full_device_rows()

    def test_started_exercise_creates_no_started_rows(self):
        summarylog = self._create_course_summarylog(self.exercise_node)

        batch_process_summarylogs([summarylog.id])

        assert not LearnerProgressNotification.objects.filter(
            notification_event=NotificationEventType.Started
        ).exists()

    def test_resource_in_classic_lesson_and_course_creates_rows_for_each(self):
        lesson = self._create_classic_lesson(self.resource_node)
        summarylog = self._create_course_summarylog(self.resource_node, complete=True)

        batch_process_summarylogs([summarylog.id])
        batch_process_summarylogs([summarylog.id])

        rows = LearnerProgressNotification.objects.filter(
            notification_object=NotificationObjectType.Resource
        )
        assert sorted(
            rows.values_list("lesson_id", "course_session_id", "notification_event")
        ) == sorted(
            [
                (lesson.id, None, NotificationEventType.Started),
                (lesson.id, None, NotificationEventType.Completed),
                (
                    self.lesson_node.id,
                    self.course_session.id,
                    NotificationEventType.Started,
                ),
                (
                    self.lesson_node.id,
                    self.course_session.id,
                    NotificationEventType.Completed,
                ),
            ]
        )

    def test_resource_opened_outside_course_creates_no_course_rows(self):
        self._create_sessionlog(self.resource_node)
        summarylog = self._create_summarylog(
            self.resource_node, completion_timestamp=local_now()
        )

        batch_process_summarylogs([summarylog.id])

        assert not LearnerProgressNotification.objects.exists()

    def test_resource_opened_in_one_of_two_course_sessions_creates_rows_for_it(self):
        other_classroom = ClassroomFactory.create(parent=self.facility)
        other_classroom.add_member(self.user1)
        other_session = self._create_course_session(other_classroom)
        summarylog = self._create_course_summarylog(
            self.resource_node, course_session=other_session
        )

        batch_process_summarylogs([summarylog.id])

        assert set(
            LearnerProgressNotification.objects.filter(
                notification_object=NotificationObjectType.Resource
            ).values_list("course_session_id", "classroom_id")
        ) == {(other_session.id, other_classroom.id)}

    def test_exercise_in_classic_lesson_and_course_creates_help_rows_for_each(self):
        lesson = self._create_classic_lesson(self.exercise_node)
        attemptlog = self._create_failing_course_attemptlog()

        batch_process_attemptlogs([attemptlog.id])
        batch_process_attemptlogs([attemptlog.id])

        assert sorted(
            LearnerProgressNotification.objects.filter(
                notification_event=NotificationEventType.Help
            ).values_list("lesson_id", "course_session_id")
        ) == sorted([(lesson.id, None), (self.lesson_node.id, self.course_session.id)])

    def test_unassigned_course_session_creates_no_course_rows(self):
        summarylog = self._create_course_summarylog(self.resource_node, complete=True)
        attemptlog = self._create_failing_course_attemptlog()
        CourseSessionAssignment.objects.filter(
            course_session=self.course_session
        ).delete()

        batch_process_summarylogs([summarylog.id])
        batch_process_attemptlogs([attemptlog.id])

        assert not LearnerProgressNotification.objects.exists()

    def test_course_session_deactivated_before_sync_creates_course_rows(self):
        summarylog = self._create_course_summarylog(self.resource_node, complete=True)
        attemptlog = self._create_failing_course_attemptlog()
        CourseSession.objects.filter(id=self.course_session.id).update(is_active=False)

        batch_process_summarylogs([summarylog.id])
        batch_process_attemptlogs([attemptlog.id])

        assert self._course_rows(NotificationEventType.Completed)
        assert self._course_rows(NotificationEventType.Help)

    def test_resource_completed_outside_course_creates_no_course_completed_rows(
        self,
    ):
        sessionlog = self._create_course_sessionlog(self.resource_node)
        library_sessionlog = self._create_sessionlog(
            self.resource_node,
            start_timestamp=sessionlog.end_timestamp + timedelta(minutes=1),
            progress=1.0,
        )
        summarylog = self._create_summarylog(
            self.resource_node,
            start_timestamp=sessionlog.start_timestamp,
            completion_timestamp=library_sessionlog.end_timestamp,
        )

        batch_process_summarylogs([summarylog.id])

        assert self._course_rows(NotificationEventType.Started)
        assert not self._course_rows(NotificationEventType.Completed)

    def test_resource_started_outside_course_creates_no_course_started_rows(self):
        library_sessionlog = self._create_sessionlog(self.resource_node)
        sessionlog = self._create_course_sessionlog(
            self.resource_node,
            start_timestamp=library_sessionlog.end_timestamp + timedelta(minutes=1),
            progress=1.0,
        )
        summarylog = self._create_summarylog(
            self.resource_node,
            start_timestamp=library_sessionlog.start_timestamp,
            completion_timestamp=sessionlog.end_timestamp,
        )

        batch_process_summarylogs([summarylog.id])

        assert not self._course_rows(NotificationEventType.Started)
        assert self._course_rows(NotificationEventType.Completed)

    def test_summarylogs_beyond_sqlite_variable_limit_create_course_rows(self):
        if connection.vendor != "sqlite" or not hasattr(
            connection.connection, "setlimit"
        ):
            self.skipTest("Needs sqlite3.Connection.setlimit (Python 3.11+)")
        learners = [
            FacilityUserFactory.create(facility=self.facility) for _ in range(20)
        ]
        for learner in learners:
            self.classroom.add_member(learner)
            self._create_course_summarylog(self.resource_node, user=learner)
        old_limit = connection.connection.setlimit(
            sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 10
        )
        self.addCleanup(
            connection.connection.setlimit,
            sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER,
            old_limit,
        )

        batch_process_summarylogs(
            ContentSummaryLog.objects.values_list("id", flat=True)
        )

        assert set(
            LearnerProgressNotification.objects.filter(
                course_session_id=self.course_session.id,
                notification_object=NotificationObjectType.Resource,
            ).values_list("user_id", flat=True)
        ) == {learner.id for learner in learners}
