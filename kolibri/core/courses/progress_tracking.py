import hashlib

from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import BasePermission

from kolibri.core.courses.models import CourseSession
from kolibri.core.courses.models import UnitTestAssignment
from kolibri.core.serializers import HexOnlyUUIDField


class PrePostTestSessionSerializer(serializers.Serializer):
    stored_fields = ("course_session_id", "unit_id", "test_type")

    course_session_id = HexOnlyUUIDField()
    unit_id = HexOnlyUUIDField()
    test_type = serializers.ChoiceField(choices=[("pre", "Pre"), ("post", "Post")])


class CourseSessionContextSerializer(serializers.Serializer):
    stored_fields = ("course_session_id",)

    course_session_id = HexOnlyUUIDField()

    def validate_course_session_id(self, course_session_id):
        user = self.context["request"].user
        if user.is_anonymous:
            raise PermissionDenied("Cannot access a course if not logged in")
        if not CourseSession.objects.filter(
            assignments__collection_id__in=user.memberships.all().values(
                "collection_id"
            ),
            id=course_session_id,
        ).exists():
            raise ValidationError("Invalid course_session_id")
        return course_session_id


class CanAccessUnitTest(BasePermission):
    def has_object_permission(self, request, view, obj):
        user = request.user
        if user.is_anonymous:
            return False
        context = obj.extra_fields["context"]
        user_collection_ids = user.memberships.all().values("collection_id")
        return UnitTestAssignment.objects.filter(
            course_session_id=context["course_session_id"],
            course_session__assignments__collection_id__in=user_collection_ids,
            unit_contentnode_id=context["unit_id"],
            test_type=context["test_type"],
            closed=False,
            collection_id__in=user_collection_ids,
        ).exists()


def get_test_version(user_id, course_session_id, unit_id, test_type):
    # Deterministic hash for A/B split: same user always gets the same version
    # per unit, but pre and post tests get opposite versions so learners don't
    # see the same questions on both. Last hex digit parity drives the split.
    # See PR #14316 (issue #14133) for the pre/post test design rationale.
    raw = f"{user_id}:{course_session_id}:{unit_id}"
    deterministic_hash = hashlib.md5(raw.encode()).hexdigest()

    # A/B version: last hex digit even -> pre=A/post=B; odd -> reverse
    last_digit = int(deterministic_hash[-1], 16)
    if last_digit % 2 == 0:
        return "A" if test_type == "pre" else "B"
    return "B" if test_type == "pre" else "A"
