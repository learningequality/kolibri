import os
import socket
import subprocess
import sys
import tarfile
import threading
from http.server import BaseHTTPRequestHandler
from http.server import HTTPServer
from types import SimpleNamespace

import agent
import pytest


@pytest.fixture()
def paths(tmp_path, monkeypatch):
    base = tmp_path / "bench"
    monkeypatch.setattr(agent, "BASE", str(base))
    monkeypatch.setattr(agent, "VENVS", str(base / "venvs"))
    monkeypatch.setattr(agent, "TEMPLATE", str(base / "template"))
    monkeypatch.setattr(agent, "RUN_HOME", str(base / "run_home"))
    monkeypatch.setattr(agent, "DOWNLOADS", str(base / "downloads"))
    monkeypatch.setattr(agent, "HASH_FILE", str(base / "template.hash"))
    return base


def make_template_tar(tmp_path):
    src = tmp_path / "template_src"
    (src / "content").mkdir(parents=True)
    (src / "db.sqlite3").write_text("database")
    (src / "content" / "file.mp4").write_text("video")
    tar_path = tmp_path / "template.tar.gz"
    with tarfile.open(tar_path, "w:gz") as tar:
        tar.add(src, arcname=".")
    return tar_path


def test_seed_template_downloads_and_unpacks(paths, tmp_path):
    tar_path = make_template_tar(tmp_path)
    result = agent.Agent("http://unused", "tok").do_seed_template(
        {"url": tar_path.as_uri(), "hash": "abc123"}
    )
    assert result["ok"]
    assert os.path.exists(os.path.join(agent.TEMPLATE, "db.sqlite3"))
    with open(agent.HASH_FILE, encoding="utf-8") as f:
        assert f.read() == "abc123"
    assert os.listdir(agent.DOWNLOADS) == []


def test_seed_template_skips_when_hash_matches(paths, tmp_path):
    tar_path = make_template_tar(tmp_path)
    a = agent.Agent("http://unused", "tok")
    a.do_seed_template({"url": tar_path.as_uri(), "hash": "abc123"})
    result = a.do_seed_template({"url": "http://would-404", "hash": "abc123"})
    assert result["ok"]
    assert "cached" in result["detail"]


def test_seed_template_replaces_on_hash_change(paths, tmp_path):
    tar_path = make_template_tar(tmp_path)
    a = agent.Agent("http://unused", "tok")
    a.do_seed_template({"url": tar_path.as_uri(), "hash": "old"})
    stale = os.path.join(agent.TEMPLATE, "stale.txt")
    with open(stale, "w", encoding="utf-8") as f:
        f.write("leftover")
    a.do_seed_template({"url": tar_path.as_uri(), "hash": "new"})
    assert not os.path.exists(stale)


def test_seed_template_failure_preserves_old_template(paths, tmp_path):
    tar_path = make_template_tar(tmp_path)
    a = agent.Agent("http://unused", "tok")
    a.do_seed_template({"url": tar_path.as_uri(), "hash": "good"})
    bad = tmp_path / "bad.tar.gz"
    bad.write_bytes(b"not a tarball")
    result = a.execute(
        {
            "id": "1",
            "action": "seed-template",
            "params": {"url": bad.as_uri(), "hash": "new"},
        }
    )
    assert not result["ok"]
    assert os.path.exists(os.path.join(agent.TEMPLATE, "db.sqlite3"))
    assert a.do_reset_home({})["ok"]


def test_prune_keeps_most_recently_used_dirs(paths):
    venvs = paths / "venvs"
    for age, sha in enumerate(["newest", "older", "oldest"]):
        (venvs / sha).mkdir(parents=True)
        os.utime(venvs / sha, (1000 - age, 1000 - age))
    agent.prune_subdirs(str(venvs), "current", kept=2)
    assert os.listdir(venvs) == ["newest"]


def test_report_retries_failed_result_post(monkeypatch):
    monkeypatch.setattr(agent, "RETRY_DELAY", 0)
    a = agent.Agent("http://unused", "tok")
    attempts = []

    def flaky_request(path, payload=None, timeout=None):
        attempts.append(payload)
        if len(attempts) < 3:
            raise agent.URLError("connection reset")
        return 200, {}

    monkeypatch.setattr(a, "_request", flaky_request)
    a.report({"id": "1", "ok": True, "detail": "done"})
    assert len(attempts) == 3


def test_reset_home_copies_template(paths, tmp_path):
    tar_path = make_template_tar(tmp_path)
    a = agent.Agent("http://unused", "tok")
    a.do_seed_template({"url": tar_path.as_uri(), "hash": "abc"})
    result = a.do_reset_home({})
    assert result["ok"]
    assert os.path.exists(os.path.join(agent.RUN_HOME, "db.sqlite3"))
    junk = os.path.join(agent.RUN_HOME, "junk.log")
    with open(junk, "w", encoding="utf-8") as f:
        f.write("x")
    a.do_reset_home({})
    assert not os.path.exists(junk)


def test_reset_home_stops_a_server_still_running_on_it(paths, tmp_path):
    tar_path = make_template_tar(tmp_path)
    a = agent.Agent("http://unused", "tok")
    a.do_seed_template({"url": tar_path.as_uri(), "hash": "abc"})
    server = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    a.server = server
    try:
        assert a.do_reset_home({})["ok"]
        assert a.server is None
        assert server.poll() is not None
    finally:
        server.kill()
        server.wait()


