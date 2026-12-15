import codecs
import html
import mimetypes
import os
import re
import sys
import time
import zipfile
from urllib.parse import unquote

from cheroot import wsgi
from django.core.cache import cache
from django.core.handlers.wsgi import WSGIRequest
from django.http import HttpResponse
from django.http import HttpResponseNotAllowed
from django.http import HttpResponseNotModified
from django.http.response import FileResponse
from django.http.response import StreamingHttpResponse
from django.utils.cache import patch_response_headers
from django.utils.encoding import force_str
from django.utils.http import http_date
from le_utils.constants.file_formats import BLOOMD
from le_utils.constants.file_formats import BLOOMPUB
from le_utils.constants.file_formats import H5P
from le_utils.constants.file_formats import HTML5
from le_utils.constants.file_formats import HTML5_ARTICLE
from le_utils.constants.file_formats import PERSEUS
from whitenoise.responders import StaticFile

from kolibri.core.content.errors import InvalidStorageFilenameError
from kolibri.core.content.utils.paths import get_content_storage_file_path
from kolibri.core.content.utils.paths import get_content_storage_remote_url
from kolibri.core.content.utils.paths import get_zip_content_base_path
from kolibri.core.discovery.utils.network.client import NetworkClient
from kolibri.utils.file_transfer import RemoteFile


def parse_byte_range(range_header, file_size):
    """
    Parse Range header using whitenoise's implementation
    Unlike whitenoise, this implementation returns None if the start is beyond EOF
    and returns the start value and the length of the range, rather than the end.
    """
    try:
        # Use StaticFile's parse_byte_range to handle the parsing
        # be aware that it can return a negative start value
        # with an end value of None, rather than represent a content-range
        # header that has no start value but an end value.
        start, end = StaticFile.parse_byte_range(range_header)
        if start >= file_size:
            # If start is beyond EOF, return None to trigger full file response
            return None

        if end is None:
            end = file_size - 1
        else:
            end = min(end, file_size - 1)
        # Handle negative start values by adding them to file_size
        if start < 0:
            start = file_size + start
        length = end - start + 1
        return start, length
    except ValueError:
        return None


class RangeZipFileObjectWrapper:
    """
    A wrapper for a zip file object that supports byte range requests.
    This is implemented for compatibility with Python 3.6, which does not
    support seeking in file objects extracted from zip files.
    This can be removed once Python 3.6 support is dropped.
    """

    CHUNK_SIZE = 8192

    def __init__(self, file_object, start=0, length=None):
        self.file_object = file_object
        self.remaining = length
        # Python 3.7+ zipfile has seek support
        if sys.version_info >= (3, 7):
            self.file_object.seek(start)
        else:
            # Read and discard data until we reach start position
            while start > 0:
                chunk_size = min(start, self.CHUNK_SIZE)
                self.file_object.read(chunk_size)
                start -= chunk_size

    def __iter__(self):
        return self

    def __next__(self):
        if self.remaining is not None and self.remaining <= 0:
            raise StopIteration()
        chunk = self.file_object.read(
            min(
                self.CHUNK_SIZE,
                self.remaining if self.remaining is not None else self.CHUNK_SIZE,
            )
        )
        if not chunk:
            raise StopIteration()
        if self.remaining is not None:
            self.remaining -= len(chunk)
        return chunk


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


def django_response_to_wsgi(response, environ, start_response):
    status = f"{response.status_code} {response.reason_phrase}"
    response_headers = [(str(k), str(v)) for k, v in response.items()]
    for c in response.cookies.values():
        response_headers.append((str("Set-Cookie"), str(c.output(header=""))))
    start_response(force_str(status), response_headers)
    if getattr(response, "file_to_stream", None) is not None and environ.get(
        "wsgi.file_wrapper"
    ):
        response = environ["wsgi.file_wrapper"](response.file_to_stream)
    return response


allowed_methods = {"GET", "OPTIONS"}

# This is also included in kolibri/plugins/h5p_viewer/h5p_build/h5p.html
# and kolibri/plugins/bloompub_viewer/bloom_build/bloomplayer.htm
# ideally, we should never ever update this code
# but if we do we should update it there.
INITIALIZE_SANDBOX_FROM_IFRAME = "if (window.parent && window.parent.sandbox) {try {window.parent.sandbox.initializeIframe(window);} catch (e) {}}"

_SCRIPT = f'<script type="text/javascript">{INITIALIZE_SANDBOX_FROM_IFRAME}</script>'
_SCRIPT_TAG = _SCRIPT.encode()
_UTF16_ENCODINGS = tuple(
    (bom, codec, _SCRIPT.encode(codec))
    for bom, codec in (
        (codecs.BOM_UTF16_LE, "utf-16-le"),
        (codecs.BOM_UTF16_BE, "utf-16-be"),
    )
)

