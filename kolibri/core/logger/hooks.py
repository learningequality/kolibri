"""
Kolibri Logger hooks
--------------------

Hooks for adding new kinds of session to the progress tracking API.

Each hook's serializer validates its own fields in a request to start a session. Its
``stored_fields`` names those stored in the "context" of the ContentSessionLog's extra_fields. A
session type and the contexts it accepts can't use the same field names.
"""

from abc import abstractmethod

from kolibri.core.logger.utils.mastery_level import random_mastery_level
from kolibri.plugins.hooks import define_hook
from kolibri.plugins.hooks import KolibriHook


class SessionContextHook(KolibriHook):
    """
    Where a session was opened from, such as a lesson. Each session has at most one.

    To accept contexts, a session type needs a subclass of this with @define_hook, for its
    contexts to be registered against.
    """

    @property
    @abstractmethod
    def serializer_class(self):
        """
        Selected by a request with any of its fields
        """


@define_hook
class SessionTypeHook(KolibriHook):
    """
    What a session records, such as a resource or a coach quiz. Each session has exactly one.
    """

    #: The subclass of SessionContextHook whose registered hooks this type can be opened from
    context_hook = None

    @property
    @abstractmethod
    def name(self):
        """
        The value of session_type in a request to start this type of session
        """

    @property
    @abstractmethod
    def serializer_class(self):
        """
        Its validated data is merged with the context's, and passed to the methods below
        """

    @property
    @abstractmethod
    def permission_classes(self):
        """
        DRF permission classes, checked when a session starts and on every update.
        has_object_permission is given the ContentSessionLog, which is unsaved at the start
        """

    @classmethod
    def for_name(cls, name):
        for hook in cls.registered_hooks:
            if hook.name == name:
                return hook
        return None

    @property
    def contexts(self):
        return [] if self.context_hook is None else self.context_hook.registered_hooks

    @abstractmethod
    def get_log_fields(self, validated_data):
        """
        :return: a dict of the content_id, channel_id and kind to log under
        """

    def reserves_content_id(self, content_id):
        """
        :return: True to refuse logged-in users a session of any other type with this content_id
        """
        return False

    def starts_over(self, validated_data):
        """
        :return: True to reset progress to zero, and not resume a complete MasteryLog
        """
        return False

    def get_mastery_criterion(self, user, validated_data):
        """
        :return: the mastery_criterion for a new MasteryLog, or None if this is not an assessment
        """
        return

    def filter_masterylogs(self, masterylogs, mastery_criterion):
        """
        :param masterylogs: the user's MasteryLogs for this content_id
        :return: those the session could resume, which can be none()
        """
        return masterylogs

    def get_mastery_level(self, mastery_criterion, previous_masterylog):
        """
        :param previous_masterylog: the last of the filtered MasteryLogs, or None
        """
        return random_mastery_level()

    def get_past_attempts(self, attemptlogs, mastery_criterion):
        """
        :param attemptlogs: the MasteryLog's attempts
        :return: those to send when a session starts
        """
        return attemptlogs

    def refuses_resume(self, masterylog):
        """
        Asked of every registered type, as sessions of different types can share a MasteryLog.

        :return: True to refuse a session of any type that would resume this MasteryLog
        """
        return False

    def refuses_update(self, masterylog):
        """
        Asked of every registered type, as sessions of different types can share a MasteryLog.

        :return: True to refuse an update from a session of any type to this MasteryLog
        """
        return False
