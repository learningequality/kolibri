import logging
import uuid
from collections import defaultdict
from collections import deque
from datetime import timedelta
from itertools import chain
from urllib.parse import urlencode

from django.db.models import BigIntegerField
from django.db.models import BooleanField
from django.db.models import Case
from django.db.models import Exists
from django.db.models import IntegerField
from django.db.models import OuterRef
from django.db.models import Q
from django.db.models import Subquery
from django.db.models import Sum
from django.db.models import Value
from django.db.models import When
from django.db.models.expressions import CombinedExpression
from django.db.models.functions import Coalesce
from le_utils.constants import content_kinds
from morango.models.core import SyncSession

from kolibri.core.auth.models import Facility
from kolibri.core.auth.models import FacilityUser
from kolibri.core.content.constants.schema_versions import CONTENT_SCHEMA_VERSION
from kolibri.core.content.errors import InsufficientStorageSpaceError
from kolibri.core.content.models import ChannelMetadata
from kolibri.core.content.models import ContentDownloadRequest
from kolibri.core.content.models import ContentNode
from kolibri.core.content.models import ContentRemovalRequest
from kolibri.core.content.models import ContentRequest
from kolibri.core.content.models import ContentRequestPriority
from kolibri.core.content.models import ContentRequestReason
from kolibri.core.content.models import ContentRequestStatus
from kolibri.core.content.models import File
from kolibri.core.content.utils.assignment import ContentAssignment
from kolibri.core.content.utils.assignment import ContentAssignmentManager
from kolibri.core.content.utils.assignment import DeletedAssignment
from kolibri.core.content.utils.channel_import import import_channel_from_data
from kolibri.core.content.utils.file_availability import LocationError
from kolibri.core.content.utils.resource_import import (
    ContentDownloadRequestResourceImportManager,
)
from kolibri.core.content.utils.settings import allow_non_local_download
from kolibri.core.content.utils.settings import get_free_space_for_downloads
from kolibri.core.device.models import DeviceStatus
from kolibri.core.device.models import LearnerDeviceStatus
from kolibri.core.device.utils import get_device_setting
from kolibri.core.discovery.models import ConnectionStatus
from kolibri.core.discovery.models import NetworkLocation
from kolibri.core.discovery.utils.network.client import NetworkClient
from kolibri.core.discovery.utils.network.connections import capture_connection_state
from kolibri.core.discovery.utils.network.errors import NetworkClientError
from kolibri.core.discovery.utils.network.errors import NetworkLocationConnectionFailure
from kolibri.core.discovery.utils.network.errors import NetworkLocationNotFound
from kolibri.core.discovery.utils.network.errors import NetworkLocationResponseFailure
from kolibri.core.discovery.utils.network.errors import NetworkLocationResponseTimeout
from kolibri.core.discovery.well_known import CENTRAL_CONTENT_BASE_INSTANCE_ID
from kolibri.core.utils.urls import reverse_path
from kolibri.utils.conf import OPTIONS
from kolibri.utils.data import bytes_for_humans
from kolibri.utils.file_transfer import ChunkedFileDirectoryManager
from kolibri.utils.file_transfer import retry_import
from kolibri.utils.time_utils import local_now

logger = logging.getLogger(__name__)


# request statuses that signify incomplete requests
INCOMPLETE_STATUSES = [
    ContentRequestStatus.Failed,
    ContentRequestStatus.Pending,
]


def _uuid_to_hex(_uuid):
    return _uuid.hex if isinstance(_uuid, uuid.UUID) else uuid.UUID(_uuid).hex


def create_content_download_requests(facility, assignments, source_instance_id=None):
    """
    Creates sync-initiated content download requests and removes corresponding removals
    for a given set of assignments.

    :param facility: A Facility model instance
    :param assignments: A list of ContentAssignment objects
    :param source_instance_id: The UUID of the instance that most likely has the content
    """
    logger.info("Processing new content assignment requests")
    for assignment in assignments:
        related_removals = ContentRemovalRequest.objects.filter(
            reason=ContentRequestReason.SyncInitiated,
            source_model=assignment.source_model,
            source_id=assignment.source_id,
        )
        # delete any related removal requests
        related_removals.delete()

        logger.debug("Creating content download request for %s", assignment)
        obj, created = ContentDownloadRequest.objects.get_or_create(
            source_model=assignment.source_model,
            source_id=assignment.source_id,
            contentnode_id=assignment.contentnode_id,
            channel_version=assignment.channel_version,
            defaults={
                "facility_id": facility.id,
                "reason": ContentRequestReason.SyncInitiated,
                "status": ContentRequestStatus.Pending,
                "source_instance_id": source_instance_id,
                "metadata": assignment.metadata,
            },
        )
        if created:
            # compute the priority here to prevent having to compute this if we don't end up creating a request,
            # since this can be expensive to compute
            obj.priority = ContentAssignmentManager.get_content_download_priority(
                assignment
            )
            obj.save(update_fields=["priority"])


def _get_related_contentnode_ids_for_removal(assignment):
    """
    Returns IDs of descendant content nodes that should also be removed when an assignment
    is removed, based on the ``import_descendants`` flag stored in the assignment's metadata.

    :param assignment: A ContentAssignment or DeletedAssignment instance
    :return: A list of content node IDs for the descendants that should be removed,
            or an empty list if the assignment has no import_descendants flag or no matching node
    :rtype: list[str]
    """
    metadata = getattr(assignment, "metadata", None)
    import_descendants = (
        metadata.get("import_descendants", False) if metadata else False
    )
    if import_descendants:
        contentnode = ContentNode.objects.filter(id=assignment.contentnode_id).first()
        if contentnode:
            return list(contentnode.get_descendants().values_list("id", flat=True))
    return []


def create_content_removal_requests(facility, removable_assignments):
    """
    Creates sync-initiated content removal requests and removes corresponding downloads
    for a given set of assignments.

    :param facility: A Facility model instance
    :param removable_assignments: A list of ContentAssignment or DeletedAssignment objects
    """
    logger.info("Processing new content removal requests")
    for assignment in removable_assignments:
        related_downloads = ContentDownloadRequest.objects.filter(
            reason=ContentRequestReason.SyncInitiated,
            source_model=assignment.source_model,
            source_id=assignment.source_id,
        )
        if isinstance(assignment, DeletedAssignment):
            # for completed downloads, we'll go through contentnode_ids and add removals
            removed_contentnode_ids = list(
                related_downloads.values_list("contentnode_id", flat=True).distinct()
            )
        else:
            removed_contentnode_ids = [assignment.contentnode_id]

        removed_contentnode_ids.extend(
            _get_related_contentnode_ids_for_removal(assignment)
        )

        for contentnode_id in removed_contentnode_ids:
            logger.debug("Creating content removal request for %s", contentnode_id)
            ContentRemovalRequest.objects.get_or_create(
                defaults={
                    "facility_id": facility.id,
                    "reason": ContentRequestReason.SyncInitiated,
                    "status": ContentRequestStatus.Pending,
                },
                source_model=assignment.source_model,
                source_id=assignment.source_id,
                contentnode_id=contentnode_id,
            )

        # delete any related download requests
        related_downloads.delete()


