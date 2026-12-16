import calendar
import mimetypes
import os
import re
import secrets
import stat
import threading
import zipfile
from collections import namedtuple
from collections import OrderedDict
from contextlib import closing
from contextlib import ExitStack
from gzip import GzipFile
from http import HTTPStatus
from io import BufferedIOBase
from io import BytesIO
from urllib.parse import parse_qs
from urllib.parse import unquote
from urllib.parse import urljoin
from wsgiref.headers import Headers

from django.contrib.staticfiles import finders
from django.core.exceptions import SuspiciousFileOperation
from django.core.files.storage import FileSystemStorage
from django.utils._os import safe_join
from whitenoise import WhiteNoise
from whitenoise.responders import FileEntry
from whitenoise.responders import MissingFileError
from whitenoise.responders import NOT_ALLOWED_RESPONSE
from whitenoise.responders import Response
from whitenoise.responders import StaticFile
from whitenoise.string_utils import decode_path_info

from kolibri.core.content.utils.paths import get_content_storage_file_path
from kolibri.core.content.utils.paths import get_content_storage_remote_url
from kolibri.core.content.zip_wsgi import add_security_headers
from kolibri.core.content.zip_wsgi import error_page
from kolibri.core.content.zip_wsgi import is_html_entry
from kolibri.core.content.zip_wsgi import normalize_entry_path
from kolibri.core.content.zip_wsgi import parse_html
from kolibri.core.content.zip_wsgi import path_regex
from kolibri.core.discovery.utils.network.client import NetworkClient
from kolibri.utils.file_transfer import RemoteFile

compressed_file_extensions = ("gz",)


class NotFoundStaticFile:
    """
    A special static file class to give a not found response,
    rather than letting it be further handled by the wrapped WSGI server.
    """

    def get_response(self, method, request_headers):
        return Response(status=HTTPStatus.NOT_FOUND, headers=[], file=None)


NOT_FOUND = NotFoundStaticFile()


def _get_file_path(root, path, prefix=None):
    if prefix:
        prefix = prefix + "/"
        if not path.startswith(prefix):
            return None
        path = path[len(prefix) :]
    return safe_join(root, path)


class FileFinder(finders.FileSystemFinder):
    """
    A modified version of the Django FileSystemFinder class
    which allows us to pass in arbitrary locations to find files
    """

    def __init__(self, locations):
        # List of locations with static files
        self.locations = []
        self.prefixes = set()
        # Maps dir paths to an appropriate storage instance
        self.storages = OrderedDict()
        if not isinstance(locations, (list, tuple)):
            raise TypeError("locations argument is not a tuple or list")
        for root in locations:
            prefix, root = root
            if not prefix:
                raise ValueError(
                    "Cannot use unprefixed locations for dynamic locations"
                )
            prefix = prefix.rstrip("/")
            if (prefix, root) not in self.locations:
                self.locations.append((prefix, root))
            self.prefixes.add(prefix)
        for prefix, root in self.locations:
            filesystem_storage = FileSystemStorage(location=root)
            filesystem_storage.prefix = prefix
            self.storages[root] = filesystem_storage

    def find_location(self, root, path, prefix=None):
        """
        Finds a requested static file in a location, returning the found
        absolute path (or ``None`` if no match).
        Vendored from Django to handle being passed a URL path instead of a file path.
        """
        path = _get_file_path(root, path, prefix)
        if path and os.path.exists(path):
            return path
        return None


class SlicedFile(BufferedIOBase):
    """
    A file like wrapper to handle seeking to the start byte of a range request
    and to return no further output once the end byte of a range request has
    been reached.
    Vendored from https://github.com/evansd/whitenoise/blob/master/whitenoise/responders.py
    as we cannot upgrade whitenoise due to Python 3.6 compatibility issues.
    """

    def __init__(self, fileobj, start, end):
        fileobj.seek(start)
        self.fileobj = fileobj
        self.remaining = end - start + 1

    def read(self, size=-1):
        if self.remaining <= 0:
            return b""
        if size < 0:
            size = self.remaining
        else:
            size = min(size, self.remaining)
        data = self.fileobj.read(size)
        self.remaining -= len(data)
        return data

    def close(self):
        self.fileobj.close()


# Multipart range amplification class: cf. Rack GHSA-x8cg-fq8g-mxfx.
MULTIPART_MAX_RANGES = 100
MAX_RANGES_HEADER = "X-Accept-Ranges-Max"


