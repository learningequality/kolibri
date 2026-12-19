import calendar
import io
import os
import tempfile
import uuid
import zipfile
from email.utils import formatdate
from io import BytesIO
from unittest.mock import patch
from urllib.parse import quote

from django.test import TestCase

from kolibri.core.content.utils.paths import get_content_storage_file_path
from kolibri.core.discovery.models import NetworkLocation
from kolibri.utils.kolibri_whitenoise.dynamic_whitenoise import DynamicWhiteNoise
from kolibri.utils.kolibri_whitenoise.html_injection import parse_html
from kolibri.utils.kolibri_whitenoise.test.helpers import expected_multipart_body
from kolibri.utils.kolibri_whitenoise.test.helpers import read_all
from kolibri.utils.kolibri_whitenoise.test.helpers import response_headers
from kolibri.utils.kolibri_whitenoise.test.helpers import wsgi_request
from kolibri.utils.kolibri_whitenoise.zip_content import _ZipEntryHandle
from kolibri.utils.kolibri_whitenoise.zip_content import ZipEntryStaticFile
from kolibri.utils.tests.helpers import override_option


def _assert_error_page(test, response, message=""):
    test.assertEqual(response.status, 404)
    test.assertEqual(response_headers(response)["Content-Type"], "text/html")
    test.assertIn(b'<meta name="sandbox-error"', response.body)
    test.assertIn(message.encode(), response.body)


class _UnseekableBytesIO(BytesIO):
    def seekable(self):
        return False

    def seek(self, *args):
        raise io.UnsupportedOperation("seek")


def test_zip_entry_handle_serves_ranges_from_unseekable_entry(real_static_file):
    static_file, _path, headers, content = real_static_file

    single = static_file.get_range_response(
        "bytes=4-9", headers, _ZipEntryHandle(_UnseekableBytesIO(content))
    )
    multi = static_file.get_range_response(
        "bytes=0-2,4-6", headers, _ZipEntryHandle(_UnseekableBytesIO(content))
    )

    assert read_all(single.file) == content[4:10]
    assert read_all(multi.file) == expected_multipart_body(
        multi, content, [(0, 2), (4, 6)]
    )


ZIP_PREFIX = "/zipcontent/"
ENTRY_DATE_TIME = (2020, 1, 2, 3, 4, 6)
ENTRY_TIMESTAMP = calendar.timegm((*ENTRY_DATE_TIME, 0, 0, 0))
ENTRY_LAST_MODIFIED = formatdate(ENTRY_TIMESTAMP, usegmt=True)
TEXT = b"This is a test!"
HTML = b"<html><head></head><body>hi</body></html>"
SECURITY_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, OPTIONS",
    "Content-Security-Policy": "default-src 'self' 'unsafe-inline' 'unsafe-eval' data: blob:",
}


def _write_zip(path, entries):
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in entries.items():
            zf.writestr(zipfile.ZipInfo(name, date_time=ENTRY_DATE_TIME), data)


def _fallback_application(environ, start_response):
    raise AssertionError(f"{environ['PATH_INFO']} fell through to the application")


