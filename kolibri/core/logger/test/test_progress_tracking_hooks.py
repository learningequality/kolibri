import uuid

from django.core.exceptions import ImproperlyConfigured
from django.urls import reverse
from le_utils.constants import content_kinds
from le_utils.constants import exercises
from rest_framework import serializers
from rest_framework.permissions import BasePermission
from rest_framework.test import APITestCase

from kolibri.core.auth.test.helpers import DUMMY_PASSWORD
from kolibri.core.auth.test.helpers import provision_device
from kolibri.core.auth.test.test_api import FacilityFactory
from kolibri.core.auth.test.test_api import FacilityUserFactory
from kolibri.core.content.hooks import ResourceContextHook
from kolibri.core.logger.hooks import SessionContextHook
from kolibri.core.logger.hooks import SessionTypeHook
from kolibri.core.logger.models import AttemptLog
from kolibri.core.logger.models import ContentSessionLog
from kolibri.core.logger.models import MasteryLog
from kolibri.plugins.hooks import define_hook
from kolibri.plugins.hooks import register_hook

from .test_integrated_api import create_assigned_course_for_user
from .test_integrated_api import create_assigned_lesson_for_user
from .test_integrated_api import create_assigned_quiz_for_user

WORKSHEET_CONTENT_ID = uuid.uuid4().hex


class WorksheetSerializer(serializers.Serializer):
    stored_fields = ("worksheet",)

    worksheet = serializers.CharField()
    language = serializers.CharField(required=False)


class ClubSerializer(serializers.Serializer):
    stored_fields = ("club",)

    club = serializers.CharField()


class MasteryLevelSerializer(serializers.Serializer):
    stored_fields = ("mastery_level",)

    mastery_level = serializers.IntegerField()


@define_hook
class WorksheetContextHook(SessionContextHook):
    pass


class WorksheetSession(SessionTypeHook):
    __module__ = "test.kolibri_plugin"

    name = "worksheet"
    context_hook = WorksheetContextHook
    serializer_class = WorksheetSerializer
    permission_classes = ()

    def get_log_fields(self, validated_data):
        return {
            "content_id": WORKSHEET_CONTENT_ID,
            "channel_id": None,
            "kind": content_kinds.QUIZ,
        }

    def get_mastery_criterion(self, user, validated_data):
        return {"type": "worksheet"}

    def refuses_update(self, masterylog):
        return (
            masterylog.complete and masterylog.mastery_criterion["type"] == "worksheet"
        )


class DenyView(BasePermission):
    def has_permission(self, request, view):
        return False


class DeniedWorksheetSession(WorksheetSession):
    __module__ = "test.kolibri_plugin"

    permission_classes = (DenyView,)


class ClubContext(WorksheetContextHook):
    __module__ = "test.kolibri_plugin"

    serializer_class = ClubSerializer


class ResourceClubContext(ResourceContextHook):
    __module__ = "test.kolibri_plugin"

    serializer_class = ClubSerializer


class WorksheetOverlapContext(WorksheetContextHook):
    __module__ = "test.kolibri_plugin"

    serializer_class = WorksheetSerializer


class MasteryLevelContext(WorksheetContextHook):
    __module__ = "test.kolibri_plugin"

    serializer_class = MasteryLevelSerializer


class UnattachedContext(SessionContextHook):
    __module__ = "test.kolibri_plugin"

    serializer_class = ClubSerializer


class ProgressTrackingHooksTestCase(APITestCase):
    databases = "__all__"

    def setUp(self):
        provision_device()
        facility = FacilityFactory.create()
        self.user = FacilityUserFactory.create(facility=facility)
        self.client.login(
            username=self.user.username, password=DUMMY_PASSWORD, facility=facility
        )

    def _register(self, *hooks):
        for hook in hooks:
            hook = register_hook(hook)
            hook.add_hook_to_registries()
            self.addCleanup(hook.remove_hook_from_registries)

    def _start(self, session_type, **data):
        return self.client.post(
            reverse("kolibri:core:trackprogress-list"),
            {"session_type": session_type, **data},
            format="json",
        )

    def _start_resource(self, **data):
        return self._start(
            "resource",
            **{
                "node_id": uuid.uuid4().hex,
                "content_id": uuid.uuid4().hex,
                "channel_id": uuid.uuid4().hex,
                "kind": content_kinds.VIDEO,
                **data,
            },
        )

    def _update(self, session_id, **data):
        return self.client.put(
            reverse("kolibri:core:trackprogress-detail", kwargs={"pk": session_id}),
            data,
            format="json",
        )

    def _answer(self):
        return {
            "item": "question",
            "answer": {"response": "a"},
            "correct": 1,
            "time_spent": 5,
        }