_RANGE_SPEC_RE = re.compile(r"([0-9]*)-([0-9]*)")


def _parse_range_specs(range_header):
    units, _, range_set = range_header.strip().partition("=")
    if units != "bytes":
        raise ValueError()
    specs = []
    for spec in range_set.split(","):
        spec = spec.strip()
        if not spec:
            continue
        match = _RANGE_SPEC_RE.fullmatch(spec)
        if match is None or spec == "-":
            raise ValueError()
        first, last = (int(pos) if pos else None for pos in match.groups())
        # RFC 9110 §14.1.1: last-pos < first-pos invalidates the whole header.
        if first is not None and last is not None and last < first:
            raise ValueError()
        specs.append((first, last))
        if len(specs) > MULTIPART_MAX_RANGES:
            break
    if not specs:
        raise ValueError()
    return specs


def _satisfiable_ranges(specs, size):
    ranges = []
    for first, last in specs:
        end = size - 1
        if first is None:
            start = max(size - last, 0)
        else:
            start = first
            if last is not None:
                end = min(last, end)
        if start < size:
            ranges.append((start, end))
    return ranges


def _coalesce_ranges(ranges):
    merged = []
    for start, end in sorted(ranges):
        if merged and start <= merged[-1][1] + 1:
            prev_start, prev_end = merged[-1]
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


_BytesSegment = namedtuple("_BytesSegment", ["data"])
_FileSegment = namedtuple("_FileSegment", ["start", "end"])


class MultiRangeFile(BufferedIOBase):
    def __init__(self, fileobj, ranges, boundary, content_type, size):
        self.fileobj = fileobj
        self._segments = []
        for start, end in ranges:
            preamble = f"--{boundary}\r\nContent-Type: {content_type}\r\nContent-Range: bytes {start}-{end}/{size}\r\n\r\n"
            self._segments.append(_BytesSegment(preamble.encode("latin-1")))
            self._segments.append(_FileSegment(start, end))
            self._segments.append(_BytesSegment(b"\r\n"))
        self._segments.append(_BytesSegment(f"--{boundary}--\r\n".encode("latin-1")))
        self.content_length = sum(
            len(seg.data) if isinstance(seg, _BytesSegment) else seg.end - seg.start + 1
            for seg in self._segments
        )
        self._index = 0
        self._offset = 0
        self._file_started = False
        self._file_remaining = 0

    def _advance(self):
        self._index += 1
        self._offset = 0
        self._file_started = False
        self._file_remaining = 0

    def _read_bytes_segment(self, data, want):
        take = min(want, len(data) - self._offset)
        chunk = data[self._offset : self._offset + take]
        self._offset += take
        if self._offset >= len(data):
            self._advance()
        return chunk

    def _read_file_segment(self, start, end, want):
        if not self._file_started:
            self.fileobj.seek(start)
            self._file_remaining = end - start + 1
            self._file_started = True
        chunk = (
            self.fileobj.read(min(want, self._file_remaining))
            if self._file_remaining
            else b""
        )
        self._file_remaining -= len(chunk)
        if self._file_remaining <= 0 or not chunk:
            self._advance()
        return chunk

    def _read_all(self):
        parts = []
        chunk = self.read(65536)
        while chunk:
            parts.append(chunk)
            chunk = self.read(65536)
        return b"".join(parts)

    def read(self, size=-1):
        if size is None or size < 0:
            return self._read_all()
        out = bytearray()
        while len(out) < size and self._index < len(self._segments):
            seg = self._segments[self._index]
            want = size - len(out)
            if isinstance(seg, _BytesSegment):
                out += self._read_bytes_segment(seg.data, want)
            else:
                out += self._read_file_segment(seg.start, seg.end, want)
        return bytes(out)

    def close(self):
        if self.fileobj is not None:
            self.fileobj.close()


COMPRESSED_FILE_FOR_REGULAR_PATH = ".compressed_file_for_regular_path"


class TruncatableFileEntry(FileEntry):
    def __init__(self, path, stat_cache=None):
        super().__init__(path, stat_cache)
        if self.stat.st_size == 0:
            stat_path = "{}.{}".format(path, "file_size")
            if stat_cache is None or stat_path not in stat_cache:
                if os.path.exists(stat_path):
                    with open(stat_path, encoding="utf-8") as f:
                        self.file_size = int(f.read())
                    if stat_cache is not None:
                        stat_cache[stat_path] = self.file_size
            elif stat_cache is not None:
                self.file_size = stat_cache[stat_path]