@override_option("Paths", "CONTENT_DIR", tempfile.mkdtemp())
class ZipEntryTestCase(TestCase):
    def setUp(self):
        self.filename = f"{uuid.uuid4().hex}.zip"
        self.zip_path = get_content_storage_file_path(self.filename)
        os.makedirs(os.path.dirname(self.zip_path), exist_ok=True)
        _write_zip(self.zip_path, {"text.txt": TEXT, "index.html": HTML})
        self.app = self._app()

    def _app(self, **kwargs):
        return DynamicWhiteNoise(
            _fallback_application, zip_content_prefix=ZIP_PREFIX, **kwargs
        )

    def _get(self, entry, method="GET", app=None, filename=None, **extra):
        path = f"{ZIP_PREFIX}{filename or self.filename}/{entry}"
        return wsgi_request(app or self.app, path, method, **extra)

    def test_if_modified_since_returns_304_only_for_unchanged_existing_entry(self):
        self.assertEqual(
            response_headers(self._get("text.txt"))["Last-Modified"],
            ENTRY_LAST_MODIFIED,
        )
        day_before = formatdate(ENTRY_TIMESTAMP - 86400, usegmt=True)

        unchanged = self._get("text.txt", HTTP_IF_MODIFIED_SINCE=ENTRY_LAST_MODIFIED)
        changed = self._get("text.txt", HTTP_IF_MODIFIED_SINCE=day_before)
        missing = self._get("missing.txt", HTTP_IF_MODIFIED_SINCE=ENTRY_LAST_MODIFIED)

        self.assertEqual(unchanged.status, 304)
        self.assertEqual(changed.status, 200)
        self.assertEqual(changed.body, TEXT)
        _assert_error_page(self, missing)

    def test_head_returns_get_status_and_headers_without_body(self):
        for entry in ("text.txt", "index.html", "missing.txt"):
            with self.subTest(entry=entry):
                get = self._get(entry)
                head = self._get(entry, method="HEAD")
                self.assertEqual(head.status, get.status)
                self.assertEqual(head.headers, get.headers)
                self.assertEqual(head.body, b"")

    def test_suffix_range_longer_than_entry_returns_whole_entry(self):
        response = self._get("text.txt", HTTP_RANGE="bytes=-100")

        self.assertEqual(response.status, 206)
        self.assertEqual(response_headers(response)["Content-Range"], "bytes 0-14/15")
        self.assertEqual(response.body, TEXT)

    def test_inverted_range_returns_whole_entry(self):
        response = self._get("text.txt", HTTP_RANGE="bytes=5-2")

        self.assertEqual(response.status, 200)
        self.assertEqual(response.body, TEXT)

    def test_multiple_ranges_return_multipart_byteranges(self):
        response = self._get("text.txt", HTTP_RANGE="bytes=0-2,4-6")

        self.assertEqual(response.status, 206)
        self.assertEqual(
            response.body,
            expected_multipart_body(
                response, TEXT, [(0, 2), (4, 6)], content_type="text/plain"
            ),
        )

    def test_security_headers_on_every_response(self):
        responses = {
            "200": self._get("text.txt"),
            "206": self._get("text.txt", HTTP_RANGE="bytes=0-3"),
            "304": self._get("text.txt", HTTP_IF_MODIFIED_SINCE=ENTRY_LAST_MODIFIED),
            "404": self._get("missing.txt"),
            "405": self._get("text.txt", method="POST"),
            "OPTIONS": self._get("text.txt", method="OPTIONS"),
        }
        for name, response in responses.items():
            with self.subTest(name):
                headers = response_headers(response)
                for key, value in SECURITY_HEADERS.items():
                    self.assertEqual(headers[key], value)

    def test_allow_headers_echo_only_the_request(self):
        echoed = self._get("text.txt", HTTP_ACCESS_CONTROL_REQUEST_HEADERS="X-Foo")
        plain = self._get("text.txt")

        self.assertEqual(
            response_headers(echoed)["Access-Control-Allow-Headers"], "X-Foo"
        )
        self.assertNotIn("Access-Control-Allow-Headers", response_headers(plain))

    def test_zip_405_leaves_main_origin_405_without_csp(self):
        self._get("text.txt", method="POST")
        main_dir = tempfile.TemporaryDirectory()
        self.addCleanup(main_dir.cleanup)
        with open(os.path.join(main_dir.name, "a"), "wb") as f:
            f.write(b"a")
        main = DynamicWhiteNoise(
            _fallback_application, dynamic_locations=[("/test", main_dir.name)]
        )

        response = wsgi_request(main, "/test/a", method="POST")

        self.assertEqual(response.status, 405)
        self.assertNotIn("Content-Security-Policy", response_headers(response))

    def test_deleted_zip_returns_error_page_for_cached_entries(self):
        self._get("index.html")
        self._get("text.txt")
        os.remove(self.zip_path)
        head = self._get("text.txt", method="HEAD")

        _assert_error_page(self, self._get("index.html"))
        self.assertEqual(head.status, 404)
        self.assertEqual(response_headers(head)["Content-Type"], "text/html")
        _assert_error_page(
            self, self._get("text.txt", HTTP_IF_MODIFIED_SINCE=ENTRY_LAST_MODIFIED)
        )

    def test_zip_removed_before_get_returns_error_page(self):
        static_file = ZipEntryStaticFile(self.zip_path, "text.txt", [])
        os.remove(self.zip_path)

        response = static_file.get_response("GET", {})

        self.assertEqual(response.status, 404)
        self.assertIn(b'<meta name="sandbox-error"', response.file.read())

    def test_options_reports_accept_ranges_without_body(self):
        index = self._get("", method="OPTIONS")
        absent = self._get("a.txt", method="OPTIONS", filename=f"{'0' * 32}.zip")

        self.assertEqual(absent.status, 200)
        self.assertEqual(absent.body, b"")
        self.assertEqual(response_headers(index)["Accept-Ranges"], "none")

    def test_entries_are_cached_until_evicted(self):
        app = self._app(dynamic_cache_size=1)
        self._get("index.html", app=app)
        rewritten = b"<html><head></head><body>rewritten</body></html>"
        _write_zip(self.zip_path, {"text.txt": TEXT, "index.html": rewritten})

        cached = self._get("index.html", app=app)
        self._get("text.txt", app=app)
        rebuilt = self._get("index.html", app=app)

        self.assertEqual(cached.body, parse_html(HTML))
        self.assertEqual(rebuilt.body, parse_html(rewritten))

    def test_cached_entry_follows_zip_between_primary_and_fallback_storage(self):
        fallback_dir = tempfile.TemporaryDirectory()
        self.addCleanup(fallback_dir.cleanup)
        fallback_zip_path = get_content_storage_file_path(
            self.filename, contentfolder=fallback_dir.name
        )
        os.makedirs(os.path.dirname(fallback_zip_path))
        _write_zip(fallback_zip_path, {"text.txt": b"fallback"})
        with override_option("Paths", "CONTENT_FALLBACK_DIRS", [fallback_dir.name]):
            from_primary = self._get("text.txt")
            os.remove(self.zip_path)
            from_fallback = self._get("text.txt")
            _write_zip(self.zip_path, {"text.txt": TEXT})
            back_to_primary = self._get("text.txt")

        self.assertEqual(from_primary.body, TEXT)
        self.assertEqual(from_fallback.status, 200)
        self.assertEqual(from_fallback.body, b"fallback")
        self.assertEqual(back_to_primary.status, 200)
        self.assertEqual(back_to_primary.body, TEXT)


