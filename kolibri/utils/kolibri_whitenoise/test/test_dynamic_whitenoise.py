import os
import tempfile
from unittest.mock import MagicMock
from unittest.mock import patch

from django.test import override_settings
from django.test import TestCase

from kolibri.core.discovery.models import NetworkLocation
from kolibri.utils.kolibri_whitenoise.dynamic_whitenoise import DynamicWhiteNoise
from kolibri.utils.kolibri_whitenoise.dynamic_whitenoise import FileFinder
from kolibri.utils.kolibri_whitenoise.static_files import NOT_FOUND
from kolibri.utils.kolibri_whitenoise.test.helpers import FakeRemoteFile
from kolibri.utils.kolibri_whitenoise.test.helpers import response_headers
from kolibri.utils.kolibri_whitenoise.test.helpers import wsgi_request


def test_file_finder():
    tempdir1 = tempfile.mkdtemp()
    tempdir2 = tempfile.mkdtemp()
    prefix = "/test"
    tempdir1tempfile, tempdir1tempfilepath = tempfile.mkstemp(dir=tempdir1)
    tempdir2tempfile, tempdir2tempfilepath = tempfile.mkstemp(dir=tempdir2)
    tempdir1tempfilename = os.path.basename(tempdir1tempfilepath)
    tempdir2tempfilename = os.path.basename(tempdir2tempfilepath)
    file_finder = FileFinder([(prefix, tempdir1), (prefix, tempdir2)])
    assert tempdir1tempfilepath == file_finder.find(prefix + "/" + tempdir1tempfilename)
    assert tempdir2tempfilepath == file_finder.find(prefix + "/" + tempdir2tempfilename)
    assert file_finder.find("notafile") == []
    os.close(tempdir1tempfile)
    os.remove(tempdir1tempfilepath)
    os.close(tempdir2tempfile)
    os.remove(tempdir2tempfilepath)
    os.removedirs(tempdir1)
    os.removedirs(tempdir2)


def test_dynamic_whitenoise():
    tempdir11 = tempfile.mkdtemp()
    tempdir12 = tempfile.mkdtemp()
    prefix1 = "/test"
    tempdir11tempfile, tempdir11tempfilepath = tempfile.mkstemp(dir=tempdir11)
    tempdir12tempfile, tempdir12tempfilepath = tempfile.mkstemp(dir=tempdir12)
    tempdir11tempfilename = os.path.basename(tempdir11tempfilepath)
    tempdir12tempfilename = os.path.basename(tempdir12tempfilepath)
    tempdir21 = tempfile.mkdtemp()
    tempdir22 = tempfile.mkdtemp()
    prefix2 = "/notatest"
    tempdir21tempfile, tempdir21tempfilepath = tempfile.mkstemp(dir=tempdir21)
    tempdir22tempfile, tempdir22tempfilepath = tempfile.mkstemp(dir=tempdir22)
    tempdir21tempfilename = os.path.basename(tempdir21tempfilepath)
    tempdir22tempfilename = os.path.basename(tempdir22tempfilepath)
    dynamic_whitenoise = DynamicWhiteNoise(
        MagicMock(),
        dynamic_locations=[
            (prefix1, tempdir11),
            (prefix1, tempdir12),
            (prefix2, tempdir21),
            (prefix2, tempdir22),
        ],
    )
    assert (
        dynamic_whitenoise.find_and_cache_dynamic_file(
            prefix1 + "/" + tempdir11tempfilename, None
        )
        is not None
    )
    assert (
        dynamic_whitenoise.find_and_cache_dynamic_file(
            prefix1 + "/" + tempdir12tempfilename, None
        )
        is not None
    )
    assert (
        dynamic_whitenoise.find_and_cache_dynamic_file(
            prefix2 + "/" + tempdir21tempfilename, None
        )
        is not None
    )
    assert (
        dynamic_whitenoise.find_and_cache_dynamic_file(
            prefix2 + "/" + tempdir22tempfilename, None
        )
        is not None
    )
    assert dynamic_whitenoise.find_and_cache_dynamic_file("notafile", None) is None
    os.close(tempdir11tempfile)
    os.remove(tempdir11tempfilepath)
    os.close(tempdir12tempfile)
    os.remove(tempdir12tempfilepath)
    os.close(tempdir21tempfile)
    os.remove(tempdir21tempfilepath)
    os.close(tempdir22tempfile)
    os.remove(tempdir22tempfilepath)
    os.removedirs(tempdir11)
    os.removedirs(tempdir12)


