import codecs
import html
import re

from le_utils.constants.file_formats import BLOOMD
from le_utils.constants.file_formats import BLOOMPUB
from le_utils.constants.file_formats import H5P
from le_utils.constants.file_formats import HTML5
from le_utils.constants.file_formats import HTML5_ARTICLE
from le_utils.constants.file_formats import PERSEUS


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
