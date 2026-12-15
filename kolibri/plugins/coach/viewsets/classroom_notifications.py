from datetime import timedelta
from typing import ClassVar

from django.utils.functional import cached_property
from django_filters.rest_framework import CharFilter
from django_filters.rest_framework import DateTimeFilter
from django_filters.rest_framework import DjangoFilterBackend
from django_filters.rest_framework import FilterSet
from django_filters.rest_framework import UUIDFilter
from rest_framework import permissions
from rest_framework import serializers
from rest_framework.response import Response

from kolibri.core.api import ReadOnlyValuesViewset
from kolibri.core.auth.constants import role_kinds
from kolibri.core.auth.models import Collection
from kolibri.core.content.models import ContentNode
from kolibri.core.courses.models import TestType
from kolibri.core.courses.models import UnitTestAssignment
from kolibri.core.decorators import query_params_required
from kolibri.core.logger.utils.pre_post_test import get_synthetic_content_id
from kolibri.core.notifications.models import LearnerProgressNotification
from kolibri.core.notifications.models import NotificationObjectType
from kolibri.core.notifications.models import NotificationsLog
from kolibri.core.serializers import split_text
from kolibri.utils.time_utils import local_now


class ClassroomNotificationsPermissions(permissions.BasePermission):
    """
    Allow only users with admin/coach permissions on a collection.
    """

    def has_permission(self, request, view):
        classroom_id = view.kwargs.get("classroom_id")

        allowed_roles = [role_kinds.ADMIN, role_kinds.COACH]

        try:
            return request.user.has_role_for(
                allowed_roles, Collection.objects.get(pk=classroom_id)
            )
        except (Collection.DoesNotExist, ValueError):
            return False


class ClassroomNotificationsFilter(FilterSet):
    classroom_id = UUIDFilter(field_name="classroom_id")
    after = DateTimeFilter(field_name="timestamp", lookup_expr="gt")
    before = DateTimeFilter(
        field_name="timestamp", lookup_expr="lt", method="filter_before"
    )
    learner_id = UUIDFilter(field_name="user_id")
    group_id = CharFilter(field_name="assignment_collections", lookup_expr="contains")

    class Meta:
        model = LearnerProgressNotification
        fields: ClassVar[list] = [
            "before",
            "after",
            "classroom_id",
            "learner_id",
            "group_id",
        ]

    def filter_before(self, queryset, name, value):
        # Don't allow arbitrary backwards lookups
        if self.request.query_params.get("limit"):
            return queryset.filter(timestamp__lt=value)
        return queryset

    def filter_queryset(self, queryset):
        queryset = super().filter_queryset(queryset)
        after = self.request.query_params.get("after")
        limit = self.request.query_params.get("limit")
        before_active = limit and self.request.query_params.get("before")
        if not after and not before_active:
            try:
                last_record = queryset.latest("timestamp")
                # returns all the notifications 24 hours older than the latest
                last_24h = last_record.timestamp - timedelta(days=1)
                queryset = queryset.filter(timestamp__gte=last_24h)
            except LearnerProgressNotification.DoesNotExist:
                return LearnerProgressNotification.objects.none()
        return queryset


class ClassroomNotificationsSerializer(serializers.ModelSerializer):
    object = serializers.CharField(source="notification_object", read_only=True)
    event = serializers.CharField(source="notification_event", read_only=True)
    title = serializers.CharField(read_only=True, allow_null=True)
    kind = serializers.CharField(read_only=True, allow_null=True)
    learning_activities = serializers.ListField(
        child=serializers.CharField(), read_only=True, allow_null=True
    )
    lesson_title = serializers.CharField(read_only=True, allow_null=True)
    test_type = serializers.ChoiceField(
        choices=TestType.choices(), read_only=True, allow_null=True
    )

    class Meta:
        model = LearnerProgressNotification
        fields = (
            "id",
            "timestamp",
            "user_id",
            "classroom_id",
            "lesson_id",
            "assignment_collections",
            "reason",
            "quiz_id",
            "quiz_num_correct",
            "quiz_num_answered",
            "contentnode_id",
            "object",
            "event",
            "course_session_id",
            "title",
            "kind",
            "learning_activities",
            "lesson_title",
            "test_type",
        )


class ClassroomNotificationsQuerySerializer(serializers.Serializer):
    limit = serializers.IntegerField(min_value=1, max_value=100, required=False)


