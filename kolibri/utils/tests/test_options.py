"""
Tests for `kolibri.utils.options` module.
"""

import codecs
import copy
import logging
import os
import sys
import tempfile
from unittest import mock

import pytest
from configobj import ConfigObj

from kolibri.deployment.default.sqlite_db_names import ADDITIONAL_SQLITE_DATABASES
from kolibri.utils import options

logger = logging.getLogger(__name__)


def test_option_reading_and_precedence_rules():
    """
    Checks that options can be read from a dummy options.ini file, and overridden by env vars.
    """
    if sys.platform == "win32":
        _CONTENT_DIR = "C:\\mycontentdir"
    else:
        _CONTENT_DIR = "/mycontentdir"
    _HTTP_PORT_INI = 7007
    _HTTP_PORT_ENV = 9009

    _, tmp_ini_path = tempfile.mkstemp(prefix="options", suffix=".ini")
    with open(tmp_ini_path, "w", encoding="utf-8") as f:
        f.write(
            "\n".join(
                [
                    "[Paths]",
                    f"CONTENT_DIR = {_CONTENT_DIR}",
                    "[Deployment]",
                    f"HTTP_PORT = {_HTTP_PORT_INI}",
                ]
            )
        )

    # when env vars are empty, values are drawn from ini file
    with mock.patch.dict(
        os.environ, {"KOLIBRI_HOME": os.environ["KOLIBRI_HOME"]}, clear=True
    ):
        OPTIONS = options.read_options_file(ini_filename=tmp_ini_path)
        assert OPTIONS["Paths"]["CONTENT_DIR"] == _CONTENT_DIR
        assert OPTIONS["Deployment"]["HTTP_PORT"] == _HTTP_PORT_INI

    # when an env var is set, use those instead of ini file values
    with mock.patch.dict(
        os.environ,
        {
            "KOLIBRI_LISTEN_PORT": str(_HTTP_PORT_ENV),
            "KOLIBRI_HOME": os.environ["KOLIBRI_HOME"],
        },
        clear=True,
    ):
        OPTIONS = options.read_options_file(ini_filename=tmp_ini_path)
        assert OPTIONS["Deployment"]["HTTP_PORT"] == _HTTP_PORT_ENV

    # when a higher precedence env var is set, it overrides the lower precedence env var
    with mock.patch.dict(
        os.environ,
        {"KOLIBRI_HTTP_PORT": str(_HTTP_PORT_ENV), "KOLIBRI_LISTEN_PORT": "64000"},
    ):
        OPTIONS = options.read_options_file(ini_filename=tmp_ini_path)
        assert OPTIONS["Deployment"]["HTTP_PORT"] == _HTTP_PORT_ENV


def test_default_envvar_generation():
    """
    Checks that options can be read from a dummy options.ini file, and overridden by env vars.
    """
    if sys.platform == "win32":
        _CONTENT_DIR = "C:\\mycontentdir"
    else:
        _CONTENT_DIR = "/mycontentdir"

    _, tmp_ini_path = tempfile.mkstemp(prefix="options", suffix=".ini")

    # when an env var is set, use those instead of ini file values
    with mock.patch.dict(
        os.environ,
        {"KOLIBRI_CONTENT_DIR": _CONTENT_DIR},
    ):
        OPTIONS = options.read_options_file(ini_filename=tmp_ini_path)
        assert OPTIONS["Paths"]["CONTENT_DIR"] == _CONTENT_DIR


def test_database_ssl_mode_envvar():
    _, tmp_ini_path = tempfile.mkstemp(prefix="options", suffix=".ini")

    with mock.patch.dict(
        os.environ,
        {
            "KOLIBRI_HOME": os.environ["KOLIBRI_HOME"],
            "KOLIBRI_DATABASE_SSL_MODE": "require",
        },
        clear=True,
    ):
        OPTIONS = options.read_options_file(ini_filename=tmp_ini_path)
        assert OPTIONS["Database"]["DATABASE_SSL_MODE"] == "require"