def synchronize_content_requests(dataset_id, transfer_session=None):
    """
    Synchronizes content download and removal requests with models that dictate assignment, like
    Lessons and Exams. Any model that attaches the `ContentAssignmentManager` will allow this.

    :param dataset_id: The UUID of the dataset
    :type dataset_id: str
    :param transfer_session: The sync's transfer session model, if available
    :type transfer_session: morango.models.core.TransferSession|None
    """
    facility = Facility.objects.get(dataset_id=dataset_id)

    if transfer_session is None and dataset_id is None:
        raise ValueError("Either dataset_id or transfer_session_id is required")

    # transfer_session_id takes precedence over dataset_id, since it's more specific
    # (a transfer session should only affect one dataset)
    find_kwargs = {}
    if transfer_session:
        find_kwargs.update(transfer_session_id=transfer_session.id)
    else:
        find_kwargs.update(dataset_id=dataset_id)

    assignments = ContentAssignmentManager.find_all_downloadable_assignments(
        **find_kwargs
    )
    removable_assignments = ContentAssignmentManager.find_all_removable_assignments(
        **find_kwargs
    )

    # if we have a transfer session, we can use it to determine the source instance ID, which
    # will be used to determine the preferred network locations, as it's the most likely
    # place to find the content
    source_instance_id = None
    if transfer_session:
        sync_session = transfer_session.sync_session
        # this is only invoked with a transfer session when *receiving* data,
        # so we can use the push/pull direction to determine the source instance ID
        source_instance_id = (
            sync_session.client_instance_id
            if transfer_session.push
            else sync_session.server_instance_id
        )

    # process removals first
    create_content_removal_requests(facility, removable_assignments)
    synchronize_download_requests(
        facility,
        ContentAssignmentManager.find_all_downloadable_sources(**find_kwargs),
        assignments,
        source_instance_id=source_instance_id,
    )


def synchronize_download_requests(
    facility, sources, assignments, source_instance_id=None
):
    """
    :param sources: (source_model, source_id) tuples of every source the assignments came from
    """
    assignments = list(assignments)
    create_content_download_requests(
        facility, assignments, source_instance_id=source_instance_id
    )
    _delete_unassigned_incomplete_downloads(sources, assignments)


def delete_unassigned_incomplete_downloads(dataset_id):
    _delete_unassigned_incomplete_downloads(
        ContentAssignmentManager.find_all_downloadable_sources(dataset_id=dataset_id),
        ContentAssignmentManager.find_all_downloadable_assignments(
            dataset_id=dataset_id
        ),
    )


def _assigned_descendant_ids(assignments, contentnode_ids):
    """
    :return: None while any assigned course node is missing locally or below its assigned
        channel version
    """
    course_assignments = [
        assignment
        for assignment in assignments
        if (assignment.metadata or {}).get("import_descendants", False)
    ]
    if not course_assignments:
        return set()
    course_nodes = ContentNode.objects.filter(
        id__inline_in=[assignment.contentnode_id for assignment in course_assignments]
    )
    local_course_versions = dict(
        course_nodes.annotate(
            channel_version=Subquery(
                ChannelMetadata.objects.filter(id=OuterRef("channel_id")).values(
                    "version"
                )[:1]
            )
        ).values_list("id", "channel_version")
    )
    for assignment in course_assignments:
        local_version = local_course_versions.get(
            _uuid_to_hex(assignment.contentnode_id)
        )
        if local_version is None or local_version < (assignment.channel_version or 0):
            return None
    return set(
        course_nodes.get_descendants(include_self=False)
        .filter(id__inline_in=contentnode_ids)
        .values_list("id", flat=True)
    )


def _incomplete_sync_downloads(source_model, **source_filters):
    return ContentDownloadRequest.objects.filter(
        reason=ContentRequestReason.SyncInitiated,
        status__in=INCOMPLETE_STATUSES,
        source_model=source_model,
        **source_filters,
    )


def _delete_unassigned_incomplete_downloads(sources, assignments):
    assignments_by_source = defaultdict(list)
    for assignment in assignments:
        assignments_by_source[
            (assignment.source_model, _uuid_to_hex(assignment.source_id))
        ].append(assignment)
    source_ids_by_model = defaultdict(list)
    for source_model, source_id in sources:
        source_ids_by_model[source_model].append(source_id)
    downloads_by_source = defaultdict(list)
    for source_model, source_ids in source_ids_by_model.items():
        for download_id, source_id, contentnode_id, channel_version in (
            _incomplete_sync_downloads(source_model, source_id__inline_in=source_ids)
        ).values_list("id", "source_id", "contentnode_id", "channel_version"):
            downloads_by_source[(source_model, _uuid_to_hex(source_id))].append(
                (download_id, _uuid_to_hex(contentnode_id), channel_version)
            )
    unassigned_ids = []
    for source, source_downloads in downloads_by_source.items():
        source_assignments = assignments_by_source[source]
        assigned = {
            (_uuid_to_hex(assignment.contentnode_id), assignment.channel_version or 0)
            for assignment in source_assignments
        }
        candidates = [
            (download_id, contentnode_id, channel_version)
            for download_id, contentnode_id, channel_version in source_downloads
            if (contentnode_id, channel_version or 0) not in assigned
        ]
        if not candidates:
            continue
        descendant_ids = _assigned_descendant_ids(
            source_assignments, [contentnode_id for _, contentnode_id, _ in candidates]
        )
        for download_id, contentnode_id, channel_version in candidates:
            possible_descendant = (
                channel_version is None
                if descendant_ids is None
                else contentnode_id in descendant_ids
            )
            if not possible_descendant:
                unassigned_ids.append(download_id)
    if unassigned_ids:
        ContentDownloadRequest.objects.filter(id__inline_in=unassigned_ids).delete()


