from typing import ClassVar

from kolibri.core.auth.hooks import FacilityDataSyncHook
from kolibri.core.auth.sync_operations import AdHocGroupMergeOperation
from kolibri.core.courses.models import CourseSessionAssignment
from kolibri.plugins.hooks import register_hook


@register_hook
class CoursesSyncHook(FacilityDataSyncHook):
    cleanup_operations: ClassVar[list] = [
        AdHocGroupMergeOperation(CourseSessionAssignment, "course_session")
    ]