@override_option("Paths", "CONTENT_DIR", tempfile.mkdtemp())
class PeerZipEntryTestCase(TestCase):
    databases = "__all__"
    peer_base_url = "http://peer.example:8080/"

    def setUp(self):
        NetworkLocation.objects.create(base_url=self.peer_base_url)
        self.filename = f"{uuid.uuid4().hex}.zip"
        peer_dir = tempfile.TemporaryDirectory()
        self.addCleanup(peer_dir.cleanup)
        self.peer_zip_path = os.path.join(peer_dir.name, self.filename)
        _write_zip(self.peer_zip_path, {"text.txt": TEXT, "index.html": HTML})
        self.app = DynamicWhiteNoise(
            _fallback_application, zip_content_prefix=ZIP_PREFIX
        )

    def _open_peer_zip(self, local_path, remote_url):
        return open(self.peer_zip_path, "rb")

    def _patch_remote_file(self, side_effect=None):
        return patch(
            "kolibri.utils.kolibri_whitenoise.zip_content.RemoteFile",
            side_effect=side_effect or self._open_peer_zip,
        )

    def _get(self, entry, peer=None, method="GET", **extra):
        peer_segment = quote(peer or self.peer_base_url, safe="")
        path = f"{ZIP_PREFIX}{peer_segment}/{self.filename}/{entry}"
        return wsgi_request(self.app, path, method, **extra)

    def test_peer_entry_serves_ranges_head_and_html(self):
        with self._patch_remote_file():
            get = self._get("text.txt")
            ranged = self._get("text.txt", HTTP_RANGE="bytes=0-3")
            head = self._get("text.txt", method="HEAD")
            html = self._get("index.html")

        self.assertEqual(get.status, 200)
        self.assertEqual(get.body, TEXT)
        self.assertEqual(ranged.status, 206)
        self.assertEqual(ranged.body, TEXT[:4])
        self.assertEqual(head.headers, get.headers)
        self.assertEqual(head.body, b"")
        self.assertEqual(html.body, parse_html(HTML))

    def test_peer_entry_opens_remote_file_once_and_closes_it(self):
        requests = [
            ("text.txt", {}),
            ("text.txt", {"method": "HEAD"}),
            ("index.html", {}),
            ("text.txt", {"HTTP_IF_MODIFIED_SINCE": ENTRY_LAST_MODIFIED}),
        ]
        opened = []

        def open_peer_zip(local_path, remote_url):
            opened.append(self._open_peer_zip(local_path, remote_url))
            return opened[-1]

        for entry, kwargs in requests:
            with self.subTest(entry=entry, **kwargs):
                opened.clear()
                with self._patch_remote_file(side_effect=open_peer_zip):
                    self._get(entry, **kwargs)

                self.assertEqual(len(opened), 1)
                self.assertTrue(opened[0].closed)

    def test_unavailable_peer_zip_returns_error_page(self):
        unavailable = "is either not available on the remote"
        fetch_failed = OSError("peer unreachable")
        with self._patch_remote_file(side_effect=fetch_failed):
            _assert_error_page(self, self._get("text.txt"), unavailable)
        with self._patch_remote_file():
            _assert_error_page(
                self,
                self._get("missing.txt"),
                f"missing.txt&quot; does not exist inside &quot;{self.filename}",
            )
        with self._patch_remote_file(), patch.object(
            zipfile.ZipFile, "open", side_effect=fetch_failed
        ):
            _assert_error_page(self, self._get("text.txt"), unavailable)

    def test_peer_entries_are_fetched_on_every_request(self):
        rewritten_html = b"<html><head></head><body>rewritten</body></html>"
        with self._patch_remote_file():
            self._get("text.txt")
            self._get("index.html")
            _write_zip(
                self.peer_zip_path,
                {"text.txt": b"rewritten", "index.html": rewritten_html},
            )
            text = self._get("text.txt")
            html = self._get("index.html")

        self.assertEqual(text.body, b"rewritten")
        self.assertEqual(html.body, parse_html(rewritten_html))

    def test_if_modified_since_returns_304_only_for_unchanged_existing_entry(self):
        _write_zip(self.peer_zip_path, {"text.txt": TEXT})
        day_before = formatdate(ENTRY_TIMESTAMP - 86400, usegmt=True)
        with self._patch_remote_file():
            last_modified = response_headers(self._get("text.txt"))["Last-Modified"]
            unchanged = self._get("text.txt", HTTP_IF_MODIFIED_SINCE=last_modified)
            changed = self._get("text.txt", HTTP_IF_MODIFIED_SINCE=day_before)
            missing = self._get(
                "missing.txt", HTTP_IF_MODIFIED_SINCE=ENTRY_LAST_MODIFIED
            )

        self.assertEqual(last_modified, ENTRY_LAST_MODIFIED)
        self.assertEqual(unchanged.status, 304)
        self.assertEqual(changed.status, 200)
        self.assertEqual(changed.body, TEXT)
        _assert_error_page(self, missing, "does not exist inside")
