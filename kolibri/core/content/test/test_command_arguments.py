import os
import re
import sqlite3
import tempfile
import uuid
from typing import ClassVar
from unittest.mock import patch

from django.core.management import call_command
from django.core.management import load_command_class
from django.core.management.base import CommandError
from django.test import TestCase
from parameterized import parameterized

from kolibri.core.content.management.commands.exportcontent import (
    Command as ExportContentCommand,
)
from kolibri.core.content.models import ChannelMetadata
from kolibri.core.content.models import ContentNode
from kolibri.core.content.utils.paths import get_content_database_dir_path
from kolibri.utils.tests.helpers import override_option

CHANNEL_ID = "6199dde695db4ee4ab392222d5af1e5c"
NODE_ID = "32a941fb77c2576e8f6b294cde4c3b0c"
UNKNOWN_ID = "0123456789abcdef0123456789abcdef"


class ContentCommandTestCase(TestCase):
    databases = "__all__"
    fixtures: ClassVar[list] = ["content_test.json"]

    def setUp(self):
        content_dir_override = override_option(
            "Paths", "CONTENT_DIR", tempfile.mkdtemp()
        )
        content_dir_override.enable()
        self.addCleanup(content_dir_override.disable)
        self.destination = os.path.realpath(tempfile.mkdtemp())


class ChannelIdArgumentTestCase(ContentCommandTestCase):
    @parameterized.expand(
        [
            ("exportchannel", True),
            ("exportcontent", True),
            ("deletechannel", False),
            ("deletecontent", False),
        ]
    )
    def test_malformed_channel_id_is_rejected(self, command, takes_destination):
        args = [self.destination] if takes_destination else []
        with self.assertRaisesRegex(
            CommandError, "argument channel_id: 'notauuid' is not a valid UUID"
        ):
            call_command(command, "notauuid", *args)

    @parameterized.expand(
        [
            ("exportchannel", True),
            ("exportcontent", True),
            ("deletechannel", False),
            ("deletecontent", False),
        ]
    )
    def test_unknown_channel_id_is_named(self, command, takes_destination):
        args = [self.destination] if takes_destination else []
        with self.assertRaisesRegex(CommandError, UNKNOWN_ID):
            call_command(command, UNKNOWN_ID, *args)

    @patch(
        "kolibri.core.content.management.commands.exportchannel.DiskChannelResourceExportManager.run",
        side_effect=FileNotFoundError("Temporary file /tmp/x does not exist"),
    )
    def test_exportchannel_reports_message_only_file_error(self, run_mock):
        with self.assertRaises(CommandError) as context:
            call_command("exportchannel", CHANNEL_ID, self.destination)
        self.assertEqual(
            str(context.exception),
            f"Cannot export channel {CHANNEL_ID}: Temporary file /tmp/x does not exist",
        )

    def test_deletechannel_accepts_hyphenated_channel_id(self):
        call_command("deletechannel", str(uuid.UUID(CHANNEL_ID)))
        self.assertFalse(ChannelMetadata.objects.exists())


