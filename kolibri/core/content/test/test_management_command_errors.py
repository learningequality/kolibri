import os
import sqlite3
import tempfile
import uuid
from argparse import ArgumentTypeError
from typing import ClassVar
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase
from django.test import TestCase

from kolibri.utils.uuids import uuid_arg
from kolibri.utils.uuids import uuid_list_arg


class UuidArgTestCase(SimpleTestCase):
    def test_accepts_a_kolibri_uuid(self):
        channel_id = uuid.uuid4().hex
        self.assertEqual(uuid_arg(channel_id), channel_id)

    def test_rejects_a_malformed_id(self):
        with self.assertRaises(ArgumentTypeError):
            uuid_arg("notauuid")

    def test_rejects_a_malformed_id_in_a_list(self):
        with self.assertRaises(ArgumentTypeError):
            uuid_list_arg(f"{uuid.uuid4().hex},notauuid")


class ContentCommandErrorTestCase(TestCase):
    databases = "__all__"
    fixtures: ClassVar[list] = ["content_test.json"]
    the_channel_id = "6199dde695db4ee4ab392222d5af1e5c"

    def test_exportcontent_rejects_a_malformed_channel_id(self):
        with self.assertRaises(CommandError):
            call_command("exportcontent", "notauuid", tempfile.mkdtemp())

    def test_exportcontent_rejects_a_malformed_node_id(self):
        with self.assertRaises(CommandError):
            call_command(
                "exportcontent",
                self.the_channel_id,
                tempfile.mkdtemp(),
                "--node_ids",
                "notauuid",
            )

    def test_exportcontent_reports_an_unknown_channel(self):
        with self.assertRaisesRegex(CommandError, "does not exist"):
            call_command("exportcontent", uuid.uuid4().hex, tempfile.mkdtemp())

    def test_exportcontent_reports_a_malformed_manifest(self):
        destination = tempfile.mkdtemp()
        os.makedirs(os.path.join(destination, "content"))
        with open(os.path.join(destination, "content", "manifest.json"), "w") as f:
            f.write("[]")
        with self.assertRaisesRegex(CommandError, "Invalid manifest"):
            call_command(
                "exportcontent",
                self.the_channel_id,
                destination,
                manifest_only=True,
            )

    def test_exportchannel_reports_an_unknown_channel(self):
        with self.assertRaisesRegex(CommandError, "does not exist"):
            call_command("exportchannel", uuid.uuid4().hex, tempfile.mkdtemp())

    def test_exportchannel_rejects_a_malformed_channel_id(self):
        with self.assertRaises(CommandError):
            call_command("exportchannel", "notauuid", tempfile.mkdtemp())

    def test_deletechannel_reports_an_unknown_channel(self):
        with self.assertRaisesRegex(CommandError, "does not exist"):
            call_command("deletechannel", uuid.uuid4().hex)

    def test_deletechannel_rejects_a_malformed_channel_id(self):
        with self.assertRaises(CommandError):
            call_command("deletechannel", "notauuid")

    def test_deletecontent_reports_an_unknown_channel(self):
        with self.assertRaisesRegex(CommandError, "does not exist"):
            call_command("deletecontent", uuid.uuid4().hex)

    def test_deletecontent_rejects_a_malformed_channel_id(self):
        with self.assertRaises(CommandError):
            call_command("deletecontent", "notauuid")


class ScanForContentErrorTestCase(TestCase):
    databases = "__all__"
    the_channel_id = "6199dde695db4ee4ab392222d5af1e5c"

    def test_reports_a_database_with_an_unknown_schema(self):
        content_dir = tempfile.mkdtemp()
        databases_dir = os.path.join(content_dir, "databases")
        os.makedirs(databases_dir)
        database_path = os.path.join(databases_dir, f"{self.the_channel_id}.sqlite3")
        connection = sqlite3.connect(database_path)
        connection.execute("CREATE TABLE unknown (id TEXT)")
        connection.commit()
        connection.close()
        with patch(
            "kolibri.core.content.management.commands.scanforcontent.get_all_content_dir_paths",
            return_value=[content_dir],
        ), patch(
            "kolibri.core.content.management.commands.scanforcontent.get_content_database_file_path",
            return_value=database_path,
        ):
            with self.assertRaisesRegex(CommandError, "unrecognized schema"):
                call_command("scanforcontent", "--channels", self.the_channel_id)