# A quote opens an attribute value only after "=", as in the HTML tokenizer.
_VALUE = rb"""(?:"[^"]*"|'[^']*'|[^\s>]*)"""
_ATTRS = rb"(?:[^>=]|=\s*" + _VALUE + rb")*"
# HTML closes "<!-->" and "<!--->" at once and also ends comments with "--!>".
# The contents of raw text and RCDATA elements are never parsed as tags.
_TOKEN_PATTERN = re.compile(
    rb"<!--(?:-?>|.*?(?:--!?>|\Z))"
    rb"|<(?:[!?]|/(?![a-z]))[^>]*>?"
    rb"|<(?P<raw>script|style|title|textarea|noscript|xmp|iframe|noembed|noframes)(?=[\s/>])"
    + _ATTRS
    + rb">?.*?(?:</(?P=raw)(?=[\s/>])[^>]*>?|\Z)"
    rb"|<(?P<close>/?)(?P<name>[a-z][^\s/>]*)(?P<attrs>" + _ATTRS + rb")>?",
    re.IGNORECASE | re.DOTALL,
)
_ATTR_PATTERN = re.compile(
    rb"(?P<name>[^\s/>=]+)(?:\s*=\s*(?P<value>" + _VALUE + rb"))?"
)
_CONTENT_CHARSET_PATTERN = re.compile(rb"charset\s*=", re.IGNORECASE)

# Start tags the HTML parser's "in head" insertion modes keep in the head.
_HEAD_START_TAGS = frozenset(
    (
        b"meta",
        b"link",
        b"base",
        b"basefont",
        b"bgsound",
        b"template",
        b"head",
        b"html",
        b"script",
        b"style",
        b"title",
        b"noscript",
        b"noframes",
    )
)
_HEAD_ENDING_END_TAGS = frozenset((b"head", b"body", b"html", b"br"))

# Outside the head, Chromium reads a charset <meta> only if it starts within a page's
# first 1024 bytes; the WHATWG prescan may stop at byte 1024, mid-tag.
_CHARSET_PRESCAN_BYTES = 1024


def _ends_head(name, close):
    return name in _HEAD_ENDING_END_TAGS if close else name not in _HEAD_START_TAGS


def _unquote(value):
    return value[1:-1] if value[:1] in (b'"', b"'") else value


def _declares_charset(attrs):
    values = {}
    for match in _ATTR_PATTERN.finditer(attrs):
        # The first occurrence of an attribute wins, as in the HTML tokenizer.
        values.setdefault(
            match.group("name").lower(), _unquote(match.group("value") or b"")
        )
    # The WHATWG prescan skips a Content-Type <meta> whose content has no "charset=".
    return b"charset" in values or (
        values.get(b"http-equiv", b"").lower() == b"content-type"
        and _CONTENT_CHARSET_PATTERN.search(values.get(b"content", b"")) is not None
    )


def _protected_prescan_end(charset_metas):
    prescan_metas = [
        (start, end)
        for start, end, _ in charset_metas
        if start < _CHARSET_PRESCAN_BYTES
    ]
    if not prescan_metas:
        return 0
    start, end = prescan_metas[-1]
    pushed_out = start + len(
        _SCRIPT_TAG
    ) >= _CHARSET_PRESCAN_BYTES or end <= _CHARSET_PRESCAN_BYTES < end + len(
        _SCRIPT_TAG
    )
    return end if pushed_out else 0


def _insertion_offset(content):
    start = len(codecs.BOM_UTF8) if content.startswith(codecs.BOM_UTF8) else 0
    prolog_end = start
    in_prolog = in_head = True
    charset_metas = []
    head_region_starts = {}
    position = start
    for match in _TOKEN_PATTERN.finditer(content, start):
        if in_head and content[position : match.start()].strip():
            in_prolog = in_head = False
        position = match.end()
        name = (match.group("raw") or match.group("name") or b"").lower()
        in_prolog = in_prolog and not name
        if in_prolog:
            prolog_end = position
        close = match.group("close")
        if in_head and name:
            if _ends_head(name, close):
                in_head = False
            elif not close:
                head_region_starts.setdefault(name, position)
        if name == b"meta" and not close and _declares_charset(match.group("attrs")):
            charset_metas.append((match.start(), position, in_head))
        if not in_head and position > _CHARSET_PRESCAN_BYTES:
            break
    offset = (
        next((end for _, end, in_head in charset_metas if in_head), None)
        or head_region_starts.get(b"head")
        or head_region_starts.get(b"html")
        or prolog_end
    )
    return max(offset, _protected_prescan_end(charset_metas))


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


def parse_html(content):
    for bom, codec, script in _UTF16_ENCODINGS:
        if content.startswith(bom):
            text = content[len(bom) : len(content) & ~1].decode(codec, "surrogatepass")
            index = _insertion_offset(text.encode("ascii", "replace"))
            offset = len(bom) + len(text[:index].encode(codec, "surrogatepass"))
            return content[:offset] + script + content[offset:]
    offset = _insertion_offset(content)
    return content[:offset] + _SCRIPT_TAG + content[offset:]


