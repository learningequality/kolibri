import mimetypes
import os
import re
import stat
import threading
from collections import OrderedDict
from urllib.parse import parse_qs
from urllib.parse import urljoin
from wsgiref.headers import Headers

from django.contrib.staticfiles import finders
from django.core.exceptions import SuspiciousFileOperation
from django.core.files.storage import FileSystemStorage
from django.utils._os import safe_join
from whitenoise import WhiteNoise
from whitenoise.responders import MissingFileError
from whitenoise.string_utils import decode_path_info

from kolibri.core.discovery.utils.network.client import NetworkClient
from kolibri.utils.kolibri_whitenoise.static_files import EndRangeStaticFile
from kolibri.utils.kolibri_whitenoise.static_files import NOT_FOUND
from kolibri.utils.kolibri_whitenoise.static_files import StreamingStaticFile
from kolibri.utils.kolibri_whitenoise.zip_content import find_zip_content_file
from kolibri.utils.kolibri_whitenoise.zip_content import is_html_entry

compressed_file_extensions = ("gz",)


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
            zip_file = find_zip_content_file(
                environ["REQUEST_METHOD"],
                path,
                self.zip_content_prefix,
                self._dynamic_files,
                self.get_zip_entry_file,
            )
            return self.serve(zip_file, environ, start_response)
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
        if static_file is None:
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
