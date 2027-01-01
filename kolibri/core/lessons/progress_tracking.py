from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.exceptions import ValidationError

from kolibri.core.lessons.models import Lesson
from kolibri.core.serializers import HexOnlyUUIDField


class LessonContextSerializer(serializers.Serializer):
    stored_fields = ("lesson_id",)

    lesson_id = HexOnlyUUIDField()

    def validate_lesson_id(self, lesson_id):
        user = self.context["request"].user
        if user.is_anonymous:
            raise PermissionDenied("Cannot access a lesson if not logged in")
        if not Lesson.objects.filter(
            lesson_assignments__collection_id__in=user.memberships.all().values(
                "collection_id"
            ),
            id=lesson_id,
        ).exists():
            raise ValidationError("Invalid lesson_id")
        return lesson_id
