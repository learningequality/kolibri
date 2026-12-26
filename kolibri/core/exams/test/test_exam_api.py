import uuid

from django.db import IntegrityError
from django.db.models.signals import pre_save
from django.test import override_settings
from django.urls import reverse
from django.utils.timezone import now
from le_utils.constants import content_kinds
from parameterized import parameterized
from rest_framework import status

from kolibri.core import error_constants
from kolibri.core.auth.models import AdHocGroup
from kolibri.core.auth.models import Classroom
from kolibri.core.auth.models import Facility
from kolibri.core.auth.models import FacilityUser
from kolibri.core.auth.models import LearnerGroup
from kolibri.core.auth.models import Membership
from kolibri.core.auth.test.helpers import AdHocLearnersAPITestMixin
from kolibri.core.auth.test.helpers import create_collections_outside_classroom
from kolibri.core.auth.test.helpers import create_superuser
from kolibri.core.auth.test.helpers import KolibriAPITestCase as APITestCase
from kolibri.core.auth.test.helpers import provision_device
from kolibri.core.content.models import ContentNode
from kolibri.core.content.models import File
from kolibri.core.content.models import LocalFile
from kolibri.core.exams.constants import MAX_QUESTIONS_PER_QUIZ_SECTION
from kolibri.core.logger.models import ContentSummaryLog
from kolibri.core.logger.models import MasteryLog
from kolibri.core.test.helpers import lower_sqlite_variable_limit

from .. import models

DUMMY_PASSWORD = "password"
VARIABLE_LIMIT = 40


def raise_integrity_error(sender, **kwargs):
    raise IntegrityError


