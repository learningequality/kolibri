import os
import stat
import subprocess
import sys
import time

import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENTRYPOINT = os.path.join(REPO_ROOT, "docker", "dev", "entrypoint.sh")
SERVE = os.path.join(REPO_ROOT, "docker", "dev", "serve.sh")
QA_CHANNEL = "95a52b386f2c485cb97dd60901674a98"
EIGHT_DAYS = 8 * 24 * 60 * 60

STUB = """#!/bin/sh
echo "$(basename "$0") $*" >> "$STUB_LOG"
if [ -n "$FAIL_ON" ]; then case "$*" in *"$FAIL_ON"*) exit 1 ;; esac; fi
case "$*" in
  *"configure setup"*) touch "$KOLIBRI_HOME/db.sqlite3" ;;
  *importcontent*) echo content > "$KOLIBRI_HOME/content.txt" ;;
esac
"""


@pytest.fixture
def rig(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name in ("uv", "pnpm", "kolibri", "python"):
        stub = bin_dir / name
        stub.write_text(STUB)
        stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    worktree = tmp_path / "worktree"
    migrations = worktree / "kolibri" / "core" / "migrations"
    migrations.mkdir(parents=True)
    (migrations / "0001_initial.py").write_text("")
    (worktree / "kolibri" / "_version.py").write_text("")
    home = tmp_path / "home"
    home.mkdir()
    cache = tmp_path / "cache"
    cache.mkdir()
    log = tmp_path / "log"
    log.write_text("")
    env = {
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "STUB_LOG": str(log),
        "KOLIBRI_HOME": str(home),
        "KOLIBRI_DEV_CACHE": str(cache),
    }
    return {
        "worktree": worktree,
        "home": home,
        "cache": cache,
        "log": log,
        "env": env,
    }


def run(rig, script=ENTRYPOINT, extra_env=None, args=("true",)):
    if script == ENTRYPOINT and not sys.platform.startswith("linux"):
        pytest.skip("entrypoint.sh uses GNU stat, sha256sum and flock")
    env = dict(rig["env"], **(extra_env or {}))
    subprocess.run(
        ["sh", script, *args] if script else list(args),
        cwd=str(rig["worktree"]),
        env=env,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    calls = rig["log"].read_text().splitlines()
    rig["log"].write_text("")
    return calls


def templates(rig):
    root = rig["cache"] / "templates"
    if not root.exists():
        return []
    return [p for p in root.iterdir() if p.is_dir() and p.suffix != ".tmp"]


def provisioning(calls):
    return [
        call
        for call in calls
        if any(
            command in call
            for command in (
                "provisiondevice",
                "importchannel",
                "importcontent",
                "generateuserdata",
            )
        )
    ]


def wipe(home):
    for entry in home.iterdir():
        entry.unlink()


def test_fresh_home_without_template_provisions_and_saves_template(rig):
    calls = run(rig)

    assert any(call.startswith("uv sync --frozen") for call in calls)
    assert any(call.startswith("pnpm install") for call in calls)
    assert provisioning(calls) == [
        "kolibri manage provisiondevice --facility QA Facility --superusername admin"
        " --superuserpassword admin --preset formal --noinput",
        f"kolibri manage importchannel network {QA_CHANNEL}",
        f"kolibri manage importcontent network {QA_CHANNEL}",
        "kolibri manage generateuserdata",
    ]
    (template,) = templates(rig)
    assert (template / "db.sqlite3").exists()
    assert (template / "content.txt").read_text() == "content\n"


def test_fresh_home_copies_recent_template_without_provisioning(rig):
    run(rig)
    wipe(rig["home"])

    calls = run(rig)

    assert provisioning(calls) == []
    assert (rig["home"] / "content.txt").read_text() == "content\n"


def test_template_older_than_seven_days_is_reprovisioned(rig):
    run(rig)
    (template,) = templates(rig)
    old = time.time() - EIGHT_DAYS
    os.utime(str(template), (old, old))
    wipe(rig["home"])

    calls = run(rig)

    assert len(provisioning(calls)) == 4
    (template,) = templates(rig)
    assert template.stat().st_mtime > old + EIGHT_DAYS / 2


def test_template_from_another_migration_set_is_not_used(rig):
    run(rig)
    wipe(rig["home"])
    migrations = rig["worktree"] / "kolibri" / "core" / "migrations"
    (migrations / "0002_more.py").write_text("")

    calls = run(rig)

    assert len(provisioning(calls)) == 4
    assert len(templates(rig)) == 2


def test_failed_provisioning_is_retried_on_the_next_start(rig):
    with pytest.raises(subprocess.CalledProcessError):
        run(rig, extra_env={"FAIL_ON": "importchannel"})
    rig["log"].write_text("")
    assert templates(rig) == []

    calls = run(rig)

    assert len(provisioning(calls)) == 4
    assert (rig["home"] / "content.txt").read_text() == "content\n"


def test_template_from_an_edited_migration_is_not_used(rig):
    run(rig)
    wipe(rig["home"])
    migrations = rig["worktree"] / "kolibri" / "core" / "migrations"
    (migrations / "0001_initial.py").write_text("edited = True\n")

    calls = run(rig)

    assert len(provisioning(calls)) == 4


def test_interrupted_template_copy_is_retried_on_the_next_start(rig):
    run(rig)
    wipe(rig["home"])
    stub = rig["worktree"].parent / "bin" / "cp"
    stub.write_text('#!/bin/sh\ntouch "$KOLIBRI_HOME/db.sqlite3"\nexit 1\n')
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    with pytest.raises(subprocess.CalledProcessError):
        run(rig)
    stub.unlink()

    run(rig)

    assert (rig["home"] / "content.txt").read_text() == "content\n"


def test_provisioned_home_migrates_without_copy_or_provision(rig):
    run(rig)
    (rig["home"] / "marker").write_text("")

    calls = run(rig)

    assert provisioning(calls) == []
    assert any("_migrate_databases" in call for call in calls)
    assert (rig["home"] / "marker").exists()


def test_lod_role_migrates_without_installing_or_provisioning(rig):
    calls = run(rig, extra_env={"KOLIBRI_DEV_ROLE": "lod"})

    assert not any(call.startswith(("uv ", "pnpm ")) for call in calls)
    assert provisioning(calls) == []
    assert [call for call in calls if "_migrate_databases" in call] == [
        "python -m kolibri manage shell -c"
        " from kolibri.utils.main import _migrate_databases; _migrate_databases()"
    ]
    assert templates(rig) == []


def test_entrypoint_execs_the_command(rig):
    calls = run(rig, args=("pnpm", "run", "devserver"))

    assert calls[-1] == "pnpm run devserver"


def git(cwd, *args):
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=str(cwd),
        check=True,
        stdout=subprocess.PIPE,
    )


def test_lint_changed_lints_only_files_changed_since_base(rig):
    repo = rig["worktree"]
    (repo / "unchanged.py").write_text("")
    (repo / "committed.py").write_text("")
    (repo / "removed.py").write_text("")
    git(repo, "init", "-q")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "base")
    git(repo, "tag", "base")
    (repo / "committed.py").write_text("x = 1\n")
    git(repo, "rm", "-q", "removed.py")
    git(repo, "commit", "-q", "-am", "change")
    (repo / "unchanged.py").write_text("")
    (repo / "edited.py").write_text("")
    stub = repo.parent / "bin" / "prek"
    stub.write_text(STUB)
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)

    calls = run(
        rig,
        script=None,
        args=("make", "-s", "-f", os.path.join(REPO_ROOT, "Makefile"), "lint-changed"),
        extra_env={"BASE": "base"},
    )

    (call,) = calls
    assert call.split()[:3] == ["prek", "run", "--files"]
    assert sorted(call.split()[3:]) == ["committed.py", "edited.py"]


