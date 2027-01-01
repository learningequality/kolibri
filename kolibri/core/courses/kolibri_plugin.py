from le_utils.constants import content_kinds
from le_utils.constants import exercises

from kolibri.core.content.hooks import ResourceContextHook
from kolibri.core.courses.progress_tracking import CanAccessUnitTest
from kolibri.core.courses.progress_tracking import CourseSessionContextSerializer
from kolibri.core.courses.progress_tracking import get_test_version
from kolibri.core.courses.progress_tracking import PrePostTestSessionSerializer
from kolibri.core.logger.hooks import SessionTypeHook
from kolibri.core.logger.utils.pre_post_test import get_synthetic_content_id
from kolibri.plugins.hooks import register_hook


@register_hook
class PrePostTestSessionType(SessionTypeHook):
    name = "pre_post_test"
    serializer_class = PrePostTestSessionSerializer
    permission_classes = (CanAccessUnitTest,)

    def get_log_fields(self, validated_data):
        return {
            # Synthetic content_id: shared across all learners for this test instance.
            "content_id": get_synthetic_content_id(
                validated_data["course_session_id"],
                validated_data["unit_id"],
                validated_data["test_type"],
            ),
            "channel_id": None,
            "kind": content_kinds.QUIZ,
        }

    def get_mastery_criterion(self, user, validated_data):
        test_type = validated_data["test_type"]
        return {
            "type": exercises.PRE_POST_TEST,
            "version": get_test_version(
                user.id,
                validated_data["course_session_id"],
                validated_data["unit_id"],
                test_type,
            ),
            "test_type": test_type,
        }

    def filter_masterylogs(self, masterylogs, mastery_criterion):
        return masterylogs.filter(mastery_level__lt=0).pre_post_tests()

    def refuses_update(self, masterylog):
        return (
            masterylog.complete
            and masterylog.mastery_criterion.get("type") == exercises.PRE_POST_TEST
        )


@register_hook
class CourseSessionContext(ResourceContextHook):
    serializer_class = CourseSessionContextSerializer
