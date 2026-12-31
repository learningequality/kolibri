from django.core.validators import MinValueValidator
from django.db import models
from morango.models import UUIDField
from morango.models.core import Store

from kolibri.core.auth.constants import role_kinds
from kolibri.core.auth.models import AbstractFacilityDataModel
from kolibri.core.auth.models import Collection
from kolibri.core.auth.models import FacilityUser
from kolibri.core.auth.permissions.base import RoleBasedPermissions
from kolibri.core.auth.utils.sync import ClassroomPartitionFactory
from kolibri.core.courses.models import CourseSession
from kolibri.core.errors import KolibriValidationError
from kolibri.core.fields import DateTimeTzField
from kolibri.utils.data import ChoicesEnum
from kolibri.utils.time_utils import local_now


class LessonStatus(ChoicesEnum):
    Active = "ACTIVE"
    Paused = "PAUSED"
    Ended = "ENDED"


class AttendanceSession(AbstractFacilityDataModel):
    """
    Represents a single meeting of a classroom: attendance taken, a lesson run, or both.
    """

    morango_model_name = "attendancesession"

    permissions = RoleBasedPermissions(
        target_field="collection",
        can_be_created_by=(role_kinds.ADMIN, role_kinds.COACH),
        can_be_read_by=(role_kinds.ADMIN, role_kinds.COACH),
        can_be_updated_by=(role_kinds.ADMIN, role_kinds.COACH),
        can_be_deleted_by=(role_kinds.ADMIN,),
    )

    collection = models.ForeignKey(
        Collection,
        related_name="attendance_sessions",
        blank=False,
        null=False,
        on_delete=models.CASCADE,
    )

    created_by = models.ForeignKey(
        FacilityUser,
        related_name="attendance_sessions_created",
        blank=True,
        null=True,
        on_delete=models.CASCADE,
    )

    session_start_datetime = DateTimeTzField(default=local_now)
    date_created = DateTimeTzField(default=local_now, editable=False)
    date_modified = DateTimeTzField(default=local_now)

    course_session = models.ForeignKey(
        CourseSession,
        related_name="attendance_sessions",
        blank=True,
        null=True,
        on_delete=models.SET_NULL,
    )
    # UUID reference to the lesson ContentNode (not FK due to sync constraints)
    lesson = UUIDField(blank=True, null=True)
    lesson_status = models.CharField(
        max_length=10,
        choices=LessonStatus.choices(),
        blank=True,
        null=True,
    )
    lesson_time_spent = models.FloatField(
        help_text="(in seconds, excluding pauses)",
        blank=True,
        null=True,
        validators=[MinValueValidator(0)],
    )
    lesson_resume_timestamp = DateTimeTzField(blank=True, null=True)
    lesson_start_timestamp = DateTimeTzField(blank=True, null=True)
    # Set once, when the lesson ends, unlike ContentSummaryLog.end_timestamp,
    # which moves with each activity
    lesson_end_timestamp = DateTimeTzField(blank=True, null=True)

    def __str__(self):
        return f"AttendanceSession for {self.collection}"

    def pre_save(self, **kwargs):
        super().pre_save(**kwargs)
        self.enforce_authoring_user_field("created_by", **kwargs)
        if kwargs.get("update_dirty_bit_to") is not False:
            self.date_modified = local_now()

    def infer_dataset(self, *args, **kwargs):
        return self.cached_related_dataset_lookup("collection")

    def calculate_partition(self):
        filter_factory = ClassroomPartitionFactory(self.dataset_id)
        filter_factory.set_coach_writeable()
        classroom_collection = ClassroomPartitionFactory.get_classroom_collection(
            collection=self.collection
        )
        return str(filter_factory.build(classroom_collection.id))

    def start_lesson(self, course_session, lesson_id):
        now = local_now()
        self.course_session = course_session
        self.lesson = lesson_id
        self.lesson_status = LessonStatus.Active
        self.lesson_time_spent = 0.0
        self.lesson_start_timestamp = now
        self.lesson_resume_timestamp = now
        self.save()

    def pause_lesson(self):
        self._stop_lesson_clock(local_now())
        self.lesson_status = LessonStatus.Paused
        self.save()

    def resume_lesson(self):
        self.lesson_resume_timestamp = local_now()
        self.lesson_status = LessonStatus.Active
        self.save()

    def end_lesson(self):
        now = local_now()
        self._stop_lesson_clock(now)
        self.lesson_status = LessonStatus.Ended
        self.lesson_end_timestamp = now
        self.save()

    def _stop_lesson_clock(self, now):
        if self.lesson_resume_timestamp is None:
            return
        elapsed = (now - self.lesson_resume_timestamp).total_seconds()
        self.lesson_time_spent += max(0.0, elapsed)
        self.lesson_resume_timestamp = None

    @classmethod
    def deserialize(cls, dict_model, sync_filter=None):
        cls.drop_user_outside_sync(dict_model, "created_by_id", sync_filter)
        course_session_id = dict_model.get("course_session_id")
        # Morango deletes a record whose foreign key points at a deleted one,
        # whatever the field's on_delete
        if (
            course_session_id
            and Store.objects.filter(id=course_session_id, deleted=True).exists()
        ):
            del dict_model["course_session_id"]
        return super().deserialize(dict_model, sync_filter=sync_filter)


class AttendanceRecord(AbstractFacilityDataModel):
    """
    One record per learner per attendance session.
    """

    morango_model_name = "attendancerecord"

    permissions = RoleBasedPermissions(
        target_field="collection",
        can_be_created_by=(role_kinds.ADMIN, role_kinds.COACH),
        can_be_read_by=(role_kinds.ADMIN, role_kinds.COACH),
        can_be_updated_by=(role_kinds.ADMIN, role_kinds.COACH),
        can_be_deleted_by=(role_kinds.ADMIN,),
        collection_field="attendance_session__collection",
    )

    attendance_session = models.ForeignKey(
        AttendanceSession,
        related_name="attendance_records",
        blank=False,
        null=False,
        on_delete=models.CASCADE,
    )

    user = models.ForeignKey(
        FacilityUser,
        related_name="attendance_records",
        blank=False,
        null=False,
        on_delete=models.CASCADE,
    )

    present = models.BooleanField(default=False)

    class Meta:
        unique_together = (("attendance_session", "user"),)

    @property
    def collection(self):
        return self.attendance_session.collection

    def __str__(self):
        return f"AttendanceRecord for {self.user} in {self.attendance_session}"

    def calculate_source_id(self):
        return f"{self.attendance_session_id}:{self.user_id}"

    def infer_dataset(self, *args, **kwargs):
        user_dataset_id = self.cached_related_dataset_lookup("user")
        session_dataset_id = self.cached_related_dataset_lookup("attendance_session")
        if user_dataset_id != session_dataset_id:
            raise KolibriValidationError(
                "User and attendance session for an AttendanceRecord object must be in same dataset."
            )
        return session_dataset_id

    def calculate_partition(self):
        return self.dataset_id
