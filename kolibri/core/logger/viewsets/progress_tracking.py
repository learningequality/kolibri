import hashlib
import logging
from datetime import timedelta
from functools import wraps
from itertools import groupby
from math import ceil
from random import randint

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError
from django.db import transaction
from django.db.models import Case
from django.db.models import IntegerField
from django.db.models import Q
from django.db.models import Sum
from django.db.models import Value
from django.db.models import When
from django.db.models.functions import Coalesce
from django.http import Http404
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from le_utils.constants import content_kinds
from le_utils.constants import exercises
from rest_framework import serializers
from rest_framework import viewsets
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.serializers import Serializer

from kolibri.core.auth.models import dataset_cache
from kolibri.core.courses.models import CourseSession
from kolibri.core.courses.models import UnitTestAssignment
from kolibri.core.exams.models import Exam
from kolibri.core.lessons.models import Lesson
from kolibri.core.logger.constants import interaction_types
from kolibri.core.logger.constants.exercise_attempts import MAPPING
from kolibri.core.logger.utils.pre_post_test import get_synthetic_content_id
from kolibri.core.notifications.api import create_summarylog
from kolibri.core.notifications.api import finish_lesson_resource
from kolibri.core.notifications.api import parse_attemptslog
from kolibri.core.notifications.api import parse_summarylog
from kolibri.core.notifications.api import quiz_answered_notification
from kolibri.core.notifications.api import quiz_completed_notification
from kolibri.core.notifications.api import quiz_started_notification
from kolibri.core.notifications.api import start_lesson_resource
from kolibri.core.notifications.tasks import wrap_to_save_queue
from kolibri.utils.time_utils import local_now

from ..models import AttemptLog
from ..models import ContentSessionLog
from ..models import ContentSummaryLog
from ..models import MasteryLog

logger = logging.getLogger(__name__)


class HexStringUUIDField(serializers.UUIDField):
    def __init__(self, **kwargs):
        self.uuid_format = "hex"
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        return super().to_internal_value(data).hex


class MasteryModelSerializer(serializers.Serializer):
    type = serializers.ChoiceField(
        choices=[
            choice
            for choice in exercises.MASTERY_MODELS
            if choice[0] != exercises.PRE_POST_TEST
        ]
    )
    m = serializers.IntegerField(required=False)
    n = serializers.IntegerField(required=False)


class StartSessionSerializer(serializers.Serializer):
    lesson_id = HexStringUUIDField(required=False)
    node_id = HexStringUUIDField(required=False)
    content_id = HexStringUUIDField(required=False)
    channel_id = HexStringUUIDField(required=False)
    kind = serializers.ChoiceField(choices=content_kinds.choices, required=False)
    mastery_model = MasteryModelSerializer(required=False)
    course_session_id = HexStringUUIDField(required=False)
    # Do this as a special way of handling our coach generated quizzes
    quiz_id = HexStringUUIDField(required=False)
    # Pre/post test fields
    unit_id = HexStringUUIDField(required=False)
    test_type = serializers.ChoiceField(
        choices=[("pre", "Pre"), ("post", "Post")], required=False
    )
    # A flag to indicate whether to start the session over again
    repeat = serializers.BooleanField(required=False, default=False)

    def validate(self, data):
        self._validate_required_fields(data)
        self._validate_context_exclusivity(data)
        self._validate_node_id_fields(data)
        self._validate_unit_id_fields(data)
        return data

    def _validate_required_fields(self, data):
        if "node_id" not in data and "quiz_id" not in data and "unit_id" not in data:
            raise ValidationError("One of node_id, quiz_id, or unit_id is required")

    def _validate_context_exclusivity(self, data):
        if "quiz_id" in data and ("lesson_id" in data or "node_id" in data):
            raise ValidationError("quiz_id must not be mixed with other context")
        if "quiz_id" in data and data["repeat"]:
            raise ValidationError(
                {"repeat": "repeat must not be combined with quiz_id"}
            )
        if "course_session_id" in data and "lesson_id" in data:
            raise ValidationError(
                "The course_session_id and lesson_id are mutually exclusive identifiers"
            )
        if "unit_id" in data and ("node_id" in data or "quiz_id" in data):
            raise ValidationError(
                "unit_id must not be combined with node_id or quiz_id"
            )

    def _validate_node_id_fields(self, data):
        if "node_id" not in data:
            return
        errors = {}
        if "kind" not in data:
            errors["kind"] = ValidationError("kind is required for any node_id")
        else:
            self._validate_mastery_model(data, errors)
        if "content_id" not in data:
            errors["content_id"] = ValidationError(
                "content_id is required for any node_id"
            )
        if "channel_id" not in data:
            errors["channel_id"] = ValidationError(
                "channel_id is required for any node_id"
            )
        if errors:
            raise ValidationError(errors)

    def _validate_mastery_model(self, data, errors):
        is_exercise = data["kind"] == content_kinds.EXERCISE
        has_mastery_model = "mastery_model" in data
        if is_exercise and not has_mastery_model:
            errors["mastery_model"] = ValidationError(
                "mastery model must be specified for exercise kinds"
            )
        elif not is_exercise and has_mastery_model:
            errors["mastery_model"] = ValidationError(
                "mastery model must not be specified for non-exercise kinds"
            )

    def _validate_unit_id_fields(self, data):
        if "unit_id" not in data:
            return
        errors = {}
        if "test_type" not in data:
            errors["test_type"] = ValidationError(
                "test_type is required when unit_id is provided"
            )
        if "course_session_id" not in data:
            errors["course_session_id"] = ValidationError(
                "course_session_id is required when unit_id is provided"
            )
        if data["repeat"]:
            errors["repeat"] = ValidationError(
                "repeat must not be combined with unit_id"
            )
        if errors:
            raise ValidationError(errors)


