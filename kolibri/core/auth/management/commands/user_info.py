import json
import logging
import os

from django.core import serializers
from django.core.exceptions import ObjectDoesNotExist
from django.core.management.base import BaseCommand
from django.core.management.base import CommandError
from django.core.serializers.json import DjangoJSONEncoder
from django.db.models import Model

from kolibri.core.auth.models import FacilityUser
from kolibri.core.auth.viewsets.facility_user import FacilityUserSerializer

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "To allow administrators to comply with GDPR requests, this command dumps all associated data for a user to several files."

    def add_arguments(self, parser):
        parser.add_argument(
            "username", action="store", type=str, help="Username of user for data dump"
        )
        parser.add_argument(
            "--facility",
            action="store",
            type=str,
            help="Facility ID that user is associated with",
        )

    def handle(self, *args, **options):
        users = FacilityUser.objects.filter(username=options["username"])
        if options["facility"]:
            users = users.filter(facility_id=options["facility"])
        try:
            user = users.get()
        except FacilityUser.DoesNotExist as e:
            raise CommandError(
                "User with username `{username}` does not exist.".format(
                    username=options["username"]
                )
            ) from e
        except FacilityUser.MultipleObjectsReturned as e:
            raise CommandError(
                "There is more than one user on this device with the username `{username}`. "
                "Please specify the facility ID for this user with --facility.".format(
                    username=options["username"]
                )
            ) from e

        # create username directory to hold associated files
        cwd = os.getcwd()
        directory_location = os.path.join(cwd, user.username)
        if not os.path.isdir(directory_location):
            os.makedirs(directory_location)

        # write basic user data to file
        file_name = f"{user.username}.txt"
        file_location = os.path.join(directory_location, file_name)
        data = FacilityUserSerializer(user).data
        logger.info("Writing user data to %s...", file_location)
        with open(file_location, "w", encoding="utf-8") as outfile:
            json.dump(data, outfile, sort_keys=True, indent=4, cls=DjangoJSONEncoder)

        # get related managers for user model
        managers = []
        for related_object in user._meta.related_objects:
            try:
                managers.append(getattr(user, related_object.get_accessor_name()))
            # regular users do not have device permissions or a sync status
            except ObjectDoesNotExist:
                pass

        # write data for each model to a file
        for manager in managers:
            # currently accounts for one-to-one field on DevicePermissions
            if isinstance(manager, Model):
                file_name = f"{manager.__class__.__name__.lower()}.txt"
                models = [manager]
            else:
                file_name = f"{manager.model.__name__.lower()}.txt"
                models = manager.all()
            file_location = os.path.join(directory_location, file_name)
            # only create file if models exist
            if models:
                data = serializers.serialize("json", models, indent=4)
                logger.info("Writing data to %s...", file_location)
                with open(file_location, "w", encoding="utf-8") as outfile:
                    outfile.write(data)
