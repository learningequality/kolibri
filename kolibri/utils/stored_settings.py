"""
A name/value settings table in the default database, read and written through
raw DB-API connections because Django's own settings (SECRET_KEY) come from it,
so Django cannot be set up to read it.
"""

import sqlite3
from contextlib import closing

from django.core.management.utils import get_random_secret_key

from kolibri.utils import conf
from kolibri.utils.db_settings import get_postgres_connection_params
from kolibri.utils.db_settings import get_sqlite_connection_params

try:
    import psycopg2
except ImportError:
    psycopg2 = None

TABLE_NAME = "kolibri_setting"

SECRET_KEY = "SECRET_KEY"

# The morango instance ID that SECRET_KEY was generated for. A different
# current instance ID means KOLIBRI_HOME was cloned or moved to new hardware.
SECRET_KEY_INSTANCE_ID = "SECRET_KEY_INSTANCE_ID"

_CREATE_TABLE = f"CREATE TABLE IF NOT EXISTS {TABLE_NAME} (name varchar(255) NOT NULL PRIMARY KEY, value text NOT NULL)"


class _SQLiteStore:
    has_table = "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?"
    select = f"SELECT value FROM {TABLE_NAME} WHERE name = ?"
    insert = f"INSERT OR IGNORE INTO {TABLE_NAME} (name, value) VALUES (?, ?)"
    update = f"UPDATE {TABLE_NAME} SET value = ? WHERE name = ?"
    update_if_changed = (
        f"UPDATE {TABLE_NAME} SET value = ? WHERE name = ? AND value <> ?"
    )

    @staticmethod
    def connect():
        return sqlite3.connect(**get_sqlite_connection_params())


class _PostgresStore:
    has_table = (
        "SELECT 1 FROM pg_tables WHERE schemaname = current_schema() AND tablename = %s"
    )
    select = f"SELECT value FROM {TABLE_NAME} WHERE name = %s"
    insert = f"INSERT INTO {TABLE_NAME} (name, value) VALUES (%s, %s) ON CONFLICT (name) DO NOTHING"
    update = f"UPDATE {TABLE_NAME} SET value = %s WHERE name = %s"
    update_if_changed = (
        f"UPDATE {TABLE_NAME} SET value = %s WHERE name = %s AND value <> %s"
    )

    @staticmethod
    def connect():
        return psycopg2.connect(**get_postgres_connection_params())


def _store():
    if conf.OPTIONS["Database"]["DATABASE_ENGINE"] == "postgres":
        return _PostgresStore
    return _SQLiteStore


def _select(cursor, store, name):
    cursor.execute(store.select, (name,))
    row = cursor.fetchone()
    return row[0] if row else None


def _has_table(connection, store):
    with connection:
        cursor = connection.cursor()
        cursor.execute(store.has_table, (TABLE_NAME,))
        return cursor.fetchone() is not None


def _ensure_schema(connection, store):
    # Mirrors Django's MigrationRecorder.ensure_schema, which creates
    # django_migrations outside of the model migrations.
    if _has_table(connection, store):
        return
    try:
        with connection:
            connection.cursor().execute(_CREATE_TABLE)
    except connection.DatabaseError:
        # Postgres raises DuplicateTable or a pg_type UniqueViolation for
        # CREATE TABLE IF NOT EXISTS when another session creates it concurrently.
        if not _has_table(connection, store):
            raise


def _get_or_create(cursor, store, name, generate):
    value = _select(cursor, store, name)
    if value is None:
        # Processes loading at once (uWSGI workers, frontend pods) all
        # read back the first committed value: the insert is a no-op on
        # conflict, and on Postgres it waits for a concurrent insert to commit.
        cursor.execute(store.insert, (name, generate()))
        value = _select(cursor, store, name)
    return value


def _secret_key_for_instance(cursor, store, instance_id):
    cursor.execute(store.insert, (SECRET_KEY_INSTANCE_ID, instance_id))
    # The update locks the instance ID row, so of several processes
    # seeing a new instance ID at once, only the first rotates the key.
    cursor.execute(
        store.update_if_changed,
        (instance_id, SECRET_KEY_INSTANCE_ID, instance_id),
    )
    if cursor.rowcount:
        cursor.execute(store.update, (get_random_secret_key(), SECRET_KEY))
    return _select(cursor, store, SECRET_KEY)


def get_or_create_setting(name, generate):
    store = _store()
    with closing(store.connect()) as connection:
        _ensure_schema(connection, store)
        with connection:
            return _get_or_create(connection.cursor(), store, name, generate)


def get_or_create_secret_key():
    return get_or_create_setting(SECRET_KEY, get_random_secret_key)


def get_secret_key_for_instance(instance_id):
    store = _store()
    with closing(store.connect()) as connection:
        _ensure_schema(connection, store)
        with connection:
            cursor = connection.cursor()
            _get_or_create(cursor, store, SECRET_KEY, get_random_secret_key)
            return _secret_key_for_instance(cursor, store, instance_id)


def load_secret_key(get_instance_id):
    """
    Returns the stored key, rotated for get_instance_id() once an instance ID
    is recorded: that shows initialize() has migrated morango's tables, which
    get_instance_id() reads.
    """
    store = _store()
    with closing(store.connect()) as connection:
        _ensure_schema(connection, store)
        with connection:
            cursor = connection.cursor()
            key = _get_or_create(cursor, store, SECRET_KEY, get_random_secret_key)
            recorded = _select(cursor, store, SECRET_KEY_INSTANCE_ID) is not None
        if not recorded:
            return key
        instance_id = get_instance_id()
        with connection:
            return _secret_key_for_instance(connection.cursor(), store, instance_id)


def secret_key_instance_recorded():
    store = _store()
    with closing(store.connect()) as connection:
        if not _has_table(connection, store):
            return False
        with connection:
            return (
                _select(connection.cursor(), store, SECRET_KEY_INSTANCE_ID) is not None
            )
