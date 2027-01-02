import logging
from collections import Counter
from datetime import timedelta
from itertools import groupby
from math import ceil

from django.core.exceptions import ImproperlyConfigured
from django.core.exceptions import PermissionDenied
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
from rest_framework import serializers
from rest_framework import viewsets
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.serializers import Serializer

from kolibri.core.auth.models import dataset_cache
from kolibri.core.logger.constants import interaction_types
from kolibri.core.logger.hooks import SessionTypeHook
from kolibri.core.notifications.api import create_summarylog
from kolibri.core.notifications.api import finish_lesson_resource
from kolibri.core.notifications.api import parse_attemptslog
from kolibri.core.notifications.api import parse_summarylog
from kolibri.core.notifications.api import quiz_answered_notification
from kolibri.core.notifications.api import quiz_completed_notification
from kolibri.core.notifications.api import quiz_started_notification
from kolibri.core.notifications.api import start_lesson_resource
from kolibri.core.notifications.tasks import wrap_to_save_queue
from kolibri.core.serializers import HexOnlyUUIDField
from kolibri.utils.time_utils import local_now

from ..models import AttemptLog
from ..models import ContentSessionLog
from ..models import ContentSummaryLog
from ..models import MasteryLog

logger = logging.getLogger(__name__)


class StartSessionSerializer(serializers.Serializer):
    session_type = serializers.CharField()

    def validate_session_type(self, name):
        session_type = SessionTypeHook.for_name(name)
        if session_type is None:
            raise ValidationError(f'"{name}" is not a valid session_type')
        return session_type

    def validate(self, data):
        session_type = data["session_type"]
        type_serializer = self._get_hook_serializer(session_type)
        context_serializers = [
            self._get_hook_serializer(hook) for hook in session_type.contexts
        ]
        self._validate_field_names(type_serializer, *context_serializers)

        requested_contexts = [
            serializer
            for serializer in context_serializers
            if not serializer.fields.keys().isdisjoint(self.initial_data)
        ]
        if len(requested_contexts) > 1:
            raise ValidationError("A session can only be opened from one context")

        context = {"session_type": session_type.name}
        fields = {}
        errors = {}
        for serializer in (type_serializer, *requested_contexts):
            if serializer.is_valid():
                fields.update(serializer.validated_data)
                context.update(
                    {
                        field: serializer.validated_data[field]
                        for field in serializer.stored_fields
                        if field in serializer.validated_data
                    }
                )
            else:
                errors.update(serializer.errors)
        if errors:
            raise ValidationError(errors)
        return {"session_type": session_type, "fields": fields, "context": context}

    def _get_hook_serializer(self, hook):
        return hook.serializer_class(data=self.initial_data, context=self.context)

    def _validate_field_names(self, *serializers):
        counts = Counter(["session_type", "mastery_level"])
        for serializer in serializers:
            counts.update(serializer.fields.keys())
        clashes = [name for name, count in counts.items() if count > 1]
        if clashes:
            raise ImproperlyConfigured(
                f"Session hooks use the same field names: {', '.join(clashes)}"
            )
        allowed = counts.keys() - {"mastery_level"}
        unrecognised = [name for name in self.initial_data if name not in allowed]
        if unrecognised:
            raise ValidationError(dict.fromkeys(unrecognised, "Unrecognised field"))