class BaseExamTest:
    databases = "__all__"

    @property
    def draft(self):
        return self.class_object == models.DraftExam

    def assertExamExists(self, **params):
        self.assertTrue(self.class_object.objects.filter(**params).exists())

    def assertExamNotExist(self, **params):
        self.assertFalse(self.class_object.objects.filter(**params).exists())

    def assertAssignmentCollections(self, exam_id, *collections):
        assignments = models.Exam.objects.get(id=exam_id).assignments.all()
        self.assertEqual(assignments.count(), len(collections))
        for assignment, collection in zip(
            sorted(assignments, key=lambda x: x.collection.id),
            sorted(collections, key=lambda x: x.id),
        ):
            self.assertEqual(assignment.collection, collection)

    def assertLearnerAssignments(self, exam_id, *learners):
        adhoc_group = AdHocGroup.objects.get(parent=self.classroom)
        self.assertEqual(len(adhoc_group.get_members()), len(learners))
        for member, learner in zip(
            sorted(adhoc_group.get_members(), key=lambda x: x.id),
            sorted(learners, key=lambda x: x.id),
        ):
            self.assertEqual(member, learner)
        self.assertEqual(
            models.ExamAssignment.objects.get(collection=adhoc_group).exam,
            models.Exam.objects.get(id=exam_id),
        )

    @classmethod
    def setUpTestData(cls):
        provision_device()
        cls.facility = Facility.objects.create(name="MyFac")
        cls.admin = FacilityUser.objects.create(username="admin", facility=cls.facility)
        cls.admin.set_password(DUMMY_PASSWORD)
        cls.admin.save()
        cls.facility.add_admin(cls.admin)
        cls.classroom = Classroom.objects.create(name="Classroom", parent=cls.facility)
        kwargs = {
            "title": "title",
            "collection": cls.classroom,
            "creator": cls.admin,
            "question_sources": [
                {
                    "section_title": "Test Section Title",
                    "description": "Test descripton for Section",
                    "questions": [
                        {
                            "exercise_id": uuid.uuid4().hex,
                            "question_id": uuid.uuid4().hex,
                            "title": "Test question Title",
                            "counter_in_exercise": 0,
                        }
                    ],
                    "learners_see_fixed_order": False,
                    "instant_report_visibility": True,
                }
            ],
        }
        if cls.class_object == models.Exam:
            kwargs["active"] = True
        cls.exam = cls.class_object.objects.create(**kwargs)

    def make_basic_exam(self):
        sections = self.make_basic_sections(1)
        return {
            "title": "Exam",
            "draft": self.draft,
            "collection": self.classroom.id,
            "learners_see_fixed_order": False,
            "instant_report_visibility": True,
            "question_sources": sections,
            "assignments": [],
        }

    def make_basic_sections(self, no_of_sec):
        sections = []
        questions = self.make_basic_questions(3)
        for _i in range(1, no_of_sec + 1):
            section = {
                "section_title": "Test Section Title",
                "description": "Test descripton for Section",
                "questions": questions,
                "learners_see_fixed_order": False,
            }
            sections.append(section)
        return sections

    def make_basic_questions(self, no_of_ques):
        questions = []

        for i in range(1, no_of_ques + 1):
            question = {
                "exercise_id": uuid.uuid4().hex,
                "question_id": uuid.uuid4().hex,
                "title": f"Test question Title {i}",
                "counter_in_exercise": 0,
            }
            questions.append(question)

        return questions

    def post_new_exam(self, exam):
        return self.client.post(reverse("kolibri:core:exam-list"), exam, format="json")

    def patch_updated_exam(self, exam_id, update):
        return self.client.patch(
            reverse("kolibri:core:exam-detail", kwargs={"pk": exam_id}),
            update,
            format="json",
        )

    def login_as_admin(self):
        return self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)

    def login_as_learner(self):
        user = FacilityUser.objects.create(username="learner", facility=self.facility)
        user.set_password("pass")
        user.save()
        return self.client.login(username="learner", password="pass")

    def create_user(self, username, facility=None):
        user = FacilityUser.objects.create(
            username=username, facility=facility or self.facility
        )
        user.set_password(DUMMY_PASSWORD)
        user.save()
        return user

    def login_as(self, user):
        self.assertTrue(
            self.client.login(
                username=user.username, password=DUMMY_PASSWORD, facility=user.facility
            )
        )

    def create_classroom_learner(self, username="classroom_learner"):
        learner = self.create_user(username)
        self.classroom.add_member(learner)
        return learner

    def create_classroom_coach(self):
        coach = self.create_user("classroom_coach")
        self.classroom.add_coach(coach)
        return coach

    def get_exam_detail(self, exam_id):
        return self.client.get(
            reverse("kolibri:core:exam-detail", kwargs={"pk": exam_id})
        )

    def test_logged_in_user_exam_no_delete(self):
        self.login_as_learner()
        response = self.client.delete(
            reverse("kolibri:core:exam-detail", kwargs={"pk": self.exam.id})
        )
        self.assertEqual(response.status_code, 403)

    def test_logged_in_admin_exam_delete(self):
        self.login_as_admin()
        response = self.client.delete(
            reverse("kolibri:core:exam-detail", kwargs={"pk": self.exam.id})
        )
        self.assertEqual(response.status_code, 204)

    def test_logged_in_admin_exam_create(self):
        self.login_as_admin()
        exam = self.make_basic_exam()
        response = self.post_new_exam(exam)
        self.assertEqual(response.status_code, 201)
        exam_id = response.data["id"]
        self.assertExamExists(id=exam_id, date_created__isnull=False)

    def test_logged_in_admin_exam_create_with_assignments(self):
        self.login_as_admin()
        exam = self.make_basic_exam()
        exam["assignments"] = [self.classroom.id]
        response = self.post_new_exam(exam)
        exam_id = response.data["id"]
        self.assertEqual(response.status_code, 201)
        self.assertAssignmentCollections(exam_id, self.classroom)

    def test_logged_in_admin_exam_create_with_learner_assignments(self):
        self.login_as_admin()
        exam = self.make_basic_exam()
        user = FacilityUser.objects.create(username="u", facility=self.facility)

        self.classroom.add_member(user)
        exam["learner_ids"] = [user.id]
        response = self.post_new_exam(exam)
        exam_id = response.data["id"]
        self.assertEqual(response.status_code, 201)
        self.assertLearnerAssignments(exam_id, user)

    def test_logged_in_admin_exam_create_with_learner_assignments_for_wrong_collection(
        self,
    ):
        self.login_as_admin()
        exam = self.make_basic_exam()
        user = FacilityUser.objects.create(username="u", facility=self.facility)

        exam["learner_ids"] = [user.id]
        response = self.post_new_exam(exam)
        self.assertEqual(response.status_code, 400)
        with self.assertRaises(AdHocGroup.DoesNotExist):
            AdHocGroup.objects.get(parent=self.classroom)

    def test_logged_in_admin_exam_update_no_assignments(self):
        self.login_as_admin()
        exam = self.make_basic_exam()
        exam["assignments"] = [self.classroom.id]
        post_response = self.post_new_exam(exam)
        exam_id = post_response.data["id"]
        exam["assignments"] = []
        patch_response = self.patch_updated_exam(
            exam_id, {"assignments": exam["assignments"]}
        )
        self.assertEqual(patch_response.status_code, 200)
        self.assertAssignmentCollections(exam_id)

    def test_logged_in_admin_exam_update_different_assignments(self):
        self.login_as_admin()
        exam = self.make_basic_exam()
        exam["assignments"] = [self.classroom.id]
        post_response = self.post_new_exam(exam)
        exam_id = post_response.data["id"]
        group = LearnerGroup.objects.create(name="test", parent=self.classroom)
        exam["assignments"] = [group.id]
        patch_response = self.patch_updated_exam(
            exam_id, {"assignments": exam["assignments"]}
        )
        self.assertEqual(patch_response.status_code, 200)
        self.assertAssignmentCollections(exam_id, group)

    def test_logged_in_admin_exam_update_additional_assignments(self):
        self.login_as_admin()
        exam = self.make_basic_exam()
        exam["assignments"] = [self.classroom.id]
        post_response = self.post_new_exam(exam)
        exam_id = post_response.data["id"]
        group = LearnerGroup.objects.create(name="test", parent=self.classroom)
        exam["assignments"].append(group.id)
        patch_response = self.patch_updated_exam(
            exam_id, {"assignments": exam["assignments"]}
        )
        self.assertEqual(patch_response.status_code, 200)
        self.assertAssignmentCollections(exam_id, group, self.classroom)

    def assertNotAssigned(self, exam_id, collection):
        if self.draft:
            assigned = models.DraftExam.objects.get(id=exam_id).assignments
        else:
            assigned = models.ExamAssignment.objects.filter(
                exam_id=exam_id
            ).values_list("collection_id", flat=True)
        self.assertNotIn(collection.id, assigned)

    def test_classroom_coach_exam_create_with_own_group_assignment(self):
        self.login_as(self.create_classroom_coach())
        group = LearnerGroup.objects.create(name="group", parent=self.classroom)
        exam = self.make_basic_exam()
        exam["assignments"] = [group.id]
        response = self.post_new_exam(exam)
        self.assertEqual(response.status_code, 201)
        self.assertAssignmentCollections(response.data["id"], group)

    def test_classroom_coach_exam_create_with_other_classroom_assignment(self):
        self.login_as(self.create_classroom_coach())
        other_classroom = Classroom.objects.create(name="Other", parent=self.facility)
        exam = self.make_basic_exam()
        exam["assignments"] = [other_classroom.id]
        response = self.post_new_exam(exam)
        self.assertEqual(response.status_code, 400)
        self.assertExamNotExist(title=exam["title"])

    def test_classroom_coach_exam_create_with_other_classroom_group_assignment(self):
        self.login_as(self.create_classroom_coach())
        other_classroom = Classroom.objects.create(name="Other", parent=self.facility)
        group = LearnerGroup.objects.create(name="group", parent=other_classroom)
        exam = self.make_basic_exam()
        exam["assignments"] = [group.id]
        response = self.post_new_exam(exam)
        self.assertEqual(response.status_code, 400)
        self.assertExamNotExist(title=exam["title"])

    def test_classroom_coach_exam_update_with_other_classroom_assignment(self):
        self.login_as(self.create_classroom_coach())
        other_classroom = Classroom.objects.create(name="Other", parent=self.facility)
        response = self.patch_updated_exam(
            self.exam.id, {"assignments": [other_classroom.id]}
        )
        self.assertEqual(response.status_code, 400)
        self.assertNotAssigned(self.exam.id, other_classroom)

    def assertNoLearnerAssignments(self, exam_id):
        self.assertFalse(AdHocGroup.objects.filter(parent=self.classroom).exists())
        if self.draft:
            self.assertEqual(models.DraftExam.objects.get(id=exam_id).learner_ids, [])

    def test_update_naming_other_collection_rejects_learner_outside_own_collection(
        self,
    ):
        other_classroom = Classroom.objects.create(name="Other", parent=self.facility)
        outside_learner = self.create_user("outside_learner")
        other_classroom.add_member(outside_learner)
        self.login_as_admin()
        response = self.patch_updated_exam(
            self.exam.id,
            {"collection": other_classroom.id, "learner_ids": [outside_learner.id]},
        )
        self.assertEqual(response.status_code, 400)
        self.assertNoLearnerAssignments(self.exam.id)

    def test_update_naming_other_collection_assigns_learner_in_own_collection(self):
        other_classroom = Classroom.objects.create(name="Other", parent=self.facility)
        learner = self.create_classroom_learner()
        self.login_as_admin()
        response = self.patch_updated_exam(
            self.exam.id,
            {"collection": other_classroom.id, "learner_ids": [learner.id]},
        )
        self.assertEqual(response.status_code, 200)
        self.assertLearnerAssignments(self.exam.id, learner)
        self.assertExamExists(id=self.exam.id, collection=self.classroom)

    def test_update_naming_other_collection_rejects_title_taken_in_own_collection(
        self,
    ):
        other_classroom = Classroom.objects.create(name="Other", parent=self.facility)
        self.login_as_admin()
        taken_title = self.post_new_exam(self.make_basic_exam()).data["title"]
        response = self.patch_updated_exam(
            self.exam.id, {"collection": other_classroom.id, "title": taken_title}
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data[0]["id"], error_constants.UNIQUE)
        self.assertExamExists(id=self.exam.id, title=self.exam.title)

    def test_logged_in_admin_exam_create_with_adhoc_group_assignment(self):
        self.login_as_admin()
        adhoc_group = AdHocGroup.objects.create(name="adhoc", parent=self.classroom)
        exam = self.make_basic_exam()
        exam["assignments"] = [adhoc_group.id]
        response = self.post_new_exam(exam)
        self.assertEqual(response.status_code, 400)
        self.assertExamNotExist(title=exam["title"])

    def assertExamAssignmentRefused(self, collection, exam_collection=None):
        exam = self.make_basic_exam()
        exam["collection"] = (exam_collection or self.classroom).id
        exam["assignments"] = [collection.id]
        response = self.post_new_exam(exam)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data[0]["metadata"]["field"], "assignments")
        self.assertExamNotExist(title=exam["title"])

    def test_logged_in_admin_exam_create_with_assignment_outside_classroom(self):
        self.login_as_admin()
        for name, collection in create_collections_outside_classroom(
            self.facility
        ).items():
            with self.subTest(name):
                self.assertExamAssignmentRefused(collection)

    def test_logged_in_admin_facility_exam_assignments_refused(self):
        self.login_as_admin()
        for collection in (self.facility, self.classroom):
            with self.subTest(collection.name):
                self.assertExamAssignmentRefused(collection, self.facility)

    def test_logged_in_admin_exam_update_with_assignment_outside_classroom(self):
        self.login_as_admin()
        for name, collection in create_collections_outside_classroom(
            self.facility
        ).items():
            with self.subTest(name):
                response = self.patch_updated_exam(
                    self.exam.id, {"assignments": [collection.id]}
                )
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.data[0]["metadata"]["field"], "assignments")
                self.assertNotAssigned(self.exam.id, collection)

    def test_superuser_exam_create_with_other_facility_classroom_assignment(self):
        self.login_as(create_superuser(self.facility))
        other_facility = Facility.objects.create(name="Other")
        other_classroom = Classroom.objects.create(name="Other", parent=other_facility)
        self.assertExamAssignmentRefused(other_classroom)

    def test_logged_in_user_exam_no_create(self):
        self.login_as_learner()
        response = self.post_new_exam(self.make_basic_exam())
        self.assertEqual(response.status_code, 403)

    def test_logged_in_admin_exam_update(self):
        self.login_as_admin()
        response = self.patch_updated_exam(self.exam.id, {"title": "updated title"})
        self.assertEqual(response.status_code, 200)
        self.assertExamExists(id=self.exam.id, title="updated title")

    def test_logged_in_user_exam_no_update(self):
        self.login_as_learner()
        response = self.patch_updated_exam(self.exam.id, {"title": "updated title"})
        self.assertEqual(response.status_code, 403)
        self.assertExamExists(id=self.exam.id, title="title")

    def test_cannot_create_exam_same_title_case_insensitive(self):
        self.login_as_admin()
        exam = self.make_basic_exam()
        self.post_new_exam(exam)
        exam["title"] = "EXAM"
        response = self.post_new_exam(exam)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data[0]["id"], error_constants.UNIQUE)

    def test_exam_with_no_counter_in_exercise_fails(self):
        self.login_as_admin()
        exam = self.make_basic_exam()
        title = "invalid_question_sources"
        exam["title"] = title
        exam["question_sources"][0]["questions"].append(
            {
                "exercise_id": uuid.uuid4().hex,
                "question_id": uuid.uuid4().hex,
                "title": "Title",
                # missing 'counter_in_exercise'
            }
        )
        response = self.post_new_exam(exam)
        self.assertEqual(response.status_code, 400)
        self.assertExamNotExist(title=title)

    def test_exam_with_invalid_exercise_id(self):
        self.login_as_admin()
        exam = self.make_basic_exam()
        exam["question_sources"][0]["questions"].append(
            {
                "exercise_id": "e1",
                "question_id": uuid.uuid4().hex,
                "title": "Title",
                "counter_in_exercise": 1,
            }
        )
        response = self.post_new_exam(exam)
        self.assertEqual(response.status_code, 400)

    def test_exam_with_no_exercise_id(self):
        self.login_as_admin()
        exam = self.make_basic_exam()
        exam["question_sources"][0]["questions"].append(
            {
                "question_id": uuid.uuid4().hex,
                "title": "Title",
                "counter_in_exercise": 1,
            }
        )
        response = self.post_new_exam(exam)
        self.assertEqual(response.status_code, 400)

    def _post_exam_with_question_id(self, question_id):
        exam = self.make_basic_exam()
        exam["title"] = f"Exam {uuid.uuid4().hex}"
        exam["question_sources"][0]["questions"].append(
            {
                "exercise_id": uuid.uuid4().hex,
                "question_id": question_id,
                "title": "Title",
                "counter_in_exercise": 1,
            }
        )
        return self.post_new_exam(exam)

    def test_exam_with_invalid_question_id(self):
        self.login_as_admin()
        for question_id in ("1q", "item k3j9x0ab", "item!", "", "q" * 201):
            with self.subTest(question_id=question_id):
                response = self._post_exam_with_question_id(question_id)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(
                    response.data[0]["metadata"]["field"],
                    "question_sources.questions.question_id",
                )

    def test_exam_with_qti_question_ids_succeeds(self):
        self.login_as_admin()
        for question_id in (
            # Studio's QTI id for a converted assessment item (hex_to_qti_id)
            "KQabcyK22Tx-8YmTmTKtGAA",
            "Kiqr_v4mwSSKrndkc0pgXpw",
            # An item authored in Studio's QTI editor (generateRandomSlug("item"))
            "item_k3j9x0ab",
            "0" + uuid.uuid4().hex[1:],
        ):
            with self.subTest(question_id=question_id):
                response = self._post_exam_with_question_id(question_id)
                self.assertEqual(response.status_code, 201)

    def test_exam_with_no_question_id_fails(self):
        self.login_as_admin()
        exam = self.make_basic_exam()
        exam["question_sources"][0]["questions"].append(
            {
                "exercise_id": uuid.uuid4().hex,
                "title": "Title",
                "counter_in_exercise": 1,
            }
        )
        response = self.post_new_exam(exam)
        self.assertEqual(response.status_code, 400)

    def test_exam_with_valid_question_sources_succeeds(self):
        self.login_as_admin()
        exam = self.make_basic_exam()
        exam["question_sources"][0]["questions"].append(
            {
                "exercise_id": uuid.uuid4().hex,
                "question_id": uuid.uuid4().hex,
                "title": "Title",
                "counter_in_exercise": 1,
            }
        )
        response = self.post_new_exam(exam)
        self.assertEqual(response.status_code, 201)

    def test_can_get_quiz_size(self):
        self.login_as_admin()
        response = self.client.get(
            reverse("kolibri:core:exam-size"),
            {
                "class_id": self.classroom.id,
            },
        )
        self.assertEqual(response.status_code, 200)

    def test_quiz_size_with_more_exercises_than_variable_limit(self):
        node = ContentNode.objects.create(
            id=uuid.uuid4().hex,
            channel_id=uuid.uuid4().hex,
            content_id=uuid.uuid4().hex,
            title="node",
            available=True,
        )
        local_file = LocalFile.objects.create(
            id=uuid.uuid4().hex, file_size=1000, extension="mp4", available=True
        )
        File.objects.create(
            id=uuid.uuid4().hex, local_file=local_file, contentnode=node
        )
        questions = self.make_basic_questions(VARIABLE_LIMIT + 1)
        questions[0]["exercise_id"] = node.id
        self.exam.question_sources[0]["questions"] = questions
        self.exam.save()
        self.login_as_admin()

        lower_sqlite_variable_limit(self, VARIABLE_LIMIT)
        response = self.client.get(
            reverse("kolibri:core:exam-size"), {"collection": self.classroom.id}
        )

        self.assertEqual(response.data, [{self.exam.id: 1000}])

    def test_quiz_section_with_no_question_succeds(self):
        self.login_as_admin()
        exam = self.make_basic_exam()
        title = "invalid_question_sources"
        exam["title"] = title
        exam["question_sources"].append(
            {
                "section_title": "Test Section Title",
                "description": "Test descripton for Section",
                "learners_see_fixed_order": False,
            }
        )
        response = self.post_new_exam(exam)
        self.assertEqual(response.status_code, 201)
        self.assertExamExists(title=title)

    def test_get_on_older_versions_of_exam_model(self):
        self.login_as_admin()
        self.exam.question_sources.append(
            {
                "exercise_id": uuid.uuid4().hex,
                "question_id": uuid.uuid4().hex,
                "title": "Title",
                "counter_in_exercise": 0,
            }
        )

        self.exam.save()

        response = self.client.get(
            reverse("kolibri:core:exam-detail", kwargs={"pk": self.exam.id}),
        )

        self.assertEqual(response.status_code, 200)

    def test_retrieve_exam(self):
        self.login_as_admin()
        response = self.client.get(
            reverse("kolibri:core:exam-detail", kwargs={"pk": self.exam.id}),
        )

        self.assertEqual(response.status_code, 200)
        for field in [
            "id",
            "title",
            "draft",
            "active",
            "archive",
            "question_sources",
            "seed",
            "collection",
            "question_count",
            "data_model_version",
            "learners_see_fixed_order",
            "instant_report_visibility",
            "date_created",
        ]:
            self.assertIn(field, response.data)

        self.assertNotIn("creator", response.data)

    def test_anonymous_user_retrieve_exam_not_found(self):
        response = self.get_exam_detail(self.exam.id)
        self.assertEqual(response.status_code, 404)

    def test_unassigned_classroom_learner_retrieve_exam_not_found(self):
        self.login_as(self.create_classroom_learner())
        response = self.get_exam_detail(self.exam.id)
        self.assertEqual(response.status_code, 404)

    def test_other_facility_learner_retrieve_exam_not_found(self):
        other_facility = Facility.objects.create(name="OtherFac")
        other_classroom = Classroom.objects.create(
            name="OtherClassroom", parent=other_facility
        )
        learner = self.create_user("other_learner", facility=other_facility)
        other_classroom.add_member(learner)
        self.login_as(learner)
        response = self.get_exam_detail(self.exam.id)
        self.assertEqual(response.status_code, 404)

    def test_other_facility_admin_retrieve_exam_not_found(self):
        other_facility = Facility.objects.create(name="OtherFac")
        other_admin = self.create_user("other_admin", facility=other_facility)
        other_facility.add_admin(other_admin)
        self.login_as(other_admin)
        response = self.get_exam_detail(self.exam.id)
        self.assertEqual(response.status_code, 404)

    def test_classroom_coach_can_retrieve_exam(self):
        self.login_as(self.create_classroom_coach())
        response = self.get_exam_detail(self.exam.id)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], self.exam.id)

    def test_classroom_coach_can_create_exam(self):
        coach = self.create_classroom_coach()
        self.login_as(coach)
        payload = self.make_basic_exam()
        payload["creator"] = self.admin.id
        response = self.post_new_exam(payload)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["title"], "Exam")
        self.assertExamExists(id=response.data["id"])
        self.assertEqual(
            self.class_object.objects.get(pk=response.data["id"]).creator, coach
        )
        self.assertNotIn("creator", response.data)

    @parameterized.expand([("patch",), ("put",)])
    def test_classroom_coach_can_update_exam(self, method):
        creator = self.create_classroom_coach()
        self.exam.creator = creator
        self.exam.save()
        other_coach = self.create_user("other_coach")
        self.classroom.add_coach(other_coach)
        self.login_as(other_coach)
        response = getattr(self.client, method)(
            reverse("kolibri:core:exam-detail", kwargs={"pk": self.exam.id}),
            {
                "title": "coach title",
                "collection": self.classroom.id,
                "assignments": [],
                "draft": self.draft,
                "creator": other_coach.id,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["title"], "coach title")
        self.assertExamExists(id=self.exam.id, title="coach title")
        self.exam.refresh_from_db()
        self.assertEqual(self.exam.creator, creator)

    def test_anonymous_cannot_create_exam(self):
        response = self.post_new_exam(self.make_basic_exam())
        self.assertEqual(response.status_code, 403)

    def test_post_exam_v2_model_fails(self):
        self.login_as_admin()
        basic_exam = {
            "title": "Exam",
            "question_count": 1,
            "active": True,
            "collection": self.classroom.id,
            "learners_see_fixed_order": False,
            "instant_report_visibility": True,
            "question_sources": [],
            "assignments": [],
            "date_activated": None,
            "date_archived": None,
            "creator": self.admin.id,
        }
        basic_exam["question_sources"] = [
            {
                "exercise_id": uuid.uuid4().hex,
                "question_id": uuid.uuid4().hex,
                "title": "Title",
                "counter_in_exercise": 0,
            }
        ]

        response = self.post_new_exam(basic_exam)
        self.assertEqual(response.status_code, 400)

    def test_exam_model_get_questions_v3(self):
        self.login_as_admin()
        exam = self.make_basic_exam()
        response = self.post_new_exam(exam)
        exam_id = response.data["id"]
        self.assertEqual(response.status_code, 201)
        exam_model_instance = self.class_object.objects.get(id=exam_id)
        self.assertEqual(len(exam_model_instance.get_questions()), 3)

    def test_exam_model_get_questions_v2_v1(self):
        self.login_as_admin()
        self.exam.data_model_version = 2
        self.exam.question_sources = [
            {
                "exercise_id": uuid.uuid4().hex,
                "question_id": uuid.uuid4().hex,
                "title": "Title",
                "counter_in_exercise": 0,
            }
        ]

        self.exam.save()
        self.assertEqual(len(self.exam.get_questions()), 1)

    def test_exam_question_count_calculation(self):
        self.login_as_admin()
        exam = self.make_basic_exam()
        question_count = sum(
            len(source["questions"]) for source in exam["question_sources"]
        )
        response = self.post_new_exam(exam)
        exam_id = response.data["id"]
        self.assertEqual(response.status_code, 201)
        exam_model_instance = self.class_object.objects.get(id=exam_id)
        self.assertEqual(exam_model_instance.question_count, question_count)

    def test_exam_question_max_length(self):
        self.login_as_admin()
        exam = self.make_basic_exam()
        questions = self.make_basic_questions(MAX_QUESTIONS_PER_QUIZ_SECTION + 1)
        exam["question_sources"][0]["questions"] = questions
        response = self.post_new_exam(exam)
        self.assertEqual(response.status_code, 400)

    def test_admin_can_update_learner_sees_fixed_order(self):
        self.login_as_admin()
        response = self.patch_updated_exam(
            self.exam.id, {"learners_see_fixed_order": True}
        )
        self.assertEqual(response.status_code, 200)
        self.assertExamExists(id=self.exam.id, learners_see_fixed_order=True)

    def test_admin_can_update_instant_report_visibility(self):
        self.login_as_admin()
        response = self.patch_updated_exam(
            self.exam.id, {"instant_report_visibility": False}
        )
        self.assertEqual(response.status_code, 200)
        self.assertExamExists(id=self.exam.id, instant_report_visibility=False)


class ExamAPITestCase(AdHocLearnersAPITestMixin, BaseExamTest, APITestCase):
    class_object = models.Exam
    assignment_model = models.ExamAssignment
    parent_field = "exam"
    detail_url_name = "kolibri:core:exam-detail"

    @property
    def adhoc_item(self):
        return self.exam

    def test_retrieve_out_of_range_id_returns_404(self):
        self.login_as_admin()
        response = self.get_exam_detail("99999999999999999999")
        self.assertEqual(response.status_code, 404)

    def test_update_out_of_range_id_returns_404(self):
        self.login_as_admin()
        response = self.patch_updated_exam("99999999999999999999", {})
        self.assertEqual(response.status_code, 404)

    def test_destroy_out_of_range_id_returns_404(self):
        self.login_as_admin()
        response = self.client.delete(
            reverse(
                "kolibri:core:exam-detail",
                kwargs={"pk": "99999999999999999999"},
            )
        )
        self.assertEqual(response.status_code, 404)

    @parameterized.expand(
        [
            (method, individual)
            for method in ("patch", "put")
            for individual in (False, True)
        ]
    )
    def test_second_coach_authors_new_assignments(self, method, individual):
        coach = self.create_classroom_coach()
        other_coach = self.create_user("other_coach")
        self.classroom.add_coach(other_coach)
        learner = self.create_classroom_learner()
        group = LearnerGroup.objects.create(name="Group", parent=self.classroom)
        self.login_as(coach)
        payload = self.make_basic_exam()
        payload.update(
            assignments=[self.classroom.id],
            learner_ids=[learner.id] if individual else [],
        )
        response = self.post_new_exam(payload)
        self.assertEqual(response.status_code, 201, response.data)
        exam = models.Exam.objects.get(pk=response.data["id"])
        original_ids = list(exam.assignments.values_list("id", flat=True))
        self.assertEqual(len(original_ids), 2 if individual else 1)
        for assignment in exam.assignments.all():
            self.assertEqual(assignment.assigned_by, coach)

        self.login_as(other_coach)
        payload.pop("question_sources")
        payload.update(
            assignments=[self.classroom.id, group.id], learner_ids=[learner.id]
        )
        response = getattr(self.client, method)(
            reverse("kolibri:core:exam-detail", kwargs={"pk": exam.id}),
            payload,
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        exam.refresh_from_db()
        self.assertEqual(exam.creator, coach)
        self.assertEqual(exam.assignments.count(), 3)
        for assignment in exam.assignments.all():
            expected_author = coach if assignment.id in original_ids else other_coach
            self.assertEqual(assignment.assigned_by, expected_author)

    @override_settings(DEBUG=True)
    def test_retrieve_serializes_section_missing_optional_fields(self):
        # DEBUG-only output-shape validator regression. section_title, description
        # and questions are required=False on QuizSectionSerializer, so DRF omits
        # them (SkipField) when a stored section lacks them, leaving only the
        # defaulted learners_see_fixed_order. Synced/legacy facility data holds
        # such sections, and the derived engine raised OutputValidationError on
        # them until required_fields was narrowed to required=True fields. Written
        # via update() to bypass Exam.save(), which strips questionless sections;
        # the bare section is first because the nested validator inspects the
        # first element.
        exercise_id = uuid.uuid4().hex
        question_id = uuid.uuid4().hex
        full_section = {
            "section_title": "Full Section",
            "description": "Every field present",
            "learners_see_fixed_order": True,
            "questions": [
                {
                    "exercise_id": exercise_id,
                    "question_id": question_id,
                    "title": "Q1",
                    "counter_in_exercise": 0,
                }
            ],
        }
        exam = models.Exam.objects.create(
            title="optional-section-fields",
            collection=self.classroom,
            creator=self.admin,
            active=True,
            question_sources=[full_section],
        )
        models.Exam.objects.filter(pk=exam.id).update(
            question_sources=[{"learners_see_fixed_order": False}, full_section]
        )

        self.login_as_admin()
        response = self.client.get(
            reverse("kolibri:core:exam-detail", kwargs={"pk": exam.id}),
        )

        self.assertEqual(response.status_code, 200)
        sections = response.data["question_sources"]
        # Absent optionals are omitted, not null-filled.
        self.assertEqual(sections[0], {"learners_see_fixed_order": False})
        # A fully populated section round-trips its exact content.
        self.assertEqual(sections[1], full_section)

    def _assert_legacy_question_sources_round_trip(
        self, data_model_version, question_sources
    ):
        # Quizzes created before V3 keep their original question_sources shape,
        # which the frontend converts on read, so the API must return it as stored.
        # Written via update() to bypass Exam.save(), which assumes V3 sections.
        exam = models.Exam.objects.create(
            title=f"legacy-v{data_model_version}",
            collection=self.classroom,
            creator=self.admin,
            active=True,
            question_sources=[],
        )
        models.Exam.objects.filter(pk=exam.id).update(
            data_model_version=data_model_version,
            question_sources=question_sources,
        )

        self.login_as_admin()
        response = self.client.get(
            reverse("kolibri:core:exam-detail", kwargs={"pk": exam.id}),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["data_model_version"], data_model_version)
        self.assertEqual(response.data["question_sources"], question_sources)

    @override_settings(DEBUG=True)
    def test_retrieve_returns_v0_question_sources_as_stored(self):
        self._assert_legacy_question_sources_round_trip(
            0,
            [
                {
                    "exercise_id": uuid.uuid4().hex,
                    "number_of_questions": 3,
                    "title": "Exercise",
                }
            ],
        )

    @override_settings(DEBUG=True)
    def test_retrieve_returns_v1_question_sources_as_stored(self):
        self._assert_legacy_question_sources_round_trip(
            1,
            [
                {
                    "exercise_id": uuid.uuid4().hex,
                    "question_id": uuid.uuid4().hex,
                    "title": "Exercise",
                }
            ],
        )

    @override_settings(DEBUG=True)
    def test_retrieve_returns_v2_question_sources_as_stored(self):
        self._assert_legacy_question_sources_round_trip(
            2,
            [
                {
                    "exercise_id": uuid.uuid4().hex,
                    "question_id": uuid.uuid4().hex,
                    "title": "Exercise",
                    "counter_in_exercise": 1,
                }
            ],
        )

    def test_complete_mastery_logs_when_exam_is_closed(self):
        self.login_as_admin()
        group = LearnerGroup.objects.create(name="test", parent=self.classroom)

        MASTERY_LOGS = 0
        for i in range(10):
            user = FacilityUser.objects.create(username=f"u{i}", facility=self.facility)

            self.classroom.add_member(user)

            # Add the user to the learner group
            group.add_learner(user)

            # Half of the students will _start_ the exam, half won't. So we will have
            # 5 MasteryLogs for this exam.
            if i <= 5:
                summarylog = ContentSummaryLog.objects.create(
                    user=user,
                    start_timestamp=now(),
                    end_timestamp=now(),
                    completion_timestamp=now(),
                    content_id=self.exam.id,
                    kind=content_kinds.QUIZ,
                )
                MasteryLog.objects.create(
                    mastery_criterion={"type": "quiz", "coach_assigned": True},
                    summarylog=summarylog,
                    start_timestamp=summarylog.start_timestamp,
                    user=user,
                    mastery_level=-1,
                )
                MASTERY_LOGS = MASTERY_LOGS + 1

        open_mastery_logs = MasteryLog.objects.filter(
            summarylog__content_id=self.exam.id, complete=False
        )
        # Make sure that the open exams in the DB match that which we counted above.
        self.assertEqual(MASTERY_LOGS, len(open_mastery_logs))

        # Finally - make the request.
        self.patch_updated_exam(self.exam.id, {"archive": True})
        mastery_logs = MasteryLog.objects.filter(summarylog__content_id=self.exam.id)
        closed_mastery_logs = MasteryLog.objects.filter(
            summarylog__content_id=self.exam.id, complete=True
        )
        # No new MasteryLogs made - but all that were made previously are complete.
        self.assertEqual(len(closed_mastery_logs), len(mastery_logs))
        self.assertEqual(MASTERY_LOGS, len(closed_mastery_logs))

    def test_logged_in_admin_exam_update_active(self):
        self.login_as_admin()
        response = self.patch_updated_exam(self.exam.id, {"active": True})
        self.assertEqual(response.status_code, 200)
        self.assertExamExists(id=self.exam.id, active=True)

    def test_logged_in_admin_exam_update_archive(self):
        self.login_as_admin()
        response = self.patch_updated_exam(self.exam.id, {"archive": True})
        self.assertEqual(response.status_code, 200)
        self.assertExamExists(id=self.exam.id, archive=True)

    def test_logged_in_admin_exam_update_cannot_undraft(self):
        self.login_as_admin()
        response = self.patch_updated_exam(self.exam.id, {"draft": True})
        self.assertEqual(response.status_code, 400)
        # Check that the exam is still not a draft
        self.assertExamExists(id=self.exam.id)

    def test_logged_in_admin_exam_update_cannot_update_question_sources(self):
        self.login_as_admin()
        previous_sections = self.exam.question_sources
        sections = self.make_basic_sections(2)
        response = self.patch_updated_exam(self.exam.id, {"question_sources": sections})
        self.assertEqual(response.status_code, 400)
        self.exam.refresh_from_db()
        self.assertEqual(self.exam.question_sources, previous_sections)

    def test_logged_in_admin_exam_can_create_and_publish_remove_empty_sections(self):
        self.login_as_admin()
        exam = self.make_basic_exam()
        exam["draft"] = False
        exam["question_sources"].append(
            {
                "section_title": "Test Section Title",
                "description": "Test descripton for Section",
                "questions": [],
                "learners_see_fixed_order": False,
            }
        )
        response = self.post_new_exam(exam)
        self.assertEqual(response.status_code, 201)
        exam_id = response.data["id"]
        exam = models.Exam.objects.get(id=exam_id)
        self.assertEqual(len(exam.question_sources), 1)

    def test_logged_in_admin_exam_cant_create_and_publish_empty_quiz(self):
        self.login_as_admin()
        exam = self.make_basic_exam()
        exam["draft"] = False
        exam["question_sources"] = []
        response = self.post_new_exam(exam)
        self.assertEqual(response.status_code, 400)

    def test_logged_in_admin_exam_cant_create_and_publish_empty_sections(self):
        self.login_as_admin()
        exam = self.make_basic_exam()
        exam["draft"] = False
        exam["question_sources"] = [
            {
                "section_title": "Test Section Title",
                "description": "Test descripton for Section",
                "questions": [],
                "learners_see_fixed_order": False,
            },
            {
                "section_title": "Test Section Title",
                "description": "Test descripton for Section",
                "questions": [],
                "learners_see_fixed_order": False,
            },
        ]
        response = self.post_new_exam(exam)
        self.assertEqual(response.status_code, 400)

    def test_non_draft_exam_section_missing_questions_fails(self):
        self.login_as_admin()
        exam = self.make_basic_exam()
        exam["draft"] = False
        del exam["question_sources"][0]["questions"]
        response = self.post_new_exam(exam)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data[0]["metadata"]["message"],
            "Cannot create an Exam without any questions",
        )

    def test_non_draft_exam_leading_section_missing_questions_succeeds(self):
        self.login_as_admin()
        exam = self.make_basic_exam()
        exam["draft"] = False
        exam["question_sources"].insert(
            0,
            {
                "section_title": "Test Section Title",
                "description": "Test descripton for Section",
                "learners_see_fixed_order": False,
            },
        )
        response = self.post_new_exam(exam)
        self.assertEqual(response.status_code, 201)

    def test_instant_report_visibility_null_returns_true(self):
        """A NULL instant_report_visibility in the DB should come back as True."""
        self.login_as_admin()
        # Force a NULL value directly (bypassing the API which doesn't allow null)
        models.Exam.objects.filter(id=self.exam.id).update(
            instant_report_visibility=None
        )
        response = self.client.get(
            reverse("kolibri:core:exam-detail", kwargs={"pk": self.exam.id}),
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["instant_report_visibility"])

    def test_assigned_learner_can_retrieve_active_exam(self):
        learner = self.create_classroom_learner()
        models.ExamAssignment.objects.create(
            exam=self.exam, collection=self.classroom, assigned_by=self.admin
        )
        self.login_as(learner)
        response = self.get_exam_detail(self.exam.id)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], self.exam.id)

    def test_assigned_learner_retrieve_inactive_unstarted_exam_not_found(self):
        learner = self.create_classroom_learner()
        models.ExamAssignment.objects.create(
            exam=self.exam, collection=self.classroom, assigned_by=self.admin
        )
        models.Exam.objects.filter(id=self.exam.id).update(active=False)
        self.login_as(learner)
        response = self.get_exam_detail(self.exam.id)
        self.assertEqual(response.status_code, 404)

    def test_failed_exam_create_leaves_no_exam(self):
        self.login_as_admin()
        pre_save.connect(raise_integrity_error, sender=models.ExamAssignment)
        self.addCleanup(
            pre_save.disconnect, raise_integrity_error, sender=models.ExamAssignment
        )
        exam = self.make_basic_exam()
        exam["assignments"] = [self.classroom.id]

        with self.assertRaises(IntegrityError):
            self.post_new_exam(exam)

        self.assertExamNotExist(title=exam["title"])

    def test_create_exam_saves_repeated_group_once(self):
        self.login_as_admin()
        group = LearnerGroup.objects.create(name="Group", parent=self.classroom)
        exam = self.make_basic_exam()
        exam["assignments"] = [group.id, group.id]

        response = self.post_new_exam(exam)

        self.assertEqual(response.status_code, 201)
        self.assertAssignmentCollections(response.data["id"], group)

    def test_update_exam_saves_repeated_group_once(self):
        self.login_as_admin()
        group = LearnerGroup.objects.create(name="Group", parent=self.classroom)

        response = self.patch_updated_exam(
            self.exam.id, {"assignments": [group.id, group.id]}
        )

        self.assertEqual(response.status_code, 200)
        self.assertAssignmentCollections(self.exam.id, group)

    def post_exam_for_learners(self, *learners):
        exam = self.make_basic_exam()
        exam["learner_ids"] = [learner.id for learner in learners]
        response = self.post_new_exam(exam)
        self.assertEqual(response.status_code, 201)
        return response.data["id"]

    post_item_for_learners = post_exam_for_learners

    def test_update_adds_learner_to_existing_adhoc_group(self):
        learner_a = self.create_classroom_learner("a")
        learner_b = self.create_classroom_learner("b")
        self.login_as_admin()
        exam_id = self.post_exam_for_learners(learner_a)
        response = self.patch_updated_exam(
            exam_id, {"learner_ids": [learner_a.id, learner_b.id]}
        )
        self.assertEqual(response.status_code, 200)
        self.assertLearnerAssignments(exam_id, learner_a, learner_b)
        adhoc_group = AdHocGroup.objects.get(parent=self.classroom)
        expected = Membership(user=learner_b, collection=adhoc_group)
        expected.pre_save()
        self.assertTrue(
            Membership.objects.filter(
                id=expected.calculate_uuid(), user=learner_b
            ).exists()
        )

    def test_update_swaps_learner_in_existing_adhoc_group(self):
        learner_a = self.create_classroom_learner("a")
        learner_b = self.create_classroom_learner("b")
        learner_c = self.create_classroom_learner("c")
        self.login_as_admin()
        exam_id = self.post_exam_for_learners(learner_a, learner_b)
        response = self.patch_updated_exam(
            exam_id, {"learner_ids": [learner_a.id, learner_c.id]}
        )
        self.assertEqual(response.status_code, 200)
        self.assertLearnerAssignments(exam_id, learner_a, learner_c)

    def test_create_with_repeated_learner_assigns_learner_once(self):
        learner_a = self.create_classroom_learner("a")
        self.login_as_admin()
        exam_id = self.post_exam_for_learners(learner_a, learner_a)
        self.assertLearnerAssignments(exam_id, learner_a)

    def test_update_with_repeated_new_learner_assigns_learner_once(self):
        learner_a = self.create_classroom_learner("a")
        learner_b = self.create_classroom_learner("b")
        self.login_as_admin()
        exam_id = self.post_exam_for_learners(learner_a)
        response = self.patch_updated_exam(
            exam_id, {"learner_ids": [learner_a.id, learner_b.id, learner_b.id]}
        )
        self.assertEqual(response.status_code, 200)
        self.assertLearnerAssignments(exam_id, learner_a, learner_b)


