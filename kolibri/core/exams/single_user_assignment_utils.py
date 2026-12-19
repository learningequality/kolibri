from django.db.models import Q

from kolibri.core.auth.constants import collection_kinds
from kolibri.core.auth.utils.delete import DisablePostDeleteSignal
from kolibri.core.auth.utils.delete import forget_deletions
from kolibri.core.auth.utils.sync import learner_canonicalized_assignments
from kolibri.core.content.signals import add_removal_requests
from kolibri.core.content.utils.assignment import DeletedAssignment

from .models import Exam
from .models import ExamAssignment
from .models import IndividualSyncableExam


def update_individual_syncable_exams_from_assignments(user_id):
    """
    Updates the set of IndividualSyncableExam objects for the user.
    """
    syncableexams = IndividualSyncableExam.objects.filter(user_id=user_id)
    assignments = learner_canonicalized_assignments(
        "exam",
        ExamAssignment.objects.filter(
            collection__membership__user_id=user_id, exam__active=True
        ).distinct(),
    )

    # get a list of all active assignments that don't have a syncable exam
    to_create = assignments.exclude(exam_id__in=syncableexams.values_list("exam_id"))

    # get a list of all syncable exams that still have an active assignment
    to_update = syncableexams.filter(exam_id__in=assignments.values_list("exam_id"))

    # get a list of all syncable exams that don't have an active assignment anymore
    to_delete = syncableexams.exclude(exam_id__in=assignments.values_list("exam_id"))

    # create new syncable exam objects for all new assignments
    created_ids = []
    for assignment in to_create:
        syncableexam = IndividualSyncableExam.objects.create(
            user_id=user_id,
            exam_id=assignment.exam_id,
            serialized_exam=IndividualSyncableExam.serialize_exam(assignment.exam),
            collection=assignment.collection,
        )
        created_ids.append(syncableexam.id)
    forget_deletions(created_ids)

    # update existing syncable exam objects for all active assignments
    for syncableexam in to_update:
        assignment = assignments.get(exam_id=syncableexam.exam_id)
        updated_serialization = IndividualSyncableExam.serialize_exam(assignment.exam)
        if (
            syncableexam.serialized_exam != updated_serialization
            or syncableexam.collection_id != assignment.collection_id
        ):
            syncableexam.serialized_exam = updated_serialization
            syncableexam.collection_id = assignment.collection_id
            syncableexam.save()

    # delete syncable exam objects that don't have an active assignment anymore
    to_delete.delete()


def _get_classroom_id_from_syncable_exam(syncableexam):
    """
    Helper function to get the classroom ID from a syncable exam.
    Handles both classroom and group collections.
    """
    if syncableexam.collection.kind == collection_kinds.CLASSROOM:
        return syncableexam.collection.id
    # For learner groups and ad hoc groups, get parent classroom
    return syncableexam.collection.parent.id


def update_assignments_from_individual_syncable_exams(user_id):
    """
    Looks at IndividualSyncableExams for a user and creates/deletes
    the corresponding Exams and ExamAssignments as needed.
    """
    syncableexams = IndividualSyncableExam.objects.filter(user_id=user_id)
    assignments = ExamAssignment.objects.filter(
        collection__membership__user_id=user_id, exam__active=True
    )

    # get a list of all syncable exams that aren't locally assigned
    to_create = syncableexams.exclude(
        exam_id__in=assignments.values_list("exam_id")
    ).distinct()

    # get a list of all assignments that may need updating from syncable exams
    to_update = assignments.filter(
        exam_id__in=syncableexams.values_list("exam_id")
    ).distinct()

    # get a list of all active assignments that no longer have a syncable exam
    to_delete = assignments.exclude(exam_id__in=syncableexams.values_list("exam_id"))

    # create new assignments and exams for all new syncable exam objects
    for syncableexam in to_create:
        exam = IndividualSyncableExam.deserialize_exam(syncableexam.serialized_exam)
        exam.collection_id = exam.collection_id or _get_classroom_id_from_syncable_exam(
            syncableexam
        )
        exam.creator_id = user_id
        exam.save(update_dirty_bit_to=False)

        try:
            ExamAssignment.objects.get(
                collection=syncableexam.collection,
                exam=exam,
            )
        except ExamAssignment.DoesNotExist:
            assignment = ExamAssignment(
                collection=syncableexam.collection,
                exam=exam,
                assigned_by_id=user_id,  # failed validation without this, so pretend it's self-assigned
            )
            assignment.save(update_dirty_bit_to=False)

    # update existing exam/assignment objects for all syncable exams
    for assignment in to_update:
        syncableexam = syncableexams.get(exam_id=assignment.exam_id)
        updated_serialization = IndividualSyncableExam.serialize_exam(assignment.exam)
        if (
            syncableexam.serialized_exam != updated_serialization
            or syncableexam.collection_id != assignment.collection_id
        ):
            exam = IndividualSyncableExam.deserialize_exam(syncableexam.serialized_exam)
            exam.collection_id = (
                exam.collection_id or _get_classroom_id_from_syncable_exam(syncableexam)
            )
            exam.creator_id = user_id
            exam.save(update_dirty_bit_to=False)
            assignment.exam = exam
            assignment.collection_id = syncableexam.collection_id
            assignment.save(update_dirty_bit_to=False)

    # delete exams/assignments that no longer have a syncable exam object, or no local recipient
    stale_assignments = ExamAssignment.objects.filter(
        Q(id__in=to_delete.values("id")) | Q(collection__membership__isnull=True)
    )
    delete_stale_exam_assignments(
        stale_assignments, Exam.objects.filter(assignments__in=stale_assignments)
    )


def delete_stale_exam_assignments(assignments, exams):
    """
    Deletes the assignments, then each of the exams left with none, without syncing either deletion

    :param assignments: ExamAssignment queryset
    :param exams: Exam queryset
    """
    exam_ids = set(exams.values_list("id", flat=True))
    with DisablePostDeleteSignal():
        assignments.delete()
        unassigned_exams = Exam.objects.filter(
            id__in=exam_ids, assignments__isnull=True
        )
        removals = [
            (dataset_id, DeletedAssignment(Exam.morango_model_name, exam_id))
            for exam_id, dataset_id in unassigned_exams.values_list("id", "dataset_id")
        ]
        unassigned_exams.delete()

    # DisablePostDeleteSignal also mutes the receiver that frees a deleted exam's downloads
    for dataset_id, removal in removals:
        add_removal_requests(dataset_id, [removal])