class PreferredDevices:
    """
    A class that produces a generator returning preferred network locations (devices), given a list
    of instance IDs, and a filter for the version of Kolibri running on the server.

    The instance IDs are used to filter the devices, and only those devices that are available and
    possibly matching the version filter are returned.
    """

    def __init__(self, instance_ids, version_filter=None, filters=None):
        """
        :param instance_ids: A list or iterator of instance IDs to filter by
        :param version_filter: A version filter to apply to the network locations
        :param filters: Additional filters to apply to the network locations
        """
        self.instance_ids = instance_ids
        self._version_filter = version_filter
        self._filters = filters or {}

    @classmethod
    def build_from_sync_sessions(
        cls, version_filter=None, filters=None, exclude_instance_ids=()
    ):
        """
        Build a PreferredNetworkLocations object from recent sync sessions

        :param version_filter: A version filter to apply to the network locations
        :param filters: Additional filters to apply to the network locations
        :return: A PreferredNetworkLocations object
        """
        filters = filters or {}
        # only include devices that are not a subset of the user's device
        filters.update(subset_of_users_device=False)
        excluded = {_uuid_to_hex(i) for i in exclude_instance_ids if i}
        instance_ids = list(
            {
                _uuid_to_hex(instance_id)
                for instance_id in SyncSession.objects.order_by(
                    "-last_activity_timestamp"
                )
                .values_list("server_instance_id", flat=True)
                .distinct()
                if instance_id
            }
            - excluded
        )
        return cls(
            instance_ids,
            version_filter=version_filter,
            filters=filters,
        )

    def _get_and_validate_peer(self, instance_id):
        """
        Get a peer by instance ID, and validate that it is available and matches the version filter
        :param instance_id: A UUID or hex string representing the instance ID
        :type instance_id: str|UUID
        :return: The NetworkLocation object, or None if it is not available or does not match the
                 validation conditions
        """
        peer = (
            NetworkLocation.objects.annotate(
                okay=Case(
                    When(
                        connection_status=ConnectionStatus.Okay,
                        then=Value(True),
                    ),
                    default=Value(False),
                    output_field=BooleanField(),
                ),
            )
            .order_by("-okay")
            .filter(instance_id=_uuid_to_hex(instance_id), **self._filters)
            .first()
        )

        if not peer:
            return None

        # if we're on a metered connection, we only want to download from local peers
        if not peer.is_local and not allow_non_local_download():
            logger.debug(
                "Non-local peer %s excluded when using metered connection", instance_id
            )
            return None
        # ensure peer is available, unless it's Studio
        if (
            instance_id != CENTRAL_CONTENT_BASE_INSTANCE_ID
            and peer.connection_status != ConnectionStatus.Okay
        ):
            logger.debug("Peer %s is not available", instance_id)
            return None
        # ensure version is applicable according to filter
        if self._version_filter is not None and not peer.matches_version(
            self._version_filter
        ):
            logger.debug("Peer %s does not match version filter", instance_id)
            return None
        return peer

    def __iter__(self):
        """
        Iterate over the network locations, yielding one at a time
        :return: The network location object yielded
        :rtype: Generator<NetworkLocation>
        """
        for instance_id in self.instance_ids:
            # if null, skip
            if not instance_id:
                continue
            peer = self._get_and_validate_peer(instance_id)
            if peer:
                # yield resulting peer
                yield peer


class PreferredDevicesWithClient(PreferredDevices):
    """
    A class that produces a generator that returns preferred network locations (devices) and
    individual network clients for each, given a list of instance IDs, and a filter for the version
    of Kolibri.
    """

    def __iter__(self):
        """
        Iterate over the network locations, yielding the network location and a network client
        :rtype: Generator<(NetworkLocation, NetworkClient)>
        """
        for peer in super().__iter__():
            # during processing, if there's a critical failure in making requests to the peer,
            # this will capture those errors, and obviously the raising of exceptions
            # will interrupt processing
            with capture_connection_state(peer):
                with NetworkClient.build_from_network_location(peer) as client:
                    # test connection
                    client.connect()
                    yield (peer, client)


def _total_size(*querysets):
    """
    :type querysets: django.db.models.QuerySet[]
    :return: int
    """
    total_size = 0
    for queryset in querysets:
        total_size += (
            queryset.aggregate(sum_size=Sum("total_size")).get("sum_size", 0) or 0
        )
    return total_size


def _node_total_size(contentnode_id, thumbnail=False, available=False):
    """
    Returns a subquery to determine the total size of needed files not yet imported
    :param contentnode_id: A contentnode ID or OuterRef to ID field
    :param thumbnail: Whether to filter on thumbnails
    :param available: Whether to filter on available files
    """
    filters = {}
    if thumbnail:
        filters["thumbnail"] = True
        filters["supplementary"] = True

    return Coalesce(
        Subquery(
            File.objects.filter(
                contentnode_id=contentnode_id,
                local_file__available=available,
                **filters,
            )
            .values(
                _no_group_by=Value(0)
            )  # dummy value to allow aggregation, without group by
            .annotate(total_size=Sum("local_file__file_size"))
            .values("total_size")
            .order_by(),
            output_field=BigIntegerField(),
        ),
        Value(0),
        output_field=BigIntegerField(),
    )


def _total_size_annotation(available=False):
    """
    Returns a subquery to determine the total size of needed files not yet imported
    """
    # we check the parent and the node itself, since we'll generally want to import the parent
    # topic/folder for the resource, and it may have thumbnails
    return CombinedExpression(
        # the requested node's size
        _node_total_size(OuterRef("contentnode_id"), available=available),
        "+",
        # the requested node's parent's size
        Coalesce(
            Subquery(
                ContentNode.objects.filter(id=OuterRef("contentnode_id"))
                .values(
                    _no_group_by=Value(0)
                )  # dummy value to allow aggregation, without group by
                .annotate(
                    parent_total_size=_node_total_size(
                        OuterRef("parent_id"),
                        thumbnail=True,
                        available=available,
                    )
                )
                .values("parent_total_size"),
                output_field=BigIntegerField(),
            ),
            Value(0),
            output_field=BigIntegerField(),
        ),
        output_field=BigIntegerField(),
    )


def retry_due():
    return Q(retry_after__isnull=True) | Q(retry_after__lte=local_now())


def incomplete_downloads_queryset():
    """
    Returns a queryset used to determine the incomplete downloads, with and without metadata, as
    well as the total import size if it does have metadata
    """
    qs = (
        ContentDownloadRequest.objects.filter(
            retry_due(), status__in=INCOMPLETE_STATUSES
        )
        .order_by("priority", "requested_at")
        .annotate(
            has_metadata=Exists(
                ContentNode.objects.filter(pk=OuterRef("contentnode_id"))
            ),
            total_size=_total_size_annotation(),
            is_learner_download=Case(
                When(
                    source_model=FacilityUser.morango_model_name,
                    then=Exists(
                        FacilityUser.objects.filter(
                            id=OuterRef("source_id"),
                            roles__isnull=True,
                        )
                    ),
                ),
                default=Value(False),
                output_field=BooleanField(),
            ),
        )
    )
    # if we're not allowing learner downloads, filter them out
    if not get_device_setting("allow_learner_download_resources"):
        qs = qs.exclude(is_learner_download=True)
    return qs