class ExamDraftAPITestCase(BaseExamTest, APITestCase):
    class_object = models.DraftExam

    def assertAssignmentCollections(self, exam_id, *collections):
        assignments = models.DraftExam.objects.get(id=exam_id).assignments
        self.assertEqual(len(assignments), len(collections))
        for assignment, collection in zip(
            sorted(assignments), sorted(collections, key=lambda x: x.id)
        ):
            self.assertEqual(assignment, collection.id)

    def assertLearnerAssignments(self, exam_id, *learners):
        learner_ids = models.DraftExam.objects.get(id=exam_id).learner_ids
        self.assertEqual(len(learner_ids), len(learners))
        for learner_id, learner in zip(
            sorted(learner_ids), sorted(learners, key=lambda x: x.id)
        ):
            self.assertEqual(learner_id, learner.id)

    def test_assigned_learner_retrieve_draft_not_found(self):
        learner = self.create_classroom_learner()
        models.DraftExam.objects.filter(id=self.exam.id).update(
            assignments=[self.classroom.id], learner_ids=[learner.id]
        )
        self.login_as(learner)
        response = self.get_exam_detail(self.exam.id)
        self.assertEqual(response.status_code, 404)

    @parameterized.expand([("patch",), ("put",)])
    def test_classroom_coach_can_publish_draft(self, method):
        creator = self.create_classroom_coach()
        learner = self.create_classroom_learner()
        self.exam.creator = creator
        self.exam.assignments = [self.classroom.id]
        self.exam.learner_ids = [learner.id]
        self.exam.save()
        other_coach = self.create_user("publishing_coach")
        self.classroom.add_coach(other_coach)
        self.login_as(other_coach)
        payload = {"draft": False, "creator": other_coach.id}
        if method == "put":
            payload.update(
                title=self.exam.title,
                collection=self.classroom.id,
                assignments=[self.classroom.id],
            )
        response = getattr(self.client, method)(
            reverse("kolibri:core:exam-detail", kwargs={"pk": self.exam.id}),
            payload,
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["draft"])
        self.assertExamNotExist(id=self.exam.id)
        self.assertTrue(models.Exam.objects.filter(id=response.data["id"]).exists())
        exam = models.Exam.objects.get(pk=response.data["id"])
        self.assertEqual(exam.creator, creator)
        self.assertEqual(exam.assignments.count(), 2)
        for assignment in exam.assignments.all():
            self.assertEqual(assignment.assigned_by, other_coach)

    def test_classroom_coach_publish_draft_drops_stored_other_classroom_assignment(
        self,
    ):
        other_classroom = Classroom.objects.create(name="Other", parent=self.facility)
        self.exam.assignments = [self.classroom.id, other_classroom.id]
        self.exam.save()
        self.login_as(self.create_classroom_coach())
        response = self.patch_updated_exam(self.exam.id, {"draft": False})
        self.assertEqual(response.status_code, 200)
        super().assertAssignmentCollections(response.data["id"], self.classroom)

    def test_logged_in_admin_publish_draft_drops_stored_assignments_outside_classroom(
        self,
    ):
        outside = create_collections_outside_classroom(self.facility)
        self.exam.assignments = [self.classroom.id] + [c.id for c in outside.values()]
        self.exam.save()
        self.login_as_admin()
        response = self.patch_updated_exam(self.exam.id, {"draft": False})
        self.assertEqual(response.status_code, 200)
        super().assertAssignmentCollections(response.data["id"], self.classroom)

    def test_logged_in_admin_publish_facility_draft_drops_stored_assignments(self):
        self.exam.collection = self.facility
        self.exam.assignments = [self.facility.id, self.classroom.id]
        self.exam.save()
        self.login_as_admin()
        response = self.patch_updated_exam(self.exam.id, {"draft": False})
        self.assertEqual(response.status_code, 200)
        super().assertAssignmentCollections(response.data["id"])

    def test_publish_draft_drops_stored_adhoc_group_assignment(self):
        adhoc_group = AdHocGroup.objects.create(name="adhoc", parent=self.classroom)
        self.exam.assignments = [self.classroom.id, adhoc_group.id]
        self.exam.save()
        self.login_as_admin()
        response = self.patch_updated_exam(self.exam.id, {"draft": False})
        self.assertEqual(response.status_code, 200)
        super().assertAssignmentCollections(response.data["id"], self.classroom)

    def test_logged_in_admin_exam_update_can_publish(self):
        self.login_as_admin()
        response = self.patch_updated_exam(self.exam.id, {"draft": False})
        self.assertEqual(response.status_code, 200)
        # Check that the draft exam no longer exists
        self.assertExamNotExist(id=self.exam.id)
        # Check that the exam exists
        self.assertTrue(models.Exam.objects.filter(title=self.exam.title).exists())

    def test_logged_in_admin_exam_update_can_publish_assignments(self):
        self.login_as_admin()
        response = self.patch_updated_exam(
            self.exam.id, {"draft": False, "assignments": [self.classroom.id]}
        )
        self.assertEqual(response.status_code, 200)
        # Check that the draft exam no longer exists
        self.assertExamNotExist(id=self.exam.id)
        # Check that the exam exists
        try:
            exam = models.Exam.objects.get(title=self.exam.title)
        except models.Exam.DoesNotExist:
            self.fail("Exam not created")
        super().assertAssignmentCollections(exam.id, self.classroom)

    def test_logged_in_admin_exam_update_can_publish_existing_assignments(self):
        self.login_as_admin()
        self.exam.assignments = [self.classroom.id]
        self.exam.save()
        response = self.patch_updated_exam(self.exam.id, {"draft": False})
        self.assertEqual(response.status_code, 200)
        # Check that the draft exam no longer exists
        self.assertExamNotExist(id=self.exam.id)
        # Check that the exam exists
        try:
            exam = models.Exam.objects.get(title=self.exam.title)
        except models.Exam.DoesNotExist:
            self.fail("Exam not created")
        super().assertAssignmentCollections(exam.id, self.classroom)

    def test_logged_in_admin_exam_update_can_publish_learner_ids(self):
        self.login_as_admin()
        user = FacilityUser.objects.create(username="u", facility=self.facility)

        self.classroom.add_member(user)
        response = self.patch_updated_exam(
            self.exam.id, {"draft": False, "learner_ids": [user.id]}
        )
        self.assertEqual(response.status_code, 200)
        # Check that the draft exam no longer exists
        self.assertExamNotExist(id=self.exam.id)
        # Check that the exam exists
        try:
            exam = models.Exam.objects.get(title=self.exam.title)
        except models.Exam.DoesNotExist:
            self.fail("Exam not created")
        super().assertLearnerAssignments(exam.id, user)

    def test_logged_in_admin_exam_update_can_publish_existing_learner_ids(self):
        self.login_as_admin()
        user = FacilityUser.objects.create(username="u", facility=self.facility)

        self.classroom.add_member(user)
        self.exam.learner_ids = [user.id]
        self.exam.save()
        response = self.patch_updated_exam(self.exam.id, {"draft": False})
        self.assertEqual(response.status_code, 200)
        # Check that the draft exam no longer exists
        self.assertExamNotExist(id=self.exam.id)
        # Check that the exam exists
        try:
            exam = models.Exam.objects.get(title=self.exam.title)
        except models.Exam.DoesNotExist:
            self.fail("Exam not created")
        super().assertLearnerAssignments(exam.id, user)

    def test_logged_in_admin_exam_update_question_sources_with_qti_question_id(self):
        self.login_as_admin()
        sections = self.make_basic_sections(1)
        sections[0]["questions"][0]["question_id"] = "KQabcyK22Tx-8YmTmTKtGAA"
        response = self.patch_updated_exam(self.exam.id, {"question_sources": sections})
        self.assertEqual(response.status_code, 200)
        self.exam.refresh_from_db()
        self.assertEqual(
            self.exam.question_sources[0]["questions"][0]["question_id"],
            "KQabcyK22Tx-8YmTmTKtGAA",
        )

    def test_publish_draft_drops_stored_learner_no_longer_in_class(self):
        member = self.create_classroom_learner()
        departed = self.create_user("departed")
        self.classroom.add_member(departed)
        self.exam.learner_ids = [member.id, departed.id]
        self.exam.save()
        self.classroom.remove_member(departed)
        self.login_as_admin()
        response = self.patch_updated_exam(self.exam.id, {"draft": False})
        self.assertEqual(response.status_code, 200)
        super().assertLearnerAssignments(response.data["id"], member)

    def test_publish_draft_storing_more_learners_than_variable_limit(self):
        # Django's bulk_create fills statements of 999 variables on SQLite.
        member = self.create_classroom_learner()
        self.exam.learner_ids = [
            member.id,
            *(uuid.uuid4().hex for _ in range(VARIABLE_LIMIT)),
        ]
        self.exam.save()
        self.login_as_admin()

        lower_sqlite_variable_limit(self, VARIABLE_LIMIT)
        response = self.patch_updated_exam(self.exam.id, {"draft": False})

        self.assertEqual(response.status_code, 200)
        super().assertLearnerAssignments(response.data["id"], member)

    def test_list_drafts_storing_more_learners_than_variable_limit(self):
        learner_ids = [
            self.create_classroom_learner(f"l{i}").id for i in range(VARIABLE_LIMIT + 1)
        ]
        self.exam.learner_ids = learner_ids
        self.exam.save()
        self.login_as_admin()

        lower_sqlite_variable_limit(self, VARIABLE_LIMIT)
        response = self.client.get(reverse("kolibri:core:exam-list"))

        self.assertEqual([item["learner_ids"] for item in response.data], [learner_ids])

    def test_list_drafts_in_more_classes_than_variable_limit(self):
        learner = self.create_classroom_learner()
        self.exam.learner_ids = [learner.id]
        self.exam.save()
        for i in range(VARIABLE_LIMIT):
            models.DraftExam.objects.create(
                title=f"draft{i}",
                collection=Classroom.objects.create(
                    name=f"class{i}", parent=self.facility
                ),
                creator=self.admin,
            )
        self.login_as_admin()

        lower_sqlite_variable_limit(self, VARIABLE_LIMIT)
        response = self.client.get(reverse("kolibri:core:exam-list"))

        self.assertEqual(len(response.data), VARIABLE_LIMIT + 1)
        learner_ids_by_draft = {
            item["id"]: item["learner_ids"] for item in response.data
        }
        self.assertEqual(learner_ids_by_draft[self.exam.id], [learner.id])

    def test_retrieve_draft_lists_only_stored_learners_in_class(self):
        member = self.create_classroom_learner()
        departed = self.create_user("departed")
        deleted = self.create_user("deleted")
        self.classroom.add_member(departed)
        self.classroom.add_member(deleted)
        models.DraftExam.objects.filter(id=self.exam.id).update(
            learner_ids=[member.id, departed.id, deleted.id]
        )
        self.classroom.remove_member(departed)
        FacilityUser.objects.filter(id=deleted.id).update(date_deleted=now())
        self.login_as_admin()
        response = self.get_exam_detail(self.exam.id)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["learner_ids"], [member.id])

    def test_list_drafts_lists_stored_learners_only_on_their_class_draft(self):
        learner = self.create_classroom_learner()
        other_classroom = Classroom.objects.create(name="Other", parent=self.facility)
        other_draft = models.DraftExam.objects.create(
            title="other",
            collection=other_classroom,
            creator=self.admin,
            learner_ids=[learner.id],
        )
        models.DraftExam.objects.filter(id=self.exam.id).update(
            learner_ids=[learner.id]
        )
        self.login_as_admin()
        response = self.client.get(reverse("kolibri:core:exam-list"))
        self.assertEqual(response.status_code, 200)
        learner_ids_by_draft = {
            item["id"]: item["learner_ids"] for item in response.data
        }
        self.assertEqual(learner_ids_by_draft[self.exam.id], [learner.id])
        self.assertEqual(learner_ids_by_draft[other_draft.id], [])

    def test_logged_in_admin_exam_cant_update_active(self):
        self.login_as_admin()
        response = self.patch_updated_exam(self.exam.id, {"active": True})
        self.assertEqual(response.status_code, 400)

    def test_logged_in_admin_exam_cant_update_archive(self):
        self.login_as_admin()
        response = self.patch_updated_exam(self.exam.id, {"archive": True})
        self.assertEqual(response.status_code, 400)

    def test_logged_in_admin_exam_can_update_active_if_publishing(self):
        self.login_as_admin()
        response = self.patch_updated_exam(
            self.exam.id, {"draft": False, "active": True}
        )
        self.assertEqual(response.status_code, 200)
        try:
            models.Exam.objects.get(title=self.exam.title, active=True)
        except models.Exam.DoesNotExist:
            self.fail("Exam not created")

    def test_logged_in_admin_exam_can_update_archive_if_publishing(self):
        self.login_as_admin()
        response = self.patch_updated_exam(
            self.exam.id, {"draft": False, "archive": True}
        )
        self.assertEqual(response.status_code, 200)
        try:
            models.Exam.objects.get(title=self.exam.title, archive=True)
        except models.Exam.DoesNotExist:
            self.fail("Exam not created")

    def test_logged_in_admin_exam_cant_create_active(self):
        self.login_as_admin()
        exam = self.make_basic_exam()
        exam["active"] = True
        response = self.post_new_exam(exam)
        self.assertEqual(response.status_code, 400)

    def test_logged_in_admin_exam_can_create_active_false(self):
        self.login_as_admin()
        exam = self.make_basic_exam()
        exam["active"] = False
        response = self.post_new_exam(exam)
        self.assertEqual(response.status_code, 201)

    def test_logged_in_admin_exam_cant_create_archive(self):
        self.login_as_admin()
        exam = self.make_basic_exam()
        exam["archive"] = True
        response = self.post_new_exam(exam)
        self.assertEqual(response.status_code, 400)

    def test_logged_in_admin_exam_can_create_archive_false(self):
        self.login_as_admin()
        exam = self.make_basic_exam()
        exam["archive"] = False
        response = self.post_new_exam(exam)
        self.assertEqual(response.status_code, 201)

    def test_logged_in_admin_exam_can_update_and_publish_remove_empty_sections(self):
        self.login_as_admin()
        self.exam.question_sources = [
            *self.make_basic_sections(1),
            {
                "section_title": "Test Section Title",
                "description": "Test descripton for Section",
                "questions": [],
                "learners_see_fixed_order": False,
            },
        ]
        self.exam.save()
        response = self.patch_updated_exam(self.exam.id, {"draft": False})
        self.assertEqual(response.status_code, 200)
        exam_id = response.data["id"]
        exam = models.Exam.objects.get(id=exam_id)
        self.assertEqual(len(exam.question_sources), 1)

    def test_logged_in_admin_exam_cant_update_and_publish_empty_quiz(self):
        self.login_as_admin()
        self.exam.question_sources = [
            {
                "section_title": "Test Section Title",
                "description": "Test descripton for Section",
                "questions": [],
                "learners_see_fixed_order": False,
            }
        ]
        self.exam.save()
        response = self.patch_updated_exam(self.exam.id, {"draft": False})
        self.assertEqual(response.status_code, 400)