def test_improper_settings_display_errors_and_exit(caplog):
    """
    Checks invalid options log errors and exit.
    """

    _, tmp_ini_path = tempfile.mkstemp(prefix="options", suffix=".ini")

    # non-numeric arguments for an integer option in the ini file cause it to bail
    with open(tmp_ini_path, "w", encoding="utf-8") as f:
        f.write("[Deployment]\nHTTP_PORT = abba")
    with mock.patch.dict(
        os.environ, {"KOLIBRI_HOME": os.environ["KOLIBRI_HOME"]}, clear=True
    ):
        with pytest.raises(SystemExit):
            options.read_options_file(ini_filename=tmp_ini_path)
        assert 'value "abba" is of the wrong type' in caplog.messages[-2]

    # non-numeric arguments for an integer option in the env var cause it to bail, even when ini file is ok
    with open(tmp_ini_path, "w", encoding="utf-8") as f:
        f.write("[Deployment]\nHTTP_PORT = 1278")
    with mock.patch.dict(
        os.environ,
        {"KOLIBRI_HTTP_PORT": "baba", "KOLIBRI_HOME": os.environ["KOLIBRI_HOME"]},
        clear=True,
    ):
        with pytest.raises(SystemExit):
            options.read_options_file(ini_filename=tmp_ini_path)
        assert 'value "baba" is of the wrong type' in caplog.messages[-2]

    # out-of-bounds value for an option with validator_args bounds causes it to bail
    with open(tmp_ini_path, "w", encoding="utf-8") as f:
        f.write("[Tasks]\nSUPERVISOR_STALE_THRESHOLD = 14")
    with mock.patch.dict(
        os.environ, {"KOLIBRI_HOME": os.environ["KOLIBRI_HOME"]}, clear=True
    ):
        with pytest.raises(SystemExit):
            options.read_options_file(ini_filename=tmp_ini_path)
        assert 'value "14" is too small' in caplog.messages[-2]

    # invalid choice for "option" type causes it to bail
    with open(tmp_ini_path, "w", encoding="utf-8") as f:
        f.write("[Database]\nDATABASE_ENGINE = penguin")
    with mock.patch.dict(
        os.environ, {"KOLIBRI_HOME": os.environ["KOLIBRI_HOME"]}, clear=True
    ):
        with pytest.raises(SystemExit):
            options.read_options_file(ini_filename=tmp_ini_path)
        assert 'value "penguin" is unacceptable' in caplog.messages[-2]

    # invalid choice for postgres ssl mode causes it to bail
    with open(tmp_ini_path, "w", encoding="utf-8") as f:
        f.write("[Database]\nDATABASE_SSL_MODE = maybe")
    with mock.patch.dict(
        os.environ, {"KOLIBRI_HOME": os.environ["KOLIBRI_HOME"]}, clear=True
    ):
        with pytest.raises(SystemExit):
            options.read_options_file(ini_filename=tmp_ini_path)
        assert 'value "maybe" is unacceptable' in caplog.messages[-2]


@pytest.mark.parametrize(
    "contents,expected_error",
    [
        (b"garbage line\n", "Invalid line ('garbage line')"),
        (
            b"[Paths]\nCONTENT_DIR = /a\nCONTENT_DIR = /b\n",
            "Duplicate keyword name at line 3",
        ),
        (
            b"[Paths]\nCONTENT_DIR = /a\n[Paths]\nCONTENT_DIR = /b\n",
            "Duplicate section name at line 3",
        ),
        ("[Deployment]\nPROJECT = café\n".encode("cp1252"), "not UTF-8 encoded"),
        ("[Deployment]\nPROJECT = café\n".encode("utf-16"), "not UTF-8 encoded"),
        (
            codecs.BOM_UTF16_BE + "[Deployment]\nPROJECT = café\n".encode("utf-16-be"),
            "not UTF-8 encoded",
        ),
        ("[Deployment]\nPROJECT = cafe\n".encode("utf-16-le"), "Invalid line"),
    ],
    ids=[
        "stray-line",
        "duplicate-key",
        "duplicate-section",
        "windows-1252",
        "utf-16-bom",
        "utf-16-be-bom",
        "utf-16-no-bom",
    ],
)
def test_unparseable_options_file_display_errors_and_exit(
    contents, expected_error, caplog
):
    _, tmp_ini_path = tempfile.mkstemp(prefix="options", suffix=".ini")
    with open(tmp_ini_path, "wb") as f:
        f.write(contents)
    with mock.patch.dict(
        os.environ, {"KOLIBRI_HOME": os.environ["KOLIBRI_HOME"]}, clear=True
    ):
        with pytest.raises(SystemExit):
            options.read_options_file(ini_filename=tmp_ini_path)
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert any(tmp_ini_path in e and expected_error in e for e in errors)
    assert caplog.records[-1].levelno == logging.CRITICAL


