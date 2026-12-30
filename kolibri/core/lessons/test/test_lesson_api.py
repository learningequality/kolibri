import uuid

from django.db import IntegrityError
from django.db.models.signals import pre_save
from django.urls import reverse
from parameterized import parameterized
from rest_framework import status

from kolibri.core import error_constants
from kolibri.core.auth.models import AdHocGroup
from kolibri.core.auth.models import Classroom
from kolibri.core.auth.models import Facility
from kolibri.core.auth.models import FacilityUser
from kolibri.core.auth.models import LearnerGroup
from kolibri.core.auth.test.helpers import AdHocLearnersAPITestMixin
from kolibri.core.auth.test.helpers import create_collections_outside_classroom
from kolibri.core.auth.test.helpers import create_superuser
from kolibri.core.auth.test.helpers import KolibriAPITestCase as APITestCase
from kolibri.core.auth.test.helpers import provision_device
from kolibri.core.content.models import ChannelMetadata
from kolibri.core.content.models import ContentNode
from kolibri.core.content.models import File
from kolibri.core.content.models import LocalFile
from kolibri.core.test.helpers import lower_sqlite_variable_limit

from .. import models

DUMMY_PASSWORD = "password"


def raise_integrity_error(sender, **kwargs):
    raise IntegrityError


