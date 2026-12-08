import datetime
import uuid

from django.urls import reverse
from rest_framework.test import APITestCase

from kolibri.core.auth.test.helpers import provision_device
from kolibri.core.auth.test.test_api import FacilityFactory
from kolibri.core.exams.models import Exam
from kolibri.core.logger.models import AttemptLog
from kolibri.core.logger.models import ContentSessionLog
from kolibri.core.logger.models import ContentSummaryLog
from kolibri.core.logger.models import MasteryLog
from kolibri.core.logger.test.factory_logger import FacilityUserFactory
from kolibri.utils.time_utils import local_now


class AttemptLogViewSetTestCase(APITestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        cls.facility = FacilityFactory.create()
        provision_device()
        cls.admin = FacilityUserFactory.create(facility=cls.facility)
        cls.facility.add_admin(cls.admin)
        cls.user = FacilityUserFactory.create(facility=cls.facility)

        now = local_now()
        content_id = uuid.uuid4().hex
        channel_id = uuid.uuid4().hex

        cls.session_log = ContentSessionLog.objects.create(
            user=cls.user,
            content_id=content_id,
            channel_id=channel_id,
            start_timestamp=now,
            end_timestamp=now,
            kind="exercise",
        )
        cls.summary_log = ContentSummaryLog.objects.create(
            user=cls.user,
            content_id=content_id,
            channel_id=channel_id,
            start_timestamp=now,
            end_timestamp=now,
            kind="exercise",
        )
        cls.mastery_log = MasteryLog.objects.create(
            user=cls.user,
            summarylog=cls.summary_log,
            mastery_criterion={"type": "m_of_n", "m": 3, "n": 5},
            start_timestamp=now,
            end_timestamp=now,
            mastery_level=1,
        )
        cls.attempt_log = AttemptLog.objects.create(
            user=cls.user,
            masterylog=cls.mastery_log,
            sessionlog=cls.session_log,
            item="item1",
            start_timestamp=now,
            end_timestamp=now,
            correct=1.0,
            time_spent=10.0,
            answer={"response": "A"},
            interaction_history=[
                {"type": "answer", "answer": {"response": "A"}, "correct": 1.0}
            ],
        )

    def test_list_returns_empty_for_unauthenticated(self):
        response = self.client.get(
            reverse("kolibri:core:attemptlog-list"),
            data={"masterylog": self.mastery_log.id, "user": self.user.id},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 0)

    def test_list_response_fields(self):
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse("kolibri:core:attemptlog-list"),
            data={"masterylog": self.mastery_log.id, "user": self.user.id},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        attempt = response.data[0]
        self.assertEqual(
            set(attempt.keys()),
            {
                "id",
                "item",
                "start_timestamp",
                "end_timestamp",
                "completion_timestamp",
                "time_spent",
                "complete",
                "correct",
                "hinted",
                "answer",
                "simple_answer",
                "interaction_history",
                "user",
                "error",
                "masterylog",
                "sessionlog",
            },
        )

    def test_list_filter_by_masterylog(self):
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse("kolibri:core:attemptlog-list"),
            data={"masterylog": self.mastery_log.id, "user": self.user.id},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["id"], str(self.attempt_log.id))

    def test_list_filter_by_user(self):
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse("kolibri:core:attemptlog-list"),
            data={"user": self.user.id},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)

    def test_list_filter_by_item(self):
        self.client.force_login(self.admin)
        response_match = self.client.get(
            reverse("kolibri:core:attemptlog-list"),
            data={"user": self.user.id, "item": "item1"},
        )
        self.assertEqual(len(response_match.data), 1)

        response_no_match = self.client.get(
            reverse("kolibri:core:attemptlog-list"),
            data={"user": self.user.id, "item": "nonexistent"},
        )
        self.assertEqual(len(response_no_match.data), 0)

    def test_retrieve(self):
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse(
                "kolibri:core:attemptlog-detail",
                kwargs={"pk": self.attempt_log.id},
            )
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], str(self.attempt_log.id))
        self.assertEqual(response.data["item"], "item1")
        self.assertEqual(response.data["correct"], 1.0)
        self.assertEqual(response.data["user"], str(self.user.id))
        self.assertEqual(response.data["masterylog"], str(self.mastery_log.id))
        self.assertEqual(response.data["sessionlog"], str(self.session_log.id))

    def test_retrieve_not_found_for_unauthenticated(self):
        response = self.client.get(
            reverse(
                "kolibri:core:attemptlog-detail",
                kwargs={"pk": self.attempt_log.id},
            )
        )
        self.assertEqual(response.status_code, 404)


