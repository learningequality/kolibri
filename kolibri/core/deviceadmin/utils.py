import logging
import os
import re
import sqlite3
import tempfile

from django import db
from django.conf import settings

import kolibri
from kolibri.core.deviceadmin.exceptions import DumpCheckError
from kolibri.core.deviceadmin.exceptions import IncompatibleDatabase
from kolibri.utils.conf import KOLIBRI_HOME
from kolibri.utils.time_utils import local_now

# Import db instead of db.connections because we want to use an instance of
# connections that might be updated from outside.


logger = logging.getLogger(__name__)


# Use encoded text
KWARGS_IO_READ = {"mode": "r", "encoding": "utf-8"}
KWARGS_IO_WRITE = {"mode": "w", "encoding": "utf-8"}


def default_backup_folder():
    return os.path.join(KOLIBRI_HOME, "backups")


def get_backup_files():
    """
    Returns all backups from current kolibri version.
    """
    default_path = default_backup_folder()
    backups = os.listdir(default_path)
    prefix = "db-v"
    backups = filter(lambda f: f.endswith(".dump"), backups)
    backups = filter(lambda f: f.startswith(prefix), backups)
    backups = list(backups)
    backups.sort(reverse=True)
    return backups


_BACKUP_NAME = re.compile(r"^db\-v[^_]+_(?P<dtm>[\d\-_]+).*\.dump$")


def is_backup_name(fname):
    """
    Tells us if a file is named like our automated backups
    """
    return _BACKUP_NAME.search(fname) is not None


def get_dtm_from_backup_name(fname):
    """
    Returns the date time string from our automated backup filenames
    """
    m = _BACKUP_NAME.search(fname)
    if m:
        label = m.groups("dtm")[0]
        date = label.split("_")[0]
        time = label.split("_")[1]
        return "{date} {time}".format(date=date, time=time.replace("-", ":"))
    raise ValueError(f"Tried to get date component of unparsed filename: {fname}")


def is_full_version(fname):
    """
    Tells us if a backup file name is named as if it's from the exact same
    version.

    Supposes versions do not contain underscores '_'
    """
    # Can contain suffixes denoting alpha, beta, post, dev etc.
    full_version = kolibri.__version__
    return fname.startswith(f"db-v{full_version}_")


def dbbackup(old_version, dest_folder=None):
    """
    Sqlite3 only

    Backup database to dest_folder. Uses SQLite's built in iterdump():
    https://docs.python.org/3/library/sqlite3.html#sqlite3.Connection.iterdump

    Notice that it's important to add at least version and date to the path
    of the backup, otherwise you risk that upgrade activities carried out on
    the same date overwrite each other. It's also quite important for the user
    to know which version of Kolibri that a certain database should match.

    :param: dest_folder: Default is ~/.kolibri/backups/db-[version]-[date].dump

    :returns: Path of new backup file
    """

    if "sqlite3" not in settings.DATABASES["default"]["ENGINE"]:
        raise IncompatibleDatabase()

    if not dest_folder:
        dest_folder = default_backup_folder()

    # This file name is a convention, used to figure out the latest backup
    # that was made (by the dbrestore command)
    fname = "db-v{version}_{dtm}.dump".format(
        version=old_version, dtm=local_now().strftime("%Y-%m-%d_%H-%M-%S")
    )

    if not os.path.exists(dest_folder):
        os.makedirs(dest_folder)

    backup_path = os.path.join(dest_folder, fname)

    # See: https://github.com/learningequality/kolibri/issues/2875
    with open(backup_path, **KWARGS_IO_WRITE) as f:
        # If the connection hasn't been opened yet, then open it
        if not db.connections["default"].connection:
            db.connections["default"].connect()
        for line in db.connections["default"].connection.iterdump():
            f.write(line)

    return backup_path


def _execute_dump(connection, dump):
    connection.execute("PRAGMA foreign_keys=OFF")
    connection.executescript(dump)
    connection.execute("PRAGMA foreign_keys=ON")


def _check_restored_dump(connection):
    # Dumps end with a COMMIT, so a transaction that is still open means the
    # file was cut short.
    if connection.in_transaction:
        raise DumpCheckError("the file ends before its final COMMIT")
    # Every Kolibri database has this table, so a file without it is not a
    # Kolibri backup, even when it is empty or valid SQL.
    if not connection.execute(
        "SELECT 1 FROM sqlite_master WHERE name = 'django_migrations'"
    ).fetchone():
        raise DumpCheckError("the file does not contain a Kolibri database")


def _read_dump(from_file):
    """
    Reads a dump file and checks it by restoring it into a temporary database,
    so a file that can't be restored is rejected before the current database
    is wiped.
    """
    try:
        # See: https://github.com/learningequality/kolibri/issues/2875
        with open(from_file, **KWARGS_IO_READ) as f:
            dump = f.read()
        with tempfile.TemporaryDirectory(dir=KOLIBRI_HOME) as tmp_dir:
            connection = sqlite3.connect(os.path.join(tmp_dir, "check.sqlite3"))
            try:
                _execute_dump(connection, dump)
                _check_restored_dump(connection)
            finally:
                connection.close()
    except ValueError as e:
        # ValueError includes UnicodeDecodeError, raised for files that aren't
        # text, such as a database file.
        raise DumpCheckError(f"the file is not a database backup ({e})") from e
    except sqlite3.Error as e:
        # This can come from the file (SQL that fails) or from the device (a
        # full disk), so pass on SQLite's message rather than guess which.
        raise DumpCheckError(str(e)) from e
    return dump


def dbrestore(from_file):
    """
    Sqlite3 only

    Restores the database given a special database dump file containing SQL
    statements.

    Raises DumpCheckError, leaving the current database as it was, if the file
    can't be restored into a temporary database first.
    """

    if "sqlite3" not in settings.DATABASES["default"]["ENGINE"]:
        raise IncompatibleDatabase()

    dump = _read_dump(from_file)

    dst_file = settings.DATABASES["default"]["NAME"]

    # Close connections
    db.connections.close_all()

    # Wipe current database file
    if not db.connections["default"].is_in_memory_db():
        with open(dst_file, "w") as f:
            f.truncate()
    else:
        logger.info("In memory database, not truncating: %s", dst_file)

    db.connections["default"].connect()
    _execute_dump(db.connections["default"].connection, dump)

    # Finally, it's okay to import models and open database connections.
    # We need this to avoid generating records with identical 'Instance ID'
    # and conflicting counters, in case the database we're overwriting had
    # already been synced with other devices.:
    from morango.models import DatabaseIDModel  # noqa: PLC0415

    DatabaseIDModel.objects.create()


def search_latest(search_root, fallback_version):
    logger.info("Searching latest backup in %s...", search_root)

    newest = ""  # Should be a path/filename.sqlite3
    newest_dtm = ""

    # All file names have to be according to the fall back version.
    prefix = f"db-v{fallback_version}"

    backups = os.listdir(search_root)
    backups = filter(lambda f: f.endswith(".dump"), backups)
    backups = filter(lambda f: f.startswith(prefix), backups)

    # Everything is sorted alphanumerically, and since dates in the
    # filenames behave accordingly, we can now traverse the list
    # without having to access meta data, just use the file name.
    backups = list(backups)
    backups.sort()

    for backup in backups:
        try:
            dtm = get_dtm_from_backup_name(backup)
        except ValueError:
            continue
        # Always pick the newest version
        if is_full_version(backup) or dtm > newest_dtm:
            newest_dtm = dtm
            newest = backup

    if newest:
        return os.path.join(search_root, newest)
    return None