def _downloads_needing_metadata_import_queryset(incomplete_downloads):
    """
    Returns a queryset of incomplete downloads that need metadata import, either because they don't have metadata
    or because their channel version is greater than the currently imported channel version
    """

    channel_version_in_db = Subquery(
        ChannelMetadata.objects.filter(
            id=Subquery(
                ContentNode.objects.filter(
                    pk=OuterRef(OuterRef("contentnode_id"))
                ).values("channel_id")[:1]
            )
        ).values("version")[:1],
        output_field=IntegerField(),
    )

    return incomplete_downloads.filter(
        Q(has_metadata=False)
        | Q(
            channel_version__isnull=False,
            channel_version__gt=channel_version_in_db,
        )
    )


def completed_downloads_queryset():
    """
    Returns a queryset used to determine the completed downloads, with and without metadata, as
    well as the total import size if it does have metadata
    """
    return (
        ContentDownloadRequest.objects.filter(status=ContentRequestStatus.Completed)
        .order_by("requested_at")
        .annotate(
            has_metadata=Exists(
                ContentNode.objects.filter(pk=OuterRef("contentnode_id"))
            ),
            total_size=_total_size_annotation(available=True),
        )
    )


class InsufficientStorage(Exception):
    """
    Dedicated exception with which we can halt content request processing for insufficient storage
    """


class NoPeerAvailable(Exception):
    """
    Dedicated exception with which we can halt content request processing when we don't have a peer
    """


class AlreadyAvailable(Exception):
    """
    Dedicated exception with which we can halt content request processing when we detect
    that the content is already available
    """


def _create_related_download_requests_if_needed(incomplete_downloads):
    """
    Creates download requests for the descendants of any incomplete download whose metadata
    has ``import_descendants`` set to True (e.g. course nodes).

    After metadata has been imported, the local ``ContentNode`` tree is available, so we
    can resolve the actual descendant IDs and create individual `ContentDownloadRequest` entries
    for each one.

    :param incomplete_downloads: A queryset of pending `ContentDownloadRequest` instances
    :type incomplete_downloads: django.db.models.QuerySet
    """
    contentnodes_map = {}
    for contentnode in ContentNode.objects.filter(
        id__in=incomplete_downloads.values_list("contentnode_id", flat=True)
    ):
        contentnodes_map[contentnode.id] = contentnode

    for download_request in incomplete_downloads:
        contentnode = contentnodes_map.get(download_request.contentnode_id)
        if not contentnode:
            continue

        import_descendants = (
            download_request.metadata.get("import_descendants", False)
            if download_request.metadata
            else False
        )
        if import_descendants:
            course_descendants = contentnode.get_descendants()
            derived_assignments = [
                ContentAssignment(
                    contentnode_id=descendant.id,
                    source_model=download_request.source_model,
                    source_id=download_request.source_id,
                    # Include everything but import_descendants in the metadata, since that's only
                    # relevant for the original request
                    metadata={
                        key: value
                        for key, value in (download_request.metadata or {}).items()
                        if key != "import_descendants"
                    },
                )
                for descendant in course_descendants
            ]

            create_content_download_requests(
                download_request.facility,
                derived_assignments,
                source_instance_id=download_request.source_instance_id,
            )
            if download_request.reason == ContentRequestReason.SyncInitiated:
                _delete_removed_course_descendant_downloads(
                    download_request, course_descendants
                )


def _delete_removed_course_descendant_downloads(course_download, course_descendants):
    _incomplete_sync_downloads(
        course_download.source_model,
        source_id=course_download.source_id,
        channel_version__isnull=True,
    ).exclude(contentnode_id=course_download.contentnode_id).exclude(
        contentnode_id__in=course_descendants.values("id")
    ).delete()


def process_content_requests():
    """
    Wrapper around the processing of content requests to capture errors
    """
    logger.debug("Processing content requests")
    incomplete_downloads = incomplete_downloads_queryset()

    downloads_needing_metadata_import = _downloads_needing_metadata_import_queryset(
        incomplete_downloads
    )

    if downloads_needing_metadata_import.exists():
        logger.debug("Attempting to import missing metadata before content import")
        process_metadata_import(downloads_needing_metadata_import)

    _create_related_download_requests_if_needed(incomplete_downloads)

    # Must run after the derived descendant downloads exist: a removal only survives
    # `incomplete_removals_queryset` while no other source still downloads the node.
    process_content_removal_requests(
        incomplete_removals_queryset().filter(reason=ContentRequestReason.SyncInitiated)
    )

    try:
        logger.debug("Starting automated import of content")
        _process_content_requests(incomplete_downloads)
        # must have completed downloads, we can clear any 'InsufficientStorage' statuses
        LearnerDeviceStatus.clear_statuses()
    except InsufficientStorage:
        logger.warning("Insufficient storage detected during automated import")

        LearnerDeviceStatus.save_statuses(DeviceStatus.InsufficientStorage)
    except NoPeerAvailable:
        logger.warning("No peer available during automated import")


def _merge_import_metadata(metadata_list):
    """
    import_metadata is a dictionary with keys for each model being imported,
    and values that are lists of metadata for each instance of that model. This
    function concatenates the lists for each model across multiple import_metadata dictionaries,
    and return a single import_metadata with all lists concatenated.

    :type metadata_list: list[dict]
    :rtype: dict
    """
    merged_metadata = {}

    for metadata in metadata_list:
        if type(metadata) is not dict:
            continue

        for model_name, model_data in metadata.items():
            if type(model_data) is list:
                if model_name not in merged_metadata:
                    merged_metadata[model_name] = []
                merged_metadata[model_name].extend(model_data)

            # for simple fields, we can just take the first one we see, since they should all be the same
            elif (
                isinstance(model_data, (str, int, bool))
                and model_name not in merged_metadata
            ):
                merged_metadata[model_name] = model_data

    return merged_metadata


MAX_NODES_PER_REQUEST = 10

_RETRY_BACKOFF_BASE = timedelta(hours=1)
_RETRY_BACKOFF_MAX = timedelta(days=7)

_SCHEMA_VERSION_TOO_HIGH = "Schema version is too high"

