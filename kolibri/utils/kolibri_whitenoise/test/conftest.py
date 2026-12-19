import pytest

from kolibri.utils.kolibri_whitenoise.static_files import EndRangeStaticFile


@pytest.fixture
def real_static_file(tmp_path):
    content = bytes(i % 256 for i in range(1000))
    path = tmp_path / "data.bin"
    path.write_bytes(content)
    headers = [("Content-Length", "1000"), ("Content-Type", "application/octet-stream")]
    static_file = EndRangeStaticFile(str(path), headers)
    return static_file, str(path), headers, content
