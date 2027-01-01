import logging
from typing import ClassVar

from django.db import transaction
from django.db.models import Count
from django.db.models import Q
from django_filters.rest_framework import BooleanFilter
from django_filters.rest_framework import DjangoFilterBackend
from django_filters.rest_framework import FilterSet
from django_filters.rest_framework import IsoDateTimeFilter
from le_utils.constants import modalities
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.serializers import BooleanField
from rest_framework.serializers import IntegerField
from rest_framework.serializers import ModelSerializer
from rest_framework.serializers import PrimaryKeyRelatedField
from rest_framework.serializers import Serializer
from rest_framework.serializers import ValidationError

from kolibri.core import error_constants
from kolibri.core.api import ValuesViewset
from kolibri.core.attendance.models import AttendanceRecord
from kolibri.core.attendance.models import AttendanceSession
from kolibri.core.attendance.models import LessonStatus
from kolibri.core.auth.constants import collection_kinds
from kolibri.core.auth.models import Collection
from kolibri.core.auth.models import FacilityUser
from kolibri.core.auth.permissions import _ensure_raw_dict
from kolibri.core.auth.permissions import KolibriAuthPermissions
from kolibri.core.auth.permissions import KolibriAuthPermissionsFilter
from kolibri.core.auth.viewsets.facility_user import ChoiceInFilter
from kolibri.core.content.models import ContentNode
from kolibri.core.courses.models import CourseSession
from kolibri.core.serializers import DateTimeTzField
from kolibri.core.utils.lock import db_lock
from kolibri.core.utils.pagination import OptionalPageNumberPagination

logger = logging.getLogger(__name__)

RUNNING_LESSON_STATUSES = (LessonStatus.Active, LessonStatus.Paused)


class AttendanceRecordSerializer(ModelSerializer):
    user = PrimaryKeyRelatedField(queryset=FacilityUser.objects.all())
    present = BooleanField(default=False)

    class Meta:
        model = AttendanceRecord
        fields = ("id", "user", "present")


class AttendanceSessionSerializer(ModelSerializer):
    attendance_records = AttendanceRecordSerializer(
        many=True, required=False, write_only=True
    )
    collection = PrimaryKeyRelatedField(
        queryset=Collection.objects.exclude(kind=collection_kinds.FACILITY)
    )
    session_start_datetime = DateTimeTzField(required=False)
    present_count = IntegerField(read_only=True)
    total_count = IntegerField(read_only=True)

    class Meta:
        model = AttendanceSession
        fields = (
            "id",
            "collection",
            "created_by",
            "session_start_datetime",
            "attendance_records",
            "date_created",
            "date_modified",
            "present_count",
            "total_count",
            "course_session",
            "lesson",
            "lesson_status",
            "lesson_time_spent",
            "lesson_resume_timestamp",
            "lesson_start_timestamp",
            "lesson_end_timestamp",
        )
        read_only_fields = (
            "created_by",
            "date_created",
            "date_modified",
            "course_session",
            "lesson",
            "lesson_status",
            "lesson_time_spent",
            "lesson_resume_timestamp",
            "lesson_start_timestamp",
            "lesson_end_timestamp",
        )

    def get_fields(self):
        fields = super().get_fields()
        if self.instance is not None:
            fields["collection"].read_only = True
        return fields

    def validate(self, attrs):
        if not self.instance and "request" in self.context:
            attrs["created_by"] = self.context["request"].user
        collection = attrs.get("collection") or self.instance.collection
        if any(
            record["user"].dataset_id != collection.dataset_id
            for record in attrs.get("attendance_records", [])
        ):
            raise ValidationError({"attendance_records": "Invalid user IDs"})
        return attrs

    def create(self, validated_data):
        records_data = validated_data.pop("attendance_records", [])
        with transaction.atomic():
            session = AttendanceSession.objects.create(**validated_data)
            for record_data in records_data:
                AttendanceRecord.objects.create(
                    attendance_session=session, **record_data
                )
        return session

    def update(self, instance, validated_data):
        records_data = validated_data.pop("attendance_records", None)
        with transaction.atomic():
            for field, value in validated_data.items():
                setattr(instance, field, value)
            instance.save(update_fields=[*validated_data, "date_modified"])
            if records_data is not None:
                for record_data in records_data:
                    AttendanceRecord.objects.update_or_create(
                        attendance_session=instance,
                        user=record_data["user"],
                        defaults={"present": record_data.get("present", False)},
                    )
        return instance


class StartLessonSerializer(Serializer):
    course_session = PrimaryKeyRelatedField(queryset=CourseSession.objects.all())
    lesson = PrimaryKeyRelatedField(
        queryset=ContentNode.objects.filter(
            modality=modalities.LESSON, parent__modality=modalities.UNIT
        ).select_related("parent")
    )
    attendance_session = PrimaryKeyRelatedField(
        queryset=AttendanceSession.objects.all(), required=False
    )

    def validate(self, attrs):
        course_session = attrs["course_session"]
        if attrs["lesson"].parent.parent_id != course_session.course:
            raise ValidationError(
                "Lesson does not belong to this course", code=error_constants.INVALID
            )
        session = attrs.get("attendance_session")
        if session and session.collection_id != course_session.collection_id:
            raise ValidationError(
                "Attendance session is not in the course session's class",
                code=error_constants.INVALID,
            )
        if session and session.lesson_status:
            raise ValidationError(
                "Attendance session already has a lesson run",
                code=error_constants.INVALID,
            )
        return attrs