_PEER_UNREACHABLE_ERRORS = (
    NetworkLocationConnectionFailure,
    NetworkLocationNotFound,
    NetworkLocationResponseTimeout,
)


class _PeerUnreachable(Exception):
    pass


def _peer_unreachable(error):
    if isinstance(error, NetworkLocationResponseFailure):
        return retry_import(error.__cause__)
    return isinstance(error, _PEER_UNREACHABLE_ERRORS) or retry_import(error)


def _retry_after(failure_count):
    return local_now() + _RETRY_BACKOFF_BASE * min(
        2 ** (failure_count - 1), _RETRY_BACKOFF_MAX // _RETRY_BACKOFF_BASE
    )


def _record_failure(download_request):
    download_request.failure_count += 1
    download_request.retry_after = _retry_after(download_request.failure_count)


def _record_failures(downloads):
    failure_counts = (
        downloads.order_by("-failure_count")
        .values_list("failure_count", flat=True)
        .distinct()
    )
    for failure_count in list(failure_counts):
        downloads.filter(failure_count=failure_count).update(
            failure_count=failure_count + 1,
            retry_after=_retry_after(failure_count + 1),
        )


def _schema_version_too_high(error):
    """
    :type error: NetworkLocationResponseFailure
    :rtype: bool
    """
    return (
        error.response is not None
        and error.response.status_code == 400
        and _SCHEMA_VERSION_TOO_HIGH in error.response.text
    )


def request_import_metadata(client, url_path):
    """
    GETs import metadata at our schema version. A peer whose maximum is lower
    answers 400 "too high"; retry without ``schema_version`` to get the peer's
    default.

    :type client: NetworkClient
    :type url_path: str
    :rtype: requests.Response
    """
    try:
        return client.get(
            url_path + "?" + urlencode({"schema_version": CONTENT_SCHEMA_VERSION})
        )
    except NetworkLocationResponseFailure as e:
        if not _schema_version_too_high(e):
            raise
    return client.get(url_path)


def _get_import_metadata(client, download, schema_version=CONTENT_SCHEMA_VERSION):
    """
    Fetches import metadata for a single content node from a remote peer.

    When the download carries ``import_descendants`` in its metadata, the
    ``descendants=true`` filter is added to the request.  The endpoint then
    returns both ancestors and descendants together and may paginate the
    response; this function follows pagination until all pages are collected
    and merges them into a single dict. Only the first request negotiates the
    schema version; the server's ``more`` params carry it to later pages.

    The metadata is ``None`` when the remote peer responds with a 4xx error
    (e.g. 404 — node not found on that peer), or, with ``import_descendants``,
    when it responds unpaginated.  Other network errors are re-raised.

    :param client: An active network client pointed at the remote peer
    :type client: NetworkClient
    :param download: The pending download request whose metadata should be imported
    :type download: ContentDownloadRequest
    :type schema_version: str|None
    :return: The metadata, and the schema version to request from this peer
        next time: ``None`` once it has answered "too high"
    :rtype: tuple[None|dict, str|None]
    """
    contentnode_id = download.contentnode_id
    import_descendants = (
        download.metadata.get("import_descendants", False)
        if download.metadata
        else False
    )

    base_url = reverse_path(
        "kolibri:core:importmetadata-detail", kwargs={"pk": contentnode_id}
    )

    params = {"max_results": MAX_NODES_PER_REQUEST}
    if import_descendants:
        params["descendants"] = "true"
    if schema_version is not None:
        params["schema_version"] = schema_version

    has_more = True
    more = None
    metadata_list = []

    while has_more:
        url_path = base_url + "?" + urlencode(more or params)
        try:
            json_response = client.get(url_path).json()
            # Studio and Kolibri <0.19.3 ignore max_results and descendants,
            # returning the ancestors' metadata unpaginated.
            if import_descendants and "results" not in json_response:
                logger.debug(
                    "Unpaginated metadata cannot include descendants: GET %s",
                    url_path,
                )
                return None, params.get("schema_version")
            metadata_list.append(json_response.get("results", json_response))
            more = json_response.get("more", None)
            has_more = more is not None
        except NetworkLocationResponseFailure as e:
            if not more and "schema_version" in params and _schema_version_too_high(e):
                del params["schema_version"]
                continue
            if e.response is not None and 400 <= e.response.status_code < 500:
                logger.debug(
                    "Metadata request failure: GET %s %s",
                    url_path,
                    e.response.status_code,
                )
                break
            raise e

    return _merge_import_metadata(metadata_list) or None, params.get("schema_version")


def _get_import_metadata_unless_unavailable(client, download, schema_version):
    try:
        return _get_import_metadata(client, download, schema_version=schema_version)
    except NetworkLocationResponseFailure as e:
        if _peer_unreachable(e):
            raise
        return None, schema_version


def _get_downloads_for_potential_removed_contentnodes(import_metadata):
    channel_metadata = import_metadata.get(ChannelMetadata._meta.db_table, [{}])[0]
    channel_id = channel_metadata.get("id", None)
    expected_channel_version = channel_metadata.get("version", None)
    if not channel_id or not expected_channel_version:
        return None

    currently_imported_channel_version = (
        ChannelMetadata.objects.filter(id=channel_id)
        .values_list("version", flat=True)
        .first()
    )

    if (
        currently_imported_channel_version is None
        or currently_imported_channel_version >= expected_channel_version
    ):
        return None

    return list(
        ContentDownloadRequest.objects.filter(
            contentnode_id__in=ContentNode.objects.filter(
                channel_id=channel_id
            ).values_list("id", flat=True)
        ).values_list("id", flat=True)
    )


