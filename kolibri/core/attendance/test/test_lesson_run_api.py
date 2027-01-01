import uuid
from datetime import datetime
from datetime import timedelta
from unittest import mock

import pytz
from django.urls import reverse
from le_utils.constants import modalities
from rest_framework.test import APITestCase

from kolibri.core import error_constants
from kolibri.core.attendance.models import AttendanceRecord
from kolibri.core.attendance.models import AttendanceSession
from kolibri.core.attendance.models import LessonStatus
from kolibri.core.attendance.viewsets.attendance_record import BulkUpdateSerializer
from kolibri.core.attendance.viewsets.attendance_session import (
    AttendanceSessionSerializer,
)
from kolibri.core.auth.models import Classroom
from kolibri.core.auth.models import Facility
from kolibri.core.auth.models import FacilityUser
from kolibri.core.auth.test.helpers import DUMMY_PASSWORD
from kolibri.core.auth.test.helpers import provision_device
from kolibri.core.content.models import ContentNode
from kolibri.core.courses.models import CourseSession

START = datetime(2026, 3, 12, 9, 0, 0, tzinfo=pytz.utc)

LESSON_RUN_FIELDS = (
    "course_session_id",
    "lesson",
    "lesson_status",
    "lesson_time_spent",
    "lesson_resume_timestamp",
    "lesson_start_timestamp",
    "lesson_end_timestamp",
)


def _create_node(modality, parent=None):
    return ContentNode.objects.create(
        id=uuid.uuid4().hex,
        channel_id=uuid.uuid4().hex,
        content_id=uuid.uuid4().hex,
        parent=parent,
        available=True,
        modality=modality,
        title=modality,
    )


def _create_lesson_node(course):
    unit = _create_node(modalities.UNIT, parent=course)
    return _create_node(modalities.LESSON, parent=unit)