class EndRangeStaticFile(StaticFile):
    multipart_ranges = True

    def get_response(self, method, request_headers):
        """
        Vendored from Whitenoise to handle serving truncated compressed files
        streamed from their gzipped counterpart.
        """
        if method not in ("GET", "HEAD"):
            return NOT_ALLOWED_RESPONSE
        if self.is_not_modified(request_headers):
            return self.not_modified_response
        path, headers = self.get_path_and_headers(request_headers)
        if method != "HEAD":
            file_handle = self.open_file(path)
        else:
            file_handle = None
        range_header = request_headers.get("HTTP_RANGE")
        if range_header:
            try:
                return self.get_range_response(range_header, headers, file_handle)
            except ValueError:
                # If we can't interpret the Range request for any reason then
                # just ignore it and return the standard response (this
                # behaviour is allowed by the spec)
                pass
        return Response(HTTPStatus.OK, headers, file_handle)

    def open_file(self, path):
        # This is the only modification - if we have a gzip compressed file
        # but have a non compressed path, then we need to wrap the file handle
        # in a GzipFile object to decompress it.
        # The WSGI server closes the handle once it has streamed the Response.
        if path.endswith(COMPRESSED_FILE_FOR_REGULAR_PATH):
            return GzipFile(
                fileobj=open(path[: -len(COMPRESSED_FILE_FOR_REGULAR_PATH)], "rb")
            )
        return open(path, "rb")

    def _serves_multipart(self, base_headers):
        return self.multipart_ranges and not any(
            key == "Content-Encoding" and value for key, value in base_headers
        )

    def get_range_response(self, range_header, base_headers, file_handle):
        specs = _parse_range_specs(range_header)
        if len(specs) > 1:
            return self.get_multipart_range_response(specs, base_headers, file_handle)
        size = None
        headers = []
        for key, value in base_headers:
            if key == "Content-Length":
                size = int(value)
            else:
                headers.append((key, value))
        ranges = _satisfiable_ranges(specs, size)
        if not ranges:
            return self.get_range_not_satisfiable_response(file_handle, size)
        [(start, end)] = ranges
        if file_handle is not None:
            file_handle = SlicedFile(file_handle, start, end)
        if self._serves_multipart(base_headers):
            headers.append((MAX_RANGES_HEADER, str(MULTIPART_MAX_RANGES)))
        headers.append(("Content-Range", f"bytes {start}-{end}/{size}"))
        headers.append(("Content-Length", str(end - start + 1)))
        return Response(HTTPStatus.PARTIAL_CONTENT, headers, file_handle)

    def get_multipart_range_response(self, specs, base_headers, file_handle):
        if not self._serves_multipart(base_headers):
            raise ValueError()
        size = None
        content_type = "application/octet-stream"
        headers = []
        for key, value in base_headers:
            if key == "Content-Length":
                size = int(value)
            elif key == "Content-Type":
                content_type = value
            else:
                headers.append((key, value))
        if len(specs) > MULTIPART_MAX_RANGES:
            return self.get_range_not_satisfiable_response(file_handle, size)
        ranges = _coalesce_ranges(_satisfiable_ranges(specs, size))
        if not ranges:
            return self.get_range_not_satisfiable_response(file_handle, size)
        boundary = secrets.token_hex(16)
        body = MultiRangeFile(file_handle, ranges, boundary, content_type, size)
        content_length = body.content_length
        if file_handle is None:
            body = None
        headers.append((MAX_RANGES_HEADER, str(MULTIPART_MAX_RANGES)))
        headers.append(("Content-Type", f"multipart/byteranges; boundary={boundary}"))
        headers.append(("Content-Length", str(content_length)))
        return Response(HTTPStatus.PARTIAL_CONTENT, headers, body)

    @staticmethod
    def get_alternatives(base_headers, files):
        # Sort by size so that the smallest compressed alternative matches first
        # but always put the uncompressed alternative last to allow for our truncation
        # of uncompressed files in production distributions.
        # The key in files is None for the uncompressed version.
        alternatives = []
        files_by_size = sorted(
            files.items(), key=lambda i: (i[0] is None, i[1].stat.st_size)
        )
        gzipped_file = None
        for encoding, file_entry in files_by_size:
            path = file_entry.path
            headers = Headers(base_headers.items())
            headers["Content-Length"] = str(
                getattr(file_entry, "file_size", file_entry.stat.st_size)
            )
            if encoding:
                headers["Content-Encoding"] = encoding
                encoding_re = re.compile(rf"\b{encoding}\b")
                if encoding == "gzip":
                    gzipped_file = file_entry
            else:
                encoding_re = re.compile("")
                if file_entry.stat.st_size == 0 and gzipped_file is not None:
                    path = gzipped_file.path + COMPRESSED_FILE_FOR_REGULAR_PATH
            alternatives.append((encoding_re, path, headers.items()))
        return alternatives

    @staticmethod
    def get_file_stats(path, encodings, stat_cache):
        """
        Vendored from Whitenoise to handle our truncation of source files
        when we compress them.
        """
        # Primary file has an encoding of None
        files = {None: TruncatableFileEntry(path, stat_cache)}
        if files[None].stat.st_size == 0:
            stat_path = "{}.{}".format(path, "file_size")
            if stat_cache is not None and stat_path in stat_cache:
                files[None].file_size = stat_cache[stat_path]
        if encodings:
            for encoding, alt_path in encodings.items():
                try:
                    files[encoding] = FileEntry(alt_path, stat_cache)
                except MissingFileError:
                    continue
        return files

    def get_path_and_headers(self, request_headers):
        """
        Vendored from Whitenoise to handle "*" and no Accept-Encoding header
        """
        accept_encoding = request_headers.get("HTTP_ACCEPT_ENCODING", "*")
        # These are sorted by size so first match is the best
        for encoding_re, path, headers in self.alternatives:
            if accept_encoding == "*" or encoding_re.search(accept_encoding):
                return path, headers
        return None


