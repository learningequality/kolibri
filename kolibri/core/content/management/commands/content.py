import logging
import os
import shutil

from django.core.management.base import BaseCommand

from kolibri.utils import server
from kolibri.utils.conf import KOLIBRI_HOME
from kolibri.utils.conf import OPTIONS
from kolibri.utils.options import update_options_file

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    def add_arguments(self, parser):
        subparsers = parser.add_subparsers(
            dest="command", help="The following subcommands are available."
        )
        movedir_subparser = subparsers.add_parser(
            "movedirectory",
            help="Migrates the content to a specific folder defined by users.",
        )
        movedir_subparser.add_argument(
            "destination", type=str, help="Destination of the new content directory."
        )

    def handle(self, *args, **options):
        if options["command"] == "movedirectory":
            self.move_content_directory(options["destination"])

    def move_content_directory(self, dst):
        # Check exsitence of current directory before running the commands.
        content_directory = OPTIONS["Paths"]["CONTENT_DIR"]
        destination = os.path.abspath(os.path.expanduser(dst))

        if not os.path.exists(content_directory):
            self.stderr.write(
                self.style.ERROR(
                    "\nCurrent content directory {} does not exist."
                ).format(content_directory)
            )
            raise SystemExit(1)

        # If the current directory is the same as or an ancestor of the destination
        src_real = os.path.realpath(content_directory)
        dst_real = os.path.realpath(destination)
        if src_real == dst_real or os.path.commonpath([src_real, dst_real]) == src_real:
            self.stderr.write(
                self.style.ERROR(
                    "\nDestination {} is the current content directory or a subdirectory of it."
                ).format(destination)
            )
            raise SystemExit(1)

        # Check if Kolibri is running
        try:
            server.get_status()
            self.stderr.write(
                self.style.ERROR(
                    "Cannot migrate content while Kolibri is running, please run:\n"
                    "\n"
                    "    kolibri stop\n"
                )
            )
            raise SystemExit(1)
        except server.NotRunning:
            pass

        self.migrate(content_directory, destination)

    def migrate(self, src, dst):
        """
        Migrate the content from current content directory to the destination.
        """
        logger.info("Current content directory is %s", src)
        logger.info("Migrating the content into %s", dst)

        databases_src = os.path.join(src, "databases")
        databases_dst = os.path.join(dst, "databases")
        storage_src = os.path.join(src, "storage")
        storage_dst = os.path.join(dst, "storage")

        # Check if destination has content by checking if databases folder is not empty
        dst_content_exists = os.path.exists(databases_dst) and os.listdir(databases_dst)

        # If destination has content inside, ask users if they want to overwrite content
        if dst_content_exists:
            self.ask_user_overwrite_or_keep_content(src, dst)

        # copy the databases folder
        self.copy_content(databases_src, databases_dst)

        # copy the storage folder only when the source folder contains it
        storage_exists = os.path.exists(storage_src)
        if storage_exists:
            self.copy_content(storage_src, storage_dst)

        self.update_config_content_directory(dst)

        shutil.rmtree(databases_src)
        if storage_exists:
            shutil.rmtree(storage_src)

    def ask_user_overwrite_or_keep_content(self, src, dst):
        """
        If destination has content inside, ask users if they want to overwrite
        content in the destination. We will copy the content to destination
        depending on the user response.
        """
        user_answer = input(
            self.style.WARNING(
                f"The destination has content inside: {dst}\n"
                "Do you want to overwrite it completely? (y/N)"
            )
        )

        # If the user does not want to keep the content in the destination,
        # remove the databases folder and storage folder in the destination
        # directory
        if user_answer.strip().lower() in ["y", "yes"]:
            shutil.rmtree(os.path.join(dst, "databases"))
            shutil.rmtree(os.path.join(dst, "storage"))

        elif user_answer.strip().lower() not in ["n", "no", ""]:
            self.stderr.write(
                self.style.ERROR(
                    f"{user_answer} cannot be an answer to the question. "
                    "Please answer 'y' or 'n'."
                )
            )
            raise SystemExit(1)

    def update_config_content_directory(self, dst):
        """
        Update kolibri_settings.json in KOLIBRI_HOME so that the variable
        CONTENT_DIRECTORY points to the destination content directory.
        """
        ini_path = os.path.join(KOLIBRI_HOME, "options.ini")
        update_options_file("Paths", "CONTENT_DIR", dst, ini_path)

        self.stdout.write(self.style.SUCCESS(f"\nCurrent content directory is {dst}"))

    def copy_content(self, src, dst):
        """
        Copy the content from current directory to destination directory.
        """
        if not os.path.exists(dst):
            os.makedirs(dst)
            shutil.copystat(src, dst)
        files = os.listdir(src)
        for file in files:
            src_name = os.path.join(src, file)
            dst_name = os.path.join(dst, file)

            if os.path.isdir(src_name):
                self.copy_content(src_name, dst_name)
            else:
                shutil.copy2(src_name, dst_name)