class NodeIdsArgumentTestCase(ContentCommandTestCase):
    @parameterized.expand(
        [
            ("exportcontent", "--node_ids"),
            ("exportcontent", "--exclude_node_ids"),
            ("deletecontent", "--node_ids"),
            ("deletecontent", "--exclude_node_ids"),
        ]
    )
    def test_malformed_node_id_is_rejected(self, command, option):
        args = [self.destination] if command == "exportcontent" else []
        with self.assertRaisesRegex(CommandError, "'notauuid' is not a valid UUID"):
            call_command(command, CHANNEL_ID, *args, option, f"{NODE_ID},notauuid")
        self.assertTrue(ChannelMetadata.objects.filter(id=CHANNEL_ID).exists())

    @parameterized.expand(
        [
            ("--node_ids", ""),
            ("--node_ids", f"{NODE_ID},"),
            ("--exclude_node_ids", ""),
            ("--exclude_node_ids", f"{NODE_ID},"),
        ]
    )
    def test_deletecontent_rejects_empty_node_id(self, option, value):
        ContentNode.objects.all().update(available=True)
        available_count = ContentNode.objects.filter(available=True).count()
        with self.assertRaisesRegex(CommandError, "'' is not a valid UUID"):
            call_command("deletecontent", CHANNEL_ID, option, value)
        self.assertEqual(
            ContentNode.objects.filter(available=True).count(), available_count
        )

    @parameterized.expand(
        [
            ("exportchannel", True, []),
            ("exportcontent", True, ["--node_ids", "--exclude_node_ids"]),
            ("deletechannel", False, []),
            ("deletecontent", False, ["--node_ids", "--exclude_node_ids"]),
        ]
    )
    def test_ids_are_normalized_to_hex(self, command, takes_destination, id_options):
        parser = load_command_class("kolibri.core.content", command).create_parser(
            "kolibri", command
        )
        args = [str(uuid.UUID(CHANNEL_ID)).upper()]
        args += [self.destination] if takes_destination else []
        for option in id_options:
            args += [option, str(uuid.UUID(NODE_ID)).upper()]
        options = parser.parse_args(args)
        self.assertEqual(options.channel_id, CHANNEL_ID)
        for option in id_options:
            self.assertEqual(getattr(options, option.lstrip("-")), [NODE_ID])

    def test_exportcontent_node_ids_default_to_none(self):
        parser = ExportContentCommand().create_parser("kolibri", "exportcontent")
        options = parser.parse_args([CHANNEL_ID, self.destination])
        self.assertIsNone(options.node_ids)
        self.assertIsNone(options.exclude_node_ids)

    def test_exportcontent_empty_node_ids_select_nothing(self):
        parser = ExportContentCommand().create_parser("kolibri", "exportcontent")
        options = parser.parse_args([CHANNEL_ID, self.destination, "--node_ids", ""])
        self.assertEqual(options.node_ids, [])

    def test_deletecontent_deletes_only_listed_node(self):
        ContentNode.objects.all().update(available=True)
        call_command(
            "deletecontent", CHANNEL_ID, "--node_ids", str(uuid.UUID(NODE_ID)).upper()
        )
        self.assertTrue(ChannelMetadata.objects.filter(id=CHANNEL_ID).exists())
        self.assertFalse(
            ContentNode.objects.filter(id=NODE_ID, available=True).exists()
        )
        self.assertTrue(
            ContentNode.objects.filter(channel_id=CHANNEL_ID, available=True).exists()
        )


class ExportContentManifestTestCase(ContentCommandTestCase):
    def _write_manifest(self, contents):
        manifest_path = os.path.join(self.destination, "content", "manifest.json")
        os.makedirs(os.path.dirname(manifest_path))
        with open(manifest_path, "w", encoding="utf-8") as f:
            f.write(contents)
        return manifest_path

    @parameterized.expand(
        [
            ("[]",),
            ('"x"',),
            ('{"channels": 5}',),
            ('{"channels": {"id": "abc"}}',),
            ('{"channels": [5]}',),
            ('{"channels": ["abc"]}',),
        ]
    )
    def test_malformed_manifest_is_named(self, contents):
        manifest_path = self._write_manifest(contents)
        with self.assertRaisesRegex(CommandError, re.escape(manifest_path)):
            call_command(
                "exportcontent", CHANNEL_ID, self.destination, "--manifest-only"
            )

    def test_manifest_is_written(self):
        manifest_path = self._write_manifest('{"channels": []}')
        call_command("exportcontent", CHANNEL_ID, self.destination, "--manifest-only")
        with open(manifest_path, encoding="utf-8") as f:
            self.assertIn(CHANNEL_ID, f.read())


class ScanForContentTestCase(ContentCommandTestCase):
    def _write_database_with_unknown_schema(self):
        databases_dir = get_content_database_dir_path()
        os.makedirs(databases_dir, exist_ok=True)
        path = os.path.join(databases_dir, f"{UNKNOWN_ID}.sqlite3")
        connection = sqlite3.connect(path)
        connection.execute("CREATE TABLE unrelated (x INTEGER)")
        connection.commit()
        connection.close()
        return path

    @parameterized.expand([("newer",), ("missing",)])
    def test_unknown_schema_database_is_named(self, mode):
        path = self._write_database_with_unknown_schema()
        with self.assertRaisesRegex(CommandError, re.escape(path)):
            call_command("scanforcontent", "--channel-import-mode", mode)

    def test_scan_without_unexpected_databases(self):
        call_command("scanforcontent")