class StreamingStaticFile(EndRangeStaticFile):
    multipart_ranges = False

    def __init__(self, path, headers, remote_url, encodings=None, stat_cache=None):
        self.path = path
        self.remote_url = remote_url
        super().__init__(path, headers, encodings, stat_cache)

    @staticmethod
    def get_file_stats(path, encodings, stat_cache):
        # Override this method to avoid statting the file
        return {}

    def get_headers(self, headers_list, files):
        headers = Headers(headers_list)
        self.headers = headers
        # Override this method to avoid statting the file
        return headers

    @staticmethod
    def get_alternatives(base_headers, files):
        # Override this method to avoid statting the file
        return []

    def get_response(self, method, request_headers):
        """
        Returns a streaming response for a request.
        Vendored and modified from Whitenoise.
        """
        if method not in ("GET", "HEAD"):
            return NOT_ALLOWED_RESPONSE
        if method != "HEAD":
            try:
                file_handle = RemoteFile(
                    self.path,
                    self.remote_url,
                )
                self.headers["Content-Length"] = str(file_handle.get_file_size())
            except Exception:
                return NOT_FOUND.get_response(method, request_headers)
        else:
            file_handle = None
        range_header = request_headers.get("HTTP_RANGE")
        if range_header:
            try:
                return self.get_range_response(
                    range_header, self.headers.items(), file_handle
                )
            except ValueError:
                # If we can't interpret the Range request for any reason then
                # just ignore it and return the standard response (this
                # behaviour is allowed by the spec)
                pass
        return Response(HTTPStatus.OK, self.headers.items(), file_handle)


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


class _LRUCache:
    def __init__(self, maxsize):
        self._maxsize = maxsize
        self._entries = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key):
        with self._lock:
            value = self._entries.get(key)
            if value is not None:
                self._entries.move_to_end(key)
            return value

    def __setitem__(self, key, value):
        with self._lock:
            self._entries[key] = value
            self._entries.move_to_end(key)
            if len(self._entries) > self._maxsize:
                self._entries.popitem(last=False)


def add_headers_function(headers, path, url):
    headers["Accept-Ranges"] = "bytes"