def test_lint_changed_fails_without_a_base(rig):
    git(rig["worktree"], "init", "-q")
    stub = rig["worktree"].parent / "bin" / "prek"
    stub.write_text(STUB)
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)

    with pytest.raises(subprocess.CalledProcessError):
        run(
            rig,
            script=None,
            args=("make", "-f", os.path.join(REPO_ROOT, "Makefile"), "lint-changed"),
        )

    assert rig["log"].read_text() == ""


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no execute bit")
@pytest.mark.parametrize("name", ["entrypoint.sh", "serve.sh", "share-with-any-uid.sh"])
def test_image_scripts_are_executable(name):
    assert os.access(os.path.join(REPO_ROOT, "docker", "dev", name), os.X_OK)


DOCKER_STUB = """#!/bin/sh
echo "docker $*" >> "$STUB_LOG"
case "$*" in
  *inspect*) echo healthy ;;
  *"ps -q"*) echo container ;;
esac
"""


def test_with_postgres_starts_and_removes_only_postgres(rig):
    stub = rig["worktree"].parent / "bin" / "docker"
    stub.write_text(DOCKER_STUB)
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    (rig["worktree"] / "Makefile").write_text(
        f"include {os.path.join(REPO_ROOT, 'Makefile')}\nnoop:\n\ttrue\n"
    )

    calls = run(rig, script=None, args=("make", "-s", "noop-with-postgres"))

    compose = [call for call in calls if call.startswith("docker compose")]
    assert compose == [
        "docker compose up --detach postgres",
        "docker compose ps -q postgres",
        "docker compose rm --stop --force postgres",
    ]
    assert calls[-1] == "docker volume rm kolibri-pg"


def watcher(calls):
    (call,) = calls
    return next(part for part in call.split(" pnpm run ") if part.startswith("watch"))


def test_serve_advertises_the_public_webpack_port(rig):
    calls = run(rig, SERVE, {"WEBPACK_DEV_SERVER_PORT": "41234"}, args=())

    assert watcher(calls) == (
        "watch --write-to-disk --host 0.0.0.0 --public-port 41234"
    )
    assert "pnpm run python-devserver" in calls[0]
    assert "pnpm run sandbox-dev" in calls[0]


def test_serve_without_public_port_omits_it(rig):
    calls = run(rig, SERVE, args=())

    assert watcher(calls).split() == ["watch", "--write-to-disk", "--host", "0.0.0.0"]
