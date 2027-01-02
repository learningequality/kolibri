"""
Tests that ensure the correct items are returned from api calls.
Also tests whether the users with permissions can create logs.
"""

import uuid
from datetime import timedelta
from unittest.mock import patch

from django.core.exceptions import MultipleObjectsReturned
from django.db import connection
from django.db import DatabaseError
from django.db import IntegrityError
from django.db import transaction
from django.http.cookie import SimpleCookie
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from le_utils.constants import content_kinds
from le_utils.constants import exercises
from le_utils.constants import modalities
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework.test import APITestCase
from rest_framework.test import APITransactionTestCase

from kolibri.core.auth.models import Classroom
from kolibri.core.auth.test.helpers import provision_device
from kolibri.core.auth.test.test_api import DUMMY_PASSWORD
from kolibri.core.auth.test.test_api import FacilityFactory
from kolibri.core.content.models import AssessmentMetaData
from kolibri.core.content.models import ContentNode
from kolibri.core.courses.models import CourseSession
from kolibri.core.courses.models import CourseSessionAssignment
from kolibri.core.courses.models import UnitTestAssignment
from kolibri.core.exams.models import Exam
from kolibri.core.exams.models import ExamAssignment
from kolibri.core.lessons.models import Lesson
from kolibri.core.lessons.models import LessonAssignment
from kolibri.core.logger.constants import interaction_types
from kolibri.core.logger.utils.pre_post_test import get_synthetic_content_id
from kolibri.core.notifications.api import create_summarylog
from kolibri.core.notifications.api import parse_attemptslog
from kolibri.core.notifications.api import parse_summarylog
from kolibri.core.notifications.api import quiz_answered_notification
from kolibri.core.notifications.api import quiz_completed_notification
from kolibri.core.notifications.api import quiz_started_notification
from kolibri.utils.time_utils import local_now

from ..models import AttemptLog
from ..models import ContentSessionLog
from ..models import ContentSummaryLog
from ..models import MasteryLog
from .factory_logger import FacilityUserFactory


def create_assigned_quiz_for_user(user):
    coach = FacilityUserFactory.create(facility=user.facility)
    classroom = Classroom.objects.create(name="classroom", parent=user.facility)
    classroom.add_member(user)

    quiz = Exam.objects.create(
        title="quiz", question_count=5, collection=classroom, creator=coach, active=True
    )
    ExamAssignment.objects.create(exam=quiz, collection=classroom, assigned_by=coach)
    return quiz


def create_assigned_lesson_for_user(user):
    coach = FacilityUserFactory(facility=user.facility)
    classroom = Classroom.objects.create(name="classroom", parent=user.facility)
    classroom.add_member(user)
    lesson = Lesson.objects.create(
        title="lesson", created_by=coach, collection=classroom
    )
    LessonAssignment.objects.create(
        lesson=lesson, collection=classroom, assigned_by=coach
    )
    return lesson


def create_assigned_course_for_user(user, channel_id, content_id):
    coach = FacilityUserFactory.create(facility=user.facility)
    classroom = Classroom.objects.create(name="classroom", parent=user.facility)
    classroom.add_coach(coach)
    classroom.add_member(user)
    course = CourseSession.objects.create(
        course=uuid.uuid4().hex,
        title="course",
        collection=classroom,
        created_by=coach,
    )
    course = ContentNode.objects.create(
        id=uuid.uuid4().hex,
        channel_id=channel_id,
        content_id=content_id,
        available=True,
        modality=modalities.COURSE,
        title="Course 1",
        description="A course",
    )
    course_session = CourseSession.objects.create(
        is_active=True,
        collection=classroom,
        created_by=coach,
        course=course.id,
        title=course.title,
        description=course.description,
    )
    CourseSessionAssignment.objects.create(
        course_session=course_session,
        collection=classroom,
        assigned_by=coach,
    )
    return course_session


def selects_in_write_transaction(captured):
    sqls = [query["sql"] for query in captured.captured_queries]
    start = next(i for i, sql in enumerate(sqls) if sql.startswith("SAVEPOINT"))
    end = next(i for i, sql in enumerate(sqls) if sql.startswith("RELEASE SAVEPOINT"))
    return [sql for sql in sqls[start:end] if sql.startswith("SELECT")]


