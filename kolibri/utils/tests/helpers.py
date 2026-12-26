import os
import socket
import sys
from contextlib import contextmanager
from importlib import reload
from types import SimpleNamespace
from unittest import mock

from configobj import ConfigObj
from django.conf import settings
from django.test.utils import TestContextDecorator
from django.urls import clear_url_caches

from kolibri.utils import conf
from kolibri.utils import server
from kolibri.utils.options import option_spec


def _reload_module(module):
    if module in sys.modules:
        reload(sys.modules[module])


def _reset_options_dependent_modules():
    clear_url_caches()
    _reload_module(settings.ROOT_URLCONF)


class override_option(TestContextDecorator):
    """
    Acts as either a decorator or a context manager. If it's a decorator it
    takes a function and returns a wrapped function. If it's a contextmanager
    it's used with the ``with`` statement. In either event entering/exiting
    are called before and after, respectively, the function/block is executed.

    Note: adapted from django.test.utils.override_settings
    """

    def __init__(self, section, key, value):
        self.section = section
        self.key = key
        self.temp_value = value
        super().__init__()

    def enable(self):
        self.old_value = conf.OPTIONS[self.section][self.key]
        envvars = option_spec[self.section][self.key]["envvars"]
        self.old_envvars = {}
        for envvar in envvars:
            self.old_envvars[envvar] = os.environ.get(envvar, None)
            os.environ[envvar] = str(self.temp_value)
        conf.OPTIONS[self.section][self.key] = self.temp_value
        _reset_options_dependent_modules()

    def disable(self):
        conf.OPTIONS[self.section][self.key] = self.old_value
        for envvar, value in self.old_envvars.items():
            if value is None:
                del os.environ[envvar]
            else:
                os.environ[envvar] = value
        _reset_options_dependent_modules()


@contextmanager
def running_pid_file(port):
    with open(server.PID_FILE, "w", encoding="utf-8") as f:
        f.write(f"{os.getpid()}\n{port}\n\n{server.STATUS_RUNNING}\n")
    try:
        with mock.patch.object(
            server.requests.Session, "get", return_value=mock.Mock(status_code=200)
        ):
            yield
    finally:
        os.remove(server.PID_FILE)


def fake_port_binds(monkeypatch):
    recorded = SimpleNamespace(bound=[], errors={})

    class FakeSocket(socket.socket):
        def bind(self, address):
            recorded.bound.append(address)
            error = recorded.errors.get(address[1])
            if error:
                raise OSError(error, os.strerror(error))

    monkeypatch.setattr(socket, "socket", FakeSocket)
    return recorded


def pinned_http_port(ini_path):
    return ConfigObj(ini_path).get("Deployment", {}).get("HTTP_PORT")


TCP_HEADER = "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"


def tcp_row(port, state, inode, uid=0):
    return f"   0: 00000000:{port:04X} 00000000:0000 {state} 00000000:00000000 00:00000000 00000000 {uid:>5}        0 {inode} 1 0000000000000000 100 0 0 10 0\n"


def fake_nginx_on_port_80(proc, cgroup="0::/system.slice/nginx.service\n"):
    (proc / "net").mkdir(parents=True)
    (proc / "net" / "tcp").write_text(TCP_HEADER + tcp_row(22, "0A", 111))
    (proc / "net" / "tcp6").write_text(TCP_HEADER + tcp_row(80, "0A", 222))
    (proc / "20" / "fd").mkdir(parents=True)
    os.symlink("socket:[222]", proc / "20" / "fd" / "3")
    (proc / "20" / "comm").write_text("nginx\n")
    (proc / "20" / "cgroup").write_text(cgroup)
