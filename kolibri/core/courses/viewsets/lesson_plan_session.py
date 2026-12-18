from django_filters.rest_framework import DjangoFilterBackend
from le_utils.constants import modalities
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.serializers import ModelSerializer
from rest_framework.serializers import PrimaryKeyRelatedField
from rest_framework.serializers import ValidationError

from kolibri.core import error_constants
from kolibri.core.api import ValuesViewset
from kolibri.core.auth.permissions import KolibriAuthPermissions
from kolibri.core.auth.permissions import KolibriAuthPermissionsFilter
from kolibri.core.content.models import ContentNode
from kolibri.core.serializers import DateTimeTzField
from kolibri.core.serializers import HexOnlyUUIDField
from kolibri.utils.time_utils import local_now

from ..models import CourseSession
from ..models import LessonPlanSession
from ..models import LessonPlanSessionStatus


class LessonPlanSessionSerializer(ModelSerializer):
    course_session = PrimaryKeyRelatedField(
        queryset=CourseSession.objects.select_related("collection")
    )
    lesson_contentnode_id = HexOnlyUUIDField()
    started_at = DateTimeTzField(read_only=True)
    ended_at = DateTimeTzField(read_only=True)
    last_resumed_at = DateTimeTzField(read_only=True)

    class Meta:
        model = LessonPlanSession
        fields = (
            "id",
            "course_session",
            "lesson_contentnode_id",
            "collection",
            "status",
            "started_by",
            "started_at",
            "ended_at",
            "last_resumed_at",
            "elapsed_seconds",
        )
        read_only_fields = (
            "collection",
            "status",
            "started_by",
            "elapsed_seconds",
        )

    def get_fields(self):
        fields = super().get_fields()
        if self.instance is not None:
            fields["course_session"].read_only = True
            fields["lesson_contentnode_id"].read_only = True
        return fields

    def to_internal_value(self, data):
        attrs = super().to_internal_value(data)
        if self.instance is None:
            attrs["collection"] = attrs["course_session"].collection
        return attrs

    def validate(self, attrs):
        if self.instance is not None:
            return attrs
        course_session = attrs["course_session"]
        if not ContentNode.objects.filter(
            id=attrs["lesson_contentnode_id"],
            modality=modalities.LESSON,
            parent__parent_id=course_session.course,
        ).exists():
            raise ValidationError(
                "Lesson does not belong to this course", code=error_constants.INVALID
            )
        if (
            LessonPlanSession.objects.filter(collection=attrs["collection"])
            .exclude(status=LessonPlanSessionStatus.Ended)
            .exists()
        ):
            raise ValidationError(
                "This class already has a lesson in progress",
                code=error_constants.LESSON_ALREADY_IN_PROGRESS,
            )
        return attrs

    def create(self, validated_data):
        now = local_now()
        return LessonPlanSession.objects.create(
            started_by=self.context["request"].user,
            started_at=now,
            last_resumed_at=now,
            **validated_data,
        )


_TRANSITION_ACTIONS = ("pause", "resume", "end")


class LessonPlanSessionPermissions(KolibriAuthPermissions):
    def has_object_permission(self, request, view, obj):
        if view.action in _TRANSITION_ACTIONS:
            return request.user.can_update(obj)
        return super().has_object_permission(request, view, obj)

    def validator(self, request, view, datum):
        if request.user.is_anonymous:
            return False
        if view.action in _TRANSITION_ACTIONS:
            return True
        return super().validator(request, view, datum)


def _banked_elapsed_seconds(session, now):
    if session.last_resumed_at is None:
        return session.elapsed_seconds
    stretch = (now - session.last_resumed_at).total_seconds()
    return session.elapsed_seconds + max(0, int(stretch))


class LessonPlanSessionViewset(ValuesViewset):
    serializer_class = LessonPlanSessionSerializer
    filter_backends = (KolibriAuthPermissionsFilter, DjangoFilterBackend)
    filterset_fields = (
        "course_session",
        "collection",
        "lesson_contentnode_id",
        "status",
    )
    permission_classes = (LessonPlanSessionPermissions,)
    queryset = LessonPlanSession.objects.all().order_by("-started_at")

    def _transition(self, allowed_from, new_status):
        session = self.get_object()
        if session.status not in allowed_from:
            raise ValidationError(
                {"status": [f"Cannot {self.action} a {session.status} lesson session"]},
                code=error_constants.INVALID,
            )
        now = local_now()
        session.elapsed_seconds = _banked_elapsed_seconds(session, now)
        session.last_resumed_at = (
            now if new_status == LessonPlanSessionStatus.Active else None
        )
        if new_status == LessonPlanSessionStatus.Ended:
            session.ended_at = now
        session.status = new_status
        session.save()
        return Response(self.serialize_object())

    @action(detail=True, methods=["post"])
    def pause(self, request, pk=None):
        return self._transition(
            (LessonPlanSessionStatus.Active,), LessonPlanSessionStatus.Paused
        )

    @action(detail=True, methods=["post"])
    def resume(self, request, pk=None):
        return self._transition(
            (LessonPlanSessionStatus.Paused,), LessonPlanSessionStatus.Active
        )

    @action(detail=True, methods=["post"])
    def end(self, request, pk=None):
        return self._transition(
            (LessonPlanSessionStatus.Active, LessonPlanSessionStatus.Paused),
            LessonPlanSessionStatus.Ended,
        )
