import contextlib
import hashlib
import os
import shutil
import tempfile
import uuid
import zipfile
from unittest import mock
from urllib.parse import quote
from wsgiref.util import setup_testing_defaults

from django.conf import settings
from django.core.cache import cache
from django.test import override_settings
from django.test import TestCase
from django.utils.http import http_date

from kolibri.core.content.utils.paths import get_content_storage_file_path
from kolibri.core.content.zip_wsgi import generate_zip_content_response
from kolibri.core.content.zip_wsgi import INITIALIZE_SANDBOX_FROM_IFRAME
from kolibri.core.discovery.models import NetworkLocation
from kolibri.utils.tests.helpers import override_option

sandbox_injection = (
    f'<script type="text/javascript">{INITIALIZE_SANDBOX_FROM_IFRAME}</script>'
)

empty_content = f"<html><head>{sandbox_injection}</head><body></body></html>"

# datetime.datetime(2016, 9, 10, 19, 14, 7) in time from EPOCH
caching_http_date = http_date(1473560047.0)


@override_option("Paths", "CONTENT_DIR", tempfile.mkdtemp())
class ZipContentTestCase(TestCase):
    """
    Testcase for zipcontent endpoint
    """

    index_name = "index.html"
    index_str = "<html></html>"
    other_name = "other.html"
    other_str = "<html><head></head></html>"
    script_name = "script.html"
    script_str = "<html><head><script>test</script></head></html>"
    empty_html_name = "empty.html"
    empty_html_str = ""
    doctype_name = "doctype.html"
    doctype = """
    <!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.01//EN" "http://www.w3.org/TR/html4/strict.dtd">
    """
    doctype_str = doctype + "<html><head><script>test</script></head></html>"
    html5_doctype_name = "html5_doctype.html"
    html5_doctype = "<!DOCTYPE HTML>"
    html5_doctype_str = (
        html5_doctype + "<html><head><script>test</script></head></html>"
    )
    test_name_1 = "testfile1.txt"
    test_str_1 = "This is a test!"
    test_name_2 = "testfile2.txt"
    test_str_2 = "And another test..."
    embedded_file_name = "test/this/path/test.txt"
    embedded_file_str = "Embedded file test"

    def setUp(self):
        self.hash = hashlib.md5("DUMMYDATA".encode()).hexdigest()
        self.extension = "zip"
        self.filename = f"{self.hash}.{self.extension}"

        self.zip_path = get_content_storage_file_path(self.filename)
        zip_path_dir = os.path.dirname(self.zip_path)
        if not os.path.exists(zip_path_dir):
            os.makedirs(zip_path_dir)

        with zipfile.ZipFile(self.zip_path, "w") as zf:
            zf.writestr(self.index_name, self.index_str)
            zf.writestr(self.other_name, self.other_str)
            zf.writestr(self.script_name, self.script_str)
            zf.writestr(self.empty_html_name, self.empty_html_str)
            zf.writestr(self.doctype_name, self.doctype_str)
            zf.writestr(self.html5_doctype_name, self.html5_doctype_str)
            zf.writestr(self.test_name_1, self.test_str_1)
            zf.writestr(self.test_name_2, self.test_str_2)
            zf.writestr(self.embedded_file_name, self.embedded_file_str)

        self.zip_file_base_url = f"/{self.filename}/"

        self.environ = {}
        setup_testing_defaults(self.environ)

    def _get_file(self, file_name, base_url=None, **kwargs):
        if base_url is None:
            base_url = self.zip_file_base_url
        self.environ["PATH_INFO"] = base_url + file_name
        self.environ.update(kwargs)
        return generate_zip_content_response(self.environ)

    def test_zip_file_internal_file_access(self):
        # test reading the data from file #1 inside the zip
        response = self._get_file(self.test_name_1)
        self.assertEqual(next(response.streaming_content).decode(), self.test_str_1)

        # test reading the data from file #2 inside the zip
        response = self._get_file(self.test_name_2)
        self.assertEqual(next(response.streaming_content).decode(), self.test_str_2)

    def test_nonexistent_zip_file_access(self):
        bad_base_url = self.zip_file_base_url.replace(
            self.zip_file_base_url[20:25], "aaaaa"
        )
        response = self._get_file(self.test_name_1, base_url=bad_base_url)
        self.assertEqual(response.status_code, 404)

    def test_zip_file_nonexistent_internal_file_access(self):
        response = self._get_file("qqq" + self.test_name_1)
        self.assertEqual(response.status_code, 404)

    def test_non_allowed_file_internal_file_access(self):
        response = self._get_file(
            self.test_name_1, base_url=self.zip_file_base_url.replace("zip", "png")
        )
        self.assertEqual(response.status_code, 404)

    def test_error_page_escapes_markup_in_path(self):
        response = self._get_file('"><script>alert(1)</script>', base_url="/x/")
        self.assertEqual(response.status_code, 404)
        self.assertNotIn(b"<script>alert(1)</script>", response.content)
        self.assertIn(b"&quot;&gt;&lt;script&gt;", response.content)

    def test_error_page_escapes_markup_in_peer_address(self):
        # Percent-encode the payload so it matches the base_url group
        # ([^/]+) and reaches the unknown-peer branch; unquote() decodes
        # it back to the raw markup there. The archive must not be stored
        # locally, or it is served without checking the peer.
        response = self._get_file(
            self.test_name_1,
            base_url="/x%22%3E%3Cscript%3Ealert(1)%3C%2Fscript%3E"
            + f"/{'0' * 32}.zip/",
        )
        self.assertEqual(response.status_code, 404)
        self.assertIn(b"is not a known peer", response.content)
        self.assertNotIn(b"<script>alert(1)</script>", response.content)
        self.assertIn(b"&quot;&gt;&lt;script&gt;", response.content)

    def test_error_page_escapes_markup_in_embedded_filepath(self):
        response = self._get_file('"><script>alert(1)</script>')
        self.assertEqual(response.status_code, 404)
        self.assertNotIn(b"<script>alert(1)</script>", response.content)
        self.assertIn(b"&quot;&gt;&lt;script&gt;", response.content)

    def test_not_modified_response_when_if_modified_since_header_set(self):
        response = self._get_file(
            self.test_name_1, HTTP_IF_MODIFIED_SINCE=caching_http_date
        )
        self.assertEqual(response.status_code, 304)

    def test_last_modified_set_on_response(self):
        response = self._get_file(self.test_name_1)
        self.assertIsNotNone(response.get("Last-Modified"))

    def test_expires_set_on_response(self):
        response = self._get_file(self.test_name_1)
        self.assertIsNotNone(response.get("Expires"))

    def test_content_security_policy_header_http_host(self):
        response = self._get_file(self.test_name_1, HTTP_HOST="testserver.com")
        self.assertEqual(
            response.get("Content-Security-Policy"),
            "default-src 'self' 'unsafe-inline' 'unsafe-eval' data: blob:",
        )

    def test_content_security_policy_header_server_name(self):
        self.environ.pop("HTTP_HOST")
        response = self._get_file(self.test_name_1, SERVER_NAME="testserver.com")
        self.assertEqual(
            response.get("Content-Security-Policy"),
            "default-src 'self' 'unsafe-inline' 'unsafe-eval' data: blob:",
        )

    @override_settings(USE_X_FORWARDED_HOST=True)
    def test_content_security_policy_header_forward_for(self):
        response = self._get_file(
            self.test_name_1,
            HTTP_X_FORWARDED_HOST="testserver:1234",
        )
        self.assertEqual(
            response.get("Content-Security-Policy"),
            "default-src 'self' 'unsafe-inline' 'unsafe-eval' data: blob:",
        )

    def test_access_control_allow_origin_header(self):
        response = self._get_file(self.test_name_1)
        self.assertEqual(response.get("Access-Control-Allow-Origin"), "*")
        response = self._get_file(self.test_name_1, REQUEST_METHOD="OPTIONS")
        self.assertEqual(response.get("Access-Control-Allow-Origin"), "*")

    def test_options_returns_empty(self):
        response = self._get_file(self.test_name_1, REQUEST_METHOD="OPTIONS")
        self.assertEqual(response.content.decode(), "")

    def test_x_frame_options_header(self):
        response = response = self._get_file(self.test_name_1)
        self.assertEqual(response.get("X-Frame-Options", ""), "")

    def test_access_control_allow_headers(self):
        headerval = "X-Penguin-Dance-Party"
        response = self._get_file(
            self.test_name_1,
            REQUEST_METHOD="OPTIONS",
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS=headerval,
        )
        self.assertEqual(response.get("Access-Control-Allow-Headers", ""), headerval)
        response = self._get_file(
            self.test_name_1,
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS=headerval,
        )
        self.assertEqual(response.get("Access-Control-Allow-Headers", ""), headerval)

    def test_request_for_html_no_head_return_sandbox_modified_html(self):
        response = self._get_file("")
        self.assertEqual(response.content.decode("utf-8"), empty_content)

    def test_request_for_html_body_no_script_return_sandbox_modified_html(self):
        response = self._get_file(self.other_name)
        self.assertEqual(response.content.decode("utf-8"), empty_content)

    def test_request_for_html_body_script_return_sandbox_modified_html(self):
        response = self._get_file(self.script_name)
        content = f"<html><head>{sandbox_injection}<script>test</script></head><body></body></html>"
        self.assertEqual(response.content.decode("utf-8"), content)

    def test_request_for_html_body_script_with_extra_slash_return_sandbox_modified_html(
        self,
    ):
        response = self._get_file("/" + self.script_name)
        content = f"<html><head>{sandbox_injection}<script>test</script></head><body></body></html>"
        self.assertEqual(response.content.decode("utf-8"), content)

    def test_request_for_embedded_file_return_embedded_file(self):
        response = self._get_file(self.embedded_file_name)
        self.assertEqual(
            next(response.streaming_content).decode(), self.embedded_file_str
        )

    def test_request_for_embedded_file_with_double_slashes_return_embedded_file(self):
        response = self._get_file(self.embedded_file_name.replace("/", "//"))
        self.assertEqual(
            next(response.streaming_content).decode(), self.embedded_file_str
        )

    def test_request_for_html_doctype_return_with_doctype(self):
        response = self._get_file(self.doctype_name)
        content = response.content.decode("utf-8")
        self.assertEqual(
            content[:92].lower().replace("  ", " "), self.doctype.strip().lower()
        )

    def test_request_for_html5_doctype_return_with_doctype(self):
        response = self._get_file(self.html5_doctype_name)
        content = response.content.decode("utf-8")
        self.assertEqual(content[:15].lower(), self.html5_doctype.strip().lower())

    def test_request_for_html_body_script_return_correct_length_header(self):
        response = self._get_file(self.script_name)
        expected_content = f"<html><head>{sandbox_injection}<script>test</script></head><body></body></html>"
        file_size = len(expected_content)
        self.assertEqual(int(response.headers["Content-Length"]), file_size)

    def test_request_for_html_empty_html(self):
        response = self._get_file(self.empty_html_name)
        self.assertEqual(response.content.decode("utf-8"), empty_content)

    def test_not_modified_response_when_if_modified_since_header_set_index_file(self):
        response = self._get_file("", HTTP_IF_MODIFIED_SINCE=caching_http_date)
        self.assertEqual(response.status_code, 304)

    def test_not_modified_response_when_if_modified_since_header_set_other_html_file(
        self,
    ):
        response = self._get_file(
            self.other_name, HTTP_IF_MODIFIED_SINCE=caching_http_date
        )
        self.assertEqual(response.status_code, 304)

    def test_post_not_allowed(self):
        response = self._get_file(self.test_name_1, REQUEST_METHOD="POST")
        self.assertEqual(response.status_code, 405)

    def test_put_not_allowed(self):
        response = self._get_file(self.test_name_1, REQUEST_METHOD="PUT")
        self.assertEqual(response.status_code, 405)

    def test_patch_not_allowed(self):
        response = self._get_file(self.test_name_1, REQUEST_METHOD="PATCH")
        self.assertEqual(response.status_code, 405)

    def test_delete_not_allowed(self):
        response = self._get_file(self.test_name_1, REQUEST_METHOD="DELETE")
        self.assertEqual(response.status_code, 405)

    def test_range_request_full_file(self):
        """Ensure normal request works with Accept-Ranges header"""
        response = self._get_file(self.test_name_1)
        self.assertEqual(next(response.streaming_content).decode(), self.test_str_1)
        self.assertEqual(response.headers["Accept-Ranges"], "bytes")
        self.assertEqual(response.status_code, 200)

    def test_range_request_partial_file(self):
        """Test successful range request for partial file"""
        response = self._get_file(self.test_name_1, HTTP_RANGE="bytes=2-5")
        self.assertEqual(
            next(response.streaming_content).decode(), self.test_str_1[2:6]
        )
        self.assertEqual(response.status_code, 206)
        self.assertEqual(
            response.headers["Content-Range"], f"bytes 2-5/{len(self.test_str_1)}"
        )
        self.assertEqual(response.headers["Content-Length"], "4")
        self.assertEqual(response.headers["Accept-Ranges"], "bytes")

    def test_range_request_end_of_file(self):
        """Test range request for last few bytes of file"""
        response = self._get_file(self.test_name_1, HTTP_RANGE="bytes=-4")
        self.assertEqual(
            next(response.streaming_content).decode(), self.test_str_1[-4:]
        )
        self.assertEqual(response.status_code, 206)

    def test_range_request_beyond_eof(self):
        """Test range request with start beyond file size"""
        response = self._get_file(
            self.test_name_1,
            HTTP_RANGE=f"bytes={len(self.test_str_1) + 1}-{len(self.test_str_1) + 4}",
        )
        self.assertEqual(response.status_code, 200)  # Should return full file
        self.assertEqual(next(response.streaming_content).decode(), self.test_str_1)

    def test_range_request_malformed(self):
        """Test malformed range header"""
        response = self._get_file(self.test_name_1, HTTP_RANGE="bytes=invalid")
        self.assertEqual(response.status_code, 200)  # Should return full file
        self.assertEqual(next(response.streaming_content).decode(), self.test_str_1)

    def test_range_request_multiple_ranges(self):
        """Test multiple ranges - should return full file as we don't support multipart responses"""
        response = self._get_file(self.test_name_1, HTTP_RANGE="bytes=0-2,4-6")
        self.assertEqual(response.status_code, 200)  # Should return full file
        self.assertEqual(next(response.streaming_content).decode(), self.test_str_1)

    def test_range_request_html_file(self):
        """Test range requests on HTML files that get modified - should return full file"""
        response = self._get_file(self.script_name, HTTP_RANGE="bytes=0-10")
        # Should return full modified file, not range
        content = f"<html><head>{sandbox_injection}<script>test</script></head><body></body></html>"
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content.decode("utf-8"), content)

    def test_range_request_large_file(self):
        """Test range request on a larger file to verify streaming"""
        large_str = "Large text file " * 1024  # ~16KB file
        large_file = "large.txt"

        with zipfile.ZipFile(self.zip_path, "a") as zf:
            zf.writestr(large_file, large_str)

        # Request middle section of file
        start = 1024
        end = 2048
        response = self._get_file(large_file, HTTP_RANGE=f"bytes={start}-{end}")

        content = next(response.streaming_content).decode()
        self.assertEqual(content, large_str[start : end + 1])
        self.assertEqual(response.status_code, 206)
        self.assertEqual(response.headers["Content-Length"], str(end - start + 1))

    def test_options_request_accept_ranges_html(self):
        """Test OPTIONS request for HTML file returns Accept-Ranges: none"""
        response = self._get_file(self.script_name, REQUEST_METHOD="OPTIONS")
        self.assertEqual(response.headers["Accept-Ranges"], "none")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content.decode(), "")

    def test_options_request_accept_ranges_binary(self):
        """Test OPTIONS request for non-HTML file returns Accept-Ranges: bytes"""
        response = self._get_file(
            self.test_name_1,
            REQUEST_METHOD="OPTIONS",  # This is a .txt file
        )
        self.assertEqual(response.headers["Accept-Ranges"], "bytes")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content.decode(), "")

    def test_accept_ranges_header_html(self):
        """Test Accept-Ranges header is 'none' for HTML files"""
        response = self._get_file(self.script_name)  # HTML file
        self.assertEqual(response.headers["Accept-Ranges"], "none")

    def test_accept_ranges_header_binary(self):
        """Test Accept-Ranges header is 'bytes' for non-HTML files"""
        response = self._get_file(self.test_name_1)  # txt file
        self.assertEqual(response.headers["Accept-Ranges"], "bytes")