def test_dynamic_whitenoise_suspicious_file():
    tempdir11 = tempfile.mkdtemp()
    tempdir12 = tempfile.mkdtemp()
    prefix1 = "/test"
    dynamic_whitenoise = DynamicWhiteNoise(
        MagicMock(),
        dynamic_locations=[
            (prefix1, tempdir11),
            (prefix1, tempdir12),
        ],
    )
    assert (
        dynamic_whitenoise.find_and_cache_dynamic_file(
            prefix1 + "/" + tempdir11 + "../../../leet_haxx0r.js", None
        )
        is not NOT_FOUND
    )
    os.removedirs(tempdir11)
    os.removedirs(tempdir12)


def test_dynamic_files_evict_least_recently_used(tmp_path):
    for name in "abc":
        (tmp_path / name).write_bytes(b"x")
    app = DynamicWhiteNoise(
        MagicMock(), dynamic_locations=[("/test", str(tmp_path))], dynamic_cache_size=2
    )
    for name in "abac":
        assert wsgi_request(app, f"/test/{name}").status == 200
    (tmp_path / "a").write_bytes(b"xxxx")
    (tmp_path / "b").write_bytes(b"xxxx")

    assert response_headers(wsgi_request(app, "/test/a"))["Content-Length"] == "1"
    assert response_headers(wsgi_request(app, "/test/b"))["Content-Length"] == "4"


def test_startup_files_survive_dynamic_eviction(tmp_path):
    static_dir = tmp_path / "static"
    static_dir.mkdir()
    (static_dir / "app.js").write_bytes(b"static")
    dynamic_dir = tmp_path / "dynamic"
    dynamic_dir.mkdir()
    for name in "abc":
        (dynamic_dir / name).write_bytes(b"x")
    app = DynamicWhiteNoise(
        MagicMock(),
        dynamic_locations=[("/test", str(dynamic_dir))],
        dynamic_cache_size=2,
    )
    app.add_files(str(static_dir), prefix="/static/")
    for name in "abc":
        wsgi_request(app, f"/test/{name}")

    assert wsgi_request(app, "/static/app.js").status == 200


def test_static_prefix_misses_evict_least_recently_used(tmp_path):
    app = DynamicWhiteNoise(MagicMock(), static_prefix="/static/", dynamic_cache_size=1)
    with override_settings(STATICFILES_DIRS=[str(tmp_path)]):
        assert wsgi_request(app, "/static/a").status == 404
        assert wsgi_request(app, "/static/b").status == 404
        (tmp_path / "a").write_bytes(b"x")

        assert wsgi_request(app, "/static/a").status == 200


class StreamedFileEvictionTestCase(TestCase):
    databases = "__all__"

    def test_streamed_files_evict_least_recently_used(self):
        NetworkLocation.objects.create(base_url="http://peer.test/")
        tmp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(tmp_dir.cleanup)
        app = DynamicWhiteNoise(
            MagicMock(),
            dynamic_locations=[("/test", tmp_dir.name)],
            dynamic_cache_size=1,
        )
        query = {"QUERY_STRING": "baseurl=http://peer.test/"}
        with patch(
            "kolibri.utils.kolibri_whitenoise.static_files.RemoteFile",
            side_effect=lambda path, url: FakeRemoteFile(b"remote"),
        ):
            self.assertEqual(wsgi_request(app, "/test/a", **query).body, b"remote")
            self.assertEqual(wsgi_request(app, "/test/b", **query).body, b"remote")
            with open(os.path.join(tmp_dir.name, "a"), "wb") as f:
                f.write(b"local")

            self.assertEqual(wsgi_request(app, "/test/a", **query).body, b"local")


def test_index_file_redirects_with_cache_smaller_than_its_entries(tmp_path):
    (tmp_path / "dir").mkdir()
    (tmp_path / "dir" / "index.html").write_bytes(b"<html></html>")
    app = DynamicWhiteNoise(
        MagicMock(), dynamic_locations=[("/test", str(tmp_path))], dynamic_cache_size=1
    )

    response = wsgi_request(app, "/test/dir/index.html")

    assert response.status == 302
    assert response_headers(response)["Location"] == "./"
