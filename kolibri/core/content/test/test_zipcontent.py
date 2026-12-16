import codecs
import contextlib
import hashlib
import os
import shutil
import tempfile
import uuid
import zipfile
from collections import namedtuple
from unittest import mock
from urllib.parse import quote
from wsgiref.headers import Headers
from wsgiref.util import setup_testing_defaults

from django.test import override_settings
from django.test import TestCase

from kolibri.core.content.utils.paths import get_content_storage_file_path
from kolibri.core.content.utils.paths import get_zip_content_base_path
from kolibri.core.content.zip_wsgi import INITIALIZE_SANDBOX_FROM_IFRAME
from kolibri.core.content.zip_wsgi import parse_html
from kolibri.core.discovery.models import NetworkLocation
from kolibri.deployment.default.alt_wsgi import generate_alt_wsgi_application
from kolibri.utils.tests.helpers import override_option

sandbox_injection = (
    f'<script type="text/javascript">{INITIALIZE_SANDBOX_FROM_IFRAME}</script>'
)

_Response = namedtuple("_Response", ["status_code", "headers", "content"])


def _call(app, path, environ=None):
    if environ is None:
        environ = {}
        setup_testing_defaults(environ)
    environ["PATH_INFO"] = get_zip_content_base_path() + path.lstrip("/")
    started = []
    body = app(
        environ,
        lambda status, headers, exc_info=None: started.append((status, headers)),
    )
    try:
        content = b"".join(body)
    finally:
        if hasattr(body, "close"):
            body.close()
    status, headers = started[0]
    return _Response(int(status.split()[0]), Headers(headers), content)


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

        self.app = generate_alt_wsgi_application()
        self.environ = {}
        setup_testing_defaults(self.environ)

    def _get_file(self, file_name, base_url=None, **kwargs):
        if base_url is None:
            base_url = self.zip_file_base_url
        self.environ.update(kwargs)
        return _call(self.app, base_url + file_name, self.environ)

    def _last_modified(self, file_name):
        return self._get_file(file_name).headers["Last-Modified"]

    def test_zip_file_internal_file_access(self):
        # test reading the data from file #1 inside the zip
        response = self._get_file(self.test_name_1)
        self.assertEqual(response.content.decode(), self.test_str_1)

        # test reading the data from file #2 inside the zip
        response = self._get_file(self.test_name_2)
        self.assertEqual(response.content.decode(), self.test_str_2)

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
            self.test_name_1,
            HTTP_IF_MODIFIED_SINCE=self._last_modified(self.test_name_1),
        )
        self.assertEqual(response.status_code, 304)

    def test_last_modified_set_on_response(self):
        response = self._get_file(self.test_name_1)
        self.assertIsNotNone(response.headers.get("Last-Modified"))

    def test_cache_control_set_on_response(self):
        response = self._get_file(self.test_name_1)
        self.assertEqual(
            response.headers["Cache-Control"], "max-age=315360000, public, immutable"
        )

    def test_content_security_policy_header_http_host(self):
        response = self._get_file(self.test_name_1, HTTP_HOST="testserver.com")
        self.assertEqual(
            response.headers.get("Content-Security-Policy"),
            "default-src 'self' 'unsafe-inline' 'unsafe-eval' data: blob:",
        )

    def test_content_security_policy_header_server_name(self):
        self.environ.pop("HTTP_HOST")
        response = self._get_file(self.test_name_1, SERVER_NAME="testserver.com")
        self.assertEqual(
            response.headers.get("Content-Security-Policy"),
            "default-src 'self' 'unsafe-inline' 'unsafe-eval' data: blob:",
        )

    @override_settings(USE_X_FORWARDED_HOST=True)
    def test_content_security_policy_header_forward_for(self):
        response = self._get_file(
            self.test_name_1,
            HTTP_X_FORWARDED_HOST="testserver:1234",
        )
        self.assertEqual(
            response.headers.get("Content-Security-Policy"),
            "default-src 'self' 'unsafe-inline' 'unsafe-eval' data: blob:",
        )

    def test_access_control_allow_origin_header(self):
        response = self._get_file(self.test_name_1)
        self.assertEqual(response.headers.get("Access-Control-Allow-Origin"), "*")
        response = self._get_file(self.test_name_1, REQUEST_METHOD="OPTIONS")
        self.assertEqual(response.headers.get("Access-Control-Allow-Origin"), "*")

    def test_options_returns_empty(self):
        response = self._get_file(self.test_name_1, REQUEST_METHOD="OPTIONS")
        self.assertEqual(response.content.decode(), "")

    def test_x_frame_options_header(self):
        response = response = self._get_file(self.test_name_1)
        self.assertEqual(response.headers.get("X-Frame-Options", ""), "")

    def test_access_control_allow_headers(self):
        headerval = "X-Penguin-Dance-Party"
        response = self._get_file(
            self.test_name_1,
            REQUEST_METHOD="OPTIONS",
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS=headerval,
        )
        self.assertEqual(
            response.headers.get("Access-Control-Allow-Headers", ""), headerval
        )
        response = self._get_file(
            self.test_name_1,
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS=headerval,
        )
        self.assertEqual(
            response.headers.get("Access-Control-Allow-Headers", ""), headerval
        )

    def test_request_for_html_no_head_return_sandbox_modified_html(self):
        response = self._get_file("")
        self.assertEqual(
            response.content.decode("utf-8"), f"<html>{sandbox_injection}</html>"
        )

    def test_request_for_html_body_no_script_return_sandbox_modified_html(self):
        response = self._get_file(self.other_name)
        self.assertEqual(
            response.content.decode("utf-8"),
            f"<html><head>{sandbox_injection}</head></html>",
        )

    def test_request_for_html_body_script_return_sandbox_modified_html(self):
        response = self._get_file(self.script_name)
        content = f"<html><head>{sandbox_injection}<script>test</script></head></html>"
        self.assertEqual(response.content.decode("utf-8"), content)

    def test_request_for_html_body_script_with_extra_slash_return_sandbox_modified_html(
        self,
    ):
        response = self._get_file("/" + self.script_name)
        content = f"<html><head>{sandbox_injection}<script>test</script></head></html>"
        self.assertEqual(response.content.decode("utf-8"), content)

    def test_request_for_embedded_file_return_embedded_file(self):
        response = self._get_file(self.embedded_file_name)
        self.assertEqual(response.content.decode(), self.embedded_file_str)

    def test_request_for_embedded_file_with_double_slashes_return_embedded_file(self):
        response = self._get_file(self.embedded_file_name.replace("/", "//"))
        self.assertEqual(response.content.decode(), self.embedded_file_str)

    def test_request_for_html_doctype_return_with_doctype(self):
        response = self._get_file(self.doctype_name)
        content = (
            f"{self.doctype}<html><head>{sandbox_injection}"
            "<script>test</script></head></html>"
        )
        self.assertEqual(response.content.decode("utf-8"), content)

    def test_request_for_html5_doctype_return_with_doctype(self):
        response = self._get_file(self.html5_doctype_name)
        content = (
            f"{self.html5_doctype}<html><head>{sandbox_injection}"
            "<script>test</script></head></html>"
        )
        self.assertEqual(response.content.decode("utf-8"), content)

    def test_request_for_html_body_script_return_correct_length_header(self):
        response = self._get_file(self.script_name)
        expected_content = (
            f"<html><head>{sandbox_injection}<script>test</script></head></html>"
        )
        file_size = len(expected_content)
        self.assertEqual(int(response.headers["Content-Length"]), file_size)

    def test_request_for_html_empty_html(self):
        response = self._get_file(self.empty_html_name)
        self.assertEqual(response.content.decode("utf-8"), sandbox_injection)

    def test_request_for_html_non_utf8_charset_return_original_bytes(self):
        name = "cp1251.html"
        page = (
            '<html><head><meta charset="windows-1251"></head>'
            "<body><p>Привет, мир</p></body></html>"
        ).encode("cp1251")
        with zipfile.ZipFile(self.zip_path, "a") as zf:
            zf.writestr(name, page)

        response = self._get_file(name)

        meta = b'<meta charset="windows-1251">'
        meta_end = page.index(meta) + len(meta)
        self.assertEqual(
            response.content,
            page[:meta_end] + sandbox_injection.encode() + page[meta_end:],
        )
        self.assertEqual(response.headers["Content-Type"], "text/html")

    def test_not_modified_response_when_if_modified_since_header_set_index_file(self):
        response = self._get_file(
            "", HTTP_IF_MODIFIED_SINCE=self._last_modified(self.index_name)
        )
        self.assertEqual(response.status_code, 304)

    def test_not_modified_response_when_if_modified_since_header_set_other_html_file(
        self,
    ):
        response = self._get_file(
            self.other_name,
            HTTP_IF_MODIFIED_SINCE=self._last_modified(self.other_name),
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
        self.assertEqual(response.content.decode(), self.test_str_1)
        self.assertEqual(response.headers["Accept-Ranges"], "bytes")
        self.assertEqual(response.status_code, 200)

    def test_range_request_partial_file(self):
        """Test successful range request for partial file"""
        response = self._get_file(self.test_name_1, HTTP_RANGE="bytes=2-5")
        self.assertEqual(response.content.decode(), self.test_str_1[2:6])
        self.assertEqual(response.status_code, 206)
        self.assertEqual(
            response.headers["Content-Range"], f"bytes 2-5/{len(self.test_str_1)}"
        )
        self.assertEqual(response.headers["Content-Length"], "4")
        self.assertEqual(response.headers["Accept-Ranges"], "bytes")

    def test_range_request_end_of_file(self):
        """Test range request for last few bytes of file"""
        response = self._get_file(self.test_name_1, HTTP_RANGE="bytes=-4")
        self.assertEqual(response.content.decode(), self.test_str_1[-4:])
        self.assertEqual(response.status_code, 206)

    def test_range_request_beyond_eof(self):
        """Test range request with start beyond file size"""
        response = self._get_file(
            self.test_name_1,
            HTTP_RANGE=f"bytes={len(self.test_str_1) + 1}-{len(self.test_str_1) + 4}",
        )
        self.assertEqual(response.status_code, 416)
        self.assertEqual(
            response.headers["Content-Range"], f"bytes */{len(self.test_str_1)}"
        )

    def test_range_request_malformed(self):
        """Test malformed range header"""
        response = self._get_file(self.test_name_1, HTTP_RANGE="bytes=invalid")
        self.assertEqual(response.status_code, 200)  # Should return full file
        self.assertEqual(response.content.decode(), self.test_str_1)

    def test_range_request_multiple_ranges(self):
        response = self._get_file(self.test_name_1, HTTP_RANGE="bytes=0-2,4-6")
        self.assertEqual(response.status_code, 206)
        self.assertTrue(
            response.headers["Content-Type"].startswith("multipart/byteranges;")
        )
        size = len(self.test_str_1)
        self.assertIn(
            f"Content-Range: bytes 0-2/{size}\r\n\r\n{self.test_str_1[0:3]}\r\n".encode(),
            response.content,
        )
        self.assertIn(
            f"Content-Range: bytes 4-6/{size}\r\n\r\n{self.test_str_1[4:7]}\r\n".encode(),
            response.content,
        )

    def test_range_request_html_file(self):
        """Test range requests on HTML files that get modified - should return full file"""
        response = self._get_file(self.script_name, HTTP_RANGE="bytes=0-10")
        # Should return full modified file, not range
        content = f"<html><head>{sandbox_injection}<script>test</script></head></html>"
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

        content = response.content.decode()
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


@override_option("Paths", "CONTENT_DIR", tempfile.mkdtemp())
class PeerZipContentCacheTestCase(TestCase):
    databases = "__all__"
    peer_base_url = "http://peer.example:8080/"

    def setUp(self):
        self.app = generate_alt_wsgi_application()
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
        return _call(self.app, path)

    def _get_from_peer(self):
        with mock.patch(
            "kolibri.utils.kolibri_whitenoise.RemoteFile",
            side_effect=lambda filepath, remote_url: open(self.peer_zip_path, "rb"),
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
                    "kolibri.utils.kolibri_whitenoise.RemoteFile", side_effect=OSError
                ) as remote_file:
                    self.assertEqual(self._get(path).status_code, 404)
                remote_file.assert_not_called()
                self._write_local_zip()
                response = self._get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn("local", response.content.decode())
                self._remove_local_zip()


class ParseHtmlEdgeCasesTestCase(TestCase):
    def _assert_inserted_at(self, content, offset):
        self.assertEqual(
            parse_html(content),
            content[:offset] + sandbox_injection.encode() + content[offset:],
        )

    def _assert_inserted_after_first(self, content, tag):
        self._assert_inserted_at(content, content.index(tag) + len(tag))

    def _assert_inserted_after_last(self, content, tag):
        self._assert_inserted_at(content, content.rindex(tag) + len(tag))

    def test_head_in_comment_skipped(self):
        content = b"<!-- a > b <head></head> --><html><head></head><body></body></html>"
        self._assert_inserted_after_last(content, b"<head>")

    def test_only_head_in_comment_fallback(self):
        content = b"<!-- <head></head> --><html><body></body></html>"
        self._assert_inserted_after_last(content, b"<html>")

    def test_html_in_comment_skipped(self):
        content = b"<!-- <html><head></head></html> --><html><body></body></html>"
        self._assert_inserted_after_last(content, b"<html>")

    def test_head_in_script_before_real_head(self):
        content = b'<html><script>var x = "<head>";</script><head></head></html>'
        self._assert_inserted_after_last(content, b"<head>")

    def test_head_in_style_before_real_head(self):
        content = b'<html><style>.x { content: "<head>" }</style><head></head></html>'
        self._assert_inserted_after_last(content, b"<head>")

    def test_head_in_malformed_tag(self):
        content = b"<html><script <head>></script><head></head></html>"
        self._assert_inserted_after_last(content, b"<head>")

    def test_head_in_malformed_div_tag(self):
        content = b"<html><div <head> class='foo'><head></head></div></html>"
        self._assert_inserted_after_first(content, b"<html>")

    def test_head_in_cdata_section(self):
        content = b"<html><![CDATA[ <head> ]]><head></head></html>"
        self._assert_inserted_after_first(content, b"<html>")

    def test_multiple_head_tags(self):
        content = b"<html><head></head><head></head><body></body></html>"
        self._assert_inserted_after_first(content, b"<head>")

    def test_head_with_newlines_and_whitespace(self):
        content = (
            b'<html><head \n  class="foo"\n  lang="en"\n></head><body></body></html>'
        )
        self._assert_inserted_after_first(content, b'lang="en"\n>')

    def test_mixed_case_head_tag(self):
        for tag in [b"<HEAD>", b"<Head>", b"<hEaD>", b"<heAD>"]:
            content = b"<html>" + tag + b"</head><body></body></html>"
            self._assert_inserted_after_first(content, tag)

    def test_mixed_case_html_tag(self):
        for tag in [b"<HTML>", b"<Html>", b"<hTmL>"]:
            content = tag + b"<body></body></html>"
            self._assert_inserted_after_first(content, tag)

    def test_utf8_bom_preserved(self):
        bom = b"\xef\xbb\xbf"
        content = bom + b"<!DOCTYPE html><html><head></head><body></body></html>"
        self._assert_inserted_after_first(content, b"<head>")

    def test_xhtml_self_closing_head(self):
        content = b"<html><head /><body></body></html>"
        self._assert_inserted_after_first(content, b"<head />")

    def test_head_with_many_attributes(self):
        content = b'<html><head lang="en" data-foo="bar" class="main" id="head1"></head></html>'
        self._assert_inserted_after_first(content, b'id="head1">')

    def test_bare_body_content(self):
        self._assert_inserted_at(b"<body><p>Hello world</p></body>", 0)

    def test_just_text_content(self):
        self._assert_inserted_at(b"Hello, this is just plain text", 0)

    def test_html_with_xml_declaration(self):
        content = b'<?xml version="1.0"?><!DOCTYPE html><html><head></head><body></body></html>'
        self._assert_inserted_after_first(content, b"<head>")

    def test_frameset_html(self):
        content = b"<html><head><title>Frames</title></head><frameset><frame src='a.html'></frameset></html>"
        self._assert_inserted_after_first(content, b"<head>")

    def test_head_immediately_after_doctype(self):
        content = b"<!DOCTYPE html><head></head><body></body>"
        self._assert_inserted_after_first(content, b"<head>")

    def test_comment_and_doctype_without_head(self):
        content = b"\n<!-- c -->\n<!DOCTYPE html>\n<p>x</p>"
        self._assert_inserted_after_first(content, b"<!DOCTYPE html>")

    def test_utf8_bom_without_head(self):
        bom = b"\xef\xbb\xbf"
        self._assert_inserted_at(bom + b"<p>x</p>", len(bom))

    def test_utf8_bom_and_doctype_without_head(self):
        content = b"\xef\xbb\xbf<!DOCTYPE html><p>x</p>"
        self._assert_inserted_after_first(content, b"<!DOCTYPE html>")

    def test_xml_declaration_and_doctype_without_head(self):
        content = b'<?xml version="1.0"?><!DOCTYPE html><p>x</p>'
        self._assert_inserted_after_first(content, b"<!DOCTYPE html>")

    def test_head_in_title_skipped(self):
        content = b"<html><title><head></title><head>"
        self._assert_inserted_after_last(content, b"<head>")

    def test_head_after_body_content_ignored(self):
        self._assert_inserted_at(b"<body><p></p><head></head>", 0)

    def test_comment_closed_by_bang(self):
        content = b"<html><!-- x --!><head>"
        self._assert_inserted_after_last(content, b"<head>")

    def _padded_to(self, prefix, meta, end, open_tag=b"<title>", close_tag=b"</title>"):
        filler = end - len(prefix) - len(open_tag) - len(close_tag) - len(meta)
        content = prefix + open_tag + b"x" * filler + close_tag + meta
        self.assertEqual(len(content), end)
        return content

    def test_head_charset_meta_near_prescan_limit(self):
        content = self._padded_to(b"<html><head>", b'<meta charset="utf-8">', 1000)
        self._assert_inserted_at(content, 1000)

    def test_body_charset_meta_pushed_past_prescan_limit(self):
        content = self._padded_to(
            b"<html><head></head><body>", b"<meta charset=utf-8>", 1024, b"<p>", b"</p>"
        )
        self._assert_inserted_at(content, 1024)

    def test_body_charset_meta_left_within_prescan_limit(self):
        content = self._padded_to(
            b"<html><head></head><body>",
            b"<meta charset=utf-8>",
            1024 - len(sandbox_injection),
            b"<p>",
            b"</p>",
        )
        self._assert_inserted_after_first(content, b"<head>")

    def test_head_charset_meta_after_noscript(self):
        content = self._padded_to(
            b"<html><head><noscript><img></noscript>", b"<meta charset=utf-8>", 1200
        )
        self._assert_inserted_at(content, 1200)

    def test_head_http_equiv_meta_past_prescan_limit(self):
        content = self._padded_to(
            b"<html><head>",
            b'<META HTTP-EQUIV="Content-Type" content="text/html; charset=utf-8">',
            1200,
        )
        self._assert_inserted_at(content, 1200)

    def test_body_charset_meta_past_prescan_limit_ignored(self):
        content = self._padded_to(
            b"<html><head></head><body>", b"<meta charset=utf-8>", 1100, b"<p>", b""
        )
        self._assert_inserted_after_first(content, b"<head>")

    def test_body_charset_meta_starting_before_prescan_limit(self):
        meta = b"<meta charset=windows-1251>"
        for start in (1000, 1023):
            content = self._padded_to(
                b"<html><head></head><body>", meta, start + len(meta), b"<p>", b""
            )
            self._assert_inserted_after_first(content, meta)

    def test_body_charset_meta_starting_at_prescan_limit_ignored(self):
        meta = b"<meta charset=windows-1251>"
        content = self._padded_to(
            b"<html><head></head><body>", meta, 1024 + len(meta), b"<p>", b""
        )
        self._assert_inserted_after_first(content, b"<head>")

    def test_long_body_charset_meta_ending_near_prescan_limit(self):
        meta = b'<meta charset=utf-8 content="' + b"x" * 200 + b'">'
        content = self._padded_to(
            b"<html><head></head><body>", meta, 1000, b"<p>", b"</p>"
        )
        self._assert_inserted_after_first(content, meta)

    def test_head_charset_meta_after_other_head_start_tags(self):
        content = b"<html><head><link href=a.css><base href=/><template></template><basefont><bgsound><noframes></noframes><meta charset=utf-8><title>t</title>"
        self._assert_inserted_after_first(content, b"<meta charset=utf-8>")

    def test_bogus_end_tag_comment_keeps_head_region(self):
        content = b"<!DOCTYPE html><html></ x><head class='a>b'><title>t</title>"
        self._assert_inserted_after_first(content, b"<head class='a>b'>")

    def test_charset_meta_in_comment_ignored(self):
        content = b"<html><head><!-- a > <meta charset=utf-8> --><title>t</title>"
        self._assert_inserted_after_first(content, b"<head>")

    def test_charset_in_other_attribute_value_ignored(self):
        content = b'<html><head><meta name=description content="charset=utf-8"><meta charset=utf-8>'
        self._assert_inserted_after_last(content, b"<meta charset=utf-8>")

    def test_charset_meta_with_bracket_in_quoted_value(self):
        content = b'<html><head><meta content="a>b" charset=utf-8><title>t</title>'
        self._assert_inserted_after_first(content, b"charset=utf-8>")

    def test_charset_meta_after_comment_opener_in_script(self):
        content = b'<html><head><script>x="<!--</div>"</script><meta charset=utf-8>'
        self._assert_inserted_after_first(content, b"<meta charset=utf-8>")

    def test_charset_meta_after_quote_in_unquoted_value(self):
        content = b"<html><head><meta name=x content=it's><meta charset=windows-1251><title>a</title><script>v='1'</script>"
        self._assert_inserted_after_first(content, b"<meta charset=windows-1251>")

    def test_content_type_meta_without_charset_ignored(self):
        content = b"<html><head><meta http-equiv=Content-Type content=text/html><meta charset=windows-1251><title>t</title>"
        self._assert_inserted_after_first(content, b"<meta charset=windows-1251>")

    def test_content_type_meta_with_spaces_around_equals(self):
        content = self._padded_to(
            b"<html><head></head><body>",
            b'<meta http-equiv=Content-Type content="text/html; charset = windows-1251">',
            1000,
            b"<p>",
            b"</p>",
        )
        self._assert_inserted_at(content, 1000)

    def test_charset_meta_after_empty_charset_meta(self):
        content = self._padded_to(
            b'<html><head><meta charset="">', b"<meta charset=windows-1251>", 1000
        )
        self._assert_inserted_at(content, 1000)

    def test_charset_meta_after_unknown_label_meta(self):
        content = self._padded_to(
            b'<html><head><meta charset="utf8mb4">',
            b"<meta charset=windows-1251>",
            1000,
        )
        self._assert_inserted_at(content, 1000)

    def test_charset_meta_with_label_python_lacks_near_prescan_limit(self):
        content = self._padded_to(
            b"<html><head>", b'<meta charset="windows-874">', 1000
        )
        self._assert_inserted_at(content, 1000)

    def test_charset_meta_after_non_encoding_label_meta(self):
        content = self._padded_to(
            b"<html><head><meta charset=rot13>", b"<meta charset=utf-8>", 967
        )
        self._assert_inserted_at(content, 967)

    def test_content_type_meta_first_duplicate_attribute_wins(self):
        content = b'<html><head><meta http-equiv=Content-Type http-equiv=refresh content="charset=utf-8"><title>t</title>'
        self._assert_inserted_after_first(content, b'charset=utf-8">')

    def test_empty_comment_closes_at_once(self):
        content = b"<html><!--><head><title>t</title>"
        self._assert_inserted_after_first(content, b"<head>")

    def test_br_end_tag_ends_head_region(self):
        content = b"<html></br><head><title>t</title>"
        self._assert_inserted_after_first(content, b"<html>")

    def test_charset_meta_after_doctype_without_head(self):
        content = b"<!DOCTYPE html><meta charset=windows-1251><title>t</title>"
        self._assert_inserted_after_first(content, b"<meta charset=windows-1251>")

    def _assert_utf16_inserted_after(self, codec, page, tag):
        page = "\ufeff" + page
        offset = page.index(tag) + len(tag)
        self.assertEqual(
            parse_html(page.encode(codec)),
            (page[:offset] + sandbox_injection + page[offset:]).encode(codec),
        )

    def test_utf16le_page_gets_utf16le_script_after_head(self):
        self._assert_utf16_inserted_after(
            "utf-16-le",
            "<!DOCTYPE html><html><head><title>Привет</title></head><body>Мир</body></html>",
            "<head>",
        )

    def test_utf16be_page_without_head_gets_script_after_doctype(self):
        self._assert_utf16_inserted_after(
            "utf-16-be",
            "<!DOCTYPE html><p>Привет</p>",
            "<!DOCTYPE html>",
        )

    def test_utf16_page_with_non_bmp_character_before_head(self):
        self._assert_utf16_inserted_after(
            "utf-16-le",
            "<!-- 😀 --><html><head><title>t</title></head>",
            "<head>",
        )

    def test_utf16_page_with_odd_byte_count_keeps_trailing_byte(self):
        page = codecs.BOM_UTF16_LE + "<html><head>".encode("utf-16-le")
        self.assertEqual(
            parse_html(page + b"x"),
            page + sandbox_injection.encode("utf-16-le") + b"x",
        )
