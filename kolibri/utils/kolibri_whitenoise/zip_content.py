import calendar
import html
import os
import re
import zipfile
from collections import namedtuple
from contextlib import closing
from contextlib import ExitStack
from http import HTTPStatus
from io import BufferedIOBase
from io import BytesIO
from urllib.parse import unquote
from wsgiref.headers import Headers

from le_utils.constants.file_formats import BLOOMD
from le_utils.constants.file_formats import BLOOMPUB
from le_utils.constants.file_formats import H5P
from le_utils.constants.file_formats import HTML5
from le_utils.constants.file_formats import HTML5_ARTICLE
from le_utils.constants.file_formats import PERSEUS
from whitenoise.responders import NOT_ALLOWED_RESPONSE
from whitenoise.responders import Response

from kolibri.core.content.utils.paths import get_content_storage_file_path
from kolibri.core.content.utils.paths import get_content_storage_remote_url
from kolibri.core.discovery.utils.network.client import NetworkClient
from kolibri.utils.file_transfer import RemoteFile
from kolibri.utils.kolibri_whitenoise.html_injection import parse_html
from kolibri.utils.kolibri_whitenoise.static_files import EndRangeStaticFile


def add_security_headers(environ, headers):
    headers["Access-Control-Allow-Origin"] = "*"
    headers["Access-Control-Allow-Methods"] = "GET, OPTIONS"
    requested_headers = environ.get("HTTP_ACCESS_CONTROL_REQUEST_HEADERS", "")
    if requested_headers:
        headers["Access-Control-Allow-Headers"] = requested_headers
    # restrict CSP to only allow resources to be loaded from self, to prevent info leakage
    # (e.g. via passing user info out as GET parameters to an attacker's server), or inadvertent data usage
    headers["Content-Security-Policy"] = (
        "default-src 'self' 'unsafe-inline' 'unsafe-eval' data: blob:"
    )


def normalize_entry_path(embedded_filepath):
    # Sometimes due to URL concatenation, we get URLs with double-slashes in them, like //path/to/file.html.
    # the zipped_filename and embedded_filepath are defined by the capturing groups of path_regex below.
    # If the embedded_filepath contains a leading slash because of an input URL like:
    # /zipcontent/filename.zip//file.html
    # then the embedded_filepath will have a value of "/file.html"
    # we detect this leading slash in embedded_filepath and remove it.
    if embedded_filepath.startswith("/"):
        embedded_filepath = embedded_filepath[1:]
    # Any double-slashes later in the URL will be present as double-slashes, such as:
    # /zipcontent/filename.zip/path//file.html
    # giving an embedded_filepath value of "path//file.html"
    # Normalize the path by converting double-slashes occurring later in the path to a single slash.
    # This would change our example embedded_filepath to "path/file.html" which will resolve properly.
    embedded_filepath = embedded_filepath.replace("//", "/")
    # if no path, or a directory, is being referenced, look for an index.html file
    if not embedded_filepath or embedded_filepath.endswith("/"):
        embedded_filepath += "index.html"
    return embedded_filepath


def is_html_entry(entry):
    return entry.lower().endswith(("html", "htm"))


archive_file_types = (HTML5, H5P, BLOOMPUB, BLOOMD, PERSEUS, HTML5_ARTICLE)
archive_file_extension_match = "|".join(archive_file_types)

# Allows a base url to be passed in the main
# URL and allow relative paths within the loaded HTML5 zip file
# to maintain the base URL reference. This means when loading
# from remote URLs, the HTML5 zip can be incrementally loaded based on
# the base URL, rather than having to load the entire zip file before
# loading the HTML5 content.
path_regex = re.compile(
    r"/(?:(?P<base_url>(?![a-f0-9]{32}\.(?:"
    + archive_file_extension_match
    + r"))[^/]+)/)?(?P<zipped_filename>[a-f0-9]{32}\.(?:"
    + archive_file_extension_match
    + r"))/(?P<embedded_filepath>.*)"
)