def get_embedded_file(
    zipped_path, zipped_filename, embedded_filepath, range_header=None
):
    with zipfile.ZipFile(zipped_path) as zf:
        # get the details about the embedded file, and ensure it exists
        try:
            info = zf.getinfo(embedded_filepath)
        except KeyError:
            return create_error_response(
                f'"{embedded_filepath}" does not exist inside "{zipped_filename}"'
            )

        # try to guess the MIME type of the embedded file being referenced
        content_type = (
            mimetypes.guess_type(embedded_filepath)[0] or "application/octet-stream"
        )
        zipped_file_object = zf.open(info)

        is_html = is_html_entry(embedded_filepath)

        if is_html:
            content = zipped_file_object.read()
            html = parse_html(content)
            response = HttpResponse(html, content_type=content_type)
            file_size = len(response.content)
        else:
            # generate a streaming response object, pulling data from within the zip file
            status = 200
            file_size = info.file_size
            range_response_header = None

            # handle byte-range requests
            if range_header:
                range_tuple = parse_byte_range(range_header, file_size)
                if range_tuple:
                    start, length = range_tuple
                    zipped_file_object = RangeZipFileObjectWrapper(
                        zipped_file_object, start, length
                    )
                    status = 206
                    # Use the total file size of the object for the Content-Range header
                    range_response_header = (
                        f"bytes {start}-{start + length - 1}/{file_size}"
                    )
                    # Update the file size to the length of the requested range
                    file_size = length

            response = FileResponse(
                zipped_file_object, content_type=content_type, status=status
            )
            if range_response_header:
                response.headers["Content-Range"] = range_response_header

        # Only accept byte ranges for files that are not HTML
        response.headers["Accept-Ranges"] = "none" if is_html else "bytes"
        # set the content-length header to the size of the embedded file
        response.headers["Content-Length"] = file_size
        return response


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

YEAR_IN_SECONDS = 60 * 60 * 24 * 365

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


def create_error_response(error):
    return HttpResponse(error_page(error), content_type="text/html", status=404)


def _zip_content_from_request(request):  # noqa: C901
    if request.method not in allowed_methods:
        return HttpResponseNotAllowed(allowed_methods)

    match = path_regex.match(request.path_info)
    if match is None:
        return create_error_response(f"Path not found: {request.path_info}")

    remote_baseurl, zipped_filename, embedded_filepath = match.groups()

    if request.method == "OPTIONS":
        response = HttpResponse()
        # If path ends with html/htm, set Accept-Ranges to none
        if is_html_entry(embedded_filepath):
            response.headers["Accept-Ranges"] = "none"
        else:
            response.headers["Accept-Ranges"] = "bytes"
        return response

    try:
        # calculate the local file path to the zip file
        zipped_path = get_content_storage_file_path(zipped_filename)
    except InvalidStorageFilenameError:
        return create_error_response(f"{zipped_filename} is not a valid file name")

    local_zip_exists = os.path.exists(zipped_path)
    if not local_zip_exists:
        if not remote_baseurl:
            return create_error_response(f"{zipped_filename} is not a valid zip file")
        remote_baseurl = unquote(remote_baseurl)
        if NetworkClient.known_location_for_address(remote_baseurl) is None:
            return create_error_response(f"{remote_baseurl} is not a known peer")
        try:
            zipped_url = get_content_storage_remote_url(
                zipped_filename, baseurl=remote_baseurl
            )
            zipped_path = RemoteFile(zipped_path, zipped_url)
        except Exception:
            return create_error_response(
                f"{zipped_filename} is either not available on the remote {remote_baseurl}, or cannot be fetched"
            )

    embedded_filepath = normalize_entry_path(embedded_filepath)

    # if client has a cached version, use that (we can safely assume nothing has changed, due to MD5)
    if request.META.get("HTTP_IF_MODIFIED_SINCE"):
        return HttpResponseNotModified()

    CACHE_KEY = f"ZIPCONTENT_VIEW_RESPONSE_{zipped_filename}/{embedded_filepath}"
    cached_response = cache.get(CACHE_KEY)
    if cached_response is not None:
        return cached_response

    range_header = request.META.get("HTTP_RANGE")

    try:
        response = get_embedded_file(
            zipped_path, zipped_filename, embedded_filepath, range_header=range_header
        )
    except Exception:
        if remote_baseurl:
            return create_error_response(
                f"{zipped_filename} is either not available on the remote {remote_baseurl}, or cannot be fetched"
            )
        raise

    response.headers["Last-Modified"] = http_date(time.time())

    patch_response_headers(response, cache_timeout=YEAR_IN_SECONDS)

    if local_zip_exists and not isinstance(response, StreamingHttpResponse):
        cache.set(CACHE_KEY, response, YEAR_IN_SECONDS)

    return response


def generate_zip_content_response(environ):
    request = WSGIRequest(environ)
    response = _zip_content_from_request(request)
    add_security_headers(request.META, response.headers)
    return response


def zip_content_view(environ, start_response):
    """
    Handles GET requests and serves a static file from within the zip file.
    """
    response = generate_zip_content_response(environ)

    return django_response_to_wsgi(response, environ, start_response)


def get_application():
    path_map = {
        get_zip_content_base_path(): zip_content_view,
    }

    return wsgi.PathInfoDispatcher(path_map)