def test_options_file_with_utf8_bom_is_read():
    _, tmp_ini_path = tempfile.mkstemp(prefix="options", suffix=".ini")
    with open(tmp_ini_path, "wb") as f:
        f.write(codecs.BOM_UTF8 + "[Deployment]\nPROJECT = café\n".encode("utf-8"))
    with mock.patch.dict(
        os.environ, {"KOLIBRI_HOME": os.environ["KOLIBRI_HOME"]}, clear=True
    ):
        OPTIONS = options.read_options_file(ini_filename=tmp_ini_path)
    assert OPTIONS["Deployment"]["PROJECT"] == "café"


def test_invalid_option_spec_is_not_reported_as_an_encoding_error(monkeypatch):
    spec = copy.deepcopy(options.option_spec)
    spec["Plugin"] = {"X": {"default": "a"}}
    monkeypatch.setattr(options, "option_spec", spec)
    _, tmp_ini_path = tempfile.mkstemp(prefix="options", suffix=".ini")
    with mock.patch.dict(
        os.environ, {"KOLIBRI_HOME": os.environ["KOLIBRI_HOME"]}, clear=True
    ):
        with pytest.raises(KeyError):
            options.read_options_file(ini_filename=tmp_ini_path)


def test_validator_args_enforce_bounds(monkeypatch, caplog):
    """
    Checks that validator_args on an option spec are passed through to the
    underlying configobj checker (e.g. min/max for integer options).
    """
    spec = copy.deepcopy(options.option_spec)
    spec["Tasks"]["REGULAR_PRIORITY_WORKERS"]["validator_args"] = {"min": 1}
    monkeypatch.setattr(options, "option_spec", spec)

    _, tmp_ini_path = tempfile.mkstemp(prefix="options", suffix=".ini")

    # out-of-bounds values log errors and exit
    with open(tmp_ini_path, "w", encoding="utf-8") as f:
        f.write("[Tasks]\nREGULAR_PRIORITY_WORKERS = 0")
    with mock.patch.dict(
        os.environ, {"KOLIBRI_HOME": os.environ["KOLIBRI_HOME"]}, clear=True
    ):
        with pytest.raises(SystemExit):
            options.read_options_file(ini_filename=tmp_ini_path)
        assert 'value "0" is too small' in caplog.messages[-2]

    # values within bounds are read as normal
    with open(tmp_ini_path, "w", encoding="utf-8") as f:
        f.write("[Tasks]\nREGULAR_PRIORITY_WORKERS = 2")
    with mock.patch.dict(
        os.environ, {"KOLIBRI_HOME": os.environ["KOLIBRI_HOME"]}, clear=True
    ):
        OPTIONS = options.read_options_file(ini_filename=tmp_ini_path)
        assert OPTIONS["Tasks"]["REGULAR_PRIORITY_WORKERS"] == 2


def test_deprecated_values_ini_file(caplog):
    """
    Checks that deprecated options log warnings.
    """

    _, tmp_ini_path = tempfile.mkstemp(prefix="options", suffix=".ini")

    # deprecated options in the ini file log warnings
    with open(tmp_ini_path, "w", encoding="utf-8") as f:
        f.write("[Server]\nCHERRYPY_START = false")
    options.read_options_file(ini_filename=tmp_ini_path)
    assert any("deprecated" in msg for msg in caplog.messages)


