import os
import random
import sqlite3
import tempfile
from unittest.mock import patch

import pytest
from django.conf import settings
from django.core.management import call_command
from django.db import ConnectionHandler
from django.test.utils import override_settings

import kolibri
from kolibri.core.auth.constants.collection_kinds import FACILITY
from kolibri.core.auth.models import Facility
from kolibri.core.deviceadmin.management.commands.dbrestore import (
    Command as DbRestoreCommand,
)
from kolibri.core.deviceadmin.management.commands.dbrestore import CommandError
from kolibri.core.deviceadmin.utils import dbbackup
from kolibri.core.deviceadmin.utils import dbrestore
from kolibri.core.deviceadmin.utils import default_backup_folder
from kolibri.core.deviceadmin.utils import get_dtm_from_backup_name
from kolibri.core.deviceadmin.utils import IncompatibleDatabase
from kolibri.core.deviceadmin.utils import search_latest
from kolibri.utils.server import NotRunning
from kolibri.utils.server import STATUS_UNKNOWN

MOCK_DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
        "OPTIONS": {"timeout": 100},
    }
}

MOCK_DATABASES_FILE = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": os.path.join(tempfile.mkdtemp(), f"test{random.randint(0, 100000)}.db"),
        "OPTIONS": {"timeout": 100},
    }
}


def is_sqlite_settings():
    """
    This does not work during pytest collection, needs to be called while
    executing tests!
    """
    return "sqlite3" in settings.DATABASES["default"]["ENGINE"]


def mock_status_not_running():
    raise NotRunning(STATUS_UNKNOWN)


def test_latest():
    with pytest.raises(CommandError):
        call_command("dbrestore", "-l")


def test_illegal_command():
    with pytest.raises(ValueError):
        call_command("dbrestore", latest=True, dump_file="wup wup")


def test_no_restore_from_no_file():
    with pytest.raises(ValueError):
        call_command("dbrestore", dump_file="does not exist")


def test_active_kolibri():
    """
    Tests that we cannot restore while kolibri is active
    """

    with patch(
        "kolibri.utils.server.get_status",
        return_value=(12345, "http://127.0.0.1", 1234),
    ) as gs:
        with pytest.raises(SystemExit):
            call_command("dbrestore", "-l")
            gs.assert_called_once()


def test_inactive_kolibri():
    """
    Tests that we cannot restore while kolibri is active
    """

    with patch(
        "kolibri.utils.server.get_status", side_effect=mock_status_not_running
    ) as gs:
        # Since there's no backups available during a test, this should fail!
        with pytest.raises(CommandError):
            call_command("dbrestore", "-l")
            gs.assert_called_once()


def test_not_sqlite():
    if is_sqlite_settings():
        return
    with pytest.raises(IncompatibleDatabase):
        dbrestore("/doesnt/matter.file")


def test_fail_on_unknown_file():
    with pytest.raises(ValueError):
        get_dtm_from_backup_name("this-file-has-no-time")


def _clear_backups(folder):
    for f in os.listdir(folder):
        os.remove(os.path.join(folder, f))


@pytest.mark.django_db(transaction=True)
@pytest.mark.filterwarnings("ignore:Overriding setting DATABASES")
def test_restore_from_latest():
    """
    Tests that we cannot restore while kolibri is active
    """
    if not is_sqlite_settings():
        return
    with patch("kolibri.utils.server.get_status", side_effect=mock_status_not_running):
        # Create something special in the database!
        Facility.objects.create(name="test latest", kind=FACILITY)
        # Create a backup file from the current test database
        call_command("dbbackup")

        # Also add in a file with an old time stamp to ensure its ignored
        sql = "syntax error;"
        fbroken = f"db-v{kolibri.__version__}_2015-08-02_00-00-00.dump"
        with open(
            os.path.join(default_backup_folder(), fbroken), "w", encoding="utf-8"
        ) as dump:
            dump.write(sql)

        # Add an unparsable file name
        fbroken = f"db-v{kolibri.__version__}_.dump"
        with open(
            os.path.join(default_backup_folder(), fbroken), "w", encoding="utf-8"
        ) as dump:
            dump.write(sql)

        # Restore it into a new test database setting
        with override_settings(DATABASES=MOCK_DATABASES):
            with patch("django.db.connections", ConnectionHandler()):
                call_command("dbrestore", "-l")
                # Test that the user has been restored!
                assert (
                    Facility.objects.filter(name="test latest", kind=FACILITY).count()
                    == 1
                )
    _clear_backups(default_backup_folder())


@pytest.mark.django_db(transaction=True)
@pytest.mark.filterwarnings("ignore:Overriding setting DATABASES")
def test_restore_from_file_to_memory():
    """
    Restores from a file dump to a database stored in memory and reads contents
    from the new database.
    """
    if not is_sqlite_settings():
        return
    with patch("kolibri.utils.server.get_status", side_effect=mock_status_not_running):
        # Create something special in the database!
        Facility.objects.create(name="test file", kind=FACILITY)
        # Create a backup file from the current test database
        dest_folder = tempfile.mkdtemp()
        backup = dbbackup(kolibri.__version__, dest_folder=dest_folder)

        # Restore it into a new test database setting
        with override_settings(DATABASES=MOCK_DATABASES):
            with patch("django.db.connections", ConnectionHandler()):
                call_command("dbrestore", backup)
                # Test that the user has been restored!
                assert (
                    Facility.objects.filter(name="test file", kind=FACILITY).count()
                    == 1
                )
    _clear_backups(dest_folder)


