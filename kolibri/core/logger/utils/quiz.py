from django.db import connection
from django.db.models import Count
from django.db.models import Exists
from django.db.models import F
from django.db.models import OuterRef
from django.db.models import Q
from django.db.models import Subquery
from django.db.models import Sum

from kolibri.core.logger.evaluation import LATEST_ATTEMPT_ORDER_BY
from kolibri.core.logger.models import AttemptLog
from kolibri.core.logger.models import MasteryLog


def _item_attempts():
    return AttemptLog.objects.filter(
        masterylog=OuterRef("masterylog"), item=OuterRef("item")
    )


def _latest_by_ordered_subquery(attempts):
    return attempts.filter(
        id=Subquery(
            _item_attempts().order_by(*LATEST_ATTEMPT_ORDER_BY).values("id")[:1]
        )
    )


def _latest_by_anti_join(attempts):
    later_attempt = _item_attempts().filter(
        Q(end_timestamp__gt=OuterRef("end_timestamp"))
        | Q(end_timestamp=OuterRef("end_timestamp"), correct__gt=OuterRef("correct"))
        | Q(
            end_timestamp=OuterRef("end_timestamp"),
            correct=OuterRef("correct"),
            id__gt=OuterRef("id"),
        )
    )
    return attempts.filter(masterylog__isnull=False).filter(~Exists(later_attempt))


def _is_postgres():
    return connection.vendor == "postgresql"


def latest_item_attempts(attempts):
    # Benchmarked in PR #15969: Postgres plans NOT EXISTS as one hash
    # anti-join per try; SQLite runs it per row, where the ordered subquery
    # on the covering index is several times faster.
    if _is_postgres():
        return _latest_by_anti_join(attempts)
    return _latest_by_ordered_subquery(attempts)


def _count_answered_items(try_attempts):
    # Benchmarked in PR #15969: on Postgres a distinct count sorts by
    # collation on every try; on SQLite Count("id") over the latest attempts
    # is 1.4-1.6x slower than the distinct count.
    if _is_postgres():
        return latest_item_attempts(try_attempts).annotate(total_answered=Count("id"))
    return try_attempts.annotate(total_answered=Count("item", distinct=True))


def submitted_quiz_tries(tries):
    return tries.filter(complete=True)


def counted_quiz_tries(quiz_id, quiz_active):
    tries = MasteryLog.objects.filter(summarylog__content_id=quiz_id)
    if quiz_active:
        return submitted_quiz_tries(tries)
    return tries


def latest_practice_quiz_tries(content_id):
    completed_tries = MasteryLog.objects.filter(
        summarylog__content_id=content_id, complete=True, mastery_level__lt=0
    )
    return completed_tries.filter(
        id__in=Subquery(
            completed_tries.filter(user_id=OuterRef("user_id"))
            .order_by(F("completion_timestamp").desc(nulls_last=True))
            .values_list("id")[:1]
        )
    )


def annotate_response_summary(queryset):
    """
    Accepts a MasteryLog queryset as the only argument.
    Returns a queryset that has num_correct and num_answered
    annotations on the queryset.
    """
    try_attempts = (
        AttemptLog.objects.filter(masterylog=OuterRef("id"))
        .order_by()
        .values("masterylog")
    )
    return queryset.annotate(
        num_answered=Subquery(
            _count_answered_items(try_attempts).values("total_answered")
        ),
        num_correct=Subquery(
            latest_item_attempts(try_attempts)
            .annotate(total_correct=Sum("correct"))
            .values("total_correct")
        ),
    )
