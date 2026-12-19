import uuid

from django.urls import reverse
from le_utils.constants import content_kinds

from kolibri.core.auth.models import Classroom
from kolibri.core.auth.models import Facility
from kolibri.core.auth.models import FacilityUser
from kolibri.core.auth.test.helpers import clear_process_cache
from kolibri.core.auth.test.helpers import KolibriAPITestCase as APITestCase
from kolibri.core.auth.test.helpers import provision_device
from kolibri.core.content.models import AssessmentMetaData
from kolibri.core.content.models import ChannelMetadata
from kolibri.core.content.models import ContentNode
from kolibri.core.lessons.models import Lesson
from kolibri.core.lessons.models import LessonAssignment
from kolibri.core.logger.models import AttemptLog
from kolibri.core.logger.models import ContentSessionLog
from kolibri.core.logger.models import ContentSummaryLog
from kolibri.core.logger.models import MasteryLog
from kolibri.utils.time_utils import local_now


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
        AssessmentMetaData.objects.create(
            id=uuid.uuid4().hex,
            contentnode=self.exercise_node,
            assessment_item_ids=["q1", "q2", "q3"],
            number_of_assessments=3,
            mastery_model={"type": "num_correct_in_a_row_3", "m": 3, "n": 3},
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

        now = local_now()
        summary_log = ContentSummaryLog.objects.create(
            user=self.learner_user,
            content_id=self.exercise_node.content_id,
            channel_id=channel_id,
            kind=content_kinds.EXERCISE,
            progress=0.33,
            start_timestamp=now,
        )
        session_log = ContentSessionLog.objects.create(
            user=self.learner_user,
            content_id=self.exercise_node.content_id,
            channel_id=channel_id,
            kind=content_kinds.EXERCISE,
            start_timestamp=now,
        )
        mastery_log = MasteryLog.objects.create(
            user=self.learner_user,
            summarylog=summary_log,
            mastery_criterion={"type": "num_correct_in_a_row_3", "m": 3, "n": 3},
            mastery_level=1,
            start_timestamp=now,
        )
        AttemptLog.objects.create(
            user=self.learner_user,
            sessionlog=session_log,
            masterylog=mastery_log,
            item="q1",
            start_timestamp=now,
            end_timestamp=now,
            correct=1,
            complete=True,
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

        for field, value in progress_row.items():
            if field == "content_id":
                continue
            self.assertEqual(lesson_resource[field], value)

        self.assertEqual(lesson_resource["num_question_answered"], 1)
        self.assertEqual(lesson_resource["num_question_answered_correctly"], 1)
        self.assertEqual(lesson_resource["total_questions"], 3)
