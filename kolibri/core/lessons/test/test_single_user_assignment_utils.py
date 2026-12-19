import uuid

from django.test import override_settings
from django.test import TestCase
from morango.models.core import DeletedModels
from morango.models.core import Store
from morango.sync.controller import MorangoProfileController

from kolibri.core.auth.constants.morango_sync import PROFILE_FACILITY_DATA
from kolibri.core.auth.models import Classroom
from kolibri.core.auth.models import Facility
from kolibri.core.auth.models import FacilityUser
from kolibri.core.auth.models import LearnerGroup
from kolibri.core.auth.models import Membership
from kolibri.core.auth.test.helpers import provision_device
from kolibri.core.auth.test.helpers import receive_single_user_sync
from kolibri.core.auth.utils.users import set_adhoc_learners
from kolibri.core.content.models import ContentDownloadRequest
from kolibri.core.content.models import ContentRemovalRequest
from kolibri.core.content.models import ContentRequestStatus
from kolibri.core.content.utils.content_request import incomplete_removals_queryset
from kolibri.core.lessons.models import IndividualSyncableLesson
from kolibri.core.lessons.models import Lesson
from kolibri.core.lessons.models import LessonAssignment
from kolibri.core.lessons.single_user_assignment_utils import (
    update_individual_syncable_lessons_from_assignments,
)


class SingleUserLessonTestCase(TestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        provision_device()
        cls.facility = Facility.objects.create(name="My Facility")
        cls.classroom = Classroom.objects.create(
            name="My Classroom", parent=cls.facility
        )
        cls.coach = FacilityUser.objects.create(username="coach", facility=cls.facility)

    def setUp(self):
        self.node_id = uuid.uuid4().hex
        self.lesson = Lesson.objects.create(
            title="My Lesson",
            collection=self.classroom,
            created_by=self.coach,
            is_active=True,
            resources=[
                {
                    "contentnode_id": self.node_id,
                    "content_id": uuid.uuid4().hex,
                    "channel_id": uuid.uuid4().hex,
                }
            ],
        )

    def _assert_resources_freed(self):
        requested = set(
            ContentRemovalRequest.objects.filter(
                contentnode_id=self.node_id
            ).values_list("id", flat=True)
        )
        self.assertTrue(requested)
        self.assertEqual(
            requested,
            set(
                incomplete_removals_queryset()
                .filter(contentnode_id=self.node_id)
                .values_list("id", flat=True)
            ),
        )


class UpdateAssignmentsFromIndividualSyncableLessonsTestCase(SingleUserLessonTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.learner = FacilityUser.objects.create(
            username="learner", facility=cls.facility
        )
        cls.classroom.add_member(cls.learner)

    def _sync_assignment(self, learner, collection):
        syncable = IndividualSyncableLesson.objects.create(
            user=learner,
            collection=collection,
            lesson_id=self.lesson.id,
            serialized_lesson=IndividualSyncableLesson.serialize_lesson(self.lesson),
        )
        receive_single_user_sync(learner, saved=[syncable])
        return syncable

    def _sync_deletion(self, syncable, *deleted):
        receive_single_user_sync(syncable.user, deleted=[*deleted, syncable])

    def test_deleted_lesson_frees_its_resources(self):
        self._sync_deletion(self._sync_assignment(self.learner, self.classroom))

        self._assert_resources_freed()

    def test_resource_removed_from_lesson_deletes_its_failed_download(self):
        kept_resources = self.lesson.resources
        removed_node_id = uuid.uuid4().hex
        self.lesson.resources = [
            *kept_resources,
            {
                "contentnode_id": removed_node_id,
                "content_id": uuid.uuid4().hex,
                "channel_id": uuid.uuid4().hex,
            },
        ]
        self.lesson.save()
        syncable = self._sync_assignment(self.learner, self.classroom)
        removed_request = ContentDownloadRequest.objects.filter(
            source_model=Lesson.morango_model_name,
            contentnode_id=removed_node_id,
        )
        self.assertEqual(
            removed_request.update(status=ContentRequestStatus.Failed, failure_count=1),
            1,
        )
        self.lesson.resources = kept_resources
        syncable.serialized_lesson = IndividualSyncableLesson.serialize_lesson(
            self.lesson
        )
        syncable.save()

        receive_single_user_sync(self.learner, saved=[syncable])

        self.assertFalse(removed_request.exists())
        self.assertTrue(
            ContentDownloadRequest.objects.filter(
                source_model=Lesson.morango_model_name,
                source_id=self.lesson.id,
                contentnode_id=self.node_id,
            ).exists()
        )

    def test_learner_removed_from_group_frees_its_resources(self):
        group = LearnerGroup.objects.create(name="A", parent=self.classroom)
        group.add_learner(self.learner)
        syncable = self._sync_assignment(self.learner, group)
        self._sync_deletion(
            syncable, Membership.objects.get(user=self.learner, collection=group)
        )

        self._assert_resources_freed()

    def test_lesson_another_learner_holds_stays_assigned_to_them(self):
        group_a = LearnerGroup.objects.create(name="A", parent=self.classroom)
        group_a.add_learner(self.learner)
        other = FacilityUser.objects.create(username="other", facility=self.facility)
        self.classroom.add_member(other)
        group_b = LearnerGroup.objects.create(name="B", parent=self.classroom)
        group_b.add_learner(other)

        syncable = self._sync_assignment(self.learner, group_a)
        self._sync_assignment(other, group_b)
        self._sync_deletion(syncable)

        self.assertTrue(
            Lesson.objects.filter(
                id=self.lesson.id,
                is_active=True,
                lesson_assignments__collection__membership__user=other,
            ).exists()
        )

    def test_freed_lesson_deletion_is_not_synced(self):
        self._sync_deletion(self._sync_assignment(self.learner, self.classroom))

        self.assertFalse(DeletedModels.objects.filter(id=self.lesson.id).exists())


@override_settings(MORANGO_TEST_POSTGRESQL=True)
class UpdateIndividualSyncableLessonsFromAssignmentsTestCase(SingleUserLessonTestCase):
    def test_readded_adhoc_learner_row_serializes_as_present(self):
        learner = FacilityUser.objects.create(
            username="learner", facility=self.facility
        )
        self.classroom.add_member(learner)
        item = self.lesson

        def assign():
            set_adhoc_learners(item, [learner], LessonAssignment, "lesson", self.coach)
            update_individual_syncable_lessons_from_assignments(learner.id)
            MorangoProfileController(PROFILE_FACILITY_DATA).serialize_into_store()

        assign()
        row_id = IndividualSyncableLesson.objects.get(user=learner).id
        set_adhoc_learners(item, [], LessonAssignment, "lesson", self.coach)
        assign()

        self.assertFalse(Store.objects.get(id=row_id).deleted)
