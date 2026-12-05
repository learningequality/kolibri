from typing import ClassVar

from django_filters.rest_framework import BooleanFilter
from django_filters.rest_framework import CharFilter
from django_filters.rest_framework import DjangoFilterBackend
from django_filters.rest_framework import NumberFilter
from rest_framework import serializers
from rest_framework.exceptions import ValidationError

from kolibri.core.api import ReadOnlyValuesViewset
from kolibri.core.auth.permissions import KolibriAuthPermissions
from kolibri.core.auth.permissions import KolibriAuthPermissionsFilter
from kolibri.core.exams.models import Exam
from kolibri.core.logger.utils.quiz import counted_quiz_tries
from kolibri.core.logger.utils.quiz import latest_item_attempts
from kolibri.core.logger.utils.quiz import latest_practice_quiz_tries
from kolibri.core.utils.pagination import OptionalPageNumberPagination

from ..models import AttemptLog
from .filters import BaseLogFilter


class AttemptLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = AttemptLog
        fields = (
            "id",
            "item",
            "start_timestamp",
            "end_timestamp",
            "completion_timestamp",
            "time_spent",
            "complete",
            "correct",
            "hinted",
            "answer",
            "simple_answer",
            "interaction_history",
            "user",
            "error",
            "masterylog",
            "sessionlog",
        )


class AttemptLogDiffSerializer(AttemptLogSerializer):
    diff__correct = serializers.IntegerField(allow_null=True, read_only=True)

    class Meta(AttemptLogSerializer.Meta):
        fields = (*AttemptLogSerializer.Meta.fields, "diff__correct")


class AttemptFilter(BaseLogFilter):
    content = CharFilter(method="filter_content")
    mastery_level = NumberFilter(field_name="masterylog__mastery_level")
    latest = BooleanFilter(method="filter_latest")

    def filter_content(self, queryset, name, value):
        return queryset.filter(masterylog__summarylog__content_id=value)

    def filter_latest(self, queryset, name, value):
        if not value:
            return queryset
        content_id = self.form.cleaned_data["content"]
        if not content_id:
            raise ValidationError({"latest": "latest requires content"})
        quiz = Exam.objects.filter(id=content_id).values("active").first()
        if quiz is None:
            tries = latest_practice_quiz_tries(content_id)
        else:
            tries = counted_quiz_tries(content_id, quiz["active"])
        return latest_item_attempts(queryset.filter(masterylog__in=tries))

    class Meta:
        model = AttemptLog
        fields: ClassVar[list] = [
            "masterylog",
            "complete",
            "user",
            "content",
            "item",
            "mastery_level",
        ]


class AttemptLogViewSet(ReadOnlyValuesViewset):
    permission_classes = (KolibriAuthPermissions,)
    filter_backends = (
        KolibriAuthPermissionsFilter,
        DjangoFilterBackend,
    )
    queryset = AttemptLog.objects.all()
    pagination_class = OptionalPageNumberPagination
    filterset_class = AttemptFilter
    serializer_class = AttemptLogSerializer