def test_deprecated_values_envvars(caplog):
    """
    Checks that deprecated options log warnings.
    """

    _, tmp_ini_path = tempfile.mkstemp(prefix="options", suffix=".ini")
    # deprecated options in the envvars log warnings
    with open(tmp_ini_path, "w", encoding="utf-8") as f:
        f.write("\n")
    with mock.patch.dict(
        os.environ,
        {
            "KOLIBRI_CHERRYPY_START": "false",
            "KOLIBRI_HOME": os.environ["KOLIBRI_HOME"],
        },
        clear=True,
    ):
        options.read_options_file(ini_filename=tmp_ini_path)
        assert any("deprecated" in msg for msg in caplog.messages)


def test_deprecated_envvars(caplog):
    """
    Checks that deprecated options log warnings.
    """

    _, tmp_ini_path = tempfile.mkstemp(prefix="options", suffix=".ini")
    # deprecated envvars for otherwise valid options log warnings
    with open(tmp_ini_path, "w", encoding="utf-8") as f:
        f.write("\n")
    with mock.patch.dict(
        os.environ,
        {"KOLIBRI_LISTEN_PORT": "1234", "KOLIBRI_HOME": os.environ["KOLIBRI_HOME"]},
        clear=True,
    ):
        options.read_options_file(ini_filename=tmp_ini_path)
        assert any("deprecated" in msg for msg in caplog.messages)


def test_deprecated_aliases(caplog):
    """
    Checks that deprecated options log warnings.
    """

    _, tmp_ini_path = tempfile.mkstemp(prefix="options", suffix=".ini")
    # deprecated aliases for otherwise valid options log warnings
    with open(tmp_ini_path, "w", encoding="utf-8") as f:
        f.write("[Cache]\nCACHE_REDIS_MIN_DB = 7")
    options.read_options_file(ini_filename=tmp_ini_path)
    assert any("deprecated" in msg for msg in caplog.messages)


def test_deprecated_aliases_envvars(caplog):
    """
    Checks that deprecated options log warnings.
    """

    _, tmp_ini_path = tempfile.mkstemp(prefix="options", suffix=".ini")
    # envvars for deprecated aliases of otherwise valid options log warnings
    with open(tmp_ini_path, "w", encoding="utf-8") as f:
        f.write("\n")
    with mock.patch.dict(os.environ, {"KOLIBRI_CACHE_REDIS_MIN_DB": "1234"}):
        options.read_options_file(ini_filename=tmp_ini_path)
        assert any("deprecated" in msg for msg in caplog.messages)


def test_option_writing():
    """
    Checks that options can be written to a dummy options.ini file, validated, and then read back.
    """
    if sys.platform == "win32":
        _OLD_CONTENT_DIR = "C:\\mycontentdir"
        _NEW_CONTENT_DIR = "C:\\goodnessme"
    else:
        _OLD_CONTENT_DIR = "/mycontentdir"
        _NEW_CONTENT_DIR = "/goodnessme"
    _HTTP_PORT_GOOD = 7007
    _HTTP_PORT_BAD = "abba"

    _, tmp_ini_path = tempfile.mkstemp(prefix="options", suffix=".ini")
    with open(tmp_ini_path, "w", encoding="utf-8") as f:
        f.write(
            "\n".join(
                [
                    "[Paths]",
                    f"CONTENT_DIR = {_OLD_CONTENT_DIR}",
                    "[Deployment]",
                    f"HTTP_PORT = {_HTTP_PORT_GOOD}",
                ]
            )
        )

    with mock.patch.dict(
        os.environ, {"KOLIBRI_HOME": os.environ["KOLIBRI_HOME"]}, clear=True
    ):
        # check that values are set correctly to begin with
        OPTIONS = options.read_options_file(ini_filename=tmp_ini_path)
        assert OPTIONS["Paths"]["CONTENT_DIR"] == _OLD_CONTENT_DIR
        assert OPTIONS["Deployment"]["HTTP_PORT"] == _HTTP_PORT_GOOD

        # change the content directory to something new
        options.update_options_file(
            "Paths",
            "CONTENT_DIR",
            _NEW_CONTENT_DIR,
            ini_filename=tmp_ini_path,
        )

        # try changing the port to something bad, which should throw an error
        with pytest.raises(ValueError):
            options.update_options_file(
                "Deployment",
                "HTTP_PORT",
                _HTTP_PORT_BAD,
                ini_filename=tmp_ini_path,
            )

        # check that the properly validated option was set correctly, and the invalid one wasn't
        OPTIONS = options.read_options_file(ini_filename=tmp_ini_path)
        assert OPTIONS["Paths"]["CONTENT_DIR"] == _NEW_CONTENT_DIR
        assert OPTIONS["Deployment"]["HTTP_PORT"] == _HTTP_PORT_GOOD