class InteractionSerializer(serializers.Serializer):
    id = HexStringUUIDField(required=False)
    item = serializers.CharField()
    correct = serializers.FloatField(min_value=0, max_value=1)
    complete = serializers.BooleanField(required=False, default=False)
    time_spent = serializers.FloatField(min_value=0)

    answer = serializers.DictField(required=False)
    simple_answer = serializers.CharField(required=False, allow_blank=True)
    error = serializers.BooleanField(required=False, default=False)
    hinted = serializers.BooleanField(required=False, default=False)
    # Whether to replace the current answer with the new answer
    # this is a no-op if the attempt is being created.
    replace = serializers.BooleanField(required=False, default=False)

    def validate(self, data):
        if not data["error"] and "answer" not in data:
            raise ValidationError("Must provide an answer if not an error")
        return data


class UpdateSessionSerializer(serializers.Serializer):
    progress_delta = serializers.FloatField(min_value=0, max_value=1.0, required=False)
    progress = serializers.FloatField(min_value=0, max_value=1.0, required=False)
    time_spent_delta = serializers.FloatField(min_value=0, required=False)
    extra_fields = serializers.DictField(required=False)
    interactions = InteractionSerializer(required=False, many=True)

    def validate(self, data):
        if "progress_delta" in data and "progress" in data:
            raise ValidationError(
                "must not pass progress_delta and progress in the same request"
            )
        return data


# The lowest integer that can be encoded
# in a Django IntegerField across all backends
MIN_INTEGER = -2147483648

attemptlog_fields = [
    "id",
    "correct",
    "complete",
    "hinted",
    "error",
    "item",
    "answer",
    "time_spent",
]


class LogContext:
    """
    Object used to provide a limited dict like interface for encoding the
    context that can be stored in the sessionlog, and which is then
    returned to the frontend as part of the initialization of a content
    session.
    node_id - represents a specific ContentNode in a topic tree, while the
    content_id for that node is recorded directly on the sessionlog.
    quiz_id - represents the id of the Exam Model object that this session
    is regarding (if any).
    lesson_id - represents the id of the lesson this node_id is being engaged
    with from within (if any).
    mastery_level - represents the current 'try' at an assessment, whether an exercise
    a practice quiz or a coach assigned quiz. Different mastery_level values
    indicate a different try at the assessment.
    course_session_id - represents the id of the CourseSession model object that this
    session is regarding (if any).
    unit_id - represents the id of the unit ContentNode for pre/post test sessions.
    test_type - represents whether a pre/post test session is the pre or the post test.
    This is used to encode the values that are sent when initializing a session
    (see its use in the _get_context method below)
    and then also used to hold the values from an existing sessionlog when
    updating a session (see _update_session method).
    """

    __slots__ = (
        "course_session_id",
        "lesson_id",
        "mastery_level",
        "node_id",
        "quiz_id",
        "test_type",
        "unit_id",
    )

    def __init__(self, **kwargs):
        for key, value in kwargs.items():
            self[key] = value

    def __setitem__(self, key, value):
        if key not in self.__slots__:
            return
        setattr(self, key, value)

    def __getitem__(self, key):
        if key not in self.__slots__:
            return None
        return getattr(self, key, None)

    def __contains__(self, key):
        return key in self.__slots__ and hasattr(self, key)

    def to_dict(self):
        """
        Provide a dictionary of the keys stored in the context object.
        Used to serialize for inclusion in an API Response.
        """
        output = {}
        for slot in self.__slots__:
            if hasattr(self, slot):
                output[slot] = getattr(self, slot)
        return output


def _is_finished_coach_quiz(masterylog):
    criterion = masterylog.mastery_criterion
    return (
        masterylog.complete
        and criterion.get("type") == exercises.QUIZ
        and criterion.get("coach_assigned")
    )


def _is_finished_pre_post_test(masterylog):
    return (
        masterylog.complete
        and masterylog.mastery_criterion.get("type") == exercises.PRE_POST_TEST
    )


def _is_unique_violation(error):
    cause = error.__cause__
    # PostgreSQL SQLSTATE unique_violation, raised for primary keys too.
    if getattr(cause, "pgcode", None) == "23505":
        return True
    # SQLite reports primary key and UNIQUE violations with this message.
    return str(cause).startswith("UNIQUE constraint failed")


