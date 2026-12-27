from django.test import TestCase

from kolibri.core.auth.test.helpers import AdHocGroupMergeSyncTestMixin
from kolibri.core.lessons.models import Lesson
from kolibri.core.lessons.models import LessonAssignment


class LessonAdHocGroupMergeTestCase(AdHocGroupMergeSyncTestMixin, TestCase):
    assignment_model = LessonAssignment
    parent_field = "lesson"

    def create_item(self, classroom, creator):
        return Lesson.objects.create(
            title="Lesson", collection=classroom, created_by=creator
        )
