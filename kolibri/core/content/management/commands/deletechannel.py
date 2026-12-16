import logging

from django.core.management.base import BaseCommand
from django.core.management.base import CommandError

from kolibri.core.content.utils.content_delete import delete_content
from kolibri.utils.uuids import uuid_arg

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    def add_arguments(self, parser):
        parser.add_argument("channel_id", type=uuid_arg)

    def handle(self, *args, **options):
        channel_id = options["channel_id"]
        try:
            delete_content(
                channel_id=channel_id,
                node_ids=None,
                exclude_node_ids=None,
                force_delete=False,
            )
        except KeyError as e:
            raise CommandError(e.args[0]) from e