def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_started_server_has_telemetry_disabled(paths, tmp_path, monkeypatch):
    monkeypatch.setattr(agent, "SERVER_LOG", str(paths / "server.log"))
    env_dump = tmp_path / "env"
    monkeypatch.setenv("ENV_DUMP", str(env_dump))
    monkeypatch.setenv("KOLIBRI_RUN_MODE", "dev")
    kolibri = paths / "venvs" / agent.venv_name("abc") / "bin" / "kolibri"
    kolibri.parent.mkdir(parents=True)
    kolibri.write_text(
        '#!/bin/sh\nprintf "%s\\n%s\\n%s\\n" "$KOLIBRI_DISABLE_PING"'
        ' "$KOLIBRI_RUN_MODE" "$KOLIBRI_HOME" > "$ENV_DUMP"\n'
    )
    os.chmod(kolibri, 0o755)
    agent.Agent("http://unused", "tok").do_start({"sha": "abc", "port": _free_port()})
    assert env_dump.read_text().splitlines() == ["1", "load-test", agent.RUN_HOME]


def test_start_refuses_a_port_another_kolibri_holds(paths, monkeypatch):
    monkeypatch.setattr(agent, "SERVER_LOG", str(paths / "server.log"))

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"application": "kolibri"}')

    kolibri = paths / "venvs" / agent.venv_name("abc") / "bin" / "kolibri"
    kolibri.parent.mkdir(parents=True)
    kolibri.write_text("#!/bin/sh\nexec sleep 5\n")
    kolibri.chmod(0o755)
    device = agent.Agent("http://unused", "tok")
    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        result = device.do_start({"sha": "abc", "port": server.server_address[1]})
        server.shutdown()
    device.do_stop({})
    assert not result["ok"]


FAKE_KOLIBRI = """#!{python}
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{{"kolibri_version": "0.19.4"}}')


HTTPServer(("127.0.0.1", int(sys.argv[-1])), Handler).serve_forever()
"""


def test_start_serves_the_build_until_stop(paths, monkeypatch):
    monkeypatch.setattr(agent, "SERVER_LOG", str(paths / "server.log"))
    monkeypatch.setattr(agent.time, "sleep", lambda seconds: None)
    kolibri = paths / "venvs" / agent.venv_name("abc") / "bin" / "kolibri"
    kolibri.parent.mkdir(parents=True)
    kolibri.write_text(FAKE_KOLIBRI.format(python=sys.executable))
    kolibri.chmod(0o755)
    device = agent.Agent("http://unused", "tok")
    started = device.do_start({"sha": "abc", "port": _free_port()})
    server = device.server
    try:
        assert started["ok"], started["detail"]
        assert device.do_stop({})["ok"]
        assert server.poll() is not None
    finally:
        server.kill()
        server.wait()


def test_install_reuses_a_venv_built_by_the_same_python(paths):
    kolibri = paths / "venvs" / agent.venv_name("abc") / "bin" / "kolibri"
    kolibri.parent.mkdir(parents=True)
    kolibri.write_text("#!/bin/sh\n")
    result = agent.Agent("http://unused", "tok").do_install(
        {"sha": "abc", "url": "http://would-404/abc.whl", "filename": "abc.whl"}
    )
    assert result == {"ok": True, "detail": "venv cached"}


def test_install_prunes_old_venvs_to_keep_its_own(paths, monkeypatch):
    for age, sha in enumerate("abcd", 1):
        venv = paths / "venvs" / agent.venv_name(sha)
        venv.mkdir(parents=True)
        os.utime(venv, (age, age))
    partial = paths / "venvs" / agent.venv_name("e")
    partial.mkdir(parents=True)
    os.utime(partial, (99, 99))

    def fake_download(url, dest, token):
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "wb") as f:
            f.write(b"wheel")
        return dest

    installed = []

    def fake_run(cmd, **kwargs):
        if cmd[1:3] == ["-m", "venv"]:
            kolibri = os.path.join(cmd[3], "bin", "kolibri")
            os.makedirs(os.path.dirname(kolibri))
            open(kolibri, "w", encoding="utf-8").close()
        else:
            with open(cmd[-1], "rb") as f:
                installed.append((os.path.basename(cmd[-1]), f.read()))
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(agent, "download", fake_download)
    monkeypatch.setattr(agent.subprocess, "run", fake_run)
    agent.Agent("http://unused", "tok").do_install(
        {"sha": "e", "url": "http://hub/e.whl", "filename": "kolibri.whl"}
    )
    assert installed == [("kolibri.whl", b"wheel")]
    assert sorted(os.listdir(paths / "venvs")) == [
        agent.venv_name(sha) for sha in "bcde"
    ]


def test_install_does_not_reuse_another_pythons_venv(paths, monkeypatch):
    kolibri = paths / "venvs" / agent.venv_name("abc") / "bin" / "kolibri"
    kolibri.parent.mkdir(parents=True)
    kolibri.write_text("#!/bin/sh\n")
    other_python = SimpleNamespace(version_info=SimpleNamespace(major=3, minor=1))
    monkeypatch.setattr(agent, "sys", other_python)
    with pytest.raises(agent.URLError):
        agent.Agent("http://unused", "tok").do_install(
            {"sha": "abc", "url": "file:///missing.whl", "filename": "abc.whl"}
        )
