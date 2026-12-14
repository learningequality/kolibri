import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from importlib import reload
from unittest.mock import patch

from django.conf import settings
from django.test.utils import TestContextDecorator
from django.urls import clear_url_caches

from kolibri.utils import conf
from kolibri.utils.options import option_spec
from kolibri.utils.stored_settings import SECRET_KEY
from kolibri.utils.stored_settings import TABLE_NAME


def use_sqlite_database(path):
    return patch.dict(
        conf.OPTIONS["Database"],
        {"DATABASE_ENGINE": "sqlite", "DATABASE_NAME": str(path)},
    )


def run_in_kolibri_home(kolibri_home, code, **env):
    subprocess_env = {
        **os.environ,
        "KOLIBRI_HOME": str(kolibri_home),
        "KOLIBRI_DATABASE_ENGINE": "sqlite",
        **env,
    }
    if "KOLIBRI_DATABASE_NAME" not in env:
        subprocess_env.pop("KOLIBRI_DATABASE_NAME", None)
    return subprocess.run(
        [sys.executable, "-c", code],
        env=subprocess_env,
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def read_stored_secret_key(kolibri_home):
    with closing(sqlite3.connect(os.path.join(kolibri_home, "db.sqlite3"))) as db:
        return db.execute(
            f"SELECT value FROM {TABLE_NAME} WHERE name = ?", (SECRET_KEY,)
        ).fetchone()[0]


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