def retry_on_unique_violation(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except IntegrityError as e:
            if not _is_unique_violation(e):
                raise
            return func(*args, **kwargs)

    return wrapper


@method_decorator(csrf_protect, name="dispatch")
class ProgressTrackingViewSet(viewsets.GenericViewSet):
    def get_serializer_class(self):
        """
        Add this purely to avoid warnings from DRF YASG schema generation.
        """
        return Serializer

    def get_queryset(self):
        """
        Add this purely to avoid warnings from DRF YASG schema generation.
        """
        return

    def _precache_dataset_id(self, user, sessionlog=None):
        if sessionlog is not None:
            dataset_cache.set(
                ContentSessionLog.get_related_dataset_cache_key(
                    sessionlog.id, ContentSessionLog._meta.db_table
                ),
                sessionlog.dataset_id,
            )
        if user is None or user.is_anonymous:
            return
        key = ContentSessionLog.get_related_dataset_cache_key(
            user.id, user._meta.db_table
        )
        dataset_cache.set(key, user.dataset_id)

    def _check_quiz_permissions(self, user, quiz_id):
        if user.is_anonymous:
            raise PermissionDenied("Cannot access a quiz if not logged in")
        if not Exam.objects.filter(
            active=True,
            archive=False,
            assignments__collection_id__in=user.memberships.all().values(
                "collection_id"
            ),
            id=quiz_id,
        ).exists():
            raise PermissionDenied("User does not have access to this quiz_id")

    def _check_lesson_permissions(self, user, lesson_id):
        if user.is_anonymous:
            raise PermissionDenied("Cannot access a lesson if not logged in")
        if not Lesson.objects.filter(
            lesson_assignments__collection_id__in=user.memberships.all().values(
                "collection_id"
            ),
            id=lesson_id,
        ).exists():
            raise ValidationError("Invalid lesson_id")

    def _check_course_session_permissions(self, user, course_session_id):
        if user.is_anonymous:
            raise PermissionDenied("Cannot access a course if not logged in")
        if not CourseSession.objects.filter(
            assignments__collection_id__in=user.memberships.all().values(
                "collection_id"
            ),
            id=course_session_id,
        ).exists():
            raise ValidationError("Invalid course_session_id")

    def _check_unit_test_permissions(self, user, course_session_id, unit_id, test_type):
        if user.is_anonymous:
            raise PermissionDenied("Cannot access a course if not logged in")
        user_collection_ids = user.memberships.all().values("collection_id")
        if not UnitTestAssignment.objects.filter(
            course_session_id=course_session_id,
            course_session__assignments__collection_id__in=user_collection_ids,
            unit_contentnode_id=unit_id,
            test_type=test_type,
            closed=False,
            collection_id__in=user_collection_ids,
        ).exists():
            raise PermissionDenied("User does not have access to this test")

    def _check_node_content_id(self, user, content_id):
        if user.is_anonymous:
            return
        if Exam.objects.filter(id=content_id).exists():
            raise PermissionDenied("content_id must not identify a quiz")

    def _get_context(self, user, validated_data):
        node_id = validated_data.get("node_id")
        quiz_id = validated_data.get("quiz_id")
        lesson_id = validated_data.get("lesson_id")
        course_session_id = validated_data.get("course_session_id")

        context = LogContext()

        if node_id is not None:
            mastery_model = validated_data.get("mastery_model")
            content_id = validated_data.get("content_id")
            channel_id = validated_data.get("channel_id")
            kind = validated_data.get("kind")
            self._check_node_content_id(user, content_id)
            context["node_id"] = node_id
            if lesson_id:
                self._check_lesson_permissions(user, lesson_id)
                context["lesson_id"] = lesson_id
            if course_session_id:
                self._check_course_session_permissions(user, course_session_id)
                context["course_session_id"] = course_session_id
        elif quiz_id is not None:
            self._check_quiz_permissions(user, quiz_id)
            mastery_model = {"type": exercises.QUIZ, "coach_assigned": True}
            content_id = quiz_id
            channel_id = None
            kind = content_kinds.QUIZ
            context["quiz_id"] = quiz_id
        else:
            # Pre/post test branch — unit_id is guaranteed present by validation
            unit_id = validated_data["unit_id"]
            test_type = validated_data["test_type"]
            self._check_unit_test_permissions(
                user, course_session_id, unit_id, test_type
            )

            # Deterministic hash for A/B split: same user always gets the same version
            # per unit, but pre and post tests get opposite versions so learners don't
            # see the same questions on both. Last hex digit parity drives the split.
            # See PR #14316 (issue #14133) for the pre/post test design rationale.
            raw = f"{user.id}:{course_session_id}:{unit_id}"
            deterministic_hash = hashlib.md5(raw.encode()).hexdigest()

            # A/B version: last hex digit even -> pre=A/post=B; odd -> reverse
            last_digit = int(deterministic_hash[-1], 16)
            if last_digit % 2 == 0:
                version = "A" if test_type == "pre" else "B"
            else:
                version = "B" if test_type == "pre" else "A"

            mastery_model = {
                "type": exercises.PRE_POST_TEST,
                "version": version,
                "test_type": test_type,
            }

            # Synthetic content_id: shared across all learners for this test instance.
            content_id = get_synthetic_content_id(course_session_id, unit_id, test_type)
            channel_id = None
            kind = content_kinds.QUIZ

            context["unit_id"] = unit_id
            context["test_type"] = test_type
            context["course_session_id"] = course_session_id
        return content_id, channel_id, kind, mastery_model, context

    def _prepare_summarylog(
        self, user, summarylog, content_id, channel_id, kind, start_timestamp, repeat
    ):
        if not user:
            return None, False, None
        if summarylog is None:
            summarylog = ContentSummaryLog(
                content_id=content_id,
                user=user,
                channel_id=channel_id,
                kind=kind,
                start_timestamp=start_timestamp,
                end_timestamp=start_timestamp,
            )
            # MasteryLog's morango id derives from summarylog_id, which morango
            # reads before Django copies the pk of an unsaved FK target.
            summarylog.ensure_dataset()
            summarylog.id = summarylog.calculate_uuid()
            return summarylog, True, None
        update_fields = ["end_timestamp", "channel_id"]
        if repeat:
            summarylog.progress = 0
            update_fields.append("progress")
        summarylog.channel_id = channel_id
        summarylog.end_timestamp = start_timestamp
        return summarylog, False, update_fields

    def create(self, request):
        """
        Make a POST request to start a content session.

        Requires one of either:
        - node_id: the pk of the resource
        - quiz_id: the pk of the quiz (Exam) object

        Optional parameters:
        - repeat: whether to reset previous progress on this content to zero and start fresh
        - lesson_id: if this is being engaged within a lesson

        Returns object with properties:
        - session_id: id of the session object that was created by this call
        - context: contains node_id, quiz_id, lesson_id, and mastery_level as appropriate
        - progress: any previous progress on this content resource
        - time_spent: any previous time spent on this content resource
        - extra_fields: any previously recorded additional data stored for this resource
        - complete: whether this resource is completed by this user

        If this is an assessment, return object will also include:
        - mastery_criterion: mastery criterion that should be applied to determine completion
        - pastattempts: serialized subset of recent responses, used to determine completion
        - totalattempts: total number of previous responses within this run of the assessment resource
        """
        serializer = StartSessionSerializer(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        start_timestamp = local_now()
        repeat = serializer.validated_data["repeat"]

        content_id, channel_id, kind, mastery_model, context = self._get_context(
            request.user, serializer.validated_data
        )

        user = None if request.user.is_anonymous else request.user

        (
            summarylog,
            summary_created,
            masterylog,
            mastery_created,
            sessionlog,
            output,
        ) = self._prepare_and_save_logs(
            request,
            user,
            content_id,
            channel_id,
            kind,
            mastery_model,
            context,
            start_timestamp,
            repeat,
        )

        if summary_created:
            self._process_created_notification(summarylog, context)
        if mastery_created:
            self._process_masterylog_created_notification(masterylog, context)

        output.update({"session_id": sessionlog.id, "context": context.to_dict()})
        return Response(output)

    @retry_on_unique_violation
    def _prepare_and_save_logs(
        self,
        request,
        user,
        content_id,
        channel_id,
        kind,
        mastery_model,
        context,
        start_timestamp,
        repeat,
    ):
        # The SQLite backend opens transactions with BEGIN IMMEDIATE, taking the
        # database write lock, so reads stay outside the transaction.
        summarylog = None
        if user:
            summarylog = ContentSummaryLog.objects.filter(
                content_id=content_id, user=user
            ).first()
        summarylog, summary_created, summary_update_fields = self._prepare_summarylog(
            user, summarylog, content_id, channel_id, kind, start_timestamp, repeat
        )

        if user:
            output = {
                "progress": summarylog.progress,
                "extra_fields": summarylog.extra_fields,
                "time_spent": summarylog.time_spent,
                "complete": summarylog.progress >= 1,
            }
        else:
            output = {
                "progress": 0,
                "extra_fields": {},
                "time_spent": 0,
                "complete": False,
            }

        masterylog = None
        mastery_created = False
        if mastery_model:
            if user:
                masterylog, mastery_created = self._resolve_masterylog(
                    user,
                    summarylog,
                    summary_created,
                    repeat,
                    mastery_model,
                    start_timestamp,
                )
                assessment_output, mastery_level = self._assessment_output(
                    masterylog, mastery_created
                )
                output.update(assessment_output)
                context["mastery_level"] = mastery_level
            else:
                output.update(
                    {
                        "mastery_criterion": mastery_model,
                        "pastattempts": [],
                        "totalattempts": 0,
                        "complete": False,
                    }
                )

        # Must ensure there is no user here to maintain user privacy for logging.
        visitor_id = (
            request.COOKIES.get("visitor_id")
            if hasattr(request, "COOKIES") and not user
            else None
        )
        sessionlog = ContentSessionLog(
            content_id=content_id,
            channel_id=channel_id,
            start_timestamp=start_timestamp,
            end_timestamp=start_timestamp,
            user=user,
            kind=kind,
            visitor_id=visitor_id,
            extra_fields={"context": context.to_dict()},
        )

        with dataset_cache:
            self._precache_dataset_id(user)
            with transaction.atomic(durable=True):
                if user:
                    if summary_created:
                        summarylog.save(force_insert=True)
                    else:
                        summarylog.save(update_fields=summary_update_fields)
                if mastery_created:
                    masterylog.save(force_insert=True)
                sessionlog.save(force_insert=True)

        return (
            summarylog,
            summary_created,
            masterylog,
            mastery_created,
            sessionlog,
            output,
        )

    def _process_created_notification(self, summarylog, context):
        # dont create notifications upon creating a summary log for an exercise
        # notifications should only be triggered upon first attempting a question in the exercise
        if "node_id" in context and summarylog.kind != content_kinds.EXERCISE:
            # We have sufficient information to only trigger notifications for the specific
            # lesson that this is being engaged with, but until we can work out the exact
            # way that we want to match this with contextual progress tracking, we are
            # not changing this for now.
            wrap_to_save_queue(
                create_summarylog,
                summarylog,
            )
            if "course_session_id" in context and "lesson_id" not in context:
                wrap_to_save_queue(
                    start_lesson_resource,
                    summarylog,
                    context["node_id"],
                    course_session_id=context["course_session_id"],
                )

    def _process_masterylog_created_notification(self, masterylog, context):
        if "quiz_id" in context:
            wrap_to_save_queue(
                quiz_started_notification, masterylog, context["quiz_id"]
            )
        elif "unit_id" in context and "course_session_id" in context:
            wrap_to_save_queue(
                quiz_started_notification,
                masterylog,
                masterylog.summarylog.content_id,
                context["course_session_id"],
            )

    def _resolve_masterylog(
        self, user, summarylog, summary_created, repeat, mastery_model, start_timestamp
    ):
        is_quiz = mastery_model["type"] in (exercises.QUIZ, exercises.PRE_POST_TEST)
        masterylog = None
        if not summary_created:
            masterylogs = MasteryLog.objects.filter(
                summarylog=summarylog,
                user=user,
            )

            # Just in case there is an exercise that might have the same content_id
            # and hence the same SummaryLog as a practice quiz, we filter masterylogs
            # here by whether they have a negative mastery_level or not, depending
            # on whether this is a quiz or an exercise.
            if is_quiz:
                masterylogs = masterylogs.filter(mastery_level__lt=0)
            else:
                masterylogs = masterylogs.filter(mastery_level__gt=0)
            if mastery_model["type"] == exercises.PRE_POST_TEST:
                masterylogs = masterylogs.pre_post_tests()
            else:
                masterylogs = masterylogs.exclude_pre_post_tests()
            # complete ascending (False < True) puts incomplete logs first, so we
            # resume an in-progress attempt before a completed one. Within each
            # group, most recent timestamp wins. Previously ordered by "-complete"
            # which incorrectly prioritised completed attempts (commit 91665b3f).
            masterylog = masterylogs.order_by("complete", "-end_timestamp").first()

        if masterylog is None or (masterylog.complete and repeat):
            # There is no previous masterylog, or the previous masterylog
            # is complete, and the request is requesting a new attempt.
            # Here we generate a mastery_level value - this serves to disambiguate multiple
            # retries at an assessment (either an exercise, practice quiz, or coach assigned quiz).
            # Having the same mastery_level/summarylog (and hence user) pair will result in the same
            # identifier being created. So if the same user engages with the same assessment on different
            # devices, when the data synchronizes, if the mastery_level is the same, this data will be
            # unified under a single try.
            if is_quiz:
                # To prevent coach assigned quiz mastery logs from propagating to older
                # Kolibri versions, we use negative mastery levels for these.
                # Also, to prevent collisions between mastery logs for practice quizzes
                # and mastery logs for exercises with the same content_id we also
                # use negative mastery levels for practice quizzes.
                # In older versions of Kolibri the mastery_level is validated to be
                # between 1 and 10 - so these values will fail validation and hence will
                # not be deserialized from the morango store.
                # We choose a random integer across the range of acceptable values,
                # in order to prevent collisions across multiple devices when users
                # start different tries of the same coach assigned quiz.
                # With a length of 9 digits for the decimal number, we would need approximately
                # 45 tries to have a 1 in a million chance of a collision.
                # Numbers derived using the formula for the generalized birthday problem:
                # https://en.wikipedia.org/wiki/Birthday_problem#The_generalized_birthday_problem
                # n=sqrt(2*d*ln(1/(1-p))
                # where d is the number of combinations of d digits, p is the probability
                # So for 9 digits, d = 10^9
                # p = 0.000001 for one in a million
                mastery_level = randint(MIN_INTEGER, -1)
            else:
                mastery_level = (
                    masterylog.mastery_level + 1 if masterylog is not None else 1
                )

            masterylog = MasteryLog(
                summarylog=summarylog,
                user=user,
                mastery_criterion=mastery_model,
                start_timestamp=start_timestamp,
                end_timestamp=start_timestamp,
                mastery_level=mastery_level,
            )
            return masterylog, True
        if _is_finished_coach_quiz(masterylog):
            raise PermissionDenied("Cannot update a finished coach assigned quiz")
        return masterylog, False

    def _assessment_output(self, masterylog, mastery_created):
        mastery_criterion = masterylog.mastery_criterion
        if mastery_created:
            attemptlogs = []
            totalattempts = 0
        else:
            exercise_type = mastery_criterion.get("type")
            attemptlogs = masterylog.attemptlogs.values(*attemptlog_fields).order_by(
                "-start_timestamp"
            )

            # get the first x logs depending on the exercise type
            if exercise_type == exercises.M_OF_N:
                attemptlogs = attemptlogs[: mastery_criterion["n"]]
            elif exercise_type in MAPPING:
                attemptlogs = attemptlogs[: MAPPING[exercise_type]]
            elif exercise_type in (exercises.QUIZ, exercises.PRE_POST_TEST):
                attemptlogs = attemptlogs.order_by()
            else:
                attemptlogs = attemptlogs[:10]
            totalattempts = masterylog.attemptlogs.count()

        return {
            "mastery_criterion": mastery_criterion,
            "pastattempts": attemptlogs,
            "totalattempts": totalattempts,
            "complete": masterylog.complete,
            "time_spent": masterylog.time_spent or 0,
        }, masterylog.mastery_level

    def _generate_interaction_summary(self, validated_data):
        if validated_data["error"]:
            return {
                "type": interaction_types.ERROR,
            }
        if validated_data["hinted"]:
            return {
                "type": interaction_types.HINT,
                "answer": validated_data["answer"],
            }
        return {
            "type": interaction_types.ANSWER,
            "answer": validated_data["answer"],
            "correct": validated_data["correct"],
        }

    def _process_masterylog_completed_notification(self, masterylog, context):
        if "quiz_id" in context:
            wrap_to_save_queue(
                quiz_completed_notification, masterylog, context["quiz_id"]
            )
        elif "unit_id" in context and "course_session_id" in context:
            wrap_to_save_queue(
                quiz_completed_notification,
                masterylog,
                masterylog.summarylog.content_id,
                context["course_session_id"],
            )

    def _get_masterylog(self, user, summarylog, context):
        if user.is_anonymous or summarylog is None or context["mastery_level"] is None:
            return None
        try:
            return MasteryLog.objects.get(
                user=user,
                mastery_level=context["mastery_level"],
                summarylog_id=summarylog.id,
            )
        except MasteryLog.DoesNotExist as e:
            raise ValidationError(
                "Invalid mastery_level value, this session has not been started."
            ) from e

    def _update_mastery_log(
        self, masterylog, complete, time_spent_delta, end_timestamp
    ):
        if masterylog is None:
            return False
        update_fields = ()
        if time_spent_delta:
            masterylog.time_spent = (masterylog.time_spent or 0) + time_spent_delta
            update_fields += ("time_spent",)
        newly_complete = complete and not masterylog.complete
        if newly_complete:
            masterylog.complete = True
            masterylog.completion_timestamp = end_timestamp
            update_fields += (
                "complete",
                "completion_timestamp",
            )
        elif _is_finished_coach_quiz(masterylog) or _is_finished_pre_post_test(
            masterylog
        ):
            raise PermissionDenied(
                "Cannot update a finished coach assigned quiz or test"
            )
        if update_fields:
            if end_timestamp:
                masterylog.end_timestamp = end_timestamp
                update_fields += ("end_timestamp",)
            masterylog.save(update_fields=update_fields)
        return newly_complete

    def _update_attempt(self, attemptlog, interaction, update_fields, end_timestamp):
        interaction_summary = self._generate_interaction_summary(interaction)

        attemptlog.interaction_history += [interaction_summary]
        attemptlog.end_timestamp = end_timestamp
        attemptlog.time_spent = interaction["time_spent"]

        if interaction["error"] and not attemptlog.error:
            attemptlog.error = interaction["error"]
            update_fields.add("error")

        # Mark hinted only if it is not already correct, and don't undo previously hinted
        if interaction["hinted"] and not attemptlog.hinted and not attemptlog.correct:
            attemptlog.hinted = interaction["hinted"]
            update_fields.add("hinted")

        if interaction["replace"]:
            attemptlog.correct = interaction["correct"]
            update_fields.add("correct")

            if "answer" in interaction:
                attemptlog.answer = interaction["answer"]
                update_fields.add("answer")

            if "simple_answer" in interaction:
                attemptlog.simple_answer = interaction["simple_answer"]
                update_fields.add("simple_answer")

        if interaction["complete"] and not attemptlog.complete:
            attemptlog.complete = interaction["complete"]
            attemptlog.completion_timestamp = end_timestamp
            update_fields.update({"complete", "completion_timestamp"})

    def _create_attempt(
        self, session_id, masterylog_id, user, interaction, end_timestamp
    ):
        start_timestamp = end_timestamp - timedelta(seconds=interaction["time_spent"])

        interaction_summary = self._generate_interaction_summary(interaction)

        del interaction["replace"]

        return AttemptLog(
            sessionlog_id=session_id,
            masterylog_id=masterylog_id,
            interaction_history=[interaction_summary],
            user=user,
            start_timestamp=start_timestamp,
            completion_timestamp=end_timestamp if interaction["complete"] else None,
            end_timestamp=end_timestamp,
            **interaction,
        )

    def _get_attemptlog(self, session_id, masterylog_id, user, interaction):
        if "id" in interaction:
            try:
                return AttemptLog.objects.get(
                    id=interaction["id"],
                    masterylog_id=masterylog_id,
                    user=user,
                )
            except AttemptLog.DoesNotExist as e:
                raise ValidationError("Invalid attemptlog id specified") from e
        elif interaction.get("replace", False):
            if user:
                attemptlogs = AttemptLog.objects.filter(
                    masterylog_id=masterylog_id,
                    user=user,
                    item=interaction["item"],
                )
            else:
                # If this is an anonymous user, then the best we can do is
                # try to update any previous attempt from this session.
                # In this case, both the user and masterylog_id will be null.
                attemptlogs = AttemptLog.objects.filter(
                    masterylog_id__isnull=True,
                    sessionlog_id=session_id,
                    user__isnull=True,
                    item=interaction["item"],
                )
            # An item can have more than one attempt, for example when an
            # exercise repeats it, so replace the most recent one.
            return attemptlogs.order_by("-end_timestamp").first()
        return None

    def _prefetch_attemptlogs(self, session_id, masterylog_id, user, interactions):
        user = None if user.is_anonymous else user
        return [
            self._get_attemptlog(
                session_id, masterylog_id, user, next(iter(item_interactions))
            )
            for _, item_interactions in groupby(interactions, lambda x: x["item"])
        ]

    def _update_or_create_attempts(
        self,
        session_id,
        masterylog_id,
        user,
        interactions,
        end_timestamp,
        prefetched_attemptlogs,
    ):
        user = None if user.is_anonymous else user

        output = []
        notifications = []

        for index, (_, item_interactions) in enumerate(
            groupby(interactions, lambda x: x["item"])
        ):
            created = False
            update_fields = {
                "interaction_history",
                "end_timestamp",
                "time_spent",
            }
            item_interactions = list(item_interactions)
            attemptlog = prefetched_attemptlogs[index]

            if attemptlog is None:
                attemptlog = self._create_attempt(
                    session_id,
                    masterylog_id,
                    user,
                    item_interactions[0],
                    end_timestamp,
                )
                created = True
                item_interactions = item_interactions[1:]
            updated = bool(item_interactions)

            for response in item_interactions:
                self._update_attempt(attemptlog, response, update_fields, end_timestamp)

            notifications.append((attemptlog, created, updated))
            attemptlog.save(
                update_fields=None if created else update_fields, force_insert=created
            )
            attempt = {}
            for field in attemptlog_fields:
                attempt[field] = getattr(attemptlog, field)
            output.append(attempt)
        return output, notifications

    def _process_attempt_notifications(
        self, attemptlog, context, user, created, updated
    ):
        if user is None:
            return
        if "lesson_id" in context or "course_session_id" in context:
            wrap_to_save_queue(
                parse_attemptslog,
                attemptlog,
                getattr(context, "node_id", None),
                course_session_id=getattr(context, "course_session_id", None),
            )
        if created and "quiz_id" in context:
            wrap_to_save_queue(
                quiz_answered_notification, attemptlog, context["quiz_id"]
            )
        if (
            "course_session_id" in context
            and "lesson_id" not in context
            and created
            and "unit_id" in context
        ):
            wrap_to_save_queue(
                quiz_answered_notification,
                attemptlog,
                attemptlog.masterylog.summarylog.content_id,
                context["course_session_id"],
            )

    def _get_session_log(self, session_id, user):
        try:
            if user.is_anonymous:
                return ContentSessionLog.objects.get(id=session_id, user__isnull=True)
            return ContentSessionLog.objects.get(id=session_id, user=user)
        except (ValueError, ContentSessionLog.DoesNotExist) as e:
            raise Http404(
                f"ContentSessionLog with id {session_id} does not exist"
            ) from e

    def _normalize_progress(self, progress):
        # Round progress to three decimal places
        # but always rounding up.
        progress = ceil(progress * 1000) / float(1000)
        return max(0, min(1.0, progress))

    def _update_content_log(self, log, end_timestamp, validated_data):
        update_fields = ("end_timestamp",)

        log.end_timestamp = end_timestamp
        if "progress_delta" in validated_data:
            update_fields += ("progress",)
            log.progress = self._normalize_progress(
                log.progress + validated_data["progress_delta"]
            )
        elif "progress" in validated_data:
            update_fields += ("progress",)
            log.progress = self._normalize_progress(validated_data["progress"])
        if "time_spent_delta" in validated_data:
            update_fields += ("time_spent",)
            log.time_spent += validated_data["time_spent_delta"]
        return update_fields

    def _update_summary_log(self, summarylog, end_timestamp, validated_data):
        was_complete = summarylog.progress >= 1

        update_fields = self._update_content_log(
            summarylog, end_timestamp, validated_data
        )

        newly_complete = summarylog.progress >= 1 and not was_complete
        if newly_complete:
            summarylog.completion_timestamp = end_timestamp
            update_fields += ("completion_timestamp",)
        if "extra_fields" in validated_data:
            update_fields += ("extra_fields",)
            summarylog.extra_fields = validated_data["extra_fields"]

        summarylog.save(update_fields=update_fields)
        return newly_complete

    def _update_session(self, sessionlog, summarylog, end_timestamp, validated_data):
        update_fields = self._update_content_log(
            sessionlog, end_timestamp, validated_data
        )
        sessionlog.save(update_fields=update_fields)

        if summarylog is None:
            return {"complete": sessionlog.progress >= 1}, False

        summary_completed = self._update_summary_log(
            summarylog, end_timestamp, validated_data
        )
        return {"complete": summarylog.progress >= 1}, summary_completed

    def _process_completed_notification(self, summarylog, context):
        if "node_id" in context:
            wrap_to_save_queue(
                parse_summarylog,
                summarylog,
            )
            if "course_session_id" in context and "lesson_id" not in context:
                wrap_to_save_queue(
                    finish_lesson_resource,
                    summarylog,
                    context["node_id"],
                    course_session_id=context["course_session_id"],
                )

    def update(self, request, pk=None):
        """
        Make a PUT request to update the current session

        Requires one of either:
        - progress_delta: increase the progress by this amount
        - progress: set the progress to this amount

        Can also update time spent recorded with a delta:
        - time_spent_delta: number of seconds to increase time_spent by

        And update the extra_fields value stored:
        - extra_fields: the complete representation to set extra_fields to

        If creating or updating attempts for an assessment must include:
        - interactions: an array of objects, if updating an existing attempt, must include attempt_id

        Returns an object with the properties:
        - complete: boolean indicating if the resource is completed

        If an attempt at an assessment was included, then this parameter will be included:
        - attempts: serialized form of the attempt, equivalent to that returned in pastattempts from
                  session initialization
        """
        if pk is None:
            raise Http404
        serializer = UpdateSessionSerializer(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        end_timestamp = local_now()
        validated_data = serializer.validated_data
        user = request.user

        # The SQLite backend opens transactions with BEGIN IMMEDIATE, taking the
        # database write lock, so reads stay outside the transaction.
        sessionlog = self._get_session_log(pk, user)
        context = LogContext(**sessionlog.extra_fields.get("context", {}))
        if "quiz_id" in context:
            self._check_quiz_permissions(user, context["quiz_id"])
        if "unit_id" in context:
            self._check_unit_test_permissions(
                user,
                context["course_session_id"],
                context["unit_id"],
                context["test_type"],
            )
        summarylog = None
        if not user.is_anonymous:
            summarylog = ContentSummaryLog.objects.get(
                content_id=sessionlog.content_id, user=user
            )
        masterylog = self._get_masterylog(user, summarylog, context)
        masterylog_id = masterylog.id if masterylog else None
        prefetched_attemptlogs = None
        if "interactions" in validated_data:
            prefetched_attemptlogs = self._prefetch_attemptlogs(
                pk,
                masterylog_id,
                user,
                validated_data["interactions"],
            )

        attempt_notifications = []
        with dataset_cache:
            self._precache_dataset_id(user, sessionlog=sessionlog)
            with transaction.atomic():
                output, summary_completed = self._update_session(
                    sessionlog, summarylog, end_timestamp, validated_data
                )
                mastery_completed = self._update_mastery_log(
                    masterylog,
                    output["complete"],
                    validated_data.get("time_spent_delta"),
                    end_timestamp,
                )
                if "interactions" in validated_data:
                    output["attempts"], attempt_notifications = (
                        self._update_or_create_attempts(
                            pk,
                            masterylog_id,
                            user,
                            validated_data["interactions"],
                            end_timestamp,
                            prefetched_attemptlogs,
                        )
                    )

        if summary_completed:
            self._process_completed_notification(summarylog, context)
        if mastery_completed:
            self._process_masterylog_completed_notification(masterylog, context)
        attempt_user = None if user.is_anonymous else user
        for attemptlog, created, updated in attempt_notifications:
            self._process_attempt_notifications(
                attemptlog, context, attempt_user, created, updated
            )
        return Response(output)


class TotalContentProgressViewSet(viewsets.GenericViewSet):
    def get_serializer_class(self):
        """
        Add this purely to avoid warnings from DRF YASG schema generation.
        """
        return Serializer

    def get_queryset(self):
        return ContentSummaryLog.objects.filter(user=self.request.user)

    def retrieve(self, request, pk=None):
        if request.user.is_anonymous or pk != request.user.id:
            raise PermissionDenied("Can only access progress data for self")
        progress = (
            self.get_queryset()
            .annotate(
                mastery_progress=Sum(
                    Case(
                        When(masterylogs__complete=True, then=Value(1)),
                        When(masterylogs__complete=False, then=Value(0)),
                        default=Value(None),
                        output_field=IntegerField(),
                    )
                )
            )
            .filter(Q(progress=1) | Q(mastery_progress__isnull=False))
            .aggregate(
                progress__sum=Sum(
                    Coalesce("mastery_progress", "progress"),
                    output_field=IntegerField(),
                )
            )
            .get("progress__sum")
            or 0
        )
        return Response(
            {
                "id": pk,
                "progress": progress,
            }
        )