def test_option_writing_non_ascii_value():
    """
    Checks that a value with non-ASCII characters can be written to a dummy options.ini file, and then read back.
    """
    if sys.platform == "win32":
        _NEW_CONTENT_DIR = "C:\\contenido_educación"
    else:
        _NEW_CONTENT_DIR = "/contenido_educación"

    _, tmp_ini_path = tempfile.mkstemp(prefix="options", suffix=".ini")

    with mock.patch.dict(
        os.environ, {"KOLIBRI_HOME": os.environ["KOLIBRI_HOME"]}, clear=True
    ):
        options.update_options_file(
            "Paths",
            "CONTENT_DIR",
            _NEW_CONTENT_DIR,
            ini_filename=tmp_ini_path,
        )

        OPTIONS = options.read_options_file(ini_filename=tmp_ini_path)
        assert OPTIONS["Paths"]["CONTENT_DIR"] == _NEW_CONTENT_DIR


@pytest.mark.parametrize(
    "ini_content,expected",
    [
        ("\n", {"HTTP_PORT": "8080"}),
        (
            "[Deployment]\nLISTEN_ADDRESS = 10.0.0.5\n",
            {"LISTEN_ADDRESS": "10.0.0.5", "HTTP_PORT": "8080"},
        ),
    ],
)
def test_option_writing_ignores_envvar_overrides(ini_content, expected):
    _, tmp_ini_path = tempfile.mkstemp(prefix="options", suffix=".ini")
    with open(tmp_ini_path, "w", encoding="utf-8") as f:
        f.write(ini_content)

    with mock.patch.dict(
        os.environ,
        {
            "KOLIBRI_HOME": os.environ["KOLIBRI_HOME"],
            "KOLIBRI_LISTEN_ADDRESS": "127.0.0.1",
        },
        clear=True,
    ):
        options.update_options_file(
            "Deployment", "HTTP_PORT", 8080, ini_filename=tmp_ini_path
        )

    assert ConfigObj(tmp_ini_path)["Deployment"] == expected


def test_option_writing_replaces_deprecated_alias():
    _, tmp_ini_path = tempfile.mkstemp(prefix="options", suffix=".ini")
    with open(tmp_ini_path, "w", encoding="utf-8") as f:
        f.write("[Cache]\nCACHE_REDIS_MIN_DB = 3\n")

    with mock.patch.dict(
        os.environ, {"KOLIBRI_HOME": os.environ["KOLIBRI_HOME"]}, clear=True
    ):
        options.update_options_file(
            "Cache", "CACHE_REDIS_DB", 5, ini_filename=tmp_ini_path
        )
        OPTIONS = options.read_options_file(ini_filename=tmp_ini_path)

    assert ConfigObj(tmp_ini_path)["Cache"] == {"CACHE_REDIS_DB": "5"}
    assert OPTIONS["Cache"]["CACHE_REDIS_DB"] == 5


def test_option_writing_tolerates_invalid_value_overridden_by_envvar():
    _, tmp_ini_path = tempfile.mkstemp(prefix="options", suffix=".ini")
    with open(tmp_ini_path, "w", encoding="utf-8") as f:
        f.write("[Deployment]\nHTTP_PORT = notaport\n")

    with mock.patch.dict(
        os.environ,
        {"KOLIBRI_HOME": os.environ["KOLIBRI_HOME"], "KOLIBRI_HTTP_PORT": "8080"},
        clear=True,
    ):
        options.update_options_file(
            "Deployment", "LISTEN_ADDRESS", "10.0.0.5", ini_filename=tmp_ini_path
        )

    assert ConfigObj(tmp_ini_path)["Deployment"] == {
        "HTTP_PORT": "notaport",
        "LISTEN_ADDRESS": "10.0.0.5",
    }