class DynamicWhiteNoise(WhiteNoise):
    index_file = "index.html"

    def __init__(
        self,
        application,
        dynamic_locations=None,
        static_prefix=None,
        writable_locations=(0,),
        app_paths=None,
        dynamic_cache_size=1000,
        zip_content_prefix=None,
        **kwargs,
    ):
        whitenoise_settings = {
            # Use 120 seconds as the default cache time for static assets
            "max_age": 120,
            # Add a test for any file name that contains a semantic version number
            # or a 32 digit number (assumed to be a file hash)
            # these files will be cached indefinitely
            "immutable_file_test": r"((0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)|[a-f0-9]{32})",
            "autorefresh": os.environ.get("KOLIBRI_DEVELOPER_MODE", False),
            "add_headers_function": add_headers_function,
        }
        kwargs.update(whitenoise_settings)
        super().__init__(application, **kwargs)
        self._dynamic_files = _LRUCache(dynamic_cache_size)
        self.dynamic_finder = FileFinder(dynamic_locations or [])
        # Generate a regex to check if a path matches one of our dynamic
        # location prefixes
        self.dynamic_check = (
            re.compile("^({})".format("|".join(self.dynamic_finder.prefixes)))
            if self.dynamic_finder.prefixes
            else None
        )
        self.writable_locations = {}
        if dynamic_locations:
            for index in writable_locations:
                try:
                    prefix, root = self.dynamic_finder.locations[index]
                    self.writable_locations[prefix] = root
                except IndexError:
                    pass
        self.writable_check = (
            re.compile("^({})".format("|".join(self.writable_locations.keys())))
            if self.writable_locations
            else None
        )
        self.app_path_check = (
            re.compile("^({})".format("|".join(app_paths))) if app_paths else None
        )
        if static_prefix is not None and not static_prefix.endswith("/"):
            raise ValueError("Static prefix must end in '/'")
        self.static_prefix = static_prefix
        if zip_content_prefix is not None and not zip_content_prefix.endswith("/"):
            raise ValueError("Zip content prefix must end in '/'")
        self.zip_content_prefix = zip_content_prefix

    def __call__(self, environ, start_response):
        path = decode_path_info(environ.get("PATH_INFO", ""))
        if self.zip_content_prefix is not None and path.startswith(
            self.zip_content_prefix
        ):
            zip_file = self.find_zip_content_file(
                environ["REQUEST_METHOD"], path[len(self.zip_content_prefix) - 1 :]
            )
            return self.serve(_SecurityHeadersFile(zip_file), environ, start_response)
        remote_baseurl = parse_qs(environ.get("QUERY_STRING", "")).get(
            "baseurl", [None]
        )[0]
        if (
            remote_baseurl is not None
            and NetworkClient.known_location_for_address(remote_baseurl) is None
        ):
            remote_baseurl = None
        if self.autorefresh:
            static_file = self.find_file(path)
        else:
            static_file = self.files.get(path)
        if static_file is None:
            static_file = self._dynamic_files.get(path)
        if static_file is None and (
            self.app_path_check is None or not self.app_path_check.match(path)
        ):
            static_file = self.find_and_cache_dynamic_file(path, remote_baseurl)
        if static_file is None:
            return self.application(environ, start_response)
        return self.serve(static_file, environ, start_response)

    def find_and_cache_dynamic_file(self, url, remote_baseurl):
        path = self.get_dynamic_path(url)
        if path:
            file_stat = os.stat(path)
            # Only try to do matches for regular files.
            if stat.S_ISREG(file_stat.st_mode):
                stat_cache = {path: file_stat}
                for ext in compressed_file_extensions:
                    try:
                        comp_path = f"{path}.{ext}"
                        stat_cache[comp_path] = os.stat(comp_path)
                    except OSError:
                        pass
                return self._cache_dynamic_file(url, path, stat_cache)
        elif (
            remote_baseurl is not None
            and self.writable_check is not None
            and self.writable_check.match(url)
        ):
            static_file = self.get_streaming_static_file(url, remote_baseurl)
            self._dynamic_files[url] = static_file
            return static_file
        elif (
            path is None
            and self.static_prefix is not None
            and url.startswith(self.static_prefix)
        ):
            self._dynamic_files[url] = NOT_FOUND
            return NOT_FOUND
        return None

    def _cache_dynamic_file(self, url, path, stat_cache):
        """
        Vendored from Whitenoise 5.3.0's add_file_to_dictionary to write to
        the dynamic file cache instead of self.files; recheck on upgrade.
        """
        if self.is_compressed_variant(path, stat_cache=stat_cache):
            return None
        requested_file = None
        if self.index_file and url.endswith("/" + self.index_file):
            index_url = url[: -len(self.index_file)]
            index_no_slash = index_url.rstrip("/")
            requested_file = self._dynamic_files[url] = self.redirect(url, index_url)
            self._dynamic_files[index_no_slash] = self.redirect(
                index_no_slash, index_url
            )
            url = index_url
        static_file = self.get_static_file(path, url, stat_cache=stat_cache)
        self._dynamic_files[url] = static_file
        return requested_file or static_file

    def find_zip_content_file(self, method, path):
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
        url = f"{self.zip_content_prefix}{zipped_filename}/{entry}"
        if not os.path.exists(zip_path):
            if not remote_baseurl:
                return _ZipErrorFile(_missing_zip_message(zipped_filename))
            return self.get_peer_zip_entry_file(
                zip_path, entry, url, unquote(remote_baseurl)
            )
        static_file = self._dynamic_files.get(url)
        if static_file is None or static_file.zip_path != zip_path:
            try:
                static_file = self.get_zip_entry_file(
                    ZipEntryStaticFile, zip_path, entry, url
                )
            except KeyError:
                return _ZipErrorFile(_missing_entry_message(entry, zipped_filename))
            self._dynamic_files[url] = static_file
        return static_file

    def get_peer_zip_entry_file(self, zip_path, entry, url, remote_baseurl):
        zipped_filename = os.path.basename(zip_path)
        if NetworkClient.known_location_for_address(remote_baseurl) is None:
            return _ZipErrorFile(f"{remote_baseurl} is not a known peer")
        try:
            return self.get_zip_entry_file(
                PeerZipEntryStaticFile, zip_path, entry, url, remote_baseurl
            )
        except KeyError:
            return _ZipErrorFile(_missing_entry_message(entry, zipped_filename))
        except Exception:
            return _ZipErrorFile(
                _peer_unavailable_message(zipped_filename, remote_baseurl)
            )

    def get_zip_entry_file(self, static_file_class, zip_path, entry, url, *args):
        headers = Headers([])
        headers["Content-Type"] = (
            mimetypes.guess_type(entry)[0] or "application/octet-stream"
        )
        self.add_cache_headers(headers, zip_path, url)
        if self.add_headers_function:
            self.add_headers_function(headers, zip_path, url)
        if is_html_entry(entry):
            headers["Accept-Ranges"] = "none"
        return static_file_class(zip_path, entry, headers.items(), *args)

    def get_dynamic_path(self, url):
        try:
            if self.static_prefix is not None and url.startswith(self.static_prefix):
                return finders.find(url[len(self.static_prefix) :])
            if self.dynamic_check is not None and self.dynamic_check.match(url):
                return self.dynamic_finder.find(url)
        except SuspiciousFileOperation:
            pass

    def candidate_paths_for_url(self, url):
        paths = super().candidate_paths_for_url(url)
        for path in paths:
            yield path
        path = self.get_dynamic_path(url)
        if path:
            yield path

    def get_static_file(self, path, url, stat_cache=None):
        """
        Vendor this function from source to substitute in our
        own StaticFile class that can properly handle ranges.
        """
        # Optimization: bail early if file does not exist
        if stat_cache is None and not os.path.exists(path):
            raise MissingFileError(path)
        headers = Headers([])
        self.add_mime_headers(headers, path, url)
        self.add_cache_headers(headers, path, url)
        if self.allow_all_origins:
            headers["Access-Control-Allow-Origin"] = "*"
        if self.add_headers_function:
            self.add_headers_function(headers, path, url)
        return EndRangeStaticFile(
            path,
            headers.items(),
            stat_cache=stat_cache,
            encodings={"gzip": path + ".gz", "br": path + ".br"},
        )

    def get_streaming_static_file(self, url, remote_baseurl):
        """
        Vendor this function from source to substitute in our
        own StaticFile class that can handle remote files.
        """
        headers = Headers([])
        prefix, local_dir = next(
            (key, self.writable_locations[key])
            for key in self.writable_locations
            if key == url[: len(key)]
        )
        path = _get_file_path(local_dir, url, prefix)
        self.add_mime_headers(headers, path, url)
        self.add_cache_headers(headers, path, url)
        if self.allow_all_origins:
            headers["Access-Control-Allow-Origin"] = "*"
        if self.add_headers_function:
            self.add_headers_function(headers, path, url)
        headers["Content-Encoding"] = ""
        return StreamingStaticFile(
            os.path.join(local_dir, path),
            headers.items(),
            urljoin(remote_baseurl, url.lstrip("/")),
        )
