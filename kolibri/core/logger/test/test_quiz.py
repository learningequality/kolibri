import datetime

from django.test import TestCase
from django.utils import timezone

from kolibri.core.logger.models import AttemptLog
from kolibri.core.logger.models import MasteryLog
from kolibri.core.logger.utils.quiz import _latest_by_anti_join
from kolibri.core.logger.utils.quiz import _latest_by_ordered_subquery
from kolibri.core.logger.utils.quiz import annotate_response_summary

from .helpers import EvaluationMixin


class AnnotateResponseSummaryQuizTryTestCase(EvaluationMixin, TestCase):
    MASTERY_LEVELS = (-1, -2)

    def setUp(self):
        self.try_items = self.items[self.content_ids[0]]

    def _create_user_try(self, end_timestamp=None, mastery_level=None):
        return self._create_try(
            0,
            True,
            end_timestamp or timezone.now(),
            mastery_level=mastery_level or self.MASTERY_LEVELS[0],
        )

    def assertSummary(self, try_log, num_correct, num_answered):
        summary = annotate_response_summary(
            MasteryLog.objects.filter(id=try_log.id)
        ).values("num_correct", "num_answered")[0]
        self.assertEqual(
            {"num_correct": num_correct, "num_answered": num_answered}, summary
        )

    def test_item_answered_wrong_then_right_counts_as_correct(self):
        try_log = self._create_user_try()
        self._create_attempt_before(try_log, self.try_items[0], 0)
        self.assertSummary(try_log, 3, 3)

    def test_item_answered_right_then_wrong_counts_as_incorrect(self):
        try_log = self._create_user_try()
        self._create_attempt_after(try_log, self.try_items[0], 0)
        self.assertSummary(try_log, 2, 3)

    def test_items_answered_right_twice_count_once(self):
        try_log = self._create_user_try()
        for item in self.try_items:
            self._create_attempt_after(try_log, item, 1)
        self.assertSummary(try_log, 3, 3)

    def test_attempts_with_equal_end_timestamp_count_once(self):
        try_log = self._create_user_try()
        first = try_log.attemptlogs.get(item=self.try_items[0])
        self._create_attempt(try_log, self.try_items[0], 1, first.end_timestamp)
        self.assertSummary(try_log, 3, 3)

    def test_correct_and_wrong_attempts_with_equal_end_timestamp_count_as_correct(
        self,
    ):
        try_log = self._create_user_try()
        first = try_log.attemptlogs.get(item=self.try_items[0])
        try_log.attemptlogs.filter(pk=first.pk).update(correct=0)
        self._create_attempt(try_log, self.try_items[0], 1, first.end_timestamp)
        self.assertSummary(try_log, 3, 3)

    def test_partially_correct_latest_attempt_adds_its_credit(self):
        try_log = self._create_user_try()
        self._create_attempt_after(try_log, self.try_items[0], 0.5)
        self.assertSummary(try_log, 2.5, 3)

    def test_partial_and_wrong_attempts_with_equal_end_timestamp_count_the_higher(
        self,
    ):
        try_log = self._create_user_try()
        latest = self._create_attempt_after(try_log, self.try_items[0], 0)
        self._create_attempt(try_log, self.try_items[0], 0.5, latest.end_timestamp)
        self.assertSummary(try_log, 2.5, 3)

    def test_all_latest_attempts_wrong_counts_zero_correct(self):
        try_log = self._create_user_try()
        for item in self.try_items:
            self._create_attempt_after(try_log, item, 0)
        self.assertSummary(try_log, 0, 3)

    def test_try_without_attempts_has_no_counts(self):
        try_log = self._create_user_try()
        try_log.attemptlogs.all().delete()
        self.assertSummary(try_log, None, None)

    def test_each_try_counts_only_its_own_attempts(self):
        previous_try = self._create_user_try(
            end_timestamp=timezone.now() - datetime.timedelta(hours=2)
        )
        self._create_attempt_after(previous_try, self.try_items[0], 0)
        current_try = self._create_user_try(mastery_level=self.MASTERY_LEVELS[1])
        self.assertSummary(previous_try, 2, 3)
        self.assertSummary(current_try, 3, 3)


class AnnotateResponseSummaryExerciseTryTestCase(
    AnnotateResponseSummaryQuizTryTestCase
):
    MASTERY_LEVELS = (1, 2)


class LatestItemAttemptFormsTestCase(EvaluationMixin, TestCase):
    def test_anti_join_and_ordered_subquery_pick_the_same_attempts(self):
        items = self.items[self.content_ids[0]]
        start = timezone.now()
        credits = (0, 0.25, 0.5, 1)
        for mastery_level in (-1, -2):
            try_log = self._create_try(0, True, start, mastery_level=mastery_level)
            for item_index, item in enumerate(items):
                for attempt_index in range(8):
                    self._create_attempt(
                        try_log,
                        item,
                        credits[(item_index + attempt_index) % len(credits)],
                        start + datetime.timedelta(minutes=attempt_index // 3),
                    )
                self._create_attempt(
                    try_log,
                    item,
                    credits[(item_index + 7) % len(credits)],
                    start + datetime.timedelta(minutes=2),
                )
        attempts = AttemptLog.objects.all()

        anti_join_ids, ordered_subquery_ids = self._latest_ids_by_form(attempts)

        self.assertEqual(anti_join_ids, ordered_subquery_ids)
        self.assertEqual(
            len(anti_join_ids),
            attempts.values("masterylog", "item").distinct().count(),
        )

    def test_neither_form_picks_attempts_without_a_try(self):
        try_log = self._create_try(0, True, timezone.now())
        attempt = self._create_attempt_after(try_log, "untried-item", 1)
        attempt.masterylog = None
        attempt.save()

        anti_join_ids, ordered_subquery_ids = self._latest_ids_by_form(
            AttemptLog.objects.all()
        )

        self.assertEqual(anti_join_ids, ordered_subquery_ids)
        self.assertNotIn(attempt.id, anti_join_ids)

    def _latest_ids_by_form(self, attempts):
        return (
            set(_latest_by_anti_join(attempts).values_list("id", flat=True)),
            set(_latest_by_ordered_subquery(attempts).values_list("id", flat=True)),
        )