@pytest.mark.django_db(transaction=True)
@pytest.mark.filterwarnings("ignore:Overriding setting DATABASES")
def test_restore_from_file_to_file():
    """
    Restores from a file dump to a database stored in a file and reads contents
    from the new database.
    """
    if not is_sqlite_settings():
        return
    with patch("kolibri.utils.server.get_status", side_effect=mock_status_not_running):
        # Create something special in the database!
        Facility.objects.create(name="test file", kind=FACILITY)
        # Create a backup file from the current test database
        dest_folder = tempfile.mkdtemp()
        # Purposefully destroy the connection pointer, which is the default
        # state of an unopened connection
        backup = dbbackup(kolibri.__version__, dest_folder=dest_folder)

        # Restore it into a new test database setting
        with override_settings(DATABASES=MOCK_DATABASES_FILE):
            with patch("django.db.connections", ConnectionHandler()):
                call_command("dbrestore", backup)
                # Test that the user has been restored!
                assert (
                    Facility.objects.filter(name="test file", kind=FACILITY).count()
                    == 1
                )
    _clear_backups(dest_folder)


def _write_file(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _write_sqlite_file(path):
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE notes (text)")
    connection.commit()
    connection.close()


@pytest.mark.django_db(transaction=True)
@pytest.mark.filterwarnings("ignore:Overriding setting DATABASES")
@pytest.mark.parametrize(
    "write_bad_dump",
    [
        lambda path, dump: _write_file(path, "this is not a database dump\n"),
        lambda path, dump: _write_file(path, ""),
        lambda path, dump: _write_file(path, "CREATE TABLE notes (text);\n"),
        lambda path, dump: _write_sqlite_file(path),
        lambda path, dump: _write_file(path, dump.rsplit("COMMIT;", 1)[0]),
        lambda path, dump: _write_file(path, dump[: len(dump) // 2]),
    ],
    ids=[
        "text file",
        "empty file",
        "SQL that is not a Kolibri dump",
        "sqlite3 file",
        "dump without COMMIT",
        "dump cut in half",
    ],
)
def test_failed_restore_keeps_database(write_bad_dump):
    """
    Restoring from a file that isn't a complete dump fails and leaves the
    current database as it was.
    """
    if not is_sqlite_settings():
        return
    with patch("kolibri.utils.server.get_status", side_effect=mock_status_not_running):
        Facility.objects.create(name="test keep", kind=FACILITY)
        dest_folder = tempfile.mkdtemp()
        backup = dbbackup(kolibri.__version__, dest_folder=dest_folder)
        with open(backup, encoding="utf-8") as f:
            dump = f.read()
        bad_dump = os.path.join(dest_folder, "bad.dump")
        write_bad_dump(bad_dump, dump)

        database_file = os.path.join(tempfile.mkdtemp(), "test.db")
        databases = {
            "default": dict(MOCK_DATABASES_FILE["default"], NAME=database_file)
        }
        with override_settings(DATABASES=databases):
            with patch("django.db.connections", ConnectionHandler()):
                call_command("dbrestore", backup)

                with pytest.raises(CommandError):
                    call_command("dbrestore", bad_dump)

                assert (
                    Facility.objects.filter(name="test keep", kind=FACILITY).count()
                    == 1
                )
    _clear_backups(dest_folder)


def test_select_ignores_dump_files_not_named_as_backups():
    dumps_root = tempfile.mkdtemp()
    backup_name = f"db-v{kolibri.__version__}_2017-08-02_00-00-00.dump"
    for name in (backup_name, "notes.dump"):
        with open(os.path.join(dumps_root, name), "w", encoding="utf-8") as dump:
            dump.write("")

    with patch(
        "kolibri.core.deviceadmin.management.commands.dbrestore.click.prompt",
        return_value="1",
    ):
        selected = DbRestoreCommand().select_backup(dumps_root)

    assert selected == os.path.join(dumps_root, backup_name)
    _clear_backups(dumps_root)


def test_search_latest():
    search_root = tempfile.mkdtemp()

    major_version = ".".join(kolibri.__version__.split(".")[:2])

    files = [
        f"db-v{kolibri.__version__}_2015-08-02_00-00-00.dump",
        f"db-v{kolibri.__version__}_2016-08-02_00-00-00.dump",
        f"db-v{major_version}_2017-07-02_00-00-00.dump",
        f"db-v{kolibri.__version__}_2017-08-02_00-00-00.dump",
    ]

    latest = files[-1]

    for f in files:
        with open(os.path.join(search_root, f), "w", encoding="utf-8") as dump:
            dump.write("")

    __, search_fname = os.path.split(search_latest(search_root, major_version))
    assert search_fname == latest