class RegisteredHooksTestCase(ProgressTrackingHooksTestCase):
    def test_start_update_and_finish(self):
        self._register(WorksheetSession, ClubContext)
        response = self._start("worksheet", worksheet="w1", language="en", club="chess")

        self.assertEqual(response.status_code, 200)
        session = ContentSessionLog.objects.get()
        masterylog = MasteryLog.objects.get()
        self.assertEqual(session.content_id, WORKSHEET_CONTENT_ID)
        self.assertEqual(
            session.extra_fields["context"],
            {
                "session_type": "worksheet",
                "worksheet": "w1",
                "club": "chess",
                "mastery_level": masterylog.mastery_level,
            },
        )
        self.assertEqual(masterylog.mastery_criterion, {"type": "worksheet"})

        response = self._update(session.id, interactions=[self._answer()])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._update(session.id, progress=1).status_code, 200)
        self.assertEqual(
            self._update(session.id, interactions=[self._answer()]).status_code, 403
        )
        self.assertEqual(AttemptLog.objects.count(), 1)

    def test_context_registered_for_resources(self):
        self._register(ResourceClubContext)
        response = self._start_resource(club="chess")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["context"]["club"], "chess")

    def test_view_level_permission_is_checked(self):
        self._register(DeniedWorksheetSession)
        response = self._start("worksheet", worksheet="w1")
        self.assertEqual(response.status_code, 403)
        self.assertFalse(ContentSessionLog.objects.exists())

    def _assert_start_raises(self, context):
        self._register(WorksheetSession, context)
        with self.assertRaises(ImproperlyConfigured):
            self._start("worksheet", worksheet="w1")

    def test_context_field_name_overlaps_with_type(self):
        self._assert_start_raises(WorksheetOverlapContext)

    def test_context_field_name_is_reserved(self):
        self._assert_start_raises(MasteryLevelContext)

    def test_context_must_be_registered_for_a_session_type(self):
        with self.assertRaises(TypeError):
            register_hook(UnattachedContext)


class RefusedStartTestCase(ProgressTrackingHooksTestCase):
    def _assert_refused(self, response, *fields):
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            sorted(error["metadata"]["field"] for error in response.data),
            sorted(fields),
        )
        self.assertFalse(ContentSessionLog.objects.exists())

    def test_session_type(self):
        quiz = create_assigned_quiz_for_user(self.user)
        self._assert_refused(self._start("unknown", quiz_id=quiz.id), "session_type")
        response = self.client.post(
            reverse("kolibri:core:trackprogress-list"),
            {"quiz_id": quiz.id},
            format="json",
        )
        self._assert_refused(response, "session_type")

    def test_unrecognised_fields(self):
        quiz = create_assigned_quiz_for_user(self.user)
        course_session = create_assigned_course_for_user(
            self.user, channel_id=uuid.uuid4().hex, content_id=uuid.uuid4().hex
        )
        self._assert_refused(self._start_resource(lesson="a"), "lesson")
        self._assert_refused(self._start_resource(quiz_id=quiz.id), "quiz_id")
        self._assert_refused(
            self._start(
                "coach_quiz", quiz_id=quiz.id, course_session_id=course_session.id
            ),
            "course_session_id",
        )

    def test_two_contexts(self):
        lesson = create_assigned_lesson_for_user(self.user)
        course_session = create_assigned_course_for_user(
            self.user, channel_id=uuid.uuid4().hex, content_id=uuid.uuid4().hex
        )
        self._assert_refused(
            self._start_resource(
                lesson_id=lesson.id, course_session_id=course_session.id
            ),
            "non_field_errors",
        )

    def test_unassigned_lesson(self):
        lesson = create_assigned_lesson_for_user(self.user)
        lesson.lesson_assignments.all().delete()
        response = self._start_resource(lesson_id=lesson.id)
        self._assert_refused(response, "lesson_id")
        self.assertEqual(response.data[0]["id"], "INVALID")


class UpdateAfterStartTestCase(ProgressTrackingHooksTestCase):
    def _assert_started(self, response):
        self.assertEqual(response.status_code, 200)
        session = ContentSessionLog.objects.get(id=response.data["session_id"])
        self.assertEqual(session.extra_fields["context"]["session_type"], "resource")
        self.assertEqual(
            self._update(session.id, interactions=[self._answer()]).status_code, 200
        )
        return session

    def test_resource_after_lesson_or_course_session_is_unassigned(self):
        lesson = create_assigned_lesson_for_user(self.user)
        course_session = create_assigned_course_for_user(
            self.user, channel_id=uuid.uuid4().hex, content_id=uuid.uuid4().hex
        )
        for context, assignments in (
            ({"lesson_id": lesson.id}, lesson.lesson_assignments),
            ({"course_session_id": course_session.id}, course_session.assignments),
        ):
            with self.subTest(context=context):
                session = self._assert_started(self._start_resource(**context))
                assignments.all().delete()
                self.assertEqual(self._update(session.id, progress=1).status_code, 200)

    def test_finished_coach_quiz_stays_closed_to_a_resource_session(self):
        quiz = create_assigned_quiz_for_user(self.user)
        session_id = self._start("coach_quiz", quiz_id=quiz.id).data["session_id"]
        self.assertEqual(self._update(session_id, progress=1).status_code, 200)
        quiz_id = quiz.id
        quiz.delete()

        response = self._start_resource(
            content_id=quiz_id,
            kind=content_kinds.EXERCISE,
            mastery_model={"type": exercises.QUIZ},
        )
        self.assertEqual(response.status_code, 403)

    def test_session_stored_without_a_type(self):
        session = self._assert_started(self._start_resource())
        del session.extra_fields["context"]["session_type"]
        session.save()
        self.assertEqual(self._update(session.id, progress=1).status_code, 400)