ERROR_TEMPLATE = """
<html>
    <head>
        <meta name="sandbox-error" content="{error}">
    </head>
    <body>
    </body>
</html>
"""


def error_page(error):
    # The error string is built from untrusted input at several call sites
    # (the request path, a peer address from the URL), so escape it before
    # interpolating it into the HTML template.
    return ERROR_TEMPLATE.format(error=html.escape(error, quote=True)).encode()


class _ZipEntryHandle(BufferedIOBase):
    CHUNK_SIZE = 8192

    def __init__(self, entry_file, owner=None):
        self._entry_file = entry_file
        self._owner = owner
        self._position = 0

    def read(self, size=-1):
        data = self._entry_file.read(size)
        self._position += len(data)
        return data

    def seek(self, offset, whence=0):
        # Python 3.6's ZipExtFile has no seek: seekable() is False and seek() raises.
        if self._entry_file.seekable():
            self._position = self._entry_file.seek(offset)
            return self._position
        while self._position < offset and self.read(
            min(offset - self._position, self.CHUNK_SIZE)
        ):
            pass
        return self._position

    def close(self):
        self._entry_file.close()
        if self._owner is not None:
            self._owner.close()
        super().close()


_ZipEntryStat = namedtuple("_ZipEntryStat", ["st_size", "st_mtime"])
_ZipEntryFileEntry = namedtuple("_ZipEntryFileEntry", ["path", "stat"])


class _ZipErrorFile:
    def __init__(self, error):
        self.body = error_page(error)

    def get_response(self, method, request_headers):
        headers = [
            ("Content-Type", "text/html"),
            ("Content-Length", str(len(self.body))),
        ]
        body = BytesIO(self.body) if method != "HEAD" else None
        return Response(HTTPStatus.NOT_FOUND, headers, body)


class _FixedResponseFile:
    def __init__(self, response):
        self.response = response

    def get_response(self, method, request_headers):
        return self.response


class _SecurityHeadersFile:
    def __init__(self, static_file):
        self.static_file = static_file

    def get_response(self, method, request_headers):
        response = self.static_file.get_response(method, request_headers)
        headers = Headers(list(response.headers))
        add_security_headers(request_headers, headers)
        return response._replace(headers=headers.items())


def _missing_zip_message(zipped_filename):
    return f"{zipped_filename} is not a valid zip file"


def _missing_entry_message(entry, zipped_filename):
    return f'"{entry}" does not exist inside "{zipped_filename}"'


def _peer_unavailable_message(zipped_filename, remote_baseurl):
    return f"{zipped_filename} is either not available on the remote {remote_baseurl}, or cannot be fetched"


class ZipEntryStaticFile(EndRangeStaticFile):
    unavailable_errors = (FileNotFoundError,)

    def __init__(self, zip_path, entry, headers):
        self.zip_path = zip_path
        with ExitStack() as stack:
            zf = self.open_zip(stack)
            self.info = zf.getinfo(entry)
            self.html = parse_html(zf.read(self.info)) if is_html_entry(entry) else None
        super().__init__(zip_path, headers)

    def open_zip(self, stack):
        return stack.enter_context(zipfile.ZipFile(self.zip_path))

    def unavailable_message(self):
        return _missing_zip_message(os.path.basename(self.zip_path))

    def get_file_stats(self, path, encodings, stat_cache):
        try:
            mtime = calendar.timegm((*self.info.date_time, 0, 0, 0))
        except ValueError:
            mtime = 0
        size = len(self.html) if self.html is not None else self.info.file_size
        return {None: _ZipEntryFileEntry(path, _ZipEntryStat(size, mtime))}

    def open_file(self, path):
        if self.html is not None:
            return BytesIO(self.html)
        with ExitStack() as stack:
            entry_file = self.open_zip(stack).open(self.info)
            return _ZipEntryHandle(entry_file, stack.pop_all())

    def get_range_response(self, range_header, base_headers, file_handle):
        if self.html is not None:
            raise ValueError()
        return super().get_range_response(range_header, base_headers, file_handle)

    def get_response(self, method, request_headers):
        try:
            return super().get_response(method, request_headers)
        except self.unavailable_errors:
            return _ZipErrorFile(self.unavailable_message()).get_response(
                method, request_headers
            )