@override_option("Deployment", "ZIP_CONTENT_URL_PATH_PREFIX", "prefix_test/")
class UrlPrefixZipContentTestCase(ZipContentTestCase):
    pass


@override_settings(
    CACHES={
        **settings.CACHES,
        "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
    }
)
@override_option("Paths", "CONTENT_DIR", tempfile.mkdtemp())
class PeerZipContentCacheTestCase(TestCase):
    databases = "__all__"
    peer_base_url = "http://peer.example:8080/"

    def setUp(self):
        cache.clear()
        NetworkLocation.objects.create(base_url=self.peer_base_url)
        self.filename = f"{uuid.uuid4().hex}.zip"
        self.zip_path = get_content_storage_file_path(self.filename)
        os.makedirs(os.path.dirname(self.zip_path), exist_ok=True)
        self.addCleanup(self._remove_local_zip)

        peer_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, peer_dir)
        self.peer_zip_path = os.path.join(peer_dir, self.filename)
        with zipfile.ZipFile(self.peer_zip_path, "w") as zf:
            zf.writestr("index.html", "<html><body>peer</body></html>")

    def _remove_local_zip(self):
        with contextlib.suppress(FileNotFoundError):
            os.remove(self.zip_path)

    def _write_local_zip(self, body="local"):
        with zipfile.ZipFile(self.zip_path, "w") as zf:
            zf.writestr("index.html", f"<html><body>{body}</body></html>")

    def _get(self, path):
        environ = {}
        setup_testing_defaults(environ)
        environ["PATH_INFO"] = path
        return generate_zip_content_response(environ)

    def _get_from_peer(self):
        with mock.patch(
            "kolibri.core.content.zip_wsgi.RemoteFile",
            side_effect=lambda filepath, remote_url: self.peer_zip_path,
        ):
            return self._get(
                f"/{quote(self.peer_base_url, safe='')}/{self.filename}/index.html"
            )

    def test_peer_response_not_served_for_local_request(self):
        peer_response = self._get_from_peer()
        self.assertIn("peer", peer_response.content.decode())

        self._write_local_zip()
        local_response = self._get(f"/{self.filename}/index.html")

        self.assertIn("local", local_response.content.decode())
        self.assertNotIn("peer", local_response.content.decode())

    def test_local_response_served_from_cache(self):
        self._write_local_zip()
        self._get(f"/{self.filename}/index.html")
        self._write_local_zip(body="rewritten")

        response = self._get(f"/{self.filename}/index.html")

        self.assertIn("local", response.content.decode())

    def test_unknown_peer_url_uses_local_archive_when_available(self):
        NetworkLocation.objects.filter(base_url=self.peer_base_url).delete()
        for peer in (self.peer_base_url, "http://peer.example:8080/my school/"):
            with self.subTest(peer=peer):
                path = f"/{quote(peer, safe='')}/{self.filename}/index.html"
                with mock.patch(
                    "kolibri.core.content.zip_wsgi.RemoteFile", side_effect=OSError
                ) as remote_file:
                    self.assertEqual(self._get(path).status_code, 404)
                remote_file.assert_not_called()
                self._write_local_zip()
                response = self._get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn("local", response.content.decode())
                self._remove_local_zip()
                cache.clear()