class LessonAPITestCase(AdHocLearnersAPITestMixin, APITestCase):
    databases = "__all__"
    assignment_model = models.LessonAssignment
    parent_field = "lesson"
    detail_url_name = "kolibri:core:lesson-detail"

    @property
    def adhoc_item(self):
        return self.lesson

    def post_item_for_learners(self, *learners):
        response = self.client.post(
            reverse("kolibri:core:lesson-list"),
            {
                "title": "Ad hoc lesson",
                "collection": self.classroom.id,
                "learner_ids": [learner.id for learner in learners],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        return response.data["id"]

    @classmethod
    def setUpTestData(cls):
        provision_device()
        cls.facility = Facility.objects.create(name="MyFac")
        cls.admin = FacilityUser.objects.create(username="admin", facility=cls.facility)
        cls.admin.set_password(DUMMY_PASSWORD)
        cls.admin.save()
        cls.facility.add_admin(cls.admin)
        cls.classroom = Classroom.objects.create(name="Classroom", parent=cls.facility)
        cls.lesson = models.Lesson.objects.create(
            title="title",
            is_active=True,
            collection=cls.classroom,
            created_by=cls.admin,
        )
        cls.lesson2 = models.Lesson.objects.create(
            title="title2",
            is_active=True,
            collection=cls.classroom,
            created_by=cls.admin,
        )

    @parameterized.expand(
        [
            (method, individual)
            for method in ("patch", "put")
            for individual in (False, True)
        ]
    )
    def test_second_coach_preserves_creator_and_authors_new_assignments(
        self, method, individual
    ):
        coach = FacilityUser.objects.create(username="coach", facility=self.facility)
        other_coach = FacilityUser.objects.create(
            username="other_coach", facility=self.facility
        )
        for user in (coach, other_coach):
            self.classroom.add_coach(user)
        learner = FacilityUser.objects.create(
            username="learner", facility=self.facility
        )
        self.classroom.add_member(learner)
        group = LearnerGroup.objects.create(name="Group", parent=self.classroom)
        self.client.force_authenticate(coach)
        payload = {
            "title": "Coach lesson",
            "collection": self.classroom.id,
            "created_by": other_coach.id,
            "assignments": [self.classroom.id],
            "learner_ids": [learner.id] if individual else [],
        }
        response = self.client.post(
            reverse("kolibri:core:lesson-list"), payload, format="json"
        )
        self.assertEqual(response.status_code, 201, response.data)
        lesson = models.Lesson.objects.get(pk=response.data["id"])
        self.assertEqual(lesson.created_by, coach)
        self.assertNotIn("created_by", response.data)
        original_ids = list(lesson.lesson_assignments.values_list("id", flat=True))
        self.assertEqual(len(original_ids), 2 if individual else 1)
        for assignment in lesson.lesson_assignments.all():
            self.assertEqual(assignment.assigned_by, coach)

        self.client.force_authenticate(other_coach)
        payload.update(
            title="Edited lesson",
            assignments=[self.classroom.id, group.id],
            learner_ids=[learner.id],
        )
        response = getattr(self.client, method)(
            reverse("kolibri:core:lesson-detail", kwargs={"pk": lesson.id}),
            payload,
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        lesson.refresh_from_db()
        self.assertEqual(lesson.title, "Edited lesson")
        self.assertEqual(lesson.created_by, coach)
        self.assertEqual(lesson.lesson_assignments.count(), 3)
        for assignment in lesson.lesson_assignments.all():
            expected_author = coach if assignment.id in original_ids else other_coach
            self.assertEqual(assignment.assigned_by, expected_author)

    def test_anonymous_cannot_create_lesson(self):
        response = self.client.post(
            reverse("kolibri:core:lesson-list"),
            {"title": "Lesson", "collection": self.classroom.id},
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_logged_in_user_lesson_no_delete(self):
        user = FacilityUser.objects.create(username="learner", facility=self.facility)
        user.set_password("pass")
        user.save()

        self.client.login(username=user.username, password="pass")

        response = self.client.delete(
            reverse("kolibri:core:lesson-detail", kwargs={"pk": self.lesson.id})
        )
        self.assertEqual(response.status_code, 403)

    def test_logged_in_admin_lesson_delete(self):
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)

        response = self.client.delete(
            reverse("kolibri:core:lesson-detail", kwargs={"pk": self.lesson.id})
        )
        self.assertEqual(response.status_code, 204)

    def test_logged_in_admin_lesson_create(self):
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)

        response = self.client.post(
            reverse("kolibri:core:lesson-list"),
            {
                "title": "title next",
                "active": True,
                "collection": self.classroom.id,
                "assignments": [],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)

    def test_logged_in_admin_lesson_create_with_assignments(self):
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)

        response = self.client.post(
            reverse("kolibri:core:lesson-list"),
            {
                "title": "title next",
                "active": True,
                "collection": self.classroom.id,
                "assignments": [self.classroom.id],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            models.LessonAssignment.objects.get(collection=self.classroom).lesson,
            models.Lesson.objects.get(title="title next"),
        )

    def test_create_lesson_saves_repeated_group_once(self):
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)
        group = LearnerGroup.objects.create(name="Group", parent=self.classroom)

        response = self.client.post(
            reverse("kolibri:core:lesson-list"),
            {
                "title": "title next",
                "active": True,
                "collection": self.classroom.id,
                "assignments": [group.id, group.id],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        assignment = models.LessonAssignment.objects.get(lesson_id=response.data["id"])
        self.assertEqual(assignment.collection_id, group.id)

    def test_failed_lesson_create_leaves_no_lesson(self):
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)
        pre_save.connect(raise_integrity_error, sender=models.LessonAssignment)
        self.addCleanup(
            pre_save.disconnect, raise_integrity_error, sender=models.LessonAssignment
        )

        with self.assertRaises(IntegrityError):
            self.post_lesson_assigned_to(self.classroom)

        self.assertFalse(models.Lesson.objects.filter(title="title next").exists())

    def test_update_lesson_saves_repeated_group_once(self):
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)
        group = LearnerGroup.objects.create(name="Group", parent=self.classroom)

        response = self.client.patch(
            reverse("kolibri:core:lesson-detail", kwargs={"pk": self.lesson.id}),
            {"assignments": [group.id, group.id]},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        assignment = models.LessonAssignment.objects.get(lesson=self.lesson)
        self.assertEqual(assignment.collection_id, group.id)

    def login_as_classroom_coach(self):
        coach = FacilityUser.objects.create(username="coach", facility=self.facility)
        coach.set_password(DUMMY_PASSWORD)
        coach.save()
        self.classroom.add_coach(coach)
        self.client.login(username=coach.username, password=DUMMY_PASSWORD)

    def post_lesson_assigned_to(self, collection, lesson_collection=None):
        return self.client.post(
            reverse("kolibri:core:lesson-list"),
            {
                "title": "title next",
                "collection": (lesson_collection or self.classroom).id,
                "assignments": [collection.id],
            },
            format="json",
        )

    def test_classroom_coach_lesson_create_with_own_group_assignment(self):
        self.login_as_classroom_coach()
        group = LearnerGroup.objects.create(name="group", parent=self.classroom)
        response = self.post_lesson_assigned_to(group)
        self.assertEqual(response.status_code, 201)
        self.assertTrue(
            models.LessonAssignment.objects.filter(
                lesson_id=response.data["id"], collection=group
            ).exists()
        )

    def test_classroom_coach_lesson_create_with_other_classroom_assignment(self):
        self.login_as_classroom_coach()
        other_classroom = Classroom.objects.create(name="Other", parent=self.facility)
        response = self.post_lesson_assigned_to(other_classroom)
        self.assertEqual(response.status_code, 400)
        self.assertFalse(models.Lesson.objects.filter(title="title next").exists())

    def test_classroom_coach_lesson_create_with_other_classroom_group_assignment(self):
        self.login_as_classroom_coach()
        other_classroom = Classroom.objects.create(name="Other", parent=self.facility)
        group = LearnerGroup.objects.create(name="group", parent=other_classroom)
        response = self.post_lesson_assigned_to(group)
        self.assertEqual(response.status_code, 400)
        self.assertFalse(models.Lesson.objects.filter(title="title next").exists())

    def test_classroom_coach_lesson_update_with_other_classroom_assignment(self):
        self.login_as_classroom_coach()
        other_classroom = Classroom.objects.create(name="Other", parent=self.facility)
        response = self.client.patch(
            reverse("kolibri:core:lesson-detail", kwargs={"pk": self.lesson.id}),
            {"assignments": [other_classroom.id]},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(
            models.LessonAssignment.objects.filter(collection=other_classroom).exists()
        )

    def test_logged_in_admin_lesson_create_with_group_assignment(self):
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)
        group = LearnerGroup.objects.create(name="group", parent=self.classroom)
        response = self.post_lesson_assigned_to(group)
        self.assertEqual(response.status_code, 201)
        self.assertTrue(
            models.LessonAssignment.objects.filter(
                lesson_id=response.data["id"], collection=group
            ).exists()
        )

    def test_logged_in_admin_lesson_create_with_adhoc_group_assignment(self):
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)
        adhoc_group = AdHocGroup.objects.create(name="adhoc", parent=self.classroom)
        response = self.post_lesson_assigned_to(adhoc_group)
        self.assertEqual(response.status_code, 400)
        self.assertFalse(models.Lesson.objects.filter(title="title next").exists())

    def assertLessonAssignmentRefused(self, collection, lesson_collection=None):
        response = self.post_lesson_assigned_to(collection, lesson_collection)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data[0]["metadata"]["field"], "assignments")
        self.assertFalse(models.Lesson.objects.filter(title="title next").exists())

    def test_logged_in_admin_lesson_create_with_assignment_outside_classroom(self):
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)
        for name, collection in create_collections_outside_classroom(
            self.facility
        ).items():
            with self.subTest(name):
                self.assertLessonAssignmentRefused(collection)

    def test_logged_in_admin_lesson_update_with_assignment_outside_classroom(self):
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)
        for name, collection in create_collections_outside_classroom(
            self.facility
        ).items():
            with self.subTest(name):
                response = self.patch_lesson({"assignments": [collection.id]})
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.data[0]["metadata"]["field"], "assignments")
                self.assertFalse(
                    models.LessonAssignment.objects.filter(
                        lesson=self.lesson, collection=collection
                    ).exists()
                )

    def test_logged_in_admin_facility_lesson_assignments_refused(self):
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)
        for collection in (self.facility, self.classroom):
            with self.subTest(collection.name):
                self.assertLessonAssignmentRefused(collection, self.facility)

    def test_superuser_lesson_create_with_other_facility_classroom_assignment(self):
        superuser = create_superuser(self.facility)
        self.client.login(
            username=superuser.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        other_facility = Facility.objects.create(name="Other")
        other_classroom = Classroom.objects.create(name="Other", parent=other_facility)
        self.assertLessonAssignmentRefused(other_classroom)

    def test_logged_in_admin_lesson_update_no_assignments(self):
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)

        response = self.client.post(
            reverse("kolibri:core:lesson-list"),
            {
                "title": "title next",
                "active": True,
                "collection": self.classroom.id,
                "assignments": [self.classroom.id],
            },
            format="json",
        )
        lesson_id = models.Lesson.objects.get(title="title next").id
        response = self.client.put(
            reverse("kolibri:core:lesson-detail", kwargs={"pk": lesson_id}),
            {
                "title": "title next",
                "active": True,
                "collection": self.classroom.id,
                "assignments": [],
                "created_by": self.admin.id,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            models.Lesson.objects.get(title="title next").lesson_assignments.count(), 0
        )

    def test_logged_in_admin_lesson_update_different_assignments(self):
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)

        response = self.client.post(
            reverse("kolibri:core:lesson-list"),
            {
                "title": "title next",
                "active": True,
                "collection": self.classroom.id,
                "assignments": [self.classroom.id],
            },
            format="json",
        )
        lesson_id = models.Lesson.objects.get(title="title next").id
        group = LearnerGroup.objects.create(name="test", parent=self.classroom)
        response = self.client.put(
            reverse("kolibri:core:lesson-detail", kwargs={"pk": lesson_id}),
            {
                "title": "title next",
                "active": True,
                "collection": self.classroom.id,
                "assignments": [group.id],
                "created_by": self.admin.id,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            models.Lesson.objects.get(title="title next").lesson_assignments.count(), 1
        )
        self.assertEqual(
            models.Lesson.objects.get(title="title next")
            .lesson_assignments.first()
            .collection,
            group,
        )

    def test_logged_in_admin_lesson_update_additional_assignments(self):
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)

        response = self.client.post(
            reverse("kolibri:core:lesson-list"),
            {
                "title": "title next",
                "active": True,
                "collection": self.classroom.id,
                "assignments": [self.classroom.id],
            },
            format="json",
        )
        lesson_id = models.Lesson.objects.get(title="title next").id
        group = LearnerGroup.objects.create(name="test", parent=self.classroom)
        response = self.client.put(
            reverse("kolibri:core:lesson-detail", kwargs={"pk": lesson_id}),
            {
                "title": "title next",
                "active": True,
                "collection": self.classroom.id,
                "assignments": [group.id, self.classroom.id],
                "created_by": self.admin.id,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            models.Lesson.objects.get(title="title next").lesson_assignments.count(), 2
        )
        self.assertIn(
            models.Lesson.objects.get(title="title next")
            .lesson_assignments.first()
            .collection,
            [group, self.classroom],
        )
        self.assertIn(
            models.Lesson.objects.get(title="title next")
            .lesson_assignments.last()
            .collection,
            [group, self.classroom],
        )

    def test_logged_in_admin_lesson_update_learner_assignments(self):
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)

        response = self.client.post(
            reverse("kolibri:core:lesson-list"),
            {
                "title": "title next",
                "active": True,
                "collection": self.classroom.id,
                "assignments": [self.classroom.id],
            },
            format="json",
        )

        user = FacilityUser.objects.create(username="u", facility=self.facility)

        self.classroom.add_member(user)
        lesson_id = models.Lesson.objects.get(title="title next").id
        response = self.client.put(
            reverse("kolibri:core:lesson-detail", kwargs={"pk": lesson_id}),
            {
                "title": "title next",
                "active": True,
                "collection": self.classroom.id,
                "assignments": [],
                "created_by": self.admin.id,
                "learner_ids": [user.id],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            models.Lesson.objects.get(title="title next").lesson_assignments.count(), 1
        )
        adhoc_group = AdHocGroup.objects.get(parent=self.classroom)
        self.assertEqual(len(adhoc_group.get_members()), 1)
        self.assertEqual(adhoc_group.get_members()[0], user)
        self.assertEqual(
            models.LessonAssignment.objects.get(collection=adhoc_group),
            models.Lesson.objects.get(title="title next").lesson_assignments.first(),
        )

    def test_logged_in_admin_lesson_update_learner_assignments_wrong_collection(self):
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)

        response = self.client.post(
            reverse("kolibri:core:lesson-list"),
            {
                "title": "title next",
                "active": True,
                "collection": self.classroom.id,
                "assignments": [self.classroom.id],
            },
            format="json",
        )

        user = FacilityUser.objects.create(username="u", facility=self.facility)

        lesson_id = models.Lesson.objects.get(title="title next").id
        response = self.client.put(
            reverse("kolibri:core:lesson-detail", kwargs={"pk": lesson_id}),
            {
                "title": "title next",
                "active": True,
                "collection": self.classroom.id,
                "assignments": [],
                "created_by": self.admin.id,
                "learner_ids": [user.id],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        with self.assertRaises(AdHocGroup.DoesNotExist):
            AdHocGroup.objects.get(parent=self.classroom)

    def patch_lesson(self, update):
        return self.client.patch(
            reverse("kolibri:core:lesson-detail", kwargs={"pk": self.lesson.id}),
            update,
            format="json",
        )

    def test_update_naming_other_collection_rejects_learner_outside_own_collection(
        self,
    ):
        other_classroom = Classroom.objects.create(name="Other", parent=self.facility)
        outside_learner = FacilityUser.objects.create(
            username="outside", facility=self.facility
        )
        other_classroom.add_member(outside_learner)
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)
        response = self.patch_lesson(
            {"collection": other_classroom.id, "learner_ids": [outside_learner.id]}
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(AdHocGroup.objects.exists())

    def test_update_naming_other_collection_assigns_learner_in_own_collection(self):
        other_classroom = Classroom.objects.create(name="Other", parent=self.facility)
        (learner,) = self.create_classroom_learners("u")
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)
        response = self.patch_lesson(
            {"collection": other_classroom.id, "learner_ids": [learner.id]}
        )
        self.assertEqual(response.status_code, 200)
        self.assertLessonAdHocMembers(learner)
        self.lesson.refresh_from_db()
        self.assertEqual(self.lesson.collection, self.classroom)

    def test_update_naming_other_collection_rejects_title_taken_in_own_collection(
        self,
    ):
        other_classroom = Classroom.objects.create(name="Other", parent=self.facility)
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)
        response = self.patch_lesson(
            {"collection": other_classroom.id, "title": self.lesson2.title}
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data[0]["id"], error_constants.UNIQUE)
        self.lesson.refresh_from_db()
        self.assertEqual(self.lesson.title, "title")

    def assertLessonAdHocMembers(self, *learners):
        adhoc_group = AdHocGroup.objects.get(parent=self.classroom)
        self.assertEqual(
            sorted(member.id for member in adhoc_group.get_members()),
            sorted(learner.id for learner in learners),
        )
        self.assertTrue(
            models.LessonAssignment.objects.filter(
                lesson=self.lesson, collection=adhoc_group
            ).exists()
        )

    def test_update_adds_learner_to_existing_adhoc_group(self):
        learner_a, learner_b = self.create_classroom_learners("a", "b")
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)
        response = self.patch_lesson({"learner_ids": [learner_a.id]})
        self.assertEqual(response.status_code, 200)
        response = self.patch_lesson({"learner_ids": [learner_a.id, learner_b.id]})
        self.assertEqual(response.status_code, 200)
        self.assertLessonAdHocMembers(learner_a, learner_b)

    def test_update_swaps_learner_in_existing_adhoc_group(self):
        learner_a, learner_b, learner_c = self.create_classroom_learners("a", "b", "c")
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)
        response = self.patch_lesson({"learner_ids": [learner_a.id, learner_b.id]})
        self.assertEqual(response.status_code, 200)
        response = self.patch_lesson({"learner_ids": [learner_a.id, learner_c.id]})
        self.assertEqual(response.status_code, 200)
        self.assertLessonAdHocMembers(learner_a, learner_c)

    def test_failed_update_leaves_assignments_unchanged(self):
        learner_a, learner_b = self.create_classroom_learners("a", "b")
        group = LearnerGroup.objects.create(name="group", parent=self.classroom)
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)
        response = self.patch_lesson(
            {"learner_ids": [learner_a.id, learner_b.id], "assignments": [group.id]}
        )
        self.assertEqual(response.status_code, 200)

        pre_save.connect(raise_integrity_error, sender=models.Lesson)
        self.addCleanup(
            pre_save.disconnect, raise_integrity_error, sender=models.Lesson
        )
        with self.assertRaises(IntegrityError):
            self.patch_lesson({"learner_ids": [learner_a.id], "assignments": []})

        self.assertLessonAdHocMembers(learner_a, learner_b)
        self.assertTrue(
            models.LessonAssignment.objects.filter(
                lesson=self.lesson, collection=group
            ).exists()
        )

    def test_logged_in_user_lesson_no_create(self):
        user = FacilityUser.objects.create(username="learner", facility=self.facility)
        user.set_password("pass")
        user.save()

        self.client.login(username=user.username, password="pass")

        response = self.client.post(
            reverse("kolibri:core:lesson-list"),
            {
                "title": "title next",
                "active": True,
                "collection": self.classroom.id,
                "assignments": [],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_logged_in_admin_lesson_update(self):
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)

        response = self.client.put(
            reverse("kolibri:core:lesson-detail", kwargs={"pk": self.lesson.id}),
            {
                "title": "title",
                "active": True,
                "collection": self.classroom.id,
                "assignments": [],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)

    def assert_lesson_update_rejects_resources(self, resources, error_field):
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)
        response = self.client.patch(
            reverse("kolibri:core:lesson-detail", kwargs={"pk": self.lesson.id}),
            {"resources": resources},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data[0]["metadata"]["field"], error_field)
        self.lesson.refresh_from_db()
        self.assertEqual(self.lesson.resources, [])

    def test_logged_in_admin_lesson_update_with_non_list_resources(self):
        self.assert_lesson_update_rejects_resources(
            {"contentnode_id": uuid.uuid4().hex}, "resources"
        )

    def test_logged_in_admin_lesson_update_with_resource_missing_contentnode_id(self):
        self.assert_lesson_update_rejects_resources(
            [{"content_id": uuid.uuid4().hex, "channel_id": uuid.uuid4().hex}],
            "resources.contentnode_id",
        )

    def test_logged_in_user_lesson_no_update(self):
        user = FacilityUser.objects.create(username="learner", facility=self.facility)
        user.set_password("pass")
        user.save()

        self.client.login(username=user.username, password="pass")

        response = self.client.put(
            reverse("kolibri:core:lesson-detail", kwargs={"pk": self.lesson.id}),
            {
                "id": self.lesson.id,
                "title": "title",
                "active": True,
                "collection": self.classroom.id,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_cannot_create_lesson_same_title_case_insensitive(self):
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)

        response = self.client.post(
            reverse("kolibri:core:lesson-list"),
            {
                "title": "TiTlE",
                "active": True,
                "collection": self.classroom.id,
                "assignments": [self.classroom.id],
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data[0]["id"], error_constants.UNIQUE)

    def test_can_update_lesson_same_title(self):
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)

        response = self.client.patch(
            reverse("kolibri:core:lesson-detail", kwargs={"pk": self.lesson.id}),
            {
                "id": self.lesson.id,
                "title": "title",
                "active": False,
                "collection": self.classroom.id,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_can_update_lesson_multiple_same_title(self):
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)

        models.Lesson.objects.create(
            title="title",
            is_active=True,
            collection=self.classroom,
            created_by=self.admin,
        )

        response = self.client.patch(
            reverse("kolibri:core:lesson-detail", kwargs={"pk": self.lesson.id}),
            {
                "id": self.lesson.id,
                "title": "title",
                "active": False,
                "collection": self.classroom.id,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_can_update_lesson_with_null_created_by(self):
        # A lesson synced in from another dataset may have a null created_by (its
        # original cross-dataset superuser author is dropped on sync). Editing
        # such a lesson locally must not raise. Regression test for an
        # IntegrityError raised on PATCH ("Lesson.created_by may not be null").
        lesson = models.Lesson(
            title="synced lesson",
            is_active=True,
            collection=self.classroom,
            created_by=None,
        )
        lesson.save(update_dirty_bit_to=False)

        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)

        response = self.client.patch(
            reverse("kolibri:core:lesson-detail", kwargs={"pk": lesson.id}),
            {
                "id": lesson.id,
                "title": "synced lesson",
                "active": False,
                "collection": self.classroom.id,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_can_update_lesson_to_same_title_as_other_lesson(self):
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)

        models.Lesson.objects.create(
            title="titular",
            is_active=True,
            collection=self.classroom,
            created_by=self.admin,
        )

        response = self.client.patch(
            reverse("kolibri:core:lesson-detail", kwargs={"pk": self.lesson.id}),
            {
                "id": self.lesson.id,
                "title": "titular",
                "active": True,
                "collection": self.classroom.id,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data[0]["id"], error_constants.UNIQUE)

    def test_cannot_create_lesson_same_title_as_multiple_lessons(self):
        # Make a second copy of the lesson so that we now have two with the same title
        models.Lesson.objects.create(
            title="title",
            is_active=True,
            collection=self.classroom,
            created_by=self.admin,
        )
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)

        response = self.client.post(
            reverse("kolibri:core:lesson-list"),
            {
                "title": self.lesson.title,
                "active": True,
                "collection": self.classroom.id,
                "assignments": [self.classroom.id],
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data[0]["id"], error_constants.UNIQUE)

    def test_can_get_lesson_size(self):
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)

        content_root = ContentNode.objects.create(
            id="579ddae52c2349d32ca6e655840dc2c0",
            channel_id="6436067f6f8f7c2eb15a296c887c788d",
            parent_id=None,
            content_id="ae5b5a53580aace508b6545486662d93",
            title="root2",
            description="ordinary root",
            kind="topic",
            author="",
            license_name="WTFPL",
            license_description=None,
            license_owner="",
            lang_id=None,
            available=False,
            tree_id=2,
            level=0,
            lft=1,
            rght=2,
            sort_order=None,
        )
        channel = ChannelMetadata.objects.create(
            id=content_root.channel_id,
            name="testing 2",
            description="more test data",
            author="buster",
            last_updated=None,
            min_schema_version="1",
            thumbnail="",
            root_id=content_root.id,
            version=0,
        )
        video_content = ContentNode.objects.create(
            id="f0dcb2c7e365a9c480042e2af93b0411",
            channel_id=channel.id,
            parent_id=content_root.id,
            content_id="c3e0d6073a31fd8b8d138b926d7b8567",
            title="alt video",
            description="ordinary video",
            kind="video",
            author="",
            license_name="WTFPL",
            license_description=None,
            license_owner="",
            lang_id=None,
            available=False,
            tree_id=2,
            level=1,
            lft=2,
            rght=1,
            sort_order=None,
        )
        local_video = LocalFile.objects.create(
            id="c3e0d6073a31fd8b8d138b926d7b8567",
            file_size=1000,
            available=False,
            extension="mp4",
        )
        File.objects.create(
            id="c3e0d6073a31fd8b8d138b926d7b8567",
            local_file_id=local_video.id,
            preset="high_res_video",
            thumbnail=False,
            priority=None,
            contentnode_id=video_content.id,
            supplementary=False,
            lang_id=None,
        )

        self.lesson.resources.append(video_content)

        response = self.client.get(
            reverse("kolibri:core:lesson-size"),
            {
                "collection": self.classroom.id,
            },
        )

        self.assertEqual(response.status_code, 200)  # passing!

    def test_lesson_size_with_more_resources_than_variable_limit(self):
        limit = 40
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
        self.lesson.resources = [
            {
                "contentnode_id": node_id,
                "channel_id": node.channel_id,
                "content_id": node.content_id,
            }
            for node_id in [node.id, *(uuid.uuid4().hex for _ in range(limit))]
        ]
        self.lesson.save()
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)

        lower_sqlite_variable_limit(self, limit)
        response = self.client.get(
            reverse("kolibri:core:lesson-size"), {"collection": self.classroom.id}
        )

        self.assertIn({self.lesson.id: 1000}, response.data)

    def test_can_update_lesson_active(self):
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)

        response = self.client.patch(
            reverse("kolibri:core:lesson-detail", kwargs={"pk": self.lesson.id}),
            {
                "active": False,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.lesson.refresh_from_db()
        self.assertFalse(self.lesson.is_active)

    @parameterized.expand(
        [
            (method, data)
            for method in ("patch", "put")
            for data in ([1], "ab")
        ]
    )
    def test_malformed_update_body_returns_400(self, method, data):
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)

        original_title = self.lesson.title
        response = getattr(self.client, method)(
            reverse("kolibri:core:lesson-detail", kwargs={"pk": self.lesson.id}),
            data,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.lesson.refresh_from_db()
        self.assertEqual(self.lesson.title, original_title)


class LessonReadResponseTestCase(APITestCase):
    """Verify the exact read-path response shape of the Lesson API."""

    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        provision_device()
        cls.facility = Facility.objects.create(name="ReadFac")
        cls.admin = FacilityUser.objects.create(
            username="readAdmin", facility=cls.facility
        )
        cls.admin.set_password(DUMMY_PASSWORD)
        cls.admin.save()
        cls.facility.add_admin(cls.admin)
        cls.classroom = Classroom.objects.create(name="ReadRoom", parent=cls.facility)
        cls.lesson = models.Lesson.objects.create(
            title="read title",
            is_active=True,
            collection=cls.classroom,
            created_by=cls.admin,
            resources=[],
        )

    def _get_lesson(self):
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)
        response = self.client.get(
            reverse("kolibri:core:lesson-detail", kwargs={"pk": self.lesson.id})
        )
        self.assertEqual(response.status_code, 200)
        return response.data

    def test_response_has_classroom_nested_object(self):
        data = self._get_lesson()
        self.assertIn("classroom", data)
        classroom = data["classroom"]
        self.assertEqual(classroom["id"], self.classroom.id)
        self.assertEqual(classroom["name"], self.classroom.name)
        # parent is the facility id (classroom's parent)
        self.assertEqual(classroom["parent"], self.facility.id)

    def test_response_has_active_field(self):
        data = self._get_lesson()
        self.assertIn("active", data)
        self.assertTrue(data["active"])

    def test_response_has_collection_field(self):
        # Both 'collection' (raw FK) and 'classroom' (nested) appear
        data = self._get_lesson()
        self.assertIn("collection", data)
        self.assertEqual(data["collection"], self.classroom.id)

    def test_response_has_assignments_list(self):
        data = self._get_lesson()
        self.assertIn("assignments", data)
        self.assertIsInstance(data["assignments"], list)
        self.assertEqual(data["assignments"], [])

    def test_response_has_learner_ids_list(self):
        data = self._get_lesson()
        self.assertIn("learner_ids", data)
        self.assertEqual(data["learner_ids"], [])

    def test_response_has_date_created(self):
        data = self._get_lesson()
        self.assertIn("date_created", data)
        self.assertIsNotNone(data["date_created"])

    def test_response_has_resources_list(self):
        data = self._get_lesson()
        self.assertIn("resources", data)
        self.assertEqual(data["resources"], [])

    def test_assignments_excludes_adhoc_group(self):
        """Assignments list excludes the adhoc-learner-group collection."""
        learner = FacilityUser.objects.create(
            username="learner1", facility=self.facility
        )
        self.classroom.add_member(learner)
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)
        # Assign the lesson to a learner group and also directly to a learner
        group = LearnerGroup.objects.create(name="grp", parent=self.classroom)
        self.client.put(
            reverse("kolibri:core:lesson-detail", kwargs={"pk": self.lesson.id}),
            {
                "title": "read title",
                "active": True,
                "collection": self.classroom.id,
                "assignments": [group.id],
                "created_by": self.admin.id,
                "learner_ids": [learner.id],
            },
            format="json",
        )
        response = self.client.get(
            reverse("kolibri:core:lesson-detail", kwargs={"pk": self.lesson.id})
        )
        data = response.data
        # The adhoc group should NOT appear in assignments
        adhoc = AdHocGroup.objects.get(parent=self.classroom)
        self.assertNotIn(adhoc.id, data["assignments"])
        # The learner group SHOULD appear
        self.assertIn(group.id, data["assignments"])
        # learner_ids should contain the learner
        self.assertIn(learner.id, data["learner_ids"])