class PeerZipEntryStaticFile(ZipEntryStaticFile):
    unavailable_errors = (Exception,)

    def __init__(self, zip_path, entry, headers, remote_baseurl):
        self.remote_baseurl = remote_baseurl
        self.remote_url = get_content_storage_remote_url(
            os.path.basename(zip_path), baseurl=remote_baseurl
        )
        with ExitStack() as stack:
            # ZipFile never closes a file object it was given.
            remote_file = stack.enter_context(
                closing(RemoteFile(zip_path, self.remote_url))
            )
            self._zip = stack.enter_context(zipfile.ZipFile(remote_file))
            super().__init__(zip_path, entry, headers)
            self._remote = stack.pop_all()

    def open_zip(self, stack):
        return self._zip

    def open_file(self, path):
        if self.html is not None:
            return super().open_file(path)
        return _ZipEntryHandle(self._zip.open(self.info), self._remote.pop_all())

    def get_response(self, method, request_headers):
        try:
            return super().get_response(method, request_headers)
        finally:
            self._remote.close()

    def unavailable_message(self):
        return _peer_unavailable_message(
            os.path.basename(self.zip_path), self.remote_baseurl
        )


def find_zip_content_file(method, path, url_prefix, cache, build_entry_file):
    return _SecurityHeadersFile(
        _find_zip_content_file(
            method, path[len(url_prefix) - 1 :], url_prefix, cache, build_entry_file
        )
    )


def _find_zip_content_file(method, path, url_prefix, cache, build_entry_file):
    if method not in ("GET", "HEAD", "OPTIONS"):
        return _FixedResponseFile(NOT_ALLOWED_RESPONSE)
    match = path_regex.match(path)
    if match is None:
        return _ZipErrorFile(f"Path not found: {path}")
    remote_baseurl, zipped_filename, entry = match.groups()
    entry = normalize_entry_path(entry)
    if method == "OPTIONS":
        accept_ranges = "none" if is_html_entry(entry) else "bytes"
        return _FixedResponseFile(
            Response(
                HTTPStatus.OK,
                [("Accept-Ranges", accept_ranges), ("Content-Length", "0")],
                None,
            )
        )
    zip_path = get_content_storage_file_path(zipped_filename)
    url = f"{url_prefix}{zipped_filename}/{entry}"
    if not os.path.exists(zip_path):
        if not remote_baseurl:
            return _ZipErrorFile(_missing_zip_message(zipped_filename))
        return _get_peer_zip_entry_file(
            zip_path,
            zipped_filename,
            entry,
            url,
            unquote(remote_baseurl),
            build_entry_file,
        )
    static_file = cache.get(url)
    if static_file is None or static_file.zip_path != zip_path:
        try:
            static_file = build_entry_file(ZipEntryStaticFile, zip_path, entry, url)
        except KeyError:
            return _ZipErrorFile(_missing_entry_message(entry, zipped_filename))
        cache[url] = static_file
    return static_file


def _get_peer_zip_entry_file(
    zip_path, zipped_filename, entry, url, remote_baseurl, build_entry_file
):
    if NetworkClient.known_location_for_address(remote_baseurl) is None:
        return _ZipErrorFile(f"{remote_baseurl} is not a known peer")
    try:
        return build_entry_file(
            PeerZipEntryStaticFile, zip_path, entry, url, remote_baseurl
        )
    except KeyError:
        return _ZipErrorFile(_missing_entry_message(entry, zipped_filename))
    except Exception:
        return _ZipErrorFile(_peer_unavailable_message(zipped_filename, remote_baseurl))
