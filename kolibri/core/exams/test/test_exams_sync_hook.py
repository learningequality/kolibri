from django.test import TestCase

from kolibri.core.auth.test.helpers import AdHocGroupMergeSyncTestMixin
from kolibri.core.exams.models import Exam
from kolibri.core.exams.models import ExamAssignment


class ExamAdHocGroupMergeTestCase(AdHocGroupMergeSyncTestMixin, TestCase):
    assignment_model = ExamAssignment
    parent_field = "exam"

    def create_item(self, classroom, creator):
        return Exam.objects.create(
            title="Quiz", collection=classroom, creator=creator, question_count=0
        )