@query_params_required(classroom_id=str)
class ClassroomNotificationsViewset(ReadOnlyValuesViewset):
    permission_classes = (ClassroomNotificationsPermissions,)

    filter_backends = (DjangoFilterBackend,)
    filterset_class = ClassroomNotificationsFilter
    serializer_class = ClassroomNotificationsSerializer
    deferred_fields = (
        "title",
        "kind",
        "learning_activities",
        "lesson_title",
        "test_type",
    )

    @cached_property
    def _limit(self):
        query = ClassroomNotificationsQuerySerializer(data=self.request.query_params)
        query.is_valid(raise_exception=True)
        return query.validated_data.get("limit")

    def get_queryset(self):
        return LearnerProgressNotification.objects.all()

    def annotate_queryset(self, queryset):
        queryset = queryset.order_by("-timestamp")
        if self._limit:
            return queryset[: self._limit]
        return queryset

    def consolidate(self, items, queryset):
        unresolved = dict.fromkeys(self.deferred_fields)
        for item in items:
            item.update(unresolved)

        course_items = [item for item in items if item["course_session_id"]]
        if not course_items:
            return items

        units_by_quiz_id = self._units_by_quiz_id(course_items)

        node_ids = set()
        sources = []
        for item in course_items:
            if item["object"] == NotificationObjectType.Quiz:
                title_node_id, item["test_type"] = units_by_quiz_id.get(
                    item["quiz_id"], (None, None)
                )
                lesson_node_id = None
            elif item["object"] == NotificationObjectType.Lesson:
                title_node_id = lesson_node_id = item["lesson_id"]
            else:
                title_node_id = item["contentnode_id"]
                lesson_node_id = item["lesson_id"]
            sources.append((item, title_node_id, lesson_node_id))
            node_ids.update(filter(None, (title_node_id, lesson_node_id)))

        # Notifications live in their own database (NotificationsRouter), so this
        # cannot be a join against the ContentNode table.
        nodes = {
            node["id"]: node
            for node in ContentNode.objects.filter(id__in=node_ids)
            .order_by()
            .values("id", "title", "kind", "learning_activities")
        }
        for item, title_node_id, lesson_node_id in sources:
            title_node = nodes.get(title_node_id)
            if title_node:
                item["title"] = title_node["title"]
                item["kind"] = title_node["kind"]
                item["learning_activities"] = split_text(
                    title_node["learning_activities"]
                )
            lesson_node = nodes.get(lesson_node_id)
            if lesson_node:
                item["lesson_title"] = lesson_node["title"]

        return items

    @staticmethod
    def _units_by_quiz_id(course_items):
        course_session_ids = {
            item["course_session_id"]
            for item in course_items
            if item["object"] == NotificationObjectType.Quiz
        }
        if not course_session_ids:
            return {}
        units_by_quiz_id = {}
        # One assignment row per assigned collection, all collapsing onto the same
        # synthetic id — the test is the same test for every collection.
        for assignment in (
            UnitTestAssignment.objects.filter(course_session_id__in=course_session_ids)
            .values("course_session_id", "unit_contentnode_id", "test_type")
            .distinct()
        ):
            quiz_id = get_synthetic_content_id(
                str(assignment["course_session_id"]),
                str(assignment["unit_contentnode_id"]),
                assignment["test_type"],
            )
            units_by_quiz_id[quiz_id] = (
                assignment["unit_contentnode_id"],
                assignment["test_type"],
            )
        return units_by_quiz_id

    def list(self, request, *args, **kwargs):
        # Validate limit before logging this coach's poll.
        limit = self._limit
        queryset = self.filter_queryset(self.get_queryset())

        logging_interval = local_now() - timedelta(minutes=5)
        logged_notifications = (
            NotificationsLog.objects.filter(timestamp__gte=logging_interval)
            .values("coach_id")
            .distinct()
            .count()
        )
        # Throttle writes: only log this coach's poll if fewer than 10 distinct
        # coaches are already recorded in the last 5 minutes, preventing excessive
        # SQLite writes under high coach load.
        if logged_notifications < 10:
            NotificationsLog.objects.create(coach_id=request.user.id)
            NotificationsLog.objects.filter(timestamp__lt=logging_interval).delete()

        more_results = bool(limit) and queryset[limit:].exists()

        return Response(
            {
                "results": self.serialize(queryset),
                "coaches_polling": logged_notifications,
                "more_results": more_results,
            }
        )
