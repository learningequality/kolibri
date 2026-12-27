from collections import namedtuple
from io import BytesIO
from wsgiref.util import setup_testing_defaults

from kolibri.utils.kolibri_whitenoise.html_injection import (
    INITIALIZE_SANDBOX_FROM_IFRAME,
)


def response_headers(response):
    names = [key.lower() for key, _value in response.headers]
    assert len(names) == len(set(names)), response.headers
    return dict(response.headers)


def read_all(fileobj):
    chunks = []
    while True:
        chunk = fileobj.read(64)
        if not chunk:
            break
        chunks.append(chunk)
    return b"".join(chunks)


def expected_multipart_body(
    response, content, ranges, content_type="application/octet-stream"
):
    ctype = response_headers(response)["Content-Type"]
    prefix = "multipart/byteranges; boundary="
    assert ctype.startswith(prefix)
    boundary = ctype[len(prefix) :]
    body = b""
    for start, end in ranges:
        body += (
            f"--{boundary}\r\n"
            f"Content-Type: {content_type}\r\n"
            f"Content-Range: bytes {start}-{end}/{len(content)}\r\n"
            "\r\n"
        ).encode()
        body += content[start : end + 1] + b"\r\n"
    return body + f"--{boundary}--\r\n".encode()


class FakeRemoteFile(BytesIO):
    def get_file_size(self):
        return len(self.getvalue())


_WsgiResponse = namedtuple("_WsgiResponse", ["status", "headers", "body"])


def wsgi_request(app, path, method="GET", without=(), **extra):
    environ = {"PATH_INFO": path, "REQUEST_METHOD": method}
    setup_testing_defaults(environ)
    environ.update(extra)
    for key in without:
        del environ[key]
    started = {}

    def start_response(status, headers):
        started["status"] = int(status.split()[0])
        started["headers"] = list(headers)

    iterable = app(environ, start_response)
    try:
        body = b"".join(iterable)
    finally:
        if hasattr(iterable, "close"):
            iterable.close()
    return _WsgiResponse(started["status"], started["headers"], body)


sandbox_injection = (
    f'<script type="text/javascript">{INITIALIZE_SANDBOX_FROM_IFRAME}</script>'
)
