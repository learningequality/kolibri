from rest_framework import serializers
from rest_framework.permissions import BasePermission

from kolibri.core.exams.models import Exam
from kolibri.core.serializers import HexOnlyUUIDField


class CoachQuizSessionSerializer(serializers.Serializer):
    stored_fields = ("quiz_id",)

    quiz_id = HexOnlyUUIDField()


class CanAccessQuiz(BasePermission):
    def has_object_permission(self, request, view, obj):
        user = request.user
        return (
            not user.is_anonymous
            and Exam.objects.filter(
                active=True,
                archive=False,
                assignments__collection_id__in=user.memberships.all().values(
                    "collection_id"
                ),
                id=obj.extra_fields["context"]["quiz_id"],
            ).exists()
        )
