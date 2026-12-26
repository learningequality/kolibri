import re
import shutil
import subprocess
from pathlib import Path

import pytest

from build_tools.generate_changelog import format_changelog_entry

PLATFORMS = Path(__file__).resolve().parents[2]

STANZA = """\
Package: {name}
Version: {version}
Architecture: all
Maintainer: Kolibri Test <test@example.com>
Description: test package
"""

OTHER_INSTALLED = {
    "adduser": "3.118",
    "anacron": "2.3",
    "python3-cryptography": "2.8",
    "nginx-full": "1.18.0",
    "uwsgi": "2.0.18",
    "uwsgi-plugin-python3": "2.0.18",
    "redis-server": "5:5.0.7",
}

# Relations of the published 0.20.0-beta1 .debs.
KOLIBRI_0_20_RELATIONS = """\
Depends: adduser
Recommends: python3 (>= 3.10), python3-cryptography (>= 1.2.3)
Breaks: kolibri-server (<< 0.20.0~alpha2~)
"""
SERVER_0_20_RELATIONS = """\
Recommends: anacron
Depends: kolibri (>= 0.20.0~alpha2~), nginx-full, uwsgi (>= 2.0.12), uwsgi-plugin-python3, redis-server (>= 4.0), python3 (>= 3.6)
Breaks: kolibri (= 0.20.0a0-0ubuntu1), kolibri (= 0.20.0a1-0ubuntu1)
"""


def installed_stanza(name, version, relations=""):
    return (
        STANZA.format(name=name, version=version)
        + relations
        + "Status: install ok installed\n"
    )


def built_stanza(tmp_path, directory, source, package, version):
    changelog = tmp_path / f"{package}.changelog"
    changelog.write_text(
        format_changelog_entry(
            version,
            1,
            "noble",
            "Test",
            "Kolibri Test <test@example.com>",
            "Mon, 01 Jan 2024 00:00:00 +0000",
            package=source,
        )
    )
    build_dir = tmp_path / package
    build_dir.mkdir()
    control = subprocess.run(
        [
            "dpkg-gencontrol",
            f"-p{package}",
            f"-c{PLATFORMS / directory / 'debian' / 'control'}",
            f"-l{changelog}",
            f"-f{tmp_path / 'files'}",
            f"-P{build_dir}",
            "-O",
        ],
        cwd=tmp_path,
        check=True,
        stdout=subprocess.PIPE,
        text=True,
    ).stdout
    return (
        f"{control.strip()}\nFilename: ./{package}.deb\nSize: 1\nSHA256: {'0' * 64}\n"
    )


def simulate_upgrade(tmp_path, status, packages):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "Packages").write_text("\n".join(packages))
    for directory in ("etc", "lists/partial", "cache/archives/partial"):
        (tmp_path / directory).mkdir(parents=True)
    (tmp_path / "etc/sources.list").write_text(f"deb [trusted=yes] file:{repo} ./\n")
    (tmp_path / "status").write_text("\n".join(status))
    apt_get = [
        "apt-get",
        f"-oDir::Etc={tmp_path / 'etc'}",
        f"-oDir::State={tmp_path}",
        f"-oDir::State::lists={tmp_path / 'lists'}",
        f"-oDir::State::status={tmp_path / 'status'}",
        f"-oDir::Cache={tmp_path / 'cache'}",
    ]
    subprocess.run([*apt_get, "update"], check=True)
    output = subprocess.run(
        [*apt_get, "--simulate", "upgrade"],
        check=True,
        stdout=subprocess.PIPE,
        text=True,
    ).stdout
    return set(re.findall(r"^Inst (\S+)", output, re.MULTILINE))


@pytest.mark.skipif(not shutil.which("apt-get"), reason="needs apt-get")
@pytest.mark.parametrize(
    "python_version, upgraded",
    [("3.8.2", set()), ("3.10.6", {"kolibri", "kolibri-server"})],
)
def test_upgrade_from_published_0_20(tmp_path, python_version, upgraded):
    status = [
        installed_stanza("python3", python_version),
        installed_stanza("kolibri", "0.20.0~beta1-0ubuntu1", KOLIBRI_0_20_RELATIONS),
        installed_stanza(
            "kolibri-server", "0.20.0~beta1-0ubuntu1", SERVER_0_20_RELATIONS
        ),
        *(installed_stanza(name, version) for name, version in OTHER_INSTALLED.items()),
    ]
    packages = [
        built_stanza(tmp_path, "debian", "kolibri-source", "kolibri", "0.21.0"),
        built_stanza(
            tmp_path, "debian-server", "kolibri-server", "kolibri-server", "0.21.0"
        ),
    ]
    assert simulate_upgrade(tmp_path, status, packages) == upgraded