class LessonRunAPITestCase(APITestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        provision_device()
        cls.facility = Facility.objects.create(name="Test Facility")
        cls.classroom = Classroom.objects.create(name="Class", parent=cls.facility)
        cls.other_classroom = Classroom.objects.create(
            name="Other Class", parent=cls.facility
        )
        cls.admin = cls._create_user("admin")
        cls.facility.add_admin(cls.admin)
        cls.coach = cls._create_user("coach")
        cls.classroom.add_coach(cls.coach)
        cls.other_coach = cls._create_user("other_coach")
        cls.other_classroom.add_coach(cls.other_coach)
        cls.learner = cls._create_user("learner")
        cls.classroom.add_member(cls.learner)

        cls.course = _create_node(modalities.COURSE)
        cls.lesson = _create_lesson_node(cls.course)
        cls.course_session = CourseSession.objects.create(
            course=cls.course.id,
            title="Course",
            collection=cls.classroom,
            created_by=cls.coach,
        )

    @classmethod
    def _create_user(cls, username):
        user = FacilityUser.objects.create(username=username, facility=cls.facility)
        user.set_password(DUMMY_PASSWORD)
        user.save()
        return user

    def setUp(self):
        self._login(self.coach)

    def _login(self, user):
        self.client.login(
            username=user.username, password=DUMMY_PASSWORD, facility=self.facility
        )

    def _create_meeting(self, status=None, collection=None):
        lesson_run = {}
        if status:
            lesson_run = {
                "course_session": self.course_session,
                "lesson": self.lesson.id,
                "lesson_status": status,
                "lesson_time_spent": 10.0,
                "lesson_start_timestamp": START,
            }
        if status == LessonStatus.Active:
            lesson_run["lesson_resume_timestamp"] = START
        if status == LessonStatus.Ended:
            lesson_run["lesson_end_timestamp"] = START
        return AttendanceSession.objects.create(
            collection=collection or self.classroom,
            created_by=self.coach,
            **lesson_run,
        )

    def _start(self, **data):
        return self.client.post(
            reverse("kolibri:core:attendancesession-start-lesson"),
            {
                "course_session": self.course_session.id,
                "lesson": self.lesson.id,
                **data,
            },
            format="json",
        )

    def _change(self, action, meeting_id):
        return self.client.post(
            reverse(
                f"kolibri:core:attendancesession-{action}-lesson",
                kwargs={"pk": meeting_id},
            )
        )

    def _at(self, seconds):
        return mock.patch(
            "kolibri.core.attendance.models.local_now",
            return_value=START + timedelta(seconds=seconds),
        )

    def _lesson_run(self, meeting):
        return AttendanceSession.objects.values(*LESSON_RUN_FIELDS).get(id=meeting.id)

    def test_running_a_lesson_counts_only_active_time(self):
        with self._at(0):
            started = self._start()
        meeting_id = started.data["id"]
        with self._at(60):
            paused = self._change("pause", meeting_id)
        with self._at(100):
            resumed = self._change("resume", meeting_id)
        with self._at(130):
            ended = self._change("end", meeting_id)

        self.assertEqual(
            [
                (r.status_code, r.data["lesson_status"], r.data["lesson_time_spent"])
                for r in (started, paused, resumed, ended)
            ],
            [
                (200, LessonStatus.Active, 0),
                (200, LessonStatus.Paused, 60),
                (200, LessonStatus.Active, 60),
                (200, LessonStatus.Ended, 90),
            ],
        )
        self.assertEqual(started.data["lesson_resume_timestamp"], START)
        self.assertIsNone(paused.data["lesson_resume_timestamp"])
        self.assertEqual(
            resumed.data["lesson_resume_timestamp"], START + timedelta(seconds=100)
        )
        self.assertIsNone(resumed.data["lesson_end_timestamp"])
        meeting = AttendanceSession.objects.get()
        self.assertEqual(meeting.collection, self.classroom)
        self.assertEqual(meeting.created_by, self.coach)
        self.assertEqual(meeting.course_session, self.course_session)
        self.assertEqual(meeting.lesson, self.lesson.id)
        self.assertEqual(meeting.lesson_start_timestamp, START)
        self.assertEqual(meeting.lesson_end_timestamp, START + timedelta(seconds=130))

    def test_ending_a_paused_lesson_does_not_count_the_pause(self):
        meeting = self._create_meeting(LessonStatus.Paused)

        with self._at(500):
            response = self._change("end", meeting.id)

        self.assertEqual(response.data["lesson_status"], LessonStatus.Ended)
        self.assertEqual(response.data["lesson_time_spent"], 10)

    def test_clock_set_back_during_a_lesson_does_not_reduce_its_time(self):
        meeting = self._create_meeting(LessonStatus.Active)

        with self._at(-3600):
            response = self._change("pause", meeting.id)

        self.assertEqual(response.data["lesson_time_spent"], 10)

    def test_start_on_existing_meeting_keeps_its_records(self):
        meeting = self._create_meeting()
        record = AttendanceRecord.objects.create(
            attendance_session=meeting, user=self.learner, present=True
        )

        response = self._start(attendance_session=meeting.id)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], meeting.id)
        self.assertEqual(response.data["lesson_status"], LessonStatus.Active)
        self.assertEqual(list(meeting.attendance_records.all()), [record])
        self.assertEqual(AttendanceSession.objects.count(), 1)

    def test_update_adds_records_and_ignores_lesson_run_fields(self):
        meeting = self._create_meeting(LessonStatus.Active)
        before = self._lesson_run(meeting)

        response = self.client.patch(
            reverse("kolibri:core:attendancesession-detail", kwargs={"pk": meeting.id}),
            {
                "attendance_records": [{"user": self.learner.id, "present": True}],
                "course_session": None,
                "lesson": uuid.uuid4().hex,
                "lesson_status": LessonStatus.Ended,
                "lesson_time_spent": 5000,
                "lesson_resume_timestamp": None,
                "lesson_start_timestamp": None,
                "lesson_end_timestamp": START.isoformat(),
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(meeting.attendance_records.get(user=self.learner).present)
        self.assertEqual(self._lesson_run(meeting), before)

    def test_update_keeps_a_pause_made_since_the_meeting_was_loaded(self):
        meeting = self._create_meeting(LessonStatus.Active)
        serializer = AttendanceSessionSerializer(
            meeting, data={"session_start_datetime": START.isoformat()}, partial=True
        )
        serializer.is_valid(raise_exception=True)
        self._change("pause", meeting.id)
        paused = self._lesson_run(meeting)

        serializer.save()

        self.assertEqual(self._lesson_run(meeting), paused)
        meeting.refresh_from_db()
        self.assertEqual(meeting.session_start_datetime, START)

    def test_bulk_update_keeps_a_pause_made_since_the_meeting_was_loaded(self):
        meeting = self._create_meeting(LessonStatus.Active)
        is_valid = BulkUpdateSerializer.is_valid

        def pause_after_loading(serializer, **kwargs):
            valid = is_valid(serializer, **kwargs)
            self._change("pause", meeting.id)
            return valid

        with mock.patch.object(BulkUpdateSerializer, "is_valid", pause_after_loading):
            response = self.client.post(
                reverse("kolibri:core:attendancerecord-bulk-update"),
                {
                    "attendance_session": meeting.id,
                    "records": [{"user": self.learner.id, "present": True}],
                },
                format="json",
            )

        self.assertEqual(response.status_code, 200)
        meeting.refresh_from_db()
        self.assertEqual(meeting.lesson_status, LessonStatus.Paused)

    def test_create_ignores_lesson_run_fields(self):
        response = self.client.post(
            reverse("kolibri:core:attendancesession-list"),
            {
                "collection": self.classroom.id,
                "course_session": self.course_session.id,
                "lesson": self.lesson.id,
                "lesson_status": LessonStatus.Active,
                "lesson_time_spent": 5000,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            self._lesson_run(AttendanceSession.objects.get()),
            dict.fromkeys(LESSON_RUN_FIELDS),
        )

    def test_class_cannot_run_two_lessons(self):
        for status in (LessonStatus.Active, LessonStatus.Paused):
            with self.subTest(status=status):
                running = self._create_meeting(status)

                response = self._start()

                self.assertEqual(response.status_code, 400)
                self.assertEqual(
                    response.data[0]["id"], error_constants.LESSON_ALREADY_RUNNING
                )
                self.assertEqual(AttendanceSession.objects.count(), 1)
                running.delete()

    def test_class_can_run_another_lesson_after_one_ends(self):
        self._create_meeting(LessonStatus.Ended)
        self._create_meeting(LessonStatus.Active, collection=self.other_classroom)

        self.assertEqual(self._start().status_code, 200)

    def test_start_rejects_nodes_that_are_not_lessons_of_the_course(self):
        for name, node in (
            (
                "non-lesson in a unit",
                _create_node(modalities.QUIZ, parent=self.lesson.parent),
            ),
            (
                "lesson of another course",
                _create_lesson_node(_create_node(modalities.COURSE)),
            ),
        ):
            with self.subTest(name):
                self.assertEqual(self._start(lesson=node.id).status_code, 400)
        self.assertFalse(AttendanceSession.objects.exists())

    def test_start_rejects_unusable_meetings(self):
        for name, meeting in (
            ("in another class", self._create_meeting(collection=self.other_classroom)),
            ("already has a lesson run", self._create_meeting(LessonStatus.Ended)),
        ):
            with self.subTest(name):
                before = self._lesson_run(meeting)
                response = self._start(attendance_session=meeting.id)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(self._lesson_run(meeting), before)

    def test_invalid_transitions_leave_the_meeting_unchanged(self):
        for status, actions in (
            (None, ("pause", "resume", "end")),
            (LessonStatus.Active, ("resume",)),
            (LessonStatus.Paused, ("pause",)),
            (LessonStatus.Ended, ("pause", "resume", "end")),
        ):
            meeting = self._create_meeting(status)
            before = self._lesson_run(meeting)
            for action in actions:
                with self.subTest(status=status, action=action):
                    response = self._change(action, meeting.id)
                    self.assertEqual(response.status_code, 400)
                    self.assertEqual(self._lesson_run(meeting), before)

    def _run_every_action(self):
        active = self._create_meeting(LessonStatus.Active)
        paused = self._create_meeting(LessonStatus.Paused)
        statuses = {
            "pause": self._change("pause", active.id).status_code,
            "resume": self._change("resume", paused.id).status_code,
            "end": self._change("end", active.id).status_code,
        }
        AttendanceSession.objects.all().delete()
        statuses["start"] = self._start().status_code
        return statuses

    def test_only_coaches_of_the_class_and_admins_can_run_lessons(self):
        for user, expected in (
            (self.learner, 403),
            (self.other_coach, 403),
            (None, 403),
            (self.admin, 200),
        ):
            with self.subTest(user=user and user.username):
                self.client.logout()
                if user:
                    self._login(user)
                self.assertEqual(
                    self._run_every_action(),
                    dict.fromkeys(("pause", "resume", "end", "start"), expected),
                )

    def test_filters(self):
        attendance_only = self._create_meeting()
        active = self._create_meeting(LessonStatus.Active)
        paused = self._create_meeting(LessonStatus.Paused)
        ended = self._create_meeting(LessonStatus.Ended)
        other_course_session = CourseSession.objects.create(
            course=self.course.id,
            title="Course",
            collection=self.classroom,
            created_by=self.coach,
        )
        other = AttendanceSession.objects.create(
            collection=self.classroom,
            created_by=self.coach,
            course_session=other_course_session,
            lesson=uuid.uuid4().hex,
            lesson_status=LessonStatus.Ended,
        )

        for params, expected in (
            ({"course_session": self.course_session.id}, {active, paused, ended}),
            ({"lesson": other.lesson}, {other}),
            ({"lesson_status": "ACTIVE"}, {active}),
            ({"lesson_status": "ACTIVE,PAUSED"}, {active, paused}),
            ({"has_lesson_run": "true"}, {active, paused, ended, other}),
            ({"has_lesson_run": "false"}, {attendance_only}),
        ):
            with self.subTest(params):
                response = self.client.get(
                    reverse("kolibri:core:attendancesession-list"), params
                )
                self.assertEqual(
                    {item["id"] for item in response.data},
                    {meeting.id for meeting in expected},
                )
