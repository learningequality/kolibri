"""
Unit tests for build_tools/install_cexts.py.

The C-extension install step downloads a dozen-plus independent wheels with one
`pip install` subprocess each. These tests pin the behaviour of the concurrent
executor: every collected task is installed, each index page is fetched by one
install before others share it, a PyPI failure is fatal, and a Piwheels failure
is tolerated (the site is flaky by design).
"""

import importlib.util
import os
import threading
import time
from collections import namedtuple

import pytest

from kolibri.utils import env

VersionInfo = namedtuple("VersionInfo", "major minor micro releaselevel serial")

_MODULE_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
    "build_tools",
    "install_cexts.py",
)
_spec = importlib.util.spec_from_file_location("install_cexts", _MODULE_PATH)
install_cexts = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(install_cexts)


def _task(
    name="cffi",
    index_url=install_cexts.PYPI_DOWNLOAD,
    platform="manylinux1_x86_64",
    version="38",
):
    return {
        "package_name": name,
        "package_version": "1.0.0",
        "index_url": index_url,
        "platform": platform,
        "implementation": "cp",
        "python_version": version,
        "abi": "cp38",
        "cache_path": "/tmp/cext_cache",
    }


def test_run_installs_attempts_every_task(monkeypatch):
    tasks = [
        _task(platform="manylinux1_x86_64", version="38"),
        _task(platform="manylinux1_x86_64", version="39"),
        _task(platform="win_amd64", version="310"),
    ]
    called = []
    lock = threading.Lock()

    def fake_run_pip_install(
        path,
        platform,
        version,
        implementation,
        abi,
        name,
        pk_version,
        index_url,
        cache_path,
    ):
        with lock:
            called.append((platform, version))
        return 0

    monkeypatch.setattr(install_cexts, "run_pip_install", fake_run_pip_install)

    install_cexts.run_installs(tasks)

    assert sorted(called) == sorted(
        [(t["platform"], t["python_version"]) for t in tasks]
    )


def test_run_installs_refreshes_each_index_page_before_sharing_it(monkeypatch):
    tasks = [
        _task(name="cffi", version="38"),
        _task(name="cffi", version="39"),
        _task(name="cffi", version="310"),
        _task(name="cffi", index_url=install_cexts.PIWHEEL_DOWNLOAD, version="38"),
        _task(name="cffi", index_url=install_cexts.PIWHEEL_DOWNLOAD, version="39"),
        _task(name="cryptography", version="38"),
        _task(name="cryptography", version="39"),
    ]
    events = []
    lock = threading.Lock()

    def fake_call(argv):
        page = (argv[argv.index("-i") + 1], argv[-1])
        with lock:
            events.append(("start", page))
        # Long enough for installs that run together to overlap.
        time.sleep(0.05)
        with lock:
            events.append(("end", page))
        return 0

    monkeypatch.setattr(install_cexts.subprocess, "call", fake_call)

    install_cexts.run_installs(tasks)

    pages = {page for _, page in events}
    assert len(pages) == 3
    for page in pages:
        assert [event for event, p in events if p == page][:2] == ["start", "end"]


def test_run_installs_fatal_on_pypi_failure(monkeypatch):
    monkeypatch.setattr(install_cexts, "run_pip_install", lambda *a, **k: 1)

    with pytest.raises(SystemExit):
        install_cexts.run_installs([_task(index_url=install_cexts.PYPI_DOWNLOAD)])


def test_run_installs_tolerates_piwheels_failure(monkeypatch):
    monkeypatch.setattr(install_cexts, "run_pip_install", lambda *a, **k: 1)

    # Must not raise: Piwheels is flaky and its failures are non-fatal.
    install_cexts.run_installs([_task(index_url=install_cexts.PIWHEEL_DOWNLOAD)])


SAMPLE_INDEX_PAGE = """
<!DOCTYPE html>
<html>
  <body>
    <a href="https://files.pythonhosted.org/packages/ab/cd/cffi-1.17.1-cp38-cp38-manylinux_2_17_x86_64.manylinux2014_x86_64.whl#sha256=0123456789abcdef">cffi-1.17.1-cp38-cp38-manylinux_2_17_x86_64.manylinux2014_x86_64.whl</a>
    <a href="cffi-1.17.1-cp38-cp38-win_amd64.whl">cffi-1.17.1-cp38-cp38-win_amd64.whl</a>
    <a href="cffi-1.17.1.tar.gz">cffi-1.17.1.tar.gz</a>
  </body>
</html>
"""


def test_parse_package_page_extracts_wheel_links_from_index_page():
    parser = install_cexts.PackagePageParser()
    parser.feed(SAMPLE_INDEX_PAGE)

    tasks = install_cexts.parse_package_page(
        parser.links,
        "1.17.1",
        install_cexts.PYPI_DOWNLOAD,
        "/tmp/cext_cache",
    )

    assert tasks == [
        {
            "package_name": "cffi",
            "package_version": "1.17.1",
            "index_url": install_cexts.PYPI_DOWNLOAD,
            "platform": "manylinux_2_17_x86_64",
            "implementation": "cp",
            "python_version": "38",
            "abi": "cp38",
            "cache_path": "/tmp/cext_cache",
        },
        {
            "package_name": "cffi",
            "package_version": "1.17.1",
            "index_url": install_cexts.PYPI_DOWNLOAD,
            "platform": "win_amd64",
            "implementation": "cp",
            "python_version": "38",
            "abi": "cp38",
            "cache_path": "/tmp/cext_cache",
        },
    ]