class ProgressTrackingViewSetStartSessionFreshTestCase(APITestCase):
    databases = "__all__"

    def setUp(self):
        self.facility = FacilityFactory.create()
        # provision device to pass the setup_wizard middleware check
        provision_device()
        self.user = FacilityUserFactory.create(facility=self.facility)

        self.channel_id = uuid.uuid4().hex
        self.content_id = uuid.uuid4().hex

        self.node = ContentNode.objects.create(
            channel_id=self.channel_id,
            content_id=self.content_id,
            id=uuid.uuid4().hex,
            kind=content_kinds.VIDEO,
        )

    def _make_request(self, data, delete_keys=None):
        post_data = {
            "node_id": self.node.id,
            "content_id": self.node.content_id,
            "channel_id": self.node.channel_id,
            "kind": self.node.kind,
        }
        for key in delete_keys or []:
            del post_data[key]
        post_data.update(data)
        return self.client.post(
            reverse("kolibri:core:trackprogress-list"),
            data=post_data,
            format="json",
        )

    def test_start_session_anonymous_succeeds(self):
        self.client.cookies = SimpleCookie({"visitor_id": uuid.uuid4().hex})
        response = self._make_request({})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(ContentSessionLog.objects.all().count(), 1)
        log = ContentSessionLog.objects.get()
        self.assertEqual(log.content_id, self.content_id)
        self.assertEqual(log.channel_id, self.channel_id)
        self.assertIsNotNone(log.visitor_id)
        self.assertEqual(self.node.kind, log.kind)
        self.assertEqual(log.extra_fields["context"]["node_id"], self.node.id)
        self.assertEqual(ContentSummaryLog.objects.all().count(), 0)
        result = response.json()
        self.assertEqual(result["progress"], 0)
        self.assertEqual(result["time_spent"], 0)
        self.assertEqual(result["complete"], False)
        self.assertEqual(result["extra_fields"], {})
        self.assertEqual(result["context"]["node_id"], self.node.id)

    def test_start_session_logged_in_succeeds(self):
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        response = self._make_request({})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(ContentSessionLog.objects.all().count(), 1)
        log = ContentSessionLog.objects.get()
        self.assertEqual(log.content_id, self.content_id)
        self.assertEqual(log.channel_id, self.channel_id)
        self.assertEqual(log.extra_fields["context"]["node_id"], self.node.id)
        self.assertEqual(self.node.kind, log.kind)
        self.assertEqual(ContentSummaryLog.objects.all().count(), 1)
        log = ContentSummaryLog.objects.get()
        self.assertEqual(log.content_id, self.content_id)
        self.assertEqual(log.channel_id, self.channel_id)
        self.assertEqual(ContentSummaryLog.objects.all().count(), 1)
        result = response.json()
        self.assertEqual(result["progress"], 0)
        self.assertEqual(result["time_spent"], 0)
        self.assertEqual(result["complete"], False)
        self.assertEqual(result["extra_fields"], {})
        self.assertEqual(result["context"]["node_id"], self.node.id)

    def _create_exercise_node(self):
        node = ContentNode.objects.create(
            channel_id=self.channel_id,
            content_id=uuid.uuid4().hex,
            id=uuid.uuid4().hex,
            kind=content_kinds.EXERCISE,
        )
        AssessmentMetaData.objects.create(
            mastery_model={"type": exercises.M_OF_N, "m": 8, "n": 10},
            contentnode=node,
            id=uuid.uuid4().hex,
            number_of_assessments=20,
        )
        return node

    def _start_exercise_session(self, node):
        return self.client.post(
            reverse("kolibri:core:trackprogress-list"),
            data={
                "node_id": node.id,
                "content_id": node.content_id,
                "channel_id": node.channel_id,
                "kind": node.kind,
                "mastery_model": {"type": exercises.M_OF_N, "m": 8, "n": 10},
            },
            format="json",
        )

    def test_start_session_rollback_sends_no_notification(self):
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        with patch(
            "kolibri.core.logger.viewsets.progress_tracking.wrap_to_save_queue"
        ) as save_queue_mock:
            with patch.object(ContentSessionLog, "save", side_effect=DatabaseError):
                with self.assertRaises(DatabaseError):
                    self._make_request({})

        save_queue_mock.assert_not_called()
        self.assertEqual(ContentSummaryLog.objects.count(), 0)

    def test_start_session_non_unique_integrity_error_is_not_retried(self):
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        with patch.object(
            ContentSessionLog, "save", side_effect=IntegrityError
        ) as save_mock:
            with self.assertRaises(IntegrityError):
                self._make_request({})

        save_mock.assert_called_once()

    def test_start_session_fresh_exercise_masterylog_id_is_stable(self):
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        response = self._start_exercise_session(self._create_exercise_node())

        self.assertEqual(response.status_code, 200)
        masterylog = MasteryLog.objects.get()
        self.assertEqual(
            masterylog._morango_source_id,
            f"{masterylog.summarylog_id}:{masterylog.mastery_level}",
        )

    def test_start_session_two_fresh_exercises_succeeds(self):
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        response = self._start_exercise_session(self._create_exercise_node())
        self.assertEqual(response.status_code, 200)

        response = self._start_exercise_session(self._create_exercise_node())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(MasteryLog.objects.count(), 2)

    def test_start_session_logged_in_lesson_succeeds(self):
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        lesson = create_assigned_lesson_for_user(self.user)
        lesson_id = lesson.id
        node_id = self.node.id
        with patch(
            "kolibri.core.logger.viewsets.progress_tracking.wrap_to_save_queue"
        ) as save_queue_mock:
            response = self._make_request(
                {
                    "lesson_id": lesson_id,
                    "node_id": node_id,
                }
            )
            save_queue_mock.assert_called()
            self.assertEqual(save_queue_mock.mock_calls[0][1][0], create_summarylog)
            self.assertIsInstance(
                save_queue_mock.mock_calls[0][1][1], ContentSummaryLog
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(ContentSessionLog.objects.all().count(), 1)
        log = ContentSessionLog.objects.get()
        self.assertEqual(log.content_id, self.content_id)
        self.assertEqual(log.channel_id, self.channel_id)
        self.assertEqual(log.extra_fields["context"]["node_id"], self.node.id)
        self.assertEqual(log.extra_fields["context"]["lesson_id"], lesson.id)
        self.assertEqual(ContentSummaryLog.objects.all().count(), 1)
        log = ContentSummaryLog.objects.get()
        self.assertEqual(log.content_id, self.content_id)
        self.assertEqual(log.channel_id, self.channel_id)
        self.assertEqual(ContentSummaryLog.objects.all().count(), 1)
        result = response.json()
        self.assertEqual(result["progress"], 0)
        self.assertEqual(result["time_spent"], 0)
        self.assertEqual(result["complete"], False)
        self.assertEqual(result["extra_fields"], {})
        self.assertEqual(result["context"]["node_id"], self.node.id)
        self.assertEqual(result["context"]["lesson_id"], lesson.id)

    def test_start_session_anonymous_lesson_fails(self):
        lesson = create_assigned_lesson_for_user(self.user)
        lesson_id = lesson.id
        node_id = self.node.id
        response = self._make_request(
            {
                "lesson_id": lesson_id,
                "node_id": node_id,
            }
        )
        self.assertEqual(response.status_code, 403)

    def test_start_assessment_session_anonymous_succeeds(self):
        response = self._make_request({})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(ContentSessionLog.objects.all().count(), 1)
        log = ContentSessionLog.objects.get()
        self.assertEqual(log.content_id, self.content_id)
        self.assertEqual(log.channel_id, self.channel_id)
        self.assertEqual(ContentSummaryLog.objects.all().count(), 0)

    def test_start_assessment_session_logged_in_succeeds(self):
        self.node.kind = content_kinds.EXERCISE
        self.node.save()
        mastery_model = {"type": exercises.M_OF_N, "m": 8, "n": 10}
        AssessmentMetaData.objects.create(
            mastery_model=mastery_model,
            contentnode=self.node,
            id=uuid.uuid4().hex,
            number_of_assessments=20,
        )
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        response = self._make_request(
            {
                "mastery_model": mastery_model,
            }
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["mastery_criterion"], mastery_model)
        self.assertEqual(ContentSessionLog.objects.all().count(), 1)
        log = ContentSessionLog.objects.get()
        self.assertEqual(log.content_id, self.content_id)
        self.assertEqual(log.channel_id, self.channel_id)
        self.assertEqual(ContentSummaryLog.objects.all().count(), 1)
        log = ContentSummaryLog.objects.get()
        self.assertEqual(log.content_id, self.content_id)
        self.assertEqual(log.channel_id, self.channel_id)
        self.assertEqual(ContentSummaryLog.objects.all().count(), 1)
        log = MasteryLog.objects.get()
        self.assertEqual(log.mastery_criterion, mastery_model)
        result = response.json()
        self.assertEqual(result["progress"], 0)
        self.assertEqual(result["time_spent"], 0)
        self.assertEqual(result["complete"], False)
        self.assertEqual(result["extra_fields"], {})
        self.assertEqual(result["pastattempts"], [])
        self.assertEqual(result["totalattempts"], 0)
        self.assertEqual(result["context"]["node_id"], self.node.id)

    def test_start_assessment_session_anonymous_coach_assigned_fails(self):
        coach = FacilityUserFactory.create(facility=self.facility)

        quiz = Exam.objects.create(
            title="quiz", question_count=5, collection=self.facility, creator=coach
        )

        post_data = {
            "quiz_id": quiz.id,
        }
        response = self.client.post(
            reverse("kolibri:core:trackprogress-list"),
            data=post_data,
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_start_assessment_session_logged_in_coach_assigned_not_assigned_fails(self):
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        coach = FacilityUserFactory.create(facility=self.facility)

        quiz = Exam.objects.create(
            title="quiz", question_count=5, collection=self.facility, creator=coach
        )

        post_data = {
            "quiz_id": quiz.id,
        }
        response = self.client.post(
            reverse("kolibri:core:trackprogress-list"),
            data=post_data,
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_start_assessment_session_logged_in_coach_assigned_succeeds(self):
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        quiz = create_assigned_quiz_for_user(self.user)

        post_data = {
            "quiz_id": quiz.id,
        }
        with patch(
            "kolibri.core.logger.viewsets.progress_tracking.wrap_to_save_queue"
        ) as save_queue_mock:
            response = self.client.post(
                reverse("kolibri:core:trackprogress-list"),
                data=post_data,
                format="json",
            )
            save_queue_mock.assert_called()
            self.assertEqual(
                save_queue_mock.mock_calls[0][1][0], quiz_started_notification
            )
            self.assertIsInstance(save_queue_mock.mock_calls[0][1][1], MasteryLog)
            self.assertIsInstance(save_queue_mock.mock_calls[0][1][2], str)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["mastery_criterion"],
            {"type": exercises.QUIZ, "coach_assigned": True},
        )
        self.assertEqual(ContentSessionLog.objects.all().count(), 1)
        log = ContentSessionLog.objects.get()
        self.assertEqual(log.content_id, quiz.id)
        self.assertEqual(content_kinds.QUIZ, log.kind)
        self.assertIsNone(log.channel_id)
        self.assertEqual(log.extra_fields["context"]["quiz_id"], quiz.id)
        self.assertEqual(ContentSummaryLog.objects.all().count(), 1)
        log = ContentSummaryLog.objects.get()
        self.assertEqual(log.content_id, quiz.id)
        self.assertIsNone(log.channel_id)
        self.assertEqual(ContentSummaryLog.objects.all().count(), 1)
        log = MasteryLog.objects.get()
        self.assertEqual(
            log.mastery_criterion, {"type": exercises.QUIZ, "coach_assigned": True}
        )
        result = response.json()
        self.assertEqual(result["progress"], 0)
        self.assertEqual(result["time_spent"], 0)
        self.assertEqual(result["complete"], False)
        self.assertEqual(result["extra_fields"], {})
        self.assertEqual(result["pastattempts"], [])
        self.assertEqual(result["totalattempts"], 0)
        self.assertEqual(result["context"]["quiz_id"], quiz.id)

    def test_start_assessment_session_logged_in_coach_assigned_quiz_not_active_fails(
        self,
    ):
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        quiz = create_assigned_quiz_for_user(self.user)
        quiz.active = False
        quiz.save()

        post_data = {
            "quiz_id": quiz.id,
        }
        with patch(
            "kolibri.core.logger.viewsets.progress_tracking.wrap_to_save_queue"
        ) as save_queue_mock:
            response = self.client.post(
                reverse("kolibri:core:trackprogress-list"),
                data=post_data,
                format="json",
            )
            save_queue_mock.assert_not_called()

        self.assertEqual(response.status_code, 403)

    def test_start_assessment_session_logged_in_practice_quiz_succeeds(self):
        self.node.kind = content_kinds.EXERCISE
        self.node.options = {"modality": modalities.QUIZ}
        self.node.save()
        mastery_model = {"type": exercises.M_OF_N, "m": 8, "n": 10}
        AssessmentMetaData.objects.create(
            mastery_model=mastery_model,
            contentnode=self.node,
            id=uuid.uuid4().hex,
            number_of_assessments=20,
        )
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        response = self._make_request(
            {
                "mastery_model": {"type": exercises.QUIZ},
            }
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["mastery_criterion"], {"type": exercises.QUIZ})
        self.assertEqual(ContentSessionLog.objects.all().count(), 1)
        log = ContentSessionLog.objects.get()
        self.assertEqual(log.content_id, self.content_id)
        self.assertEqual(log.channel_id, self.channel_id)
        self.assertEqual(ContentSummaryLog.objects.all().count(), 1)
        log = ContentSummaryLog.objects.get()
        self.assertEqual(log.content_id, self.content_id)
        self.assertEqual(log.channel_id, self.channel_id)
        self.assertEqual(ContentSummaryLog.objects.all().count(), 1)
        log = MasteryLog.objects.get()
        self.assertEqual(log.mastery_criterion, {"type": exercises.QUIZ})
        self.assertLess(log.mastery_level, 0)
        result = response.json()
        self.assertEqual(result["progress"], 0)
        self.assertEqual(result["time_spent"], 0)
        self.assertEqual(result["complete"], False)
        self.assertEqual(result["extra_fields"], {})
        self.assertEqual(result["pastattempts"], [])
        self.assertEqual(result["totalattempts"], 0)
        self.assertEqual(result["context"]["node_id"], self.node.id)

    def test_start_session_node_id_no_channel_id_fails(self):
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        response = self._make_request({}, delete_keys=["channel_id"])

        self.assertEqual(response.status_code, 400)

    def test_start_session_node_id_no_content_id_fails(self):
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        response = self._make_request({}, delete_keys=["content_id"])

        self.assertEqual(response.status_code, 400)

    def test_start_session_node_id_course_session_id_anonymous_fails(self):
        course_session = create_assigned_course_for_user(
            self.user, channel_id=self.channel_id, content_id=self.content_id
        )
        response = self._make_request({"course_session_id": course_session.id})

        self.assertEqual(response.status_code, 403)

    def test_start_session_node_id_course_session_id_non_existent_fails(self):
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        response = self._make_request(
            {
                "course_session_id": uuid.uuid4().hex,
            }
        )

        self.assertEqual(response.status_code, 400)

    def test_start_session_node_id_course_session_id_and_lesson_id_fails(self):
        course_session = create_assigned_course_for_user(
            self.user, channel_id=self.channel_id, content_id=self.content_id
        )
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        response = self._make_request(
            {
                "course_session_id": course_session.id,
                "lesson_id": uuid.uuid4().hex,
            }
        )

        self.assertEqual(response.status_code, 400)

    def test_start_session_node_id_course_session_id_succeeds(self):
        course_session = create_assigned_course_for_user(
            self.user, channel_id=self.channel_id, content_id=self.content_id
        )
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        response = self._make_request(
            {
                "course_session_id": course_session.id,
            }
        )

        self.assertEqual(response.status_code, 200)

    def test_start_session_node_id_course_session_id_not_assigned_fails(self):
        _ = create_assigned_course_for_user(
            self.user, channel_id=self.channel_id, content_id=self.content_id
        )
        other_classroom = Classroom.objects.create(
            name="other_classroom", parent=self.facility
        )
        other_coach = FacilityUserFactory.create(facility=self.facility)
        wrong_course_session = CourseSession.objects.create(
            course=uuid.uuid4().hex,
            title="course",
            collection=other_classroom,
            created_by=other_coach,
        )
        CourseSessionAssignment.objects.create(
            course_session=wrong_course_session,
            collection=other_classroom,
            assigned_by=other_coach,
        )
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        response = self._make_request(
            {
                "course_session_id": wrong_course_session.id,
            }
        )

        self.assertEqual(response.status_code, 400)

    def test_start_session_unit_id_without_test_type_fails(self):
        course_session = create_assigned_course_for_user(
            self.user, channel_id=self.channel_id, content_id=self.content_id
        )
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        response = self.client.post(
            reverse("kolibri:core:trackprogress-list"),
            data={
                "unit_id": uuid.uuid4().hex,
                "course_session_id": course_session.id,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_start_session_unit_id_without_course_session_id_fails(self):
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        response = self.client.post(
            reverse("kolibri:core:trackprogress-list"),
            data={
                "unit_id": uuid.uuid4().hex,
                "test_type": "pre",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_start_session_unit_id_with_node_id_fails(self):
        course_session = create_assigned_course_for_user(
            self.user, channel_id=self.channel_id, content_id=self.content_id
        )
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        response = self._make_request(
            {
                "unit_id": uuid.uuid4().hex,
                "test_type": "pre",
                "course_session_id": course_session.id,
            }
        )
        self.assertEqual(response.status_code, 400)

    def test_start_session_unit_id_with_quiz_id_fails(self):
        quiz = create_assigned_quiz_for_user(self.user)
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        response = self.client.post(
            reverse("kolibri:core:trackprogress-list"),
            data={
                "unit_id": uuid.uuid4().hex,
                "test_type": "pre",
                "quiz_id": quiz.id,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_start_session_node_id_has_mastery_model_not_exercise_fails(self):
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        response = self._make_request({"mastery_model": {"type": "do_all"}})

        self.assertEqual(response.status_code, 400)

    def test_start_session_node_id_no_mastery_model_exercise_fails(self):
        self.node.kind = content_kinds.EXERCISE
        self.node.save()
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        response = self._make_request({})

        self.assertEqual(response.status_code, 400)

    def tearDown(self):
        self.client.logout()


class ProgressTrackingViewSetStartSessionInAtomicBlockTestCase(APITransactionTestCase):
    databases = "__all__"

    def setUp(self):
        self.facility = FacilityFactory.create()
        provision_device()
        self.user = FacilityUserFactory.create(facility=self.facility)
        self.node = ContentNode.objects.create(
            channel_id=uuid.uuid4().hex,
            content_id=uuid.uuid4().hex,
            id=uuid.uuid4().hex,
            kind=content_kinds.VIDEO,
        )
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )

    def test_start_session_inside_atomic_block_raises(self):
        with transaction.atomic():
            with self.assertRaises(RuntimeError):
                self.client.post(
                    reverse("kolibri:core:trackprogress-list"),
                    data={
                        "node_id": self.node.id,
                        "content_id": self.node.content_id,
                        "channel_id": self.node.channel_id,
                        "kind": self.node.kind,
                    },
                    format="json",
                )


class ProgressTrackingPrePostTestSessionTestCase(APITestCase):
    """Tests for the pre/post test progress tracking entry path."""

    databases = "__all__"

    def setUp(self):
        self.facility = FacilityFactory.create()
        provision_device()
        self.user = FacilityUserFactory.create(facility=self.facility)
        self.channel_id = uuid.uuid4().hex
        self.content_id = uuid.uuid4().hex
        self.course_session = create_assigned_course_for_user(
            self.user, channel_id=self.channel_id, content_id=self.content_id
        )
        self.unit_id = uuid.uuid4().hex
        self.unit_test_assignments = {
            test_type: UnitTestAssignment.objects.create(
                course_session=self.course_session,
                unit_contentnode_id=self.unit_id,
                collection=self.course_session.collection,
                test_type=test_type,
                activated_by=self.course_session.created_by,
            )
            for test_type in ("pre", "post")
        }
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )

    def _start_pre_post_session(self, test_type="pre", unit_id=None, **data):
        return self.client.post(
            reverse("kolibri:core:trackprogress-list"),
            data={
                "unit_id": unit_id or self.unit_id,
                "test_type": test_type,
                "course_session_id": self.course_session.id,
                **data,
            },
            format="json",
        )

    def _update_session(self, start_response, data):
        return self.client.put(
            reverse(
                "kolibri:core:trackprogress-detail",
                kwargs={"pk": start_response.json()["session_id"]},
            ),
            data=data,
            format="json",
        )

    def _answer(self, correct, replace=False):
        return {
            "item": "question_1",
            "answer": {"response": str(correct)},
            "correct": correct,
            "complete": True,
            "time_spent": 5,
            "replace": replace,
        }

    def _close_test(self, test_type):
        unit_test_assignment = self.unit_test_assignments[test_type]
        unit_test_assignment.closed = True
        unit_test_assignment.save()

    def test_start_session_test_not_open_fails(self):
        UnitTestAssignment.objects.all().delete()

        response = self._start_pre_post_session("pre")

        self.assertEqual(response.status_code, 403)
        self.assertFalse(ContentSummaryLog.objects.filter(user=self.user).exists())

    def test_start_session_closed_test_fails(self):
        self._close_test("pre")

        response = self._start_pre_post_session("pre")

        self.assertEqual(response.status_code, 403)
        self.assertFalse(ContentSummaryLog.objects.filter(user=self.user).exists())

    def test_start_session_other_test_type_open_fails(self):
        self.unit_test_assignments["post"].delete()

        response = self._start_pre_post_session("post")

        self.assertEqual(response.status_code, 403)

    def test_start_session_course_session_no_longer_assigned_fails(self):
        self.course_session.assignments.all().delete()

        response = self._start_pre_post_session("pre")

        self.assertEqual(response.status_code, 403)
        self.assertFalse(ContentSummaryLog.objects.filter(user=self.user).exists())

    def test_update_session_course_session_no_longer_assigned_fails(self):
        start_response = self._start_pre_post_session("post")
        self.course_session.assignments.all().delete()

        response = self._update_session(
            start_response, {"interactions": [self._answer(1)]}
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(AttemptLog.objects.exists())

    def test_start_session_other_unit_open_fails(self):
        response = self._start_pre_post_session("pre", unit_id=uuid.uuid4().hex)

        self.assertEqual(response.status_code, 403)

    def test_start_session_submitted_test_returns_complete(self):
        start_response = self._start_pre_post_session("post")
        self._update_session(start_response, {"progress": 1})

        response = self._start_pre_post_session("post")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["complete"])

    def test_start_session_repeat_submitted_test_fails(self):
        start_response = self._start_pre_post_session("post")
        self._update_session(start_response, {"progress": 1})

        response = self._start_pre_post_session("post", repeat=True)

        self.assertEqual(response.status_code, 400)
        self.assertEqual(MasteryLog.objects.count(), 1)

    def test_update_session_open_test_succeeds(self):
        start_response = self._start_pre_post_session("post")

        response = self._update_session(
            start_response, {"interactions": [self._answer(0)]}
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(AttemptLog.objects.get().correct, 0)

    def test_update_session_closed_test_fails(self):
        start_response = self._start_pre_post_session("post")
        self._close_test("post")

        response = self._update_session(
            start_response, {"interactions": [self._answer(1)]}
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(AttemptLog.objects.exists())

    def test_update_session_submitted_test_answer_fails(self):
        start_response = self._start_pre_post_session("post")
        self._update_session(
            start_response, {"progress": 1, "interactions": [self._answer(0)]}
        )

        response = self._update_session(
            start_response, {"interactions": [self._answer(1, replace=True)]}
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(AttemptLog.objects.get().correct, 0)

    def test_start_pre_test_session_succeeds(self):
        response = self._start_pre_post_session("pre")
        self.assertEqual(response.status_code, 200)

    def test_start_post_test_session_succeeds(self):
        response = self._start_pre_post_session("post")
        self.assertEqual(response.status_code, 200)

    def test_response_contains_mastery_criterion(self):
        response = self._start_pre_post_session("pre")
        result = response.json()
        mastery = result["mastery_criterion"]
        self.assertEqual(mastery["type"], "pre_post_test")
        self.assertIn(mastery["version"], ("A", "B"))
        self.assertEqual(mastery["test_type"], "pre")

    def test_response_contains_context_with_unit_id(self):
        response = self._start_pre_post_session("pre")
        result = response.json()
        self.assertEqual(result["context"]["unit_id"], self.unit_id)
        self.assertEqual(result["context"]["course_session_id"], self.course_session.id)
        self.assertNotIn("node_id", result["context"])

    def test_ab_version_is_deterministic(self):
        """Same inputs always produce the same A/B version."""
        r1 = self._start_pre_post_session("pre")
        r2 = self._start_pre_post_session("pre")
        self.assertEqual(
            r1.json()["mastery_criterion"]["version"],
            r2.json()["mastery_criterion"]["version"],
        )

    def test_pre_and_post_get_opposite_versions(self):
        """If pre is A, post must be B, and vice versa."""
        r_pre = self._start_pre_post_session("pre")
        r_post = self._start_pre_post_session("post")
        pre_version = r_pre.json()["mastery_criterion"]["version"]
        post_version = r_post.json()["mastery_criterion"]["version"]
        self.assertNotEqual(pre_version, post_version)
        self.assertEqual({pre_version, post_version}, {"A", "B"})

    def test_synthetic_content_id_is_deterministic(self):
        """Same inputs always produce the same synthetic content_id."""
        self._start_pre_post_session("pre")
        log1 = ContentSummaryLog.objects.get(user=self.user)
        content_id_1 = log1.content_id
        # Delete and re-start — should get the same content_id
        ContentSessionLog.objects.all().delete()
        ContentSummaryLog.objects.all().delete()
        MasteryLog.objects.all().delete()
        self._start_pre_post_session("pre")
        log2 = ContentSummaryLog.objects.get(user=self.user)
        self.assertEqual(content_id_1, log2.content_id)

    def test_pre_and_post_get_distinct_content_ids(self):
        """Pre-test and post-test for the same unit get different content_ids."""
        self._start_pre_post_session("pre")
        self._start_pre_post_session("post")
        summary_logs = ContentSummaryLog.objects.filter(user=self.user)
        content_ids = list(summary_logs.values_list("content_id", flat=True))
        self.assertEqual(len(content_ids), 2)
        self.assertNotEqual(content_ids[0], content_ids[1])

    def test_session_creates_logs_with_quiz_kind_and_no_channel(self):
        """Pre/post test logs use kind=QUIZ and channel_id=None like coach quizzes."""
        self._start_pre_post_session("pre")
        session_log = ContentSessionLog.objects.get()
        self.assertEqual(session_log.kind, content_kinds.QUIZ)
        self.assertIsNone(session_log.channel_id)
        summary_log = ContentSummaryLog.objects.get(user=self.user)
        self.assertEqual(summary_log.kind, content_kinds.QUIZ)

    def test_anonymous_user_fails(self):
        self.client.logout()
        response = self.client.post(
            reverse("kolibri:core:trackprogress-list"),
            data={
                "unit_id": self.unit_id,
                "test_type": "pre",
                "course_session_id": self.course_session.id,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_mastery_log_has_negative_mastery_level(self):
        """Pre/post tests use negative mastery_level like quizzes."""
        self._start_pre_post_session("pre")
        mastery_log = MasteryLog.objects.get()
        self.assertLess(mastery_log.mastery_level, 0)

    def test_session_resumption_returns_existing_mastery_log(self):
        """Re-starting the same test resumes the existing mastery log."""
        r1 = self._start_pre_post_session("pre")
        mastery_level_1 = r1.json()["context"]["mastery_level"]
        r2 = self._start_pre_post_session("pre")
        mastery_level_2 = r2.json()["context"]["mastery_level"]
        self.assertEqual(mastery_level_1, mastery_level_2)
        self.assertEqual(MasteryLog.objects.count(), 1)

    def test_pre_and_post_create_separate_mastery_logs(self):
        """Pre-test and post-test create separate mastery logs (different content_ids)."""
        self._start_pre_post_session("pre")
        self._start_pre_post_session("post")
        self.assertEqual(MasteryLog.objects.count(), 2)

    def test_response_includes_pastattempts_and_totalattempts(self):
        """Response includes attempt tracking fields."""
        response = self._start_pre_post_session("pre")
        result = response.json()
        self.assertIn("pastattempts", result)
        self.assertIn("totalattempts", result)
        self.assertEqual(result["totalattempts"], 0)
        self.assertEqual(result["complete"], False)


class ProgressTrackingViewSetStartSessionResumeTestCase(APITestCase):
    databases = "__all__"

    def setUp(self):
        self.facility = FacilityFactory.create()
        # provision device to pass the setup_wizard middleware check
        provision_device()
        self.user = FacilityUserFactory.create(facility=self.facility)

        self.user = FacilityUserFactory.create(facility=self.facility)

        self.channel_id = uuid.uuid4().hex
        self.content_id = uuid.uuid4().hex

        self.node = ContentNode.objects.create(
            channel_id=self.channel_id,
            content_id=self.content_id,
            id=uuid.uuid4().hex,
            kind=content_kinds.VIDEO,
        )

        self.session_log = ContentSessionLog.objects.create(
            user=self.user,
            content_id=self.content_id,
            channel_id=self.channel_id,
            start_timestamp=local_now(),
            end_timestamp=local_now(),
            kind="video",
            extra_fields={"context": {"node_id": self.node.id}},
        )
        self.summary_log = ContentSummaryLog.objects.create(
            user=self.user,
            content_id=self.content_id,
            channel_id=self.channel_id,
            start_timestamp=local_now(),
            end_timestamp=local_now(),
            kind="video",
        )
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )

    def _make_request(self, data):
        post_data = {
            "node_id": self.node.id,
            "content_id": self.node.content_id,
            "channel_id": self.node.channel_id,
            "kind": self.node.kind,
        }
        post_data.update(data)
        return self.client.post(
            reverse("kolibri:core:trackprogress-list"),
            data=post_data,
            format="json",
        )

    def test_start_session_logged_in_succeeds(self):
        new_channel_id = uuid.uuid4().hex
        self.node.channel_id = new_channel_id
        self.node.save()
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        response = self._make_request({})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(ContentSessionLog.objects.all().count(), 2)
        log = ContentSessionLog.objects.filter(channel_id=new_channel_id).get()
        self.assertEqual(log.content_id, self.content_id)
        self.assertEqual(log.channel_id, new_channel_id)
        self.assertEqual(ContentSummaryLog.objects.all().count(), 1)
        session_id = log.id
        self.summary_log.refresh_from_db()
        log = self.summary_log
        self.assertEqual(log.content_id, self.content_id)
        self.assertEqual(log.channel_id, new_channel_id)
        data = response.json()
        self.assertEqual(log.time_spent, data["time_spent"])
        self.assertEqual(log.progress, data["progress"])
        self.assertEqual(log.extra_fields, data["extra_fields"])
        self.assertEqual(self.node.id, data["context"]["node_id"])
        self.assertEqual(session_id, data["session_id"])

    def test_start_session_updates_summarylog_morango_dirty_bit(self):
        self.summary_log.save(update_dirty_bit_to=False)
        self.summary_log.refresh_from_db()
        self.assertFalse(self.summary_log._morango_dirty_bit)

        response = self._make_request({})

        self.assertEqual(response.status_code, 200)
        self.summary_log.refresh_from_db()
        self.assertTrue(self.summary_log._morango_dirty_bit)

    def tearDown(self):
        self.client.logout()


class ProgressTrackingViewSetStartSessionAssessmentResumeTestCase(APITestCase):
    databases = "__all__"

    def setUp(self):
        self.facility = FacilityFactory.create()
        # provision device to pass the setup_wizard middleware check
        provision_device()
        self.user = FacilityUserFactory.create(facility=self.facility)

        self.channel_id = uuid.uuid4().hex
        self.content_id = uuid.uuid4().hex

        self.node = ContentNode.objects.create(
            channel_id=self.channel_id,
            content_id=self.content_id,
            id=uuid.uuid4().hex,
            kind=content_kinds.EXERCISE,
        )
        self.mastery_model = {"type": exercises.M_OF_N, "m": 8, "n": 10}
        self.assessmentmetadata = AssessmentMetaData.objects.create(
            mastery_model=self.mastery_model,
            contentnode=self.node,
            id=uuid.uuid4().hex,
            number_of_assessments=20,
        )

        self.session_log = ContentSessionLog.objects.create(
            user=self.user,
            content_id=self.content_id,
            channel_id=self.channel_id,
            start_timestamp=local_now(),
            end_timestamp=local_now(),
            kind="exercise",
            extra_fields={"context": {"node_id": self.node.id, "mastery_level": 1}},
        )
        self.summary_log = ContentSummaryLog.objects.create(
            user=self.user,
            content_id=self.content_id,
            channel_id=self.channel_id,
            start_timestamp=local_now(),
            end_timestamp=local_now(),
            kind="exercise",
            time_spent=17,
        )

        self.mastery_log = MasteryLog.objects.create(
            mastery_criterion=self.mastery_model,
            summarylog=self.summary_log,
            start_timestamp=self.summary_log.start_timestamp,
            user=self.user,
            mastery_level=1,
            time_spent=7,
        )
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )

    def _make_request(self, data):
        post_data = {
            "node_id": self.node.id,
            "content_id": self.node.content_id,
            "channel_id": self.node.channel_id,
            "kind": self.node.kind,
            "mastery_model": self.assessmentmetadata.mastery_model,
        }
        post_data.update(data)
        return self.client.post(
            reverse("kolibri:core:trackprogress-list"),
            data=post_data,
            format="json",
        )

    def test_start_assessment_session_logged_in_succeeds(self):
        new_channel_id = uuid.uuid4().hex
        self.node.channel_id = new_channel_id
        self.node.save()
        response = self._make_request({})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["mastery_criterion"], self.mastery_model)
        self.assertEqual(ContentSessionLog.objects.all().count(), 2)
        log = ContentSessionLog.objects.filter(channel_id=new_channel_id).get()
        self.assertEqual(log.content_id, self.content_id)
        self.assertEqual(log.channel_id, new_channel_id)
        self.assertEqual(ContentSummaryLog.objects.all().count(), 1)
        session_id = log.id
        log = ContentSummaryLog.objects.get()
        self.assertEqual(log.content_id, self.content_id)
        self.assertEqual(log.channel_id, new_channel_id)
        self.assertEqual(ContentSummaryLog.objects.all().count(), 1)
        data = response.json()
        self.assertEqual(log.progress, data["progress"])
        self.assertEqual(log.extra_fields, data["extra_fields"])
        self.assertEqual(self.node.id, data["context"]["node_id"])
        self.assertEqual(session_id, data["session_id"])
        log = MasteryLog.objects.get()
        self.assertEqual(log.time_spent, data["time_spent"])
        self.assertEqual(log.mastery_level, data["context"]["mastery_level"])
        self.assertEqual(log.mastery_level, data["context"]["mastery_level"])
        self.assertEqual(log.mastery_criterion, self.mastery_model)
        self.assertEqual(data["mastery_criterion"], self.mastery_model)
        self.assertEqual(log.complete, data["complete"])

    def test_start_assessment_session_logged_in_practice_quiz_succeeds(self):
        new_channel_id = uuid.uuid4().hex
        self.node.channel_id = new_channel_id
        self.node.options["modality"] = modalities.QUIZ
        self.node.save()
        self.mastery_log.delete()
        self.mastery_log.mastery_level = -10
        self.mastery_log.mastery_criterion = {"type": exercises.QUIZ}
        self.mastery_log.save()
        response = self._make_request(
            {
                "mastery_model": {"type": exercises.QUIZ},
            }
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["mastery_criterion"], {"type": exercises.QUIZ})
        self.assertEqual(ContentSessionLog.objects.all().count(), 2)
        log = ContentSessionLog.objects.filter(channel_id=new_channel_id).get()
        self.assertEqual(log.content_id, self.content_id)
        self.assertEqual(log.channel_id, new_channel_id)
        self.assertEqual(ContentSummaryLog.objects.all().count(), 1)
        session_id = log.id
        log = ContentSummaryLog.objects.get()
        self.assertEqual(log.content_id, self.content_id)
        self.assertEqual(log.channel_id, new_channel_id)
        self.assertEqual(ContentSummaryLog.objects.all().count(), 1)
        data = response.json()
        self.assertEqual(log.progress, data["progress"])
        self.assertEqual(log.extra_fields, data["extra_fields"])
        self.assertEqual(self.node.id, data["context"]["node_id"])
        self.assertEqual(session_id, data["session_id"])
        log = MasteryLog.objects.get(mastery_level=-10)
        self.assertEqual(log.time_spent, data["time_spent"])
        self.assertEqual(log.mastery_level, data["context"]["mastery_level"])
        self.assertEqual(log.mastery_level, data["context"]["mastery_level"])
        self.assertEqual(log.mastery_criterion, {"type": exercises.QUIZ})
        self.assertEqual(data["mastery_criterion"], {"type": exercises.QUIZ})
        self.assertEqual(log.complete, data["complete"])

    def test_start_assessment_session_logged_in_changed_mastery_model_succeeds(self):
        self.assessmentmetadata.mastery_model = {
            "type": exercises.M_OF_N,
            "m": 9,
            "n": 10,
        }
        self.assessmentmetadata.save()
        response = self._make_request({})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["mastery_criterion"], self.mastery_model)
        log = MasteryLog.objects.get()
        self.assertEqual(log.mastery_criterion, self.mastery_model)

    def test_start_assessment_session_logged_in_completed_no_new(self):
        self.mastery_log.complete = True
        self.mastery_log.save()
        response = self._make_request({})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(MasteryLog.objects.all().count(), 1)

    def test_start_assessment_session_logged_in_completed_practice_quiz_no_new(self):
        self.node.options["modality"] = modalities.QUIZ
        self.node.save()
        self.mastery_log.delete()
        self.mastery_log.mastery_level = -10
        self.mastery_log.mastery_criterion = {"type": exercises.QUIZ}
        self.mastery_log.complete = True
        self.mastery_log.save()
        response = self._make_request({"mastery_model": {"type": exercises.QUIZ}})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(MasteryLog.objects.all().count(), 1)

    def test_start_assessment_session_logged_in_previous_completed_no_new(self):
        self.mastery_log.complete = True
        self.mastery_log.save()
        self.mastery_log = MasteryLog.objects.create(
            mastery_criterion=self.mastery_model,
            summarylog=self.summary_log,
            start_timestamp=self.summary_log.start_timestamp,
            user=self.user,
            mastery_level=2,
        )
        response = self._make_request({})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(MasteryLog.objects.all().count(), 2)
        self.assertEqual(response.data["complete"], False)

    def test_start_assessment_session_logged_in_completed_repeat_new(self):
        self.mastery_log.complete = True
        self.mastery_log.save()
        response = self._make_request(
            {
                "repeat": True,
            }
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(MasteryLog.objects.all().count(), 2)

    def test_start_assessment_session_logged_in_completed_practice_quiz_repeat_new(
        self,
    ):
        self.node.options["modality"] = modalities.QUIZ
        self.node.save()
        self.mastery_log.delete()
        self.mastery_log.mastery_level = -10
        self.mastery_log.mastery_criterion = {"type": exercises.QUIZ}
        self.mastery_log.complete = True
        self.mastery_log.save()
        response = self._make_request(
            {
                "mastery_model": {"type": exercises.QUIZ},
                "repeat": True,
            }
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(MasteryLog.objects.all().count(), 2)

    def test_start_assessment_session_logged_in_with_history(self):
        timestamp = local_now()
        interaction = {
            "type": interaction_types.ANSWER,
            "answer": {"response": "hinty mchintyson"},
            "correct": 0,
        }
        for i in range(self.mastery_model["n"] + 5):
            AttemptLog.objects.create(
                masterylog=self.mastery_log,
                sessionlog=self.session_log,
                start_timestamp=timestamp,
                end_timestamp=timestamp,
                correct=0,
                item=f"test_item_id{i}",
                user=self.user,
                answer=interaction["answer"],
                interaction_history=[interaction],
            )
        response = self._make_request({})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["totalattempts"], self.mastery_model["n"] + 5)
        self.assertEqual(len(response.json()["pastattempts"]), self.mastery_model["n"])

    def test_start_assessment_session_logged_in_with_history_unknown_type(self):
        timestamp = local_now()
        interaction = {
            "type": interaction_types.ANSWER,
            "answer": {"response": "hinty mchintyson"},
            "correct": 0,
        }
        self.mastery_log.mastery_criterion = {"type": "unknown"}
        self.mastery_log.save()
        for i in range(15):
            AttemptLog.objects.create(
                masterylog=self.mastery_log,
                sessionlog=self.session_log,
                start_timestamp=timestamp,
                end_timestamp=timestamp,
                correct=0,
                item=f"test_item_id{i}",
                user=self.user,
                answer=interaction["answer"],
                interaction_history=[interaction],
            )
        response = self._make_request({})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["totalattempts"], 15)
        self.assertEqual(len(response.json()["pastattempts"]), 10)

    def test_start_assessment_session_logged_in_with_history_in_a_row_type(self):
        timestamp = local_now()
        interaction = {
            "type": interaction_types.ANSWER,
            "answer": {"response": "hinty mchintyson"},
            "correct": 0,
        }
        self.mastery_log.mastery_criterion = {"type": exercises.NUM_CORRECT_IN_A_ROW_2}
        self.mastery_log.save()
        for i in range(15):
            AttemptLog.objects.create(
                masterylog=self.mastery_log,
                sessionlog=self.session_log,
                start_timestamp=timestamp,
                end_timestamp=timestamp,
                correct=0,
                item=f"test_item_id{i}",
                user=self.user,
                answer=interaction["answer"],
                interaction_history=[interaction],
            )
        response = self._make_request({})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["totalattempts"], 15)
        self.assertEqual(len(response.json()["pastattempts"]), 2)

    def test_start_assessment_session_logged_in_with_history_practice_quiz_type(self):
        timestamp = local_now()
        interaction = {
            "type": interaction_types.ANSWER,
            "answer": {"response": "hinty mchintyson"},
            "correct": 0,
        }
        self.node.options["modality"] = modalities.QUIZ
        self.node.save()
        self.mastery_log.delete()
        self.mastery_log.mastery_criterion = {"type": exercises.QUIZ}
        self.mastery_log.mastery_level = -10
        self.mastery_log.save()
        for i in range(15):
            AttemptLog.objects.create(
                masterylog=self.mastery_log,
                sessionlog=self.session_log,
                start_timestamp=timestamp,
                end_timestamp=timestamp,
                correct=0,
                item=f"{i}test_item_id",
                user=self.user,
                answer=interaction["answer"],
                interaction_history=[interaction],
            )
        response = self._make_request({"mastery_model": {"type": exercises.QUIZ}})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["totalattempts"], 15)
        self.assertEqual(len(response.json()["pastattempts"]), 15)

    def test_start_assessment_session_logged_in_with_history_practice_quiz_type_exercise_collision(
        self,
    ):
        """
        Test that if an exercise masterylog exists for this practice quiz that doesn't interfere with
        the quiz.
        """
        timestamp = local_now()
        interaction = {
            "type": interaction_types.ANSWER,
            "answer": {"response": "hinty mchintyson"},
            "correct": 0,
        }
        for i in range(15):
            AttemptLog.objects.create(
                masterylog=self.mastery_log,
                sessionlog=self.session_log,
                start_timestamp=timestamp,
                end_timestamp=timestamp,
                correct=0,
                item=f"{i}test_item_id",
                user=self.user,
                answer=interaction["answer"],
                interaction_history=[interaction],
            )
        self.node.options["modality"] = modalities.QUIZ
        self.node.save()
        self.mastery_log = MasteryLog.objects.create(
            mastery_criterion={"type": exercises.QUIZ},
            summarylog=self.summary_log,
            start_timestamp=self.summary_log.start_timestamp,
            user=self.user,
            mastery_level=-10,
        )
        for i in range(15):
            AttemptLog.objects.create(
                masterylog=self.mastery_log,
                sessionlog=self.session_log,
                start_timestamp=timestamp,
                end_timestamp=timestamp,
                correct=0,
                item=f"{i}test_item_id",
                user=self.user,
                answer=interaction["answer"],
                interaction_history=[interaction],
            )
        response = self._make_request({"mastery_model": {"type": exercises.QUIZ}})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["totalattempts"], 15)
        self.assertEqual(len(response.json()["pastattempts"]), 15)

    def _make_filter_miss_once(self, manager):
        real_filter = manager.filter
        calls = []

        def filter_miss_once(*args, **kwargs):
            if not calls:
                calls.append(True)
                return manager.none()
            return real_filter(*args, **kwargs)

        return filter_miss_once

    def test_start_assessment_session_masterylog_create_race_succeeds(self):
        with patch.object(
            MasteryLog.objects,
            "filter",
            side_effect=self._make_filter_miss_once(MasteryLog.objects),
        ):
            response = self._make_request({})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(MasteryLog.objects.count(), 1)
        data = response.json()
        self.assertEqual(data["context"]["mastery_level"], 1)
        self.assertEqual(data["time_spent"], self.mastery_log.time_spent)
        self.assertEqual(ContentSessionLog.objects.count(), 2)
        self.assertEqual(
            ContentSessionLog.objects.exclude(id=self.session_log.id).get().id,
            data["session_id"],
        )

    def test_start_assessment_session_summarylog_create_race_succeeds(self):
        with patch.object(
            ContentSummaryLog.objects,
            "filter",
            side_effect=self._make_filter_miss_once(ContentSummaryLog.objects),
        ):
            response = self._make_request({})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(ContentSummaryLog.objects.count(), 1)
        self.assertEqual(MasteryLog.objects.count(), 1)
        data = response.json()
        self.assertEqual(data["time_spent"], self.mastery_log.time_spent)
        self.assertEqual(ContentSessionLog.objects.count(), 2)

    def tearDown(self):
        self.client.logout()


class ProgressTrackingViewSetStartSessionCoachQuizResumeTestCase(APITestCase):
    databases = "__all__"

    def setUp(self):
        self.facility = FacilityFactory.create()
        # provision device to pass the setup_wizard middleware check
        provision_device()
        self.user = FacilityUserFactory.create(facility=self.facility)

        self.quiz = create_assigned_quiz_for_user(self.user)

        self.content_id = self.quiz.id

        self.session_log = ContentSessionLog.objects.create(
            user=self.user,
            content_id=self.content_id,
            start_timestamp=local_now(),
            end_timestamp=local_now(),
            kind="quiz",
            extra_fields={"context": {"quiz_id": self.quiz.id, "mastery_level": -1}},
        )
        self.summary_log = ContentSummaryLog.objects.create(
            user=self.user,
            content_id=self.content_id,
            start_timestamp=local_now(),
            end_timestamp=local_now(),
            kind="quiz",
            time_spent=24,
        )

        self.mastery_log = MasteryLog.objects.create(
            mastery_criterion={"type": exercises.QUIZ, "coach_assigned": True},
            summarylog=self.summary_log,
            start_timestamp=self.summary_log.start_timestamp,
            user=self.user,
            mastery_level=-1,
            time_spent=17,
        )
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )

    def _make_request(self, data):
        return self.client.post(
            reverse("kolibri:core:trackprogress-list"),
            data=data,
            format="json",
        )

    def test_start_assessment_session_logged_in_succeeds(self):
        response = self._make_request(
            {
                "quiz_id": self.content_id,
            }
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["mastery_criterion"], self.mastery_log.mastery_criterion
        )
        self.assertEqual(ContentSessionLog.objects.all().count(), 2)
        self.assertEqual(ContentSummaryLog.objects.all().count(), 1)
        log = ContentSummaryLog.objects.get()
        self.assertEqual(log.content_id, self.content_id)
        self.assertIsNone(log.channel_id)
        self.assertEqual(ContentSummaryLog.objects.all().count(), 1)
        self.assertEqual(self.mastery_log.time_spent, response.json()["time_spent"])

    def test_start_assessment_session_logged_in_quiz_not_active_fails(self):
        self.quiz.active = False
        self.quiz.save()
        response = self._make_request(
            {
                "quiz_id": self.content_id,
            }
        )

        self.assertEqual(response.status_code, 403)

    def test_start_assessment_session_logged_in_quiz_archived_fails(self):
        self.quiz.archive = True
        self.quiz.save()
        response = self._make_request(
            {
                "quiz_id": self.content_id,
            }
        )

        self.assertEqual(response.status_code, 403)

    def test_start_assessment_session_logged_in_quiz_complete_fails(self):
        self.mastery_log.complete = True
        self.mastery_log.save()
        response = self._make_request(
            {
                "quiz_id": self.content_id,
            }
        )

        self.assertEqual(response.status_code, 403)

    def test_start_assessment_session_logged_in_completed_repeat_fails(self):
        self.mastery_log.complete = True
        self.mastery_log.save()
        response = self._make_request(
            {
                "quiz_id": self.content_id,
                "repeat": True,
            }
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(MasteryLog.objects.all().count(), 1)

    def test_start_assessment_session_logged_in_with_history_assigned_quiz(self):
        timestamp = local_now()
        interaction = {
            "type": interaction_types.ANSWER,
            "answer": {"response": "hinty mchintyson"},
            "correct": 0,
        }
        self.mastery_log.mastery_criterion = {
            "type": exercises.QUIZ,
            "coach_assigned": True,
        }
        self.mastery_log.save()
        for i in range(15):
            AttemptLog.objects.create(
                masterylog=self.mastery_log,
                sessionlog=self.session_log,
                start_timestamp=timestamp,
                end_timestamp=timestamp,
                correct=0,
                item=f"{i}:test_item_id",
                user=self.user,
                answer=interaction["answer"],
                interaction_history=[interaction],
            )
        response = self._make_request(
            {
                "quiz_id": self.content_id,
            }
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["totalattempts"], 15)
        self.assertEqual(len(response.json()["pastattempts"]), 15)
        for attempt in response.json()["pastattempts"]:
            number, item = attempt["item"].split(":")
            self.assertEqual(item, "test_item_id")
            self.assertTrue(0 <= int(number) < 15)

    def tearDown(self):
        self.client.logout()


class ProgressTrackingViewSetStartSessionNodeTestContentTestCase(APITestCase):
    databases = "__all__"

    def setUp(self):
        self.facility = FacilityFactory.create()
        # provision device to pass the setup_wizard middleware check
        provision_device()
        self.user = FacilityUserFactory.create(facility=self.facility)
        self.channel_id = uuid.uuid4().hex
        self.course_session = create_assigned_course_for_user(
            self.user, channel_id=self.channel_id, content_id=uuid.uuid4().hex
        )
        self.unit_id = uuid.uuid4().hex
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )

    def _start_node_session(self, content_id, **data):
        return self.client.post(
            reverse("kolibri:core:trackprogress-list"),
            data={
                "node_id": uuid.uuid4().hex,
                "content_id": content_id,
                "channel_id": uuid.uuid4().hex,
                "kind": content_kinds.EXERCISE,
                "mastery_model": {"type": exercises.QUIZ},
                **data,
            },
            format="json",
        )

    def test_start_session_closed_quiz_content_id_fails(self):
        quiz = create_assigned_quiz_for_user(self.user)
        response = self.client.post(
            reverse("kolibri:core:trackprogress-list"),
            data={"quiz_id": quiz.id},
            format="json",
        )
        self.client.put(
            reverse(
                "kolibri:core:trackprogress-detail",
                kwargs={"pk": response.json()["session_id"]},
            ),
            data={"progress": 1},
            format="json",
        )
        quiz.active = False
        quiz.archive = True
        quiz.save()

        response = self._start_node_session(quiz.id, repeat=True)

        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            MasteryLog.objects.filter(summarylog__content_id=quiz.id).count(), 1
        )
        self.assertEqual(ContentSummaryLog.objects.get(content_id=quiz.id).progress, 1)

    def test_start_session_pre_post_test_mastery_model_fails(self):
        content_id = get_synthetic_content_id(
            self.course_session.id, self.unit_id, "pre"
        )

        response = self._start_node_session(
            content_id, mastery_model={"type": exercises.PRE_POST_TEST}
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(
            ContentSummaryLog.objects.filter(content_id=content_id).exists()
        )

    def test_unit_session_does_not_resume_node_session_attempt(self):
        UnitTestAssignment.objects.create(
            course_session=self.course_session,
            unit_contentnode_id=self.unit_id,
            collection=self.course_session.collection,
            test_type="pre",
            activated_by=self.course_session.created_by,
        )
        content_id = get_synthetic_content_id(
            self.course_session.id, self.unit_id, "pre"
        )
        response = self._start_node_session(content_id)
        self.client.put(
            reverse(
                "kolibri:core:trackprogress-detail",
                kwargs={"pk": response.json()["session_id"]},
            ),
            data={"progress": 1},
            format="json",
        )

        response = self.client.post(
            reverse("kolibri:core:trackprogress-list"),
            data={
                "unit_id": self.unit_id,
                "test_type": "pre",
                "course_session_id": self.course_session.id,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["mastery_criterion"]["type"], exercises.PRE_POST_TEST
        )
        self.assertFalse(response.json()["complete"])

    def test_node_session_does_not_complete_closed_unit_test_attempt(self):
        unit_test_assignment = UnitTestAssignment.objects.create(
            course_session=self.course_session,
            unit_contentnode_id=self.unit_id,
            collection=self.course_session.collection,
            test_type="pre",
            activated_by=self.course_session.created_by,
        )
        self.client.post(
            reverse("kolibri:core:trackprogress-list"),
            data={
                "unit_id": self.unit_id,
                "test_type": "pre",
                "course_session_id": self.course_session.id,
            },
            format="json",
        )
        unit_test_assignment.closed = True
        unit_test_assignment.save()
        content_id = get_synthetic_content_id(
            self.course_session.id, self.unit_id, "pre"
        )

        response = self._start_node_session(content_id)
        self.client.put(
            reverse(
                "kolibri:core:trackprogress-detail",
                kwargs={"pk": response.json()["session_id"]},
            ),
            data={
                "progress": 1,
                "interactions": [
                    {
                        "item": "question_1",
                        "answer": {"response": "1"},
                        "correct": 1,
                        "complete": True,
                        "time_spent": 5,
                    }
                ],
            },
            format="json",
        )

        pre_test_log = MasteryLog.objects.get(
            mastery_criterion__contains=exercises.PRE_POST_TEST
        )
        self.assertFalse(pre_test_log.complete)
        self.assertFalse(pre_test_log.attemptlogs.exists())

    def test_start_session_practice_quiz_in_course_succeeds(self):
        response = self._start_node_session(
            uuid.uuid4().hex, course_session_id=self.course_session.id
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["mastery_criterion"], {"type": exercises.QUIZ})

    def tearDown(self):
        self.client.logout()


class UpdateSessionBase:
    def _make_request(self, data):
        data["context"] = {"node_id": self.node.id}
        return self.client.put(
            reverse(
                "kolibri:core:trackprogress-detail", kwargs={"pk": self.session_log.id}
            ),
            data=data,
            format="json",
        )

    def test_update_session_succeeds(self):
        response = self._make_request({})

        self.assertEqual(response.status_code, 200)

    def test_update_session_progress_delta_succeeds(self):
        self._update_logs("progress", 0.1)
        response = self._make_request(
            {
                "progress_delta": 0.1,
            }
        )

        self.assertEqual(response.status_code, 200)
        self._assert_logs_value("progress", 0.2)

    def test_update_session_progress_delta_overflow_succeeds(self):
        self._update_logs("progress", 0.9)
        response = self._make_request(
            {
                "progress_delta": 0.9,
            }
        )

        self.assertEqual(response.status_code, 200)
        self._assert_logs_value("progress", 1.0)

    def test_update_session_progress_delta_asymptotic_succeeds(self):
        self._update_logs("progress", 0.666)
        response = self._make_request(
            {
                "progress_delta": 0.3331,
            }
        )

        self.assertEqual(response.status_code, 200)
        self._assert_logs_value("progress", 1.0)

    def test_update_session_absolute_progress_succeeds(self):
        self._update_logs("progress", 0.3)
        response = self._make_request(
            {
                "progress": 0.1,
            }
        )

        self.assertEqual(response.status_code, 200)
        self._assert_logs_value("progress", 0.1)

    def test_update_session_absolute_progress_and_progress_delta_fails(self):
        response = self._make_request(
            {
                "progress": 0.1,
                "progress_delta": 0.1,
            }
        )

        self.assertEqual(response.status_code, 400)

    def test_update_session_time_spent_delta(self):
        self._update_logs("time_spent", 30)
        response = self._make_request(
            {
                "time_spent_delta": 40,
            }
        )

        self.assertEqual(response.status_code, 200)
        self._assert_logs_value("time_spent", 70)


class ProgressTrackingViewSetAnonymousUpdateSessionTestCase(
    UpdateSessionBase, APITestCase
):
    def setUp(self):
        self.facility = FacilityFactory.create()
        # provision device to pass the setup_wizard middleware check
        provision_device()

        self.channel_id = uuid.uuid4().hex
        self.content_id = uuid.uuid4().hex

        self.node = ContentNode.objects.create(
            channel_id=self.channel_id,
            content_id=self.content_id,
            id=uuid.uuid4().hex,
            kind=content_kinds.VIDEO,
        )

        self.session_log = ContentSessionLog.objects.create(
            content_id=self.content_id,
            channel_id=self.channel_id,
            start_timestamp=local_now(),
            end_timestamp=local_now(),
            kind="video",
            extra_fields={"context": {"node_id": self.node.id}},
        )

    def _update_logs(self, field, value):
        setattr(self.session_log, field, value)
        self.session_log.save()

    def _assert_logs_value(self, field, value):
        self.session_log.refresh_from_db()
        self.assertEqual(getattr(self.session_log, field), value)

    def test_update_session_absolute_progress_triggers_completion(self):
        self._update_logs("progress", 0.3)
        response = self._make_request(
            {
                "progress": 1.0,
            }
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["complete"], True)

    def test_update_session_progress_delta_triggers_completion(self):
        self._update_logs("progress", 0.9)
        response = self._make_request(
            {
                "progress_delta": 0.1,
            }
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["complete"], True)

    def test_wrong_user_session_404(self):
        user = FacilityUserFactory.create(facility=self.facility)
        session_log = ContentSessionLog.objects.create(
            user=user,
            content_id=self.content_id,
            channel_id=self.channel_id,
            start_timestamp=local_now(),
            end_timestamp=local_now(),
            kind="video",
            extra_fields={"context": {"node_id": self.node.id}},
        )
        response = self.client.put(
            reverse("kolibri:core:trackprogress-detail", kwargs={"pk": session_log.id}),
            data={},
            format="json",
        )
        self.assertEqual(response.status_code, 404)


class ProgressTrackingViewSetLoggedInUpdateSessionTestCase(
    UpdateSessionBase, APITestCase
):
    databases = "__all__"

    def setUp(self):
        self.facility = FacilityFactory.create()
        # provision device to pass the setup_wizard middleware check
        provision_device()
        self.user = FacilityUserFactory.create(facility=self.facility)

        self.channel_id = uuid.uuid4().hex
        self.content_id = uuid.uuid4().hex

        self.node = ContentNode.objects.create(
            channel_id=self.channel_id,
            content_id=self.content_id,
            id=uuid.uuid4().hex,
            kind=content_kinds.VIDEO,
        )

        self.session_log = ContentSessionLog.objects.create(
            user=self.user,
            content_id=self.content_id,
            channel_id=self.channel_id,
            start_timestamp=local_now(),
            end_timestamp=local_now(),
            kind="video",
            extra_fields={"context": {"node_id": self.node.id}},
        )
        self.summary_log = ContentSummaryLog.objects.create(
            user=self.user,
            content_id=self.content_id,
            channel_id=self.channel_id,
            start_timestamp=local_now(),
            end_timestamp=local_now(),
            kind="video",
        )
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )

    def _update_logs(self, field, value):
        setattr(self.session_log, field, value)
        setattr(self.summary_log, field, value)
        self.session_log.save()
        self.summary_log.save()

    def _assert_logs_value(self, field, value):
        self.session_log.refresh_from_db()
        self.assertEqual(getattr(self.session_log, field), value)
        self.summary_log.refresh_from_db()
        self.assertEqual(getattr(self.summary_log, field), value)

    def test_update_session_absolute_progress_triggers_completion(self):
        self._update_logs("progress", 0.3)
        response = self._make_request(
            {
                "progress": 1.0,
            }
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["complete"], True)
        log = ContentSummaryLog.objects.get()
        self.assertEqual(1.0, log.progress)

    def test_update_session_absolute_progress_in_lesson_triggers_completion(self):
        self._update_logs("progress", 0.3)
        lesson = create_assigned_lesson_for_user(self.user)
        lesson_id = lesson.id
        self.session_log.extra_fields = {
            "context": {"node_id": self.node.id, "lesson_id": lesson_id}
        }
        self.session_log.save()
        with patch(
            "kolibri.core.logger.viewsets.progress_tracking.wrap_to_save_queue"
        ) as save_queue_mock:
            response = self._make_request(
                {
                    "progress": 1.0,
                }
            )
            save_queue_mock.assert_called()
            self.assertEqual(save_queue_mock.mock_calls[0][1][0], parse_summarylog)
            self.assertIsInstance(
                save_queue_mock.mock_calls[0][1][1], ContentSummaryLog
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["complete"], True)
        log = ContentSummaryLog.objects.get()
        self.assertEqual(1.0, log.progress)

    def test_update_session_progress_delta_triggers_completion(self):
        self._update_logs("progress", 0.9)
        response = self._make_request(
            {
                "progress_delta": 0.1,
            }
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["complete"], True)
        log = ContentSummaryLog.objects.get()
        self.assertEqual(1.0, log.progress)

    def test_update_session_sets_morango_dirty_bit_for_session_and_summary_logs(self):
        self.session_log.save(update_dirty_bit_to=False)
        self.summary_log.save(update_dirty_bit_to=False)

        self.session_log.refresh_from_db()
        self.summary_log.refresh_from_db()
        self.assertFalse(self.session_log._morango_dirty_bit)
        self.assertFalse(self.summary_log._morango_dirty_bit)

        response = self._make_request(
            {
                "progress_delta": 0.1,
            }
        )

        self.assertEqual(response.status_code, 200)
        self.session_log.refresh_from_db()
        self.summary_log.refresh_from_db()
        self.assertTrue(self.session_log._morango_dirty_bit)
        self.assertTrue(self.summary_log._morango_dirty_bit)

    def test_update_session_rollback_sends_no_notification(self):
        self._update_logs("progress", 0.3)
        with patch(
            "kolibri.core.logger.viewsets.progress_tracking.wrap_to_save_queue"
        ) as save_queue_mock:
            with patch.object(ContentSummaryLog, "save", side_effect=DatabaseError):
                with self.assertRaises(DatabaseError):
                    self._make_request({"progress": 1.0})

        save_queue_mock.assert_not_called()
        self.session_log.refresh_from_db()
        self.assertEqual(self.session_log.progress, 0.3)

    def test_update_session_reads_outside_write_transaction(self):
        with CaptureQueriesContext(connection) as captured:
            response = self._make_request({"progress_delta": 0.1})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(selects_in_write_transaction(captured), [])

    def test_anonymous_user_session_404(self):
        session_log = ContentSessionLog.objects.create(
            content_id=self.content_id,
            channel_id=self.channel_id,
            start_timestamp=local_now(),
            end_timestamp=local_now(),
            kind="video",
            extra_fields={"context": {"node_id": self.node.id}},
        )
        response = self.client.put(
            reverse("kolibri:core:trackprogress-detail", kwargs={"pk": session_log.id}),
            data={},
            format="json",
        )
        self.assertEqual(response.status_code, 404)

    def test_wrong_user_session_404(self):
        user = FacilityUserFactory.create(facility=self.facility)
        session_log = ContentSessionLog.objects.create(
            user=user,
            content_id=self.content_id,
            channel_id=self.channel_id,
            start_timestamp=local_now(),
            end_timestamp=local_now(),
            kind="video",
            extra_fields={"context": {"node_id": self.node.id}},
        )
        response = self.client.put(
            reverse("kolibri:core:trackprogress-detail", kwargs={"pk": session_log.id}),
            data={},
            format="json",
        )
        self.assertEqual(response.status_code, 404)

    def tearDown(self):
        self.client.logout()


class ProgressTrackingViewSetUpdateSessionAssessmentBase:
    def _make_request(self, data):
        return self.client.put(
            reverse(
                "kolibri:core:trackprogress-detail", kwargs={"pk": self.session_log.id}
            ),
            data=data,
            format="json",
        )

    def test_update_assessment_session_no_attempt_id_or_item_id_fails(self):
        response = self._make_request(
            {
                "interactions": [
                    {
                        "answer": {"response": "test"},
                        "correct": 1.0,
                        "time_spent": 10,
                    }
                ],
            }
        )

        self.assertEqual(response.status_code, 400)

    def test_update_assessment_session_no_answer_non_error_fails(self):
        response = self._make_request(
            {
                "interactions": [
                    {
                        "item": self.item,
                        "correct": 1.0,
                        "time_spent": 10,
                    }
                ],
            }
        )

        self.assertEqual(response.status_code, 400)

    def test_update_assessment_no_correct_fails(self):
        response = self._make_request(
            {
                "interactions": [
                    {
                        "item": self.item,
                        "answer": {"response": "test"},
                        "time_spent": 10,
                    }
                ],
            }
        )

        self.assertEqual(response.status_code, 400)

    def test_update_assessment_no_time_spent_fails(self):
        response = self._make_request(
            {
                "interactions": [
                    {
                        "item": self.item,
                        "answer": {"response": "test"},
                        "correct": 1.0,
                    }
                ],
            }
        )

        self.assertEqual(response.status_code, 400)

    def test_update_assessment_session_create_attempt_succeeds(self):
        response = self._make_request(
            {
                "interactions": [
                    {
                        "item": self.item,
                        "answer": {"response": "test"},
                        "correct": 1.0,
                        "time_spent": 10,
                    }
                ],
            }
        )

        self.assertEqual(response.status_code, 200)
        attempt_id = response.json().get("attempts", [{}])[0].get("id")
        self.assertIsNotNone(attempt_id)
        try:
            attempt = AttemptLog.objects.get(id=attempt_id)
        except AttemptLog.DoesNotExist:
            self.fail("Attempt not created")
        self.assertEqual(attempt.item, self.item)
        self.assertEqual(attempt.correct, 1.0)
        self.assertEqual(attempt.answer, {"response": "test"})
        self.assertEqual(attempt.time_spent, 10)

    def test_update_assessment_session_create_errored_attempt_succeeds(self):
        response = self._make_request(
            {
                "interactions": [
                    {
                        "item": self.item,
                        "error": True,
                        "correct": 1.0,
                        "time_spent": 10,
                    }
                ],
            }
        )

        self.assertEqual(response.status_code, 200)
        attempt_id = response.json().get("attempts", [{}])[0].get("id")
        self.assertIsNotNone(attempt_id)
        try:
            attempt = AttemptLog.objects.get(id=attempt_id)
        except AttemptLog.DoesNotExist:
            self.fail("Attempt not created")
        self.assertEqual(attempt.item, self.item)
        self.assertEqual(attempt.correct, 1.0)
        self.assertEqual(attempt.answer, {})
        self.assertEqual(attempt.error, True)
        self.assertEqual(attempt.time_spent, 10)
        self.assertEqual(
            attempt.interaction_history[0],
            {
                "type": interaction_types.ERROR,
            },
        )

    def test_update_assessment_session_create_hinted_attempt_succeeds(self):
        response = self._make_request(
            {
                "interactions": [
                    {
                        "item": self.item,
                        "hinted": True,
                        "answer": {"response": "hinty mchintyson"},
                        "correct": 1.0,
                        "time_spent": 10,
                    }
                ],
            }
        )

        self.assertEqual(response.status_code, 200)
        attempt_id = response.json().get("attempts", [{}])[0].get("id")
        self.assertIsNotNone(attempt_id)
        try:
            attempt = AttemptLog.objects.get(id=attempt_id)
        except AttemptLog.DoesNotExist:
            self.fail("Attempt not created")
        self.assertEqual(attempt.item, self.item)
        self.assertEqual(attempt.correct, 1.0)
        self.assertEqual(attempt.answer, {"response": "hinty mchintyson"})
        self.assertEqual(attempt.hinted, True)
        self.assertEqual(attempt.time_spent, 10)
        self.assertEqual(
            attempt.interaction_history[0],
            {
                "type": interaction_types.HINT,
                "answer": {"response": "hinty mchintyson"},
            },
        )

    def test_update_assessment_session_create_multiple_responses_succeeds(self):
        response = self._make_request(
            {
                "interactions": [
                    {
                        "item": self.item,
                        "hinted": True,
                        "answer": {"response": "hinty mchintyson"},
                        "correct": 1.0,
                        "time_spent": 10,
                    },
                    {
                        "item": self.item,
                        "error": True,
                        "correct": 1.0,
                        "time_spent": 20,
                    },
                ],
            }
        )

        self.assertEqual(response.status_code, 200)
        attempt_id = response.json().get("attempts", [{}])[0].get("id")
        self.assertIsNotNone(attempt_id)
        try:
            attempt = AttemptLog.objects.get(id=attempt_id)
        except AttemptLog.DoesNotExist:
            self.fail("Attempt not created")
        self.assertEqual(attempt.item, self.item)
        self.assertEqual(attempt.correct, 1.0)
        self.assertEqual(attempt.answer, {"response": "hinty mchintyson"})
        self.assertEqual(attempt.hinted, True)
        self.assertEqual(attempt.error, True)
        self.assertEqual(attempt.time_spent, 20)
        self.assertEqual(
            attempt.interaction_history[0],
            {
                "type": interaction_types.HINT,
                "answer": {"response": "hinty mchintyson"},
            },
        )
        self.assertEqual(
            attempt.interaction_history[1],
            {
                "type": interaction_types.ERROR,
            },
        )

    def test_update_assessment_session_create_multiple_responses_replace_succeeds(self):
        response = self._make_request(
            {
                "interactions": [
                    {
                        "item": self.item,
                        "hinted": True,
                        "answer": {"response": "hinty mchintyson"},
                        "correct": 1.0,
                        "time_spent": 10,
                    },
                    {
                        "item": self.item,
                        "error": True,
                        "correct": 0.0,
                        "time_spent": 20,
                        "replace": True,
                    },
                ],
            }
        )

        self.assertEqual(response.status_code, 200)
        attempt_id = response.json().get("attempts", [{}])[0].get("id")
        self.assertIsNotNone(attempt_id)
        try:
            attempt = AttemptLog.objects.get(id=attempt_id)
        except AttemptLog.DoesNotExist:
            self.fail("Attempt not created")
        self.assertEqual(attempt.item, self.item)
        self.assertEqual(attempt.correct, 0.0)
        self.assertEqual(attempt.answer, {"response": "hinty mchintyson"})
        self.assertEqual(attempt.hinted, True)
        self.assertEqual(attempt.error, True)
        self.assertEqual(attempt.time_spent, 20)
        self.assertEqual(
            attempt.interaction_history[0],
            {
                "type": interaction_types.HINT,
                "answer": {"response": "hinty mchintyson"},
            },
        )
        self.assertEqual(
            attempt.interaction_history[1],
            {
                "type": interaction_types.ERROR,
            },
        )

    def test_update_assessment_session_replace_multiple_attempts_updates_latest(self):
        attempt_ids = []
        for answer in ("first", "second"):
            response = self._make_request(
                {
                    "interactions": [
                        {
                            "item": self.item,
                            "answer": {"response": answer},
                            "correct": 0.0,
                            "time_spent": 10,
                        }
                    ],
                }
            )
            self.assertEqual(response.status_code, 200)
            attempt_ids.append(response.json()["attempts"][0]["id"])
        first_id, second_id = attempt_ids
        self.assertNotEqual(first_id, second_id)
        # Make the first attempt clearly older, so the order does not depend
        # on the two requests getting different clock readings.
        AttemptLog.objects.filter(id=first_id).update(
            end_timestamp=local_now() - timedelta(minutes=1)
        )

        response = self._make_request(
            {
                "interactions": [
                    {
                        "item": self.item,
                        "answer": {"response": "replaced"},
                        "correct": 1.0,
                        "time_spent": 20,
                        "replace": True,
                    }
                ],
            }
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(AttemptLog.objects.filter(item=self.item).count(), 2)
        self.assertEqual(
            AttemptLog.objects.get(id=second_id).answer, {"response": "replaced"}
        )
        self.assertEqual(
            AttemptLog.objects.get(id=first_id).answer, {"response": "first"}
        )

    def test_update_assessment_session_update_attempt_succeeds(self):
        timestamp = local_now()

        hinteraction = {
            "type": interaction_types.HINT,
            "answer": {"response": "hinty mchintyson"},
        }
        attemptlog = AttemptLog.objects.create(
            masterylog=self.mastery_log,
            sessionlog=self.session_log,
            start_timestamp=timestamp,
            end_timestamp=timestamp,
            correct=0,
            item=self.item,
            user=self.user,
            interaction_history=[hinteraction],
        )
        response = self._make_request(
            {
                "interactions": [
                    {
                        "id": attemptlog.id,
                        "item": self.item,
                        "answer": {"response": "test"},
                        "correct": 1,
                        "time_spent": 10,
                        "replace": True,
                    }
                ],
            }
        )

        self.assertEqual(response.status_code, 200)
        attempt_id = response.json().get("attempts", [{}])[0].get("id")
        self.assertIsNotNone(attempt_id)
        try:
            attempt = AttemptLog.objects.get(id=attempt_id)
        except AttemptLog.DoesNotExist:
            self.fail("Nonexistent attempt_id returned")
        self.assertEqual(attempt.correct, 1.0)
        self.assertEqual(attempt.answer, {"response": "test"})
        self.assertEqual(attempt.time_spent, 10)
        self.assertEqual(attempt.interaction_history[0], hinteraction)
        self.assertEqual(
            attempt.interaction_history[1],
            {
                "type": interaction_types.ANSWER,
                "answer": {"response": "test"},
                "correct": 1.0,
            },
        )

    def test_update_assessment_session_update_attempt_multiple_responses_succeeds(self):
        timestamp = local_now()

        hinteraction = {
            "type": interaction_types.HINT,
            "answer": {"response": "hinty mchintyson"},
        }
        attemptlog = AttemptLog.objects.create(
            masterylog=self.mastery_log,
            sessionlog=self.session_log,
            start_timestamp=timestamp,
            end_timestamp=timestamp,
            correct=0,
            item=self.item,
            user=self.user,
            interaction_history=[hinteraction],
        )
        response = self._make_request(
            {
                "interactions": [
                    {
                        "id": attemptlog.id,
                        "item": self.item,
                        "answer": {"response": "test"},
                        "correct": 1,
                        "time_spent": 10,
                        "replace": True,
                    },
                    {
                        "id": attemptlog.id,
                        "item": self.item,
                        "answer": {"response": "testwrong"},
                        "correct": 0,
                        "time_spent": 20,
                        "replace": True,
                    },
                ],
            }
        )

        self.assertEqual(response.status_code, 200)
        attempt_id = response.json().get("attempts", [{}])[0].get("id")
        self.assertIsNotNone(attempt_id)
        try:
            attempt = AttemptLog.objects.get(id=attempt_id)
        except AttemptLog.DoesNotExist:
            self.fail("Nonexistent attempt_id returned")
        self.assertEqual(attempt.correct, 0)
        self.assertEqual(attempt.answer, {"response": "testwrong"})
        self.assertEqual(attempt.time_spent, 20)
        self.assertEqual(attempt.interaction_history[0], hinteraction)
        self.assertEqual(
            attempt.interaction_history[1],
            {
                "type": interaction_types.ANSWER,
                "answer": {"response": "test"},
                "correct": 1.0,
            },
        )
        self.assertEqual(
            attempt.interaction_history[2],
            {
                "type": interaction_types.ANSWER,
                "answer": {"response": "testwrong"},
                "correct": 0,
            },
        )

    def test_update_assessment_session_update_attempt_no_replace_succeeds(self):
        timestamp = local_now()

        hinteraction = {
            "type": interaction_types.HINT,
            "answer": {"response": "hinty mchintyson"},
        }
        attemptlog = AttemptLog.objects.create(
            masterylog=self.mastery_log,
            sessionlog=self.session_log,
            start_timestamp=timestamp,
            end_timestamp=timestamp,
            correct=0,
            answer=hinteraction["answer"],
            item=self.item,
            user=self.user,
            interaction_history=[hinteraction],
        )
        response = self._make_request(
            {
                "interactions": [
                    {
                        "id": attemptlog.id,
                        "item": self.item,
                        "answer": {"response": "test"},
                        "correct": 1,
                        "time_spent": 10,
                    }
                ],
            }
        )

        self.assertEqual(response.status_code, 200)
        attempt_id = response.json().get("attempts", [{}])[0].get("id")
        self.assertIsNotNone(attempt_id)
        try:
            attempt = AttemptLog.objects.get(id=attempt_id)
        except AttemptLog.DoesNotExist:
            self.fail("Nonexistent attempt_id returned")
        self.assertEqual(attempt.correct, 0)
        self.assertEqual(attempt.answer, hinteraction["answer"])
        self.assertEqual(attempt.time_spent, 10)
        self.assertEqual(attempt.interaction_history[0], hinteraction)
        self.assertEqual(
            attempt.interaction_history[1],
            {
                "type": interaction_types.ANSWER,
                "answer": {"response": "test"},
                "correct": 1.0,
            },
        )

    def test_update_assessment_session_update_attempt_no_replace_multiple_responses_succeeds(
        self,
    ):
        timestamp = local_now()

        hinteraction = {
            "type": interaction_types.HINT,
            "answer": {"response": "hinty mchintyson"},
        }
        attemptlog = AttemptLog.objects.create(
            masterylog=self.mastery_log,
            sessionlog=self.session_log,
            start_timestamp=timestamp,
            end_timestamp=timestamp,
            correct=0,
            answer=hinteraction["answer"],
            item=self.item,
            user=self.user,
            interaction_history=[hinteraction],
        )
        response = self._make_request(
            {
                "interactions": [
                    {
                        "id": attemptlog.id,
                        "item": self.item,
                        "answer": {"response": "test"},
                        "correct": 1,
                        "time_spent": 20,
                    },
                    {
                        "id": attemptlog.id,
                        "item": self.item,
                        "answer": {"response": "testwrong"},
                        "correct": 0.5,
                        "time_spent": 30,
                    },
                ],
            }
        )

        self.assertEqual(response.status_code, 200)
        attempt_id = response.json().get("attempts", [{}])[0].get("id")
        self.assertIsNotNone(attempt_id)
        try:
            attempt = AttemptLog.objects.get(id=attempt_id)
        except AttemptLog.DoesNotExist:
            self.fail("Nonexistent attempt_id returned")
        self.assertEqual(attempt.correct, 0)
        self.assertEqual(attempt.answer, hinteraction["answer"])
        self.assertEqual(attempt.time_spent, 30)
        self.assertEqual(attempt.interaction_history[0], hinteraction)
        self.assertEqual(
            attempt.interaction_history[1],
            {
                "type": interaction_types.ANSWER,
                "answer": {"response": "test"},
                "correct": 1.0,
            },
        )
        self.assertEqual(
            attempt.interaction_history[2],
            {
                "type": interaction_types.ANSWER,
                "answer": {"response": "testwrong"},
                "correct": 0.5,
            },
        )

    def test_update_assessment_session_update_attempt_hinted_succeeds(self):
        timestamp = local_now()
        hinteraction = {
            "type": interaction_types.HINT,
            "answer": {"response": "hinty mchintyson"},
        }
        attemptlog = AttemptLog.objects.create(
            masterylog=self.mastery_log,
            sessionlog=self.session_log,
            start_timestamp=timestamp,
            end_timestamp=timestamp,
            correct=0,
            item=self.item,
            user=self.user,
            interaction_history=[hinteraction],
        )
        response = self._make_request(
            {
                "interactions": [
                    {
                        "id": attemptlog.id,
                        "item": self.item,
                        "answer": {"response": "hinty mchintyson2"},
                        "hinted": True,
                        "correct": 0,
                        "time_spent": 10,
                        "replace": True,
                    }
                ],
            }
        )

        self.assertEqual(response.status_code, 200)
        attempt_id = response.json().get("attempts", [{}])[0].get("id")
        self.assertIsNotNone(attempt_id)
        try:
            attempt = AttemptLog.objects.get(id=attempt_id)
        except AttemptLog.DoesNotExist:
            self.fail("Nonexistent attempt_id returned")
        self.assertEqual(attempt.correct, 0)
        self.assertEqual(attempt.answer, {"response": "hinty mchintyson2"})
        self.assertEqual(attempt.time_spent, 10)
        self.assertEqual(attempt.interaction_history[0], hinteraction)
        self.assertEqual(
            attempt.interaction_history[1],
            {
                "type": interaction_types.HINT,
                "answer": {"response": "hinty mchintyson2"},
            },
        )

    def test_update_assessment_session_update_attempt_hinted_previously_correct_succeeds(
        self,
    ):
        timestamp = local_now()
        interaction = {
            "type": interaction_types.ANSWER,
            "answer": {"response": "nohinty"},
            "correct": 1.0,
        }
        attemptlog = AttemptLog.objects.create(
            masterylog=self.mastery_log,
            sessionlog=self.session_log,
            start_timestamp=timestamp,
            end_timestamp=timestamp,
            correct=1,
            item=self.item,
            answer=interaction["answer"],
            user=self.user,
            interaction_history=[interaction],
        )
        response = self._make_request(
            {
                "interactions": [
                    {
                        "id": attemptlog.id,
                        "item": self.item,
                        "answer": {"response": "hinty mchintyson"},
                        "hinted": True,
                        "correct": 0,
                        "time_spent": 10,
                    }
                ],
            }
        )

        self.assertEqual(response.status_code, 200)
        attempt_id = response.json().get("attempts", [{}])[0].get("id")
        self.assertIsNotNone(attempt_id)
        try:
            attempt = AttemptLog.objects.get(id=attempt_id)
        except AttemptLog.DoesNotExist:
            self.fail("Nonexistent attempt_id returned")
        self.assertEqual(attempt.correct, 1.0)
        self.assertEqual(attempt.answer, interaction["answer"])
        self.assertEqual(attempt.time_spent, 10)
        self.assertEqual(attempt.interaction_history[0], interaction)
        self.assertEqual(
            attempt.interaction_history[1],
            {
                "type": interaction_types.HINT,
                "answer": {"response": "hinty mchintyson"},
            },
        )

    def test_update_assessment_session_update_attempt_errored_succeeds(self):
        timestamp = local_now()
        hinteraction = {
            "type": interaction_types.HINT,
            "answer": {"response": "hinty mchintyson"},
        }
        attemptlog = AttemptLog.objects.create(
            masterylog=self.mastery_log,
            sessionlog=self.session_log,
            start_timestamp=timestamp,
            end_timestamp=timestamp,
            correct=0,
            item=self.item,
            user=self.user,
            interaction_history=[hinteraction],
            answer=hinteraction["answer"],
        )
        response = self._make_request(
            {
                "interactions": [
                    {
                        "id": attemptlog.id,
                        "item": self.item,
                        "error": True,
                        "correct": 0,
                        "time_spent": 10,
                        "replace": True,
                    }
                ],
            }
        )

        self.assertEqual(response.status_code, 200)
        attempt_id = response.json().get("attempts", [{}])[0].get("id")
        self.assertIsNotNone(attempt_id)
        try:
            attempt = AttemptLog.objects.get(id=attempt_id)
        except AttemptLog.DoesNotExist:
            self.fail("Nonexistent attempt_id returned")
        self.assertEqual(attempt.correct, 0)
        self.assertEqual(attempt.answer, {"response": "hinty mchintyson"})
        self.assertEqual(attempt.time_spent, 10)
        self.assertEqual(attempt.interaction_history[0], hinteraction)
        self.assertEqual(
            attempt.interaction_history[1],
            {
                "type": interaction_types.ERROR,
            },
        )


class ProgressTrackingViewSetAnonymousUpdateSessionAssessmentTestCase(
    ProgressTrackingViewSetUpdateSessionAssessmentBase, APITestCase
):
    def setUp(self):
        self.facility = FacilityFactory.create()
        # provision device to pass the setup_wizard middleware check
        provision_device()

        self.channel_id = uuid.uuid4().hex
        self.content_id = uuid.uuid4().hex

        self.node = ContentNode.objects.create(
            channel_id=self.channel_id,
            content_id=self.content_id,
            id=uuid.uuid4().hex,
            kind=content_kinds.EXERCISE,
        )
        mastery_model = {"type": exercises.M_OF_N, "m": 8, "n": 10}
        AssessmentMetaData.objects.create(
            mastery_model=mastery_model,
            contentnode=self.node,
            id=uuid.uuid4().hex,
            number_of_assessments=20,
        )

        self.item = "test_item_id"

        self.session_log = ContentSessionLog.objects.create(
            content_id=self.content_id,
            channel_id=self.channel_id,
            start_timestamp=local_now(),
            end_timestamp=local_now(),
            kind="exercise",
            extra_fields={"context": {"node_id": self.node.id}},
        )

        self.mastery_level = None
        self.mastery_log = None
        self.user = None


class ProgressTrackingViewSetLoggedInUpdateSessionAssessmentTestCase(
    ProgressTrackingViewSetUpdateSessionAssessmentBase, APITestCase
):
    databases = "__all__"

    def setUp(self):
        self.facility = FacilityFactory.create()
        # provision device to pass the setup_wizard middleware check
        provision_device()
        self.user = FacilityUserFactory.create(facility=self.facility)

        self.channel_id = uuid.uuid4().hex
        self.content_id = uuid.uuid4().hex

        self.node = ContentNode.objects.create(
            channel_id=self.channel_id, content_id=self.content_id, id=uuid.uuid4().hex
        )
        mastery_model = {"type": exercises.M_OF_N, "m": 8, "n": 10}
        AssessmentMetaData.objects.create(
            mastery_model=mastery_model,
            contentnode=self.node,
            id=uuid.uuid4().hex,
            number_of_assessments=20,
        )

        self.session_log = ContentSessionLog.objects.create(
            user=self.user,
            content_id=self.content_id,
            channel_id=self.channel_id,
            start_timestamp=local_now(),
            end_timestamp=local_now(),
            kind="exercise",
            extra_fields={"context": {"node_id": self.node.id, "mastery_level": 1}},
        )
        self.summary_log = ContentSummaryLog.objects.create(
            user=self.user,
            content_id=self.content_id,
            channel_id=self.channel_id,
            start_timestamp=local_now(),
            end_timestamp=local_now(),
            kind="exercise",
        )

        self.item = "test_item_id"

        self.mastery_log = MasteryLog.objects.create(
            mastery_criterion=mastery_model,
            summarylog=self.summary_log,
            start_timestamp=self.summary_log.start_timestamp,
            end_timestamp=self.summary_log.start_timestamp,
            user=self.user,
            mastery_level=1,
        )
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )

    @property
    def mastery_level(self):
        return self.mastery_log.mastery_level

    def test_update_assessment_session_update_time_delta_succeeds(self):
        self.session_log.extra_fields = {
            "context": {
                "node_id": self.node.id,
                "mastery_level": self.mastery_level,
            }
        }
        self.session_log.save()
        response = self._make_request(
            {
                "time_spent_delta": 5,
            }
        )

        self.assertEqual(response.status_code, 200)
        self.mastery_log.refresh_from_db()
        self.assertEqual(self.mastery_log.time_spent, 5)
        self.assertNotEqual(
            self.mastery_log.end_timestamp, self.mastery_log.start_timestamp
        )

    def test_update_assessment_session_reads_outside_write_transaction(self):
        with CaptureQueriesContext(connection) as captured:
            response = self._make_request(
                {
                    "time_spent_delta": 5,
                    "interactions": [
                        {
                            "item": self.item,
                            "answer": {"response": "test"},
                            "correct": 1.0,
                            "time_spent": 10,
                            "replace": True,
                        }
                    ],
                }
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(selects_in_write_transaction(captured), [])

    def test_update_assessment_session_sets_masterylog_morango_dirty_bit(self):
        self.mastery_log.save(update_dirty_bit_to=False)
        self.mastery_log.refresh_from_db()
        self.assertFalse(self.mastery_log._morango_dirty_bit)

        response = self._make_request(
            {
                "time_spent_delta": 5,
            }
        )

        self.assertEqual(response.status_code, 200)
        self.mastery_log.refresh_from_db()
        self.assertTrue(self.mastery_log._morango_dirty_bit)

    def test_update_assessment_session_sets_existing_attempt_morango_dirty_bit(self):
        timestamp = local_now()
        attemptlog = AttemptLog.objects.create(
            masterylog=self.mastery_log,
            sessionlog=self.session_log,
            start_timestamp=timestamp,
            end_timestamp=timestamp,
            correct=0,
            item=self.item,
            user=self.user,
            interaction_history=[],
        )
        attemptlog.save(update_dirty_bit_to=False)
        attemptlog.refresh_from_db()
        self.assertFalse(attemptlog._morango_dirty_bit)

        response = self._make_request(
            {
                "interactions": [
                    {
                        "id": attemptlog.id,
                        "item": self.item,
                        "answer": {"response": "updated"},
                        "correct": 1.0,
                        "time_spent": 5,
                        "replace": True,
                    }
                ],
            }
        )

        self.assertEqual(response.status_code, 200)
        attemptlog.refresh_from_db()
        self.assertTrue(attemptlog._morango_dirty_bit)

    def test_update_assessment_session_create_attempt_in_lesson_succeeds(self):
        lesson = create_assigned_lesson_for_user(self.user)
        lesson_id = lesson.id
        self.session_log.extra_fields = {
            "context": {
                "lesson_id": lesson_id,
                "node_id": self.node.id,
                "mastery_level": self.mastery_level,
            }
        }
        self.session_log.save()
        with patch(
            "kolibri.core.logger.viewsets.progress_tracking.wrap_to_save_queue"
        ) as save_queue_mock:
            response = self._make_request(
                {
                    "interactions": [
                        {
                            "item": self.item,
                            "answer": {"response": "test"},
                            "correct": 1.0,
                            "time_spent": 10,
                        }
                    ],
                }
            )
            save_queue_mock.assert_called()
            self.assertEqual(save_queue_mock.mock_calls[0][1][0], parse_attemptslog)
            self.assertIsInstance(save_queue_mock.mock_calls[0][1][1], AttemptLog)

        self.assertEqual(response.status_code, 200)
        attempt_id = response.json().get("attempts", [{}])[0].get("id")
        self.assertIsNotNone(attempt_id)
        try:
            attempt = AttemptLog.objects.get(id=attempt_id)
        except AttemptLog.DoesNotExist:
            self.fail("Attempt not created")
        self.assertEqual(attempt.item, self.item)
        self.assertEqual(attempt.correct, 1.0)
        self.assertEqual(attempt.answer, {"response": "test"})
        self.assertEqual(attempt.time_spent, 10)

    def test_update_assessment_session_update_attempt_in_lesson_succeeds(self):
        timestamp = local_now()
        hinteraction = {
            "type": interaction_types.HINT,
            "answer": {"response": "hinty mchintyson"},
        }
        attemptlog = AttemptLog.objects.create(
            masterylog=self.mastery_log,
            sessionlog=self.session_log,
            start_timestamp=timestamp,
            end_timestamp=timestamp,
            correct=0,
            item="test_item_id",
            user=self.user,
            interaction_history=[hinteraction],
        )
        lesson = create_assigned_lesson_for_user(self.user)
        lesson_id = lesson.id
        self.session_log.extra_fields = {
            "context": {
                "lesson_id": lesson_id,
                "node_id": self.node.id,
                "mastery_level": self.mastery_level,
            }
        }
        self.session_log.save()
        with patch(
            "kolibri.core.logger.viewsets.progress_tracking.wrap_to_save_queue"
        ) as save_queue_mock:
            response = self._make_request(
                {
                    "interactions": [
                        {
                            "id": attemptlog.id,
                            "item": self.item,
                            "answer": {"response": "test"},
                            "correct": 1,
                            "time_spent": 10,
                            "replace": True,
                        }
                    ],
                }
            )
            save_queue_mock.assert_called()
            self.assertEqual(save_queue_mock.mock_calls[0][1][0], parse_attemptslog)
            self.assertIsInstance(save_queue_mock.mock_calls[0][1][1], AttemptLog)

        self.assertEqual(response.status_code, 200)
        attempt_id = response.json().get("attempts", [{}])[0].get("id")
        self.assertIsNotNone(attempt_id)
        try:
            attempt = AttemptLog.objects.get(id=attempt_id)
        except AttemptLog.DoesNotExist:
            self.fail("Nonexistent attempt_id returned")
        self.assertEqual(attempt.correct, 1.0)
        self.assertEqual(attempt.answer, {"response": "test"})
        self.assertEqual(attempt.time_spent, 10)
        self.assertEqual(attempt.interaction_history[0], hinteraction)
        self.assertEqual(
            attempt.interaction_history[1],
            {
                "type": interaction_types.ANSWER,
                "answer": {"response": "test"},
                "correct": 1.0,
            },
        )

    def test_items_answered_right_twice_score_once_in_mastery_log_list(self):
        items = ["item_a", "item_b", "item_c"]
        for item in items + items:
            response = self._make_request(
                {
                    "interactions": [
                        {
                            "item": item,
                            "answer": {"response": "right"},
                            "correct": 1,
                            "time_spent": 10,
                        }
                    ],
                }
            )
            self.assertEqual(response.status_code, 200)
        self.assertEqual(6, self.mastery_log.attemptlogs.count())

        response = self.client.get(
            reverse("kolibri:core:masterylog-list"),
            data={"content": self.content_id, "user": self.user.id},
        )

        self.assertEqual(
            [(self.mastery_log.id, 3)],
            [(log["id"], log["correct"]) for log in response.data],
        )

    def tearDown(self):
        self.client.logout()


class ProgressTrackingViewSetLoggedInUpdateSessionCoachQuizTestCase(
    ProgressTrackingViewSetUpdateSessionAssessmentBase, APITestCase
):
    databases = "__all__"

    def setUp(self):
        self.facility = FacilityFactory.create()
        # provision device to pass the setup_wizard middleware check
        provision_device()
        self.user = FacilityUserFactory.create(facility=self.facility)

        self.quiz = create_assigned_quiz_for_user(self.user)

        self.content_id = self.quiz.id
        self.node_id = uuid.uuid4().hex

        self.session_log = ContentSessionLog.objects.create(
            user=self.user,
            content_id=self.content_id,
            start_timestamp=local_now(),
            end_timestamp=local_now(),
            kind="exercise",
            extra_fields={"context": {"quiz_id": self.quiz.id, "mastery_level": -1}},
        )
        self.summary_log = ContentSummaryLog.objects.create(
            user=self.user,
            content_id=self.content_id,
            start_timestamp=local_now(),
            end_timestamp=local_now(),
            kind="exercise",
        )

        self.mastery_log = MasteryLog.objects.create(
            mastery_criterion={"type": exercises.QUIZ, "coach_assigned": True},
            summarylog=self.summary_log,
            start_timestamp=self.summary_log.start_timestamp,
            user=self.user,
            mastery_level=-1,
        )
        self.item = "{}:{}".format(self.node_id, "test_item_id")

        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )

    @property
    def mastery_level(self):
        return self.mastery_log.mastery_level

    def _make_request(self, data):
        data["quiz_id"] = self.content_id
        return self.client.put(
            reverse(
                "kolibri:core:trackprogress-detail", kwargs={"pk": self.session_log.id}
            ),
            data=data,
            format="json",
        )

    def test_update_assessment_session_update_time_delta_succeeds(self):
        with patch("kolibri.core.logger.viewsets.progress_tracking.wrap_to_save_queue"):
            response = self._make_request(
                {
                    "time_spent_delta": 5,
                }
            )

        self.assertEqual(response.status_code, 200)
        self.mastery_log.refresh_from_db()
        self.assertEqual(self.mastery_log.time_spent, 5)

    def test_update_assessment_session_create_attempt_succeeds(self):
        with patch(
            "kolibri.core.logger.viewsets.progress_tracking.wrap_to_save_queue"
        ) as save_queue_mock:
            super(
                ProgressTrackingViewSetLoggedInUpdateSessionCoachQuizTestCase, self
            ).test_update_assessment_session_create_attempt_succeeds()
            save_queue_mock.assert_called()
            self.assertEqual(
                save_queue_mock.mock_calls[0][1][0], quiz_answered_notification
            )
            self.assertIsInstance(save_queue_mock.mock_calls[0][1][1], AttemptLog)
            self.assertIsInstance(save_queue_mock.mock_calls[0][1][2], str)

    def test_update_assessment_session_create_errored_attempt_succeeds(self):
        with patch(
            "kolibri.core.logger.viewsets.progress_tracking.wrap_to_save_queue"
        ) as save_queue_mock:
            super(
                ProgressTrackingViewSetLoggedInUpdateSessionCoachQuizTestCase, self
            ).test_update_assessment_session_create_errored_attempt_succeeds()
            save_queue_mock.assert_called()
            self.assertEqual(
                save_queue_mock.mock_calls[0][1][0], quiz_answered_notification
            )
            self.assertIsInstance(save_queue_mock.mock_calls[0][1][1], AttemptLog)
            self.assertIsInstance(save_queue_mock.mock_calls[0][1][2], str)

    def test_update_assessment_session_create_hinted_attempt_succeeds(self):
        with patch(
            "kolibri.core.logger.viewsets.progress_tracking.wrap_to_save_queue"
        ) as save_queue_mock:
            super(
                ProgressTrackingViewSetLoggedInUpdateSessionCoachQuizTestCase, self
            ).test_update_assessment_session_create_hinted_attempt_succeeds()
            save_queue_mock.assert_called()
            self.assertEqual(
                save_queue_mock.mock_calls[0][1][0], quiz_answered_notification
            )
            self.assertIsInstance(save_queue_mock.mock_calls[0][1][1], AttemptLog)
            self.assertIsInstance(save_queue_mock.mock_calls[0][1][2], str)

    def test_update_session_absolute_progress_triggers_completion(self):
        with patch(
            "kolibri.core.logger.viewsets.progress_tracking.wrap_to_save_queue"
        ) as save_queue_mock:
            self.summary_log.progress = 0.3
            self.summary_log.save()
            response = self.client.put(
                reverse(
                    "kolibri:core:trackprogress-detail",
                    kwargs={"pk": self.session_log.id},
                ),
                data={
                    "progress": 1.0,
                },
                format="json",
            )

            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["complete"], True)
            log = ContentSummaryLog.objects.get()
            self.assertEqual(1.0, log.progress)
            save_queue_mock.assert_called()
            self.assertEqual(
                save_queue_mock.mock_calls[0][1][0], quiz_completed_notification
            )
            self.assertIsInstance(save_queue_mock.mock_calls[0][1][1], MasteryLog)
            self.assertIsInstance(save_queue_mock.mock_calls[0][1][2], str)

    def test_update_assessment_session_update_attempt_submitted_quiz_fails(self):
        timestamp = local_now()
        self.mastery_log.complete = True
        self.mastery_log.save()

        hinteraction = {
            "type": interaction_types.HINT,
            "answer": {"response": "hinty mchintyson"},
        }
        attemptlog = AttemptLog.objects.create(
            masterylog=self.mastery_log,
            sessionlog=self.session_log,
            start_timestamp=timestamp,
            end_timestamp=timestamp,
            correct=0,
            item="test_item_id",
            user=self.user,
            interaction_history=[hinteraction],
        )
        response = self._make_request(
            {
                "interactions": [
                    {
                        "id": attemptlog.id,
                        "item": self.item,
                        "answer": {"response": "test"},
                        "correct": 1,
                        "time_spent": 10,
                    }
                ],
            }
        )

        self.assertEqual(response.status_code, 403)

    def test_update_assessment_session_update_attempt_closed_quiz_fails(self):
        timestamp = local_now()
        self.quiz.active = False
        self.quiz.save()

        hinteraction = {
            "type": interaction_types.HINT,
            "answer": {"response": "hinty mchintyson"},
        }
        attemptlog = AttemptLog.objects.create(
            masterylog=self.mastery_log,
            sessionlog=self.session_log,
            start_timestamp=timestamp,
            end_timestamp=timestamp,
            correct=0,
            item="test_item_id",
            user=self.user,
            interaction_history=[hinteraction],
        )
        response = self._make_request(
            {
                "interactions": [
                    {
                        "id": attemptlog.id,
                        "item": self.item,
                        "answer": {"response": "test"},
                        "correct": 1,
                        "time_spent": 10,
                    }
                ],
            }
        )

        self.assertEqual(response.status_code, 403)

    def test_update_assessment_session_update_attempt_archived_quiz_fails(self):
        timestamp = local_now()
        self.quiz.archive = True
        self.quiz.save()

        attemptlog = AttemptLog.objects.create(
            masterylog=self.mastery_log,
            sessionlog=self.session_log,
            start_timestamp=timestamp,
            end_timestamp=timestamp,
            correct=0,
            item=self.item,
            user=self.user,
        )
        response = self._make_request(
            {
                "interactions": [
                    {
                        "id": attemptlog.id,
                        "item": self.item,
                        "answer": {"response": "test"},
                        "correct": 1,
                        "time_spent": 10,
                    }
                ],
            }
        )

        self.assertEqual(response.status_code, 403)
        attemptlog.refresh_from_db()
        self.assertEqual(attemptlog.correct, 0)

    def test_update_assessment_session_update_attempt_no_id_updates_not_creates(self):
        """
        Quizzes should be unique for attempts/masterylogs, so we should not create a new attempt
        for the same masterylog/item combination, even if the id is not provided.
        """
        timestamp = local_now()
        hinteraction = {
            "type": interaction_types.HINT,
            "answer": {"response": "hinty mchintyson"},
        }
        attemptlog = AttemptLog.objects.create(
            masterylog=self.mastery_log,
            sessionlog=self.session_log,
            start_timestamp=timestamp,
            end_timestamp=timestamp,
            correct=0,
            item=self.item,
            user=self.user,
            interaction_history=[hinteraction],
        )
        response = self._make_request(
            {
                "interactions": [
                    {
                        "item": self.item,
                        "answer": {"response": "hinty mchintyson2"},
                        "hinted": True,
                        "correct": 0,
                        "time_spent": 10,
                        "replace": True,
                    }
                ],
            }
        )

        self.assertEqual(response.status_code, 200)
        attempt_id = response.json().get("attempts", [{}])[0].get("id")
        self.assertIsNotNone(attempt_id)
        self.assertEqual(attemptlog.id, attempt_id)
        try:
            attempt = AttemptLog.objects.get(
                item=self.item, user=self.user, masterylog=self.mastery_log
            )
        except AttemptLog.DoesNotExist:
            self.fail("AttemptLog does not exist")
        except MultipleObjectsReturned:
            self.fail("Multiple AttemptLogs created")
        self.assertEqual(attempt.correct, 0)
        self.assertEqual(attempt.answer, {"response": "hinty mchintyson2"})
        self.assertEqual(attempt.time_spent, 10)
        self.assertEqual(attempt.interaction_history[0], hinteraction)
        self.assertEqual(
            attempt.interaction_history[1],
            {
                "type": interaction_types.HINT,
                "answer": {"response": "hinty mchintyson2"},
            },
        )

    def tearDown(self):
        self.client.logout()


class ProgressTrackingViewSetLoggedInUpdateSessionAssessmentPracticeQuizTestCase(
    ProgressTrackingViewSetUpdateSessionAssessmentBase, APITestCase
):
    databases = "__all__"

    def setUp(self):
        self.facility = FacilityFactory.create()
        # provision device to pass the setup_wizard middleware check
        provision_device()
        self.user = FacilityUserFactory.create(facility=self.facility)

        self.channel_id = uuid.uuid4().hex
        self.content_id = uuid.uuid4().hex

        self.node = ContentNode.objects.create(
            channel_id=self.channel_id,
            content_id=self.content_id,
            id=uuid.uuid4().hex,
            options={"modality": modalities.QUIZ},
        )
        mastery_model = {"type": exercises.M_OF_N, "m": 8, "n": 10}
        AssessmentMetaData.objects.create(
            mastery_model=mastery_model,
            contentnode=self.node,
            id=uuid.uuid4().hex,
            number_of_assessments=20,
        )

        self.session_log = ContentSessionLog.objects.create(
            user=self.user,
            content_id=self.content_id,
            channel_id=self.channel_id,
            start_timestamp=local_now(),
            end_timestamp=local_now(),
            kind="exercise",
            extra_fields={"context": {"node_id": self.node.id, "mastery_level": -1}},
        )
        self.summary_log = ContentSummaryLog.objects.create(
            user=self.user,
            content_id=self.content_id,
            channel_id=self.channel_id,
            start_timestamp=local_now(),
            end_timestamp=local_now(),
            kind="exercise",
        )

        self.item = "test_item_id"

        self.mastery_log = MasteryLog.objects.create(
            mastery_criterion={"type": exercises.QUIZ},
            summarylog=self.summary_log,
            start_timestamp=self.summary_log.start_timestamp,
            user=self.user,
            mastery_level=-1,
        )
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )

    @property
    def mastery_level(self):
        return self.mastery_log.mastery_level

    def test_update_assessment_session_update_time_delta_succeeds(self):
        self.session_log.extra_fields = {
            "context": {
                "node_id": self.node.id,
                "mastery_level": self.mastery_level,
            }
        }
        self.session_log.save()
        response = self._make_request(
            {
                "time_spent_delta": 5,
            }
        )

        self.assertEqual(response.status_code, 200)
        self.mastery_log.refresh_from_db()
        self.assertEqual(self.mastery_log.time_spent, 5)

    def test_update_assessment_session_create_attempt_in_lesson_succeeds(self):
        lesson = create_assigned_lesson_for_user(self.user)
        lesson_id = lesson.id
        self.session_log.extra_fields = {
            "context": {
                "lesson_id": lesson_id,
                "node_id": self.node.id,
                "mastery_level": self.mastery_level,
            }
        }
        self.session_log.save()
        with patch(
            "kolibri.core.logger.viewsets.progress_tracking.wrap_to_save_queue"
        ) as save_queue_mock:
            response = self._make_request(
                {
                    "interactions": [
                        {
                            "item": self.item,
                            "answer": {"response": "test"},
                            "correct": 1.0,
                            "time_spent": 10,
                        }
                    ],
                }
            )
            save_queue_mock.assert_called()
            self.assertEqual(save_queue_mock.mock_calls[0][1][0], parse_attemptslog)
            self.assertIsInstance(save_queue_mock.mock_calls[0][1][1], AttemptLog)

        self.assertEqual(response.status_code, 200)
        attempt_id = response.json().get("attempts", [{}])[0].get("id")
        self.assertIsNotNone(attempt_id)
        try:
            attempt = AttemptLog.objects.get(id=attempt_id)
        except AttemptLog.DoesNotExist:
            self.fail("Attempt not created")
        self.assertEqual(attempt.item, self.item)
        self.assertEqual(attempt.correct, 1.0)
        self.assertEqual(attempt.answer, {"response": "test"})
        self.assertEqual(attempt.time_spent, 10)

    def test_update_assessment_session_update_attempt_in_lesson_succeeds(self):
        timestamp = local_now()
        hinteraction = {
            "type": interaction_types.HINT,
            "answer": {"response": "hinty mchintyson"},
        }
        attemptlog = AttemptLog.objects.create(
            masterylog=self.mastery_log,
            sessionlog=self.session_log,
            start_timestamp=timestamp,
            end_timestamp=timestamp,
            correct=0,
            item="test_item_id",
            user=self.user,
            interaction_history=[hinteraction],
        )
        lesson = create_assigned_lesson_for_user(self.user)
        lesson_id = lesson.id
        self.session_log.extra_fields = {
            "context": {
                "lesson_id": lesson_id,
                "node_id": self.node.id,
                "mastery_level": self.mastery_level,
            }
        }
        self.session_log.save()
        with patch(
            "kolibri.core.logger.viewsets.progress_tracking.wrap_to_save_queue"
        ) as save_queue_mock:
            response = self._make_request(
                {
                    "interactions": [
                        {
                            "id": attemptlog.id,
                            "item": self.item,
                            "answer": {"response": "test"},
                            "correct": 1,
                            "time_spent": 10,
                            "replace": True,
                        }
                    ],
                }
            )
            save_queue_mock.assert_called()
            self.assertEqual(save_queue_mock.mock_calls[0][1][0], parse_attemptslog)
            self.assertIsInstance(save_queue_mock.mock_calls[0][1][1], AttemptLog)

        self.assertEqual(response.status_code, 200)
        attempt_id = response.json().get("attempts", [{}])[0].get("id")
        self.assertIsNotNone(attempt_id)
        try:
            attempt = AttemptLog.objects.get(id=attempt_id)
        except AttemptLog.DoesNotExist:
            self.fail("Nonexistent attempt_id returned")
        self.assertEqual(attempt.correct, 1.0)
        self.assertEqual(attempt.answer, {"response": "test"})
        self.assertEqual(attempt.time_spent, 10)
        self.assertEqual(attempt.interaction_history[0], hinteraction)
        self.assertEqual(
            attempt.interaction_history[1],
            {
                "type": interaction_types.ANSWER,
                "answer": {"response": "test"},
                "correct": 1.0,
            },
        )

    def test_update_assessment_session_update_attempt_no_id_updates_not_creates(self):
        """
        Quizzes should be unique for attempts/masterylogs, so we should not create a new attempt
        for the same masterylog/item combination, even if the id is not provided.
        """
        timestamp = local_now()
        hinteraction = {
            "type": interaction_types.HINT,
            "answer": {"response": "hinty mchintyson"},
        }
        attemptlog = AttemptLog.objects.create(
            masterylog=self.mastery_log,
            sessionlog=self.session_log,
            start_timestamp=timestamp,
            end_timestamp=timestamp,
            correct=0,
            item=self.item,
            user=self.user,
            interaction_history=[hinteraction],
        )
        response = self._make_request(
            {
                "interactions": [
                    {
                        "item": self.item,
                        "answer": {"response": "hinty mchintyson2"},
                        "hinted": True,
                        "correct": 0,
                        "time_spent": 10,
                        "replace": True,
                    }
                ],
            }
        )

        self.assertEqual(response.status_code, 200)
        attempt_id = response.json().get("attempts", [{}])[0].get("id")
        self.assertIsNotNone(attempt_id)
        self.assertEqual(attemptlog.id, attempt_id)
        try:
            attempt = AttemptLog.objects.get(
                item=self.item, user=self.user, masterylog=self.mastery_log
            )
        except AttemptLog.DoesNotExist:
            self.fail("AttemptLog does not exist")
        except MultipleObjectsReturned:
            self.fail("Multiple AttemptLogs created")
        self.assertEqual(attempt.correct, 0)
        self.assertEqual(attempt.answer, {"response": "hinty mchintyson2"})
        self.assertEqual(attempt.time_spent, 10)
        self.assertEqual(attempt.interaction_history[0], hinteraction)
        self.assertEqual(
            attempt.interaction_history[1],
            {
                "type": interaction_types.HINT,
                "answer": {"response": "hinty mchintyson2"},
            },
        )

    def test_update_assessment_session_update_attempt_no_id_updates_not_creates_anonymous(
        self,
    ):
        """
        Quizzes should be unique for attempts/masterylogs, so we should not create a new attempt
        for the same masterylog/item combination, even if the id is not provided.
        """
        self.client.logout()
        timestamp = local_now()
        # Create a distractor session log and attempt log to ensure that the correct one is updated.
        session_log = ContentSessionLog.objects.create(
            user=None,
            content_id=self.content_id,
            channel_id=self.channel_id,
            start_timestamp=local_now(),
            end_timestamp=local_now(),
            kind="exercise",
            extra_fields={"context": {"node_id": self.node.id, "mastery_level": -1}},
        )
        AttemptLog.objects.create(
            masterylog=None,
            sessionlog=session_log,
            start_timestamp=timestamp,
            end_timestamp=timestamp,
            correct=0,
            item=self.item,
            user=None,
            interaction_history=[],
        )
        # Update self.session_log to ensure _make_request works as expected.
        self.session_log = ContentSessionLog.objects.create(
            user=None,
            content_id=self.content_id,
            channel_id=self.channel_id,
            start_timestamp=local_now(),
            end_timestamp=local_now(),
            kind="exercise",
            extra_fields={"context": {"node_id": self.node.id, "mastery_level": -1}},
        )
        hinteraction = {
            "type": interaction_types.HINT,
            "answer": {"response": "hinty mchintyson"},
        }
        attemptlog = AttemptLog.objects.create(
            masterylog=None,
            sessionlog=self.session_log,
            start_timestamp=timestamp,
            end_timestamp=timestamp,
            correct=0,
            item=self.item,
            user=None,
            interaction_history=[hinteraction],
        )
        response = self._make_request(
            {
                "interactions": [
                    {
                        "item": self.item,
                        "answer": {"response": "hinty mchintyson2"},
                        "hinted": True,
                        "correct": 0,
                        "time_spent": 10,
                        "replace": True,
                    }
                ],
            }
        )

        self.assertEqual(response.status_code, 200)
        attempt_id = response.json().get("attempts", [{}])[0].get("id")
        self.assertIsNotNone(attempt_id)
        self.assertEqual(attemptlog.id, attempt_id)
        try:
            attempt = AttemptLog.objects.get(id=attempt_id)
        except AttemptLog.DoesNotExist:
            self.fail("Nonexistent attempt_id returned")
        self.assertEqual(attempt.correct, 0)
        self.assertEqual(attempt.answer, {"response": "hinty mchintyson2"})
        self.assertEqual(attempt.time_spent, 10)
        self.assertEqual(attempt.interaction_history[0], hinteraction)
        self.assertEqual(
            attempt.interaction_history[1],
            {
                "type": interaction_types.HINT,
                "answer": {"response": "hinty mchintyson2"},
            },
        )

    def tearDown(self):
        self.client.logout()


class CSRFProtectedLoggerTestCase(APITestCase):
    databases = "__all__"

    def setUp(self):
        self.client_csrf = APIClient(enforce_csrf_checks=True)
        self.facility = FacilityFactory.create()
        provision_device()
        self.user = FacilityUserFactory.create(facility=self.facility)

    def test_csrf_protected_trackprogress(self):
        quiz = create_assigned_quiz_for_user(self.user)

        post_data = {
            "quiz_id": quiz.id,
        }
        url = reverse("kolibri:core:trackprogress-list")
        response = self.client_csrf.post(url, post_data, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
