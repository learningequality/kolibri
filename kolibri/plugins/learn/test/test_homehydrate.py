import uuid

from django.urls import reverse
from le_utils.constants import content_kinds

from kolibri.core.auth.models import Classroom
from kolibri.core.auth.models import Facility
from kolibri.core.auth.models import FacilityUser
from kolibri.core.auth.test.helpers import clear_process_cache
from kolibri.core.auth.test.helpers import KolibriAPITestCase as APITestCase
from kolibri.core.auth.test.helpers import provision_device
from kolibri.core.content.models import ChannelMetadata
from kolibri.core.content.models import ContentNode
from kolibri.core.lessons.models import Lesson
from kolibri.core.lessons.models import LessonAssignment
from kolibri.core.logger.models import ContentSummaryLog
from kolibri.core.logger.models import MasteryLog


class HomeHydrateLessonProgressTestCase(APITestCase):
    databases = "__all__"

    def setUp(self):
        clear_process_cache()
        provision_device()
        self.facility = Facility.objects.create(name="My Facility")
        self.learner_user = FacilityUser.objects.create(
            username="learner", facility=self.facility
        )
        self.learner_user.set_password("password")
        self.learner_user.save()
        self.classroom = Classroom.objects.create(
            name="Own Classroom", parent=self.facility
        )
        self.classroom.add_member(self.learner_user)

        channel_id = uuid.uuid4().hex
        content_id = uuid.uuid4().hex
        node_id = uuid.uuid4().hex
        ChannelMetadata.objects.create(
            id=channel_id,
            name="Test Channel",
            min_schema_version="1",
            root_id=node_id,
        )
        self.exercise_node = ContentNode.objects.create(
            id=node_id,
            title="Practice Quiz",
            content_id=content_id,
            channel_id=channel_id,
            kind=content_kinds.EXERCISE,
            available=True,
        )

        self.lesson = Lesson.objects.create(
            title="Lesson",
            collection=self.classroom,
            created_by=self.learner_user,
            is_active=True,
            resources=[
                {
                    "contentnode_id": self.exercise_node.id,
                    "content_id": self.exercise_node.content_id,
                    "channel_id": channel_id,
                }
            ],
        )
        LessonAssignment.objects.create(
            lesson=self.lesson,
            assigned_by=self.learner_user,
            collection=self.classroom,
        )

        summary_log = ContentSummaryLog.objects.create(
            user=self.learner_user,
            content_id=self.exercise_node.content_id,
            channel_id=channel_id,
            kind=content_kinds.EXERCISE,
            progress=0.33,
        )
        MasteryLog.objects.create(
            user=self.learner_user,
            summarylog=summary_log,
            mastery_criterion={"type": "num_correct_in_a_row_3", "m": 3, "n": 3},
            mastery_level=1,
            totalattempts=1,
            correctattempts=1,
        )

    def test_homehydrate_lesson_resource_matches_contentnodeprogress(self):
        self.client.login(username="learner", password="password")

        hydrate_response = self.client.get(
            reverse("kolibri:kolibri.plugins.learn:homehydrate")
        )
        self.assertEqual(hydrate_response.status_code, 200)

        progress_response = self.client.get(
            reverse("kolibri:core:contentnodeprogress-list"),
            {"ids": self.exercise_node.id},
        )
        self.assertEqual(progress_response.status_code, 200)

        lesson_resource = hydrate_response.data["classrooms"][0]["lessons"][0][
            "resources"
        ][0]
        progress_row = progress_response.data[0]

        for field in (
            "progress",
            "num_question_answered",
            "num_question_answered_correctly",
            "total_questions",
        ):
            self.assertEqual(lesson_resource[field], progress_row[field])
