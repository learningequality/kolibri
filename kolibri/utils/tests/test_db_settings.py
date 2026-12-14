import os
from unittest.mock import patch

from kolibri.utils import conf
from kolibri.utils.db_settings import get_postgres_connection_params
from kolibri.utils.db_settings import get_postgres_ssl_options
from kolibri.utils.db_settings import get_sqlite_connection_params
from kolibri.utils.db_settings import SQLITE_TIMEOUT


def test_get_postgres_ssl_options_disabled():
    assert (
        get_postgres_ssl_options(
            {"DATABASE_SSL_MODE": "disable", "DATABASE_SSL_ROOT_CERT": ""}
        )
        == {}
    )


def test_get_postgres_ssl_options_with_mode_only():
    assert get_postgres_ssl_options(
        {"DATABASE_SSL_MODE": "require", "DATABASE_SSL_ROOT_CERT": ""}
    ) == {"sslmode": "require"}


def test_get_postgres_ssl_options_with_root_cert():
    assert get_postgres_ssl_options(
        {
            "DATABASE_SSL_MODE": "verify-full",
            "DATABASE_SSL_ROOT_CERT": "  /tmp/ca.pem  ",
        }
    ) == {"sslmode": "verify-full", "sslrootcert": "/tmp/ca.pem"}


def test_get_postgres_ssl_options_skips_whitespace_only_cert():
    assert get_postgres_ssl_options(
        {
            "DATABASE_SSL_MODE": "verify-ca",
            "DATABASE_SSL_ROOT_CERT": "   ",
        }
    ) == {"sslmode": "verify-ca"}


def test_sqlite_connection_params_use_the_default_database_file():
    with patch.dict(conf.OPTIONS["Database"], {"DATABASE_NAME": "main.sqlite3"}):
        assert get_sqlite_connection_params() == {
            "database": os.path.join(conf.KOLIBRI_HOME, "main.sqlite3"),
            "timeout": SQLITE_TIMEOUT,
        }


def test_postgres_connection_params_come_from_database_options():
    options = {
        "DATABASE_NAME": "kolibri",
        "DATABASE_USER": "kolibri_user",
        "DATABASE_PASSWORD": "secret",
        "DATABASE_HOST": "db.example.com",
        "DATABASE_PORT": "5433",
        "DATABASE_SSL_MODE": "verify-full",
        "DATABASE_SSL_ROOT_CERT": "/etc/ca.pem",
    }
    with patch.dict(conf.OPTIONS["Database"], options):
        assert get_postgres_connection_params() == {
            "dbname": "kolibri",
            "user": "kolibri_user",
            "password": "secret",
            "host": "db.example.com",
            "port": "5433",
            "sslmode": "verify-full",
            "sslrootcert": "/etc/ca.pem",
        }


def test_postgres_connection_params_omit_blank_options():
    options = {
        "DATABASE_NAME": "kolibri",
        "DATABASE_USER": "",
        "DATABASE_PASSWORD": "",
        "DATABASE_HOST": "",
        "DATABASE_PORT": "",
        "DATABASE_SSL_MODE": "disable",
        "DATABASE_SSL_ROOT_CERT": "",
    }
    with patch.dict(conf.OPTIONS["Database"], options):
        assert get_postgres_connection_params() == {"dbname": "kolibri"}
