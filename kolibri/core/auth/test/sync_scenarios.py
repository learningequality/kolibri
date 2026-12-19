"""
Data-building routines that the integration tests run inside a spawned server.

Each one is executed by ``KolibriServer.run_scenario``, in the server's own
process and against its own database, so models are created through the normal
ORM path that Morango's ``save()`` hooks depend on. Grouping a scenario's
creates into one function is what makes that affordable: the alternative is a
separate ``kolibri shell`` startup per model.

Anything a caller needs back is looked up afterwards through the server's db
alias, so these return nothing.
"""

from kolibri.core.exams.models import Exam
from kolibri.core.exams.models import ExamAssignment

from ..models import AdHocGroup
from ..models import Classroom
from ..models import FacilityUser
from ..models import LearnerGroup
from ..models import Membership
from ..models import Role
from ..utils.users import set_adhoc_learners
from .helpers import DUMMY_PASSWORD


def create_admin_learner_classroom(
    facility_id, admin_username, learner_username, classroom_name, group_name
):
    """
    An admin and a learner, plus a classroom and learner group the learner
    belongs to. Passwords are set as raw field values, matching what the tests
    did when each of these was its own create call.
    """
    admin = FacilityUser.objects.create(
        username=admin_username, password=DUMMY_PASSWORD, facility_id=facility_id
    )
    learner = FacilityUser.objects.create(
        username=learner_username, password=DUMMY_PASSWORD, facility_id=facility_id
    )
    classroom = Classroom.objects.create(parent_id=facility_id, name=classroom_name)
    group = LearnerGroup.objects.create(parent_id=classroom.id, name=group_name)
    Membership.objects.create(user_id=learner.id, collection_id=classroom.id)
    Membership.objects.create(user_id=learner.id, collection_id=group.id)
    Role.objects.create(collection_id=facility_id, user_id=admin.id, kind="admin")


def create_quiz_for_classroom_learners(
    facility_id, coach_username, learner_usernames, quiz_title
):
    coach = FacilityUser.objects.create(
        username=coach_username, password=DUMMY_PASSWORD, facility_id=facility_id
    )
    classroom = Classroom.objects.create(parent_id=facility_id, name=quiz_title)
    Role.objects.create(collection_id=classroom.id, user_id=coach.id, kind="coach")
    for username in learner_usernames:
        learner = FacilityUser.objects.create(
            username=username, password=DUMMY_PASSWORD, facility_id=facility_id
        )
        Membership.objects.create(user_id=learner.id, collection_id=classroom.id)
    Exam.objects.create(
        title=quiz_title,
        question_count=0,
        collection_id=classroom.id,
        creator_id=coach.id,
    )


def set_quiz_adhoc_learners(exam_id, learner_ids, assigned_by_id):
    set_adhoc_learners(
        Exam.objects.get(id=exam_id),
        list(FacilityUser.objects.filter(id__in=learner_ids)),
        ExamAssignment,
        "exam",
        FacilityUser.objects.get(id=assigned_by_id),
    )


def assign_quiz_to_random_id_adhoc_groups(exam_id, learner_ids, assigned_by_id):
    """
    Kolibri before this change creates each ad hoc group with a random id.
    """
    exam = Exam.objects.get(id=exam_id)
    for learner_id in learner_ids:
        group = AdHocGroup.objects.create(name="Ad hoc", parent_id=exam.collection_id)
        Membership.objects.create(user_id=learner_id, collection_id=group.id)
        ExamAssignment.objects.create(
            exam=exam, collection=group, assigned_by_id=assigned_by_id
        )