def _parse(filenames, version):
    tasks = install_cexts.parse_package_page(
        filenames, version, install_cexts.PYPI_DOWNLOAD, "/tmp/cext_cache"
    )
    return sorted((t["python_version"], t["abi"], t["platform"]) for t in tasks)


def test_parse_package_page_keeps_one_lowest_glibc_wheel_per_arch():
    assert _parse(
        [
            "cryptography-40.0.2-cp36-abi3-manylinux_2_28_x86_64.whl",
            "cryptography-40.0.2-cp36-abi3-manylinux_2_17_x86_64.manylinux2014_x86_64.whl",
            "cryptography-40.0.2-cp36-abi3-manylinux_2_17_aarch64.manylinux2014_aarch64.whl",
            "cryptography-40.0.2-cp36-abi3-manylinux_2_28_aarch64.whl",
            "cryptography-40.0.2-cp36-abi3-win_amd64.whl",
        ],
        "40.0.2",
    ) == [
        ("36", "abi3", "manylinux_2_17_aarch64"),
        ("36", "abi3", "manylinux_2_17_x86_64"),
        ("36", "abi3", "win_amd64"),
    ]


def test_parse_package_page_skips_wheels_kolibri_does_not_bundle():
    assert _parse(
        [
            "cffi-1.15.1-cp38-cp38-manylinux_2_17_x86_64.manylinux2014_x86_64.whl",
            "cffi-1.15.1-cp37-cp37m-manylinux_2_17_x86_64.manylinux2014_x86_64.whl",
            "cffi-1.15.1-cp36-cp36m-manylinux_2_5_x86_64.manylinux1_x86_64.whl",
            "cffi-1.15.1-cp38-cp38-musllinux_1_1_x86_64.whl",
            "cffi-1.15.1-cp38-cp38-manylinux_2_17_ppc64le.manylinux2014_ppc64le.whl",
            "cffi-1.15.1-cp38-cp38-manylinux_2_17_s390x.manylinux2014_s390x.whl",
            "cffi-1.15.1-cp38-cp38-win32.whl",
            "cffi-1.15.1-pp39-pypy39_pp73-manylinux_2_28_x86_64.whl",
        ],
        "1.15.1",
    ) == [("38", "cp38", "manylinux_2_17_x86_64")]


def test_parse_package_page_handles_several_windows_wheels_for_one_dir():
    assert _parse(
        [
            "foo-1.0-cp37-abi3-win_amd64.whl",
            "foo-1.0-cp39-abi3-win_amd64.whl",
        ],
        "1.0",
    ) == [("37", "abi3", "win_amd64")]


def _install(dist_path, wheel_platform, abi, python_version):
    install_path = install_cexts.cext_dir(
        os.path.join(dist_path, "cext"), wheel_platform, abi, "cp", python_version
    )
    os.makedirs(install_path)
    return install_path


def _prepend_cext_path(monkeypatch, dist_path, system, machine, minor):
    monkeypatch.setattr(env.platform, "system", lambda: system)
    monkeypatch.setattr(env.platform, "machine", lambda: machine)
    monkeypatch.setattr(env.sys, "version_info", VersionInfo(3, minor, 0, "final", 0))
    monkeypatch.setattr(env.sys, "path", [])
    env.prepend_cext_path(dist_path)
    return env.sys.path


@pytest.mark.parametrize(
    "wheel_platform,abi,python_version,system,machine",
    [
        ("manylinux_2_12_i686", "cp38", "38", "Linux", "i686"),
        ("manylinux2014_x86_64", "cp310", "310", "Linux", "x86_64"),
        ("linux_armv7l", "cp39", "39", "Linux", "armv7l"),
        ("win_amd64", "cp38", "38", "Windows", "AMD64"),
    ],
)
def test_installed_cext_is_found_by_kolibri(
    tmp_path, monkeypatch, wheel_platform, abi, python_version, system, machine
):
    dist_path = str(tmp_path)
    install_path = _install(dist_path, wheel_platform, abi, python_version)

    path = _prepend_cext_path(
        monkeypatch, dist_path, system, machine, int(python_version[1:])
    )

    assert install_path in path


@pytest.mark.parametrize(
    "wheel_platform,system,machine",
    [
        ("manylinux_2_17_x86_64", "Linux", "x86_64"),
        ("manylinux_2_17_aarch64", "Linux", "aarch64"),
        ("win_amd64", "Windows", "AMD64"),
    ],
)
def test_installed_abi3_cext_is_found_with_bundled_cffi(
    tmp_path, monkeypatch, wheel_platform, system, machine
):
    dist_path = str(tmp_path)
    _install(dist_path, wheel_platform, "cp39", "39")
    abi3_path = _install(dist_path, wheel_platform, "abi3", "36")

    path = _prepend_cext_path(monkeypatch, dist_path, system, machine, 9)

    assert abi3_path in path


def test_abi3_cext_is_not_loaded_without_bundled_cffi(tmp_path, monkeypatch):
    dist_path = str(tmp_path)
    _install(dist_path, "manylinux_2_17_x86_64", "cp311", "311")
    abi3_path = _install(dist_path, "manylinux_2_17_x86_64", "abi3", "36")

    path = _prepend_cext_path(monkeypatch, dist_path, "Linux", "x86_64", 12)

    assert abi3_path not in path
