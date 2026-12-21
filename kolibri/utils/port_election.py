import errno
import logging
import os
import socket
from collections import namedtuple

from kolibri.utils.options import read_options_file
from kolibri.utils.options import update_options_file

try:
    import pwd
except ImportError:
    pwd = None

logger = logging.getLogger(__name__)

PREFERRED_HTTP_PORT = 80
FALLBACK_HTTP_PORT = 8080
PROCFS_PATH = "/proc"

# Socket state column of /proc/net/tcp{,6}: include/net/tcp_states.h TCP_LISTEN
_TCP_LISTEN = "0A"

IN_USE = "IN_USE"
IN_USE_BY_PROCESS = "IN_USE_BY_PROCESS"
IN_USE_BY_USER = "IN_USE_BY_USER"
PERMISSION_DENIED = "PERMISSION_DENIED"
UNAVAILABLE = "UNAVAILABLE"

BindFailure = namedtuple("BindFailure", ["code", "detail"])


def claim_http_port(port, ini_filename="options.ini", serving_port=None):
    """
    :returns: None once the port is saved, else the BindFailure that kept it unsaved
    """
    deployment = read_options_file(ini_filename=ini_filename)["Deployment"]
    return _claim(deployment["LISTEN_ADDRESS"], port, ini_filename, serving_port)


def elect_unset_http_port(ini_filename="options.ini"):
    deployment = read_options_file(ini_filename=ini_filename)["Deployment"]
    if "HTTP_PORT" not in deployment.defaults:
        logger.info("HTTP_PORT is set explicitly; skipping port election")
        return
    _elect(deployment["LISTEN_ADDRESS"], PREFERRED_HTTP_PORT, ini_filename)


def elect_http_port(preferred_port, ini_filename="options.ini", serving_port=None):
    deployment = read_options_file(ini_filename=ini_filename)["Deployment"]
    _elect(deployment["LISTEN_ADDRESS"], preferred_port, ini_filename, serving_port)


def _elect(address, preferred_port, ini_filename, serving_port=None):
    candidates = list(dict.fromkeys([preferred_port, FALLBACK_HTTP_PORT]))

    for port in candidates:
        failure = _claim(address, port, ini_filename, serving_port)
        if failure is None:
            logger.info("Elected HTTP port %s", port)
            return
        logger.warning("Port %s is %s", port, _describe_failure(failure))

    logger.warning(
        "None of ports %s could be bound; HTTP_PORT unchanged",
        ", ".join(str(port) for port in candidates),
    )


def _claim(address, port, ini_filename, serving_port):
    error = None if port == serving_port else _bind_error(address, port)
    if error is not None:
        return _bind_failure(error, port)
    update_options_file("Deployment", "HTTP_PORT", port, ini_filename)
    return None


def _bind_error(address, port):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        # cheroot's ``prepare_socket`` sets SO_REUSEADDR except on Windows,
        # so a port held only by TIME_WAIT connections is bindable by the server.
        if os.name != "nt":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((address, port))
    except OSError as e:
        return e
    finally:
        sock.close()
    return None


_BIND_ERROR_CODES = {
    errno.EADDRINUSE: IN_USE,
    errno.EACCES: PERMISSION_DENIED,
}
# Winsock reports a refused bind as WSAEACCES, not the CRT's EACCES.
if hasattr(errno, "WSAEACCES"):
    _BIND_ERROR_CODES[errno.WSAEACCES] = PERMISSION_DENIED


def _bind_failure(error, port):
    code = _BIND_ERROR_CODES.get(error.errno)
    if code is None:
        return BindFailure(UNAVAILABLE, error.strerror)
    # Linux checks bind privilege before port occupancy, so an
    # unprivileged bind to an occupied port below 1024 reports EACCES.
    listeners = _listening_sockets(port)
    if listeners:
        return _listener_failure(listeners)
    return BindFailure(code, None)


_FAILURE_LOG_TEXT = {
    IN_USE: "in use",
    IN_USE_BY_PROCESS: "in use by {}",
    IN_USE_BY_USER: "in use by a process of user {}",
    PERMISSION_DENIED: "unavailable: permission denied",
    UNAVAILABLE: "unavailable: {}",
}


def _describe_failure(failure):
    return _FAILURE_LOG_TEXT[failure.code].format(failure.detail)


def _listening_sockets(port):
    """
    :returns: a dict of listening socket inode to owning uid
    """
    listeners = {}
    for table in ("tcp", "tcp6"):
        try:
            with open(os.path.join(PROCFS_PATH, "net", table), encoding="utf-8") as f:
                next(f)
                for line in f:
                    # Columns: sl local_address rem_address st ... uid (8th) timeout inode (10th)
                    fields = line.split()
                    local_port = int(fields[1].rsplit(":", 1)[1], 16)
                    if fields[3] == _TCP_LISTEN and local_port == port:
                        listeners[fields[9]] = int(fields[7])
        except OSError:
            continue
    return listeners


def _listener_failure(listeners):
    targets = {f"socket:[{inode}]" for inode in listeners}
    for pid in os.listdir(PROCFS_PATH):
        if not pid.isdigit():
            continue
        fd_dir = os.path.join(PROCFS_PATH, pid, "fd")
        try:
            if any(
                os.readlink(os.path.join(fd_dir, fd)) in targets
                for fd in os.listdir(fd_dir)
            ):
                return BindFailure(IN_USE_BY_PROCESS, _describe_process(pid))
        except (PermissionError, FileNotFoundError):
            continue
    users = sorted({_user_name(uid) for uid in listeners.values()})
    return BindFailure(IN_USE_BY_USER, ", ".join(users))


def _user_name(uid):
    try:
        return pwd.getpwuid(uid).pw_name
    except KeyError:
        return str(uid)


def _describe_process(pid):
    with open(
        os.path.join(PROCFS_PATH, pid, "comm"), encoding="utf-8", errors="replace"
    ) as f:
        name = f.read().strip()
    with open(os.path.join(PROCFS_PATH, pid, "cgroup"), encoding="utf-8") as f:
        unit = None
        for line in f:
            for segment in line.strip().split("/"):
                if segment.endswith((".service", ".scope")):
                    unit = segment
    if unit and unit.endswith(".service"):
        return f"{name} ({unit})"
    return name