def _import_metadata(client, downloads_needing_metadata_import):
    """
    Imports metadata for a queryset of downloads that need metadata imported, using a given network client.
    If the metadata import upgrades a channel (i.e. the current channel version is removed), then any downloads
    for contentnodes in that channel will be re-queued for metadata import, since the contentnodes may have changed.

    :type client: NetworkClient
    :param downloads_needing_metadata_import: a ContentDownloadRequest queryset
    :type downloads_needing_metadata_import: django.db.models.QuerySet
    :return: A boolean indicating whether all metadata was imported successfully
    """
    downloads_to_process = deque(downloads_needing_metadata_import)
    total_count = len(downloads_to_process)

    # quick exit, without log noise, if nothing to do
    if not total_count:
        logger.debug("No content metadata to import")
        return True

    processed_count = 0
    schema_version = CONTENT_SCHEMA_VERSION
    logger.info("Importing content metadata for %s nodes", total_count)
    while downloads_to_process:
        download = downloads_to_process.popleft()

        import_metadata, schema_version = _get_import_metadata_unless_unavailable(
            client, download, schema_version
        )

        # if the request 404'd, then we wouldn't have this data
        if import_metadata:
            processed_count += 1

            # In case of an upgrade, what downloads would be potentially removed?
            potential_removed_downloads = (
                _get_downloads_for_potential_removed_contentnodes(import_metadata)
            )

            import_ran, channel_upgraded = import_channel_from_data(
                import_metadata,
                cancel_check=False,
                partial=True,
                force_upgrade=True,
            )

            if channel_upgraded and potential_removed_downloads:
                queued_ids = {d.id for d in downloads_to_process}
                removed_downloads_qs = (
                    ContentDownloadRequest.objects.filter(
                        # Even if contentnode exists, consider it as a removed download if it's not available,
                        # so that we can then re-process it and update availability based on content on disk
                        ~Exists(
                            ContentNode.objects.filter(
                                pk=OuterRef("contentnode_id"), available=True
                            )
                        ),
                        id__in=potential_removed_downloads,
                    )
                    .exclude(id__in=queued_ids)
                    .annotate(
                        # has_metadata is used to determine whether we need to re-import metadata for this download
                        has_metadata=Exists(
                            ContentNode.objects.filter(pk=OuterRef("contentnode_id"))
                        )
                    )
                )

                # Re-queue any downloads that would be removed by the channel upgrade
                removed_downloads_qs.update(
                    status=ContentRequestStatus.Pending,
                    priority=ContentRequestPriority.CRITICAL,
                    failure_count=0,
                    retry_after=None,
                )
                removed_downloads = list(removed_downloads_qs)
                if removed_downloads:
                    logger.info(
                        "Queued %s downloads for re-import due to channel upgrade",
                        len(removed_downloads),
                    )
                    for d in removed_downloads:
                        logger.debug(
                            "Re-queuing download %s for contentnode %s due to channel upgrade",
                            d.id,
                            d.contentnode_id,
                        )
                    new_downloads_to_process = [
                        d for d in removed_downloads if not d.has_metadata
                    ]
                    downloads_to_process.extend(new_downloads_to_process)
                    total_count += len(new_downloads_to_process)

            if not import_ran:
                logger.warning(
                    "Import of content metadata for %s did not run",
                    download.contentnode_id,
                )

            if processed_count % 10 == 0:
                logger.info(
                    "Imported content metadata for %s out of %s nodes",
                    processed_count,
                    total_count,
                )
        else:
            logger.warning(
                "Failed to import content metadata for %s", download.contentnode_id
            )
    logger.info("Imported content metadata for %s nodes", processed_count)
    return total_count == processed_count


def _import_metadata_from_peer(peer, client, downloads):
    """
    :return: Whether all metadata was imported successfully, and the ids of ``downloads``
        the peer answered for
    """
    requested_ids = list(downloads.values_list("id", flat=True))
    try:
        is_complete = _import_metadata(client, downloads)
    except NetworkClientError as e:
        if not _peer_unreachable(e):
            raise
        logger.warning("Peer %s unreachable during metadata import", peer.id)
        return False, []
    return is_complete, requested_ids


def process_metadata_import(downloads_needing_metadata_import):
    """
    Processes metadata import for a queryset of downloads that need metadata imported.
    This includes downloads without a ContentNode (has_metadata=False) as well as
    downloads with a channel_version set, which require re-importing metadata because
    the channel was updated since the last import.

    :param downloads_needing_metadata_import: a ContentDownloadRequest queryset
    :type downloads_needing_metadata_import: django.db.models.QuerySet
    """
    preferred_instance_ids = list(
        downloads_needing_metadata_import.values_list("source_instance_id", flat=True)
        # Remove any ordering to ensure the distinct makes the list properly unique.
        .order_by()
        .distinct()
    )
    version_filter = ">=0.16.0"
    preferred_peers = PreferredDevicesWithClient(
        preferred_instance_ids, version_filter=version_filter
    )

    answered_ids = set()
    # first, try to import metadata from the preferred peers, filtering the requests
    # by the matching instance_id
    for peer, client in preferred_peers:
        _, peer_answered_ids = _import_metadata_from_peer(
            peer,
            client,
            downloads_needing_metadata_import.filter(
                source_instance_id=_uuid_to_hex(peer.instance_id),
            ),
        )
        answered_ids.update(peer_answered_ids)

    # if all downloads that need (re-)importing have been satisfied, stop early.
    if not downloads_needing_metadata_import.exists():
        return

    # otherwise, try to import metadata without filtering the requests by matching instance_id,
    # first from the same preferred peers, then by any fallback peers
    fallback_peers = PreferredDevicesWithClient.build_from_sync_sessions(
        version_filter=version_filter, exclude_instance_ids=preferred_instance_ids
    )
    for peer, client in chain(preferred_peers, fallback_peers):
        is_complete, peer_answered_ids = _import_metadata_from_peer(
            peer,
            client,
            downloads_needing_metadata_import.exclude(
                source_instance_id=_uuid_to_hex(peer.instance_id)
            ),
        )
        answered_ids.update(peer_answered_ids)
        # if we've completed the import, then we can stop
        if (
            is_complete
            and not downloads_needing_metadata_import.filter(
                has_metadata=False
            ).exists()
        ):
            break
    else:
        # if we haven't completed the import by this point, then we can log a warning
        unprocessed_count = downloads_needing_metadata_import.count()
        logger.info(
            "No acceptable peer device for importing content metadata for %s nodes",
            unprocessed_count,
        )

    _record_failures(
        downloads_needing_metadata_import.filter(
            has_metadata=False, id__inline_in=answered_ids
        )
    )


def incomplete_removals_queryset():
    """
    Produces a queryset of incomplete ContentRemovalRequests that are not admin imported and are
    applicable for removal (does not have another download request for the same content node)
    :return: A queryset of incomplete ContentRemovalRequests that are not admin imported
    :rtype: django.db.models.QuerySet
    """
    return (
        ContentRemovalRequest.objects.annotate(
            has_other_download=Exists(
                ContentDownloadRequest.objects.filter(
                    contentnode_id=OuterRef("contentnode_id")
                ).exclude(
                    # has a download that isn't from the same model
                    source_model=OuterRef("source_model"),
                    source_id=OuterRef("source_id"),
                )
            ),
            is_admin_imported=Exists(
                ContentNode.objects.filter(
                    id=OuterRef("contentnode_id"),
                    admin_imported=True,
                )
            ),
        )
        .filter(
            status__in=INCOMPLETE_STATUSES,
        )
        .exclude(
            # hoping using exclude creates SQL like `NOT EXISTS`
            Q(has_other_download=True) | Q(is_admin_imported=True)
        )
        .order_by("requested_at")
    )


