import json
import os
import subprocess
import sys

import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PROBE = """
import json
import os


def pytest_collection_finish():
    home = os.environ["KOLIBRI_HOME"]
    with open(os.environ["PROBE_OUTPUT"], "w", encoding="utf-8") as f:
        json.dump(
            {
                "home": os.path.abspath(home),
                "real": os.path.realpath(home),
                "exists": os.path.isdir(home),
            },
            f,
        )
"""


@pytest.mark.parametrize(
    "args",
    [
        ["kolibri/utils/tests/test_data.py"],
        ["-p", "no:django", "test/test_cli_at_import.py"],
    ],
    ids=["kolibri", "test"],
)
def test_concurrent_runs_use_separate_temporary_homes(args, tmp_path):
    (tmp_path / "home_probe.py").write_text(PROBE, encoding="utf-8")
    ambient_home = tmp_path / "ambient"
    ambient_home.mkdir()
    (tmp_path / "real_tmp").mkdir()
    linked_tmp = tmp_path / "linked_tmp"
    linked_tmp.symlink_to(tmp_path / "real_tmp", target_is_directory=True)
    outputs = [tmp_path / "first.json", tmp_path / "second.json"]

    runs = [
        subprocess.Popen(
            [
                sys.executable,
                "-m",
                "pytest",
                "--collect-only",
                "-p",
                "home_probe",
                *args,
            ],
            cwd=REPO_ROOT,
            env={
                **os.environ,
                "DJANGO_SETTINGS_MODULE": "kolibri.deployment.default.settings.base",
                "KOLIBRI_HOME": str(ambient_home),
                "PROBE_OUTPUT": str(output),
                "PYTHONPATH": os.pathsep.join(
                    [str(tmp_path), os.environ.get("PYTHONPATH", "")]
                ),
                "TMPDIR": str(linked_tmp),
            },
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        for output in outputs
    ]
    logs = [run.communicate()[0].decode("utf-8", "replace") for run in runs]

    assert [run.returncode for run in runs] == [0, 0], "\n".join(logs)
    probes = [json.loads(output.read_text(encoding="utf-8")) for output in outputs]
    assert all(probe["exists"] for probe in probes)
    assert all(probe["home"] == probe["real"] for probe in probes)
    homes = {probe["home"] for probe in probes}
    assert len(homes) == 2
    assert str(ambient_home) not in homes
    assert not any(os.path.exists(home) for home in homes)
