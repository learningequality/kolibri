import logging
from typing import ClassVar

from le_utils.constants import exercises
from morango.sync.operations import LocalOperation

from kolibri.core.auth.hooks import FacilityDataSyncHook
from kolibri.core.auth.sync_event_hook_utils import get_dataset_id
from kolibri.core.auth.sync_operations import KolibriSyncOperationMixin
from kolibri.core.content.hooks import ResourceContextHook
from kolibri.core.content.progress_tracking import ResourceSessionSerializer
from kolibri.core.content.tasks import enqueue_automatic_resource_import_if_needed
from kolibri.core.content.utils.content_request import incomplete_downloads_queryset
from kolibri.core.content.utils.content_request import process_metadata_import
from kolibri.core.content.utils.content_request import StorageCalculator
from kolibri.core.content.utils.content_request import synchronize_content_requests
from kolibri.core.content.utils.settings import automatic_download_enabled
from kolibri.core.device.models import DeviceStatus
from kolibri.core.device.models import LearnerDeviceStatus
from kolibri.core.device.utils import get_device_setting
from kolibri.core.discovery.hooks import NetworkLocationDiscoveryHook
from kolibri.core.logger.constants.exercise_attempts import MAPPING
from kolibri.core.logger.hooks import SessionTypeHook
from kolibri.core.logger.utils.mastery_level import random_mastery_level
from kolibri.plugins.hooks import register_hook

logger = logging.getLogger(__name__)


class ContentRequestsOperation(KolibriSyncOperationMixin, LocalOperation):
    """
    Generates `ContentRequest` models after a sync has completed
    """

    # this needs to be lower than the priority of `SingleUserLessonCleanupOperation` and
    # `SingleUserExamCleanupOperation`
    priority = 5

    def handle_initial(self, context):
        """
        :type context: morango.sync.context.LocalSessionContext
        """
        # only needs to synchronize requests when on receiving end of a sync
        self._assert(context.is_receiver)

        # either the device setting is enabled, or we haven't provisioned yet. If the device isn't
        # provisioned, we allow this because the default will be True after provisioning
        self._assert(automatic_download_enabled())

        dataset_id = get_dataset_id(context)
        logger.info("Processing content requests for synced dataset: %s", dataset_id)
        synchronize_content_requests(dataset_id, context.transfer_session)
        logger.info("Completed content requests for synced dataset: %s", dataset_id)
        return False


@register_hook
class ContentSyncHook(FacilityDataSyncHook):
    cleanup_operations: ClassVar[list] = [ContentRequestsOperation()]

    def post_transfer(
        self,
        dataset_id,
        local_is_single_user,
        remote_is_single_user,
        single_user_id,
        context,
    ):
        """
        Processes content import using the post_transfer hook, outside of the sync process, but
        between push and pulls (since this processes when receiving)
        """
        # only process upon receiving
        if not context.is_receiver or not automatic_download_enabled():
            return

        # process metadata import for new requests without metadata
        incomplete_downloads = incomplete_downloads_queryset()
        incomplete_downloads_without_metadata = incomplete_downloads.filter(
            has_metadata=False,
        )
        if incomplete_downloads_without_metadata.exists():
            process_metadata_import(incomplete_downloads_without_metadata)

        calc = StorageCalculator(incomplete_downloads)
        if local_is_single_user and not calc.is_space_sufficient():
            LearnerDeviceStatus.save_learner_status(
                single_user_id, DeviceStatus.InsufficientStorage
            )

        enqueue_automatic_resource_import_if_needed()


@register_hook
class NetworkDiscoveryForAutomaticResourceImportHook(NetworkLocationDiscoveryHook):
    """
    Trigger automatic resource import when a new Kolibri instance is discovered, but only if
    the local and remote devices are not a subset of the users device. If we're a SoUD, then
    we would trigger automatic syncing which would trigger automatic resource import anyway
    (see above hook).
    """

    def on_connect(self, network_location):
        """
        :type network_location: kolibri.core.discovery.models.NetworkLocation
        """
        if (
            not get_device_setting("subset_of_users_device")
            and not network_location.subset_of_users_device
        ):
            enqueue_automatic_resource_import_if_needed(
                instance_id=network_location.instance_id
            )


@register_hook
class ResourceSessionType(SessionTypeHook):
    name = "resource"
    context_hook = ResourceContextHook
    serializer_class = ResourceSessionSerializer
    permission_classes = ()

    def get_log_fields(self, validated_data):
        return {
            "content_id": validated_data["content_id"],
            "channel_id": validated_data["channel_id"],
            "kind": validated_data["kind"],
        }

    def starts_over(self, validated_data):
        return validated_data["repeat"]

    def get_mastery_criterion(self, user, validated_data):
        return validated_data.get("mastery_model")

    def filter_masterylogs(self, masterylogs, mastery_criterion):
        # Just in case there is an exercise that might have the same content_id
        # and hence the same SummaryLog as a practice quiz, we filter masterylogs
        # here by whether they have a negative mastery_level or not, depending
        # on whether this is a quiz or an exercise.
        if mastery_criterion["type"] == exercises.QUIZ:
            masterylogs = masterylogs.filter(mastery_level__lt=0)
        else:
            masterylogs = masterylogs.filter(mastery_level__gt=0)
        return masterylogs.exclude_pre_post_tests()

    def get_mastery_level(self, mastery_criterion, previous_masterylog):
        if mastery_criterion["type"] == exercises.QUIZ:
            return random_mastery_level()
        return (
            previous_masterylog.mastery_level + 1
            if previous_masterylog is not None
            else 1
        )

    def get_past_attempts(self, attemptlogs, mastery_criterion):
        # get the first x logs depending on the exercise type
        exercise_type = mastery_criterion.get("type")
        if exercise_type == exercises.QUIZ:
            return attemptlogs
        attemptlogs = attemptlogs.order_by("-start_timestamp")
        if exercise_type == exercises.M_OF_N:
            return attemptlogs[: mastery_criterion["n"]]
        return attemptlogs[: MAPPING.get(exercise_type, 10)]
