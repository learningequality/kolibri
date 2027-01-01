from typing import ClassVar

from le_utils.constants import content_kinds
from le_utils.constants import exercises

from kolibri.core.auth.hooks import FacilityDataSyncHook
from kolibri.core.auth.sync_operations import KolibriSingleUserSyncOperation
from kolibri.core.exams.models import Exam
from kolibri.core.exams.progress_tracking import CanAccessQuiz
from kolibri.core.exams.progress_tracking import CoachQuizSessionSerializer
from kolibri.core.logger.hooks import SessionTypeHook
from kolibri.plugins.hooks import register_hook

from .single_user_assignment_utils import (
    update_assignments_from_individual_syncable_exams,
)
from .single_user_assignment_utils import (
    update_individual_syncable_exams_from_assignments,
)


class SingleUserExamSerializeOperation(KolibriSingleUserSyncOperation):
    def handle_remote_user(self, context, user_id):
        self._assert(context.is_producer)
        # if we're about to send data to a single-user device, prep the syncable exam assignments
        update_individual_syncable_exams_from_assignments(user_id)
        return False


class SingleUserExamCleanupOperation(KolibriSingleUserSyncOperation):
    priority = 10

    def handle_local_user(self, context, user_id):
        self._assert(context.is_receiver)
        # if we've just received data on a single-user device, update the exams and assignments
        update_assignments_from_individual_syncable_exams(user_id)
        return False


@register_hook
class ExamsSyncHook(FacilityDataSyncHook):
    serializing_operations: ClassVar[list] = [SingleUserExamSerializeOperation()]
    cleanup_operations: ClassVar[list] = [SingleUserExamCleanupOperation()]


def _is_finished_coach_quiz(masterylog):
    criterion = masterylog.mastery_criterion
    return bool(
        masterylog.complete
        and criterion.get("type") == exercises.QUIZ
        and criterion.get("coach_assigned")
    )


@register_hook
class CoachQuizSessionType(SessionTypeHook):
    name = "coach_quiz"
    serializer_class = CoachQuizSessionSerializer
    permission_classes = (CanAccessQuiz,)

    def get_log_fields(self, validated_data):
        return {
            "content_id": validated_data["quiz_id"],
            "channel_id": None,
            "kind": content_kinds.QUIZ,
        }

    def reserves_content_id(self, content_id):
        return Exam.objects.filter(id=content_id).exists()

    def get_mastery_criterion(self, user, validated_data):
        return {"type": exercises.QUIZ, "coach_assigned": True}

    def filter_masterylogs(self, masterylogs, mastery_criterion):
        return masterylogs.filter(mastery_level__lt=0).exclude_pre_post_tests()

    def refuses_resume(self, masterylog):
        return _is_finished_coach_quiz(masterylog)

    def refuses_update(self, masterylog):
        return _is_finished_coach_quiz(masterylog)