def _process_content_requests(incomplete_downloads):
    """
    Processes content requests, both for downloading and removing content
    """

    calc = StorageCalculator(incomplete_downloads)

    incomplete_downloads_with_metadata = calc.incomplete_downloads.filter(
        has_metadata=True
    )

    # obtain the incomplete removals, that do not have an associated download
    # track failed so we can exclude them from the loop
    failed_ids = []
    has_processed_sync_removals = False
    has_processed_user_removals = False
    has_processed_user_downloads = False
    has_freed_space_in_stream_cache = False
    qs = incomplete_downloads_with_metadata.all()

    # loop while we have pending downloads
    while qs.exists():
        free_space = get_free_space_for_downloads(
            completed_size=_total_size(completed_downloads_queryset())
        )

        # grab the next request that will fit within current free space
        download_request = qs.filter(total_size__lte=free_space).first()

        if download_request is not None:
            if not process_download_request(download_request):
                failed_ids.append(download_request.id)
                qs = incomplete_downloads_with_metadata.exclude(id__in=failed_ids)
        else:
            logger.debug(
                "Did not find suitable download request for free space %s", free_space
            )
            if (
                not has_processed_sync_removals
                and calc.incomplete_sync_removals.exists()
            ):
                # process, then repeat
                has_processed_sync_removals = True
                logger.info("Processing sync-initiated content removal requests")
                process_content_removal_requests(calc.incomplete_sync_removals)
                continue
            if (
                not has_processed_user_removals
                and calc.incomplete_user_removals.exists()
            ):
                # process, then repeat
                has_processed_user_removals = True
                logger.info("Processing user-initiated content removal requests")
                process_content_removal_requests(calc.incomplete_user_removals)
                continue
            if (
                not has_processed_user_downloads
                and calc.complete_user_downloads.exists()
            ):
                # process, then repeat
                has_processed_user_downloads = True
                process_user_downloads_for_removal()
                continue
            if not has_freed_space_in_stream_cache:
                # try to clear space, then repeat
                has_freed_space_in_stream_cache = True
                chunked_file_manager = ChunkedFileDirectoryManager(
                    OPTIONS["Paths"]["CONTENT_DIR"]
                )
                chunked_file_manager.evict_files(
                    calc.get_additional_free_space_needed()
                )
                continue
            raise InsufficientStorage(
                f"Content download requests need {bytes_for_humans(_total_size(incomplete_downloads_with_metadata))} of free space"
            )


def process_download_request(download_request):
    """
    Processes a download request
    :type download_request: ContentDownloadRequest
    """
    logger.info(
        "Processing content import request for node %s", download_request.contentnode_id
    )
    # mark request as processing
    download_request.status = ContentRequestStatus.InProgress
    download_request.save()

    any_peer_answered = False
    try:
        # by this point we should have a ContentNode
        node = ContentNode.objects.get(pk=download_request.contentnode_id)
        if node.available:
            raise AlreadyAvailable(f"ContentNode {node.id} is already available")

        peer_sets = [
            # we do not need to filter by version, since content import should work for any
            PreferredDevices.build_from_sync_sessions(
                exclude_instance_ids=[download_request.source_instance_id]
            ),
        ]

        # prepend the preferred by source instance id, if it exists
        if download_request.source_instance_id:
            # we do not need to filter by version, since content import should work for any
            peer_sets.insert(
                0, PreferredDevices(instance_ids=[download_request.source_instance_id])
            )

        # we try to import from the source instance first
        for peer in chain(*peer_sets):
            try:
                imported = _process_download(download_request, node.channel_id, peer)
            except _PeerUnreachable:
                logger.warning("Peer %s unreachable during content import", peer.id)
                continue
            any_peer_answered = True
            if imported:
                # if we successfully imported, break out of the loop
                break
        else:
            if any_peer_answered:
                _record_failure(download_request)
            raise NoPeerAvailable(
                f"Unable to import {download_request.contentnode_id} from peers"
            )
    except AlreadyAvailable:
        # do nothing, since the content is already available
        logger.debug("Content already available, skipping import")
    except (NoPeerAvailable, InsufficientStorageSpaceError) as e:
        logger.warning("Content import failed: %s", e)
        download_request.status = ContentRequestStatus.Failed
        download_request.save()
        return False
    except Exception:
        logger.exception("Unexpected error during content import")
        download_request.status = ContentRequestStatus.Failed
        _record_failure(download_request)
        download_request.save()
        return False

    download_request.status = ContentRequestStatus.Completed
    download_request.failure_count = 0
    download_request.retry_after = None
    download_request.save()
    return True


def _process_download(download_request, channel_id, peer):
    """
    Processes an import for a download request
    :param download_request: The download request model instance
    :type download_request: ContentDownloadRequest
    :param channel_id: The channel id for the contentnode referenced by the download request
    :type channel_id: str
    :param peer: The peer to import from
    :type peer: NetworkLocation
    :return: True if the import was successful, False otherwise
    :rtype: bool
    """
    try:
        import_manager = ContentDownloadRequestResourceImportManager(
            channel_id,
            peer,
            download_request,
            fail_on_error=True,
        )
        _, count = import_manager.run()

        # re-raise if there's an exception
        if getattr(import_manager, "exception", None):
            raise import_manager.exception
        if not count or count == 0:
            logger.warning(
                "ContentNode files may not have imported successfully: %s",
                download_request.contentnode_id,
            )
            # if we have no count, we should try the next peer
            return False
        # without an exception, and non-zero count, we can assume the import was successful
        return True
    except InsufficientStorageSpaceError:
        raise
    except LocationError as e:
        if _peer_unreachable(e.__cause__):
            raise _PeerUnreachable from e
        # content not found on peer, try the next one
        return False
    except Exception as e:
        if _peer_unreachable(e):
            raise _PeerUnreachable from e
        # some other error occurred, log it and try the next peer
        logger.exception(e)
        return False


