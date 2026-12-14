"""
Initialization tests for the WSGI entrypoints in this deployment.

uWSGI loads these modules in a fresh interpreter that has *not* run
``django.setup()`` -- see kolibri-server's ``uwsgi.ini`` and ``hashi_uwsgi.ini``,
which point at ``wsgi:application`` and ``alt_wsgi:alt_application``. Importing
the module must therefore not touch the ORM at import time: if it does, the
worker crashes at load with ``AppRegistryNotReady: Apps aren't loaded yet.`` and
no app is served (``*** no app loaded. GAME OVER ***``).

Each test reproduces that fresh-interpreter load in a subprocess, so the suite
catches any model-touching import that creeps back into the module top level
(for example a transitive ``NetworkClient`` import pulling in
``kolibri.core.discovery.models``).
"""

import os
import subprocess
import sys

import pytest

from kolibri.utils.stored_settings import get_or_create_secret_key
from kolibri.utils.stored_settings import get_secret_key_for_instance
from kolibri.utils.tests.helpers import read_stored_secret_key
from kolibri.utils.tests.helpers import run_in_kolibri_home
from kolibri.utils.tests.helpers import use_sqlite_database

BASE_SETTINGS = "kolibri.deployment.default.settings.base"

# (importable module path, attribute that must hold the WSGI application)
WSGI_ENTRYPOINTS = [
    ("kolibri.deployment.default.wsgi", "application"),
    ("kolibri.deployment.default.alt_wsgi", "alt_application"),
]


@pytest.mark.parametrize("module_path,app_attribute", WSGI_ENTRYPOINTS)
def test_wsgi_entrypoint_imports_without_django_setup(module_path, app_attribute):
    """
    Importing the entrypoint in a clean interpreter (as uWSGI does) must succeed
    and expose its application callable, without a prior ``django.setup()``.
    """
    code = (
        f"import {module_path}; "
        f"app = getattr({module_path}, {app_attribute!r}); "
        "assert app is not None"
    )

    env = os.environ.copy()
    env.setdefault("DJANGO_SETTINGS_MODULE", "kolibri.deployment.default.settings.base")

    result = subprocess.run(
        [sys.executable, "-c", code],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        universal_newlines=True,
        timeout=120,
    )

    assert result.returncode == 0, (
        f"Importing {module_path} in a fresh interpreter (as uWSGI does) failed. "
        "The module likely touches the ORM at import time, before django.setup() "
        f"has run:\n\n{result.stdout}"
    )


def _first_request_secret_key(kolibri_home, setup=""):
    output = run_in_kolibri_home(
        kolibri_home,
        f"{setup}"
        "import kolibri.deployment.default.wsgi; "
        "from django.test import Client; "
        "Client(raise_request_exception=False).get('/'); "
        "from django.conf import settings; "
        "print(settings.SECRET_KEY)",
        DJANGO_SETTINGS_MODULE=BASE_SETTINGS,
    )
    return output.strip().splitlines()[-1]


def test_first_request_rotates_the_secret_key_of_a_cloned_database(tmp_path):
    with use_sqlite_database(tmp_path / "db.sqlite3"):
        get_secret_key_for_instance("instance-the-database-was-cloned-from")
        cloned_key = get_or_create_secret_key()

    key = _first_request_secret_key(
        tmp_path,
        setup="import kolibri, django; django.setup(); "
        "from django.core.management import call_command; "
        "call_command('migrate', 'morango', verbosity=0); ",
    )

    assert key != cloned_key
    assert key == read_stored_secret_key(tmp_path)


def test_first_request_loads_the_secret_key_before_the_database_is_migrated(
    tmp_path,
):
    key = _first_request_secret_key(tmp_path)

    assert key == read_stored_secret_key(tmp_path)


def test_wsgi_imports_while_postgres_is_unreachable(tmp_path):
    pytest.importorskip("psycopg2")
    run_in_kolibri_home(
        tmp_path,
        "import kolibri.deployment.default.wsgi",
        DJANGO_SETTINGS_MODULE=BASE_SETTINGS,
        KOLIBRI_DATABASE_ENGINE="postgres",
        KOLIBRI_DATABASE_NAME="kolibri",
        KOLIBRI_DATABASE_HOST="127.0.0.1",
        KOLIBRI_DATABASE_PORT="1",
    )