def test_option_writing_keeps_unknown_options():
    _, tmp_ini_path = tempfile.mkstemp(prefix="options", suffix=".ini")
    with open(tmp_ini_path, "w", encoding="utf-8") as f:
        f.write(
            "[Deployment]\nURL_PATH_PREFIX = /\nMISSPELT = 1\n\n"
            "[OpenSearch]\nHOST = search.local\n"
        )

    with mock.patch.dict(
        os.environ, {"KOLIBRI_HOME": os.environ["KOLIBRI_HOME"]}, clear=True
    ):
        options.update_options_file(
            "Deployment", "HTTP_PORT", 8000, ini_filename=tmp_ini_path
        )

    assert ConfigObj(tmp_ini_path) == {
        "Deployment": {"URL_PATH_PREFIX": "/", "MISSPELT": "1", "HTTP_PORT": "8000"},
        "OpenSearch": {"HOST": "search.local"},
    }


def test_path_expansion():
    """
    Checks that options under [Path] have "~" expanded, and are relativized to the KOLIBRI_HOME directory.
    """
    KOLIBRI_HOME_TEMP = tempfile.mkdtemp()
    logs_dir = os.path.join(KOLIBRI_HOME_TEMP, "logs")
    if not os.path.exists(logs_dir):
        os.mkdir(logs_dir)

    _, tmp_ini_path = tempfile.mkstemp(prefix="options", suffix=".ini")

    absolute_path = "C:\\absolute" if sys.platform == "win32" else "/absolute"

    with mock.patch("kolibri.utils.conf.KOLIBRI_HOME", KOLIBRI_HOME_TEMP):
        with mock.patch.dict(os.environ, {"KOLIBRI_CONTENT_DIR": absolute_path}):
            OPTIONS = options.read_options_file(ini_filename=tmp_ini_path)
            assert OPTIONS["Paths"]["CONTENT_DIR"] == absolute_path

        with mock.patch.dict(os.environ, {"KOLIBRI_CONTENT_DIR": "relative"}):
            OPTIONS = options.read_options_file(ini_filename=tmp_ini_path)
            assert OPTIONS["Paths"]["CONTENT_DIR"] == os.path.join(
                KOLIBRI_HOME_TEMP, "relative"
            )

        user_path = os.path.join("~", "homeiswherethecatis")

        with mock.patch.dict(os.environ, {"KOLIBRI_CONTENT_DIR": user_path}):
            OPTIONS = options.read_options_file(ini_filename=tmp_ini_path)
            assert OPTIONS["Paths"]["CONTENT_DIR"] == os.path.expanduser(user_path)


def test_lazy_function_import():
    """
    Checks that a lazily loaded function is not imported until called
    """

    dummy_function = options.LazyImportFunction(
        "kolibri.utils.tests.do_not_import.dummy_function"
    )

    assert "kolibri.utils.tests.do_not_import" not in sys.modules

    try:
        dummy_function()
        raise AssertionError("Correct function was not imported")
    except RuntimeError:
        pass

    assert "kolibri.utils.tests.do_not_import" in sys.modules


def test_thread_pool_leaves_fds_for_every_wal_connection():
    sqlite_files = 1 + len(ADDITIONAL_SQLITE_DATABASES) + options.CACHE_SHARDS
    with mock.patch.object(options, "get_fd_limit", return_value=1024):
        with mock.patch.object(options, "psutil") as psutil:
            psutil.virtual_memory.return_value.total = 8 * 10**9
            pool = options.calculate_thread_pool()
    assert (
        pool * sqlite_files * options.FDS_PER_SQLITE_CONNECTION
        <= 1024 - options.MIN_RESERVED_FD
    )
