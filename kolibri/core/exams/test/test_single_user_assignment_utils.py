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
from kolibri.core.exams.models import Exam
from kolibri.core.exams.models import ExamAssignment
from kolibri.core.exams.models import IndividualSyncableExam
from kolibri.core.exams.single_user_assignment_utils import (
    update_individual_syncable_exams_from_assignments,
)


class SingleUserExamTestCase(TestCase):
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
        questions = [
            {
                "exercise_id": self.node_id,
                "question_id": uuid.uuid4().hex,
                "title": "My Question",
                "counter_in_exercise": 0,
            }
        ]
        self.exam = Exam.objects.create(
            title="My Quiz",
            question_count=len(questions),
            collection=self.classroom,
            creator=self.coach,
            active=True,
            question_sources=[
                {
                    "section_title": "My Section",
                    "description": "",
                    "questions": questions,
                    "resource_pool": [],
                    "question_count": len(questions),
                    "learners_see_fixed_order": False,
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


class UpdateAssignmentsFromIndividualSyncableExamsTestCase(SingleUserExamTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.learner = FacilityUser.objects.create(
            username="learner", facility=cls.facility
        )
        cls.classroom.add_member(cls.learner)

    def _sync_assignment(self, learner, collection):
        syncable = IndividualSyncableExam.objects.create(
            user=learner,
            collection=collection,
            exam_id=self.exam.id,
            serialized_exam=IndividualSyncableExam.serialize_exam(self.exam),
        )
        receive_single_user_sync(learner, saved=[syncable])
        return syncable

    def _sync_deletion(self, syncable, *deleted):
        receive_single_user_sync(syncable.user, deleted=[*deleted, syncable])

    def test_deleted_quiz_frees_its_resources(self):
        self._sync_deletion(self._sync_assignment(self.learner, self.classroom))

        self._assert_resources_freed()

    def test_resource_removed_from_quiz_deletes_its_failed_download(self):
        [section] = self.exam.question_sources
        kept_questions = section["questions"]
        removed_node_id = uuid.uuid4().hex
        self.exam.question_sources = [
            {
                **section,
                "questions": [
                    *kept_questions,
                    {
                        "exercise_id": removed_node_id,
                        "question_id": uuid.uuid4().hex,
                        "title": "Removed Question",
                        "counter_in_exercise": 0,
                    },
                ],
            }
        ]
        self.exam.save()
        syncable = self._sync_assignment(self.learner, self.classroom)
        removed_request = ContentDownloadRequest.objects.filter(
            source_model=Exam.morango_model_name,
            contentnode_id=removed_node_id,
        )
        self.assertEqual(
            removed_request.update(status=ContentRequestStatus.Failed, failure_count=1),
            1,
        )
        self.exam.question_sources = [section]
        syncable.serialized_exam = IndividualSyncableExam.serialize_exam(self.exam)
        syncable.save()

        receive_single_user_sync(self.learner, saved=[syncable])

        self.assertFalse(removed_request.exists())
        self.assertTrue(
            ContentDownloadRequest.objects.filter(
                source_model=Exam.morango_model_name,
                source_id=self.exam.id,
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

    def test_quiz_another_learner_holds_stays_assigned_to_them(self):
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
            Exam.objects.filter(
                id=self.exam.id,
                active=True,
                assignments__collection__membership__user=other,
            ).exists()
        )

    def test_freed_quiz_deletion_is_not_synced(self):
        self._sync_deletion(self._sync_assignment(self.learner, self.classroom))

        self.assertFalse(DeletedModels.objects.filter(id=self.exam.id).exists())


@override_settings(MORANGO_TEST_POSTGRESQL=True)
class UpdateIndividualSyncableExamsFromAssignmentsTestCase(SingleUserExamTestCase):
    def test_readded_adhoc_learner_row_serializes_as_present(self):
        learner = FacilityUser.objects.create(
            username="learner", facility=self.facility
        )
        self.classroom.add_member(learner)
        item = self.exam

        def assign():
            set_adhoc_learners(item, [learner], ExamAssignment, "exam", self.coach)
            update_individual_syncable_exams_from_assignments(learner.id)
            MorangoProfileController(PROFILE_FACILITY_DATA).serialize_into_store()

        assign()
        row_id = IndividualSyncableExam.objects.get(user=learner).id
        set_adhoc_learners(item, [], ExamAssignment, "exam", self.coach)
        assign()

        self.assertFalse(Store.objects.get(id=row_id).deleted)