class InteractionSerializer(serializers.Serializer):
    id = HexOnlyUUIDField(required=False)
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

    def _precache_dataset_id(self, user):
        if user is None or user.is_anonymous:
            return
        key = ContentSessionLog.get_related_dataset_cache_key(
            user.id, user._meta.db_table
        )
        dataset_cache.set(key, user.dataset_id)

    def _check_session_permissions(self, session_type, sessionlog):
        self.permission_classes = session_type.permission_classes
        self.check_permissions(self.request)
        self.check_object_permissions(self.request, sessionlog)

    def _check_content_id_not_reserved(self, session_type, content_id):
        if any(
            other.reserves_content_id(content_id)
            for other in SessionTypeHook.registered_hooks
            if other is not session_type
        ):
            raise PermissionDenied("content_id is reserved by another session type")

    def _get_or_create_summarylog(
        self,
        user,
        content_id,
        channel_id,
        kind,
        mastery_model,
        start_timestamp,
        repeat,
        session_type,
        context,
    ):
        if not user:
            output = {
                "progress": 0,
                "extra_fields": {},
                "time_spent": 0,
                "complete": False,
            }
            if mastery_model:
                output.update(
                    {
                        "mastery_criterion": mastery_model,
                        "pastattempts": [],
                        "totalattempts": 0,
                        "complete": False,
                    }
                )
            return output

        try:
            summarylog = ContentSummaryLog.objects.get(
                content_id=content_id,
                user=user,
            )
            updated_fields = ("end_timestamp", "channel_id")
            if repeat:
                summarylog.progress = 0
                updated_fields += ("progress",)
            summarylog.channel_id = channel_id
            summarylog.end_timestamp = start_timestamp
            summarylog.save(update_fields=updated_fields)
        except ContentSummaryLog.DoesNotExist:
            summarylog = ContentSummaryLog.objects.create(
                content_id=content_id,
                user=user,
                channel_id=channel_id,
                kind=kind,
                start_timestamp=start_timestamp,
                end_timestamp=start_timestamp,
            )
            self._process_created_notification(summarylog, context)

        output = {
            "progress": summarylog.progress,
            "extra_fields": summarylog.extra_fields,
            "time_spent": summarylog.time_spent,
            "complete": summarylog.progress >= 1,
        }
        if mastery_model:
            assessment_output, mastery_level = self._start_assessment_session(
                mastery_model,
                summarylog,
                user,
                start_timestamp,
                repeat,
                session_type,
                context,
            )
            output.update(assessment_output)
            context["mastery_level"] = mastery_level
        return output

    def create(self, request):
        """
        Make a POST request to start a content session.

        Requires:
        - session_type: the name of a registered session type, such as resource or coach_quiz
        - the required fields of that session type, such as the node_id of a resource

        Optional parameters:
        - any other fields of that session type
        - the fields of one context that session type accepts, such as the lesson_id of a lesson

        Returns object with properties:
        - session_id: id of the session object that was created by this call
        - context: contains session_type, the values stored for the session type and context, and
                   mastery_level as appropriate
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
        session_type = serializer.validated_data["session_type"]
        fields = serializer.validated_data["fields"]
        context = serializer.validated_data["context"]

        user = None if request.user.is_anonymous else request.user
        # Must ensure there is no user here to maintain user privacy for logging.
        visitor_id = (
            request.COOKIES.get("visitor_id")
            if hasattr(request, "COOKIES") and not user
            else None
        )
        sessionlog = ContentSessionLog(
            start_timestamp=start_timestamp,
            end_timestamp=start_timestamp,
            user=user,
            visitor_id=visitor_id,
            extra_fields={"context": context},
            **session_type.get_log_fields(fields),
        )
        self._check_session_permissions(session_type, sessionlog)
        if user:
            self._check_content_id_not_reserved(session_type, sessionlog.content_id)

        with transaction.atomic(), dataset_cache:
            self._precache_dataset_id(user)

            output = self._get_or_create_summarylog(
                user,
                sessionlog.content_id,
                sessionlog.channel_id,
                sessionlog.kind,
                session_type.get_mastery_criterion(request.user, fields),
                start_timestamp,
                session_type.starts_over(fields),
                session_type,
                context,
            )
            sessionlog.save(force_insert=True)
            output.update({"session_id": sessionlog.id, "context": context})
        return Response(output)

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

    def _get_or_create_masterylog(
        self,
        user,
        summarylog,
        repeat,
        mastery_model,
        start_timestamp,
        session_type,
        context,
    ):
        masterylogs = session_type.filter_masterylogs(
            MasteryLog.objects.filter(
                summarylog=summarylog,
                user=user,
            ),
            mastery_model,
        )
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
            mastery_level = session_type.get_mastery_level(mastery_model, masterylog)

            masterylog = MasteryLog.objects.create(
                summarylog=summarylog,
                user=user,
                mastery_criterion=mastery_model,
                start_timestamp=start_timestamp,
                end_timestamp=start_timestamp,
                mastery_level=mastery_level,
            )
            self._process_masterylog_created_notification(masterylog, context)
        elif any(
            other.refuses_resume(masterylog)
            for other in SessionTypeHook.registered_hooks
        ):
            raise PermissionDenied("Cannot resume a finished assessment")
        return masterylog

    def _start_assessment_session(
        self,
        mastery_model,
        summarylog,
        user,
        start_timestamp,
        repeat,
        session_type,
        context,
    ):
        masterylog = self._get_or_create_masterylog(
            user,
            summarylog,
            repeat,
            mastery_model,
            start_timestamp,
            session_type,
            context,
        )

        mastery_criterion = masterylog.mastery_criterion
        attemptlogs = session_type.get_past_attempts(
            masterylog.attemptlogs.values(*attemptlog_fields), mastery_criterion
        )

        return {
            "mastery_criterion": mastery_criterion,
            "pastattempts": attemptlogs,
            "totalattempts": masterylog.attemptlogs.count(),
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

    def _update_and_return_mastery_log_id(
        self, user, complete, time_spent_delta, summarylog_id, end_timestamp, context
    ):
        if not user.is_anonymous and context.get("mastery_level") is not None:
            try:
                masterylog = MasteryLog.objects.get(
                    user=user,
                    mastery_level=context["mastery_level"],
                    summarylog_id=summarylog_id,
                )
                update_fields = ()
                if time_spent_delta:
                    masterylog.time_spent = (
                        masterylog.time_spent or 0
                    ) + time_spent_delta
                    update_fields += ("time_spent",)
                if complete and not masterylog.complete:
                    masterylog.complete = True
                    masterylog.completion_timestamp = end_timestamp
                    update_fields += (
                        "complete",
                        "completion_timestamp",
                    )
                    self._process_masterylog_completed_notification(masterylog, context)
                elif any(
                    session_type.refuses_update(masterylog)
                    for session_type in SessionTypeHook.registered_hooks
                ):
                    raise PermissionDenied("Cannot update a finished assessment")
                if update_fields:
                    if end_timestamp:
                        masterylog.end_timestamp = end_timestamp
                        update_fields += ("end_timestamp",)
                    masterylog.save(update_fields=update_fields)
                return masterylog.id
            except MasteryLog.DoesNotExist as e:
                raise ValidationError(
                    "Invalid mastery_level value, this session has not been started."
                ) from e
        return None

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
            try:
                if user:
                    return AttemptLog.objects.get(
                        masterylog_id=masterylog_id,
                        user=user,
                        item=interaction["item"],
                    )
                # If this is an anonymous user, then the best we can do is
                # try to update any previous attempt from this session.
                # In this case, both the user and masterylog_id will be null.
                return AttemptLog.objects.get(
                    masterylog_id__isnull=True,
                    sessionlog_id=session_id,
                    user__isnull=True,
                    item=interaction["item"],
                )
            except AttemptLog.DoesNotExist:
                pass
        return None

    def _update_or_create_attempts(
        self, session_id, masterylog_id, user, interactions, end_timestamp, context
    ):
        user = None if user.is_anonymous else user

        output = []

        for _, item_interactions in groupby(interactions, lambda x: x["item"]):
            created = False
            update_fields = {
                "interaction_history",
                "end_timestamp",
                "time_spent",
            }
            item_interactions = list(item_interactions)
            attemptlog = self._get_attemptlog(
                session_id, masterylog_id, user, item_interactions[0]
            )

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

            self._process_attempt_notifications(
                attemptlog, context, user, created, updated
            )
            attemptlog.save(
                update_fields=None if created else update_fields, force_insert=created
            )
            attempt = {}
            for field in attemptlog_fields:
                attempt[field] = getattr(attemptlog, field)
            output.append(attempt)
        return {"attempts": output}

    def _process_attempt_notifications(
        self, attemptlog, context, user, created, updated
    ):
        if user is None:
            return
        if "lesson_id" in context or "course_session_id" in context:
            wrap_to_save_queue(
                parse_attemptslog,
                attemptlog,
                context.get("node_id"),
                course_session_id=context.get("course_session_id"),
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

    def _update_summary_log(
        self, user, sessionlog, end_timestamp, validated_data, context
    ):
        if user.is_anonymous:
            return None
        summarylog = ContentSummaryLog.objects.get(
            content_id=sessionlog.content_id, user=user
        )
        was_complete = summarylog.progress >= 1

        update_fields = self._update_content_log(
            summarylog, end_timestamp, validated_data
        )

        if summarylog.progress >= 1 and not was_complete:
            summarylog.completion_timestamp = end_timestamp
            update_fields += ("completion_timestamp",)
            self._process_completed_notification(summarylog, context)
        if "extra_fields" in validated_data:
            update_fields += ("extra_fields",)
            summarylog.extra_fields = validated_data["extra_fields"]

        summarylog.save(update_fields=update_fields)
        return summarylog

    def _update_session(self, session_id, user, end_timestamp, validated_data):
        sessionlog = self._get_session_log(session_id, user)

        context = sessionlog.extra_fields.get("context", {})
        session_type = SessionTypeHook.for_name(context.get("session_type"))
        if session_type is None:
            raise ValidationError("This session has no registered session_type")
        self._check_session_permissions(session_type, sessionlog)

        update_fields = self._update_content_log(
            sessionlog, end_timestamp, validated_data
        )
        sessionlog.save(update_fields=update_fields)

        summarylog = self._update_summary_log(
            user, sessionlog, end_timestamp, validated_data, context
        )

        if summarylog is not None:
            complete = summarylog.progress >= 1
        else:
            complete = sessionlog.progress >= 1

        return {"complete": complete}, summarylog.id if summarylog else None, context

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

        with transaction.atomic(), dataset_cache:
            self._precache_dataset_id(request.user)

            output, summarylog_id, context = self._update_session(
                pk, request.user, end_timestamp, validated_data
            )
            masterylog_id = self._update_and_return_mastery_log_id(
                request.user,
                output["complete"],
                validated_data.get("time_spent_delta"),
                summarylog_id,
                end_timestamp,
                context,
            )
            if "interactions" in validated_data:
                attempt_output = self._update_or_create_attempts(
                    pk,
                    masterylog_id,
                    request.user,
                    validated_data["interactions"],
                    end_timestamp,
                    context,
                )
                output.update(attempt_output)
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
