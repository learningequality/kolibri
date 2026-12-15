import uuid

from django.test import TestCase

from kolibri.core.auth.test.helpers import AdHocGroupMergeSyncTestMixin
from kolibri.core.courses.models import CourseSession
from kolibri.core.courses.models import CourseSessionAssignment


class CourseSessionAdHocGroupMergeTestCase(AdHocGroupMergeSyncTestMixin, TestCase):
    assignment_model = CourseSessionAssignment
    parent_field = "course_session"

    def create_item(self, classroom, creator):
        return CourseSession.objects.create(
            title="Course",
            collection=classroom,
            created_by=creator,
            course=uuid.uuid4().hex,
        )
