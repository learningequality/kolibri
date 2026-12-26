import sqlite3

from django.apps import AppConfig
from django.apps import apps
from django.db import connections
from django.db import DEFAULT_DB_ALIAS


def setup_test_app(package, label=None):
    """
    Setup a Django test app for the provided package to allow test models
    tables to be created if the containing app has migrations.

    This function should be called from app.tests __init__ module and pass
    along __package__.
    https://code.djangoproject.com/ticket/7835#comment:46
    """
    app_config = AppConfig.create(package)
    app_config.apps = apps
    if label is None:
        containing_app_config = apps.get_containing_app_config(package)
        label = f"{containing_app_config.label}_tests"
    if label in apps.app_configs:
        raise ValueError(f"There's already an app registered with the '{label}' label.")
    app_config.label = label
    apps.app_configs[app_config.label] = app_config
    app_config.import_models()
    apps.clear_cache()


def connect_src(response):
    for directive in response["Content-Security-Policy"].split(";"):
        name, *sources = directive.split()
        if name == "connect-src":
            return sources
    return []


def lower_sqlite_variable_limit(test_case, limit, using=DEFAULT_DB_ALIAS):
    """
    sqlite3 reruns a cached prepared statement without rechecking the limit, so
    a statement that already ran on the connection is not held to it.
    """
    connection = connections[using]
    if connection.vendor != "sqlite" or not hasattr(connection.connection, "setlimit"):
        test_case.skipTest("Needs sqlite3.Connection.setlimit (Python 3.11+)")
    old_limit = connection.connection.setlimit(
        sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, limit
    )
    test_case.addCleanup(
        connection.connection.setlimit,
        sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER,
        old_limit,
    )
