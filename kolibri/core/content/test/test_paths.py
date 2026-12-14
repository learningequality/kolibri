import hashlib
import os
import re
import shutil
import tempfile
from unittest.mock import patch

from django.test import TestCase

from kolibri.core.content.errors import InvalidStorageFilenameError
from kolibri.core.content.models import LocalFile
from kolibri.core.content.utils.paths import get_content_database_file_url
from kolibri.core.content.utils.paths import get_content_storage_file_path
from kolibri.core.content.utils.paths import get_zip_content_config
from kolibri.utils.conf import OPTIONS
from kolibri.utils.tests.helpers import override_option


class LocalFilePathsTest(TestCase):
    def test_file_url_reversal(self):
        path_prefix = OPTIONS["Deployment"]["URL_PATH_PREFIX"]

        if path_prefix != "/":
            path_prefix = "/" + path_prefix

        self.hash = hashlib.md5("DUMMYDATA".encode()).hexdigest()
        file = LocalFile(id=self.hash, extension="otherextension", available=True)
        filename = file.get_filename()
        self.assertEqual(
            file.get_storage_url(),
            f"{path_prefix}content/storage/{filename[0]}/{filename[1]}/{filename}",
        )


@override_option("Deployment", "URL_PATH_PREFIX", "prefix_test/")
class PrefixedLocalFilesPathsTest(LocalFilePathsTest):
    pass


class ZipContentConfigTest(TestCase):
    @override_option("Deployment", "ZIP_CONTENT_ORIGIN", "https://kolibri.example.com")
    def test_zip_content_origin_set(self):
        zip_content_origin, zip_content_port = get_zip_content_config()
        self.assertEqual("https://kolibri.example.com", zip_content_origin)
        self.assertEqual(zip_content_port, "")


class GetContentDatabaseFileUrlTest(TestCase):
    channel_id = "6199dde695db4ee4ab392222d5af1e5c"

    def test_no_version_returns_standard_filename(self):
        url = get_content_database_file_url(
            self.channel_id, baseurl="https://studio.example.com"
        )
        self.assertTrue(url.endswith(f"{self.channel_id}.sqlite3"))

    def test_integer_version_returns_versioned_filename(self):
        url = get_content_database_file_url(
            self.channel_id, baseurl="https://studio.example.com", version=42
        )
        self.assertTrue(url.endswith(f"{self.channel_id}-42.sqlite3"))

    def test_string_next_returns_next_filename(self):
        url = get_content_database_file_url(
            self.channel_id, baseurl="https://studio.example.com", version="next"
        )
        self.assertTrue(url.endswith(f"{self.channel_id}-next.sqlite3"))


class ContentStorageFilePathTest(TestCase):
    checksum = "0123456789abcdef0123456789abcdef"

    def setUp(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root)
        self.content_dir = os.path.join(root, "content")
        os.mkdir(self.content_dir)
        self.outside_dir = os.path.join(root, "outside")
        os.mkdir(self.outside_dir)

    def test_valid_filename_is_inside_storage(self):
        filename = f"{self.checksum}.mp4"
        self.assertEqual(
            get_content_storage_file_path(filename, contentfolder=self.content_dir),
            os.path.join(self.content_dir, "storage", "0", "1", filename),
        )

    def test_data_filename_is_inside_storage(self):
        filename = f"{self.checksum}-data.zip"
        self.assertEqual(
            get_content_storage_file_path(filename, contentfolder=self.content_dir),
            os.path.join(self.content_dir, "storage", "0", "1", filename),
        )

    def test_invalid_filenames_are_rejected(self):
        for filename in (
            f"{self.checksum}.mp4/../../../../../tmp/notallowed.txt",
            f"{self.checksum}.mp4\n",
            f"{self.checksum}.mp4.",
            f"{self.checksum}0.mp4",
            f"{self.checksum}.",
        ):
            with self.subTest(filename=filename), self.assertRaises(
                InvalidStorageFilenameError
            ):
                get_content_storage_file_path(filename, contentfolder=self.content_dir)

    @patch("kolibri.core.content.utils.paths.VALID_STORAGE_FILENAME", re.compile(r".+"))
    def test_filenames_resolving_outside_storage_are_rejected_by_any_filename_pattern(
        self,
    ):
        for filename in (
            f"{self.checksum}.mp4/../../../../tmp/notallowed.txt",
            "../../tmp/notallowed.txt",
            "/tmp/notallowed.txt",
        ):
            with self.subTest(filename=filename), self.assertRaises(
                InvalidStorageFilenameError
            ):
                get_content_storage_file_path(filename, contentfolder=self.content_dir)

    @patch("kolibri.core.content.utils.paths.VALID_STORAGE_FILENAME", re.compile(r".+"))
    def test_filenames_resolving_outside_fallback_storage_are_rejected(self):
        primary_dir = os.path.join(self.outside_dir, "p")
        fallback_dir = os.path.join(self.outside_dir, "deep", "f")
        # Inside primary storage this resolves to primary_dir/storage/notallowed.txt,
        # but inside fallback storage it resolves to deep/p/storage/notallowed.txt.
        filename = "ab/../../../../../p/storage/notallowed.txt"
        os.makedirs(os.path.join(fallback_dir, "storage", "a", "b", "ab"))
        outside_fallback = os.path.join(
            self.outside_dir, "deep", "p", "storage", "notallowed.txt"
        )
        os.makedirs(os.path.dirname(outside_fallback))
        with open(outside_fallback, "w") as f:
            f.write("keep me")
        with override_option("Paths", "CONTENT_DIR", primary_dir), override_option(
            "Paths", "CONTENT_FALLBACK_DIRS", [fallback_dir]
        ):
            with self.assertRaises(InvalidStorageFilenameError):
                get_content_storage_file_path(filename)

    @override_option("Paths", "CONTENT_FALLBACK_DIRS", "")
    def test_delete_stored_file_does_not_delete_outside_storage(self):
        victim = os.path.join(self.outside_dir, "victim.txt")
        with open(victim, "w") as f:
            f.write("keep me")
        storage_filename = f"{self.checksum}.mp4"
        with override_option("Paths", "CONTENT_DIR", self.content_dir):
            # The traversal only resolves if each path component exists as a
            # directory. Transferring a file to a traversing destination creates
            # them, through the makedirs in Transfer.__init__ in kolibri/utils/file_transfer.py.
            storage_path = os.path.join(
                self.content_dir, "storage", "0", "1", storage_filename
            )
            os.makedirs(storage_path)
            local_file = LocalFile.objects.create(
                id=self.checksum,
                extension=f"mp4/{os.path.relpath(victim, storage_path)}",
                available=True,
            )
            self.assertFalse(local_file.delete_stored_file())
        self.assertTrue(os.path.exists(victim))