def process_user_downloads_for_removal():
    """
    Simplistic approach to removing user downloads, starting with largest and working down
    """
    user_downloads = (
        ContentDownloadRequest.objects.filter(
            reason=ContentRequestReason.UserInitiated,
            status=ContentRequestStatus.Completed,
        )
        .annotate(
            total_size=_total_size_annotation(available=True),
            has_other_download=Exists(
                ContentDownloadRequest.objects.filter(
                    contentnode_id=OuterRef("contentnode_id")
                ).exclude(
                    # has a download that isn't from the same model
                    source_model=OuterRef("source_model"),
                    source_id=OuterRef("source_id"),
                )
            ),
        )
        .exclude(
            has_other_download=True,
        )
    )

    # TODO: add more sophisticated logic for choosing which user downloads to remove, like based
    # off the user's interaction with the resource, e.g. complete status
    largest_user_download = user_downloads.order_by("-total_size").first()

    # All user downloads may have been excluded due to has_other_download
    if largest_user_download is None:
        return

    # adding this opposite of the user download request allows us to detect this situation
    # this removal request will be processed on the next loop
    ContentRemovalRequest.objects.update_or_create(
        source_model=largest_user_download.source_model,
        source_id=largest_user_download.source_id,
        contentnode_id=largest_user_download.contentnode_id,
        defaults={
            "facility_id": largest_user_download.facility_id,
            "reason": ContentRequestReason.SyncInitiated,
            "status": ContentRequestStatus.Pending,
        },
    )
    logger.info(
        "Added removal request for user download of %s",
        largest_user_download.contentnode_id,
    )


def _remove_corresponding_download_requests(removal_qs):
    """
    Removes any corresponding download requests for the given removal requests
    :param removal_qs: a ContentRemovalRequest queryset
    :type removal_qs: django.db.models.QuerySet
    """
    return (
        ContentDownloadRequest.objects.annotate(
            has_removal=Exists(
                # completed, same node, same requester (model+source), and requested before
                removal_qs.filter(
                    contentnode_id=OuterRef("contentnode_id"),
                    source_model=OuterRef("source_model"),
                    source_id=OuterRef("source_id"),
                    requested_at__gte=OuterRef("requested_at"),
                    status=ContentRequestStatus.Completed,
                )
            )
        )
        .filter(status=ContentRequestStatus.Completed, has_removal=True)
        .delete()
    )


def process_content_removal_requests(queryset):
    """
    Garbage collects content requests marked for removal (removed_at is not null)

    :param queryset: a ContentRemovalRequest queryset
    :type queryset: django.db.models.QuerySet
    """

    # Cycle: content_delete imports this module.
    from kolibri.core.content.utils.content_delete import delete_content  # noqa: PLC0415

    # exclude admin imported nodes
    removable_nodes = (
        ContentNode.objects.filter(
            id__in=queryset.values_list("contentnode_id", flat=True).distinct(),
            available=True,
        )
        .exclude(
            # could be null, so we exclude True instead of filtering False
            admin_imported=True,
        )
        .exclude(
            # `delete_content` expands a topic to every descendant, past the admin-imported
            # and still-downloaded exclusions. A removal names every node it covers anyway.
            kind=content_kinds.TOPIC,
        )
    )
    channel_ids = removable_nodes.values_list("channel_id", flat=True).distinct()

    for channel_id in channel_ids:
        # cast to list immediately to avoid issues with lazy evaluation
        contentnode_ids = list(
            removable_nodes.filter(channel_id=channel_id).values_list("id", flat=True)
        )
        # if we somehow have no contentnode_ids, skip, because the deletecontent command will
        # delete all content for the channel if no node ids are passed
        if not contentnode_ids:
            continue
        # queryset unfiltered by status
        channel_requests = ContentRemovalRequest.objects.filter(
            id__in=list(
                queryset.filter(contentnode_id__in=contentnode_ids).values_list(
                    "id", flat=True
                )
            ),
        )
        channel_requests.update(status=ContentRequestStatus.InProgress)
        try:
            delete_content(
                channel_id=channel_id,
                node_ids=contentnode_ids,
                exclude_node_ids=None,
                force_delete=False,
                ignore_admin_flags=True,
                update_content_requests=False,
            )
            # mark all as completed
            channel_requests.update(status=ContentRequestStatus.Completed)
            # finally, delete all corresponding download requests
            _remove_corresponding_download_requests(channel_requests)
        except Exception as e:
            logger.exception(e)
            channel_requests.update(status=ContentRequestStatus.Failed)

    # lastly, remove any downloads for those we're unable to process (admin imported) or are
    # already unavailable and update them completed
    remaining_pending = queryset.filter(status=ContentRequestStatus.Pending)
    _remove_corresponding_download_requests(remaining_pending)
    remaining_pending.update(status=ContentRequestStatus.Completed)


def propagate_contentnode_removal(contentnode_ids):
    """
    Deletes all learner initiated ContentRequests for the passed in contentnode_ids
    Matching learner initiated ContentRequests will be deleted - this means that if
    resources are deleted by an admin, we remove any associated learner initiated requests.
    Also updates the status of any COMPLETED non-learner initiated ContentDownloadRequests to PENDING
    """
    BATCH_SIZE = 250
    for i in range(0, len(contentnode_ids), BATCH_SIZE):
        batch = contentnode_ids[i : i + BATCH_SIZE]
        ContentRequest.objects.filter(
            contentnode_id__in=batch, reason=ContentRequestReason.UserInitiated
        ).delete()
        ContentDownloadRequest.objects.filter(
            contentnode_id__in=batch,
            status=ContentRequestStatus.Completed,
        ).exclude(reason=ContentRequestReason.UserInitiated).update(
            status=ContentRequestStatus.Pending
        )


class StorageCalculator:
    def __init__(self, incomplete_downloads_queryset):
        incomplete_removals = incomplete_removals_queryset()

        self.incomplete_downloads = incomplete_downloads_queryset
        self.incomplete_sync_removals = incomplete_removals.filter(
            reason=ContentRequestReason.SyncInitiated
        ).annotate(
            total_size=_total_size_annotation(available=True),
        )

        self.incomplete_user_removals = incomplete_removals.filter(
            reason=ContentRequestReason.UserInitiated
        ).annotate(
            total_size=_total_size_annotation(available=True),
        )

        self.complete_user_downloads = ContentDownloadRequest.objects.filter(
            status=ContentRequestStatus.Completed,
            reason=ContentRequestReason.UserInitiated,
        ).annotate(
            total_size=_total_size_annotation(available=True),
        )
        self.free_space = 0
        self.incomplete_downloads_size = 0

    def _calculate_space_available(self):
        self.incomplete_downloads_size = _total_size(self.incomplete_downloads)
        free_space = get_free_space_for_downloads(
            completed_size=_total_size(completed_downloads_queryset())
        )
        free_space += _total_size(self.incomplete_sync_removals)
        free_space += _total_size(self.incomplete_user_removals)
        free_space += _total_size(self.complete_user_downloads)

        self.free_space = free_space

    def is_space_sufficient(self):
        self._calculate_space_available()
        return self.free_space > self.incomplete_downloads_size

    def get_additional_free_space_needed(self):
        self._calculate_space_available()
        return self.incomplete_downloads_size - self.free_space