class AttendanceSessionFilter(FilterSet):
    start_date = IsoDateTimeFilter(
        field_name="session_start_datetime", lookup_expr="gte"
    )
    end_date = IsoDateTimeFilter(field_name="session_start_datetime", lookup_expr="lt")
    lesson_status = ChoiceInFilter(choices=LessonStatus.choices())
    has_lesson_run = BooleanFilter(
        field_name="lesson_status", lookup_expr="isnull", exclude=True
    )

    class Meta:
        model = AttendanceSession
        fields: ClassVar[list] = [
            "collection",
            "start_date",
            "end_date",
            "course_session",
            "lesson",
            "lesson_status",
            "has_lesson_run",
        ]


class AttendanceSessionPermissions(KolibriAuthPermissions):
    lesson_run_actions = ("start_lesson", "pause_lesson", "resume_lesson", "end_lesson")

    def has_permission(self, request, view):
        if view.action in self.lesson_run_actions:
            return request.user.is_authenticated
        return super().has_permission(request, view)

    def has_object_permission(self, request, view, obj):
        if view.action in self.lesson_run_actions:
            return request.user.can_update(obj)
        return super().has_object_permission(request, view, obj)

    def validator(self, request, view, datum):
        # Guard ensures anonymous users always get 403, not 400 from to_internal_value (#14230)
        if request.user.is_anonymous:
            return False
        model = view.get_serializer_class().Meta.model
        datum = _ensure_raw_dict(datum)
        validated_data = view.get_serializer().to_internal_value(datum)
        validated_data.pop("attendance_records", None)
        validated_data["created_by"] = request.user
        return request.user.can_create(model, validated_data)


class AttendanceSessionViewSet(ValuesViewset):
    serializer_class = AttendanceSessionSerializer
    permission_classes = (AttendanceSessionPermissions,)
    filter_backends = (KolibriAuthPermissionsFilter, DjangoFilterBackend)
    filterset_class = AttendanceSessionFilter
    pagination_class = OptionalPageNumberPagination

    def annotate_queryset(self, queryset):
        return queryset.annotate(
            present_count=Count(
                "attendance_records", filter=Q(attendance_records__present=True)
            ),
            total_count=Count("attendance_records"),
        )

    def get_queryset(self):
        return AttendanceSession.objects.order_by("-session_start_datetime")

    @action(detail=False, methods=["get"])
    def recent(self, request):
        try:
            limit = max(1, min(int(request.query_params.get("limit", 5)), 50))
        except (ValueError, TypeError):
            limit = 5
        queryset = self.filter_queryset(self.get_queryset())
        queryset = self.annotate_queryset(queryset)[:limit]
        return Response(self.serialize_queryset(queryset))

    @action(detail=False, methods=["post"])
    def start_lesson(self, request):
        with db_lock():
            serializer = StartLessonSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            course_session = serializer.validated_data["course_session"]
            session = serializer.validated_data.get(
                "attendance_session"
            ) or AttendanceSession(
                collection=course_session.collection, created_by=request.user
            )
            if not request.user.can_update(session):
                self.permission_denied(request)
            if AttendanceSession.objects.filter(
                collection=course_session.collection,
                lesson_status__in=RUNNING_LESSON_STATUSES,
            ).exists():
                raise ValidationError(
                    {"course_session": ["The class already has a running lesson"]},
                    code=error_constants.LESSON_ALREADY_RUNNING,
                )
            session.start_lesson(course_session, serializer.validated_data["lesson"].id)
        return Response(self.serialize_object(pk=session.pk))

    @action(detail=True, methods=["post"])
    def pause_lesson(self, request, pk=None):
        return self._change_lesson_run(
            (LessonStatus.Active,), AttendanceSession.pause_lesson
        )

    @action(detail=True, methods=["post"])
    def resume_lesson(self, request, pk=None):
        return self._change_lesson_run(
            (LessonStatus.Paused,), AttendanceSession.resume_lesson
        )

    @action(detail=True, methods=["post"])
    def end_lesson(self, request, pk=None):
        return self._change_lesson_run(
            RUNNING_LESSON_STATUSES, AttendanceSession.end_lesson
        )

    def _change_lesson_run(self, from_statuses, change):
        with db_lock():
            session = self.get_object()
            if session.lesson_status not in from_statuses:
                raise ValidationError(
                    {"lesson_status": ["Not possible in the lesson's current status"]},
                    code=error_constants.INVALID,
                )
            change(session)
        return Response(self.serialize_object())
