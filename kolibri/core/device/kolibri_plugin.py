import time
from typing import ClassVar

from django.db.models import OuterRef
from django.db.models import Subquery
from magicbus.plugins import SimplePlugin

from kolibri.core.auth.hooks import FacilityDataSyncHook
from kolibri.core.auth.models import FacilityUser
from kolibri.core.auth.sync_event_hook_utils import get_dataset_id
from kolibri.core.auth.sync_event_hook_utils import get_user_id_for_single_user_sync
from kolibri.core.auth.sync_operations import KolibriVersionedSyncOperation
from kolibri.core.device.hooks import GetOSUserHook
from kolibri.core.device.login_tokens import login_tokens
from kolibri.core.device.models import DeviceSettings
from kolibri.core.device.models import LearnerDeviceStatus
from kolibri.core.device.models import SyncQueue
from kolibri.core.device.models import SyncQueueStatus
from kolibri.core.device.tasks import warm_cached_views
from kolibri.core.utils.lock import retry_on_db_lock
from kolibri.plugins.hooks import register_hook
from kolibri.utils.server.hooks import KolibriProcessHook


class CacheGenerationPlugin(SimplePlugin):
    def START(self):
        DeviceSettings.rotate_cache_generation()

    # Before the START handlers that serve pages.
    START.priority = 40

    def RUN(self):
        # Pages rendered during START can carry a zip content port of 0,
        # as the PID file holds the configured port until the zip server binds.
        DeviceSettings.rotate_cache_generation()
        warm_cached_views.enqueue_if_not()


@register_hook
class CacheGenerationProcessHook(KolibriProcessHook):
    MagicBusPluginClass = CacheGenerationPlugin


@register_hook
class SyncQueueStatusHook(FacilityDataSyncHook):
    @retry_on_db_lock
    def pre_transfer(
        self,
        dataset_id,
        local_is_single_user,
        remote_is_single_user,
        single_user_id,
        context,
    ):
        # if we're about to do a single user sync, update SyncQueue status accordingly
        if context.sync_session and single_user_id is not None:
            instance_id = (
                context.sync_session.client_instance_id
                if context.is_server
                else context.sync_session.server_instance_id
            )
            SyncQueue.objects.update_or_create(
                user_id=single_user_id,
                instance_id=instance_id,
                defaults={
                    "status": SyncQueueStatus.Syncing,
                    "sync_session_id": context.sync_session.id,
                    "updated": time.time(),
                },
            )

    @retry_on_db_lock
    def post_transfer(
        self,
        dataset_id,
        local_is_single_user,
        remote_is_single_user,
        single_user_id,
        context,
    ):
        # if we're concluding a single user sync, update SyncQueue status accordingly
        if context.sync_session and single_user_id is not None:
            instance_id = (
                context.sync_session.client_instance_id
                if context.is_server
                else context.sync_session.server_instance_id
            )
            if FacilityUser.all_objects.filter(id=single_user_id).exists():
                # user still exists, mark as pending
                SyncQueue.objects.update_or_create(
                    user_id=single_user_id,
                    instance_id=instance_id,
                    defaults={
                        "status": SyncQueueStatus.Pending,
                        "updated": time.time(),
                        "last_sync": time.time(),
                    },
                )
            else:
                # user has been deleted, remove from sync queue for all instances
                SyncQueue.objects.filter(user_id=single_user_id).delete()


class LearnerDeviceStatusOperation(KolibriVersionedSyncOperation):
    version = "0.16.2"

    def downgrade(self, context):
        """
        Delete LearnerDeviceStatus records that might cause an issue when syncing to a previous version.
        Downgrade only runs when the context is the producer (not the receiver) of the data.
        For the server in a sync operation, this is when the pull is active, for the client, when a push is active.
        For a single user sync, delete any learner device statuses associated with the single user.
        For a facility sync, delete all learner device statuses for the facility.
        :type context: morango.sync.context.LocalSessionContext
        """
        # get the user_id for the single user sync
        # if it's not a single user sync, this will be None
        user_id = get_user_id_for_single_user_sync(context)

        if user_id is not None:
            # get the instance_id of the client instance
            # as for a single learner sync, the client is the one that we care about the sync status of
            instance_id = context.sync_session.client_instance_id
            LearnerDeviceStatus.objects.exclude(instance_id=instance_id).filter(
                user=user_id
            ).delete()
        else:
            dataset_id = get_dataset_id(context)
            # Delete all but the most recent syncs per user for this dataset
            # As this is a full facility sync, this won't, by itself, be creating any new records
            # for learner device status, so we should just preserve as much information as we can
            # while avoiding syncing records that might break older versions.
            LearnerDeviceStatus.objects.filter(user__dataset_id=dataset_id).exclude(
                id=Subquery(
                    LearnerDeviceStatus.objects.filter(user_id=OuterRef("user_id"))
                    .order_by("-updated_at")
                    .values("id")[:1]
                ),
            ).delete()


@register_hook
class LearnerDeviceStatusHook(FacilityDataSyncHook):
    initializing_operations: ClassVar[list] = [LearnerDeviceStatusOperation()]


@register_hook(as_default=True)
class LoginTokenGetOSUserHook(GetOSUserHook):
    def get_os_user(self, auth_token):
        return login_tokens.get_os_user(auth_token)