class LatestAttemptFilterTestCase(APITestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        cls.facility = FacilityFactory.create()
        provision_device()
        cls.admin = FacilityUserFactory.create(facility=cls.facility)
        cls.facility.add_admin(cls.admin)
        cls.learner = FacilityUserFactory.create(facility=cls.facility)
        cls.other_learner = FacilityUserFactory.create(facility=cls.facility)
        cls.start = local_now()
        cls.content_id = uuid.uuid4().hex

    def _create_quiz(self, active):
        quiz = Exam.objects.create(
            title="Quiz",
            creator=self.admin,
            collection=self.facility,
            question_count=1,
            active=active,
        )
        self.content_id = quiz.id
        return quiz

    def _create_try(self, minutes, complete=True, user=None, mastery_level=-1):
        user = user or self.learner
        timestamp = self.start + datetime.timedelta(minutes=minutes)
        summary_log, _ = ContentSummaryLog.objects.get_or_create(
            user=user,
            content_id=self.content_id,
            defaults={
                "channel_id": uuid.uuid4().hex,
                "start_timestamp": self.start,
                "kind": "quiz",
            },
        )
        return MasteryLog.objects.create(
            user=user,
            summarylog=summary_log,
            mastery_criterion={"type": "m_of_n", "m": 3, "n": 5},
            start_timestamp=timestamp,
            end_timestamp=timestamp,
            completion_timestamp=timestamp if complete else None,
            complete=complete,
            mastery_level=mastery_level,
        )

    def _create_attempt(self, try_log, correct, minutes, item="item1"):
        timestamp = self.start + datetime.timedelta(minutes=minutes)
        session_log, _ = ContentSessionLog.objects.get_or_create(
            user=try_log.user,
            content_id=self.content_id,
            defaults={
                "channel_id": try_log.summarylog.channel_id,
                "start_timestamp": self.start,
                "kind": "quiz",
            },
        )
        return AttemptLog.objects.create(
            user=try_log.user,
            masterylog=try_log,
            sessionlog=session_log,
            item=item,
            start_timestamp=timestamp,
            end_timestamp=timestamp,
            correct=correct,
        )

    def _latest_ids(self):
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse("kolibri:core:attemptlog-list"),
            data={"content": self.content_id, "item": "item1", "latest": True},
        )
        return sorted(log["id"] for log in response.data)

    def test_latest_without_content_is_rejected(self):
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse("kolibri:core:attemptlog-list"),
            data={"item": "item1", "latest": True},
        )
        self.assertEqual(response.status_code, 400)

    def test_returns_only_the_latest_attempt_of_a_try(self):
        try_log = self._create_try(10)
        self._create_attempt(try_log, 1, 1)
        wrong = self._create_attempt(try_log, 0, 2)
        self.assertEqual([str(wrong.id)], self._latest_ids())

    def test_right_beats_wrong_with_equal_end_timestamp(self):
        try_log = self._create_try(10)
        self._create_attempt(try_log, 0, 1)
        right = self._create_attempt(try_log, 1, 1)
        self.assertEqual([str(right.id)], self._latest_ids())

    def test_returns_one_attempt_per_learner(self):
        attempts = [
            self._create_attempt(self._create_try(10, user=user), 0, 1)
            for user in (self.learner, self.other_learner)
        ]
        self.assertEqual(sorted(str(a.id) for a in attempts), self._latest_ids())

    def test_practice_quiz_ignores_a_try_in_progress(self):
        completed = self._create_try(10)
        wrong = self._create_attempt(completed, 0, 1)
        in_progress = self._create_try(20, complete=False, mastery_level=-2)
        self._create_attempt(in_progress, 1, 21)
        self.assertEqual([str(wrong.id)], self._latest_ids())

    def test_practice_quiz_ignores_an_earlier_completed_try(self):
        earlier = self._create_try(10)
        self._create_attempt(earlier, 0, 1)
        latest = self._create_try(20, mastery_level=-2)
        self._create_attempt(latest, 1, 11, item="item2")
        self.assertEqual([], self._latest_ids())

    def test_active_quiz_lists_only_submitted_tries(self):
        self._create_quiz(active=True)
        submitted = self._create_attempt(self._create_try(10), 0, 1)
        in_progress = self._create_try(10, complete=False, user=self.other_learner)
        self._create_attempt(in_progress, 0, 1)
        self.assertEqual([str(submitted.id)], self._latest_ids())

    def test_inactive_quiz_lists_unsubmitted_tries(self):
        self._create_quiz(active=False)
        attempts = [
            self._create_attempt(
                self._create_try(10, complete=complete, user=user), 0, 1
            )
            for user, complete in ((self.learner, True), (self.other_learner, False))
        ]
        self.assertEqual(sorted(str(a.id) for a in attempts), self._latest_ids())
