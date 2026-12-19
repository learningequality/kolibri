import logging

from django.core.management.base import CommandError

from kolibri.core.content.utils.resource_export import DiskChannelResourceExportManager
from kolibri.core.tasks.management.base import AsyncCommand
from kolibri.utils.uuids import uuid_argument

logger = logging.getLogger(__name__)


class Command(AsyncCommand):
    def add_arguments(self, parser):
        parser.add_argument("channel_id", type=uuid_argument)
        parser.add_argument("destination", type=str)

    def handle_async(self, *args, **options):
        channel_id = options["channel_id"]
        destination = options["destination"]
        manager = DiskChannelResourceExportManager(
            channel_id,
            destination,
            export_channel_database=True,
            export_content=False,
        )
        try:
            manager.run()
        except FileNotFoundError as e:
            raise CommandError(
                f"Cannot export channel {channel_id}: {e.strerror}: {e.filename}"
            ) from e
